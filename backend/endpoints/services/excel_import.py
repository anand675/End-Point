import datetime
from io import BytesIO
from urllib.parse import urlparse

import openpyxl
from django.db import transaction
from django.utils import timezone

from endpoints.models import DailyChecklistRecord, MonitoringHistory, Website


STATUS_MAP = {
    'working': Website.Status.WORKING,
    'up': Website.Status.WORKING,
    'ok': Website.Status.WORKING,
    'live': Website.Status.WORKING,
    'active': Website.Status.WORKING,
    'not working': Website.Status.NOT_WORKING,
    'not_working': Website.Status.NOT_WORKING,
    'down': Website.Status.NOT_WORKING,
    'failed': Website.Status.NOT_WORKING,
    'error': Website.Status.NOT_WORKING,
    'offline': Website.Status.NOT_WORKING,
    'under maintenance': Website.Status.UNDER_MAINTENANCE,
    'under_maintenance': Website.Status.UNDER_MAINTENANCE,
    'maintenance': Website.Status.UNDER_MAINTENANCE,
    'pending': Website.Status.PENDING_VERIFICATION,
    'pending verification': Website.Status.PENDING_VERIFICATION,
    'pending_verification': Website.Status.PENDING_VERIFICATION,
}


def _normalize_header(value) -> str:
    if value is None:
        return ''
    return str(value).strip().lower()


def _parse_date(value) -> datetime.date | None:
    if value is None or str(value).strip() == '':
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    raw = str(value).strip()
    for fmt in (
        '%Y-%m-%d',
        '%d-%m-%Y',
        '%d/%m/%Y',
        '%m/%d/%Y',
        '%Y/%m/%d',
        '%d-%b-%Y',
        '%d %b %Y',
        '%b %d %Y',
        '%d.%m.%Y',
    ):
        try:
            return datetime.datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_url(raw: str) -> str:
    url = (raw or '').strip()
    if not url:
        return ''
    if not url.startswith(('http://', 'https://')):
        url = f'https://{url}'
    parsed = urlparse(url)
    if not parsed.netloc or '.' not in parsed.netloc and 'localhost' not in parsed.netloc:
        return ''
    return url


def _map_status(raw: str) -> str:
    key = (raw or '').strip().lower()
    return STATUS_MAP.get(key, Website.Status.PENDING_VERIFICATION)


