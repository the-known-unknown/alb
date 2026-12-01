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

    def get(self, key):
        if self.fail:
            raise redis.ConnectionError('Connection refused')
        return self.data.get(key)

    def set(self, key, value, ex=None):
        if self.fail:
            raise redis.TimeoutError('Timeout reading from socket')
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

    def test_real_connection_gets_short_timeouts(self):
        client = RedisClient('redis://redis:6379/0', timeout=0.25)  # no connection is made yet
        kwargs = client._redis.connection_pool.connection_kwargs
        self.assertEqual((kwargs['socket_timeout'], kwargs['socket_connect_timeout']), (0.25, 0.25))
        self.assertEqual((kwargs['host'], kwargs['port']), ('redis', 6379))
