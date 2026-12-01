"""
Redis cache of security prices, in front of Postgres (the source of truth).

One entry per security, keyed by exchange and ticker:

    security:casestudy:AAPL -> {"id": 12, "ticker": "AAPL", "name": "Apple", "exchange": "casestudy",
                                "last_price": "352.1600", "previous_close": "351.2400",
                                "is_active": true}

- Written by the worker (`worker.prices`) after every price write to Postgres, and by
  `get_securities` on a cache miss. Entries expire after PRICE_TTL_SECONDS.
- Read by the API (`GET /watchlist/`) through `get_securities`: one MGET for all the
  securities asked for; misses are loaded from Postgres in one query and written back.
- Prices are stored as strings with all 4 decimals, so they stay exact.
- If Redis is unavailable, reads fall back to Postgres and writes are skipped, with a
  warning. The cache is never required for correctness.
"""
import logging
from decimal import Decimal

from django.conf import settings

from db.models import Security
from utils.redis_client import RedisClient, RedisClientError

logger = logging.getLogger(__name__)

PRICE_TTL_SECONDS = 600

_client = None


def client():
    """The shared Redis client, created on first use from settings.REDIS_URL."""
    global _client
    if _client is None:
        _client = RedisClient(settings.REDIS_URL, prefix=settings.REDIS_KEY_PREFIX)
    return _client


def key(exchange, ticker):
    return f'security:{exchange}:{ticker}'


def to_entry(security):
    return {
        'id': security.pk,
        'ticker': security.ticker,
        'name': security.name,
        'exchange': security.exchange,
        'last_price': _money(security.last_price),
        'previous_close': _money(security.previous_close),
        'is_active': security.is_active,
    }


def from_entry(entry):
    """An unsaved Security built from a cache entry, so callers can treat both sources alike."""
    return Security(
        pk=entry['id'],
        ticker=entry['ticker'],
        name=entry['name'],
        exchange=entry['exchange'],
        last_price=_decimal(entry['last_price']),
        previous_close=_decimal(entry['previous_close']),
        is_active=entry['is_active'],
    )


def write(securities):
    """Write these securities' entries in one round trip. Skipped (with a warning) if Redis is down."""
    entries = {key(s.exchange, s.ticker): to_entry(s) for s in securities}
    if not entries:
        return
    try:
        client().set_many(entries, ttl=PRICE_TTL_SECONDS)
    except RedisClientError as exc:
        logger.warning('Price cache write of %d securities skipped: %s', len(entries), exc)


def write_exchange(exchange_code):
    """Rewrite every security on an exchange (used after bulk UPDATEs that don't return rows)."""
    write(Security.objects.filter(exchange=exchange_code))


def get_securities(pairs):
    """
    Securities for (exchange, ticker) pairs, cache first. Returns {(exchange, ticker): Security}.

    One MGET for all pairs; misses are loaded from Postgres in one query and written back.
    Pairs that don't exist in Postgres either are left out.
    """
    pairs = list(dict.fromkeys(pairs))
    if not pairs:
        return {}

    try:
        cached = client().get_many([key(*p) for p in pairs])
    except RedisClientError as exc:
        logger.warning('Price cache read failed, using the database: %s', exc)
        cached = {}

    found = {}
    for pair in pairs:
        entry = cached.get(key(*pair))
        if entry is not None:
            found[pair] = from_entry(entry)

    missing = [p for p in pairs if p not in found]
    if missing:
        loaded = _load(missing)
        write(loaded)
        found.update({(s.exchange, s.ticker): s for s in loaded})
    return found


def _load(pairs):
    by_exchange = {}
    for exchange, ticker in pairs:
        by_exchange.setdefault(exchange, []).append(ticker)
    rows = []
    for exchange, tickers in by_exchange.items():
        rows.extend(Security.objects.filter(exchange=exchange, ticker__in=tickers))
    return rows


def _money(value):
    return None if value is None else str(value)


def _decimal(value):
    return None if value is None else Decimal(value)
