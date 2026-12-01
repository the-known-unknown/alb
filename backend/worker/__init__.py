"""
Background worker: the only part of the system that calls the stock API. One worker per exchange.

For each exchange (see `utils/exchanges.py`):
- at startup and at the exchange's close: `sync_tickers` (ticker list, then all prices once)
- at the exchange's open: `open_market` (keep yesterday's close as previous_close, then sync)
- every 5 seconds: `refresh_prices` (prices for watched tickers)

Started by `python manage.py run_worker --exchange <code>` in its own container
(`<code>-exch-worker`). Run exactly one copy per exchange.
"""
