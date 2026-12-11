import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

from django.db import close_old_connections, connection
from django.db.models import Q
from django.utils import timezone

from endpoints.models import MonitoringHistory, MonitoringSettings, Website
from .monitor import check_website_endpoint


logger = logging.getLogger(__name__)


def _check_one(website_id: int) -> bool:
    try:
        site = Website.objects.filter(pk=website_id).first()
        if site:
            check_website_endpoint(site, source=MonitoringHistory.Source.AUTO)
        return True
    except Exception:
        logger.exception('Check failed for website %s', website_id)
        return False
    finally:
        close_old_connections()


def run_due_checks(max_workers: int | None = None) -> int:
    """Check every monitored website whose interval has elapsed (in parallel). Returns how many were checked."""
    cfg = MonitoringSettings.get_solo()
    if not cfg.auto_monitoring_enabled:
        return 0
    now = timezone.now()
    due = []
    for site in Website.objects.filter(monitoring_enabled=True).filter(
        Q(last_checked_at__isnull=True) | Q(last_checked_at__lte=now)
    ):
        interval = site.check_interval_minutes or cfg.default_interval_minutes
        if site.last_checked_at and (now - site.last_checked_at).total_seconds() < interval * 60:
            continue
        due.append(site.pk)
    if not due:
        return 0
    workers = max_workers or getattr(settings, 'MONITOR_WORKERS', 10)
    if connection.vendor == 'sqlite':
        workers = 1  # SQLite cannot handle parallel writers; Postgres (production) can
    if workers <= 1 or len(due) == 1:
        return sum(1 for pk in due if _check_one(pk))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return sum(1 for ok in pool.map(_check_one, due) if ok)
