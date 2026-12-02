from datetime import datetime, timedelta, timezone
from decimal import Decimal

import jwt
from django.conf import settings
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from api.views import securities
from db import price_cache, watchlist_cache
from db.models import Security, WatchlistItem
from db.tests_support import FakeRedisMixin

COOKIE = settings.JWT_COOKIE_NAME


class AuthTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('alice', email='alice@example.com', password='s3cret-pass')

    def login(self, username='alice', password='s3cret-pass'):
        return self.client.post('/auth/login/', {'username': username, 'password': password}, format='json')

    def make_token(self, **overrides):
        now = datetime.now(tz=timezone.utc)
        payload = {'sub': str(self.user.pk), 'iat': now, 'exp': now + timedelta(minutes=5), 'type': 'access'}
        payload.update(overrides)
        return jwt.encode(payload, settings.JWT_SIGNING_KEY, algorithm='HS256')

    # --- login ---

    def test_login_with_username_sets_httponly_cookie_and_returns_user(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], 'alice')
        self.assertNotIn('token', response.data)
        cookie = response.cookies[COOKIE]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')

    def test_login_with_email_case_insensitive(self):
        self.assertEqual(self.login(username='ALICE@example.com').status_code, 200)

    def test_login_wrong_password_returns_401(self):
        response = self.login(password='wrong')
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(COOKIE, response.cookies)

    def test_login_unknown_user_returns_401(self):
        self.assertEqual(self.login(username='nobody').status_code, 401)

    def test_login_inactive_user_returns_401(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 401)

    def test_login_missing_fields_returns_400(self):
        response = self.client.post('/auth/login/', {'username': 'alice'}, format='json')
        self.assertEqual(response.status_code, 400)

    # --- me ---

    def test_me_after_login(self):
        self.login()
        response = self.client.get('/auth/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {
            'id': self.user.pk, 'username': 'alice', 'email': 'alice@example.com',
            'first_name': '', 'last_name': '', 'is_staff': False,
        })

    def test_me_reports_staff_status(self):
        self.user.is_staff = True
        self.user.save()
        self.login()
        self.assertIs(self.client.get('/auth/me/').data['is_staff'], True)

    def test_login_response_includes_staff_status(self):
        self.assertIs(self.login().data['is_staff'], False)

    def test_me_without_cookie_returns_401(self):
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_with_tampered_token_returns_401(self):
        self.client.cookies[COOKIE] = self.make_token() + 'x'
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_with_expired_token_returns_401(self):
        past = datetime.now(tz=timezone.utc) - timedelta(hours=2)
        self.client.cookies[COOKIE] = self.make_token(iat=past, exp=past + timedelta(minutes=1))
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_with_wrong_signing_key_returns_401(self):
        payload = jwt.decode(self.make_token(), options={'verify_signature': False})
        self.client.cookies[COOKIE] = jwt.encode(payload, 'a-different-signing-key-of-32-bytes!', algorithm='HS256')
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_rejects_unsigned_token(self):
        payload = jwt.decode(self.make_token(), options={'verify_signature': False})
        self.client.cookies[COOKIE] = jwt.encode(payload, None, algorithm='none')
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_for_deleted_user_returns_401(self):
        self.client.cookies[COOKIE] = self.make_token()
        self.user.delete()
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    # --- logout ---

    def test_logout_clears_cookie(self):
        self.login()
        response = self.client.post('/auth/logout/')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies[COOKIE].value, '')
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_old_login_route_is_gone(self):
        self.assertEqual(self.client.post('/login/', {'username': 'alice'}, format='json').status_code, 404)


class StocksApiTestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('judy', email='judy@example.com')
        self.other = User.objects.create_user('bob', email='bob@example.com')
        self.client.force_authenticate(self.user)
        self.aapl = Security.objects.create(ticker='AAPL', name='Apple Inc', last_price=Decimal('352.1600'),
                                            previous_close=Decimal('353.4150'))
        self.snap = Security.objects.create(ticker='SNAP', name='Snap Inc', last_price=Decimal('0.4619'))
        self.msft = Security.objects.create(ticker='MSFT', name='Microsoft', last_price=None)
        self.gone = Security.objects.create(ticker='APPX', name='Delisted Apps', is_active=False)

    def watch(self, security, user=None):
        return WatchlistItem.objects.create(user=user or self.user, security=security)


