# BlueThread starter

This is a small, working example of how to connect your own system to the [BlueThread API](https://bluethread.ca/docs). It sends a text from your BlueThread line, then shows you everything that happens next: the message being delivered and read, the contact's reply, and an opt-out if they text STOP.

It comes in Node and in Python, and neither version needs anything installed beyond the language itself. Run it once with your own phone to watch the whole loop work, then copy the parts you need into your system.

```mermaid
sequenceDiagram
    participant You as Your system
    participant BT as BlueThread
    participant Phone as Contact's phone
    You->>BT: Send a message (one API call)
    BT->>Phone: iMessage, or SMS
    BT-->>You: sent, delivered, read (webhook events)
    Phone->>BT: Reply, or STOP
    BT-->>You: reply, opt-out (webhook events)
```

## Which way will you use it?

Most teams fall into one of two groups, and the starter works for both.

If you're adding texting to **a system you build yourselves**, you'll copy one file into your codebase and connect it to your own data. The little server in this project is only there so you can try things out.

If you use **a hosted CRM that you can't add code to**, you'll keep the server and run it as a small bridge. Your CRM's automations tell it when to send, and it writes replies and opt-outs back through your CRM's API.

Either way, start by trying it as it is.

## Try it in 15 minutes

You'll need an API key from the customer portal, under Developers › Keys & webhooks, and a line that's ready to send.

The steps below use Node. The same steps with Python commands are in [python/README.md](python/README.md), and the Node details are in [node/README.md](node/README.md).

1. In the `node` folder, copy `.env.example` to `.env` and paste your API key in as `BLUETHREAD_API_KEY`.

2. Give your computer a public address, so BlueThread can reach it. A tunnel does this, for example:

   ```
   cloudflared tunnel --url http://localhost:3000
   ```

   It prints an address like `https://something.trycloudflare.com`. Keep it running.

3. In the portal, add a webhook endpoint. Its URL is your tunnel's address followed by `/webhooks/bluethread`.

4. The portal shows the endpoint's signing secret once. Paste it into `.env` as `BLUETHREAD_WEBHOOK_SECRET`.

5. Start the server:

   ```
   npm start
   ```

6. Back in the portal, press **Send test** on your endpoint. The server prints `webhook.test`, which tells you BlueThread can reach you and the signature checks out.

7. In a second terminal, text your own phone:

   ```
   npm run send -- 4165550142 "Hello from BlueThread"
   ```

Your phone gets the message, and the server prints each thing that happens to it:

```
sent        msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e
delivered   msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e
read        msg_8f2c41d09b7e4a6c9d3e5f7a1b2c4d6e
reply       from +14165550142: "Thanks!"
```

Reply from your phone and you'll see the `reply` line. Text STOP and you'll see `opted out`. After that, try sending to the same number again: the starter refuses, because that contact has opted out.

While you try it, the starter keeps its contacts and messages in a file, `.data/crm.json`. That file is a stand-in for your real CRM, and you can open it to see what was recorded.

## The part you write

Everything the starter needs from your CRM is four functions. They live in `crm.js` (or `crm.py`), and to begin with they save to the stand-in file. Your job is to replace what's inside each one with a call to your own CRM or database.

```js
export const crm = {
  // A message you sent was sent, delivered, read, or failed
  async onStatus({ messageId, status, failureReason, at }) {},

  // A contact wrote to you
  async onReply({ messageId, from, line, text, attachments, at }) {},

  // A contact texted STOP: never text them again
  async onOptOut({ address, line, at }) {},

  // Asked before every send
  async isOptedOut(address) {},
};
```

You shouldn't need to change `bluethread.js` (or `bluethread.py`) at all. It handles the parts that are easy to get wrong: checking that an event really came from BlueThread, skipping an event that arrives twice, and retrying a failed send without ever texting someone twice.

## Moving it into your system

### If it's a system you build

Copy three files into your project: `bluethread`, your filled-in `crm`, and `sendText` (`send_text` in Python). Send every message through `sendText`. It asks your CRM whether the contact has opted out before sending, and records an opt-out that BlueThread knew about and you didn't.

Then move the webhook handler from `server.js` or `server.py` into your own web app. The rest, including the stand-in CRM, can go.

One detail matters when you move the handler. The signature is checked against the request body exactly as it arrived, so verify first and parse the JSON afterwards. Many web frameworks parse the body for you, and you'll need to ask yours for the raw version.

### If you use a hosted CRM

Keep the server and deploy it somewhere it can stay running. Set `STARTER_SEND_TOKEN` to a long random value, and have your CRM's automations call it when a text should go out:

```
POST /send
Authorization: Bearer <your STARTER_SEND_TOKEN>

{ "to": "4165550142", "text": "Hi Sam, see you at 3pm", "idempotency_key": "booking-4821-reminder" }
```

Then fill in the four `crm` functions with calls to your CRM's API, so that replies and opt-outs show up on the right contact.

### Choosing idempotency keys

Every send carries an idempotency key. If the same key is sent twice, BlueThread sends the message once and returns the original the second time. That's what makes a retry, a crash or a double click safe.

Build each key from something in your own records that identifies the message, such as `booking-4821-reminder`. The `send` command here uses a random key only because it has no record of its own to build one from.

## Before you go live

A few things are fine while you're trying the starter out, and need attention before real customers depend on it.

- If you run more than one copy of your server, keep the ids of handled events in your database. The starter remembers them in memory, which only works for a single process.
- BlueThread waits 10 seconds for your webhook to answer. The starter does its work first and answers afterwards, so that a failure in your CRM code makes BlueThread try again later. If your work can take more than a few seconds, put it on a queue and answer straight away.
- When a contact sends a photo or a file, its download link works for up to an hour. Download the file when the reply arrives, or ask for a new link later with `getAttachment` (`get_attachment` in Python).
- If your server was down and missed events, the portal's Event log can send any event from the last 28 days again. You can also ask the API for every message since a given time.
- Text only people who agreed to hear from you, and treat an opt-out as final.

## What's in the folder

| File (Node, Python) | What it's for |
|---|---|
| `bluethread.js`, `bluethread.py` | Sends messages and receives events. Copy it as it is. |
| `crm.js`, `crm.py` | The four functions you fill in. |
| `crm.demo.js`, `crm_demo.py` | The stand-in CRM. Delete it once yours is connected. |
| `sendText.js`, `send_text.py` | One send, start to finish: the opt-out check, the key, the record. |
| `server.js`, `server.py` | The webhook endpoint, and `/send` for CRM automations. |
| `send.js`, `send.py` | Sends one message from the command line. |
| `testdata/` | A sample event signed the way BlueThread signs them, used by the tests. |

The Node files are in `node/src`.

## Help and links

The [BlueThread docs](https://bluethread.ca/docs) cover every endpoint and event in detail. If you're working with an AI coding assistant, give it [every docs page in one file](https://bluethread.ca/llms-full.txt) or the [OpenAPI spec](https://bluethread.ca/docs/openapi.json).

If you get stuck, your BlueThread representative can go through it with you, or you can reach us at [bluethread.ca/contact](https://bluethread.ca/contact).
