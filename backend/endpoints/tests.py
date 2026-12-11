import datetime
import io
from io import BytesIO
from unittest import mock

import openpyxl
import requests
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from endpoints.models import DailyChecklistRecord, MonitoringHistory, MonitoringSettings, Notification, Server, Website
from endpoints.services.monitor import check_website_endpoint
from endpoints.tasks import run_scheduled_monitoring


def make_user(role, **kw):
    return User.objects.create_user(username=f'u_{role.lower()}', password='Passw0rd!xyz', role=role, **kw)


def make_server(name='Srv', **kw):
    return Server.objects.create(name=name, host='10.0.0.1', username='root', **kw)


def grant(user, *servers):
    for srv in servers:
        srv.allowed_users.add(user)


def make_site(name='App', url='https://example.com', **kw):
    return Website.objects.create(application_name=name, website_url=url, endpoint_url=url, **kw)


class FakeResp:
    def __init__(self, code=200, headers=None, payload=None):
        self.status_code = code
        self.reason = 'OK'
        self.headers = headers or {}
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError
        return self._payload


@override_settings(DEBUG=True)
@override_settings(MONITOR_WORKERS=1)
class MonitorTests(TestCase):
    def test_serial_numbers_increment(self):
        a, b = make_site('A', 'https://a.com'), make_site('B', 'https://b.com')
        self.assertEqual((a.serial_number, b.serial_number), (1, 2))

    @mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None)
    @mock.patch('endpoints.services.monitor.requests.get', return_value=FakeResp(200))
    def test_working_check_records_history_and_daily(self, *_):
        site = make_site()
        h = check_website_endpoint(site)
        site.refresh_from_db()
        self.assertEqual(site.current_status, Website.Status.WORKING)
        self.assertTrue(h.is_available)
        self.assertEqual(DailyChecklistRecord.objects.filter(website=site).count(), 1)

    @mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None)
    @mock.patch('endpoints.services.monitor.requests.get',
                return_value=FakeResp(200, {'Content-Type': 'application/json'}, {'status': 'down'}))
    def test_json_payload_down_marks_failed(self, *_):
        site = make_site()
        check_website_endpoint(site)
        site.refresh_from_db()
        self.assertEqual(site.current_status, Website.Status.NOT_WORKING)

    @mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None)
    @mock.patch('endpoints.services.monitor.requests.get', return_value=FakeResp(200))
    def test_auto_check_keeps_maintenance(self, *_):
        site = make_site(current_status=Website.Status.UNDER_MAINTENANCE)
        check_website_endpoint(site, source=MonitoringHistory.Source.AUTO)
        site.refresh_from_db()
        self.assertEqual(site.current_status, Website.Status.UNDER_MAINTENANCE)

    @mock.patch('endpoints.services.scheduler.check_website_endpoint')
    def test_scheduler_respects_interval(self, check):
        due = make_site('Due', 'https://due.com', check_interval_minutes=5)
        fresh = make_site('Fresh', 'https://fresh.com', check_interval_minutes=5,
                          last_checked_at=timezone.now())
        stale = make_site('Stale', 'https://stale.com', check_interval_minutes=5,
                          last_checked_at=timezone.now() - datetime.timedelta(minutes=10))
        self.assertEqual(run_scheduled_monitoring(), 2)
        called = {c.args[0].pk for c in check.call_args_list}
        self.assertEqual(called, {due.pk, stale.pk})
        self.assertNotIn(fresh.pk, called)


