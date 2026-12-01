"""
Start the background worker.

    python manage.py run_worker                       # defaults from settings
    python manage.py run_worker --tick 1 --max-ticks 10   # quick timing check

Stops cleanly on Ctrl+C or `docker compose stop` (SIGTERM): the current tick finishes first.
"""
import signal
import threading
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand

from worker.runner import run
from worker.schedule import Schedule, parse_times


class Command(BaseCommand):
    help = 'Run the background worker (ticker sync + price refresh loop).'

    def add_arguments(self, parser):
        parser.add_argument('--tick', type=float, default=settings.WORKER_TICK_SECONDS,
                            help='Seconds between price refreshes.')
        parser.add_argument('--sync-every', type=float, default=settings.WORKER_SYNC_INTERVAL_SECONDS,
                            help='Seconds between ticker syncs (0 = only at startup and set times).')
        parser.add_argument('--sync-at', default=settings.WORKER_SYNC_DAILY_AT,
                            help='Comma-separated times of day for a ticker sync, e.g. "16:15".')
        parser.add_argument('--max-ticks', type=int, default=None,
                            help='Stop after this many ticks (for testing).')

    def handle(self, *args, tick, sync_every, sync_at, max_ticks, **options):
        stop = threading.Event()

        def request_stop(signum, frame):
            stop.set()

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)

        schedule = Schedule(
            interval=timedelta(seconds=sync_every) if sync_every else None,
            daily_at=parse_times(sync_at),
            tz=settings.WORKER_TIMEZONE,
        )
        run(schedule, tick=tick, stop=stop, max_ticks=max_ticks)
