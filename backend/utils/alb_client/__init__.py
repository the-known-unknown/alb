"""
Client for the Albert case study stock API (3rd party, billed per call).

    from utils.alb_client import AlbertClient

    client = AlbertClient(api_key)
    client.get_tickers()                  # {"AAPL": "Apple", ...}
    client.get_prices(["AAPL", "ATVI"])   # {"AAPL": Decimal("352.16"), "ATVI": None}

A thin HTTP wrapper: no caching and no retries (every call is billed, so callers decide).
The database is the cache; see `backend/worker`.

API behavior observed against the live API:
- GET /tickers/ returns the full {ticker: company name} map in one response (no pagination).
- GET /prices/?tickers=A,B returns {ticker: price}; a listed ticker can have a null price.
- One unknown ticker fails the whole /prices/ request with 400 {"detail": "Invalid ticker"}.
- A bad API key returns 403 {"detail": "Invalid authorization header."}.
"""
from utils.alb_client.client import (
    API_KEY_HEADER,
    DEFAULT_BASE_URL,
    DEFAULT_BATCH_SIZE,
    DEFAULT_TIMEOUT_SECONDS,
    AlbertClient,
)
from utils.alb_client.errors import (
    AlbertApiError,
    AlbertAuthError,
    AlbertInvalidTickerError,
    AlbertResponseError,
    AlbertUnavailableError,
)

__all__ = [
    'AlbertClient',
    'AlbertApiError',
    'AlbertAuthError',
    'AlbertInvalidTickerError',
    'AlbertResponseError',
    'AlbertUnavailableError',
    'API_KEY_HEADER',
    'DEFAULT_BASE_URL',
    'DEFAULT_BATCH_SIZE',
    'DEFAULT_TIMEOUT_SECONDS',
]
