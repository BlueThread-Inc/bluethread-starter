"""BlueThread API: send messages and receive events. Copy this file into your project as it is.

No dependencies: Python 3.9 or later. Docs: https://bluethread.ca/docs
"""

import base64
import hashlib
import hmac
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

DEFAULT_BASE_URL = "https://api.bluethread.ca"
USER_AGENT = "bluethread-starter/1.0"


class BlueThreadError(Exception):
    """An error the API answered with. Branch on `code`, never on the message."""

    def __init__(self, status, code, message, request_id=None):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.request_id = request_id


def _is_retryable(status):
    # Retried: a network error, 429 (after its retry-after) and 5xx. Never 400, 401, 404, 409 or 422: fix the request.
    return status == 429 or status >= 500


def _backoff_seconds(attempt):
    return min(30, 2 ** (attempt - 1))


def _urlopen(request, timeout):
    return urllib.request.urlopen(request, timeout=timeout)


class Client:
    def __init__(self, api_key, base_url=None, max_attempts=4, sleep=time.sleep, opener=_urlopen):
        if not api_key:
            raise ValueError("BLUETHREAD_API_KEY is not set")
        self.api_key = api_key
        self.base_url = base_url or DEFAULT_BASE_URL
        self.max_attempts = max_attempts
        self.sleep = sleep
        self.opener = opener

    def _request(self, method, path, body=None, headers=None):
        # A user agent of our own: urllib's default one is refused (403) before it reaches the API
        all_headers = {"authorization": f"Bearer {self.api_key}", "user-agent": USER_AGENT, **(headers or {})}
        data = None
        if body is not None:
            all_headers["content-type"] = "application/json"
            data = json.dumps(body).encode()
        attempt = 0
        while True:
            attempt += 1
            request = urllib.request.Request(self.base_url + path, data=data, headers=all_headers, method=method)
            try:
                with self.opener(request, 30) as response:
                    return json.loads(response.read() or b"{}")
            except urllib.error.HTTPError as err:
                if _is_retryable(err.code) and attempt < self.max_attempts:
                    retry_after = err.headers.get("retry-after", "")
                    wait = int(retry_after) if err.code == 429 and retry_after.isdigit() else _backoff_seconds(attempt)
                    self.sleep(wait)
                    continue
                try:
                    payload = json.loads(err.read() or b"{}")
                except ValueError:
                    payload = {}
                error = payload.get("error") or {}
                raise BlueThreadError(err.code, error.get("code", "unknown"), error.get("message", err.reason), payload.get("request_id")) from None
            # A network failure of any kind (URLError, a timeout, a dropped connection); HTTPError is answered above
            except (OSError, http.client.HTTPException):
                if attempt >= self.max_attempts:
                    raise
                self.sleep(_backoff_seconds(attempt))

    def ping(self):
        """{"ok": True} for a live key."""
        return self._request("GET", "/v1/ping")

    def send_message(self, idempotency_key, **message):
        """Queues a message; returns it (status "queued"). What happens next comes as events.

        idempotency_key: unique to this message in your system, e.g. "booking-4821-reminder"; the same on every retry.
        message: to, text, and optionally media, line, line_tag, kind, as https://bluethread.ca/docs/send-a-message
        """
        if not idempotency_key:
            raise ValueError("send_message needs an idempotency_key, so a retry never texts the contact twice")
        body = {k: v for k, v in message.items() if v is not None}
        return self._request("POST", "/v1/messages", body, {"idempotency-key": idempotency_key})["message"]

    def get_message(self, message_id):
        return self._request("GET", f"/v1/messages/{urllib.parse.quote(message_id)}")["message"]

    def get_attachment(self, attachment_id):
        """A fresh download link for a file, when an event's link has expired."""
        return self._request("GET", f"/v1/attachments/{urllib.parse.quote(attachment_id)}")["attachment"]


def verify_event(raw_body, headers, secret, now=None):
    """True when an event really came from BlueThread (Standard Webhooks).

    raw_body: the body exactly as received, as bytes, before JSON parsing.
    headers: any mapping with case-insensitive get, e.g. a request's headers.
    """
    event_id = headers.get("webhook-id") or ""
    timestamp = headers.get("webhook-timestamp") or ""
    now = time.time() if now is None else now
    # Over five minutes from our clock: refused, so an old event can't be replayed
    if not event_id or not (timestamp.isascii() and timestamp.isdigit()) or abs(now - int(timestamp)) > 300:
        return False

    key = base64.b64decode(secret[len("whsec_"):] if secret.startswith("whsec_") else secret)
    signed = f"{event_id}.{timestamp}.".encode() + raw_body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest())
    # Several signatures while a secret is being rotated: any one may match
    return any(
        hmac.compare_digest(signature[3:].encode(), expected)
        for signature in (headers.get("webhook-signature") or "").split(" ")
        if signature.startswith("v1,")
    )


class MemorySeen:
    """Event ids already handled. Fine for one process; with several servers, keep them in your database instead."""

    def __init__(self, limit=10_000):
        self.ids = OrderedDict()
        self.limit = limit

    def has(self, event_id):
        return event_id in self.ids

    def add(self, event_id):
        self.ids[event_id] = True
        if len(self.ids) > self.limit:
            self.ids.popitem(last=False)


STATUS_EVENTS = {"message.sent", "message.delivered", "message.read", "message.failed"}


def handle_event(event, crm, seen):
    """Hands a verified event to your CRM; returns what was done, for logging.

    - a repeat of an event already handled is skipped
    - an event type this code doesn't know is ignored, so new types never break you
    - raises when your CRM code does: answer non-2xx and BlueThread tries again
    """
    if seen.has(event["id"]):
        return "duplicate"
    at = event.get("created_at")
    data = event.get("data") or {}
    message = data.get("message") or {}
    kind = event["type"]

    if kind in STATUS_EVENTS:
        crm.on_status(
            message_id=message["id"],
            status=kind[len("message."):],
            failure_reason=(message.get("failure") or {}).get("reason"),
            at=at,
        )
    elif kind == "message.received":
        crm.on_reply(
            message_id=message["id"], sender=message["from"], line=message.get("line"),
            text=message.get("text"), attachments=message.get("attachments", []), at=at,
        )
    elif kind == "contact.opted_out":
        crm.on_opt_out(address=data["contact"]["address"], line=data.get("line"), at=at)
    elif kind != "webhook.test":
        return "ignored"
    seen.add(event["id"])
    return "handled"
