"""
Start the worker for one exchange:

    python manage.py run_worker --exchange casestudy
    python manage.py run_worker --exchange casestudy --refresh-mode trading_hours

Refresh mode defaults to settings.WORKER_REFRESH_MODE. Stops cleanly on Ctrl+C or `docker compose stop`.
"""
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from worker.exchanges import EXCHANGES, get_exchange
from worker.runner import REFRESH_MODES, run


class Command(BaseCommand):
    help = 'Run the background worker for one exchange.'

    def add_arguments(self, parser):
        parser.add_argument('--exchange', required=True, choices=sorted(EXCHANGES))
        parser.add_argument('--refresh-mode', choices=REFRESH_MODES, default=settings.WORKER_REFRESH_MODE,
                            help="'all': refresh prices around the clock. "
                                 "'trading_hours': only while the exchange is open.")

    def handle(self, *args, exchange, refresh_mode, **options):
        try:
            exchange = get_exchange(exchange)
        except ValueError as exc:
            raise CommandError(exc)

        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
        run(exchange, tick_seconds=settings.WORKER_TICK_SECONDS, refresh_mode=refresh_mode, stop=stop)
