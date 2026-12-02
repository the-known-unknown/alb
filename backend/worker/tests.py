import sys
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from unittest import TestCase, mock

from django.contrib.auth.models import User
from django.test import TestCase as DBTestCase

from db import price_cache
from db.models import Security, WatchlistItem
from db.tests_support import FakeRedisMixin
from utils.alb_client import (
    AlbertApiError,
    AlbertAuthError,
    AlbertInvalidTickerError,
    AlbertResponseError,
    AlbertUnavailableError,
)
from worker import prices, runner
from utils.exchanges import Exchange
from worker.tasks import open_market, refresh_prices, sync_tickers

EXCHANGE = Exchange(code='test', timezone='America/New_York', opens=time(9, 0), closes=time(16, 30))


def ny(hour, minute=0):
    """<hour>:<minute> New York time on 2026-12-01 (New York is UTC-5 in December)."""
    return datetime(2026, 12, 1, hour, minute, tzinfo=timezone.utc) + timedelta(hours=5)



class SchedulerTests(TestCase):
    @staticmethod
    def name(job):
        """The scheduled function's name: refresh_tick, or the task run_job wraps."""
        func = job.job_func.func
        return job.job_func.args[0].__name__ if func is runner.run_job else func.__name__

    def jobs(self):
        return {(self.name(job), job.interval, job.unit, str(job.at_time))
                for job in runner.build_scheduler(EXCHANGE, tick_seconds=5).jobs}

    def test_refresh_every_tick_open_market_at_open_and_sync_at_close(self):
        self.assertEqual(self.jobs(), {
            ('refresh_tick', 5, 'seconds', 'None'),
            ('open_market', 1, 'days', '09:00:00'),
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
    def test_records_closes_and_syncs_at_startup_then_runs_scheduled_jobs_until_stopped(self):
        calls = []
        stop = mock.Mock()
        stop.is_set.side_effect = [False, False, True]  # two loop passes, then stop
        scheduler = mock.Mock(jobs=[], idle_seconds=0.5)
        scheduler.run_pending.side_effect = lambda: calls.append('run_pending')

        with mock.patch.object(runner, 'build_scheduler', return_value=scheduler), \
                mock.patch.object(runner.tasks, 'open_market', lambda ex: calls.append('open_market')), \
                mock.patch.object(runner.tasks, 'sync_tickers', lambda ex: calls.append('sync')):
            runner.run(EXCHANGE, stop=stop)

        self.assertEqual(calls, ['open_market', 'run_pending', 'run_pending'])
        self.assertEqual(stop.wait.call_args_list, [mock.call(0.5)] * 2)

    def test_failed_job_is_logged_not_raised(self):
        def boom(exchange):
            raise RuntimeError('API down')

        with self.assertLogs('worker', level='ERROR') as logs:
            runner.run_job(boom, EXCHANGE)
        self.assertIn('[test] boom failed', logs.output[0])


def fake_client(tickers=None, prices=None, batch_size=500):
    """A mocked Albert client: no billed API calls. get_prices answers from `prices`."""
    client = mock.Mock(batch_size=batch_size)
    client.get_tickers.return_value = tickers or {}
    prices = prices or {}
    client.get_prices.side_effect = lambda symbols: {s: prices.get(s) for s in symbols if s in prices}
    return client


class SyncTickersTests(DBTestCase):
    """Ticker step of the sync. The Albert client is mocked: no billed API calls."""

    def sync(self, tickers):
        client = fake_client(tickers)
        with self.assertLogs('worker', level='INFO') as logs:
            sync_tickers(EXCHANGE, client=client)
        client.get_tickers.assert_called_once_with()
        return next(line for line in logs.output if 'listed' in line)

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


class SyncTickersPriceStepTests(DBTestCase):
    """Price step of the sync: runs after the ticker table is final. Mocked client."""

    def test_fetches_prices_once_for_all_active_tickers_after_the_ticker_step(self):
        Security.objects.create(exchange='test', ticker='WBD', name='Warner')  # delisted by this sync
        Security.objects.create(exchange='test', ticker='OLD', name='Old', is_active=False)
        client = fake_client({'AAPL': 'Apple', 'GOOG': 'Alphabet'},
                             {'AAPL': Decimal('352.16'), 'GOOG': Decimal('193.62')})

        with self.assertLogs('worker', level='INFO') as logs:
            sync_tickers(EXCHANGE, client=client)

        client.get_prices.assert_called_once_with(['AAPL', 'GOOG'])  # active only, new ones included
        self.assertEqual(Security.objects.get(ticker='AAPL').last_price, Decimal('352.16'))
        self.assertIn('[test] sync_tickers: prices: 2 fetched, 2 changed', logs.output[-1])

    def test_price_failure_is_logged_and_ticker_changes_are_kept(self):
        client = fake_client({'AAPL': 'Apple'})
        client.get_prices.side_effect = AlbertAuthError('bad key')

        with self.assertLogs('worker', level='INFO') as logs:
            sync_tickers(EXCHANGE, client=client)  # doesn't raise

        self.assertTrue(Security.objects.filter(exchange='test', ticker='AAPL', is_active=True).exists())
        self.assertIn('[test] sync_tickers: price fetch failed, ticker changes kept: bad key', logs.output[-1])

    def test_ticker_failure_skips_the_price_step(self):
        client = fake_client()  # empty /tickers/ response
        with self.assertRaises(AlbertApiError):
            sync_tickers(EXCHANGE, client=client)
        client.get_prices.assert_not_called()


@mock.patch.object(prices.time, 'sleep')
class UpdatePricesTests(DBTestCase):
    """The shared price saver. Mocked client; sleep patched out."""

    def setUp(self):
        self.aapl = Security.objects.create(exchange='test', ticker='AAPL', name='Apple',
                                            last_price=Decimal('352.16'))
        self.goog = Security.objects.create(exchange='test', ticker='GOOG', name='Alphabet',
                                            last_price=Decimal('193.62'))
        self.atvi = Security.objects.create(exchange='test', ticker='ATVI', name='Activision',
                                            last_price=Decimal('80.0000'))

    def price(self, security):
        return Security.objects.get(pk=security.pk).last_price

    def test_writes_only_changed_prices_and_null_clears(self, sleep):
        client = fake_client(prices={'AAPL': Decimal('352.16'), 'GOOG': Decimal('200.5'), 'ATVI': None})
        self.assertEqual(prices.update_prices(EXCHANGE, ['AAPL', 'GOOG', 'ATVI'], client), (3, 2))

        self.assertEqual(Security.objects.get(pk=self.aapl.pk).updated_at, self.aapl.updated_at)
        self.assertGreater(Security.objects.get(pk=self.goog.pk).updated_at, self.goog.updated_at)
        self.assertEqual(self.price(self.goog), Decimal('200.5'))
        self.assertIsNone(self.price(self.atvi))

    def test_price_writes_leave_previous_close_alone(self, sleep):
        Security.objects.filter(pk=self.goog.pk).update(previous_close=Decimal('190'))
        prices.update_prices(EXCHANGE, ['GOOG'], fake_client(prices={'GOOG': Decimal('192.37')}))
        goog = Security.objects.get(pk=self.goog.pk)
        self.assertEqual((goog.last_price, goog.previous_close), (Decimal('192.37'), Decimal('190')))
        self.assertEqual(goog.price_change, Decimal('2.37'))

    def test_rounds_to_four_places_before_comparing(self, sleep):
        client = fake_client(prices={'AAPL': Decimal('352.160049')})
        self.assertEqual(prices.update_prices(EXCHANGE, ['AAPL'], client), (1, 0))

    def test_only_touches_its_own_exchange(self, sleep):
        other = Security.objects.create(exchange='other', ticker='AAPL', name='Apple', last_price=Decimal('1'))
        prices.update_prices(EXCHANGE, ['AAPL'], fake_client(prices={'AAPL': Decimal('9')}))
        self.assertEqual(self.price(other), Decimal('1'))

    def test_no_tickers_makes_no_call(self, sleep):
        client = fake_client()
        self.assertEqual(prices.update_prices(EXCHANGE, [], client), (0, 0))
        client.get_prices.assert_not_called()

    def test_one_call_per_batch_each_saved_as_it_arrives(self, sleep):
        client = fake_client(prices={'AAPL': Decimal('1'), 'ATVI': Decimal('2'), 'GOOG': Decimal('3')},
                             batch_size=2)
        good = client.get_prices.side_effect
        client.get_prices.side_effect = [good(['AAPL', 'ATVI']), AlbertAuthError('bad key')]

        with self.assertRaises(AlbertAuthError):
            prices.update_prices(EXCHANGE, ['AAPL', 'ATVI', 'GOOG'], client)

        self.assertEqual(client.get_prices.call_args_list, [mock.call(['AAPL', 'ATVI']), mock.call(['GOOG'])])
        self.assertEqual(self.price(self.aapl), Decimal('1'))  # first batch kept
        self.assertEqual(self.price(self.goog), Decimal('193.62'))

    def test_retries_temporary_failures_then_succeeds(self, sleep):
        client = fake_client()
        client.get_prices.side_effect = [AlbertUnavailableError('timeout'), {'AAPL': Decimal('400')}]
        with self.assertLogs('worker', level='WARNING') as logs:
            self.assertEqual(prices.update_prices(EXCHANGE, ['AAPL'], client), (1, 1))
        self.assertEqual(client.get_prices.call_count, 2)
        self.assertIn('price fetch failed (attempt 1 of 3), retrying in 1s: timeout', logs.output[0])
        sleep.assert_called_once_with(prices.RETRY_WAIT_SECONDS)

    def test_gives_up_after_the_last_attempt(self, sleep):
        client = fake_client()
        client.get_prices.side_effect = AlbertUnavailableError('down')
        with self.assertLogs('worker', level='WARNING'), self.assertRaises(AlbertUnavailableError):
            prices.update_prices(EXCHANGE, ['AAPL'], client)
        self.assertEqual(client.get_prices.call_count, prices.RETRY_ATTEMPTS)
        self.assertEqual(sleep.call_count, prices.RETRY_ATTEMPTS - 1)
        self.assertEqual(self.price(self.aapl), Decimal('352.16'))

    def test_does_not_retry_errors_that_wont_go_away(self, sleep):
        for error in (AlbertAuthError('bad key'), AlbertInvalidTickerError('unknown'), AlbertResponseError('junk')):
            client = fake_client()
            client.get_prices.side_effect = error
            with self.assertRaises(type(error)):
                prices.update_prices(EXCHANGE, ['AAPL'], client)
            self.assertEqual(client.get_prices.call_count, 1)
        sleep.assert_not_called()


class RefreshPricesTests(DBTestCase):
    """The 5-second price refresh. Mocked client: no billed API calls."""

    def setUp(self):
        self.judy = User.objects.create_user('judy', email='judy@example.com')
        self.bob = User.objects.create_user('bob', email='bob@example.com')
        self.aapl = Security.objects.create(exchange='test', ticker='AAPL', name='Apple', last_price=Decimal('1'))
        self.goog = Security.objects.create(exchange='test', ticker='GOOG', name='Alphabet')

    def watch(self, user, security):
        WatchlistItem.objects.create(user=user, security=security)

    def refresh(self, prices=None):
        client = fake_client(prices=prices)
        with self.assertLogs('worker', level='INFO') as logs:
            refresh_prices(EXCHANGE, client=client)
        return client, logs.output[-1]

    def test_fetches_each_watched_ticker_once_and_saves_changes(self):
        self.watch(self.judy, self.aapl)
        self.watch(self.bob, self.aapl)
        self.watch(self.bob, self.goog)

        client, log = self.refresh({'AAPL': Decimal('2'), 'GOOG': Decimal('3')})

        client.get_prices.assert_called_once_with(['AAPL', 'GOOG'])
        self.assertEqual(Security.objects.get(pk=self.aapl.pk).last_price, Decimal('2'))
        self.assertIn('[test] refresh_prices: 2 watched, 2 changed', log)

    def test_skips_unwatched_inactive_and_other_exchange_securities(self):
        delisted = Security.objects.create(exchange='test', ticker='WBD', name='Warner', is_active=False)
        elsewhere = Security.objects.create(exchange='other', ticker='MSFT', name='Microsoft')
        self.watch(self.judy, self.aapl)
        self.watch(self.judy, delisted)
        self.watch(self.judy, elsewhere)

        client, _ = self.refresh({'AAPL': Decimal('1')})

        client.get_prices.assert_called_once_with(['AAPL'])

    def test_nothing_watched_makes_no_call(self):
        client, log = self.refresh()
        client.get_prices.assert_not_called()
        self.assertIn('[test] refresh_prices: nothing watched, no API call', log)

    def test_failure_is_raised_for_the_runner_to_log(self):
        self.watch(self.judy, self.aapl)
        client = fake_client()
        client.get_prices.side_effect = AlbertInvalidTickerError('Invalid ticker')
        with self.assertRaises(AlbertInvalidTickerError):
            refresh_prices(EXCHANGE, client=client)
        self.assertEqual(Security.objects.get(pk=self.aapl.pk).last_price, Decimal('1'))


class RecordClosesTests(DBTestCase):
    """Market open: last_price becomes previous_close. No API calls."""

    def setUp(self):
        self.aapl = Security.objects.create(exchange='test', ticker='AAPL', name='Apple',
                                            last_price=Decimal('351.24'), previous_close=Decimal('350.88'))
        self.same = Security.objects.create(exchange='test', ticker='SAME', name='Same',
                                            last_price=Decimal('10'), previous_close=Decimal('10'))
        self.atvi = Security.objects.create(exchange='test', ticker='ATVI', name='Activision')  # no price
        self.new = Security.objects.create(exchange='test', ticker='NEW', name='New', last_price=Decimal('5'))
        self.other = Security.objects.create(exchange='other', ticker='AAPL', name='Apple',
                                             last_price=Decimal('1'), previous_close=Decimal('2'))

    def get(self, security):
        return Security.objects.get(pk=security.pk)

    def record(self):
        with self.assertLogs('worker', level='INFO') as logs:
            count = prices.record_closes(EXCHANGE)
        return count, logs.output

    def test_last_price_becomes_previous_close_and_change_resets(self):
        count, logs = self.record()

        self.assertEqual(count, 2)  # AAPL and NEW changed
        aapl = self.get(self.aapl)
        self.assertEqual((aapl.previous_close, aapl.price_change), (Decimal('351.24'), Decimal('0')))
        self.assertEqual(self.get(self.new).previous_close, Decimal('5'))
        self.assertIsNone(self.get(self.atvi).previous_close)
        self.assertIn('[test] previous close recorded for 2 securities', logs[0])

    def test_unchanged_rows_are_not_rewritten(self):
        self.record()
        self.assertEqual(self.get(self.same).updated_at, self.same.updated_at)
        self.assertEqual(self.get(self.atvi).updated_at, self.atvi.updated_at)

    def test_null_price_clears_previous_close(self):
        Security.objects.filter(pk=self.aapl.pk).update(last_price=None)
        self.record()
        self.assertIsNone(self.get(self.aapl).previous_close)

    def test_only_touches_its_own_exchange(self):
        self.record()
        self.assertEqual(self.get(self.other).previous_close, Decimal('2'))

    def test_day_change_holds_across_unchanged_ticks(self):
        self.record()  # 09:00: previous_close = 351.24
        for _ in range(2):
            prices.update_prices(EXCHANGE, ['AAPL'], fake_client(prices={'AAPL': Decimal('352.60')}))
        self.assertEqual(self.get(self.aapl).price_change, Decimal('1.36'))  # the day's move, not 0


class WorkerCacheWriteTests(FakeRedisMixin, DBTestCase):
    """Every price write to Postgres is mirrored to the Redis price cache."""

    def cached(self, ticker):
        return price_cache.client().get(price_cache.key('test', ticker))

    def test_update_prices_writes_fetched_securities_in_one_round_trip(self):
        Security.objects.create(exchange='test', ticker='AAPL', name='Apple', last_price=Decimal('1'))
        Security.objects.create(exchange='test', ticker='MAR', name='Marriott', last_price=Decimal('7'))
        with mock.patch.object(prices.time, 'sleep'):
            prices.update_prices(EXCHANGE, ['AAPL', 'MAR'],
                                 fake_client(prices={'AAPL': Decimal('2.5'), 'MAR': Decimal('7')}))
        self.assertEqual(self.redis.calls, ['pipeline'])  # one write for both
        self.assertEqual(self.cached('AAPL')['last_price'], '2.5000')
        self.assertEqual(self.cached('MAR')['last_price'], '7.0000')  # unchanged, still refreshed

    def test_refresh_prices_updates_the_cache(self):
        aapl = Security.objects.create(exchange='test', ticker='AAPL', name='Apple', last_price=Decimal('1'))
        WatchlistItem.objects.create(user=User.objects.create_user('judy', email='judy@example.com'),
                                     security=aapl)
        with self.assertLogs('worker', level='INFO'):
            refresh_prices(EXCHANGE, client=fake_client(prices={'AAPL': Decimal('4.5')}))
        self.assertEqual(self.cached('AAPL')['last_price'], '4.5000')

    def test_sync_writes_new_and_delisted_securities(self):
        Security.objects.create(exchange='test', ticker='WBD', name='Warner')
        with self.assertLogs('worker', level='INFO'):
            sync_tickers(EXCHANGE, client=fake_client({'AAPL': 'Apple'}, {'AAPL': Decimal('3')}))
        self.assertEqual((self.cached('AAPL')['name'], self.cached('AAPL')['last_price']), ('Apple', '3.0000'))
        self.assertFalse(self.cached('WBD')['is_active'])

    def test_record_closes_updates_previous_close_in_the_cache(self):
        Security.objects.create(exchange='test', ticker='AAPL', name='Apple', last_price=Decimal('5'))
        with self.assertLogs('worker', level='INFO'):
            prices.record_closes(EXCHANGE)
        self.assertEqual(self.cached('AAPL')['previous_close'], '5.0000')

    def test_redis_down_does_not_stop_the_database_write(self):
        Security.objects.create(exchange='test', ticker='AAPL', name='Apple', last_price=Decimal('1'))
        self.redis.fail = True
        with self.assertLogs('db.price_cache', level='WARNING'):
            prices.update_prices(EXCHANGE, ['AAPL'], fake_client(prices={'AAPL': Decimal('2')}))
        self.assertEqual(Security.objects.get(ticker='AAPL').last_price, Decimal('2'))


class OpenMarketTests(DBTestCase):
    def test_records_closes_before_syncing(self):
        aapl = Security.objects.create(exchange='test', ticker='AAPL', name='Apple', last_price=Decimal('100'))
        client = fake_client({'AAPL': 'Apple'}, {'AAPL': Decimal('101')})

        # Patched where sync_tickers looks it up. `worker.tasks.sync_tickers` is the function
        # (re-exported by the package), so the module is reached through sys.modules.
        module = sys.modules['worker.tasks.sync_tickers']
        with mock.patch.object(module, 'AlbertClient', return_value=client), \
                self.assertLogs('worker', level='INFO') as logs:
            open_market(EXCHANGE)

        aapl.refresh_from_db()
        self.assertEqual((aapl.previous_close, aapl.last_price, aapl.price_change),
                         (Decimal('100'), Decimal('101'), Decimal('1')))
        self.assertIn('[test] previous close recorded for 1 securities', logs.output[0])
        self.assertIn('[test] sync_tickers: prices: 1 fetched, 1 changed', logs.output[-1])
