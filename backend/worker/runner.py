"""
The worker loop: runs the ticker sync when the schedule says it's due, then a price refresh,
then waits for the rest of the tick. One job at a time, so they never write to the same rows
concurrently.

The tick is a fixed beat: each tick starts `tick` seconds after the previous one, however long
the jobs took. If a tick overruns (jobs took longer than `tick`), the next starts immediately
and the overrun is logged; ticks are never run in parallel or "caught up".
"""
import logging
import threading
import time

from django.utils import timezone

from worker import tasks

logger = logging.getLogger(__name__)


def run(schedule, tick=5.0, stop=None, max_ticks=None, clock=time.monotonic, now=timezone.now):
    """
    Run until `stop` is set (or `max_ticks` ticks have run, for tests and timing checks).
    """
    stop = stop or threading.Event()
    logger.info('worker started: tick=%.1fs, sync every %s, daily at %s (%s)',
                tick, schedule.interval, [t.strftime('%H:%M') for t in schedule.daily_at] or 'never',
                schedule.tz.key)

    started = clock()
    ticks = 0
    while not stop.is_set():
        tick_start = clock()
        ticks += 1

        reason = schedule.sync_due(now())
        if reason:
            logger.info('tick %d: ticker sync due (%s)', ticks, reason)
            _run_job(tasks.sync_tickers)
            schedule.mark_synced(now())

        _run_job(tasks.refresh_prices)

        elapsed = clock() - tick_start
        drift = tick_start - (started + (ticks - 1) * tick)
        if elapsed > tick:
            logger.warning('tick %d: overran by %.2fs (took %.2fs)', ticks, elapsed - tick, elapsed)
        else:
            logger.info('tick %d: took %.2fs, drift %+.3fs', ticks, elapsed, drift)

        if max_ticks and ticks >= max_ticks:
            break
        # Sleep until the next beat. stop.wait returns early if a shutdown is requested.
        next_tick = started + ticks * tick
        stop.wait(max(0.0, next_tick - clock()))

    logger.info('worker stopped after %d ticks', ticks)
    return ticks


def _run_job(job):
    """Run one job. Log and swallow errors so one failure doesn't stop the loop."""
    try:
        return job()
    except Exception:
        logger.exception('%s failed', job.__name__)
        return None
