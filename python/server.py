"""python server.py: your webhook endpoint, and /send for CRM automations.

- POST /webhooks/bluethread: give this URL (made public, e.g. with a tunnel) to an endpoint in the portal
- POST /send: {"to", "text", "idempotency_key", "line"?}, with `Authorization: Bearer <STARTER_SEND_TOKEN>`; off unless that's set
"""

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import crm
from bluethread import BlueThreadError, Client, MemorySeen, handle_event, verify_event
from env import load_env
from send_text import send_text

load_env()
SECRET = os.environ.get("BLUETHREAD_WEBHOOK_SECRET")
if not SECRET:
    raise SystemExit("BLUETHREAD_WEBHOOK_SECRET is not set")
SEND_TOKEN = os.environ.get("STARTER_SEND_TOKEN", "")
PORT = int(os.environ.get("PORT", "3000"))
MAX_BODY = 1_000_000

client = Client(os.environ.get("BLUETHREAD_API_KEY"), os.environ.get("BLUETHREAD_BASE_URL") or None)
seen = MemorySeen()


def describe(event):
    kind = event["type"]
    # webhook.test's data.message is a sentence, not a message
    if kind == "webhook.test":
        return kind
    message = (event.get("data") or {}).get("message") or {}
    if kind == "message.received":
        files = len(message.get("attachments") or [])
        return f"reply       from {message['from']}: {json.dumps(message.get('text') or '')}" + (f" + {files} file(s)" if files else "")
    if kind == "contact.opted_out":
        return f"opted out   {event['data']['contact']['address']}"
    if kind == "message.failed":
        return f"failed      {message['id']}  {(message.get('failure') or {}).get('reason', '')}"
    if message:
        return f"{kind[len('message.'):]:<11} {message['id']}"
    return kind


class Handler(BaseHTTPRequestHandler):
    def _body(self):
        length = self.headers.get("content-length") or "0"
        # A negative length would read until the client hangs up
        if not length.isdigit() or int(length) > MAX_BODY:
            raise ValueError("bad or too large content-length")
        length = int(length)
        return self.rfile.read(length)

    def _answer(self, status, payload=None):
        body = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(status)
        self.send_header("content-length", str(len(body)))
        if payload is not None:
            self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            if self.path == "/webhooks/bluethread":
                self._webhook()
            elif self.path == "/send":
                self._send()
            else:
                self._answer(404)
        except Exception as err:  # noqa: BLE001 - one place answers every failure
            print(f"POST {self.path}: {err}")
            status = err.status if isinstance(err, BlueThreadError) and err.status < 500 else 500
            self._answer(status)

    def _webhook(self):
        raw_body = self._body()
        if not verify_event(raw_body, self.headers, SECRET):
            return self._answer(401)
        event = json.loads(raw_body)
        try:
            # Done before answering, so a failure gets the event sent again. Keep it under a few seconds:
            # BlueThread waits 10. Slower work (downloading files, calling slow APIs): queue it and answer at once.
            if handle_event(event, crm, seen) == "handled":
                print(describe(event))
        except Exception as err:  # noqa: BLE001 - any CRM failure: let BlueThread retry
            print(f"event {event['id']} not handled: {err}")
            return self._answer(500)
        self._answer(200)

    def _send(self):
        token = (self.headers.get("authorization") or "").removeprefix("Bearer ")
        if not SEND_TOKEN or not hmac.compare_digest(token.encode(), SEND_TOKEN.encode()):
            return self._answer(401)
        body = json.loads(self._body() or b"{}")
        if not body.get("to") or not body.get("text") or not body.get("idempotency_key"):
            return self._answer(400, {"error": "to, text and idempotency_key are required"})
        result = send_text(client, crm, body["to"], body["text"], body["idempotency_key"], line=body.get("line"))
        if "message" in result:
            print(f"queued      {result['message']['id']}  to {result['message']['to']}")
        self._answer(409 if "skipped" in result else 202, result)

    def log_message(self, *args):
        pass  # one line per event instead, from describe()


if __name__ == "__main__":
    print(f"Listening on http://localhost:{PORT} (webhooks at /webhooks/bluethread)")
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
