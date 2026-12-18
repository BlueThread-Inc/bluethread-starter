"""Your CRM: the four things BlueThread needs from it. Replace each body with calls to your own system.

These use the stand-in CRM (crm_demo.py) so the starter runs as it is.
"""

import crm_demo


def on_status(message_id, status, failure_reason, at):
    """A message you sent changed status: sent, delivered, read or failed.

    at: when it happened; events can arrive out of order, so ignore one older than what you have.
    """
    crm_demo.set_status(message_id, status, failure_reason, at)


def on_reply(message_id, sender, line, text, attachments, at):
    """A contact wrote to you: log it on the contact, notify whoever owns the conversation.

    attachments[].url works for up to an hour: download the files now (get_attachment gives a new link later).
    """
    crm_demo.add_reply(message_id, sender, text, attachments, at)


def on_opt_out(address, line, at):
    """A contact opted out (texted STOP): never send to them again."""
    crm_demo.set_opted_out(address)


def is_opted_out(address):
    """Checked before every send. BlueThread refuses a send to an opted-out contact too (409 recipient_opted_out)."""
    return crm_demo.is_opted_out(address)


def on_sent(message):
    """Not one of the four: the stand-in keeps what you sent, so statuses have something to update."""
    crm_demo.record_sent(message)
