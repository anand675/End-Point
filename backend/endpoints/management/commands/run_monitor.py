import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from endpoints.services.scheduler import run_due_checks


class Command(BaseCommand):
    help = ('Automatic monitoring loop: every N seconds checks all websites that are due. '
            'Needs no Redis/Celery - run it as a service (deploy.sh installs one).')

    def add_arguments(self, parser):
        parser.add_argument('--interval', type=int, default=15, help='Seconds between scans (default 15).')
        parser.add_argument('--workers', type=int, default=None, help='Parallel checks (default MONITOR_WORKERS=10).')
        parser.add_argument('--once', action='store_true', help='Scan once and exit.')

    def handle(self, *args, **opts):
        self.stdout.write(f'Monitor started (scan every {opts["interval"]}s).')
        while True:
            try:
                close_old_connections()
                n = run_due_checks(max_workers=opts['workers'])
                if n:
                    self.stdout.write(f'Checked {n} website(s).')
            except Exception as exc:  # keep the loop alive on DB/network hiccups
                self.stderr.write(f'Monitor error: {exc}')
            if opts['once']:
                return
            time.sleep(opts['interval'])
