"""
The worker's two jobs. Each runs one full pass and returns a summary of what it did.

STUBS: they simulate the work (log and sleep for roughly as long as the real job is
expected to take) so the loop's timing can be checked first. No API calls, no database.
"""
import logging
import random
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Roughly how long each real job should take (seconds), based on the measured API latency
# (~0.3-0.5s per call) plus a database write.
SIMULATED_SYNC_SECONDS = (0.8, 1.2)     # /tickers/ + /prices/ + upsert + mark inactive
SIMULATED_REFRESH_SECONDS = (0.3, 0.6)  # /prices/ + update changed rows


@dataclass
class SyncResult:
    inserted: int = 0
    updated: int = 0
    deactivated: int = 0
    api_calls: int = 0
    seconds: float = 0.0


@dataclass
class RefreshResult:
    tickers: int = 0
    changed: int = 0
    api_calls: int = 0
    seconds: float = 0.0


def sync_tickers():
    """
    Fetch every listed ticker and its price, upsert them into Security, and mark tickers
    missing from the list as inactive. (Stub: simulates the work.)
    """
    started = time.monotonic()
    time.sleep(random.uniform(*SIMULATED_SYNC_SECONDS))
    result = SyncResult(api_calls=2, seconds=time.monotonic() - started)
    logger.info('sync_tickers: done in %.2fs (stub)', result.seconds)
    return result


def refresh_prices():
    """
    Fetch prices for active tickers and write only the ones that changed. (Stub: simulates the work.)
    """
    started = time.monotonic()
    time.sleep(random.uniform(*SIMULATED_REFRESH_SECONDS))
    result = RefreshResult(api_calls=1, seconds=time.monotonic() - started)
    logger.info('refresh_prices: done in %.2fs (stub)', result.seconds)
    return result
