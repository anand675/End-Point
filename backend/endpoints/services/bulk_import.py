"""Bulk-add websites from pasted text or a CSV/Excel file: just application name + endpoint URL."""
import csv
import io
import re
from urllib.parse import urlparse

import openpyxl
from django.db import transaction

from endpoints.models import Server, Website

MAX_ROWS = 500
NAME_HEADERS = ('application', 'app name', 'name', 'app')
URL_HEADERS = ('endpoint', 'url', 'website', 'link')
IP_RE = re.compile(r'^\d{1,3}(\.\d{1,3}){3}$')


def normalize_url(raw: str) -> str:
    url = (raw or '').strip().strip('<>"\'')
    if url and not re.match(r'^https?://', url, re.I):
        url = f'https://{url}'
    return url


def _valid_url(url: str) -> bool:
    if len(url) > 500:
        return False
    try:
        p = urlparse(url)
    except ValueError:
        return False
    host = p.hostname or ''
    return bool(host) and (('.' in host) or host == 'localhost' or IP_RE.match(host) is not None)


def _is_header(name: str, url: str) -> bool:
    n, u = name.strip().lower(), url.strip().lower()
    return any(h in n for h in NAME_HEADERS) and any(h in u for h in URL_HEADERS)


def parse_text(text: str) -> list[tuple[int, str, str]]:
    rows = []
    for i, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        for sep in ('\t', '|', ','):
            if sep in line:
                parts = [p.strip() for p in line.split(sep) if p.strip()]
                break
        else:
            parts = line.rsplit(None, 1)  # "Name https://x.com"
        name = parts[0] if parts else ''
        url = parts[-1] if len(parts) > 1 else ''
        if i == 1 and _is_header(name, url):
            continue
        rows.append((i, name, url))
    return rows


def _rows_from_grid(grid) -> list[tuple[int, str, str]]:
    rows, name_i, url_i, start = [], 0, 1, 0
    for idx, row in enumerate(grid[:10]):
        cells = [str(c or '').strip().lower() for c in row]
        n = next((k for k, c in enumerate(cells) if any(h in c for h in NAME_HEADERS)), None)
        u = next((k for k, c in enumerate(cells) if k != n and any(h in c for h in URL_HEADERS)), None)
        if n is not None and u is not None:
            name_i, url_i, start = n, u, idx + 1
            break
    for idx in range(start, len(grid)):
        row = grid[idx]
        name = str(row[name_i] if name_i < len(row) and row[name_i] is not None else '').strip()
        url = str(row[url_i] if url_i < len(row) and row[url_i] is not None else '').strip()
        if name or url:
            rows.append((idx + 1, name, url))
    return rows


def parse_file(filename: str, data: bytes) -> list[tuple[int, str, str]]:
    lower = filename.lower()
    if lower.endswith(('.xlsx', '.xlsm')):
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = []
        for ws in wb.worksheets:
            rows.extend(_rows_from_grid([list(r) for r in ws.iter_rows(values_only=True)]))
        return rows
    if lower.endswith(('.csv', '.txt')):
        text = data.decode('utf-8-sig', errors='replace')
        return _rows_from_grid([r for r in csv.reader(io.StringIO(text))])
    raise ValueError('Unsupported file type. Use .xlsx, .csv or .txt.')


def run_bulk_import(raw_rows, server: Server | None, environment: str, dry_run: bool = True, created_by=None) -> dict:
    if len(raw_rows) > MAX_ROWS:
        raise ValueError(f'Too many rows ({len(raw_rows)}). The limit is {MAX_ROWS} per import.')

    existing = {n.lower() for n in Website.objects.values_list('application_name', flat=True)}
    seen: set[str] = set()
    results = []
    for line, name, raw_url in raw_rows:
        name = name.strip()
        url = normalize_url(raw_url)
        key = name.lower()
        if not name or len(name) > 200:
            state, reason = 'invalid', 'Missing or too long application name'
        elif not url or not _valid_url(url):
            state, reason = 'invalid', 'Missing or invalid endpoint URL'
        elif key in existing:
            state, reason = 'exists', 'An application with this name already exists'
        elif key in seen:
            state, reason = 'duplicate', 'Repeated in this list'
        else:
            state, reason = 'new', ''
            seen.add(key)
        results.append({'line': line, 'application_name': name, 'endpoint_url': url, 'state': state, 'reason': reason})

    to_create = [r for r in results if r['state'] == 'new']
    created = 0
    if not dry_run and to_create:
        with transaction.atomic():
            for r in to_create:
                Website.objects.create(
                    application_name=r['application_name'], website_url=r['endpoint_url'],
                    endpoint_url=r['endpoint_url'], environment=environment, server=server,
                    server_name=server.name if server else '', created_by=created_by,
                )
                created += 1

    counts = {s: sum(1 for r in results if r['state'] == s) for s in ('new', 'exists', 'duplicate', 'invalid')}
    return {'dry_run': dry_run, 'total': len(results), 'counts': counts, 'created': created, 'rows': results}
