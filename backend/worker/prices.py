"""
Fetch prices from the Albert API and save the ones that changed. Shared by the worker's tasks.

- One billed call per `client.batch_size` tickers (today's 99 fit in one).
- A batch that fails with a possibly temporary error (timeout, network, 429, 5xx) is retried
  up to RETRY_ATTEMPTS times in total, waiting RETRY_WAIT_SECONDS between tries. Each retry is
  another billed call. Other errors (bad key, unknown ticker, malformed response) won't be
  fixed by trying again, so they're raised straight away.
- Each batch is saved as soon as it arrives, so a later failing batch doesn't waste the calls
  already made.
- Only rows whose price changed are written, with `updated_at` set (bulk writes skip auto_now).
  A null price from the API is saved as null ("no price").
- Each written price also records `price_change` (new minus old), or null when either is null.
"""
import logging
import time
from decimal import Decimal

from django.utils import timezone

from db.models import Security
from utils.alb_client import AlbertUnavailableError

logger = logging.getLogger(__name__)

RETRY_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 1

# Security.last_price has 4 decimal places. Rounding before comparing means a price with more
# decimals isn't seen as "changed" (and rewritten) on every fetch.
PRICE_PLACES = Decimal('0.0001')


def update_prices(exchange, tickers, client):
    """
    Fetch prices for `tickers` on `exchange` and save the changes. Returns (fetched, changed).
    Raises the client's error if a batch still fails after its retries.
    """
    tickers = list(dict.fromkeys(tickers))
    fetched = changed = 0
    for start in range(0, len(tickers), client.batch_size):
        prices = _get_prices_with_retry(exchange, client, tickers[start:start + client.batch_size])
        fetched += len(prices)
        changed += _save_changed(exchange, prices)
    return fetched, changed


def _get_prices_with_retry(exchange, client, tickers):
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            return client.get_prices(tickers)
        except AlbertUnavailableError as exc:
            if attempt == RETRY_ATTEMPTS:
                raise
            logger.warning('[%s] price fetch failed (attempt %d of %d), retrying in %ss: %s',
                           exchange.code, attempt, RETRY_ATTEMPTS, RETRY_WAIT_SECONDS, exc)
            time.sleep(RETRY_WAIT_SECONDS)


def _save_changed(exchange, prices):
    now = timezone.now()
    rows = Security.objects.filter(exchange=exchange.code, ticker__in=prices) \
        .only('id', 'ticker', 'last_price', 'price_change')
    updates = []
    for row in rows:
        price = prices[row.ticker]
        if price is not None:
            price = price.quantize(PRICE_PLACES)
        if price != row.last_price:
            row.price_change = None if price is None or row.last_price is None else price - row.last_price
            row.last_price = price
            row.updated_at = now
            updates.append(row)
    Security.objects.bulk_update(updates, ['last_price', 'price_change', 'updated_at'])
    return len(updates)
