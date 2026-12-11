import datetime
import logging
import socket
import ssl
import time
from urllib.parse import urlparse

import requests
from django.utils import timezone

from .notifications import notify_status_change
from endpoints.models import (
    DailyChecklistRecord,
    MonitoringHistory,
    MonitoringSettings,
    Website,
)

logger = logging.getLogger(__name__)


def _fetch_ssl_expiry(url: str, timeout: int = 4):
    """Return SSL certificate expiry date (datetime.date) for an HTTPS URL, or None."""
    parsed = urlparse(url)
    if parsed.scheme.lower() != 'https' or not parsed.hostname:
        return None
    port = parsed.port or 443
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((parsed.hostname, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=parsed.hostname) as ssock:
                cert = ssock.getpeercert()
                not_after = cert.get('notAfter')
                if not_after:
                    dt = datetime.datetime.strptime(not_after, '%b %d %H:%M:%S %Y %Z')
                    return dt.date()
    except Exception:
        return None
    return None


def _friendly_connection_error(exc: Exception) -> str:
    """requests' raw messages are walls of text; say what actually happened."""
    raw = str(exc).lower()
    if any(k in raw for k in ('getaddrinfo', 'name or service not known', 'nameresolution', 'nodename nor servname', 'temporary failure in name')):
        return 'Domain name could not be found (DNS lookup failed).'
    if any(k in raw for k in ('refused', '10061', 'errno 111')):
        return 'Connection refused: the application is not running or its port is closed.'
    if 'reset' in raw or '10054' in raw:
        return 'Connection was reset by the server.'
    if 'timed out' in raw or 'timeout' in raw:
        return 'Connection timed out: the server is not responding.'
    if 'unreachable' in raw or 'no route' in raw:
        return 'Server is unreachable (network problem).'
    return 'Could not connect to the server.'


def _evaluate_response_health(response: requests.Response) -> tuple[bool, str]:
    """
    Evaluate both HTTP status code and response payload so we don't rely solely on status codes.
    """
    code = response.status_code
    if code >= 400:
        return False, f'HTTP {code} {response.reason or ""}'.strip()

    content_type = (response.headers.get('Content-Type') or '').lower()
    if 'application/json' in content_type:
        try:
            payload = response.json()
            if isinstance(payload, dict):
                status_val = str(payload.get('status', '')).strip().lower()
                if status_val in ('down', 'error', 'unhealthy', 'fail', 'failed', 'critical'):
                    msg = payload.get('message') or payload.get('error') or f'Health payload reported "{status_val}"'
                    return False, str(msg)
                if payload.get('healthy') is False or payload.get('ok') is False:
                    msg = payload.get('message') or payload.get('error') or 'Health payload reported unhealthy'
                    return False, str(msg)
        except ValueError:
            pass

    return True, 'Website working normally.'


def check_website_endpoint(
    website: Website,
    checked_by=None,
    source: str = MonitoringHistory.Source.MANUAL,
    timeout_seconds: int | None = None,
) -> MonitoringHistory:
    """
    Execute an HTTP/HTTPS check against `health_check_url` (if set) or `endpoint_url`,
    record SSL expiry, update `Website`, append `MonitoringHistory`, and upsert today's
    `DailyChecklistRecord` without touching any prior date's records.
    """
    settings_obj = MonitoringSettings.get_solo()
    timeout = timeout_seconds or settings_obj.request_timeout_seconds or 15
    target_url = (website.health_check_url or '').strip() or website.endpoint_url

    now = timezone.now()
    previous_status = website.current_status

    def attempt():
        """One HTTP check. Returns (http_code, ms, is_available, error_message, notes, status)."""
        started = time.monotonic()
        try:
            resp = requests.get(
                target_url,
                timeout=timeout,
                allow_redirects=True,
                headers={'User-Agent': 'Bizentrix-Endpoint-Manager/1.0'},
            )
            ms = int((time.monotonic() - started) * 1000)
            healthy, msg = _evaluate_response_health(resp)
            if healthy:
                return resp.status_code, ms, True, '', msg, Website.Status.WORKING
            return resp.status_code, ms, False, msg, msg, Website.Status.NOT_WORKING
        except requests.exceptions.Timeout:
            ms = int((time.monotonic() - started) * 1000)
            err = f'Server connection timeout after {timeout}s.'
            return None, ms, False, err, err, Website.Status.NOT_WORKING
        except requests.exceptions.SSLError as exc:
            ms = int((time.monotonic() - started) * 1000)
            return None, ms, False, f'SSL error: {exc}', 'SSL certificate or TLS handshake error.', Website.Status.NOT_WORKING
        except requests.exceptions.ConnectionError as exc:
            ms = int((time.monotonic() - started) * 1000)
            return None, ms, False, _friendly_connection_error(exc), 'Server connection failed.', Website.Status.NOT_WORKING
        except requests.exceptions.RequestException as exc:
            ms = int((time.monotonic() - started) * 1000)
            return None, ms, False, str(exc), f'Request error: {exc}', Website.Status.NOT_WORKING

    http_code, response_time_ms, is_available, error_message, notes, new_status = attempt()
    if not is_available and source == MonitoringHistory.Source.AUTO:
        # One quick retry so a single dropped packet does not raise a false alarm.
        time.sleep(2)
        http_code, response_time_ms, is_available, error_message, notes, new_status = attempt()

    ssl_expiry = _fetch_ssl_expiry(website.endpoint_url) or _fetch_ssl_expiry(website.website_url)

    # Preserve UNDER_MAINTENANCE during automatic background checks
    if source == MonitoringHistory.Source.AUTO and website.current_status == Website.Status.UNDER_MAINTENANCE:
        new_status = Website.Status.UNDER_MAINTENANCE
        notes = website.notes or 'Under scheduled maintenance.'

    website.current_status = new_status
    website.last_checked_at = now
    website.last_response_code = http_code
    website.last_response_time_ms = response_time_ms
    website.last_error_message = error_message
    if ssl_expiry:
        website.ssl_expiry_date = ssl_expiry
    website.save()

    history = MonitoringHistory.objects.create(
        website=website,
        checked_at=now,
        status=new_status,
        http_status_code=http_code,
        response_time_ms=response_time_ms,
        is_available=is_available,
        error_message=error_message,
        notes=notes,
        checked_by=checked_by,
        check_source=source,
    )

    today = timezone.localdate()
    DailyChecklistRecord.objects.update_or_create(
        website=website,
        check_date=today,
        defaults={
            'status': new_status,
            'http_status_code': http_code,
            'response_time_ms': response_time_ms,
            'notes': notes,
            'checked_by': checked_by,
        },
    )

    try:
        notify_status_change(website, previous_status, new_status, error_message)
    except Exception:  # an alert problem must never break monitoring
        logger.exception('Could not send alert for website %s', website.pk)

    return history
