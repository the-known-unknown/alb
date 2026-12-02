"""
A small Redis client: get and set JSON values by key.

    from utils.redis_client import RedisClient, RedisClientError

    cache = RedisClient(settings.REDIS_URL, prefix='alb:')
    cache.set('security:12', {'ticker': 'AAPL', 'last_price': '352.1600', 'previous_close': '351.2400'})
    cache.set('watchlist:3', [12, 40], ttl=600)   # expires in 10 minutes
    cache.get('security:12')    # {'ticker': 'AAPL', 'last_price': '352.1600', 'previous_close': '351.2400'}
    cache.get('missing')        # None

    # Many keys in one round trip: much faster than a loop of get/set.
    cache.set_many({'a': 1, 'b': 2}, ttl=600)
    cache.get_many(['a', 'b', 'missing'])   # {'a': 1, 'b': 2}  (missing keys left out)
    cache.delete('a', 'b')                  # missing keys are ignored

- Values are stored as JSON, so they come back as the same dicts/lists/strings/numbers.
  Decimals aren't JSON: store prices as strings.
- Any Redis failure (down, timeout) raises RedisClientError, after a short timeout, so callers
  can fall back to the database.
- No Django imports.
"""
from utils.redis_client.client import DEFAULT_TIMEOUT_SECONDS, RedisClient
from utils.redis_client.errors import RedisClientError

__all__ = ['RedisClient', 'RedisClientError', 'DEFAULT_TIMEOUT_SECONDS']
