"""
Django admin for the built-in User model.

Replaces Django's default User admin so that:
- usernames and emails are both unique (case-insensitive), and email is required;
- the "Add user" page asks only for username and email. A random password is generated
  (see `db.signals`) and shown once in the confirmation message. Admins can still set a
  known password afterwards via the user's "change password" form;
- the user page has two separate buttons:
  - "Deactivate" / "Activate" toggles `is_active`. An inactive user can't log in or use an
    existing token, but their row and data are kept;
  - "Delete" removes the row for real, but is blocked while other rows reference the user
    (see `get_deleted_objects`), so deleting never silently cascades into other data;
- the user list shows every user with an Active column, a "Status" filter (All / Active /
  Inactive), and bulk "Deactivate selected users" / "Activate selected users" actions.
  There is no bulk hard delete.
- admins can't deactivate or delete their own account.
"""
from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import NestedObjects, model_ngettext, unquote
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import router
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.urls import path, reverse


class UniqueIdentityMixin:
    """
    Form mixin: require an email, and reject usernames/emails already used by another user.
    Comparisons are case-insensitive, so `User1` and `user1` count as the same.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = True

    def _taken(self, field, value):
        others = User.objects.filter(**{f'{field}__iexact': value})
        if self.instance.pk:
            others = others.exclude(pk=self.instance.pk)
        return others.exists()

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if username and self._taken('username', username):
            raise forms.ValidationError('A user with that username already exists.')
        return username

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data.get('email', '').strip())
        if email and self._taken('email', email):
            raise forms.ValidationError('A user with that email already exists.')
        return email


class UserAdminCreationForm(UniqueIdentityMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ('username', 'email')


class UserAdminChangeForm(UniqueIdentityMixin, UserChangeForm):
    pass


class StatusFilter(admin.SimpleListFilter):
    """
    Replaces Django's "Active" filter. Defaults to "All", so inactive users stay visible in
    the list with Active = False; "Active" and "Inactive" narrow it down.
    """
    title = 'status'
    parameter_name = 'status'

    ACTIVE, INACTIVE, ALL = 'active', 'inactive', 'all'

    def lookups(self, request, model_admin):
        return ((self.ALL, 'All'), (self.ACTIVE, 'Active'), (self.INACTIVE, 'Inactive'))

    def value(self):
        return super().value() or self.ALL

    def choices(self, changelist):
        # Default SimpleListFilter adds its own "All" entry meaning "no parameter"; ours is
        # explicit, so list only our three choices.
        for lookup, title in self.lookup_choices:
            yield {
                'selected': self.value() == lookup,
                'query_string': changelist.get_query_string({self.parameter_name: lookup}),
                'display': title,
            }

    def queryset(self, request, queryset):
        if self.value() == self.ACTIVE:
            return queryset.filter(is_active=True)
        if self.value() == self.INACTIVE:
            return queryset.filter(is_active=False)
        return queryset


admin.site.unregister(User)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    form = UserAdminChangeForm
    add_form = UserAdminCreationForm
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email'),
            'description': 'A random password will be generated and shown once after saving.',
        }),
    )

    list_display = ('username', 'email', 'first_name', 'last_name', 'is_staff', 'is_active')
    list_filter = (StatusFilter, 'is_staff', 'is_superuser', 'groups')
    actions = ['deactivate_users', 'activate_users']

    # Rows that belong to the user itself and are removed with it (group and permission
    # memberships). Anything else that references the user blocks a hard delete.
    OWNED_RELATIONS = (User, User.groups.through, User.user_permissions.through)

    # --- Activate / deactivate (user page button) ---
    # The button lives in the change form's submit row (templates/admin/auth/user/submit_line.html)
    # and posts to this view via `formaction`, so it reuses the change form's CSRF token.

    def get_urls(self):
        opts = self.opts
        custom = [
            path(
                '<path:object_id>/toggle-active/',
                self.admin_site.admin_view(self.toggle_active_view),
                name=f'{opts.app_label}_{opts.model_name}_toggle_active',
            ),
        ]
        # Before Django's URLs: its catch-all `<path:object_id>/` would otherwise match first.
        return custom + super().get_urls()

    def toggle_active_view(self, request, object_id):
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        obj = self.get_object(request, unquote(object_id))
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, self.opts, object_id)
        if not self.has_change_permission(request, obj) or obj.pk == request.user.pk:
            raise PermissionDenied

        obj.is_active = not obj.is_active
        obj.save(update_fields=['is_active'])
        verb = 'Activated' if obj.is_active else 'Deactivated'
        self.log_change(request, obj, f'{verb} user.')
        self.message_user(request, f'{verb} "{obj}".', messages.SUCCESS)
        return HttpResponseRedirect(
            reverse(f'admin:{self.opts.app_label}_{self.opts.model_name}_change', args=[obj.pk])
        )

    # --- Hard delete (user page "Delete" button) ---

    def has_delete_permission(self, request, obj=None):
        # Never let admins delete their own account and lock themselves out.
        if obj is not None and obj.pk == request.user.pk:
            return False
        return super().has_delete_permission(request, obj)

    def get_deleted_objects(self, objs, request):
        """
        Block the delete while other rows reference the user.

        Django would normally cascade the delete into referencing rows (e.g. admin history,
        and later watchlists). Reporting them as `protected` makes Django's delete page show
        "Cannot delete user" with the list, and refuse the POST, the same way it handles
        `on_delete=PROTECT`.
        """
        deleted_objects, model_count, perms_needed, protected = super().get_deleted_objects(objs, request)
        protected = list(protected)
        for obj in objs:
            for model, count in self._blocking_references(obj).items():
                name = model._meta.verbose_name if count == 1 else model._meta.verbose_name_plural
                protected.append(f'{count} {name} referencing "{obj}"')
        return deleted_objects, model_count, perms_needed, protected

    def _blocking_references(self, obj):
        collector = NestedObjects(using=router.db_for_write(User))
        collector.collect([obj])
        return {
            model: len(rows)
            for model, rows in collector.model_objs.items()
            if rows and model not in self.OWNED_RELATIONS
        }

    # --- Bulk actions (user list) ---

    def get_actions(self, request):
        # No bulk hard delete: delete users one at a time from their page, where references
        # are checked and listed.
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    @admin.action(description='Deactivate selected users', permissions=['change'])
    def deactivate_users(self, request, queryset):
        if queryset.filter(pk=request.user.pk).exists():
            self.message_user(request, 'You cannot deactivate your own account; it was skipped.', messages.WARNING)
        count = queryset.exclude(pk=request.user.pk).filter(is_active=True).update(is_active=False)
        self.message_user(request, f'Deactivated {count} {model_ngettext(self.opts, count)}.', messages.SUCCESS)

    @admin.action(description='Activate selected users', permissions=['change'])
    def activate_users(self, request, queryset):
        count = queryset.filter(is_active=False).update(is_active=True)
        self.message_user(request, f'Activated {count} {model_ngettext(self.opts, count)}.', messages.SUCCESS)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        generated_password = getattr(obj, 'generated_password', None)
        if generated_password:
            self.message_user(
                request,
                f'Password for "{obj.username}": {generated_password}  '
                '(copy it now; it will not be shown again).',
                messages.WARNING,
            )
