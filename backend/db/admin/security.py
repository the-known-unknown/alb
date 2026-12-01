"""
Django admin for the Security model.
"""
from django.contrib import admin
from db.models import Security


# Create an and admin class for each model you want to be able to access in the Django admin, and register it with
# the admin.site.register() decorator.
@admin.register(Security)
class SecurityAdmin(admin.ModelAdmin):

    # Fields in the list_display list will appear in the Django admin list view.
    # https://docs.djangoproject.com/en/4.2/ref/contrib/admin/#django.contrib.admin.ModelAdmin.list_display
    list_display = [
        'ticker',
        'name',
        'exchange',
        'last_price',
        'previous_close',
        'price_change',
        'is_active',
        'updated_at',
    ]
    list_filter = ['is_active', 'exchange']
    search_fields = ['ticker', 'name']
    # The worker owns these; editing them by hand would be overwritten on the next refresh.
    readonly_fields = ['last_price', 'previous_close', 'price_change', 'created_at', 'updated_at']
