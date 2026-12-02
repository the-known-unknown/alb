"""
Redis cache of each user's watchlist: which securities, in the order added. No prices; those
come from `db.price_cache`.

    watchlist:3 -> [{"exchange": "casestudy", "ticker": "AAPL", "created_at": "2026-12-01T06:15:47.801618+00:00"}]

- Filled by GET /watchlist/ on a miss; expires after WATCHLIST_TTL_SECONDS.
- Cleared when the user adds or removes a security, so the next read rebuilds it.
- An empty watchlist is cached as [] (a hit), so it doesn't hit Postgres on every poll.
- Redis errors: reads fall back to Postgres; writes and clears are skipped, with a warning.
- Changes made outside the API (admin edits, deleting a user) show up when the entry expires.
"""
import logging

from django.utils.dateparse import parse_datetime

from db import price_cache
from db.models import WatchlistItem
from utils.redis_client import RedisClientError

logger = logging.getLogger(__name__)

WATCHLIST_TTL_SECONDS = 3600


def key(user_id):
    return f'watchlist:{user_id}'


def get_items(user_id):
    """The user's watchlist as [(exchange, ticker, created_at)], in the order added. Cache first."""
    try:
        entries = price_cache.client().get(key(user_id))
    except RedisClientError as exc:
        logger.warning('Watchlist cache read failed, using the database: %s', exc)
        entries = None

    if entries is None:
        entries = _load(user_id)
        try:
            price_cache.client().set(key(user_id), entries, ttl=WATCHLIST_TTL_SECONDS)
        except RedisClientError as exc:
            logger.warning('Watchlist cache write for user %s skipped: %s', user_id, exc)

    return [(e['exchange'], e['ticker'], parse_datetime(e['created_at'])) for e in entries]


def clear(user_id):
    """Drop the user's cached watchlist, so the next read rebuilds it from the database."""
    try:
        price_cache.client().delete(key(user_id))
    except RedisClientError as exc:
        logger.warning('Watchlist cache clear for user %s skipped: %s', user_id, exc)


def _load(user_id):
    rows = (
        WatchlistItem.objects.filter(user_id=user_id)
        .order_by('created_at', 'id')
        .values_list('security__exchange', 'security__ticker', 'created_at')
    )
    return [{'exchange': ex, 'ticker': t, 'created_at': c.isoformat()} for ex, t, c in rows]
