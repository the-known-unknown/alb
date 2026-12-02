"""
The worker for one exchange:
- at startup and at the exchange's open: record the closes, then sync tickers (`open_market`).
  Startup does it too so a worker that wasn't running at the open still has a previous close
- at the exchange's close (local time): sync tickers
- every `tick_seconds`: refresh prices. In refresh mode "trading_hours", outside the exchange's
  hours this only logs that it's halted (no API calls). In mode "all" it always runs.

Jobs run one at a time in this thread, so they never write to the same rows at once.
"""
import logging
import threading

import schedule

from worker import tasks

logger = logging.getLogger(__name__)

REFRESH_ALL = 'all'
REFRESH_TRADING_HOURS = 'trading_hours'
REFRESH_MODES = (REFRESH_ALL, REFRESH_TRADING_HOURS)


def build_scheduler(exchange, tick_seconds=5, refresh_mode=REFRESH_ALL):
    if refresh_mode not in REFRESH_MODES:
        raise ValueError(f'Unknown refresh mode {refresh_mode!r}. Use one of: {", ".join(REFRESH_MODES)}')
    scheduler = schedule.Scheduler()
    scheduler.every(tick_seconds).seconds.do(refresh_tick, exchange, refresh_mode)
    for at, job in ((exchange.opens, tasks.open_market), (exchange.closes, tasks.sync_tickers)):
        scheduler.every().day.at(at.strftime('%H:%M'), exchange.timezone).do(run_job, job, exchange)
    return scheduler


def refresh_tick(exchange, refresh_mode, now=None):
    """The 5-second job: refresh prices, unless trading-hours mode says the exchange is closed."""
    if refresh_mode == REFRESH_TRADING_HOURS and not exchange.is_open(now):
        logger.info("[%s] refresh_prices halted outside trading hours, please switch worker mode to 'all'",
                    exchange.code)
        return
    run_job(tasks.refresh_prices, exchange)


def run(exchange, tick_seconds=5, refresh_mode=REFRESH_ALL, stop=None):
    """Run the exchange's worker until `stop` is set."""
    stop = stop or threading.Event()
    scheduler = build_scheduler(exchange, tick_seconds, refresh_mode)
    logger.info('[%s] worker started: refresh mode %r, refresh prices every %ss; '
                'record closes and sync tickers at startup and %s; sync tickers at %s (%s)',
                exchange.code, refresh_mode, tick_seconds, exchange.opens.strftime('%H:%M'),
                exchange.closes.strftime('%H:%M'), exchange.timezone)

    run_job(tasks.open_market, exchange)
    while not stop.is_set():
        scheduler.run_pending()
        stop.wait(min(1, scheduler.idle_seconds or 1))

    logger.info('[%s] worker stopped', exchange.code)


def run_job(job, exchange):
    """Run one job. A failure is logged, not raised, so the worker keeps going."""
    try:
        job(exchange)
    except Exception:
        logger.exception('[%s] %s failed', exchange.code, job.__name__)
