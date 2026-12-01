"""
Exchange configuration, shared by the worker and the API (no Django imports).

Each exchange has its trading hours (used by its worker; one worker runs per exchange) and
the currency its prices are quoted in (used by the API to label prices).

To add an exchange: add an entry here and a `<code>-exch-worker` service in docker-compose.yml.
"""
from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Exchange:
    code: str        # matches Security.exchange
    timezone: str    # IANA name; opens/closes are local to it
    opens: time
    closes: time
    currency: str = 'USD'   # ISO 4217 code prices are quoted in
    symbol: str = '$'       # currency symbol for display

    def is_open(self, now=None):
        """True between `opens` and `closes`, local time. Weekends and holidays aren't modeled."""
        local = (now or datetime.now(ZoneInfo(self.timezone))).astimezone(ZoneInfo(self.timezone))
        return self.opens <= local.time() < self.closes


EXCHANGES = {
    'casestudy': Exchange(code='casestudy', timezone='America/New_York', opens=time(9, 0), closes=time(16, 30),
                          currency='USD', symbol='$'),
}


def get_exchange(code):
    try:
        return EXCHANGES[code]
    except KeyError:
        raise ValueError(f'Unknown exchange {code!r}. Known: {", ".join(EXCHANGES)}') from None
