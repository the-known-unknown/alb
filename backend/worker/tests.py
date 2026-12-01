"""
Tests for the worker skeleton: the schedule rules and the loop's ordering and timing.
Fake clocks and stub jobs, so nothing sleeps for real and nothing calls the API.
"""
from datetime import datetime, time, timedelta, timezone
from unittest import TestCase, mock

from worker import runner
from worker.schedule import Schedule, parse_times

UTC = timezone.utc


def at(hour, minute=0, day=1):
    """An aware datetime: <hour>:<minute> New York time on 2026-12-<day> (NY is UTC-5 in December)."""
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC) + timedelta(hours=5)


class ScheduleTests(TestCase):
    def test_due_at_startup(self):
        self.assertEqual(Schedule().sync_due(at(10)), 'startup')

    def test_due_after_interval(self):
        s = Schedule(interval=timedelta(hours=1))
        s.mark_synced(at(10))
        self.assertIsNone(s.sync_due(at(10, 59)))
        self.assertEqual(s.sync_due(at(11)), 'interval')

    def test_no_interval(self):
        s = Schedule(interval=None)
        s.mark_synced(at(10))
        self.assertIsNone(s.sync_due(at(23)))

    def test_due_after_daily_time_passes(self):
        s = Schedule(interval=None, daily_at=[time(16, 15)])
        s.mark_synced(at(16, 0))
        self.assertIsNone(s.sync_due(at(16, 14)))
        self.assertEqual(s.sync_due(at(16, 15)), 'daily 16:15')
        s.mark_synced(at(16, 15))
        self.assertIsNone(s.sync_due(at(16, 20)))  # only once per day

    def test_daily_time_missed_while_down_runs_on_next_check(self):
        s = Schedule(interval=None, daily_at=[time(16, 15)])
        s.mark_synced(at(15, 0))
        self.assertEqual(s.sync_due(at(9, 0, day=2)), 'daily 16:15')

    def test_daily_time_uses_configured_timezone(self):
        s = Schedule(interval=None, daily_at=[time(16, 15)], tz='America/New_York')
        s.mark_synced(datetime(2026, 12, 1, 21, 0, tzinfo=UTC))   # 16:00 New York
        self.assertIsNone(s.sync_due(datetime(2026, 12, 1, 21, 14, tzinfo=UTC)))
        self.assertEqual(s.sync_due(datetime(2026, 12, 1, 21, 15, tzinfo=UTC)), 'daily 16:15')

    def test_parse_times(self):
        self.assertEqual(parse_times('16:15, 09:00'), (time(16, 15), time(9, 0)))
        self.assertEqual(parse_times(''), ())


class FakeClock:
    """Monotonic clock that only moves when jobs 'work' or the loop 'sleeps'."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeStop:
    """Stands in for threading.Event: wait() advances the fake clock instead of sleeping."""

    def __init__(self, clock):
        self.clock = clock
        self.waits = []

    def is_set(self):
        return False

    def wait(self, seconds):
        self.waits.append(round(seconds, 3))
        self.clock.t += seconds


class RunnerTests(TestCase):
    def run_loop(self, sync_seconds=1.0, refresh_seconds=0.4, ticks=4, tick=5.0, sync_every=None):
        clock = FakeClock()
        calls = []

        def fake_sync():
            calls.append(('sync', round(clock.t, 3)))
            clock.t += sync_seconds

        def fake_refresh():
            calls.append(('refresh', round(clock.t, 3)))
            clock.t += refresh_seconds

        fake_sync.__name__, fake_refresh.__name__ = 'sync_tickers', 'refresh_prices'
        schedule = Schedule(interval=timedelta(seconds=sync_every) if sync_every else None)
        stop = FakeStop(clock)
        wall = lambda: datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=clock.t)
        with mock.patch.object(runner.tasks, 'sync_tickers', fake_sync), \
                mock.patch.object(runner.tasks, 'refresh_prices', fake_refresh), \
                self.assertLogs('worker', level='INFO') as logs:
            runner.run(schedule, tick=tick, stop=stop, max_ticks=ticks, clock=clock, now=wall)
        return calls, stop.waits, logs.output

    def test_sync_runs_first_then_refresh_every_tick(self):
        calls, _, _ = self.run_loop(ticks=3)
        self.assertEqual([name for name, _ in calls], ['sync', 'refresh', 'refresh', 'refresh'])

    def test_ticks_start_on_a_fixed_beat(self):
        calls, waits, _ = self.run_loop(ticks=4)
        refresh_starts = [t for name, t in calls if name == 'refresh']
        # Tick 1 refreshes after the 1s sync; later ticks start exactly every 5s.
        self.assertEqual(refresh_starts, [1.0, 5.0, 10.0, 15.0])
        self.assertEqual(waits, [3.6, 4.6, 4.6])  # sleep only for what's left of each tick

    def test_interval_sync_runs_on_the_first_tick_after_it_becomes_due(self):
        # The interval counts from when the last sync finished (t=1s, after the 1s sync), so a
        # 10s interval is due at t=11s and runs on the next tick, at t=15s.
        calls, _, _ = self.run_loop(ticks=4, sync_every=10)
        syncs = [t for name, t in calls if name == 'sync']
        self.assertEqual(syncs, [0.0, 15.0])

    def test_overrun_starts_next_tick_immediately_and_is_logged(self):
        _, waits, logs = self.run_loop(refresh_seconds=6.0, ticks=3)
        self.assertEqual(waits, [0.0, 0.0])
        self.assertTrue(any('overran' in line for line in logs))

    def test_job_failure_is_logged_and_loop_continues(self):
        clock = FakeClock()
        refreshes = []

        def boom():
            raise RuntimeError('API down')

        def fake_refresh():
            refreshes.append(clock.t)

        boom.__name__, fake_refresh.__name__ = 'sync_tickers', 'refresh_prices'
        with mock.patch.object(runner.tasks, 'sync_tickers', boom), \
                mock.patch.object(runner.tasks, 'refresh_prices', fake_refresh), \
                self.assertLogs('worker', level='ERROR') as logs:
            runner.run(Schedule(interval=None), tick=5, stop=FakeStop(clock), max_ticks=2,
                       clock=clock, now=lambda: datetime(2026, 12, 1, tzinfo=UTC))
        self.assertEqual(len(refreshes), 2)
        self.assertIn('sync_tickers failed', logs.output[0])