@override_settings(DEBUG=True)
class ApiTests(TestCase):
    def setUp(self):
        self.admin = make_user('ADMIN')
        self.viewer = make_user('VIEWER')
        self.dev = make_user('DEVELOPER')
        self.client = APIClient()

    def test_requires_auth(self):
        self.assertEqual(self.client.get('/api/endpoints/websites/').status_code, 401)

    def test_viewer_cannot_create_but_admin_can(self):
        payload = {'application_name': 'X', 'website_url': 'https://x.com', 'endpoint_url': 'https://x.com',
                   'admin_password': 'secret'}
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.post('/api/endpoints/websites/', payload).status_code, 403)
        self.client.force_authenticate(self.admin)
        r = self.client.post('/api/endpoints/websites/', payload)
        self.assertEqual(r.status_code, 201)
        self.assertNotIn('admin_password', r.data)
        self.assertTrue(r.data['has_admin_password'])
        self.assertNotIn('secret', str(r.data))

    PEM = '-----BEGIN RSA PRIVATE KEY-----\nabc123\n-----END RSA PRIVATE KEY-----\n'

    def test_pem_key_stored_encrypted_and_never_returned(self):
        self.client.force_authenticate(self.admin)
        r = self.client.post('/api/endpoints/websites/', {
            'application_name': 'K', 'website_url': 'https://k.com',
            'pem_key': self.PEM, 'pem_filename': 'k.pem'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data['has_pem_key'])
        self.assertNotIn('abc123', str(r.data))
        site = Website.objects.get(pk=r.data['id'])
        self.assertNotIn('abc123', site.pem_key_encrypted)
        self.assertEqual(site.get_pem_key(), self.PEM)

    def test_pem_rejects_non_private_key(self):
        self.client.force_authenticate(self.admin)
        r = self.client.post('/api/endpoints/websites/', {
            'application_name': 'K', 'website_url': 'https://k.com', 'pem_key': 'hello'})
        self.assertEqual(r.status_code, 400)

    def test_pem_download_needs_vault_access_and_reauth_and_can_be_removed(self):
        site = make_site()
        site.set_pem_key(self.PEM, 'k.pem')
        site.save()
        url = f'/api/endpoints/websites/{site.id}/download_pem/'
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(url, {'password': 'Passw0rd!xyz'}).status_code, 403)  # no vault access
        self.admin.can_access_credentials = True
        self.admin.save()
        self.assertEqual(self.client.post(url, {'password': 'bad'}).status_code, 403)
        r = self.client.post(url, {'password': 'Passw0rd!xyz'})
        self.assertEqual(r.data['content'], self.PEM)
        self.assertEqual(r.data['filename'], 'k.pem')
        # removal
        r = self.client.patch(f'/api/endpoints/websites/{site.id}/', {'remove_pem_key': True})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(r.data['has_pem_key'])

    def test_endpoint_defaults_to_website_url(self):
        self.client.force_authenticate(self.admin)
        r = self.client.post('/api/endpoints/websites/', {'application_name': 'Mini', 'website_url': 'https://mini.com'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['endpoint_url'], 'https://mini.com')

    def test_developer_can_update_status_not_delete(self):
        srv = make_server(); grant(self.dev, srv)
        site = make_site(server=srv)
        self.client.force_authenticate(self.dev)
        r = self.client.post(f'/api/endpoints/websites/{site.id}/update_status/',
                             {'status': 'UNDER_MAINTENANCE', 'notes': 'patching'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(DailyChecklistRecord.objects.get(website=site).status, 'UNDER_MAINTENANCE')
        self.assertEqual(self.client.delete(f'/api/endpoints/websites/{site.id}/').status_code, 403)

    def test_viewer_cannot_update_status(self):
        site = make_site()
        self.client.force_authenticate(self.viewer)
        r = self.client.post(f'/api/endpoints/websites/{site.id}/update_status/', {'status': 'WORKING'})
        self.assertEqual(r.status_code, 403)

    def test_checklist_record_rejects_future(self):
        srv = make_server(); grant(self.dev, srv)
        site = make_site(server=srv)
        self.client.force_authenticate(self.dev)
        future = (timezone.localdate() + datetime.timedelta(days=2)).isoformat()
        r = self.client.post('/api/endpoints/checklist/record/',
                             {'website': site.id, 'status': 'WORKING', 'date': future})
        self.assertEqual(r.status_code, 400)

    def test_checklist_sheet_includes_unchecked(self):
        srv = make_server(); grant(self.viewer, srv)
        make_site(server=srv)
        self.client.force_authenticate(self.viewer)
        r = self.client.get('/api/endpoints/checklist/sheet/')
        self.assertEqual(len(r.data['rows']), 1)
        self.assertIsNone(r.data['rows'][0]['record'])

    def test_dashboard(self):
        srv = make_server(); grant(self.viewer, srv)
        make_site(current_status=Website.Status.NOT_WORKING, server=srv)
        self.client.force_authenticate(self.viewer)
        r = self.client.get('/api/endpoints/dashboard/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['total'], 1)
        self.assertEqual(r.data['by_status']['NOT_WORKING'], 1)
        self.assertEqual(len(r.data['trend']), 14)

    def test_reports(self):
        make_site()
        self.client.force_authenticate(self.viewer)
        for fmt in ('xlsx', 'pdf'):
            r = self.client.get(f'/api/endpoints/reports/daily/?file_type={fmt}')
            self.assertEqual(r.status_code, 200, fmt)
        self.assertEqual(self.client.get('/api/endpoints/reports/nope/').status_code, 400)
        self.assertEqual(self.client.get('/api/endpoints/reports/daily/?date=bad').status_code, 400)

    def test_reveal_admin_password_needs_credential_access_and_reauth(self):
        site = make_site()
        site.set_admin_password('hunter2')
        site.save()
        url = f'/api/endpoints/websites/{site.id}/reveal_admin_password/'
        self.client.force_authenticate(self.admin)  # no vault permission
        self.assertEqual(self.client.post(url, {'password': 'Passw0rd!xyz'}).status_code, 403)
        self.admin.can_access_credentials = True
        self.admin.save()
        self.assertEqual(self.client.post(url, {'password': 'wrong'}).status_code, 403)
        r = self.client.post(url, {'password': 'Passw0rd!xyz'})
        self.assertEqual(r.data['password'], 'hunter2')

    def test_excel_import_dry_run_then_confirm(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = '2026-01-05'
        ws.append(['Application Name', 'Endpoint', 'Status', 'Notes'])
        ws.append(['Alpha', 'alpha.example.com', 'Working', ''])
        ws.append(['Beta', 'beta.example.com', 'Down', 'oops'])
        buf = BytesIO()
        wb.save(buf)
        self.client.force_authenticate(self.admin)

        def upload(confirm):
            f = SimpleUploadedFile('x.xlsx', buf.getvalue())
            return self.client.post('/api/endpoints/import-excel/', {'file': f, 'confirm': confirm}, format='multipart')

        r = upload('false')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['new_applications_count'], 2)
        self.assertEqual(Website.objects.count(), 0)
        r = upload('true')
        self.assertEqual(r.data['imported_apps_count'], 2)
        self.assertEqual(Website.objects.count(), 2)
        r = upload('true')  # idempotent
        self.assertEqual(r.data['imported_apps_count'], 0)
        self.assertEqual(r.data['skipped_existing_dates'], 2)


PEM = '-----BEGIN RSA PRIVATE KEY-----\nabc123\n-----END RSA PRIVATE KEY-----\n'


@override_settings(DEBUG=True)
class ServerTests(TestCase):
    def setUp(self):
        self.vault_user = make_user('ADMIN', can_access_credentials=True)
        self.plain_user = User.objects.create_user(username='plain', password='Passw0rd!xyz', role='DEVOPS')
        self.client = APIClient()
        self.payload = {'name': 'Prod 1', 'host': '10.0.0.5', 'port': 22, 'username': 'ubuntu',
                        'auth_type': 'PASSWORD', 'password': 's3cret'}

    def test_create_hides_secret_and_encrypts(self):
        self.client.force_authenticate(self.vault_user)
        r = self.client.post('/api/endpoints/servers/', self.payload)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data['has_password'])
        self.assertNotIn('s3cret', str(r.data))
        srv = Server.objects.get()
        self.assertNotIn('s3cret', srv.password_encrypted)
        self.assertEqual(srv.get_password(), 's3cret')

    def test_requires_secret_for_chosen_method(self):
        self.client.force_authenticate(self.vault_user)
        bad = dict(self.payload, auth_type='PEM')
        del bad['password']
        self.assertEqual(self.client.post('/api/endpoints/servers/', bad).status_code, 400)
        bad2 = dict(self.payload, host='ssh://user@host')
        self.assertEqual(self.client.post('/api/endpoints/servers/', bad2).status_code, 400)

    def test_users_without_vault_access_can_list_but_not_manage_or_test(self):
        srv = Server.objects.create(name='S', host='h', username='u')
        srv.allowed_users.add(self.plain_user)
        self.client.force_authenticate(self.plain_user)
        self.assertEqual(self.client.get('/api/endpoints/servers/').status_code, 200)
        self.assertEqual(len(self.client.get('/api/endpoints/servers/options/').data), 1)
        self.assertEqual(self.client.post('/api/endpoints/servers/', self.payload).status_code, 403)
        self.assertEqual(self.client.post('/api/endpoints/servers/test/', {'host': 'h', 'username': 'u', 'password': 'p'}).status_code, 403)

    @mock.patch('endpoints.views.test_ssh_connection', return_value=(True, 'Connected', 12))
    def test_saved_server_test_records_result_using_stored_secret(self, ssh):
        self.client.force_authenticate(self.vault_user)
        sid = self.client.post('/api/endpoints/servers/', self.payload).data['id']
        r = self.client.post('/api/endpoints/servers/test/', {'id': sid})
        self.assertTrue(r.data['ok'])
        self.assertEqual(ssh.call_args.kwargs['password'], 's3cret')
        srv = Server.objects.get(pk=sid)
        self.assertTrue(srv.last_test_ok)
        self.assertIsNotNone(srv.last_tested_at)

    @mock.patch('endpoints.views.test_ssh_connection', return_value=(False, 'Authentication failed', None))
    def test_unsaved_test_and_failure_recorded(self, ssh):
        self.client.force_authenticate(self.vault_user)
        r = self.client.post('/api/endpoints/servers/test/', {'host': '1.2.3.4', 'username': 'root', 'password': 'x'})
        self.assertFalse(r.data['ok'])
        self.assertEqual(Server.objects.count(), 0)

    def test_website_picks_server_and_gets_label(self):
        self.client.force_authenticate(self.vault_user)
        sid = self.client.post('/api/endpoints/servers/', self.payload).data['id']
        r = self.client.post('/api/endpoints/websites/', {
            'application_name': 'A', 'website_url': 'https://a.com', 'server': sid})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['server_label'], 'Prod 1')
        self.assertEqual(r.data['server_name'], 'Prod 1')
        # deleting the server detaches, not deletes, the website
        self.client.delete(f'/api/endpoints/servers/{sid}/')
        self.assertEqual(Website.objects.get().server, None)

    def test_switching_auth_method_clears_old_secret(self):
        self.client.force_authenticate(self.vault_user)
        sid = self.client.post('/api/endpoints/servers/', self.payload).data['id']
        r = self.client.patch(f'/api/endpoints/servers/{sid}/', {'auth_type': 'PEM', 'pem_key': PEM, 'pem_filename': 'k.pem'})
        self.assertEqual(r.status_code, 200, r.data)
        srv = Server.objects.get(pk=sid)
        self.assertEqual(srv.password_encrypted, '')
        self.assertEqual(srv.get_pem_key(), PEM)


class SshServiceTests(TestCase):
    def test_requires_credentials(self):
        from endpoints.services.ssh import test_ssh_connection
        ok, msg, _ = test_ssh_connection('h', 22, 'u')
        self.assertFalse(ok)

    def test_bad_key_is_reported_not_raised(self):
        from endpoints.services.ssh import test_ssh_connection
        ok, msg, _ = test_ssh_connection('h', 22, 'u', pem=PEM)
        self.assertFalse(ok)
        self.assertIn('key', msg.lower())

    @mock.patch('endpoints.services.ssh.paramiko.SSHClient')
    def test_success_and_auth_failure(self, client_cls):
        import paramiko
        from endpoints.services.ssh import test_ssh_connection
        ok, msg, ms = test_ssh_connection('h', 22, 'u', password='p')
        self.assertTrue(ok)
        client_cls.return_value.connect.side_effect = paramiko.AuthenticationException()
        ok, msg, _ = test_ssh_connection('h', 22, 'u', password='bad')
        self.assertFalse(ok)
        self.assertIn('Authentication failed', msg)


@override_settings(DEBUG=True)
class BulkAddTests(TestCase):
    def setUp(self):
        self.admin = make_user('ADMIN')
        self.viewer = make_user('VIEWER')
        self.server = Server.objects.create(name='Test Box', host='10.0.0.9', username='u')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.url = '/api/endpoints/websites/bulk/'

    def post(self, **kw):
        return self.client.post(self.url, kw, format='multipart')

    def test_preview_does_not_save_then_confirm_creates_on_server(self):
        text = 'Alpha, alpha.example.com\nBeta\thttps://beta.example.com/health\nGamma https://gamma.example.com'
        r = self.post(text=text, server=self.server.id, environment='TESTING')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['counts']['new'], 3)
        self.assertEqual(Website.objects.count(), 0)
        r = self.post(text=text, server=self.server.id, environment='TESTING', confirm='true')
        self.assertEqual(r.data['created'], 3)
        a = Website.objects.get(application_name='Alpha')
        self.assertEqual(a.endpoint_url, 'https://alpha.example.com')
        self.assertEqual(a.server, self.server)
        self.assertEqual(a.environment, 'TESTING')
        self.assertEqual(a.server_name, 'Test Box')

    def test_flags_invalid_existing_and_repeated_rows(self):
        make_site('Existing', 'https://e.com')
        text = 'Existing, e2.com\nNew1, new1.com\nnew1, other.com\nBadUrl, notaurl\n, x.com'
        r = self.post(text=text, confirm='true')
        c = r.data['counts']
        self.assertEqual((c['new'], c['exists'], c['duplicate'], c['invalid']), (1, 1, 1, 2))
        self.assertEqual(Website.objects.count(), 2)  # Existing + New1

    def test_csv_file_with_header(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_bytes = b'Application Name,Endpoint URL\nOne,one.test.com\nTwo,two.test.com\n'
        f = SimpleUploadedFile('apps.csv', csv_bytes)
        r = self.post(file=f, confirm='true')
        self.assertEqual(r.data['created'], 2, r.data)

    def test_excel_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['Name', 'Endpoint'])
        ws.append(['X1', 'x1.test.com'])
        ws.append(['X2', 'x2.test.com'])
        buf = BytesIO()
        wb.save(buf)
        r = self.post(file=SimpleUploadedFile('a.xlsx', buf.getvalue()), confirm='true')
        self.assertEqual(r.data['created'], 2, r.data)

    def test_viewer_forbidden_and_empty_rejected(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.post(text='A, a.com').status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.post(text='   ').status_code, 400)
        self.assertEqual(self.post(text='A, a.com', server=9999).status_code, 400)


@override_settings(DEBUG=True)
class BulkDeleteTests(TestCase):
    def setUp(self):
        self.admin = make_user('ADMIN')
        self.viewer = make_user('VIEWER')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.url = '/api/endpoints/websites/bulk_delete/'
        for i in range(5):
            make_site(f'S{i}', f'https://s{i}.com')

    def test_delete_selected_ids_only(self):
        ids = list(Website.objects.values_list('id', flat=True))[:2]
        r = self.client.post(self.url, {'ids': ids}, format='json')
        self.assertEqual(r.data['deleted'], 2)
        self.assertEqual(Website.objects.count(), 3)

    def test_delete_all_matching_filter_leaves_others(self):
        Website.objects.filter(application_name__in=['S0', 'S1']).update(environment='TESTING')
        r = self.client.post(self.url + '?environment=TESTING', {'all': True}, format='json')
        self.assertEqual(r.data['deleted'], 2)
        self.assertEqual(Website.objects.count(), 3)

    def test_delete_all_without_filter_and_history_removed(self):
        site = Website.objects.first()
        MonitoringHistory.objects.create(website=site, status='WORKING')
        r = self.client.post(self.url, {'all': True}, format='json')
        self.assertEqual(r.data['deleted'], 5)
        self.assertEqual(MonitoringHistory.objects.count(), 0)

    def test_permission_and_validation(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.post(self.url, {'all': True}, format='json').status_code, 403)
        self.assertEqual(Website.objects.count(), 5)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.url, {'ids': []}, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.url, {'ids': ['x']}, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 400)


