"""
Django admin for the WatchlistItem model.
"""
from django.contrib import admin
from db.models import WatchlistItem


@admin.register(WatchlistItem)
class WatchlistItemAdmin(admin.ModelAdmin):
    list_display = ['user', 'ticker', 'exchange', 'created_at']
    list_filter = ['security__exchange']
    search_fields = ['user__username', 'security__ticker']
    list_select_related = ['user', 'security']
    # Pick users and securities by ID with a lookup popup instead of loading every row
    # into a dropdown.
    raw_id_fields = ['user', 'security']
    readonly_fields = ['created_at']

    @admin.display(ordering='security__ticker')
    def ticker(self, obj):
        return obj.security.ticker

    @admin.display(ordering='security__exchange')
    def exchange(self, obj):
        return obj.security.exchange
