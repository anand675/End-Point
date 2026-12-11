import datetime

from django.db.models import Avg, Count
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action, api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from accounts.permissions import (
    CanAccessCredentials,
    CanManageServers,
    CanManageWebsitesOrReadOnly,
    CanUpdateEndpointStatus,
)
from accounts.views import log_activity
from .access import visible_history, visible_records, visible_servers, visible_websites
from .models import (
    DailyChecklistRecord,
    MonitoringHistory,
    MonitoringSettings,
    Notification,
    Server,
    Website,
)
from .serializers import (
    DailyChecklistRecordSerializer,
    MonitoringHistorySerializer,
    MonitoringSettingsSerializer,
    NotificationSerializer,
    ServerSerializer,
    StatusUpdateSerializer,
    WebsiteSerializer,
)
from .services.bulk_import import parse_file, parse_text, run_bulk_import
from .services.excel_import import parse_and_import_excel
from .services.monitor import check_website_endpoint
from .services.ppk import normalize_private_key
from .services.ssh import test_ssh_connection
from .services.reports import generate_excel_report, generate_pdf_report

DEFAULT_NOTES = {
    Website.Status.WORKING: 'Website working normally.',
    Website.Status.NOT_WORKING: 'Website not working.',
    Website.Status.UNDER_MAINTENANCE: 'Under maintenance.',
    Website.Status.PENDING_VERIFICATION: 'Pending verification.',
}


def note_for(site, status, notes=''):
    """Notes are optional: when none is typed, fill one in from the chosen status."""
    notes = (notes or '').strip()
    if notes:
        return notes
    if status == Website.Status.NOT_WORKING and site.last_error_message:
        return f'Website not working: {site.last_error_message}'[:500]
    return DEFAULT_NOTES.get(status, '')


REPORT_TYPES = ('daily', 'weekly', 'monthly', 'working', 'failed', 'maintenance', 'history')


def _parse_date_param(raw):
    if not raw:
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


