import os

from django.core.management.base import BaseCommand

from accounts.models import User
from endpoints.models import MonitoringSettings


class Command(BaseCommand):
    help = ('Create the first Super Admin from INITIAL_ADMIN_USERNAME / INITIAL_ADMIN_PASSWORD (.env) '
            'when the database has no users. Does nothing otherwise.')

    def handle(self, *args, **opts):
        MonitoringSettings.get_solo()
        if User.objects.exists():
            self.stdout.write('Users already exist; skipping admin creation.')
            return
        username = os.environ.get('INITIAL_ADMIN_USERNAME', 'admin')
        password = os.environ.get('INITIAL_ADMIN_PASSWORD', '')
        if not password:
            self.stdout.write(self.style.WARNING(
                'No users exist and INITIAL_ADMIN_PASSWORD is not set in .env; no admin created. '
                'Set it and re-run, or run: python manage.py createsuperuser'))
            return
        User.objects.create_user(
            username=username, password=password, email=os.environ.get('INITIAL_ADMIN_EMAIL', ''),
            role=User.Role.SUPER_ADMIN, is_staff=True, is_superuser=True,
        )
        self.stdout.write(self.style.SUCCESS(f'Created Super Admin "{username}".'))
