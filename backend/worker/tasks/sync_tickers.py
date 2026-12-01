"""
Ticker sync: get the exchange's ticker list, upsert it into Security, and mark tickers that
are no longer listed as inactive. No prices.

STUB: logs only. To be filled in.
"""
import logging

logger = logging.getLogger(__name__)


def sync_tickers(exchange):
    logger.info('[%s] sync_tickers (stub)', exchange.code)
