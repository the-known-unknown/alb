"""
Ticker sync: get the exchange's ticker list, upsert it into Security, and mark tickers that
are no longer listed as inactive. Then, with the table final, fetch prices once for every
active security, so each has a price even before anyone watches it.

Billed API calls per run: one `/tickers/` call, plus one `/prices/` call per 500 active
tickers (plus retries, see `worker.prices`). Only rows that actually change are written, so
`updated_at` moves only for real changes. The ticker changes are written in one transaction,
committed before prices are fetched. If the price fetch fails, the error is logged and the
ticker changes are kept; the next sync or price refresh fills prices in. After the commit, if
anything changed, the exchange's Redis price cache entries are rewritten.
"""
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from db import price_cache
from db.models import Security
from utils.alb_client import AlbertApiError, AlbertClient, AlbertResponseError
from worker.prices import update_prices

logger = logging.getLogger(__name__)


def sync_tickers(exchange, client=None):
    client = client or AlbertClient(settings.ALB_API_KEY)
    listed = client.get_tickers()
    if not listed:
        # Would otherwise mark every security inactive.
        raise AlbertResponseError('/tickers/ returned no tickers; skipping sync.')

    now = timezone.now()
    with transaction.atomic():
        existing = {
            ticker: (name, is_active)
            for ticker, name, is_active in Security.objects.filter(exchange=exchange.code)
            .values_list('ticker', 'name', 'is_active')
        }

        new = [t for t in listed if t not in existing]
        changed = [t for t in listed if t in existing and existing[t] != (listed[t], True)]
        delisted = [t for t, (_, is_active) in existing.items() if is_active and t not in listed]

        upserts = [
            Security(exchange=exchange.code, ticker=t, name=listed[t], is_active=True, updated_at=now)
            for t in new + changed
        ]
        if upserts:
            # Upsert rather than insert/update separately, in case a row appeared since the read.
            # last_price isn't in update_fields, so existing prices are kept.
            Security.objects.bulk_create(
                upserts,
                update_conflicts=True,
                unique_fields=['exchange', 'ticker'],
                update_fields=['name', 'is_active', 'updated_at'],
            )
        if delisted:
            Security.objects.filter(exchange=exchange.code, ticker__in=delisted, is_active=True) \
                .update(is_active=False, updated_at=now)

    if new or changed or delisted:
        # Names and listed status changed in Postgres; the cache must not keep serving the old
        # ones (delisted rows aren't re-fetched by the price step below).
        price_cache.write_exchange(exchange.code)

    logger.info('[%s] sync_tickers: %d listed, %d new, %d updated, %d delisted',
                exchange.code, len(listed), len(new), len(changed), len(delisted))

    active = Security.objects.filter(exchange=exchange.code, is_active=True) \
        .order_by('ticker').values_list('ticker', flat=True)
    try:
        fetched, price_changes = update_prices(exchange, active, client)
    except AlbertApiError as exc:
        logger.error('[%s] sync_tickers: price fetch failed, ticker changes kept: %s', exchange.code, exc)
        return
    logger.info('[%s] sync_tickers: prices: %d fetched, %d changed', exchange.code, fetched, price_changes)
