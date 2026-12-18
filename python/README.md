# BlueThread starter, in Python

The [main README](../README.md) explains what the starter is. This page has the Python commands for trying it, and the Python reference.

You need Python 3.9 or later. There's nothing to install: the starter uses only the standard library.

## Try it

You'll need an API key from the customer portal, under Developers › Keys & webhooks, and a line that's ready to send.

1. In this folder, copy `.env.example` to `.env` and paste your API key in as `BLUETHREAD_API_KEY`.

2. Give your computer a public address with a tunnel, and keep it running:

   ```
   cloudflared tunnel --url http://localhost:3000
   ```

3. In the portal, add a webhook endpoint. Its URL is your tunnel's address followed by `/webhooks/bluethread`.

4. Paste the endpoint's signing secret into `.env` as `BLUETHREAD_WEBHOOK_SECRET`. The portal shows it once.

5. Start the server:

   ```
   python server.py
   ```

6. In the portal, press **Send test** on your endpoint. The server prints `webhook.test`.

7. In a second terminal, text your own phone:

   ```
   python send.py 4165550142 "Hello from BlueThread"
   ```

The server prints `sent`, `delivered` and `read` as they happen. Reply from your phone to see `reply`, and text STOP to see `opted out`.

## Commands

| Command | What it does |
|---|---|
| `python server.py` | Starts the server on port 3000. It receives events at `/webhooks/bluethread`. |
| `python send.py 4165550142 "Hello"` | Sends one message. Add a line key at the end to choose the line. |
| `python -m unittest` | Runs the tests. |

## Settings

These go in `.env`.

| Name | What it is |
|---|---|
| `BLUETHREAD_API_KEY` | Your API key, from the portal. |
| `BLUETHREAD_WEBHOOK_SECRET` | Your webhook endpoint's signing secret. The server won't start without it. |
| `STARTER_SEND_TOKEN` | Optional. Setting it turns on `POST /send`, and callers must send it as a bearer token. |
| `PORT` | Optional. The server's port, 3000 unless you change it. |

## The functions you fill in

They're in `crm.py`.

```python
def on_status(message_id, status, failure_reason, at): ...
def on_reply(message_id, sender, line, text, attachments, at): ...
def on_opt_out(address, line, at): ...
def is_opted_out(address): ...
```

`status` is `sent`, `delivered`, `read` or `failed`, and `failure_reason` is only set when it failed. `at` is when the thing happened. Events can arrive out of order, so if you already have a newer status for a message, ignore an older one.

The file also has `on_sent`, which is called after each message is accepted. The stand-in CRM uses it to remember what you sent. It's optional: keep it if you'd like your CRM to record each message as it goes out, or remove it.

## Using the client on its own

```python
import os
from bluethread import Client

client = Client(os.environ["BLUETHREAD_API_KEY"])

message = client.send_message(
    "booking-4821-reminder",
    to="4165550142",
    text="Hi Sam, see you at 3pm tomorrow.",
)
```

The first argument is the idempotency key. After it, `send_message` takes the same fields as the API's [Send a message](https://bluethread.ca/docs/send-a-message), so you can add `media`, `line`, `line_tag` or `kind`. When the API refuses a request, it raises a `BlueThreadError` with a `status`, a `code` such as `recipient_opted_out`, and a `request_id` to quote if you contact us.
