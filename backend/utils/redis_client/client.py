"""The Redis client. See the package docstring (`utils.redis_client`) for usage."""
import json
import logging

import redis

from utils.redis_client.errors import RedisClientError

logger = logging.getLogger(__name__)

# Short, so a slow or unreachable Redis fails fast and callers can fall back (e.g. to Postgres).
DEFAULT_TIMEOUT_SECONDS = 0.5


class RedisClient:
    def __init__(self, url, prefix='', timeout=DEFAULT_TIMEOUT_SECONDS, connection=None):
        """
        `url`: e.g. "redis://redis:6379/0". `prefix` is prepended to every key, to keep this
        app's keys apart from others in the same Redis. `connection` replaces the real
        connection (tests).
        """
        self.prefix = prefix
        self._redis = connection or redis.Redis.from_url(
            url, socket_timeout=timeout, socket_connect_timeout=timeout,
        )

    def get(self, key):
        """Return the value stored at `key`, or None if there isn't one."""
        try:
            raw = self._redis.get(self.prefix + key)
        except redis.RedisError as exc:
            raise RedisClientError(f'Redis GET {key!r} failed: {exc}') from exc
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise RedisClientError(f'Redis value at {key!r} is not valid JSON.') from exc

    def set(self, key, value, ttl=None):
        """
        Store `value` at `key`, replacing any old value. `value` must be JSON-serializable
        (convert Decimals to strings first). `ttl`: seconds until it expires; None keeps it.
        """
        _check_ttl(ttl)
        data = json.dumps(value)
        try:
            self._redis.set(self.prefix + key, data, ex=ttl)
        except redis.RedisError as exc:
            raise RedisClientError(f'Redis SET {key!r} failed: {exc}') from exc

    def get_many(self, keys):
        """
        Read many keys in one round trip (MGET). Returns {key: value} for the keys that exist;
        missing keys are left out.
        """
        keys = list(dict.fromkeys(keys))
        if not keys:
            return {}
        try:
            raws = self._redis.mget([self.prefix + k for k in keys])
        except redis.RedisError as exc:
            raise RedisClientError(f'Redis MGET of {len(keys)} keys failed: {exc}') from exc
        found = {}
        for key, raw in zip(keys, raws):
            if raw is None:
                continue
            try:
                found[key] = json.loads(raw)
            except ValueError as exc:
                raise RedisClientError(f'Redis value at {key!r} is not valid JSON.') from exc
        return found

    def set_many(self, mapping, ttl=None):
        """
        Store many {key: value} pairs in one round trip. Same rules as `set`. With a `ttl`,
        uses a pipeline of SETs (MSET can't set expiries); without one, a single MSET.
        """
        _check_ttl(ttl)
        if not mapping:
            return
        data = {self.prefix + k: json.dumps(v) for k, v in mapping.items()}
        try:
            if ttl is None:
                self._redis.mset(data)
            else:
                pipe = self._redis.pipeline(transaction=False)
                for key, value in data.items():
                    pipe.set(key, value, ex=ttl)
                pipe.execute()
        except redis.RedisError as exc:
            raise RedisClientError(f'Redis write of {len(data)} keys failed: {exc}') from exc

    def delete(self, *keys):
        """Delete keys in one round trip. Keys that don't exist are ignored."""
        if not keys:
            return
        try:
            self._redis.delete(*(self.prefix + k for k in keys))
        except redis.RedisError as exc:
            raise RedisClientError(f'Redis DEL of {len(keys)} keys failed: {exc}') from exc


def _check_ttl(ttl):
    if ttl is not None and ttl <= 0:
        raise ValueError('ttl must be a positive number of seconds, or None.')
