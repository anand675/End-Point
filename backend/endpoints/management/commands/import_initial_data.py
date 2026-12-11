from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

from accounts.models import User
from endpoints.models import Server, Website


class Command(BaseCommand):
    help = 'Load the exported data file (settings.DEPLOY_DATA_FILE) into an EMPTY database. Skips if data already exists (safe to re-run).'

    def add_arguments(self, parser):
        parser.add_argument('--file', default=settings.DEPLOY_DATA_FILE)
        parser.add_argument('--force', action='store_true', help='Load even if the database already has data (overwrites rows with the same ids).')

    def handle(self, *args, **opts):
        path = Path(opts['file'])
        if not path.exists():
            self.stdout.write(f'No data file at {path}; skipping data import.')
            return
        if not opts['force'] and (Website.objects.exists() or Server.objects.exists() or User.objects.exists()):
            self.stdout.write('Database already has data; skipping import (use --force to override).')
            return
        call_command('loaddata', str(path), verbosity=0)
        self.stdout.write(self.style.SUCCESS(
            f'Imported data from {path}: {User.objects.count()} users, {Server.objects.count()} servers, '
            f'{Website.objects.count()} websites.'))
