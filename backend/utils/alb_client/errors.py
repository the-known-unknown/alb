"""Errors raised by the Albert API client. All share the `AlbertApiError` base class."""


class AlbertApiError(Exception):
    """Base class for every error raised by the client."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class AlbertAuthError(AlbertApiError):
    """The API key was rejected (HTTP 401/403). Retrying won't help; fix the key."""


class AlbertInvalidTickerError(AlbertApiError):
    """
    The API rejected the request's tickers (HTTP 400). One unknown ticker fails the whole
    request, and the API doesn't say which one.
    """


class AlbertUnavailableError(AlbertApiError):
    """Network error, timeout, 429 or 5xx. Possibly temporary; safe to try again later."""


class AlbertResponseError(AlbertApiError):
    """The API answered, but not with what was expected (unexpected status or malformed body)."""
