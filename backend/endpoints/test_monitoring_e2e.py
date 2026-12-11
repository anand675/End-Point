"""End-to-end monitoring tests against a REAL local HTTP server (no mocks): the app goes down and up,
and we assert the status, history, alerts and the monitor loop react correctly."""
import datetime
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from endpoints.models import MonitoringHistory, MonitoringSettings, Notification, Website
from endpoints.services.scheduler import run_due_checks


class FakeApp:
    """A tiny web app whose behaviour tests can change: status, body, delay, redirect."""

    def __init__(self):
        self.status, self.body, self.ctype, self.delay, self.location = 200, b'<html>OK</html>', 'text/html', 0, None
        app = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if app.delay:
                    time.sleep(app.delay)
                try:
                    self.send_response(app.status)
                    if app.location:
                        self.send_header('Location', app.location)
                    self.send_header('Content-Type', app.ctype)
                    self.send_header('Content-Length', str(len(app.body)))
                    self.end_headers()
                    self.wfile.write(app.body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.httpd.handle_error = lambda *a: None  # clients that time out hang up on purpose
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f'http://127.0.0.1:{self.port}/'

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@override_settings(MONITOR_WORKERS=1)
class MonitorEndToEnd(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='boss', password='Passw0rd!xyz', role='SUPER_ADMIN', email='b@x.com')
        cfg = MonitoringSettings.get_solo()
        cfg.request_timeout_seconds = 2
        cfg.default_interval_minutes = 1
        cfg.save()
        self.app = FakeApp()
        self.addCleanup(lambda: self.app.stop() if self.app else None)
        self.site = Website.objects.create(application_name='CafeApp', website_url=self.app.url,
                                           endpoint_url=self.app.url, check_interval_minutes=None)

    def scan(self, minutes_later=2):
        """Pretend `minutes_later` minutes passed since the last check, then run one monitor scan."""
        Website.objects.update(last_checked_at=timezone.now() - datetime.timedelta(minutes=minutes_later))
        return run_due_checks()

    def state(self):
        self.site.refresh_from_db()
        return self.site.current_status

    def test_full_down_and_up_cycle(self):
        self.assertEqual(self.scan(), 1)
        self.assertEqual(self.state(), 'WORKING')
        self.assertEqual(Notification.objects.count(), 0)

        self.app.stop(); self.app = None                      # the application dies completely
        self.assertEqual(self.scan(), 1)
        self.assertEqual(self.state(), 'NOT_WORKING')
        # a dead port is reported as a refused connection (Linux) or a timeout (Windows)
        self.assertTrue(any(w in self.site.last_error_message.lower() for w in ('connection', 'timeout')))
        down = Notification.objects.get(kind='DOWN')
        self.assertEqual(down.title, 'CafeApp is DOWN')
        self.assertEqual(MonitoringHistory.objects.filter(is_available=False).count(), 1)
        from endpoints.models import DailyChecklistRecord
        self.assertEqual(DailyChecklistRecord.objects.get(website=self.site).status, 'NOT_WORKING')

        self.assertEqual(self.scan(), 1)                       # still down: no second alert
        self.assertEqual(Notification.objects.filter(kind='DOWN').count(), 1)

        self.app = FakeApp()                                   # it comes back (new port -> update URL)
        Website.objects.filter(pk=self.site.pk).update(endpoint_url=self.app.url, website_url=self.app.url)
        self.assertEqual(self.scan(), 1)
        self.assertEqual(self.state(), 'WORKING')
        self.assertEqual(Notification.objects.get(kind='RECOVERED').title, 'CafeApp is back UP')

    def test_error_statuses_are_down(self):
        for code in (500, 502, 503, 504, 404, 403, 401):
            self.app.status = code
            self.scan()
            self.assertEqual(self.state(), 'NOT_WORKING', f'HTTP {code} must count as down')
            self.assertEqual(self.site.last_response_code, code)
            self.app.status = 200
            self.scan()
            self.assertEqual(self.state(), 'WORKING')

    def test_redirects_are_followed(self):
        self.app.status, self.app.location = 302, self.app.url + 'x'
        self.app.body = b''
        # the redirect target is the same server which also answers 302 -> loop => down
        self.scan()
        self.assertEqual(self.state(), 'NOT_WORKING')

    def test_json_health_payload_reporting_down(self):
        self.app.ctype = 'application/json'
        self.app.body = json.dumps({'status': 'down', 'message': 'database unreachable'}).encode()
        self.scan()
        self.assertEqual(self.state(), 'NOT_WORKING')
        self.assertIn('database unreachable', self.site.last_error_message)
        self.app.body = json.dumps({'status': 'ok'}).encode()
        self.scan()
        self.assertEqual(self.state(), 'WORKING')

    def test_slow_application_times_out_and_is_down(self):
        self.app.delay = 4                                      # timeout is 2s
        started = time.monotonic()
        self.scan()
        self.assertEqual(self.state(), 'NOT_WORKING')
        self.assertIn('timeout', self.site.last_error_message.lower())
        self.assertLess(time.monotonic() - started, 15)         # bounded, retry included

    def test_check_interval_uses_global_default_when_site_has_none(self):
        self.scan()
        self.assertEqual(run_due_checks(), 0)                   # just checked: not due yet
        Website.objects.update(last_checked_at=timezone.now() - datetime.timedelta(seconds=70))
        self.assertEqual(run_due_checks(), 1)                   # >1 minute (global default) -> due

    def test_site_specific_interval_is_respected(self):
        self.site.check_interval_minutes = 10; self.site.save()
        Website.objects.update(last_checked_at=timezone.now() - datetime.timedelta(minutes=5))
        self.assertEqual(run_due_checks(), 0)
        Website.objects.update(last_checked_at=timezone.now() - datetime.timedelta(minutes=11))
        self.assertEqual(run_due_checks(), 1)

    def test_disabled_site_and_global_switch(self):
        self.site.monitoring_enabled = False; self.site.save()
        self.assertEqual(self.scan(), 0)
        self.site.monitoring_enabled = True; self.site.save()
        cfg = MonitoringSettings.get_solo(); cfg.auto_monitoring_enabled = False; cfg.save()
        self.assertEqual(self.scan(), 0)

    def test_maintenance_site_is_not_flipped_or_alerted(self):
        self.site.current_status = 'UNDER_MAINTENANCE'; self.site.save()
        self.app.stop(); self.app = None
        self.scan()
        self.assertEqual(self.state(), 'UNDER_MAINTENANCE')
        self.assertEqual(Notification.objects.count(), 0)

    def test_run_monitor_command_once(self):
        out = io.StringIO()
        Website.objects.update(last_checked_at=None)
        call_command('run_monitor', once=True, stdout=out)
        self.assertIn('Checked 1 website', out.getvalue())
        self.assertEqual(self.state(), 'WORKING')

    def test_one_broken_site_does_not_stop_the_others(self):
        bad = Website.objects.create(application_name='Dead', website_url='http://127.0.0.1:1/',
                                     endpoint_url='http://127.0.0.1:1/', check_interval_minutes=None)
        self.assertEqual(self.scan(), 2)
        bad.refresh_from_db()
        self.assertEqual(bad.current_status, 'NOT_WORKING')
        self.assertEqual(self.state(), 'WORKING')
