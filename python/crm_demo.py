"""A stand-in CRM: contacts and messages in a JSON file, so the starter runs before you write any CRM code.

Delete it once crm.py talks to your own system.
"""

import json
import re
import threading
from functools import wraps
from pathlib import Path

FILE = Path(__file__).parent / ".data" / "crm.json"
# The server handles requests on threads: one read-modify-write of the file at a time
_lock = threading.Lock()


def _locked(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        with _lock:
            return fn(*args, **kwargs)
    return run


def _load():
    try:
        return json.loads(FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {"contacts": {}, "messages": {}}


def _save(data):
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(data, indent=2))


def normalize_address(address):
    """The API reads a 10-digit number as +1; events always give the full form."""
    if "@" in address:
        return address.strip().lower()
    digits = re.sub(r"\D", "", address)
    return f"+1{digits}" if len(digits) == 10 else f"+{digits}"


def _contact(data, address):
    return data["contacts"].setdefault(normalize_address(address), {"optedOut": False, "replies": []})


@_locked
def record_sent(message):
    data = _load()
    data["messages"][message["id"]] = {"to": message["to"], "text": message.get("text"), "status": message["status"], "statusAt": message["created_at"]}
    _contact(data, message["to"])
    _save(data)


@_locked
def set_status(message_id, status, failure_reason, at):
    data = _load()
    message = data["messages"].setdefault(message_id, {})
    # Events can arrive out of order: keep the latest by when it happened
    if message.get("statusAt") and message["statusAt"] > at:
        return
    message.update(status=status, statusAt=at, failureReason=failure_reason)
    _save(data)


@_locked
def add_reply(message_id, sender, text, attachments, at):
    data = _load()
    _contact(data, sender)["replies"].append({"messageId": message_id, "text": text, "files": len(attachments), "at": at})
    _save(data)


@_locked
def set_opted_out(address):
    data = _load()
    _contact(data, address)["optedOut"] = True
    _save(data)


@_locked
def is_opted_out(address):
    return _load()["contacts"].get(normalize_address(address), {}).get("optedOut", False)
