import logging
from concurrent.futures import ThreadPoolExecutor, wait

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
    """Check every monitored website whose interval has elapsed (in parallel). Returns how many were checked.

    Also records a heartbeat so the dashboard can warn when the monitor stops running."""
    cfg = MonitoringSettings.get_solo()
    checked = 0
    try:
        if cfg.auto_monitoring_enabled:
            checked = _scan(cfg, max_workers)
    finally:
        MonitoringSettings.objects.filter(pk=cfg.pk).update(last_scan_at=timezone.now(), last_scan_checked=checked)
    return checked


def _scan(cfg, max_workers) -> int:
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

    # Parallel, with a hard deadline: one hung site must never freeze monitoring for all the others.
    per_check = (cfg.request_timeout_seconds or 15) * 2 + 15       # two attempts + retry pause + SSL probe
    deadline = per_check * -(-len(due) // workers) + 30
    pool = ThreadPoolExecutor(max_workers=workers)
    futures = [pool.submit(_check_one, pk) for pk in due]
    done, stuck = wait(futures, timeout=deadline)
    pool.shutdown(wait=False, cancel_futures=True)
    if stuck:
        logger.error('%s check(s) did not finish within %ss and were abandoned', len(stuck), deadline)
    return sum(1 for f in done if f.result())
