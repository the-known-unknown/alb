"""Tests for utils.redis_client. Redis is faked in memory: no Redis server needed."""
from unittest import TestCase

import redis

from utils.redis_client import RedisClient, RedisClientError


class FakeRedis:
    """Stands in for redis.Redis: stores bytes like the real one, records each SET's expiry."""

    def __init__(self, fail=False):
        self.data = {}
        self.expiry = {}
        self.fail = fail
        self.calls = []

    def _call(self, name):
        self.calls.append(name)
        if self.fail:
            raise redis.ConnectionError('Connection refused')

    def get(self, key):
        self._call('get')
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self._call('set')
        self._store(key, value, ex)

    def mget(self, keys):
        self._call('mget')
        return [self.data.get(k) for k in keys]

    def mset(self, mapping):
        self._call('mset')
        for key, value in mapping.items():
            self._store(key, value, None)

    def delete(self, *keys):
        self._call('delete')
        for key in keys:
            self.data.pop(key, None)
            self.expiry.pop(key, None)

    def pipeline(self, transaction=True):
        fake = self

        class Pipeline:
            def __init__(self):
                self.ops = []

            def set(self, key, value, ex=None):
                self.ops.append((key, value, ex))

            def execute(self):
                fake._call('pipeline')
                for op in self.ops:
                    fake._store(*op)

        return Pipeline()

    def _store(self, key, value, ex):
        self.data[key] = value.encode() if isinstance(value, str) else value
        self.expiry[key] = ex


class RedisClientTests(TestCase):
    def setUp(self):
        self.fake = FakeRedis()
        self.client = RedisClient('redis://unused', prefix='alb:', connection=self.fake)

    def test_set_then_get_round_trips_json(self):
        value = {'ticker': 'AAPL', 'last_price': '352.16', 'previous_close': None, 'is_active': True}
        self.client.set('security:12', value)
        self.assertEqual(self.client.get('security:12'), value)
        self.client.set('watchlist:3', [12, 40])
        self.assertEqual(self.client.get('watchlist:3'), [12, 40])

    def test_missing_key_is_none(self):
        self.assertIsNone(self.client.get('nope'))

    def test_set_replaces_the_old_value(self):
        self.client.set('k', 1)
        self.client.set('k', 2)
        self.assertEqual(self.client.get('k'), 2)

    def test_keys_are_prefixed(self):
        self.client.set('security:12', 'x')
        self.assertEqual(list(self.fake.data), ['alb:security:12'])

    def test_ttl(self):
        self.client.set('a', 1, ttl=600)
        self.client.set('b', 1)
        self.assertEqual(self.fake.expiry, {'alb:a': 600, 'alb:b': None})
        for bad in (0, -5):
            with self.assertRaises(ValueError):
                self.client.set('c', 1, ttl=bad)

    def test_value_must_be_json(self):
        from decimal import Decimal
        with self.assertRaises(TypeError):
            self.client.set('k', Decimal('1.5'))
        self.assertEqual(self.fake.data, {})

    def test_redis_failures_raise_redis_client_error(self):
        client = RedisClient('redis://unused', connection=FakeRedis(fail=True))
        with self.assertRaises(RedisClientError):
            client.get('k')
        with self.assertRaises(RedisClientError):
            client.set('k', 1)

    def test_unreadable_value_raises_redis_client_error(self):
        self.fake.data['alb:k'] = b'not json'
        with self.assertRaises(RedisClientError):
            self.client.get('k')

    def test_get_many_is_one_round_trip_and_skips_missing_keys(self):
        self.client.set_many({'a': {'x': 1}, 'b': [2]})
        self.fake.calls.clear()
        self.assertEqual(self.client.get_many(['a', 'missing', 'b', 'a']), {'a': {'x': 1}, 'b': [2]})
        self.assertEqual(self.fake.calls, ['mget'])

    def test_get_many_of_nothing_makes_no_call(self):
        self.assertEqual(self.client.get_many([]), {})
        self.assertEqual(self.fake.calls, [])

    def test_set_many_without_ttl_is_one_mset(self):
        self.client.set_many({'a': 1, 'b': 2})
        self.assertEqual(self.fake.calls, ['mset'])
        self.assertEqual(self.fake.expiry, {'alb:a': None, 'alb:b': None})

    def test_set_many_with_ttl_is_one_pipeline(self):
        self.client.set_many({'a': 1, 'b': 2}, ttl=600)
        self.assertEqual(self.fake.calls, ['pipeline'])
        self.assertEqual(self.fake.expiry, {'alb:a': 600, 'alb:b': 600})
        self.assertEqual(self.client.get_many(['a', 'b']), {'a': 1, 'b': 2})

    def test_set_many_of_nothing_makes_no_call(self):
        self.client.set_many({}, ttl=600)
        self.assertEqual(self.fake.calls, [])

    def test_bulk_failures_raise_redis_client_error(self):
        client = RedisClient('redis://unused', connection=FakeRedis(fail=True))
        for call in (lambda: client.get_many(['k']), lambda: client.set_many({'k': 1}),
                     lambda: client.set_many({'k': 1}, ttl=5)):
            with self.assertRaises(RedisClientError):
                call()

    def test_delete_removes_keys_in_one_round_trip(self):
        self.client.set_many({'a': 1, 'b': 2, 'c': 3})
        self.fake.calls.clear()
        self.client.delete('a', 'b', 'missing')
        self.assertEqual(self.fake.calls, ['delete'])
        self.assertEqual(self.client.get_many(['a', 'b', 'c']), {'c': 3})

    def test_delete_of_nothing_makes_no_call(self):
        self.client.delete()
        self.assertEqual(self.fake.calls, [])

    def test_delete_failure_raises_redis_client_error(self):
        with self.assertRaises(RedisClientError):
            RedisClient('redis://unused', connection=FakeRedis(fail=True)).delete('k')

    def test_real_connection_gets_short_timeouts(self):
        client = RedisClient('redis://redis:6379/0', timeout=0.25)  # no connection is made yet
        kwargs = client._redis.connection_pool.connection_kwargs
        self.assertEqual((kwargs['socket_timeout'], kwargs['socket_connect_timeout']), (0.25, 0.25))
        self.assertEqual((kwargs['host'], kwargs['port']), ('redis', 6379))