class SecuritySearchTests(StocksApiTestCase):
    def search(self, q):
        return self.client.get('/securities/', {'q': q})

    def test_matches_ticker_or_name_any_case_active_only(self):
        response = self.search('ap')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([s['ticker'] for s in response.data], ['AAPL', 'SNAP'])  # APPX is delisted

    def test_result_fields_prices_and_currency(self):
        self.watch(self.aapl)
        aapl, snap = self.search('ap').data
        self.assertEqual(aapl, {
            'id': self.aapl.pk, 'ticker': 'AAPL', 'name': 'Apple Inc', 'exchange': 'casestudy',
            'currency': 'USD', 'symbol': '$', 'last_price': '352.16', 'previous_close': '353.42',
            'price_change': '-1.26',  # since previous close: -1.2550, rounded half-up
            'percent_change': '-0.36',  # -1.2550 / 353.4150 = -0.3551%
            'on_watchlist': True,
        })
        # No previous close yet (before the first open): change unknown.
        self.assertEqual((snap['last_price'], snap['previous_close'], snap['price_change'],
                          snap['percent_change'], snap['on_watchlist']),
                         ('0.46', None, None, None, False))

    def test_percent_change_up_and_zero(self):
        Security.objects.filter(pk=self.aapl.pk).update(previous_close=Decimal('320.1455'))  # +10%
        self.assertEqual(self.search('aapl').data[0]['percent_change'], '10.00')
        Security.objects.filter(pk=self.aapl.pk).update(previous_close=Decimal('352.16'))
        self.assertEqual(self.search('aapl').data[0]['percent_change'], '0.00')

    def test_percent_change_is_null_when_previous_close_is_zero(self):
        Security.objects.filter(pk=self.aapl.pk).update(previous_close=Decimal('0'))
        result = self.search('aapl').data[0]
        self.assertEqual((result['price_change'], result['percent_change']), ('352.16', None))

    def test_watchlist_includes_percent_change(self):
        self.watch(self.aapl)
        security = self.client.get('/watchlist/').data['results'][0]['security']
        self.assertEqual(security['percent_change'], '-0.36')

    def test_unchanged_since_close_is_zero(self):
        Security.objects.filter(pk=self.aapl.pk).update(previous_close=Decimal('352.16'))
        self.assertEqual(self.search('aapl').data[0]['price_change'], '0.00')

    def test_null_price_stays_null(self):
        self.assertIsNone(self.search('msft').data[0]['last_price'])

    def test_on_watchlist_is_per_user(self):
        self.watch(self.aapl, user=self.other)
        self.assertFalse(self.search('aapl').data[0]['on_watchlist'])

    def test_empty_query_returns_nothing(self):
        for q in ('', '   '):
            self.assertEqual(self.search(q).data, [])
        self.assertEqual(self.client.get('/securities/').data, [])

    def test_results_are_capped(self):
        Security.objects.bulk_create(Security(ticker=f'Z{i:03}', name='Zed Corp') for i in range(30))
        self.assertEqual(len(self.search('zed').data), securities.SEARCH_LIMIT)

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.search('ap').status_code, 401)


