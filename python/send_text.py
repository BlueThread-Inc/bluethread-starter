"""One send, the way your system should do it: opted-out check, idempotency key, record the message."""

from datetime import datetime, timezone

from bluethread import BlueThreadError


def send_text(client, crm, to, text, idempotency_key, line=None, kind=None):
    if crm.is_opted_out(to):
        return {"skipped": "opted_out"}
    try:
        message = client.send_message(idempotency_key, to=to, text=text, line=line, kind=kind)
    except BlueThreadError as err:
        # Final: they opted out where we hadn't heard yet. Record it, don't retry.
        if err.code == "recipient_opted_out":
            crm.on_opt_out(address=to, line=line, at=datetime.now(timezone.utc).isoformat())
            return {"skipped": "opted_out"}
        raise
    # Optional: a CRM that records each message as it goes out
    on_sent = getattr(crm, "on_sent", None)
    if on_sent:
        on_sent(message)
    return {"message": message}
