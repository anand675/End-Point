import io
import json
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

MODELS = [
    'accounts.User',
    'endpoints.MonitoringSettings',
    'endpoints.Server',
    'endpoints.Website',
    'endpoints.DailyChecklistRecord',
    'endpoints.MonitoringHistory',
    'vault.WebsiteCredential',
]


class Command(BaseCommand):
    help = ('Export users, servers, websites, history and vault entries to deploy/data/initial_data.json '
            'so deploy.sh can load them on a new server. Default location is outside the repository.')

    def add_arguments(self, parser):
        parser.add_argument('--output', default=settings.DEPLOY_DATA_FILE)
        parser.add_argument('--no-history', action='store_true', help='Skip check history and daily records.')

    def handle(self, *args, **opts):
        models = [m for m in MODELS if not (opts['no_history'] and m in (
            'endpoints.MonitoringHistory', 'endpoints.DailyChecklistRecord'))]
        buf = io.StringIO()
        call_command('dumpdata', *models, use_natural_foreign_keys=True, stdout=buf)
        data = json.loads(buf.getvalue())
        out = Path(opts['output'])
        out.parent.mkdir(parents=True, exist_ok=True)
        # ASCII-only JSON so it loads the same on any OS/locale.
        out.write_text(json.dumps(data, indent=1, ensure_ascii=True), encoding='ascii')
        counts: dict[str, int] = {}
        for row in data:
            counts[row['model']] = counts.get(row['model'], 0) + 1
        self.stdout.write(self.style.SUCCESS(f'Wrote {len(data)} records to {out}'))
        for model, n in sorted(counts.items()):
            self.stdout.write(f'  {model}: {n}')
        self.stdout.write(self.style.WARNING(
            'Secrets in this file are encrypted with your VAULT_ENCRYPTION_KEY. The server must use the SAME key '
            'for them to be readable. It is stored outside the repository; copy it to the server yourself (scp).'))
