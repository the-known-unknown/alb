from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from unittest import TestCase, mock

from django.test import TestCase as DBTestCase

from db.models import Security
from utils.alb_client import AlbertApiError, AlbertUnavailableError
from worker import runner
from worker.exchanges import EXCHANGES, Exchange, get_exchange
from worker.tasks import sync_tickers

EXCHANGE = Exchange(code='test', timezone='America/New_York', opens=time(9, 0), closes=time(16, 30))


def ny(hour, minute=0):
    """<hour>:<minute> New York time on 2026-12-01 (New York is UTC-5 in December)."""
    return datetime(2026, 12, 1, hour, minute, tzinfo=timezone.utc) + timedelta(hours=5)


class ExchangeTests(TestCase):
    def test_casestudy_hours(self):
        casestudy = get_exchange('casestudy')
        self.assertEqual((casestudy.opens, casestudy.closes), (time(9, 0), time(16, 30)))
        self.assertEqual(casestudy.timezone, 'America/New_York')

    def test_unknown_exchange(self):
        with self.assertRaises(ValueError):
            get_exchange('nope')

    def test_codes_match_keys(self):
        for code, exchange in EXCHANGES.items():
            self.assertEqual(code, exchange.code)

    def test_is_open_between_open_and_close_local_time(self):
        self.assertFalse(EXCHANGE.is_open(ny(8, 59)))
        self.assertTrue(EXCHANGE.is_open(ny(9, 0)))
        self.assertTrue(EXCHANGE.is_open(ny(16, 29)))
        self.assertFalse(EXCHANGE.is_open(ny(16, 30)))
        self.assertFalse(EXCHANGE.is_open(ny(23, 0)))


class SchedulerTests(TestCase):
    @staticmethod
    def name(job):
        """The scheduled function's name: refresh_tick, or the task run_job wraps (sync_tickers)."""
        func = job.job_func.func
        return job.job_func.args[0].__name__ if func is runner.run_job else func.__name__

    def jobs(self):
        return {(self.name(job), job.interval, job.unit, str(job.at_time))
                for job in runner.build_scheduler(EXCHANGE, tick_seconds=5).jobs}

    def test_refresh_every_tick_and_sync_at_open_and_close(self):
        self.assertEqual(self.jobs(), {
            ('refresh_tick', 5, 'seconds', 'None'),
            ('sync_tickers', 1, 'days', '09:00:00'),
            ('sync_tickers', 1, 'days', '16:30:00'),
        })

    def test_refresh_job_carries_the_mode(self):
        scheduler = runner.build_scheduler(EXCHANGE, refresh_mode=runner.REFRESH_TRADING_HOURS)
        refresh = next(j for j in scheduler.jobs if j.unit == 'seconds')
        self.assertEqual(refresh.job_func.args, (EXCHANGE, runner.REFRESH_TRADING_HOURS))

    def test_sync_times_use_exchange_timezone(self):
        daily = [j for j in runner.build_scheduler(EXCHANGE).jobs if j.unit == 'days']
        self.assertEqual({str(j.at_time_zone) for j in daily}, {'America/New_York'})

    def test_rejects_unknown_refresh_mode(self):
        with self.assertRaises(ValueError):
            runner.build_scheduler(EXCHANGE, refresh_mode='sometimes')


class RefreshModeTests(TestCase):
    def tick(self, mode, now):
        refresh = mock.Mock(__name__='refresh_prices')
        with mock.patch.object(runner.tasks, 'refresh_prices', refresh), \
                self.assertLogs('worker', level='INFO') as logs:
            runner.refresh_tick(EXCHANGE, mode, now=now)
            runner.logger.info('-')  # assertLogs needs at least one record
        return refresh, logs.output

    def test_all_mode_refreshes_any_time(self):
        for now in (ny(3), ny(12), ny(22)):
            refresh, _ = self.tick(runner.REFRESH_ALL, now)
            refresh.assert_called_once_with(EXCHANGE)

    def test_trading_hours_mode_refreshes_while_open(self):
        refresh, logs = self.tick(runner.REFRESH_TRADING_HOURS, ny(12))
        refresh.assert_called_once_with(EXCHANGE)
        self.assertFalse(any('halted' in line for line in logs))

    def test_trading_hours_mode_halts_and_logs_while_closed(self):
        for now in (ny(8, 59), ny(16, 30), ny(23)):
            refresh, logs = self.tick(runner.REFRESH_TRADING_HOURS, now)
            refresh.assert_not_called()
            self.assertIn(
                "[test] refresh_prices halted outside trading hours, please switch worker mode to 'all'",
                logs[0],
            )


class RunTests(TestCase):
    def test_syncs_at_startup_then_runs_scheduled_jobs_until_stopped(self):
        calls = []
        stop = mock.Mock()
        stop.is_set.side_effect = [False, False, True]  # two loop passes, then stop
        scheduler = mock.Mock(jobs=[], idle_seconds=0.5)
        scheduler.run_pending.side_effect = lambda: calls.append('run_pending')

        with mock.patch.object(runner, 'build_scheduler', return_value=scheduler), \
                mock.patch.object(runner.tasks, 'sync_tickers', lambda ex: calls.append('sync')):
            runner.run(EXCHANGE, stop=stop)

        self.assertEqual(calls, ['sync', 'run_pending', 'run_pending'])
        self.assertEqual(stop.wait.call_args_list, [mock.call(0.5)] * 2)

    def test_failed_job_is_logged_not_raised(self):
        def boom(exchange):
            raise RuntimeError('API down')

        with self.assertLogs('worker', level='ERROR') as logs:
            runner.run_job(boom, EXCHANGE)
        self.assertIn('[test] boom failed', logs.output[0])


