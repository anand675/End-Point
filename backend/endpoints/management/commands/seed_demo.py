import secrets

from django.core.management.base import BaseCommand

from accounts.models import User
from endpoints.models import MonitoringSettings, Website


class Command(BaseCommand):
    help = 'Create a Super Admin (if missing) and a few sample websites for local development.'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='admin')
        parser.add_argument('--password', default='')
        parser.add_argument('--no-samples', action='store_true')

    def handle(self, *args, **opts):
        MonitoringSettings.get_solo()
        user, created = User.objects.get_or_create(
            username=opts['username'],
            defaults={'role': User.Role.SUPER_ADMIN, 'is_staff': True, 'is_superuser': True,
                      'email': 'admin@example.com'},
        )
        if created:
            pw = opts['password'] or secrets.token_urlsafe(12)
            user.set_password(pw)
            user.save()
            self.stdout.write(self.style.SUCCESS(f'Created Super Admin "{user.username}" with password: {pw}'))
        else:
            self.stdout.write(f'User "{user.username}" already exists.')

        if opts['no_samples']:
            return
        samples = [
            ('Example Home', 'https://example.com'),
            ('HTTPBin Status', 'https://httpbin.org/status/200'),
            ('Broken Sample', 'https://httpbin.org/status/503'),
        ]
        for name, url in samples:
            Website.objects.get_or_create(
                application_name=name,
                defaults={'website_url': url, 'endpoint_url': url},
            )
        self.stdout.write(self.style.SUCCESS('Sample websites ready.'))
