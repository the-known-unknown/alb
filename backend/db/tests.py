from io import StringIO

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Group, User
from django.contrib.contenttypes.models import ContentType
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from db.admin.user import UserAdminChangeForm, UserAdminCreationForm
from db.models import Security, WatchlistItem


class RandomPasswordTests(TestCase):
    def test_user_created_without_password_gets_random_hashed_password(self):
        user = User.objects.create_user('bob', email='bob@example.com')
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.password.startswith('pbkdf2_sha256$'))
        self.assertTrue(user.check_password(user.generated_password))

    def test_random_passwords_differ(self):
        a = User.objects.create_user('a', email='a@example.com')
        b = User.objects.create_user('b', email='b@example.com')
        self.assertNotEqual(a.generated_password, b.generated_password)

    def test_explicit_password_is_kept(self):
        user = User.objects.create_user('carol', email='carol@example.com', password='chosen-pass')
        self.assertTrue(user.check_password('chosen-pass'))
        self.assertFalse(hasattr(user, 'generated_password'))

    def test_existing_user_password_not_replaced_on_save(self):
        user = User.objects.create_user('dave', email='dave@example.com', password='chosen-pass')
        user.first_name = 'Dave'
        user.save()
        user.refresh_from_db()
        self.assertTrue(user.check_password('chosen-pass'))


def printed_password(output):
    """The password `create_user` printed. Callers pass no_color=True so no ANSI codes are mixed in."""
    return output.split('password=')[1].split()[0]


class CreateUserCommandTests(TestCase):
    def test_prints_working_password(self):
        out = StringIO()
        call_command('create_user', 'erin', email='erin@example.com', stdout=out, no_color=True)
        password = printed_password(out.getvalue())
        self.assertTrue(User.objects.get(username='erin').check_password(password))

    def test_rejects_duplicate_email(self):
        User.objects.create_user('frank', email='frank@example.com')
        with self.assertRaises(CommandError):
            call_command('create_user', 'frank2', email='FRANK@example.com', stdout=StringIO())

    def test_rejects_existing_active_user_and_leaves_it_unchanged(self):
        user = User.objects.create_user('gina', email='gina@example.com', password='keep-me')
        with self.assertRaises(CommandError):
            call_command('create_user', 'gina', email='gina@example.com', stdout=StringIO())
        user.refresh_from_db()
        self.assertTrue(user.check_password('keep-me'))

    def test_restores_soft_deleted_user_with_new_password(self):
        user = User.objects.create_user('hank', email='hank@example.com', password='old-pass', is_active=False)
        out = StringIO()
        call_command('create_user', 'hank', email='hank@example.com', first_name='Hank', stdout=out, no_color=True)
        self.assertIn('Restored', out.getvalue())
        password = printed_password(out.getvalue())
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertEqual(user.first_name, 'Hank')
        self.assertTrue(user.check_password(password))
        self.assertFalse(user.check_password('old-pass'))


class EnsureSuperuserCommandTests(TestCase):
    def run_command(self):
        out = StringIO()
        call_command('ensure_superuser', username='root', email='root@example.com', password='root', stdout=out)
        return User.objects.get(username='root'), out.getvalue()

    def test_creates_superuser(self):
        user, out = self.run_command()
        self.assertIn('Created', out)
        self.assertTrue(user.is_superuser and user.is_staff and user.is_active)
        self.assertTrue(user.check_password('root'))

    def test_restores_soft_deleted_superuser(self):
        User.objects.create_user('root', email='root@example.com', password='old', is_active=False)
        user, out = self.run_command()
        self.assertIn('Restored', out)
        self.assertTrue(user.is_superuser and user.is_active)
        self.assertTrue(user.check_password('root'))