class SyncTickersTests(DBTestCase):
    """The Albert client is mocked: no billed API calls."""

    def sync(self, tickers):
        client = mock.Mock()
        client.get_tickers.return_value = tickers
        with self.assertLogs('worker', level='INFO') as logs:
            sync_tickers(EXCHANGE, client=client)
        client.get_tickers.assert_called_once_with()
        client.get_prices.assert_not_called()
        return logs.output[-1]

    def rows(self):
        return {s.ticker: (s.name, s.is_active) for s in Security.objects.filter(exchange='test')}

    def test_inserts_new_tickers(self):
        log = self.sync({'AAPL': 'Apple', 'BRK.B': 'Berkshire Hathaway'})
        self.assertEqual(self.rows(), {'AAPL': ('Apple', True), 'BRK.B': ('Berkshire Hathaway', True)})
        self.assertIn('[test] sync_tickers: 2 listed, 2 new, 0 updated, 0 delisted', log)
        self.assertIsNone(Security.objects.get(ticker='AAPL').last_price)

    def test_updates_names_reactivates_and_delists(self):
        Security.objects.create(exchange='test', ticker='AAPL', name='Apple')
        Security.objects.create(exchange='test', ticker='GOOG', name='Old name')
        Security.objects.create(exchange='test', ticker='ATVI', name='Activision', is_active=False)
        Security.objects.create(exchange='test', ticker='WBD', name='Warner')

        log = self.sync({'AAPL': 'Apple', 'GOOG': 'Alphabet', 'ATVI': 'Activision'})

        self.assertEqual(self.rows(), {
            'AAPL': ('Apple', True),
            'GOOG': ('Alphabet', True),
            'ATVI': ('Activision', True),
            'WBD': ('Warner', False),
        })
        self.assertIn('3 listed, 0 new, 2 updated, 1 delisted', log)

    def test_writes_only_changed_rows_and_keeps_prices(self):
        unchanged = Security.objects.create(exchange='test', ticker='AAPL', name='Apple',
                                            last_price=Decimal('352.16'))
        renamed = Security.objects.create(exchange='test', ticker='GOOG', name='Old name',
                                          last_price=Decimal('0.4619'))

        log = self.sync({'AAPL': 'Apple', 'GOOG': 'Alphabet'})

        unchanged_after = Security.objects.get(pk=unchanged.pk)
        renamed_after = Security.objects.get(pk=renamed.pk)
        self.assertEqual(unchanged_after.updated_at, unchanged.updated_at)
        self.assertGreater(renamed_after.updated_at, renamed.updated_at)
        self.assertEqual(unchanged_after.last_price, Decimal('352.16'))
        self.assertEqual(renamed_after.last_price, Decimal('0.4619'))
        self.assertIn('0 new, 1 updated, 0 delisted', log)

    def test_already_inactive_ticker_is_not_rewritten(self):
        gone = Security.objects.create(exchange='test', ticker='WBD', name='Warner', is_active=False)
        log = self.sync({'AAPL': 'Apple'})
        self.assertEqual(Security.objects.get(pk=gone.pk).updated_at, gone.updated_at)
        self.assertIn('1 new, 0 updated, 0 delisted', log)

    def test_only_touches_its_own_exchange(self):
        other = Security.objects.create(exchange='other', ticker='AAPL', name='Apple elsewhere')
        self.sync({'GOOG': 'Alphabet'})
        other.refresh_from_db()
        self.assertEqual((other.name, other.is_active), ('Apple elsewhere', True))

    def test_empty_response_is_an_error_and_writes_nothing(self):
        Security.objects.create(exchange='test', ticker='AAPL', name='Apple')
        client = mock.Mock()
        client.get_tickers.return_value = {}
        with self.assertRaises(AlbertApiError):
            sync_tickers(EXCHANGE, client=client)
        self.assertEqual(self.rows(), {'AAPL': ('Apple', True)})

    def test_api_error_writes_nothing(self):
        Security.objects.create(exchange='test', ticker='AAPL', name='Apple')
        client = mock.Mock()
        client.get_tickers.side_effect = AlbertUnavailableError('down')
        with self.assertRaises(AlbertUnavailableError):
            sync_tickers(EXCHANGE, client=client)
        self.assertEqual(self.rows(), {'AAPL': ('Apple', True)})

    def test_failure_midway_rolls_back(self):
        Security.objects.create(exchange='test', ticker='WBD', name='Warner')
        client = mock.Mock()
        client.get_tickers.return_value = {'AAPL': 'Apple'}
        with mock.patch('django.db.models.query.QuerySet.update', side_effect=RuntimeError('db')), \
                self.assertRaises(RuntimeError):
            sync_tickers(EXCHANGE, client=client)
        self.assertEqual(self.rows(), {'WBD': ('Warner', True)})
