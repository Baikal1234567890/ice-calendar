import json
import urllib.error
import urllib.request
from email.utils import parseaddr
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class UnisenderGoEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = getattr(settings, "UNISENDER_GO_API_KEY", "")
        self.api_url = getattr(
            settings,
            "UNISENDER_GO_API_URL",
            "https://go2.unisender.ru/ru/transactional/api/v1/email/send.json",
        )
        self.timeout = getattr(settings, "EMAIL_TIMEOUT", 10)

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        if not self.api_key:
            if not self.fail_silently:
                raise ValueError("UNISENDER_GO_API_KEY is not configured in settings.")
            return 0

        sent_count = 0
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-API-KEY": self.api_key,
        }

        for message in email_messages:
            sender_raw = message.from_email or getattr(settings, "DEFAULT_FROM_EMAIL", "")
            sender_name, sender_email = parseaddr(sender_raw)
            if not sender_email:
                continue

            recipients = []
            for addr in (message.to or []):
                r_name, r_email = parseaddr(addr)
                if r_email:
                    entry = {"email": r_email}
                    if r_name:
                        entry["substitutions"] = {"to_name": r_name}
                    recipients.append(entry)

            if not recipients:
                continue

            body_payload = {
                "plaintext": message.body or "",
            }
            for alt_content, mimetype in getattr(message, "alternatives", []):
                if mimetype == "text/html":
                    body_payload["html"] = alt_content
                    break

            msg_obj = {
                "recipients": recipients,
                "from_email": sender_email,
                "subject": message.subject,
                "body": body_payload,
                "track_links": 0,
                "track_read": 0,
            }
            if sender_name:
                msg_obj["from_name"] = sender_name

            payload = {"message": msg_obj}

            req = urllib.request.Request(
                self.api_url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )

            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    if 200 <= resp.status < 300 and resp_data.get("status") == "success":
                        sent_count += 1
                    elif not self.fail_silently:
                        raise RuntimeError(f"Unisender Go API error: {resp_data}")
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                if not self.fail_silently:
                    raise RuntimeError(f"Unisender Go HTTP {exc.code}: {err_body}") from exc
            except Exception:
                if not self.fail_silently:
                    raise

        return sent_count
