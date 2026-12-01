"""
Ticker sync: get the exchange's ticker list, upsert it into Security, and mark tickers that
are no longer listed as inactive. No prices.

One billed API call (`/tickers/`) per run. Only rows that actually change are written, so
`updated_at` moves only for real changes. Everything is written in one transaction.
"""
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from db.models import Security
from utils.alb_client import AlbertClient, AlbertResponseError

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

    logger.info('[%s] sync_tickers: %d listed, %d new, %d updated, %d delisted',
                exchange.code, len(listed), len(new), len(changed), len(delisted))
