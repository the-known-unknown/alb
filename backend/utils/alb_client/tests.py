"""
Tests for utils.alb_client. HTTP is faked: these tests never call the real (billed) API.
Canned responses mirror what the live API returned.
"""
from decimal import Decimal
from unittest import TestCase

import requests

from utils.alb_client import (
    API_KEY_HEADER,
    DEFAULT_BASE_URL,
    AlbertApiError,
    AlbertAuthError,
    AlbertClient,
    AlbertInvalidTickerError,
    AlbertResponseError,
    AlbertUnavailableError,
)


def fake_response(status, text):
    response = requests.Response()
    response.status_code = status
    response._content = text.encode()
    return response


class FakeSession:
    """Stands in for requests.Session: returns queued responses and records requested URLs."""

    def __init__(self, *responses):
        self.headers = {}
        self.responses = list(responses)
        self.urls = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class ClientTestCase(TestCase):
    def client(self, *responses, **kwargs):
        self.session = FakeSession(*responses)
        return AlbertClient('test-key', session=self.session, **kwargs)


class ConstructionTests(ClientTestCase):
    def test_requires_api_key(self):
        for key in (None, '', '   '):
            with self.assertRaises(ValueError):
                AlbertClient(key)

    def test_sends_api_key_header(self):
        self.client()
        self.assertEqual(self.session.headers[API_KEY_HEADER], 'test-key')

    def test_repr_hides_api_key(self):
        self.assertNotIn('test-key', repr(self.client()))

    def test_rejects_bad_batch_size(self):
        with self.assertRaises(ValueError):
            AlbertClient('k', batch_size=0)


class GetTickersTests(ClientTestCase):
    def test_returns_ticker_map(self):
        client = self.client(fake_response(200, '{"AAPL": "Apple", "BRK.B": "Berkshire Hathaway"}'))
        self.assertEqual(client.get_tickers(), {'AAPL': 'Apple', 'BRK.B': 'Berkshire Hathaway'})
        self.assertEqual(self.session.urls, [f'{DEFAULT_BASE_URL}/tickers/'])

    def test_every_call_hits_the_api(self):
        client = self.client(fake_response(200, '{}'), fake_response(200, '{}'))
        client.get_tickers()
        client.get_tickers()
        self.assertEqual(len(self.session.urls), 2)  # no caching in the client

    def test_malformed_body(self):
        for body in ('[1, 2]', '{"AAPL": 5}', 'not json'):
            with self.subTest(body=body), self.assertRaises(AlbertResponseError):
                self.client(fake_response(200, body)).get_tickers()


class GetPricesTests(ClientTestCase):
    def test_returns_decimal_prices_and_none(self):
        client = self.client(fake_response(200, '{"AAPL": 352.16, "CGC": 0.4619, "BA": 171, "ATVI": null}'))
        self.assertEqual(client.get_prices(['AAPL', 'CGC', 'BA', 'ATVI']), {
            'AAPL': Decimal('352.16'), 'CGC': Decimal('0.4619'), 'BA': Decimal('171'), 'ATVI': None,
        })

    def test_url_uses_plain_commas_and_keeps_dots(self):
        client = self.client(fake_response(200, '{"BRK.B": 573.98, "MAR": 420.8}'))
        client.get_prices(['BRK.B', 'MAR'])
        self.assertEqual(self.session.urls, [f'{DEFAULT_BASE_URL}/prices/?tickers=BRK.B,MAR'])

    def test_splits_into_batches(self):
        client = self.client(
            fake_response(200, '{"A": 1, "B": 2}'), fake_response(200, '{"C": 3}'), batch_size=2,
        )
        self.assertEqual(client.get_prices(['A', 'B', 'C']), {'A': 1, 'B': 2, 'C': 3})
        self.assertEqual([u.split('=', 1)[1] for u in self.session.urls], ['A,B', 'C'])

    def test_empty_list_makes_no_call(self):
        client = self.client()
        self.assertEqual(client.get_prices([]), {})
        self.assertEqual(self.session.urls, [])

    def test_duplicates_sent_once(self):
        client = self.client(fake_response(200, '{"AAPL": 1}'))
        client.get_prices(['AAPL', 'AAPL'])
        self.assertTrue(self.session.urls[0].endswith('tickers=AAPL'))

    def test_ticker_missing_from_response_is_none(self):
        client = self.client(fake_response(200, '{"AAPL": 1}'))
        self.assertEqual(client.get_prices(['AAPL', 'CSCO']), {'AAPL': 1, 'CSCO': None})

    def test_rejects_bad_input(self):
        client = self.client()
        for bad in ('AAPL,CSCO', ['AAPL', 5], ['']):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                client.get_prices(bad)

    def test_invalid_ticker(self):
        client = self.client(fake_response(400, '{"detail":"Invalid ticker"}'))
        with self.assertRaises(AlbertInvalidTickerError) as ctx:
            client.get_prices(['CSCO', 'ARSE'])
        self.assertEqual(ctx.exception.status_code, 400)

    def test_unexpected_price_value(self):
        with self.assertRaises(AlbertResponseError):
            self.client(fake_response(200, '{"CSCO": "98.07"}')).get_prices(['CSCO'])


class ErrorMappingTests(ClientTestCase):
    def test_bad_api_key(self):
        client = self.client(fake_response(403, '{"detail":"Invalid authorization header."}'))
        with self.assertRaises(AlbertAuthError) as ctx:
            client.get_tickers()
        self.assertIn('Invalid authorization header.', str(ctx.exception))

    def test_timeout_and_connection_errors(self):
        for exc in (requests.Timeout(), requests.ConnectionError('refused')):
            with self.subTest(exc=exc), self.assertRaises(AlbertUnavailableError):
                self.client(exc).get_tickers()

    def test_server_errors_and_rate_limit(self):
        for status in (500, 502, 503, 429):
            with self.subTest(status=status), self.assertRaises(AlbertUnavailableError) as ctx:
                self.client(fake_response(status, 'oops')).get_tickers()
            self.assertEqual(ctx.exception.status_code, status)

    def test_other_status(self):
        with self.assertRaises(AlbertResponseError):
            self.client(fake_response(404, '{"detail":"Not found."}')).get_tickers()

    def test_all_errors_share_a_base_class(self):
        for error in (AlbertAuthError, AlbertInvalidTickerError, AlbertUnavailableError, AlbertResponseError):
            self.assertTrue(issubclass(error, AlbertApiError))
