"""Test helpers shared across apps: an in-memory Redis for the price and watchlist caches."""
import redis

from db import price_cache
from utils.redis_client import RedisClient


class FakeRedis:
    """The parts of redis.Redis that utils.redis_client uses, in memory. Expiries are recorded, not enforced."""

    def __init__(self):
        self.data = {}
        self.expiry = {}
        self.fail = False
        self.calls = []

    def _call(self, name):
        self.calls.append(name)
        if self.fail:
            raise redis.ConnectionError('Fake Redis is down')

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
        return _FakePipeline(self)

    def _store(self, key, value, ex):
        self.data[key] = value.encode() if isinstance(value, str) else value
        self.expiry[key] = ex


class _FakePipeline:
    def __init__(self, fake):
        self.fake = fake
        self.ops = []

    def set(self, key, value, ex=None):
        self.ops.append((key, value, ex))

    def execute(self):
        self.fake._call('pipeline')
        for key, value, ex in self.ops:
            self.fake._store(key, value, ex)


class FakeRedisMixin:
    """Gives each test a fresh, empty fake Redis behind db.price_cache (as `self.redis`)."""

    def setUp(self):
        super().setUp()
        self.redis = FakeRedis()
        self._saved_client = price_cache._client
        price_cache._client = RedisClient('redis://unused', prefix='alb:', connection=self.redis)
        self.addCleanup(setattr, price_cache, '_client', self._saved_client)
