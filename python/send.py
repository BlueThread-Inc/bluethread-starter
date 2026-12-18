"""python send.py <to> "<text>" [line]

Sends one message. Its events arrive at the server (python server.py).
"""

import os
import sys
import uuid

import crm
from bluethread import Client
from env import load_env
from send_text import send_text

load_env()
if len(sys.argv) < 3:
    sys.exit('Usage: python send.py <phone number or email> "<text>" [line key]')
to, text = sys.argv[1], sys.argv[2]
line = sys.argv[3] if len(sys.argv) > 3 else None

client = Client(os.environ.get("BLUETHREAD_API_KEY"), os.environ.get("BLUETHREAD_BASE_URL") or None)
# One run = one message, so one key, reused by every retry inside send_message.
# In your system, build it from your own record instead (e.g. f"booking-{booking.id}-reminder").
idempotency_key = f"starter-{uuid.uuid4()}"

try:
    result = send_text(client, crm, to, text, idempotency_key, line=line, kind="conversation")
except Exception as err:
    request = getattr(err, "request_id", None)
    sys.exit(f"failed: {err}" + (f" (request {request})" if request else ""))
if "skipped" in result:
    print(f"not sent: {to} has opted out")
else:
    message = result["message"]
    print(f"queued      {message['id']}  to {message['to']}  on {message.get('line') or 'a default line'}")
