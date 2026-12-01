from datetime import datetime, time, timedelta, timezone
from unittest import TestCase

from utils.exchanges import EXCHANGES, Exchange, get_exchange

EXCHANGE = Exchange(code='test', timezone='America/New_York', opens=time(9, 0), closes=time(16, 30))


def ny(hour, minute=0):
    """<hour>:<minute> New York time on 2026-12-01 (New York is UTC-5 in December)."""
    return datetime(2026, 12, 1, hour, minute, tzinfo=timezone.utc) + timedelta(hours=5)


class ExchangeTests(TestCase):
    def test_casestudy_config(self):
        casestudy = get_exchange('casestudy')
        self.assertEqual((casestudy.opens, casestudy.closes), (time(9, 0), time(16, 30)))
        self.assertEqual(casestudy.timezone, 'America/New_York')
        self.assertEqual((casestudy.currency, casestudy.symbol), ('USD', '$'))

    def test_currency_defaults_to_usd(self):
        self.assertEqual((EXCHANGE.currency, EXCHANGE.symbol), ('USD', '$'))

    def test_unknown_exchange(self):
        with self.assertRaises(ValueError):
            get_exchange('nope')

    def test_codes_match_keys(self):
        for code, exchange in EXCHANGES.items():
            self.assertEqual(code, exchange.code)

    def test_is_open_between_open_and_close_local_time(self):
        self.assertFalse(EXCHANGE.is_open(ny(8, 59)))
        self.assertTrue(EXCHANGE.is_open(ny(9, 0)))
        self.assertTrue(EXCHANGE.is_open(ny(16, 29)))
        self.assertFalse(EXCHANGE.is_open(ny(16, 30)))
        self.assertFalse(EXCHANGE.is_open(ny(23, 0)))
