"""Errors raised by the Redis client."""


class RedisClientError(Exception):
    """Redis couldn't be reached, timed out, or returned something unreadable."""
