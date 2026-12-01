"""The Albert stock API client. See the package docstring (`utils.alb_client`) for API behavior."""
import logging
from decimal import Decimal
from urllib.parse import quote

import requests

from utils.alb_client.errors import (
    AlbertAuthError,
    AlbertInvalidTickerError,
    AlbertResponseError,
    AlbertUnavailableError,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = 'https://app.albert.com/casestudy/stock'
API_KEY_HEADER = 'Albert-Case-Study-API-Key'
DEFAULT_TIMEOUT_SECONDS = 5
# Tickers per /prices/ request. Keeps the URL well under typical server limits (~4 KB);
# today's 99 tickers fit in one request.
DEFAULT_BATCH_SIZE = 500


class AlbertClient:
    def __init__(self, api_key, base_url=DEFAULT_BASE_URL, timeout=DEFAULT_TIMEOUT_SECONDS,
                 batch_size=DEFAULT_BATCH_SIZE, session=None):
        if not api_key or not str(api_key).strip():
            raise ValueError('An Albert API key is required.')
        if batch_size < 1:
            raise ValueError('batch_size must be at least 1.')
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.batch_size = batch_size
        self._session = session or requests.Session()
        self._session.headers[API_KEY_HEADER] = str(api_key).strip()

    def __repr__(self):
        # Never include the API key.
        return f'AlbertClient(base_url={self.base_url!r})'

    def get_tickers(self):
        """Return every listed ticker and its company name: {"AAPL": "Apple", ...}. One API call."""
        data = self._get('/tickers/')
        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()
        ):
            raise AlbertResponseError('Unexpected /tickers/ response: expected {ticker: name}.')
        return data

    def get_prices(self, tickers):
        """
        Return the current price of each ticker: {"AAPL": Decimal("352.16"), "ATVI": None}.

        - Prices are Decimal (exact). None means the API lists the ticker but has no price.
        - One API call per `batch_size` tickers; no call for an empty list.
        - Raises AlbertInvalidTickerError if any ticker is unknown: the API fails the whole
          request. Pass only tickers known to be listed.
        """
        if isinstance(tickers, str):
            raise TypeError('tickers must be a list of symbols, not a string.')
        symbols = list(dict.fromkeys(tickers))  # drop duplicates, keep order
        if any(not isinstance(s, str) or not s for s in symbols):
            raise TypeError('Each ticker must be a non-empty string.')

        prices = {}
        for start in range(0, len(symbols), self.batch_size):
            prices.update(self._get_price_batch(symbols[start:start + self.batch_size]))
        return prices

    # --- Internals ---

    def _get_price_batch(self, symbols):
        # Plain commas, as in the API docs: ~30% shorter than `%2C`. Each symbol is still encoded.
        query = ','.join(quote(s, safe='') for s in symbols)
        data = self._get(f'/prices/?tickers={query}', parse_float=Decimal)
        if not isinstance(data, dict):
            raise AlbertResponseError('Unexpected /prices/ response: expected {ticker: price}.')

        batch = {}
        for symbol in symbols:
            value = data.get(symbol)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, Decimal))):
                raise AlbertResponseError(f'Unexpected price for {symbol}: {value!r}.')
            batch[symbol] = None if value is None else Decimal(value)
        return batch

    def _get(self, path, parse_float=float):
        endpoint = path.split('?', 1)[0]
        try:
            response = self._session.get(f'{self.base_url}{path}', timeout=self.timeout)
        except requests.Timeout as exc:
            raise AlbertUnavailableError(f'Timed out after {self.timeout}s calling {endpoint}.') from exc
        except requests.RequestException as exc:
            raise AlbertUnavailableError(f'Could not reach the Albert API ({endpoint}): {exc}.') from exc

        status = response.status_code
        logger.debug('Albert API %s -> %s', endpoint, status)
        if status == 200:
            try:
                return response.json(parse_float=parse_float)
            except ValueError as exc:
                raise AlbertResponseError(f'{endpoint} returned invalid JSON.', status) from exc

        detail = self._detail(response)
        if status in (401, 403):
            raise AlbertAuthError(f'API key rejected: {detail}', status)
        if status == 400:
            raise AlbertInvalidTickerError(f'Request rejected: {detail}', status)
        if status == 429 or status >= 500:
            raise AlbertUnavailableError(f'Albert API unavailable ({status}): {detail}', status)
        raise AlbertResponseError(f'Unexpected status {status} from {endpoint}: {detail}', status)

    @staticmethod
    def _detail(response):
        try:
            body = response.json()
        except ValueError:
            return response.text[:200] or 'no details'
        if isinstance(body, dict) and 'detail' in body:
            return str(body['detail'])
        return str(body)[:200]
