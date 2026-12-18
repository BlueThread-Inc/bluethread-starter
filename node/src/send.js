// npm run send -- <to> "<text>" [line]
// Sends one message. Its events arrive at the server (npm start).
import crypto from 'node:crypto';
import { createClient } from './bluethread.js';
import { crm } from './crm.js';
import { sendText } from './sendText.js';

const [to, text, line] = process.argv.slice(2);
if (!to || !text) {
  console.error('Usage: npm run send -- <phone number or email> "<text>" [line key]');
  process.exit(1);
}

const client = createClient({ apiKey: process.env.BLUETHREAD_API_KEY, baseUrl: process.env.BLUETHREAD_BASE_URL || undefined });
// One run = one message, so one key, reused by every retry inside sendMessage.
// In your system, build it from your own record instead (e.g. `booking-${booking.id}-reminder`).
const idempotencyKey = `starter-${crypto.randomUUID()}`;

try {
  const result = await sendText(client, crm, { to, text, line, kind: 'conversation', idempotencyKey });
  if (result.skipped) console.log(`not sent: ${to} has opted out`);
  else console.log(`queued      ${result.message.id}  to ${result.message.to}  on ${result.message.line ?? 'a default line'}`);
} catch (err) {
  console.error(`failed: ${err.message}${err.requestId ? ` (request ${err.requestId})` : ''}`);
  process.exit(1);
}
