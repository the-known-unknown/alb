"""
WatchlistItem model: one security on one user's watchlist.

Each user has a single watchlist: their rows in this table. A user can watch many securities,
but each security only once. Securities are unique per (exchange, ticker), so the same symbol
on another exchange is a different security and can be watched separately.

Delisted securities (`Security.is_active=False`) stay on watchlists; the API decides whether
to show them.
"""

from django.conf import settings
from django.db import models


class WatchlistItem(models.Model):

    # The unique (user, security) index below also serves "this user's watchlist" lookups,
    # so the column doesn't need its own index.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='watchlist_items',
        db_index=False,
    )

    # Keeps its own index: the price refresh asks which securities are watched by anyone.
    # PROTECT: a watched security can't be deleted (the worker never deletes; it delists).
    security = models.ForeignKey(
        'db.Security',
        on_delete=models.PROTECT,
        related_name='watchlist_items',
    )

    # When the user added it; orders the watchlist. Rows are added or removed, never edited.
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['user', 'created_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'security'], name='watchlistitem_unique_user_security'),
        ]

    def __str__(self):
        return f'{self.user} watches {self.security}'
