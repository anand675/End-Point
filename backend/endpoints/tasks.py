from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from .models import MonitoringHistory, MonitoringSettings, Website
from .services.monitor import check_website_endpoint


@shared_task
def check_single_website(website_id: int, source: str = MonitoringHistory.Source.AUTO) -> int | None:
    website = Website.objects.filter(pk=website_id).first()
    if not website:
        return None
    return check_website_endpoint(website, source=source).pk


@shared_task
def run_scheduled_monitoring() -> int:
    """Run checks for every website whose interval has elapsed. Called by Celery beat each minute."""
    cfg = MonitoringSettings.get_solo()
    if not cfg.auto_monitoring_enabled:
        return 0

    now = timezone.now()
    checked = 0
    for site in Website.objects.filter(monitoring_enabled=True).filter(
        Q(last_checked_at__isnull=True) | Q(last_checked_at__lte=now)
    ):
        interval = site.check_interval_minutes or cfg.default_interval_minutes
        if site.last_checked_at and (now - site.last_checked_at).total_seconds() < interval * 60:
            continue
        check_website_endpoint(site, source=MonitoringHistory.Source.AUTO)
        checked += 1
    return checked