class WebsiteViewSet(viewsets.ModelViewSet):
    serializer_class = WebsiteSerializer
    permission_classes = [CanManageWebsitesOrReadOnly]
    search_fields = ['application_name', 'endpoint_url', 'website_url', 'server_name', 'notes']
    filterset_fields = ['environment', 'current_status', 'monitoring_enabled', 'application_type']
    ordering_fields = ['serial_number', 'application_name', 'last_checked_at', 'last_response_time_ms']

    def get_queryset(self):
        return visible_websites(self.request.user)

    def perform_create(self, serializer):
        owner = serializer.validated_data.get('created_by') or self.request.user
        site = serializer.save(created_by=owner)
        log_activity(self.request, 'CREATE_WEBSITE', 'Website', site.id, f'Created {site.application_name}')

    def perform_update(self, serializer):
        site = serializer.save()
        log_activity(self.request, 'UPDATE_WEBSITE', 'Website', site.id, f'Updated {site.application_name}')

    def perform_destroy(self, instance):
        name, wid = instance.application_name, instance.id
        instance.delete()
        log_activity(self.request, 'DELETE_WEBSITE', 'Website', wid, f'Deleted {name}')

    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser, JSONParser])
    def bulk(self, request):
        """Add many websites at once (name + endpoint) onto one server. Preview first, then confirm."""
        data = request.data
        server = None
        if data.get('server'):
            server = visible_servers(request.user).filter(pk=data.get('server')).first()
            if not server:
                return Response({'detail': 'Server not found or you do not have access to it.'}, status=status.HTTP_400_BAD_REQUEST)
        elif not request.user.has_full_access:
            return Response({'detail': 'Choose one of the servers you have been given access to.'}, status=status.HTTP_400_BAD_REQUEST)
        env = data.get('environment') or Website.Environment.TESTING
        if env not in Website.Environment.values:
            return Response({'detail': 'Invalid environment.'}, status=status.HTTP_400_BAD_REQUEST)
        confirm = str(data.get('confirm', '')).lower() in ('1', 'true', 'yes')

        upload = request.FILES.get('file')
        try:
            if upload:
                if upload.size > 5 * 1024 * 1024:
                    return Response({'detail': 'File too large (max 5 MB).'}, status=status.HTTP_400_BAD_REQUEST)
                rows = parse_file(upload.name, upload.read())
            else:
                rows = parse_text(data.get('text') or '')
            if not rows:
                return Response({'detail': 'No rows found. Add one application per line: name, endpoint.'},
                                status=status.HTTP_400_BAD_REQUEST)
            result = run_bulk_import(rows, server, env, dry_run=not confirm, created_by=request.user)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:  # unreadable workbook etc.
            return Response({'detail': f'Could not read the file: {exc}'}, status=status.HTTP_400_BAD_REQUEST)

        if confirm:
            log_activity(request, 'BULK_ADD_WEBSITES', 'Website', '',
                         f'Bulk-added {result["created"]} websites' + (f' on server {server.name}' if server else ''))
        return Response(result)

    @action(detail=False, methods=['post'])
    def set_owner(self, request):
        """Admins: choose who receives the down/up alerts and voice for the given websites.
        Body: {"ids": [...] | "all": true, "owner": <user id or null>}."""
        if not request.user.has_full_access:
            return Response({'detail': 'Only an admin can assign an owner.'}, status=status.HTTP_403_FORBIDDEN)
        from accounts.models import User
        owner = None
        if request.data.get('owner'):
            owner = User.objects.filter(pk=request.data.get('owner'), is_active=True).first()
            if not owner:
                return Response({'detail': 'User not found.'}, status=status.HTTP_400_BAD_REQUEST)
        if request.data.get('all') is True:
            qs = self.filter_queryset(self.get_queryset())
        else:
            ids = request.data.get('ids')
            if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
                return Response({'detail': 'Provide a non-empty list of website ids.'}, status=status.HTTP_400_BAD_REQUEST)
            qs = self.get_queryset().filter(pk__in=ids)
        count = qs.update(created_by=owner)
        log_activity(request, 'SET_WEBSITE_OWNER', 'Website', '', f'Set owner of {count} websites to {owner.username if owner else "nobody"}')
        return Response({'updated': count})

    @action(detail=False, methods=['post'])
    def bulk_delete(self, request):
        """Delete selected websites (`ids`) or everything matching the current filters (`all: true`
        plus the same search/filter query params the list uses). History is deleted with them."""
        if request.data.get('all') is True:
            qs = self.filter_queryset(self.get_queryset())
        else:
            ids = request.data.get('ids')
            if not isinstance(ids, list) or not ids or len(ids) > 5000 or not all(isinstance(i, int) for i in ids):
                return Response({'detail': 'Provide a non-empty list of website ids.'}, status=status.HTTP_400_BAD_REQUEST)
            qs = self.get_queryset().filter(pk__in=ids)
        count = qs.count()
        names = list(qs.values_list('application_name', flat=True)[:20])
        qs.delete()
        log_activity(request, 'BULK_DELETE_WEBSITES', 'Website', '',
                     f'Deleted {count} websites: ' + ', '.join(names) + (' ...' if count > len(names) else ''))
        return Response({'deleted': count})

    @action(detail=True, methods=['post'], permission_classes=[CanUpdateEndpointStatus])
    def check_now(self, request, pk=None):
        site = self.get_object()
        history = check_website_endpoint(site, checked_by=request.user, source=MonitoringHistory.Source.MANUAL)
        site.refresh_from_db()
        return Response({
            'website': WebsiteSerializer(site).data,
            'result': MonitoringHistorySerializer(history).data,
        })

    @action(detail=True, methods=['post'], permission_classes=[CanUpdateEndpointStatus])
    def update_status(self, request, pk=None):
        site = self.get_object()
        ser = StatusUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        new_status, typed_notes = ser.validated_data['status'], ser.validated_data['notes']
        notes = note_for(site, new_status, typed_notes)
        now = timezone.now()

        site.current_status = new_status
        if typed_notes.strip():
            site.notes = typed_notes.strip()
        site.save()
        MonitoringHistory.objects.create(
            website=site, checked_at=now, status=new_status,
            is_available=(new_status == Website.Status.WORKING),
            notes=notes, checked_by=request.user,
            check_source=MonitoringHistory.Source.STATUS_UPDATE,
        )
        DailyChecklistRecord.objects.update_or_create(
            website=site, check_date=timezone.localdate(),
            defaults={'status': new_status, 'notes': notes, 'checked_by': request.user},
        )
        log_activity(request, 'UPDATE_STATUS', 'Website', site.id, f'{site.application_name} -> {new_status}')
        return Response(WebsiteSerializer(site).data)

    @action(detail=True, methods=['get'])
    def history(self, request, pk=None):
        site = self.get_object()
        qs = site.history.select_related('checked_by')[:200]
        return Response(MonitoringHistorySerializer(qs, many=True).data)

    @action(detail=True, methods=['post'], permission_classes=[CanAccessCredentials])
    def reveal_admin_password(self, request, pk=None):
        site = self.get_object()
        pw = request.data.get('password', '')
        if not pw or not request.user.check_password(pw):
            return Response({'detail': 'Re-authentication failed.'}, status=status.HTTP_403_FORBIDDEN)
        log_activity(request, 'REVEAL_ADMIN_PASSWORD', 'Website', site.id, f'Revealed admin password for {site.application_name}')
        return Response({'password': site.get_admin_password()})

    @action(detail=True, methods=['post'], permission_classes=[CanAccessCredentials])
    def download_pem(self, request, pk=None):
        site = self.get_object()
        pw = request.data.get('password', '')
        if not pw or not request.user.check_password(pw):
            return Response({'detail': 'Re-authentication failed.'}, status=status.HTTP_403_FORBIDDEN)
        if not site.has_pem_key:
            return Response({'detail': 'No key stored for this website.'}, status=status.HTTP_404_NOT_FOUND)
        log_activity(request, 'DOWNLOAD_PEM_KEY', 'Website', site.id, f'Downloaded PEM key for {site.application_name}')
        return Response({'filename': site.pem_filename or f'{site.application_name}.pem', 'content': site.get_pem_key()})

    @action(detail=False, methods=['post'], permission_classes=[CanUpdateEndpointStatus])
    def check_all(self, request):
        sites = self.get_queryset().filter(monitoring_enabled=True)
        counts = {s: 0 for s in Website.Status.values}
        for site in sites:
            h = check_website_endpoint(site, checked_by=request.user, source=MonitoringHistory.Source.MANUAL)
            counts[h.status] += 1
        log_activity(request, 'CHECK_ALL', 'Website', '', f'Ran checks on {sites.count()} websites')
        return Response({'checked': sites.count(), 'by_status': counts})


