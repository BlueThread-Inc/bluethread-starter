import unittest
from types import SimpleNamespace

from bluethread import BlueThreadError
from send_text import send_text

MESSAGE = {"id": "msg_1", "to": "+14165550142", "status": "queued"}


class FakeClient:
    def __init__(self, error=None):
        self.sent = []
        self.error = error

    def send_message(self, idempotency_key, **message):
        if self.error:
            raise self.error
        self.sent.append((idempotency_key, message))
        return MESSAGE


class SendText(unittest.TestCase):
    def test_sends_with_only_the_four_crm_functions(self):
        client = FakeClient()
        crm = SimpleNamespace(is_opted_out=lambda address: False)
        self.assertEqual(send_text(client, crm, "4165550142", "Hi", "k1"), {"message": MESSAGE})
        self.assertEqual(client.sent, [("k1", {"to": "4165550142", "text": "Hi", "line": None, "kind": None})])

    def test_tells_on_sent_about_the_message_when_the_crm_has_one(self):
        recorded = []
        crm = SimpleNamespace(is_opted_out=lambda address: False, on_sent=recorded.append)
        send_text(FakeClient(), crm, "4165550142", "Hi", "k1")
        self.assertEqual(recorded, [MESSAGE])

    def test_sends_nothing_to_a_contact_the_crm_says_has_opted_out(self):
        client = FakeClient()
        crm = SimpleNamespace(is_opted_out=lambda address: True)
        self.assertEqual(send_text(client, crm, "4165550142", "Hi", "k1"), {"skipped": "opted_out"})
        self.assertEqual(client.sent, [])

    def test_records_an_opt_out_the_api_knew_about(self):
        opt_outs = []
        client = FakeClient(BlueThreadError(409, "recipient_opted_out", "Opted out", "req_1"))
        crm = SimpleNamespace(is_opted_out=lambda address: False, on_opt_out=lambda address, line, at: opt_outs.append(address))
        self.assertEqual(send_text(client, crm, "4165550142", "Hi", "k1"), {"skipped": "opted_out"})
        self.assertEqual(opt_outs, ["4165550142"])


if __name__ == "__main__":
    unittest.main()
