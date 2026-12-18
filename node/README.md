# BlueThread starter, in Node

The [main README](../README.md) explains what the starter is and walks through trying it. This page is the Node reference.

You need Node 20.6 or later. There's nothing to install: the starter uses only what comes with Node.

## Commands

Run these from this folder, after copying `.env.example` to `.env` and filling it in.

| Command | What it does |
|---|---|
| `npm start` | Starts the server on port 3000. It receives events at `/webhooks/bluethread`. |
| `npm run send -- 4165550142 "Hello"` | Sends one message. Add a line key at the end to choose the line. |
| `npm test` | Runs the tests. |

## Settings

These go in `.env`.

| Name | What it is |
|---|---|
| `BLUETHREAD_API_KEY` | Your API key, from the portal. |
| `BLUETHREAD_WEBHOOK_SECRET` | Your webhook endpoint's signing secret. The server won't start without it. |
| `STARTER_SEND_TOKEN` | Optional. Setting it turns on `POST /send`, and callers must send it as a bearer token. |
| `PORT` | Optional. The server's port, 3000 unless you change it. |

## The functions you fill in

They're in `src/crm.js`.

```js
async onStatus({ messageId, status, failureReason, at })
async onReply({ messageId, from, line, text, attachments, at })
async onOptOut({ address, line, at })
async isOptedOut(address)
```

`status` is `sent`, `delivered`, `read` or `failed`, and `failureReason` is only set when it failed. `at` is when the thing happened. Events can arrive out of order, so if you already have a newer status for a message, ignore an older one.

The file also has `onSent`, which is called after each message is accepted. The stand-in CRM uses it to remember what you sent. It's optional: keep it if you'd like your CRM to record each message as it goes out, or remove it.

## Using the client on its own

```js
import { createClient } from './src/bluethread.js';

const client = createClient({ apiKey: process.env.BLUETHREAD_API_KEY });

const message = await client.sendMessage({
  idempotencyKey: 'booking-4821-reminder',
  to: '4165550142',
  text: 'Hi Sam, see you at 3pm tomorrow.',
});
```

`sendMessage` takes the same fields as the API's [Send a message](https://bluethread.ca/docs/send-a-message), so you can add `media`, `line`, `line_tag` or `kind`. When the API refuses a request, it throws a `BlueThreadError` with a `status`, a `code` such as `recipient_opted_out`, and a `requestId` to quote if you contact us.
