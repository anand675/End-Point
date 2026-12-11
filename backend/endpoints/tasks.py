from celery import shared_task
from .models import MonitoringHistory, Website
from .services.monitor import check_website_endpoint
from .services.scheduler import run_due_checks


@shared_task
def check_single_website(website_id: int, source: str = MonitoringHistory.Source.AUTO) -> int | None:
    website = Website.objects.filter(pk=website_id).first()
    if not website:
        return None
    return check_website_endpoint(website, source=source).pk


@shared_task
def run_scheduled_monitoring() -> int:
    """Run checks for every website whose interval has elapsed (Celery beat, if used)."""
    return run_due_checks()
