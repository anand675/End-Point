"""Who can see what. Admins (Super Admin / Admin) see everything; every other user only sees the
servers an admin granted them and the websites that run on those servers."""
from django.db.models import Q

from .models import DailyChecklistRecord, MonitoringHistory, Server, Website


def _full(user) -> bool:
    return user is None or user.has_full_access  # None = internal/system caller


def visible_servers(user):
    qs = Server.objects.all()
    if _full(user):
        return qs
    return qs.filter(Q(allowed_users=user) | Q(created_by=user)).distinct()


def visible_websites(user):
    qs = Website.objects.all()
    if _full(user):
        return qs
    return qs.filter(server_id__in=visible_servers(user).values('id'))


def visible_records(user):
    return DailyChecklistRecord.objects.filter(website_id__in=visible_websites(user).values('id'))


def visible_history(user):
    return MonitoringHistory.objects.filter(website_id__in=visible_websites(user).values('id'))
