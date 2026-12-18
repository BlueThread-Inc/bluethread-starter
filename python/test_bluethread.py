import http.client
import io
import json
import unittest
import urllib.error
from pathlib import Path

from bluethread import BlueThreadError, Client, MemorySeen, handle_event, verify_event

# An event signed the way BlueThread signs them
VECTOR = json.loads((Path(__file__).parent.parent / "testdata" / "signed-event.json").read_text())
BODY = VECTOR["body"].encode()
HEADERS = {"webhook-id": VECTOR["id"], "webhook-timestamp": str(VECTOR["timestamp"]), "webhook-signature": VECTOR["signature"]}
NOW = VECTOR["timestamp"]


class VerifyEvent(unittest.TestCase):
    def test_accepts_an_event_bluethread_signed(self):
        self.assertTrue(verify_event(BODY, HEADERS, VECTOR["secret"], NOW + 10))

    def test_accepts_one_matching_signature_among_several(self):
        rotating = {**HEADERS, "webhook-signature": f"v1,c29tZXRoaW5nIGVsc2U= {VECTOR['signature']}"}
        self.assertTrue(verify_event(BODY, rotating, VECTOR["secret"], NOW))

    def test_refuses_a_changed_body_a_wrong_secret_or_no_signature(self):
        self.assertFalse(verify_event(BODY.replace(b"Perfect", b"Perfekt"), HEADERS, VECTOR["secret"], NOW))
        self.assertFalse(verify_event(BODY, HEADERS, "whsec_" + "A" * 43 + "=", NOW))
        self.assertFalse(verify_event(BODY, {**HEADERS, "webhook-signature": None}, VECTOR["secret"], NOW))

    def test_refuses_a_timestamp_more_than_five_minutes_away(self):
        self.assertFalse(verify_event(BODY, HEADERS, VECTOR["secret"], NOW + 301))
        self.assertFalse(verify_event(BODY, HEADERS, VECTOR["secret"], NOW - 301))


class RecordingCrm:
    def __init__(self):
        self.calls = []

    def on_status(self, **kwargs):
        self.calls.append(("on_status", kwargs))

    def on_reply(self, **kwargs):
        self.calls.append(("on_reply", kwargs))

    def on_opt_out(self, **kwargs):
        self.calls.append(("on_opt_out", kwargs))


def message(**overrides):
    return {"id": "msg_1", "from": "+14165550142", "line": "main", "text": "hi", "attachments": [], **overrides}


class HandleEvent(unittest.TestCase):
    def test_passes_a_reply_to_on_reply_once_however_often_it_arrives(self):
        crm, seen = RecordingCrm(), MemorySeen()
        event = json.loads(VECTOR["body"])
        self.assertEqual(handle_event(event, crm, seen), "handled")
        self.assertEqual(handle_event(event, crm, seen), "duplicate")
        self.assertEqual(crm.calls, [("on_reply", {
            "message_id": "msg_3e5a7c9b1d2f4a6b8c0d2e4f6a8b0c1d", "sender": "+14165550142", "line": "main",
            "text": "Perfect, thanks!", "attachments": [], "at": "2026-12-05T15:31:48Z",
        })])

    def test_passes_each_status_with_the_failure_reason(self):
        crm, seen = RecordingCrm(), MemorySeen()
        handle_event({"id": "evt_1", "type": "message.delivered", "created_at": "t1", "data": {"message": message()}}, crm, seen)
        handle_event({"id": "evt_2", "type": "message.failed", "created_at": "t2", "data": {"message": message(failure={"reason": "unreachable"})}}, crm, seen)
        self.assertEqual(crm.calls, [
            ("on_status", {"message_id": "msg_1", "status": "delivered", "failure_reason": None, "at": "t1"}),
            ("on_status", {"message_id": "msg_1", "status": "failed", "failure_reason": "unreachable", "at": "t2"}),
        ])

    def test_passes_an_opt_out_to_on_opt_out(self):
        crm = RecordingCrm()
        event = {"id": "evt_3", "type": "contact.opted_out", "created_at": "t3", "data": {"contact": {"address": "+14165550142"}, "line": "main"}}
        handle_event(event, crm, MemorySeen())
        self.assertEqual(crm.calls, [("on_opt_out", {"address": "+14165550142", "line": "main", "at": "t3"})])

    def test_handles_the_portals_test_event_without_calling_the_crm(self):
        crm = RecordingCrm()
        event = {"id": "evt_t", "type": "webhook.test", "created_at": "t", "data": {"message": "A test event from the BlueThread API."}}
        self.assertEqual(handle_event(event, crm, MemorySeen()), "handled")
        self.assertEqual(crm.calls, [])

    def test_ignores_an_event_type_it_does_not_know(self):
        crm = RecordingCrm()
        self.assertEqual(handle_event({"id": "evt_4", "type": "line.renamed", "data": {}}, crm, MemorySeen()), "ignored")
        self.assertEqual(crm.calls, [])

    def test_leaves_an_event_unhandled_when_the_crm_raises(self):
        seen = MemorySeen()
        event = {"id": "evt_5", "type": "contact.opted_out", "created_at": "t", "data": {"contact": {"address": "a"}, "line": "main"}}

        class Failing:
            def on_opt_out(self, **kwargs):
                raise RuntimeError("CRM down")

        with self.assertRaisesRegex(RuntimeError, "CRM down"):
            handle_event(event, Failing(), seen)
        self.assertEqual(handle_event(event, RecordingCrm(), seen), "handled")


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def http_error(status, body=None, headers=None):
    return urllib.error.HTTPError("https://api.test", status, "error", headers or {}, io.BytesIO(json.dumps(body or {}).encode()))


