"""
Security model: a single stock market security (stock or ETF).

Rows are created and kept up to date by the background worker (`backend/worker`):
- the ticker sync inserts new tickers, updates names (and reactivates relisted tickers), and
  marks tickers that are no longer listed as inactive (`is_active=False`). It never touches
  prices. Rows are never deleted;
- the price refresh updates `last_price` every few seconds, only for prices that changed,
  and records the move in `price_change`.
"""

from django.db import models


class Security(models.Model):
    """
    Represents a Stock or ETF trading in the US stock market, i.e. Apple,
    Google, SPDR S&P 500 ETF Trust, etc.
    """

    # The security's ticker (e.g. NFLX). Unique per exchange (see Meta); the worker upserts on
    # (exchange, ticker).
    ticker = models.TextField()

    # The security's name (e.g. Netflix Inc)
    name = models.TextField()

    # Where the security trades. Everything comes from the case study API for now; kept as a
    # column so other exchanges can be added later.
    exchange = models.TextField(default='casestudy')

    # Latest known price. Null when the API has no price for a listed ticker (e.g. ATVI).
    # 4 decimal places: the API returns prices like 0.4619.
    last_price = models.DecimalField(null=True, blank=True, decimal_places=4, max_digits=14)

    # Signed change from the previous price to last_price (e.g. -1.2500). Only set when the
    # price changes, so it's the move from the last *different* price and stays until the next
    # move. Null when either price is null (nothing to compare with).
    price_change = models.DecimalField(null=True, blank=True, decimal_places=4, max_digits=14)

    # False once the ticker is no longer listed (delisted). Kept so watchlists can still show it.
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    # Set automatically by save(). Bulk writes skip auto_now, so the worker sets it explicitly
    # on the rows it changes. It only moves when a row actually changes.
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['exchange', 'ticker']
        verbose_name_plural = 'securities'
        constraints = [
            # The same symbol may list on different exchanges, but only once per exchange.
            # Its index (exchange, ticker) also serves lookups by exchange.
            models.UniqueConstraint(fields=['exchange', 'ticker'], name='security_unique_exchange_ticker'),
        ]
        indexes = [
            # Lookups by ticker alone, e.g. search and the watchlist's "add by ticker".
            models.Index(fields=['ticker'], name='security_ticker_idx'),
        ]

    def __str__(self):
        return f'{self.ticker} ({self.exchange})'
