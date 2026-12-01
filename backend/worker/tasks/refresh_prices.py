"""
Price refresh: update prices for the exchange's active tickers that are in at least one watchlist.

Runs every few seconds (see `worker.runner`). Each watched ticker is fetched once, however
many users watch it, so billed calls depend on distinct watched tickers, not users: one
`/prices/` call per 500 of them (plus retries, see `worker.prices`), and none when nothing is
watched. Saving only changed prices, null prices and `price_change` are handled by
`worker.prices.update_prices`. A failure is raised; the runner logs it and the next tick
tries again.
"""
import logging

from django.conf import settings
from django.db.models import Exists, OuterRef

from db.models import Security, WatchlistItem
from utils.alb_client import AlbertClient
from worker.prices import update_prices

logger = logging.getLogger(__name__)


def refresh_prices(exchange, client=None):
    # EXISTS stops at the first watchlist row per security (via the security_id index), so it
    # stays cheap however many users watch each ticker.
    watched = Security.objects.filter(
        Exists(WatchlistItem.objects.filter(security=OuterRef('pk'))),
        exchange=exchange.code,
        is_active=True,
    ).order_by('ticker').values_list('ticker', flat=True)
    tickers = list(watched)

    if not tickers:
        logger.info('[%s] refresh_prices: nothing watched, no API call', exchange.code)
        return

    _, changed = update_prices(exchange, tickers, client or AlbertClient(settings.ALB_API_KEY))
    logger.info('[%s] refresh_prices: %d watched, %d changed', exchange.code, len(tickers), changed)
