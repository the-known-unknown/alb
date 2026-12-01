"""
Price refresh: update prices for the exchange's active tickers that are in at least one watchlist.

STUB: logs only. To be filled in.
"""
import logging

logger = logging.getLogger(__name__)


def refresh_prices(exchange):
    logger.info('[%s] refresh_prices (stub)', exchange.code)
