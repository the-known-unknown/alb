"""
Market open (and worker startup): keep the last price as previous_close, then sync tickers
(and their prices).

Order matters: `record_closes` must run before any new price is saved, while last_price still
holds the last price seen before this run. Same billed calls as `sync_tickers`; recording
closes makes none.

Runs at the exchange's open, and also when the worker starts, so a worker that was down at the
open still has a previous close. The cost: a restart during the day restarts the day's change
from the price at the restart (it shows 0.00 and moves from there). Weekends aren't modeled.
"""
from worker.prices import record_closes
from worker.tasks.sync_tickers import sync_tickers


def open_market(exchange):
    record_closes(exchange)
    sync_tickers(exchange)
