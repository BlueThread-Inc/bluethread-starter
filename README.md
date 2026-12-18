# BlueThread starter

Working code for connecting your system to the [BlueThread API](https://bluethread.ca/docs): send a text, then receive what happens to it, the replies and the opt-outs. In Node and in Python, with no dependencies.

Run it once against your own phone to see the whole loop work. Then copy the parts you need into your system.

## What's in it

| Node | Python | What it is | What you do with it |
|---|---|---|---|
| `src/bluethread.js` | `bluethread.py` | Sending (with retries that never text anyone twice) and receiving events (signature check, duplicates skipped) | Copy it into your project as it is |
| `src/crm.js` | `crm.py` | Four functions: a reply came in, a status changed, a contact opted out, and "has this contact opted out?" | Fill them in with your own CRM's code |
| `src/crm.demo.js` | `crm_demo.py` | A stand-in CRM that keeps everything in `.data/crm.json` | Delete it once `crm` talks to your system |
| `src/sendText.js` | `send_text.py` | One send done properly: opted-out check, idempotency key, record the message | Use it, or do the same in your own send code |
| `src/server.js` | `server.py` | Your webhook endpoint, plus `/send` for CRM automations | Run it as a small service, or move its webhook handler into your own app |
| `src/send.js` | `send.py` | Sends one message from the command line | Use it to try things |

## Run it

You need an API key from the portal (Developers › Keys & webhooks), and a line that's ready.

1. Copy `.env.example` to `.env` and fill in `BLUETHREAD_API_KEY`.
2. Make port 3000 reachable from the internet with a tunnel, for example `cloudflared tunnel --url http://localhost:3000` or `ngrok http 3000`, and note its URL.
3. In the portal, add a webhook endpoint at that URL followed by `/webhooks/bluethread`. Put its signing secret in `.env` as `BLUETHREAD_WEBHOOK_SECRET`.
4. Start the server: `npm start` in `node/` (Node 20.6 or later), or `python server.py` in `python/` (Python 3.9 or later). It listens on port 3000.
5. Press **Send test** on the endpoint in the portal. The server prints `webhook.test`, and the portal's Event log shows it answered `200`.
6. Text your own phone: `npm run send -- 4165550142 "Hello from BlueThread"` (or `python send.py 4165550142 "Hello from BlueThread"`).

The send command prints the first line, and the server prints each event as it arrives:

```
queued      msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e  to +14165550142  on main
sent        msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e
delivered   msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e
read        msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e
reply       from +14165550142: "Thanks!"
```

Reply from your phone to see `reply`. Text STOP to see `opted out`; a send to that number is then refused.

## Make it yours

1. **Copy `bluethread.js` / `bluethread.py`** into your project. Change nothing in it; it does what's easy to get wrong.
2. **Fill in the four functions** in `crm` with calls to your CRM or database.
3. **Choose your idempotency keys.** Build each from your own record, like `booking-4821-reminder`, so a retry, a crash or a double click never texts anyone twice. The send command uses a random key only because it has no record of its own.
4. **Keep event ids in your database** if you run more than one server. `memorySeen` / `MemorySeen` only remembers them in one process.
5. **Decide where the webhook lives:**
   - Your own system: move the webhook handler into your app. Keep the raw body for the signature check: parse the JSON only after verifying it.
   - A hosted CRM you can't add code to: run `server.js` / `server.py` as a small bridge. Point your CRM's automations at `POST /send` with `STARTER_SEND_TOKEN` set, and make `crm` call your CRM's API.

## Good to know

- Events are handled before the server answers, so if your CRM code fails, the server answers `500` and BlueThread tries again later. BlueThread waits 10 seconds for an answer: if your work takes longer, queue it and answer at once.
- A file a contact sends comes with a link that works for up to an hour. Download it in `onReply` / `on_reply`, or get a new link later with `getAttachment` / `get_attachment`.
- Unknown event types are ignored, so new ones never break your code.
- Missed events? The portal's Event log can send any event from the last 28 days again, and `GET /v1/messages?created_after=…` catches up on messages.

## Tests

`npm test` in `node/`, `python -m unittest` in `python/`. Both check the signature code against an event signed the way BlueThread signs them (`testdata/signed-event.json`).

## More

- Docs: https://bluethread.ca/docs
- Every docs page in one file, for an AI assistant: https://bluethread.ca/llms-full.txt
- OpenAPI spec: https://bluethread.ca/docs/openapi.json
- Questions: your BlueThread representative, or https://bluethread.ca/contact