class ScriptedOpener:
    """Answers each request from a list, recording it."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return FakeResponse(json.dumps(answer).encode())


QUEUED = {"message": {"id": "msg_1", "status": "queued"}}


class SendMessage(unittest.TestCase):
    def test_sends_the_key_and_idempotency_key_and_returns_the_message(self):
        opener = ScriptedOpener([QUEUED])
        client = Client("bt_live_test", "https://api.test", opener=opener)
        sent = client.send_message("booking-1-reminder", to="4165550142", text="Hi", line=None)
        self.assertEqual(sent, {"id": "msg_1", "status": "queued"})
        request = opener.requests[0]
        self.assertEqual(request.full_url, "https://api.test/v1/messages")
        self.assertEqual(request.get_header("Authorization"), "Bearer bt_live_test")
        self.assertEqual(request.get_header("Idempotency-key"), "booking-1-reminder")
        self.assertEqual(request.get_header("User-agent"), "bluethread-starter/1.0")
        self.assertEqual(json.loads(request.data), {"to": "4165550142", "text": "Hi"})

    def test_retries_a_network_error_a_500_and_a_429_with_the_same_key(self):
        waits = []
        opener = ScriptedOpener([urllib.error.URLError("down"), http_error(500), http_error(429, headers={"retry-after": "7"}), QUEUED])
        client = Client("k", opener=opener, sleep=waits.append)
        client.send_message("k1", to="4165550142", text="Hi")
        self.assertEqual([r.get_header("Idempotency-key") for r in opener.requests], ["k1"] * 4)
        self.assertEqual(waits, [1, 2, 7])

    def test_retries_a_dropped_connection_and_a_timeout(self):
        opener = ScriptedOpener([http.client.RemoteDisconnected("closed"), TimeoutError("timed out"), QUEUED])
        client = Client("k", opener=opener, sleep=lambda s: None)
        self.assertEqual(client.send_message("k1", to="4165550142", text="Hi"), QUEUED["message"])
        self.assertEqual(len(opener.requests), 3)

    def test_does_not_retry_a_refusal_and_gives_its_code_and_request_id(self):
        refusal = http_error(409, {"error": {"code": "recipient_opted_out", "message": "Opted out"}, "request_id": "req_1"})
        opener = ScriptedOpener([refusal])
        client = Client("k", opener=opener, sleep=lambda s: None)
        with self.assertRaises(BlueThreadError) as caught:
            client.send_message("k1", to="4165550142", text="Hi")
        self.assertEqual((caught.exception.status, caught.exception.code, caught.exception.request_id), (409, "recipient_opted_out", "req_1"))
        self.assertEqual(len(opener.requests), 1)

    def test_gives_up_after_its_last_attempt(self):
        opener = ScriptedOpener([http_error(500), http_error(500)])
        client = Client("k", opener=opener, max_attempts=2, sleep=lambda s: None)
        with self.assertRaises(BlueThreadError) as caught:
            client.send_message("k1", to="x", text="y")
        self.assertEqual(caught.exception.status, 500)
        self.assertEqual(len(opener.requests), 2)

    def test_refuses_to_send_without_an_idempotency_key(self):
        client = Client("k", opener=lambda *a: self.fail("nothing should be sent"))
        with self.assertRaisesRegex(ValueError, "idempotency_key"):
            client.send_message("", to="4165550142", text="Hi")


if __name__ == "__main__":
    unittest.main()
