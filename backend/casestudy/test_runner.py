"""
Test runner: like Django's, but the Redis price cache points at an in-memory fake, so no test
can touch the dev stack's Redis. Tests that check cache contents use `db.tests_support.FakeRedisMixin`
to get a fresh, empty fake of their own.
"""
from django.test.runner import DiscoverRunner


class TestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        from db import price_cache
        from db.tests_support import FakeRedis
        from utils.redis_client import RedisClient

        self._original_client = price_cache._client
        price_cache._client = RedisClient('redis://unused', prefix='alb:', connection=FakeRedis())

    def teardown_test_environment(self, **kwargs):
        from db import price_cache
        price_cache._client = self._original_client
        super().teardown_test_environment(**kwargs)
