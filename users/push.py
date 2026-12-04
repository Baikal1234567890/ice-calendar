import json
import logging
import os
from django.conf import settings
from pywebpush import webpush, WebPushException

logger = logging.getLogger(__name__)


def _resolve_vapid_private_key():
    key_file = getattr(settings, 'VAPID_PRIVATE_KEY_FILE', '') or os.environ.get('VAPID_PRIVATE_KEY_FILE', '')
    if key_file and os.path.exists(key_file):
        return key_file
    private_key = getattr(settings, 'VAPID_PRIVATE_KEY', '')
    if private_key and os.path.exists(private_key):
        return private_key
    return private_key


def send_push_for_notification(notification):
    public_key = getattr(settings, 'VAPID_PUBLIC_KEY', '')
    private_key = _resolve_vapid_private_key()
    if not public_key or not private_key:
        return

    subs = list(notification.user.push_subscriptions.all())
    if not subs:
        return

    payload = json.dumps({
        'title': 'NAVKA',
        'body': notification.message,
        'url': '/users/notifications/',
    }, ensure_ascii=False)

    vapid_claims = {'sub': getattr(settings, 'VAPID_ADMIN_EMAIL', 'mailto:admin@icecalendar.ru')}

    for sub in subs:
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth},
                },
                data=payload,
                vapid_private_key=private_key,
                vapid_claims=vapid_claims,
            )
        except WebPushException as exc:
            status = getattr(exc.response, 'status_code', None)
            if status in (404, 410):
                sub.delete()
            else:
                logger.warning("WebPush error for user=%s: %s", notification.user_id, exc)


def send_push_for_notifications(notifications):
    for notif in notifications:
        send_push_for_notification(notif)
