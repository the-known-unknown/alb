"""
Market open: keep yesterday's close, then sync tickers (and their prices) for the new day.

Order matters: `record_closes` must run before any new price is saved, while last_price still
holds the previous day's close. Same billed calls as `sync_tickers`; recording closes makes none.

If the worker isn't running at the open, the `schedule` library skips that day's run, so
previous_close stays one day older until the next open. Weekends aren't modeled.
"""
from worker.prices import record_closes
from worker.tasks.sync_tickers import sync_tickers


def open_market(exchange):
    record_closes(exchange)
    sync_tickers(exchange)
