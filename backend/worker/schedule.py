"""
Decides when the ticker sync is due. It's due when any of these is true:

1. the worker just started (no sync has run yet);
2. at least `interval` has passed since the last sync (e.g. every hour);
3. a set time of day (e.g. 16:15 in America/New_York, after market close) has passed since
   the last sync.

Pure logic: it's given the current time, so it can be tested without sleeping.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


class Schedule:
    def __init__(self, interval=timedelta(hours=1), daily_at=(), tz='America/New_York'):
        self.interval = interval
        self.daily_at = tuple(daily_at)
        self.tz = ZoneInfo(tz)
        self.last_sync = None

    def sync_due(self, now):
        """Return the reason a sync is due at `now` (an aware datetime), or None if it isn't."""
        if self.last_sync is None:
            return 'startup'
        if self.interval and now - self.last_sync >= self.interval:
            return 'interval'
        for at in self.daily_at:
            if self.last_sync < self._latest(at, now) <= now:
                return f'daily {at.strftime("%H:%M")}'
        return None

    def mark_synced(self, now):
        self.last_sync = now

    def _latest(self, at, now):
        """The most recent occurrence of time-of-day `at` (in self.tz) at or before `now`."""
        local_now = now.astimezone(self.tz)
        candidate = datetime.combine(local_now.date(), at, tzinfo=self.tz)
        if candidate > local_now:
            candidate -= timedelta(days=1)
        return candidate


def parse_times(values):
    """'16:15,09:00' -> (time(16, 15), time(9, 0))."""
    return tuple(time.fromisoformat(v.strip()) for v in values.split(',') if v.strip())