class ServerViewSet(viewsets.ModelViewSet):
    """Users see only servers an admin gave them. Adding needs admin approval (can_add_servers);
    changing/deleting is for admins or the user who added that server."""

    serializer_class = ServerSerializer
    search_fields = ['name', 'host', 'username', 'description']
    filterset_fields = ['auth_type', 'last_test_ok']

    def get_queryset(self):
        return visible_servers(self.request.user).annotate(website_count=Count('websites', distinct=True)).order_by('name')

    def get_permissions(self):
        if self.action in ('list', 'retrieve', 'options'):
            return [permissions.IsAuthenticated()]
        return [CanManageServers()]

    def perform_create(self, serializer):
        s = serializer.save(created_by=self.request.user)
        if not self.request.user.has_full_access:
            s.allowed_users.add(self.request.user)
        log_activity(self.request, 'CREATE_SERVER', 'Server', s.id, f'Added server {s.name} ({s.host})')

    def perform_update(self, serializer):
        s = serializer.save()
        log_activity(self.request, 'UPDATE_SERVER', 'Server', s.id, f'Updated server {s.name}')

    def perform_destroy(self, instance):
        name, sid = instance.name, instance.id
        instance.delete()
        log_activity(self.request, 'DELETE_SERVER', 'Server', sid, f'Deleted server {name}')

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def options(self, request):
        """Unpaged list for the website form's server dropdown."""
        return Response([
            {'id': s.id, 'name': s.name, 'host': s.host, 'last_test_ok': s.last_test_ok}
            for s in visible_servers(request.user)
        ])

    @action(detail=False, methods=['post'], url_path='test')
    def test_connection(self, request):
        """Test SSH login. Pass `id` to test a saved server; any other field overrides the saved value,
        so the form can test unsaved/edited details."""
        data = request.data
        saved = visible_servers(request.user).filter(pk=data.get('id')).first() if data.get('id') else None
        if data.get('id') and not saved:
            return Response({'detail': 'Server not found.'}, status=status.HTTP_404_NOT_FOUND)
        if saved and not request.user.has_full_access and saved.created_by_id != request.user.id:
            return Response({'detail': 'You can only test servers you added.'}, status=status.HTTP_403_FORBIDDEN)

        host = (data.get('host') or (saved.host if saved else '')).strip()
        username = (data.get('username') or (saved.username if saved else '')).strip()
        auth = data.get('auth_type') or (saved.auth_type if saved else Server.AuthType.PASSWORD)
        try:
            port = int(data.get('port') or (saved.port if saved else 22))
        except (TypeError, ValueError):
            port = 0
        if not host or not username or not 1 <= port <= 65535:
            return Response({'detail': 'Host, username and a valid port are required.'}, status=status.HTTP_400_BAD_REQUEST)

        password = pem = ''
        if auth == Server.AuthType.PEM:
            try:
                pem = normalize_private_key(data.get('pem_key') or '') or (saved.get_pem_key() if saved else '')
            except ValueError as exc:
                return Response({'ok': False, 'message': str(exc), 'latency_ms': None})
        else:
            password = data.get('password') or (saved.get_password() if saved else '')

        ok, message, ms = test_ssh_connection(host, port, username, password=password, pem=pem)
        if saved:
            saved.last_tested_at = timezone.now()
            saved.last_test_ok = ok
            saved.last_test_message = message[:500]
            saved.save(update_fields=['last_tested_at', 'last_test_ok', 'last_test_message', 'updated_at'])
        log_activity(request, 'TEST_SERVER', 'Server', saved.id if saved else '',
                     f'Connection test {host}:{port} -> {"OK" if ok else "FAILED"}')
        return Response({'ok': ok, 'message': message, 'latency_ms': ms})


class DailyChecklistViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DailyChecklistRecordSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['website', 'check_date', 'status']
    search_fields = ['website__application_name', 'notes']

    def get_queryset(self):
        return visible_records(self.request.user).select_related('website', 'checked_by')

    @action(detail=False, methods=['get'])
    def sheet(self, request):
        """Full checklist for one date (default today): one row per website, unchecked ones included."""
        day = _parse_date_param(request.query_params.get('date')) or timezone.localdate()
        records = {r.website_id: r for r in self.get_queryset().filter(check_date=day)}
        rows = []
        for w in visible_websites(request.user):
            rec = records.get(w.id)
            rows.append({
                'website': w.id,
                'serial_number': w.serial_number,
                'application_name': w.application_name,
                'endpoint_url': w.endpoint_url,
                'environment': w.environment,
                'record': DailyChecklistRecordSerializer(rec).data if rec else None,
            })
        return Response({'date': day.isoformat(), 'rows': rows})

    @action(detail=False, methods=['post'], permission_classes=[CanUpdateEndpointStatus])
    def record(self, request):
        """Manually record (or correct) a website's status for a given date."""
        ser = StatusUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        site = visible_websites(request.user).filter(pk=request.data.get('website')).first()
        if not site:
            return Response({'detail': 'Website not found.'}, status=status.HTTP_404_NOT_FOUND)
        day = _parse_date_param(request.data.get('date')) or timezone.localdate()
        if day > timezone.localdate():
            return Response({'detail': 'Cannot record a future date.'}, status=status.HTTP_400_BAD_REQUEST)
        rec, _ = DailyChecklistRecord.objects.update_or_create(
            website=site, check_date=day,
            defaults={
                'status': ser.validated_data['status'],
                'notes': note_for(site, ser.validated_data['status'], ser.validated_data['notes']),
                'checked_by': request.user,
            },
        )
        MonitoringHistory.objects.create(
            website=site, status=rec.status, notes=rec.notes,
            is_available=(rec.status == Website.Status.WORKING),
            checked_by=request.user, check_source=MonitoringHistory.Source.CHECKLIST,
        )
        if day == timezone.localdate():
            site.current_status = rec.status
            site.save(update_fields=['current_status', 'updated_at'])
        log_activity(request, 'CHECKLIST_RECORD', 'Website', site.id, f'{site.application_name} {day} -> {rec.status}')
        return Response(DailyChecklistRecordSerializer(rec).data)


class MonitoringHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = MonitoringHistorySerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['website', 'status', 'check_source', 'is_available']
    search_fields = ['website__application_name', 'notes', 'error_message']

    def get_queryset(self):
        return visible_history(self.request.user).select_related('website', 'checked_by')


@api_view(['GET'])
def dashboard_view(request):
    sites = visible_websites(request.user)
    total = sites.count()
    by_status = {s: 0 for s in Website.Status.values}
    for row in sites.values('current_status').annotate(n=Count('id')):
        by_status[row['current_status']] = row['n']

    cfg = MonitoringSettings.get_solo()
    ssl_cutoff = timezone.localdate() + datetime.timedelta(days=cfg.ssl_warning_days)
    ssl_expiring = sites.filter(ssl_expiry_date__isnull=False, ssl_expiry_date__lte=ssl_cutoff).order_by('ssl_expiry_date')

    since = timezone.now() - datetime.timedelta(hours=24)
    recent = visible_history(request.user).filter(checked_at__gte=since)
    checks_24h = recent.count()
    ok_24h = recent.filter(is_available=True).count()
    avg_ms = recent.aggregate(a=Avg('response_time_ms'))['a']

    # 14-day availability trend from daily checklist records
    start = timezone.localdate() - datetime.timedelta(days=13)
    trend_map = {}
    for r in visible_records(request.user).filter(check_date__gte=start).values('check_date', 'status').annotate(n=Count('id')):
        d = trend_map.setdefault(r['check_date'].isoformat(), {s: 0 for s in Website.Status.values})
        d[r['status']] = r['n']
    trend = [
        {'date': (start + datetime.timedelta(days=i)).isoformat(),
         **trend_map.get((start + datetime.timedelta(days=i)).isoformat(), {s: 0 for s in Website.Status.values})}
        for i in range(14)
    ]

    scan = cfg.last_scan_at
    monitor = {
        'enabled': cfg.auto_monitoring_enabled,
        'last_scan_at': scan,
        # the loop scans every ~15s: no heartbeat for 3 minutes means the monitor service is not running
        'stale': cfg.auto_monitoring_enabled and (scan is None or (timezone.now() - scan).total_seconds() > 180),
    }

    return Response({
        'monitor': monitor,
        'total': total,
        'by_status': by_status,
        'uptime_24h_percent': round(ok_24h / checks_24h * 100, 2) if checks_24h else None,
        'checks_24h': checks_24h,
        'avg_response_ms_24h': int(avg_ms) if avg_ms is not None else None,
        'ssl_warning_days': cfg.ssl_warning_days,
        'ssl_expiring': WebsiteSerializer(ssl_expiring[:10], many=True).data,
        'failing': WebsiteSerializer(sites.filter(current_status=Website.Status.NOT_WORKING)[:10], many=True).data,
        'recent_activity': MonitoringHistorySerializer(
            visible_history(request.user).select_related('website', 'checked_by')[:10], many=True
        ).data,
        'trend': trend,
        'never_checked': sites.filter(last_checked_at__isnull=True).count(),
    })