def parse_and_import_excel(file_bytes: bytes, user=None, dry_run: bool = True) -> dict:
    """
    Parse Endpoint_Daily_Checklist.xlsx across all sheets.
    When `dry_run=True`, returns a preview without modifying the database.
    When `dry_run=False`, imports websites (deduplicated) and historical daily records
    without overwriting existing dates.
    """
    wb = openpyxl.load_workbook(filename=BytesIO(file_bytes), data_only=True)

    existing_by_name = {w.application_name.strip().lower(): w for w in Website.objects.all()}
    existing_by_url = {w.endpoint_url.strip().rstrip('/').lower(): w for w in Website.objects.all()}

    seen_app_names = set(existing_by_name.keys())
    seen_records_in_file = set()

    parsed_rows = []
    new_applications = []
    existing_applications = []
    invalid_rows = []
    duplicate_rows = []
    sheets_summary = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue

        # Locate header row (first row containing 'application' or 'endpoint')
        header_idx = None
        col_map = {}
        for idx, row in enumerate(rows[:10]):
            headers = [_normalize_header(c) for c in row]
            if any('application' in h for h in headers) or any('endpoint' in h for h in headers):
                header_idx = idx
                for col_i, h in enumerate(headers):
                    if 'date' in h and 'date' not in col_map:
                        col_map['date'] = col_i
                    elif ('application' in h or h in ('app', 'name', 'website name')) and 'app' not in col_map:
                        col_map['app'] = col_i
                    elif ('endpoint' in h or 'url' in h) and 'endpoint' not in col_map:
                        col_map['endpoint'] = col_i
                    elif 'status' in h and 'status' not in col_map:
                        col_map['status'] = col_i
                    elif 'note' in h or 'reason' in h or 'remark' in h:
                        col_map['notes'] = col_i
                break

        if header_idx is None or 'app' not in col_map or 'endpoint' not in col_map:
            sheets_summary.append({
                'sheet': sheet_name,
                'status': 'skipped',
                'reason': 'Missing Application Name or Endpoint column header',
                'rows': 0,
            })
            continue

        sheet_date_fallback = _parse_date(sheet_name)
        sheet_valid_count = 0

        for row_num, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
            if all(c is None or str(c).strip() == '' for c in row):
                continue

            app_name = str(row[col_map['app']] or '').strip()
            raw_endpoint = str(row[col_map['endpoint']] or '').strip()
            endpoint_url = _normalize_url(raw_endpoint)
            raw_date = row[col_map['date']] if 'date' in col_map and col_map['date'] < len(row) else None
            record_date = _parse_date(raw_date) or sheet_date_fallback or timezone.localdate()
            raw_status = str(row[col_map['status']] or '').strip() if 'status' in col_map and col_map['status'] < len(row) else ''
            mapped_status = _map_status(raw_status)
            notes = str(row[col_map['notes']] or '').strip() if 'notes' in col_map and col_map['notes'] < len(row) else ''

            if not app_name or not endpoint_url:
                invalid_rows.append({
                    'sheet': sheet_name,
                    'row': row_num,
                    'application_name': app_name,
                    'endpoint': raw_endpoint,
                    'reason': 'Missing application name or invalid endpoint URL',
                })
                continue

            app_key = app_name.lower()
            dedup_key = (app_key, record_date.isoformat())
            if dedup_key in seen_records_in_file:
                duplicate_rows.append({
                    'sheet': sheet_name,
                    'row': row_num,
                    'application_name': app_name,
                    'date': record_date.isoformat(),
                    'reason': 'Duplicate application and date entry in workbook',
                })
                continue
            seen_records_in_file.add(dedup_key)

            is_new = app_key not in seen_app_names and endpoint_url.rstrip('/').lower() not in existing_by_url
            if is_new:
                seen_app_names.add(app_key)
                new_applications.append({'application_name': app_name, 'endpoint_url': endpoint_url})
            elif app_key in existing_by_name and app_name not in existing_applications:
                existing_applications.append(app_name)

            parsed_rows.append({
                'sheet': sheet_name,
                'row': row_num,
                'application_name': app_name,
                'endpoint_url': endpoint_url,
                'date': record_date,
                'status': mapped_status,
                'notes': notes,
            })
            sheet_valid_count += 1

        sheets_summary.append({
            'sheet': sheet_name,
            'status': 'parsed',
            'rows': sheet_valid_count,
        })

    imported_apps_count = 0
    imported_records_count = 0
    skipped_existing_dates = 0

    if not dry_run and parsed_rows:
        with transaction.atomic():
            # Refresh maps inside transaction
            app_map = {w.application_name.strip().lower(): w for w in Website.objects.all()}
            url_map = {w.endpoint_url.strip().rstrip('/').lower(): w for w in Website.objects.all()}

            # Track latest date per website to set current_status accurately
            latest_per_app = {}

            for item in parsed_rows:
                app_key = item['application_name'].lower()
                url_key = item['endpoint_url'].rstrip('/').lower()

                website = app_map.get(app_key) or url_map.get(url_key)
                if not website:
                    website = Website.objects.create(
                        application_name=item['application_name'],
                        website_url=item['endpoint_url'],
                        endpoint_url=item['endpoint_url'],
                        current_status=item['status'],
                        notes=item['notes'],
                        created_by=user,
                    )
                    app_map[app_key] = website
                    url_map[url_key] = website
                    imported_apps_count += 1

                # Preserve historical daily records: do NOT overwrite existing dates
                _, created = DailyChecklistRecord.objects.get_or_create(
                    website=website,
                    check_date=item['date'],
                    defaults={
                        'status': item['status'],
                        'notes': item['notes'],
                        'checked_by': user,
                    },
                )
                if created:
                    imported_records_count += 1
                    checked_dt = timezone.make_aware(
                        datetime.datetime.combine(item['date'], datetime.time(9, 0))
                    )
                    MonitoringHistory.objects.create(
                        website=website,
                        checked_at=checked_dt,
                        status=item['status'],
                        is_available=(item['status'] == Website.Status.WORKING),
                        notes=item['notes'],
                        checked_by=user,
                        check_source=MonitoringHistory.Source.EXCEL_IMPORT,
                    )
                else:
                    skipped_existing_dates += 1

                prev_latest = latest_per_app.get(website.id)
                if not prev_latest or item['date'] >= prev_latest['date']:
                    latest_per_app[website.id] = item

            for wid, latest in latest_per_app.items():
                w = Website.objects.get(pk=wid)
                if not w.last_checked_at or latest['date'] >= w.last_checked_at.date():
                    w.current_status = latest['status']
                    if latest['notes']:
                        w.notes = latest['notes']
                    w.save(update_fields=['current_status', 'notes', 'updated_at'])

    return {
        'dry_run': dry_run,
        'sheets': sheets_summary,
        'total_valid_rows': len(parsed_rows),
        'new_applications_count': len(new_applications),
        'new_applications': new_applications[:50],
        'existing_applications_count': len(existing_applications),
        'invalid_rows_count': len(invalid_rows),
        'invalid_rows': invalid_rows[:50],
        'duplicate_rows_count': len(duplicate_rows),
        'duplicate_rows': duplicate_rows[:50],
        'preview_rows': [
            {
                'sheet': r['sheet'],
                'row': r['row'],
                'application_name': r['application_name'],
                'endpoint_url': r['endpoint_url'],
                'date': r['date'].isoformat(),
                'status': r['status'],
                'notes': r['notes'],
            }
            for r in parsed_rows[:100]
        ],
        'imported_apps_count': imported_apps_count,
        'imported_records_count': imported_records_count,
        'skipped_existing_dates': skipped_existing_dates,
    }
