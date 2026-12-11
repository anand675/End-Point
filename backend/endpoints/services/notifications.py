"""Alerts when a website goes down or recovers: in-app (bell), e-mail and an optional chat webhook."""
import json
import logging
import threading

import requests
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q

from accounts.models import User
from endpoints.models import Notification, Website

logger = logging.getLogger(__name__)

IGNORED_PREVIOUS = (Website.Status.UNDER_MAINTENANCE,)


def alert_recipients(website: Website):
    """Admins, plus the user who owns (added) this application. Nobody else is alerted about it.

    Older applications with no recorded owner fall back to the users granted that server, so
    they are not left silent until an admin assigns an owner."""
    q = Q(role__in=(User.Role.SUPER_ADMIN, User.Role.ADMIN))
    if website.created_by_id:
        q |= Q(pk=website.created_by_id)
    elif website.server_id:
        q |= Q(allowed_servers=website.server_id) | Q(created_servers=website.server_id)
    return User.objects.filter(is_active=True).filter(q).distinct()


def _site_link() -> str:
    return (getattr(settings, 'PUBLIC_URL', '') or '').rstrip('/')


def _send_external(subject: str, body: str, emails: list[str]) -> None:
    if emails and settings.EMAIL_HOST:
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, emails, fail_silently=False)
        except Exception:
            logger.exception('Alert e-mail failed')
    hook = getattr(settings, 'ALERT_WEBHOOK_URL', '')
    if hook:
        try:
            requests.post(hook, data=json.dumps({'text': f'{subject}\n{body}'}),
                          headers={'Content-Type': 'application/json'}, timeout=8)
        except Exception:
            logger.exception('Alert webhook failed')


def notify_status_change(website: Website, old: str, new: str, error: str = '') -> int:
    """Create alerts only when the state really changes. Returns number of in-app alerts made."""
    if old == new or old in IGNORED_PREVIOUS:
        return 0
    if new == Website.Status.NOT_WORKING:
        kind = Notification.Kind.DOWN
        title = f'{website.application_name} is DOWN'
        message = (error or 'The website did not respond correctly.')[:480]
    elif new == Website.Status.WORKING and old == Website.Status.NOT_WORKING:
        kind = Notification.Kind.RECOVERED
        title = f'{website.application_name} is back UP'
        message = 'The website is working again.'
    else:
        return 0

    users = list(alert_recipients(website))
    Notification.objects.bulk_create([
        Notification(user=u, website=website, kind=kind, title=title, message=message) for u in users
    ])
    link = _site_link()
    body = f'{message}\nEndpoint: {website.endpoint_url}' + (f'\n{link}/websites' if link else '')
    emails = [u.email for u in users if u.email]
    # Send e-mail/webhook off the monitoring thread so a slow mail server never delays checks.
    threading.Thread(target=_send_external, args=(title, body, emails), daemon=True).start()
    return len(users)