class WatchlistTests(StocksApiTestCase):
    def test_lists_own_active_items_in_order_added(self):
        self.watch(self.snap)
        self.watch(self.aapl)
        self.watch(self.gone)                   # delisted: kept, not shown
        self.watch(self.msft, user=self.other)  # someone else's

        response = self.client.get('/watchlist/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)  # the delisted one isn't counted
        results = response.data['results']
        self.assertEqual([i['security']['ticker'] for i in results], ['SNAP', 'AAPL'])
        self.assertEqual(results[1]['security']['last_price'], '352.16')
        self.assertNotIn('on_watchlist', results[1]['security'])
        self.assertIn('created_at', results[1])
        self.assertTrue(WatchlistItem.objects.filter(user=self.user, security=self.gone).exists())

    def test_add(self):
        response = self.client.post('/watchlist/', {'security_id': self.aapl.pk}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['security']['ticker'], 'AAPL')
        self.assertTrue(WatchlistItem.objects.filter(user=self.user, security=self.aapl).exists())

    def test_add_twice_returns_existing_item(self):
        self.watch(self.aapl)
        response = self.client.post('/watchlist/', {'security_id': self.aapl.pk}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(WatchlistItem.objects.filter(user=self.user).count(), 1)

    def test_add_unknown_or_delisted_is_404(self):
        for security_id in (self.gone.pk, 999999):
            response = self.client.post('/watchlist/', {'security_id': security_id}, format='json')
            self.assertEqual(response.status_code, 404)
        self.assertFalse(WatchlistItem.objects.exists())

    def test_add_validates_input(self):
        for body in ({}, {'security_id': 'abc'}, {'security_id': 0}):
            self.assertEqual(self.client.post('/watchlist/', body, format='json').status_code, 400)

    def test_remove(self):
        self.watch(self.aapl)
        self.watch(self.aapl, user=self.other)
        response = self.client.delete(f'/watchlist/{self.aapl.pk}/')
        self.assertEqual(response.status_code, 204)
        self.assertFalse(WatchlistItem.objects.filter(user=self.user).exists())
        self.assertTrue(WatchlistItem.objects.filter(user=self.other).exists())  # untouched

    def test_remove_when_not_on_watchlist_is_404(self):
        self.watch(self.aapl, user=self.other)  # only someone else's
        self.assertEqual(self.client.delete(f'/watchlist/{self.aapl.pk}/').status_code, 404)
        self.assertTrue(WatchlistItem.objects.filter(user=self.other).exists())

    def test_remove_delisted_item(self):
        self.watch(self.gone)
        self.assertEqual(self.client.delete(f'/watchlist/{self.gone.pk}/').status_code, 204)

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/watchlist/').status_code, 401)
        self.assertEqual(self.client.post('/watchlist/', {'security_id': self.aapl.pk}, format='json').status_code, 401)
        self.assertEqual(self.client.delete(f'/watchlist/{self.aapl.pk}/').status_code, 401)


class WatchlistPaginationTests(FakeRedisMixin, StocksApiTestCase):
    def setUp(self):
        super().setUp()
        self.many = Security.objects.bulk_create(
            Security(ticker=f'T{i:03}', name=f'Test {i}', last_price=Decimal('1')) for i in range(120))
        for security in self.many:
            self.watch(security)  # added in order T000, T001, ...

    def page(self, query=''):
        response = self.client.get(f'/watchlist/{query}')
        self.assertEqual(response.status_code, 200)
        return response.data

    def tickers(self, data):
        return [i['security']['ticker'] for i in data['results']]

    def test_default_page_size_is_50(self):
        data = self.page()
        self.assertEqual(data['count'], 120)
        self.assertEqual(self.tickers(data), [f'T{i:03}' for i in range(50)])
        self.assertIsNone(data['previous'])
        self.assertTrue(data['next'].endswith('/watchlist/?page=2'))

    def test_pages_follow_the_order_added(self):
        self.assertEqual(self.tickers(self.page('?page=2'))[0], 'T050')
        last = self.page('?page=3')
        self.assertEqual(self.tickers(last), [f'T{i:03}' for i in range(100, 120)])
        self.assertIsNone(last['next'])

    def test_page_size_can_be_chosen_up_to_100(self):
        self.assertEqual(len(self.page('?page_size=10')['results']), 10)
        self.assertEqual(len(self.page('?page_size=500')['results']), 100)

    def test_page_out_of_range_is_404(self):
        self.assertEqual(self.client.get('/watchlist/?page=4').status_code, 404)

    def test_delisted_items_are_not_counted(self):
        Security.objects.filter(pk__in=[s.pk for s in self.many[:30]]).update(is_active=False)
        data = self.page()
        self.assertEqual(data['count'], 90)
        self.assertEqual(self.tickers(data)[0], 'T030')

    def test_empty_watchlist(self):
        WatchlistItem.objects.filter(user=self.user).delete()
        self.assertEqual(self.page(), {'count': 0, 'next': None, 'previous': None, 'results': []})


class WatchlistSortTests(FakeRedisMixin, StocksApiTestCase):
    def setUp(self):
        super().setUp()
        self.zm = Security.objects.create(ticker='ZM', name='zoom video', last_price=Decimal('70.0000'))
        self.ba = Security.objects.create(ticker='BA', name='Boeing', last_price=Decimal('171.0000'))
        # Added in this order: MSFT (no price), AAPL 352.16, SNAP 0.4619, ZM 70, BA 171
        for security in (self.msft, self.aapl, self.snap, self.zm, self.ba):
            self.watch(security)

    def tickers(self, query=''):
        response = self.client.get(f'/watchlist/{query}')
        self.assertEqual(response.status_code, 200)
        return [i['security']['ticker'] for i in response.data['results']]

    def test_default_is_the_order_added(self):
        self.assertEqual(self.tickers(), ['MSFT', 'AAPL', 'SNAP', 'ZM', 'BA'])
        self.assertEqual(self.tickers('?sort_order=desc'), ['BA', 'ZM', 'SNAP', 'AAPL', 'MSFT'])

    def test_by_ticker(self):
        self.assertEqual(self.tickers('?sort_by=ticker'), ['AAPL', 'BA', 'MSFT', 'SNAP', 'ZM'])
        self.assertEqual(self.tickers('?sort_by=ticker&sort_order=desc'), ['ZM', 'SNAP', 'MSFT', 'BA', 'AAPL'])

    def test_by_name_ignores_case(self):
        # Apple Inc, Boeing, Microsoft, Snap Inc, zoom video
        self.assertEqual(self.tickers('?sort_by=name'), ['AAPL', 'BA', 'MSFT', 'SNAP', 'ZM'])
        self.assertEqual(self.tickers('?sort_by=name&sort_order=desc'), ['ZM', 'SNAP', 'MSFT', 'BA', 'AAPL'])

    def test_by_price_with_no_price_last_either_way(self):
        self.assertEqual(self.tickers('?sort_by=price'), ['SNAP', 'ZM', 'BA', 'AAPL', 'MSFT'])
        self.assertEqual(self.tickers('?sort_by=price&sort_order=desc'), ['AAPL', 'BA', 'ZM', 'SNAP', 'MSFT'])

    def test_sorts_the_whole_list_before_paging(self):
        self.assertEqual(self.tickers('?sort_by=ticker&page_size=2&page=2'), ['MSFT', 'SNAP'])
        self.assertEqual(self.tickers('?sort_by=price&sort_order=desc&page_size=2'), ['AAPL', 'BA'])

    def test_next_link_keeps_the_sort(self):
        data = self.client.get('/watchlist/?sort_by=price&sort_order=desc&page_size=2').data
        self.assertIn('sort_by=price', data['next'])
        self.assertIn('sort_order=desc', data['next'])

    def test_invalid_values_are_400(self):
        response = self.client.get('/watchlist/?sort_by=volume&sort_order=up')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {
            'sort_by': ['Must be one of: name, ticker, price.'],
            'sort_order': ['Must be one of: asc, desc.'],
        })


class WatchlistCacheTests(FakeRedisMixin, StocksApiTestCase):
    """GET /watchlist/ reads the watchlist and prices from Redis, falling back to Postgres."""

    def prices(self):
        return {i['security']['ticker']: i['security']['last_price']
                for i in self.client.get('/watchlist/').data['results']}

    def test_hit_serves_the_cached_price(self):
        self.watch(self.aapl)
        price_cache.write([self.aapl])
        Security.objects.filter(pk=self.aapl.pk).update(last_price=Decimal('999'))  # DB differs
        self.assertEqual(self.prices(), {'AAPL': '352.16'})  # cache wins

    def test_miss_reads_the_database_and_fills_the_cache(self):
        self.watch(self.aapl)
        self.watch(self.snap)
        self.assertEqual(self.prices(), {'AAPL': '352.16', 'SNAP': '0.46'})
        self.assertEqual(set(self.redis.data), {
            f'alb:watchlist:{self.user.pk}', 'alb:security:casestudy:AAPL', 'alb:security:casestudy:SNAP',
        })

    def test_warm_poll_makes_no_database_queries(self):
        self.watch(self.aapl)
        self.watch(self.snap)
        self.client.get('/watchlist/')  # warm both caches
        self.redis.calls.clear()
        with self.assertNumQueries(0):
            response = self.client.get('/watchlist/')
        self.assertEqual([i['security']['ticker'] for i in response.data['results']], ['AAPL', 'SNAP'])
        self.assertEqual(self.redis.calls, ['get', 'mget'])  # the watchlist, then all its prices

    def test_delisted_in_cache_is_hidden(self):
        self.watch(self.aapl)
        Security.objects.filter(pk=self.aapl.pk).update(is_active=False)
        self.aapl.refresh_from_db()
        price_cache.write([self.aapl])
        self.assertEqual(self.prices(), {})

    def test_redis_down_still_serves_from_the_database(self):
        self.watch(self.aapl)
        self.redis.fail = True
        with self.assertLogs('db', level='WARNING') as logs:
            self.assertEqual(self.prices(), {'AAPL': '352.16'})
        self.assertTrue(any('Watchlist cache read failed' in line for line in logs.output))


class WatchlistListCacheTests(FakeRedisMixin, StocksApiTestCase):
    """The cached list of which securities a user watches (watchlist:<user_id>)."""

    def key(self, user=None):
        return f'alb:watchlist:{(user or self.user).pk}'

    def tickers(self):
        return [i['security']['ticker'] for i in self.client.get('/watchlist/').data['results']]

    def test_miss_fills_the_cache_for_an_hour(self):
        self.watch(self.snap)
        self.watch(self.aapl)
        self.assertEqual(self.tickers(), ['SNAP', 'AAPL'])
        cached = price_cache.client().get(f'watchlist:{self.user.pk}')
        self.assertEqual([(e['exchange'], e['ticker']) for e in cached],
                         [('casestudy', 'SNAP'), ('casestudy', 'AAPL')])
        self.assertEqual(self.redis.expiry[self.key()], watchlist_cache.WATCHLIST_TTL_SECONDS)
        self.assertEqual(watchlist_cache.WATCHLIST_TTL_SECONDS, 3600)

    def test_hit_is_served_without_the_database(self):
        self.watch(self.aapl)
        self.tickers()
        WatchlistItem.objects.filter(user=self.user).delete()  # behind the cache's back
        self.assertEqual(self.tickers(), ['AAPL'])  # cache wins until it's cleared or expires

    def test_created_at_survives_the_cache(self):
        item = self.watch(self.aapl)
        cold = self.client.get('/watchlist/').data['results'][0]['created_at']  # from the database
        warm = self.client.get('/watchlist/').data['results'][0]['created_at']  # from the cache
        self.assertEqual(cold, warm)
        self.assertTrue(cold.startswith(item.created_at.strftime('%Y-%m-%dT%H:%M:%S')))

    def test_empty_watchlist_is_cached(self):
        self.assertEqual(self.tickers(), [])
        self.assertIn(self.key(), self.redis.data)
        with self.assertNumQueries(0):
            self.assertEqual(self.tickers(), [])

    def test_add_clears_the_cache(self):
        self.watch(self.aapl)
        self.tickers()
        self.client.post('/watchlist/', {'security_id': self.snap.pk}, format='json')
        self.assertNotIn(self.key(), self.redis.data)
        self.assertEqual(self.tickers(), ['AAPL', 'SNAP'])

    def test_adding_one_already_there_keeps_the_cache(self):
        self.watch(self.aapl)
        self.tickers()
        response = self.client.post('/watchlist/', {'security_id': self.aapl.pk}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.key(), self.redis.data)

    def test_failed_add_keeps_the_cache(self):
        self.tickers()
        self.client.post('/watchlist/', {'security_id': self.gone.pk}, format='json')  # 404
        self.assertIn(self.key(), self.redis.data)

    def test_remove_clears_the_cache(self):
        self.watch(self.aapl)
        self.watch(self.snap)
        self.tickers()
        self.client.delete(f'/watchlist/{self.aapl.pk}/')
        self.assertNotIn(self.key(), self.redis.data)
        self.assertEqual(self.tickers(), ['SNAP'])

    def test_only_the_users_own_cache_is_cleared(self):
        self.watch(self.aapl, user=self.other)
        price_cache.client().set(f'watchlist:{self.other.pk}', [], ttl=60)
        self.tickers()
        self.client.post('/watchlist/', {'security_id': self.snap.pk}, format='json')
        self.assertIn(self.key(self.other), self.redis.data)

    def test_redis_down_on_add_still_adds(self):
        self.redis.fail = True
        with self.assertLogs('db.watchlist_cache', level='WARNING') as logs:
            response = self.client.post('/watchlist/', {'security_id': self.aapl.pk}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertIn('Watchlist cache clear', logs.output[0])