class UserAdminUniquenessTests(TestCase):
    def setUp(self):
        self.existing = User.objects.create_user('grace', email='grace@example.com')

    def test_create_rejects_duplicate_username_case_insensitive(self):
        form = UserAdminCreationForm(data={'username': 'GRACE', 'email': 'new@example.com'})
        self.assertIn('username', form.errors)

    def test_create_rejects_duplicate_email_case_insensitive(self):
        form = UserAdminCreationForm(data={'username': 'heidi', 'email': 'Grace@Example.com'})
        self.assertIn('email', form.errors)

    def test_create_requires_email(self):
        form = UserAdminCreationForm(data={'username': 'heidi', 'email': ''})
        self.assertIn('email', form.errors)

    def test_create_valid_user_gets_random_password(self):
        form = UserAdminCreationForm(data={'username': 'heidi', 'email': 'heidi@example.com'})
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertTrue(user.check_password(user.generated_password))

    def _change_data(self, user, **overrides):
        data = {
            'username': user.username, 'email': user.email, 'password': user.password,
            'date_joined': '2026-01-01 00:00:00', 'is_active': 'on',
        }
        data.update(overrides)
        return data

    def test_change_rejects_email_taken_by_another_user(self):
        other = User.objects.create_user('ivan', email='ivan@example.com')
        form = UserAdminChangeForm(instance=other, data=self._change_data(other, email='grace@example.com'))
        self.assertIn('email', form.errors)

    def test_change_allows_keeping_own_email(self):
        form = UserAdminChangeForm(instance=self.existing, data=self._change_data(self.existing))
        self.assertTrue(form.is_valid(), form.errors)


class UserAdminPageTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser('admin', email='admin@example.com', password='admin-pass')
        self.client.force_login(self.admin_user)
        self.target = User.objects.create_user('judy', email='judy@example.com', password='judy-pass')

    def change_url(self, user):
        return f'/admin/auth/user/{user.pk}/change/'

    def toggle_url(self, user):
        return f'/admin/auth/user/{user.pk}/toggle-active/'

    def delete_url(self, user):
        return f'/admin/auth/user/{user.pk}/delete/'

    # --- Deactivate / Activate button ---

    def test_user_page_shows_deactivate_and_delete_buttons(self):
        html = self.client.get(self.change_url(self.target)).content.decode()
        self.assertIn(f'formaction="{self.toggle_url(self.target)}"', html)
        self.assertIn('value="Deactivate"', html)
        self.assertIn(f'href="{self.delete_url(self.target)}" class="deletelink"', html)

    def test_inactive_user_page_shows_activate_button(self):
        self.target.is_active = False
        self.target.save()
        html = self.client.get(self.change_url(self.target)).content.decode()
        self.assertIn('value="Activate"', html)

    def test_own_page_has_no_deactivate_or_delete_button(self):
        html = self.client.get(self.change_url(self.admin_user)).content.decode()
        self.assertNotIn('toggle-active', html)
        self.assertNotIn('class="deletelink"', html)

    def test_toggle_flips_is_active_both_ways(self):
        response = self.client.post(self.toggle_url(self.target))
        self.assertRedirects(response, self.change_url(self.target))
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_active)

        self.client.post(self.toggle_url(self.target))
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)

    def test_toggle_requires_post(self):
        self.assertEqual(self.client.get(self.toggle_url(self.target)).status_code, 405)
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)

    def test_cannot_toggle_own_account(self):
        self.assertEqual(self.client.post(self.toggle_url(self.admin_user)).status_code, 403)
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

    def test_toggle_requires_staff(self):
        self.client.force_login(self.target)  # not staff
        response = self.client.post(self.toggle_url(self.admin_user))
        self.assertEqual(response.status_code, 302)  # bounced to the admin login page
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

    def test_deactivated_user_cannot_log_in_or_use_existing_token(self):
        login = {'username': 'judy', 'password': 'judy-pass'}
        api = self.client_class()
        self.assertEqual(api.post('/auth/login/', login, content_type='application/json').status_code, 200)

        self.client.post(self.toggle_url(self.target))

        self.assertEqual(api.get('/auth/me/').status_code, 401)  # token issued before deactivation
        self.assertEqual(api.post('/auth/login/', login, content_type='application/json').status_code, 401)

    # --- Delete button (hard delete) ---

    def test_delete_removes_unreferenced_user(self):
        self.target.groups.add(Group.objects.create(name='analysts'))  # owned rows don't block
        url = self.delete_url(self.target)
        self.assertContains(self.client.get(url), 'Are you sure?')
        response = self.client.post(url, {'post': 'yes'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=self.target.pk).exists())

    def test_delete_blocked_while_rows_reference_user(self):
        LogEntry.objects.log_action(
            user_id=self.target.pk, content_type_id=ContentType.objects.get_for_model(User).pk,
            object_id=self.target.pk, object_repr='judy', action_flag=CHANGE,
        )
        url = self.delete_url(self.target)
        page = self.client.get(url)
        self.assertContains(page, 'Cannot delete user')
        self.assertContains(page, '1 log entry referencing')

        response = self.client.post(url, {'post': 'yes'})
        self.assertEqual(response.status_code, 200)  # Django re-renders the "cannot delete" page
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())
        self.assertEqual(LogEntry.objects.filter(user=self.target).count(), 1)

    def test_cannot_delete_own_account(self):
        self.assertEqual(self.client.post(self.delete_url(self.admin_user), {'post': 'yes'}).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.admin_user.pk).exists())

    # --- User list ---

    def _listed(self, query=''):
        changelist = self.client.get(f'/admin/auth/user/{query}').context['cl']
        return {user.username: user.is_active for user in changelist.result_list}

    def test_list_shows_inactive_users_with_active_false(self):
        self.client.post(self.toggle_url(self.target))
        self.assertEqual(self._listed(), {'admin': True, 'judy': False})

    def test_status_filter_narrows_to_active_or_inactive(self):
        self.client.post(self.toggle_url(self.target))
        self.assertEqual(self._listed('?status=active'), {'admin': True})
        self.assertEqual(self._listed('?status=inactive'), {'judy': False})
        self.assertEqual(self._listed('?status=all'), {'admin': True, 'judy': False})

    def test_bulk_actions_are_deactivate_and_activate_only(self):
        html = self.client.get('/admin/auth/user/').content.decode()
        self.assertIn('<option value="deactivate_users">Deactivate selected users</option>', html)
        self.assertIn('<option value="activate_users">Activate selected users</option>', html)
        self.assertNotIn('delete_selected', html)

    def test_bulk_deactivate_skips_own_account(self):
        self.client.post('/admin/auth/user/', {
            'action': 'deactivate_users', '_selected_action': [self.admin_user.pk, self.target.pk],
        })
        self.assertEqual(self._listed(), {'admin': True, 'judy': False})

    def test_bulk_activate(self):
        self.target.is_active = False
        self.target.save()
        self.client.post('/admin/auth/user/', {'action': 'activate_users', '_selected_action': [self.target.pk]})
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)

    def test_other_models_keep_bulk_delete(self):
        from django.contrib import admin
        from django.test import RequestFactory
        from db.models import Security

        request = RequestFactory().get('/admin/db/security/')
        request.user = self.admin_user
        self.assertIn('delete_selected', admin.site._registry[Security].get_actions(request))


class WatchlistItemTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('judy', email='judy@example.com')
        self.aapl = Security.objects.create(ticker='AAPL', name='Apple')

    def test_user_can_watch_many_securities(self):
        goog = Security.objects.create(ticker='GOOG', name='Alphabet')
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        WatchlistItem.objects.create(user=self.user, security=goog)
        self.assertEqual([i.security.ticker for i in self.user.watchlist_items.all()], ['AAPL', 'GOOG'])

    def test_same_security_only_once_per_user(self):
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        with self.assertRaises(IntegrityError), transaction.atomic():
            WatchlistItem.objects.create(user=self.user, security=self.aapl)

    def test_same_ticker_on_another_exchange_is_a_different_security(self):
        other = Security.objects.create(ticker='AAPL', name='Apple', exchange='other')
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        WatchlistItem.objects.create(user=self.user, security=other)
        self.assertEqual(self.user.watchlist_items.count(), 2)

    def test_different_users_can_watch_the_same_security(self):
        bob = User.objects.create_user('bob', email='bob@example.com')
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        WatchlistItem.objects.create(user=bob, security=self.aapl)
        self.assertEqual(self.aapl.watchlist_items.count(), 2)

    def test_delisted_security_can_be_watched(self):
        self.aapl.is_active = False
        self.aapl.save()
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        self.assertEqual(self.user.watchlist_items.count(), 1)

    def test_watched_security_cannot_be_deleted(self):
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        with self.assertRaises(ProtectedError):
            self.aapl.delete()

    def test_items_go_with_their_user(self):
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        self.user.delete()
        self.assertFalse(WatchlistItem.objects.exists())

    def test_admin_blocks_deleting_a_user_with_a_watchlist(self):
        admin_user = User.objects.create_superuser('admin', email='admin@example.com', password='admin-pass')
        self.client.force_login(admin_user)
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        page = self.client.get(f'/admin/auth/user/{self.user.pk}/delete/')
        self.assertContains(page, 'Cannot delete user')
        self.assertContains(page, '1 watchlist item referencing')

    def test_admin_list_page(self):
        admin_user = User.objects.create_superuser('admin', email='admin@example.com', password='admin-pass')
        self.client.force_login(admin_user)
        WatchlistItem.objects.create(user=self.user, security=self.aapl)
        page = self.client.get('/admin/db/watchlistitem/?q=AAPL')
        self.assertContains(page, 'judy')
        self.assertContains(page, 'AAPL')