@api_view(['GET', 'PATCH'])
def monitoring_settings_view(request):
    cfg = MonitoringSettings.get_solo()
    if request.method == 'GET':
        return Response(MonitoringSettingsSerializer(cfg).data)
    if not request.user.has_full_access:
        return Response({'detail': 'Only an admin can change monitoring settings.'}, status=status.HTTP_403_FORBIDDEN)
    ser = MonitoringSettingsSerializer(cfg, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    ser.save(updated_by=request.user)
    log_activity(request, 'UPDATE_MONITORING_SETTINGS', 'MonitoringSettings', cfg.pk, 'Updated monitoring settings')
    return Response(ser.data)


@api_view(['GET'])
def report_view(request, report_type):
    if report_type not in REPORT_TYPES:
        return Response({'detail': f'Unknown report type. Use one of {", ".join(REPORT_TYPES)}.'},
                        status=status.HTTP_400_BAD_REQUEST)
    fmt = request.query_params.get('file_type', 'xlsx').lower()
    if fmt not in ('xlsx', 'pdf'):
        return Response({'detail': 'file_type must be xlsx or pdf.'}, status=status.HTTP_400_BAD_REQUEST)
    raw_date = request.query_params.get('date')
    target = _parse_date_param(raw_date)
    if raw_date and target is None:
        return Response({'detail': 'date must be YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
    wid = request.query_params.get('website')
    wid = int(wid) if wid and wid.isdigit() else None

    if fmt == 'pdf':
        data, filename = generate_pdf_report(report_type, target, wid, user=request.user)
        ctype = 'application/pdf'
    else:
        data, filename = generate_excel_report(report_type, target, wid, user=request.user)
        ctype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    log_activity(request, 'EXPORT_REPORT', 'Report', report_type, f'Exported {report_type} report ({fmt})')
    resp = HttpResponse(data, content_type=ctype)
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


@api_view(['POST'])
@parser_classes([MultiPartParser])
def import_excel_view(request):
    if not request.user.has_full_access:
        return Response({'detail': 'Only an admin can import a workbook.'}, status=status.HTTP_403_FORBIDDEN)
    upload = request.FILES.get('file')
    if not upload:
        return Response({'detail': 'No file uploaded (field name: file).'}, status=status.HTTP_400_BAD_REQUEST)
    if not upload.name.lower().endswith(('.xlsx', '.xlsm')):
        return Response({'detail': 'Only .xlsx files are supported.'}, status=status.HTTP_400_BAD_REQUEST)
    if upload.size > 10 * 1024 * 1024:
        return Response({'detail': 'File too large (max 10 MB).'}, status=status.HTTP_400_BAD_REQUEST)
    dry_run = request.data.get('confirm', '').lower() not in ('1', 'true', 'yes')
    try:
        result = parse_and_import_excel(upload.read(), user=request.user, dry_run=dry_run)
    except Exception as exc:  # corrupt / non-workbook files
        return Response({'detail': f'Could not read workbook: {exc}'}, status=status.HTTP_400_BAD_REQUEST)
    if not dry_run:
        log_activity(request, 'IMPORT_EXCEL', 'Website', '',
                     f'Imported {result["imported_apps_count"]} apps, {result["imported_records_count"]} records')
    return Response(result)


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    """The signed-in user's own alerts (website down / recovered)."""

    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        return Response({
            'unread': qs.filter(is_read=False).count(),
            'results': NotificationSerializer(qs[:30], many=True).data,
        })

    @action(detail=False, methods=['post'])
    def mark_read(self, request):
        """Body: {"ids": [1,2]} or {"all": true}."""
        qs = self.get_queryset().filter(is_read=False)
        if request.data.get('all') is not True:
            ids = request.data.get('ids')
            if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
                return Response({'detail': 'Provide ids or all=true.'}, status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(pk__in=ids)
        return Response({'marked': qs.update(is_read=True)})