def _ppk_text(key_type, pub_blob, priv_blob, encryption='none'):
    import base64
    def wrap(b):
        enc = base64.b64encode(b).decode()
        return [enc[i:i + 64] for i in range(0, len(enc), 64)]
    pub, priv = wrap(pub_blob), wrap(priv_blob)
    return '\n'.join([f'PuTTY-User-Key-File-2: {key_type}', f'Encryption: {encryption}', 'Comment: test',
                      f'Public-Lines: {len(pub)}', *pub, f'Private-Lines: {len(priv)}', *priv, 'Private-MAC: 00']) + '\n'


def _s(b):
    import struct
    return struct.pack('>I', len(b)) + b


def _mp(n):
    b = n.to_bytes((n.bit_length() + 8) // 8, 'big')
    return _s(b)


@override_settings(DEBUG=True)
class PpkTests(TestCase):
    def test_rsa_ppk_converts_to_same_key_and_paramiko_can_load_it(self):
        import io as _io
        import paramiko
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from endpoints.services.ppk import normalize_private_key
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        nums = key.private_numbers()
        pub = _s(b'ssh-rsa') + _mp(nums.public_numbers.e) + _mp(nums.public_numbers.n)
        priv = _mp(nums.d) + _mp(nums.p) + _mp(nums.q) + _mp(nums.iqmp)
        pem = normalize_private_key(_ppk_text('ssh-rsa', pub, priv))
        self.assertIn('BEGIN RSA PRIVATE KEY', pem)
        back = serialization.load_pem_private_key(pem.encode(), None)
        self.assertEqual(back.private_numbers(), nums)
        loaded = paramiko.RSAKey.from_private_key(_io.StringIO(pem))
        self.assertEqual(loaded.get_bits(), 2048)

    def test_ed25519_ppk(self):
        import io as _io
        import paramiko
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
        from endpoints.services.ppk import normalize_private_key
        key = ed25519.Ed25519PrivateKey.generate()
        seed = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        pubraw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        pem = normalize_private_key(_ppk_text('ssh-ed25519', _s(b'ssh-ed25519') + _s(pubraw), _s(seed)))
        self.assertIn('OPENSSH PRIVATE KEY', pem)
        paramiko.Ed25519Key.from_private_key(_io.StringIO(pem))

    def test_encrypted_and_garbage_rejected_pem_passthrough(self):
        from endpoints.services.ppk import normalize_private_key
        with self.assertRaises(ValueError) as cm:
            normalize_private_key(_ppk_text('ssh-rsa', b'x', b'y', encryption='aes256-cbc'))
        self.assertIn('passphrase', str(cm.exception))
        with self.assertRaises(ValueError):
            normalize_private_key('PuTTY-User-Key-File-2: ssh-rsa\nEncryption: none\nPublic-Lines: 1\n!!!\nPrivate-Lines: 1\n!!!')
        with self.assertRaises(ValueError):
            normalize_private_key('hello')
        self.assertEqual(normalize_private_key(PEM), PEM)

    def test_server_accepts_ppk_upload_and_stores_converted_pem(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        n = key.private_numbers()
        ppk = _ppk_text('ssh-rsa', _s(b'ssh-rsa') + _mp(n.public_numbers.e) + _mp(n.public_numbers.n),
                        _mp(n.d) + _mp(n.p) + _mp(n.q) + _mp(n.iqmp))
        user = make_user('ADMIN', can_access_credentials=True)
        c = APIClient()
        c.force_authenticate(user)
        r = c.post('/api/endpoints/servers/', {'name': 'P', 'host': '1.2.3.4', 'username': 'u',
                                                'auth_type': 'PEM', 'pem_key': ppk, 'pem_filename': 'k.ppk'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn('BEGIN RSA PRIVATE KEY', Server.objects.get().get_pem_key())


@override_settings(DEBUG=True)
class DeploySeedTests(TestCase):
    def _export(self, tmp, **kw):
        from django.core.management import call_command
        out = tmp + '/data.json'
        call_command('export_local_data', output=out, stdout=io.StringIO(), **kw)
        return out

    def test_export_import_roundtrip_keeps_secrets_readable(self):
        import tempfile
        from django.core.management import call_command
        from vault.models import WebsiteCredential
        admin = make_user('ADMIN', can_access_credentials=True)
        srv = Server.objects.create(name='Box', host='10.1.1.1', username='root')
        srv.set_password('pw-123')
        srv.save()
        site = make_site('Shop', 'https://shop.example.com', server=srv)
        check = site.history.create(status='WORKING', is_available=True)
        cred = WebsiteCredential(application_name='Shop', username='u')
        cred.set_password('vault-pw')
        cred.save()
        with tempfile.TemporaryDirectory() as tmp:
            path = self._export(tmp)
            raw = open(path, encoding='ascii').read()
            self.assertNotIn('pw-123', raw)       # still encrypted in the file
            self.assertNotIn('vault-pw', raw)
            # simulate a brand-new server database
            WebsiteCredential.objects.all().delete()
            Website.objects.all().delete()
            Server.objects.all().delete()
            User.objects.all().delete()
            out = io.StringIO()
            call_command('import_initial_data', file=path, stdout=out)
        self.assertEqual(User.objects.get().username, admin.username)
        self.assertTrue(User.objects.get().check_password('Passw0rd!xyz'))
        site2 = Website.objects.get()
        self.assertEqual(site2.server.get_password(), 'pw-123')
        self.assertEqual(site2.history.count(), 1)
        self.assertEqual(WebsiteCredential.objects.get().get_password(), 'vault-pw')

    def test_import_skips_when_database_has_data(self):
        import tempfile
        from django.core.management import call_command
        make_site('Existing', 'https://e.com')
        with tempfile.TemporaryDirectory() as tmp:
            path = self._export(tmp)
            Website.objects.get().delete()
            make_site('Different', 'https://d.com')
            out = io.StringIO()
            call_command('import_initial_data', file=path, stdout=out)
        self.assertIn('skipping', out.getvalue().lower())
        self.assertEqual([w.application_name for w in Website.objects.all()], ['Different'])

    def test_missing_file_is_a_noop(self):
        from django.core.management import call_command
        out = io.StringIO()
        call_command('import_initial_data', file='/nonexistent/x.json', stdout=out)
        self.assertIn('skipping', out.getvalue().lower())

    @mock.patch.dict('os.environ', {'INITIAL_ADMIN_USERNAME': 'boss', 'INITIAL_ADMIN_PASSWORD': 'Str0ng-Pass-123'})
    def test_create_admin_only_when_no_users(self):
        from django.core.management import call_command
        call_command('create_admin', stdout=io.StringIO())
        boss = User.objects.get(username='boss')
        self.assertEqual(boss.role, 'SUPER_ADMIN')
        self.assertTrue(boss.check_password('Str0ng-Pass-123'))
        call_command('create_admin', stdout=io.StringIO())   # re-run: no duplicate / no change
        self.assertEqual(User.objects.count(), 1)

    @mock.patch.dict('os.environ', {'INITIAL_ADMIN_PASSWORD': ''})
    def test_create_admin_without_password_creates_nothing(self):
        from django.core.management import call_command
        call_command('create_admin', stdout=io.StringIO())
        self.assertEqual(User.objects.count(), 0)


@override_settings(MONITOR_WORKERS=1)
class SchedulerTests(TestCase):
    @mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None)
    @mock.patch('endpoints.services.monitor.requests.get')
    def test_run_due_checks_marks_down_site_and_skips_recent(self, get, _ssl):
        from endpoints.services.scheduler import run_due_checks
        get.side_effect = requests.exceptions.ConnectionError('refused')
        site = make_site('Down', 'https://down.example.com')
        self.assertEqual(run_due_checks(max_workers=2), 1)
        site.refresh_from_db()
        self.assertEqual(site.current_status, Website.Status.NOT_WORKING)
        self.assertEqual(site.history.filter(check_source='AUTO').count(), 1)
        self.assertEqual(run_due_checks(max_workers=2), 0)   # interval not elapsed yet

    def test_disabled_monitoring_checks_nothing(self):
        from endpoints.services.scheduler import run_due_checks
        make_site('A', 'https://a.example.com')
        cfg = MonitoringSettings.get_solo(); cfg.auto_monitoring_enabled = False; cfg.save()
        self.assertEqual(run_due_checks(), 0)


class AccessControlTests(TestCase):
    """Admins see/add everything. Others see only servers an admin granted, and add only if allowed."""

    def setUp(self):
        self.admin = make_user('ADMIN')
        self.dev = User.objects.create_user(username='dev1', password='Passw0rd!xyz', role='DEVELOPER')
        self.dev_server = make_server('dev-server')
        self.prod_server = make_server('prod-server')
        self.dev_site = make_site('DevApp', 'https://dev.example.com', server=self.dev_server)
        self.prod_site = make_site('ProdApp', 'https://prod.example.com', server=self.prod_server)
        self.loose_site = make_site('NoServer', 'https://none.example.com')
        grant(self.dev, self.dev_server)
        self.client = APIClient()

    def names(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        data = r.data['results'] if isinstance(r.data, dict) and 'results' in r.data else r.data
        return sorted(x.get('application_name') or x.get('name') for x in data)

    def test_developer_sees_only_granted_server_and_its_websites(self):
        self.client.force_authenticate(self.dev)
        self.assertEqual(self.names('/api/endpoints/websites/'), ['DevApp'])
        self.assertEqual(self.names('/api/endpoints/servers/'), ['dev-server'])
        self.assertEqual(len(self.client.get('/api/endpoints/servers/options/').data), 1)
        self.assertEqual(self.client.get(f'/api/endpoints/websites/{self.prod_site.id}/').status_code, 404)
        self.assertEqual(self.client.get('/api/endpoints/dashboard/').data['total'], 1)
        self.assertEqual(len(self.client.get('/api/endpoints/checklist/sheet/').data['rows']), 1)

    def test_admin_sees_everything(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(len(self.names('/api/endpoints/websites/')), 3)
        self.assertEqual(len(self.names('/api/endpoints/servers/')), 2)

    def test_cannot_add_anything_without_admin_permission(self):
        self.client.force_authenticate(self.dev)
        payload = {'application_name': 'New', 'website_url': 'https://n.com', 'server': self.dev_server.id}
        self.assertEqual(self.client.post('/api/endpoints/websites/', payload).status_code, 403)
        self.assertEqual(self.client.post('/api/endpoints/websites/bulk/', {'text': 'a, https://a.com', 'server': self.dev_server.id}).status_code, 403)
        srv = {'name': 'mine', 'host': 'h', 'username': 'u', 'auth_type': 'PASSWORD', 'password': 'p'}
        self.assertEqual(self.client.post('/api/endpoints/servers/', srv).status_code, 403)

    def test_granted_user_can_add_only_on_their_servers(self):
        self.dev.can_add_websites = True; self.dev.save()
        self.client.force_authenticate(self.dev)
        ok = {'application_name': 'New', 'website_url': 'https://n.com', 'server': self.dev_server.id}
        self.assertEqual(self.client.post('/api/endpoints/websites/', ok).status_code, 201)
        bad = dict(ok, application_name='Bad', server=self.prod_server.id)
        self.assertEqual(self.client.post('/api/endpoints/websites/', bad).status_code, 400)
        none = {'application_name': 'NoSrv', 'website_url': 'https://s.com'}
        self.assertEqual(self.client.post('/api/endpoints/websites/', none).status_code, 400)
        # cannot move an existing site onto a server they cannot see, nor touch others' sites
        mine = Website.objects.get(application_name='New')
        self.assertEqual(self.client.patch(f'/api/endpoints/websites/{mine.id}/', {'server': self.prod_server.id}).status_code, 400)
        self.assertEqual(self.client.delete(f'/api/endpoints/websites/{self.prod_site.id}/').status_code, 404)

    def test_bulk_add_requires_an_allowed_server(self):
        self.dev.can_add_websites = True; self.dev.save()
        self.client.force_authenticate(self.dev)
        body = {'text': 'a, https://a.example.com', 'confirm': 'true'}
        self.assertEqual(self.client.post('/api/endpoints/websites/bulk/', body).status_code, 400)
        self.assertEqual(self.client.post('/api/endpoints/websites/bulk/', dict(body, server=self.prod_server.id)).status_code, 400)
        r = self.client.post('/api/endpoints/websites/bulk/', dict(body, server=self.dev_server.id))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['created'], 1)

    def test_bulk_delete_is_limited_to_visible_websites(self):
        self.dev.can_add_websites = True; self.dev.save()
        self.client.force_authenticate(self.dev)
        r = self.client.post('/api/endpoints/websites/bulk_delete/', {'all': True}, format='json')
        self.assertEqual(r.data['deleted'], 1)
        self.assertTrue(Website.objects.filter(pk=self.prod_site.pk).exists())

    def test_user_allowed_to_add_servers_gets_access_and_manages_only_their_own(self):
        self.dev.can_add_servers = True; self.dev.save()
        self.client.force_authenticate(self.dev)
        srv = {'name': 'mine', 'host': 'h', 'username': 'u', 'auth_type': 'PASSWORD', 'password': 'p'}
        r = self.client.post('/api/endpoints/servers/', srv)
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data['can_edit'])
        self.assertIn('mine', self.names('/api/endpoints/servers/'))
        # a server granted by the admin is visible but not editable
        self.assertEqual(self.client.patch(f'/api/endpoints/servers/{self.dev_server.id}/', {'description': 'x'}).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/endpoints/servers/{self.dev_server.id}/').status_code, 403)
        mine = Server.objects.get(name='mine')
        self.assertEqual(self.client.patch(f'/api/endpoints/servers/{mine.id}/', {'description': 'ok'}).status_code, 200)

    def test_history_and_reports_are_scoped(self):
        self.dev_site.history.create(status='WORKING', is_available=True)
        self.prod_site.history.create(status='WORKING', is_available=True)
        self.client.force_authenticate(self.dev)
        data = self.client.get('/api/endpoints/history/').data
        results = data['results'] if isinstance(data, dict) else data
        self.assertEqual({h['application_name'] for h in results}, {'DevApp'})
        from endpoints.services.reports import _build_report_dataset
        _, _, rows = _build_report_dataset('daily', user=self.dev)
        self.assertEqual([r[1] for r in rows], ['DevApp'])

    def test_only_admin_can_change_monitoring_settings_or_import(self):
        self.dev.can_add_websites = True; self.dev.save()
        self.client.force_authenticate(self.dev)
        self.assertEqual(self.client.patch('/api/endpoints/settings/', {'default_interval_minutes': 5}, format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/endpoints/import-excel/', {}).status_code, 403)

    def test_only_super_admin_can_grant_access_via_users_api(self):
        sa = User.objects.create_user(username='root', password='Passw0rd!xyz', role='SUPER_ADMIN')
        self.client.force_authenticate(self.dev)
        self.assertEqual(self.client.patch(f'/api/auth/users/{self.dev.id}/', {'can_add_websites': True}, format='json').status_code, 403)
        self.client.force_authenticate(sa)
        r = self.client.patch(f'/api/auth/users/{self.dev.id}/',
                              {'can_add_websites': True, 'allowed_servers': [self.dev_server.id, self.prod_server.id]}, format='json')
        self.assertEqual(r.status_code, 200)
        self.dev.refresh_from_db()
        self.assertTrue(self.dev.can_add_websites)
        self.assertEqual(set(self.dev.allowed_servers.values_list('name', flat=True)), {'dev-server', 'prod-server'})


class AutoNotesTests(TestCase):
    def test_notes_are_filled_from_status_when_not_typed(self):
        admin = make_user('ADMIN')
        site = make_site()
        c = APIClient(); c.force_authenticate(admin)
        r = c.post('/api/endpoints/checklist/record/', {'website': site.id, 'status': 'WORKING'})
        self.assertEqual(r.data['notes'], 'Website working normally.')
        r = c.post('/api/endpoints/checklist/record/', {'website': site.id, 'status': 'UNDER_MAINTENANCE'})
        self.assertEqual(r.data['notes'], 'Under maintenance.')
        r = c.post('/api/endpoints/checklist/record/', {'website': site.id, 'status': 'NOT_WORKING', 'notes': 'DB down'})
        self.assertEqual(r.data['notes'], 'DB down')            # typed note still wins
        r = c.post(f'/api/endpoints/websites/{site.id}/update_status/', {'status': 'NOT_WORKING'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(site.history.first().notes, 'Website not working.')
        site.refresh_from_db()
        self.assertEqual(site.notes, '')                         # default text is not stored as the site's own note


@override_settings(MONITOR_WORKERS=1)
class AlertTests(TestCase):
    def setUp(self):
        self.admin = make_user('ADMIN', email='admin@example.com')
        self.srv = make_server('dev-server')
        self.dev = User.objects.create_user(username='dev1', password='Passw0rd!xyz', role='DEVELOPER', email='dev@example.com')
        self.other = User.objects.create_user(username='dev2', password='Passw0rd!xyz', role='DEVELOPER')
        grant(self.dev, self.srv)
        self.site = make_site('Shop', 'https://shop.example.com', server=self.srv,
                              current_status=Website.Status.WORKING, created_by=self.dev)

    def _check(self, ok, source='AUTO'):
        from endpoints.services import monitor
        with mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None), \
             mock.patch('endpoints.services.monitor.time.sleep'), \
             mock.patch('endpoints.services.notifications.threading.Thread') as th, \
             mock.patch('endpoints.services.monitor.requests.get') as get:
            if ok:
                get.return_value = FakeResp(200)
            else:
                get.side_effect = requests.exceptions.ConnectionError('refused')
            monitor.check_website_endpoint(self.site, source=source)
        return th

    def test_down_creates_alerts_for_admins_and_granted_users_only_once(self):
        from endpoints.models import Notification
        th = self._check(ok=False)
        who = set(Notification.objects.filter(kind='DOWN').values_list('user__username', flat=True))
        self.assertEqual(who, {self.admin.username, 'dev1'})       # admins + the user who added it; not dev2
        self.assertIn('DOWN', Notification.objects.first().title)
        th.assert_called_once()                                     # e-mail/webhook dispatched
        self._check(ok=False)                                       # still down: no repeat alert
        self.assertEqual(Notification.objects.filter(kind='DOWN').count(), 2)

    def test_recovery_alert_and_no_alert_when_nothing_changes(self):
        from endpoints.models import Notification
        self._check(ok=True)
        self.assertEqual(Notification.objects.count(), 0)           # working -> working
        self._check(ok=False)
        self._check(ok=True)
        self.assertEqual(Notification.objects.filter(kind='RECOVERED').count(), 2)

    def test_automatic_check_retries_once_before_declaring_down(self):
        from endpoints.services import monitor
        calls = {'n': 0}
        def flaky(*a, **k):
            calls['n'] += 1
            if calls['n'] == 1:
                raise requests.exceptions.ConnectionError('blip')
            return FakeResp(200)
        with mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None), \
             mock.patch('endpoints.services.monitor.time.sleep'), \
             mock.patch('endpoints.services.monitor.requests.get', side_effect=flaky):
            h = monitor.check_website_endpoint(self.site, source='AUTO')
        self.assertEqual(h.status, 'WORKING')
        self.assertEqual(calls['n'], 2)

    def test_maintenance_never_alerts(self):
        from endpoints.models import Notification
        self.site.current_status = Website.Status.UNDER_MAINTENANCE; self.site.save()
        self._check(ok=False)
        self.assertEqual(Notification.objects.count(), 0)

    def test_notifications_api_is_per_user_and_mark_read(self):
        self._check(ok=False)
        c = APIClient(); c.force_authenticate(self.dev)
        r = c.get('/api/endpoints/notifications/')
        self.assertEqual(r.data['unread'], 1)
        self.assertEqual(r.data['results'][0]['kind'], 'DOWN')
        c.force_authenticate(self.other)
        self.assertEqual(c.get('/api/endpoints/notifications/').data['unread'], 0)
        c.force_authenticate(self.dev)
        self.assertEqual(c.post('/api/endpoints/notifications/mark_read/', {'all': True}, format='json').data['marked'], 1)
        self.assertEqual(c.get('/api/endpoints/notifications/').data['unread'], 0)


class SuperAdminOnlyTests(TestCase):
    def setUp(self):
        self.sa = User.objects.create_user(username='root', password='Passw0rd!xyz', role='SUPER_ADMIN')
        self.admin = make_user('ADMIN')
        self.target = User.objects.create_user(username='bob', password='Old-Passw0rd!1', role='VIEWER')
        self.c = APIClient()

    def test_activity_log_is_super_admin_only(self):
        self.c.force_authenticate(self.admin)
        self.assertEqual(self.c.get('/api/auth/activity-logs/').status_code, 403)
        self.c.force_authenticate(self.sa)
        self.assertEqual(self.c.get('/api/auth/activity-logs/').status_code, 200)

    def test_only_super_admin_can_reset_a_password(self):
        url = f'/api/auth/users/{self.target.id}/reset_password/'
        self.c.force_authenticate(self.admin)
        self.assertEqual(self.c.post(url, {'new_password': 'Brand-New-Pass-77'}).status_code, 403)
        self.c.force_authenticate(self.sa)
        self.assertEqual(self.c.post(url, {'new_password': '123'}).status_code, 400)   # too weak
        self.assertEqual(self.c.post(url, {'new_password': 'Brand-New-Pass-77'}).status_code, 200)
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password('Brand-New-Pass-77'))


class HeartbeatTests(TestCase):
    def test_dashboard_reports_monitor_heartbeat(self):
        from endpoints.services.scheduler import run_due_checks
        admin = make_user('ADMIN')
        c = APIClient(); c.force_authenticate(admin)
        self.assertTrue(c.get('/api/endpoints/dashboard/').data['monitor']['stale'])      # never ran
        run_due_checks()
        m = c.get('/api/endpoints/dashboard/').data['monitor']
        self.assertFalse(m['stale'])
        self.assertIsNotNone(m['last_scan_at'])
        MonitoringSettings.objects.update(last_scan_at=timezone.now() - datetime.timedelta(minutes=10))
        self.assertTrue(c.get('/api/endpoints/dashboard/').data['monitor']['stale'])      # stopped 10 min ago
        MonitoringSettings.objects.update(auto_monitoring_enabled=False)
        self.assertFalse(c.get('/api/endpoints/dashboard/').data['monitor']['stale'])     # switched off on purpose


class FriendlyErrorTests(TestCase):
    def test_connection_errors_are_readable(self):
        from endpoints.services.monitor import _friendly_connection_error as f
        self.assertIn('DNS', f(Exception("Failed to resolve 'x' ([Errno -2] Name or service not known)")))
        self.assertIn('refused', f(Exception('[WinError 10061] No connection could be made because the target machine actively refused it')))
        self.assertIn('refused', f(Exception('[Errno 111] Connection refused')))
        self.assertIn('timed out', f(Exception('Connection to host timed out')))
        self.assertIn('reset', f(Exception('Connection reset by peer')))
        self.assertEqual(f(Exception('weird')), 'Could not connect to the server.')


@override_settings(MONITOR_WORKERS=1)
class WhoGetsAlertsTests(TestCase):
    """dev1 adds example1.com, dev2 adds example2.com: each hears only about their own, admins hear both."""

    def setUp(self):
        self.admin = make_user('ADMIN')
        self.sa = User.objects.create_user(username='root', password='Passw0rd!xyz', role='SUPER_ADMIN')
        self.dev1 = User.objects.create_user(username='dev1', password='Passw0rd!xyz', role='DEVELOPER', can_add_websites=True)
        self.dev2 = User.objects.create_user(username='dev2', password='Passw0rd!xyz', role='DEVELOPER', can_add_websites=True)
        self.shared = make_server('shared')          # BOTH developers may use the same server
        grant(self.dev1, self.shared); grant(self.dev2, self.shared)
        self.c = APIClient()

    def add(self, user, name, url):
        self.c.force_authenticate(user)
        r = self.c.post('/api/endpoints/websites/', {'application_name': name, 'website_url': url,
                                                      'server': self.shared.id, 'current_status': 'WORKING'})
        self.assertEqual(r.status_code, 201, r.data)
        site = Website.objects.get(application_name=name)
        Website.objects.filter(pk=site.pk).update(current_status='WORKING')
        site.refresh_from_db()
        return site

    def flip(self, site, ok):
        from endpoints.services import monitor
        with mock.patch('endpoints.services.monitor._fetch_ssl_expiry', return_value=None), \
             mock.patch('endpoints.services.monitor.time.sleep'), \
             mock.patch('endpoints.services.notifications.threading.Thread'), \
             mock.patch('endpoints.services.monitor.requests.get') as get:
            if ok:
                get.return_value = FakeResp(200)
            else:
                get.side_effect = requests.exceptions.ConnectionError('refused')
            monitor.check_website_endpoint(site, source='AUTO')

    def who(self, site):
        return set(Notification.objects.filter(website=site).values_list('user__username', flat=True))

    def test_creator_is_recorded_and_only_creator_plus_admins_are_alerted(self):
        s1 = self.add(self.dev1, 'example1', 'https://example1.com')
        s2 = self.add(self.dev2, 'example2', 'https://example2.com')
        self.assertEqual(s1.created_by, self.dev1)
        self.assertEqual(s2.created_by, self.dev2)

        self.flip(s1, ok=False)                                       # example1.com goes DOWN
        self.assertEqual(self.who(s1), {'dev1', self.admin.username, 'root'})
        self.assertEqual(self.who(s2), set())

        self.flip(s1, ok=True)                                        # ...and comes back UP
        self.assertEqual(Notification.objects.filter(website=s1, kind='RECOVERED').count(), 3)
        self.assertEqual(self.who(s1), {'dev1', self.admin.username, 'root'})

        self.flip(s2, ok=False)
        self.assertEqual(self.who(s2), {'dev2', self.admin.username, 'root'})
        self.assertNotIn('dev1', self.who(s2))

    def test_each_developer_feed_only_contains_their_own_alerts(self):
        s1 = self.add(self.dev1, 'example1', 'https://example1.com')
        s2 = self.add(self.dev2, 'example2', 'https://example2.com')
        self.flip(s1, ok=False); self.flip(s2, ok=False)
        for dev, mine in ((self.dev1, 'example1'), (self.dev2, 'example2')):
            self.c.force_authenticate(dev)
            titles = [n['title'] for n in self.c.get('/api/endpoints/notifications/').data['results']]
            self.assertEqual(titles, [f'{mine} is DOWN'])
        self.c.force_authenticate(self.admin)
        self.assertEqual(self.c.get('/api/endpoints/notifications/').data['unread'], 2)

    def test_bulk_added_sites_belong_to_the_user_who_added_them(self):
        self.c.force_authenticate(self.dev1)
        r = self.c.post('/api/endpoints/websites/bulk/', {'text': 'bulkapp, https://bulk.example.com',
                                                          'server': self.shared.id, 'confirm': 'true'})
        self.assertEqual(r.data['created'], 1)
        self.assertEqual(Website.objects.get(application_name='bulkapp').created_by, self.dev1)

    def test_site_without_an_owner_alerts_admins_and_users_granted_its_server(self):
        site = make_site('Legacy', 'https://legacy.example.com', server=self.shared, current_status='WORKING')
        self.flip(site, ok=False)
        self.assertEqual(self.who(site), {self.admin.username, 'root', 'dev1', 'dev2'})
        loose = make_site('NoServer', 'https://ns.example.com', current_status='WORKING')   # no owner, no server
        self.flip(loose, ok=False)
        self.assertEqual(self.who(loose), {self.admin.username, 'root'})


class OwnerAssignmentTests(TestCase):
    def setUp(self):
        self.admin = make_user('ADMIN')
        self.dev = User.objects.create_user(username='dev1', password='Passw0rd!xyz', role='DEVELOPER')
        self.other = User.objects.create_user(username='dev2', password='Passw0rd!xyz', role='DEVELOPER')
        self.srv = make_server('s'); grant(self.dev, self.srv); grant(self.other, self.srv)
        self.legacy = make_site('Legacy', 'https://l.example.com', server=self.srv, current_status='WORKING')
        self.c = APIClient()

    def test_ownerless_site_falls_back_to_users_granted_the_server(self):
        from endpoints.services.notifications import alert_recipients
        names = set(alert_recipients(self.legacy).values_list('username', flat=True))
        self.assertEqual(names, {self.admin.username, 'dev1', 'dev2'})

    def test_admin_assigns_owner_then_only_owner_and_admins_are_alerted(self):
        from endpoints.services.notifications import alert_recipients
        self.c.force_authenticate(self.admin)
        r = self.c.post('/api/endpoints/websites/set_owner/', {'ids': [self.legacy.id], 'owner': self.dev.id}, format='json')
        self.assertEqual(r.data['updated'], 1)
        names = set(alert_recipients(Website.objects.get(pk=self.legacy.pk)).values_list('username', flat=True))
        self.assertEqual(names, {self.admin.username, 'dev1'})
        r = self.c.patch(f'/api/endpoints/websites/{self.legacy.id}/', {'created_by': self.other.id}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Website.objects.get(pk=self.legacy.pk).created_by, self.other)

    def test_non_admin_cannot_assign_or_change_owner(self):
        self.dev.can_add_websites = True; self.dev.save()
        self.c.force_authenticate(self.dev)
        self.assertEqual(self.c.post('/api/endpoints/websites/set_owner/', {'ids': [self.legacy.id], 'owner': self.dev.id}, format='json').status_code, 403)
        r = self.c.post('/api/endpoints/websites/', {'application_name': 'Mine', 'website_url': 'https://m.example.com',
                                                      'server': self.srv.id, 'created_by': self.other.id}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Website.objects.get(application_name='Mine').created_by, self.dev)   # forced to themselves
        self.assertEqual(self.c.get('/api/auth/users/options/').status_code, 403)

    def test_owner_options_for_admin(self):
        self.c.force_authenticate(self.admin)
        r = self.c.get('/api/auth/users/options/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('dev1', [u['username'] for u in r.data])
