// npm start: your webhook endpoint, and /send for CRM automations
// - POST /webhooks/bluethread: give this URL (made public, e.g. with a tunnel) to an endpoint in the portal
// - POST /send: { "to", "text", "idempotency_key", "line"? }, with `Authorization: Bearer <STARTER_SEND_TOKEN>`; off unless that's set
import http from 'node:http';
import crypto from 'node:crypto';
import { createClient, handleEvent, memorySeen, verifyEvent } from './bluethread.js';
import { crm } from './crm.js';
import { sendText } from './sendText.js';

const { BLUETHREAD_API_KEY, BLUETHREAD_WEBHOOK_SECRET, BLUETHREAD_BASE_URL, STARTER_SEND_TOKEN, PORT = '3000' } = process.env;
if (!BLUETHREAD_WEBHOOK_SECRET) throw new Error('BLUETHREAD_WEBHOOK_SECRET is not set');

const client = createClient({ apiKey: BLUETHREAD_API_KEY, baseUrl: BLUETHREAD_BASE_URL || undefined });
const seen = memorySeen();
const MAX_BODY = 1_000_000;

const readBody = (req) =>
  new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY) reject(new Error('body too large'));
      else chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    req.on('error', reject);
  });

const sameToken = (given, want) => {
  const a = Buffer.from(given);
  const b = Buffer.from(want);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
};

function describe(event) {
  // webhook.test's data.message is a sentence, not a message
  if (event.type === 'webhook.test') return event.type;
  const m = event.data?.message;
  if (event.type === 'message.received') return `reply       from ${m.from}: ${JSON.stringify(m.text ?? '')}${m.attachments.length ? ` + ${m.attachments.length} file(s)` : ''}`;
  if (event.type === 'contact.opted_out') return `opted out   ${event.data.contact.address}`;
  if (event.type === 'message.failed') return `failed      ${m.id}  ${m.failure?.reason ?? ''}`;
  if (m) return `${event.type.slice('message.'.length).padEnd(11)} ${m.id}`;
  return event.type;
}

async function onWebhook(req, res) {
  const rawBody = await readBody(req);
  if (!verifyEvent(rawBody, req.headers, BLUETHREAD_WEBHOOK_SECRET)) return res.writeHead(401).end();
  const event = JSON.parse(rawBody);
  try {
    // Done before answering, so a failure gets the event sent again. Keep it under a few seconds:
    // BlueThread waits 10. Slower work (downloading files, calling slow APIs): queue it and answer at once.
    const outcome = await handleEvent(event, crm, seen);
    if (outcome === 'handled') console.log(describe(event));
    res.writeHead(200).end();
  } catch (err) {
    console.error(`event ${event.id} not handled: ${err.message}`);
    res.writeHead(500).end();
  }
}

async function onSend(req, res) {
  const token = (req.headers.authorization ?? '').replace(/^Bearer /, '');
  if (!STARTER_SEND_TOKEN || !sameToken(token, STARTER_SEND_TOKEN)) return res.writeHead(401).end();
  const body = JSON.parse((await readBody(req)) || '{}');
  if (!body.to || !body.text || !body.idempotency_key) {
    return res.writeHead(400, { 'content-type': 'application/json' }).end(JSON.stringify({ error: 'to, text and idempotency_key are required' }));
  }
  const result = await sendText(client, crm, { to: body.to, text: body.text, line: body.line, idempotencyKey: body.idempotency_key });
  if (result.message) console.log(`queued      ${result.message.id}  to ${result.message.to}`);
  res.writeHead(result.skipped ? 409 : 202, { 'content-type': 'application/json' }).end(JSON.stringify(result));
}

const server = http.createServer((req, res) => {
  const route = `${req.method} ${req.url}`;
  const handler = route === 'POST /webhooks/bluethread' ? onWebhook : route === 'POST /send' ? onSend : null;
  if (!handler) return res.writeHead(404).end();
  handler(req, res).catch((err) => {
    console.error(`${route}: ${err.message}`);
    if (!res.headersSent) res.writeHead(err.status && err.status < 500 ? err.status : 500).end();
  });
});

server.listen(Number(PORT), () => console.log(`Listening on http://localhost:${PORT} (webhooks at /webhooks/bluethread)`));
