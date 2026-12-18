// BlueThread API: send messages and receive events. Copy this file into your project as it is.
// - no dependencies: Node 20.6 or later (fetch, node:crypto)
// - docs: https://bluethread.ca/docs

import crypto from 'node:crypto';

export const DEFAULT_BASE_URL = 'https://api.bluethread.ca';

// An error the API answered with. Branch on `code`, never on `message`.
export class BlueThreadError extends Error {
  constructor(status, code, message, requestId) {
    super(`${status} ${code}: ${message}`);
    this.name = 'BlueThreadError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

// Retried: a network error, 429 (after its retry-after) and 5xx. Never 400, 401, 404, 409 or 422: fix the request.
const isRetryable = (status) => status === 429 || status >= 500;
const backoffMs = (attempt) => Math.min(30_000, 1000 * 2 ** (attempt - 1));
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function createClient({ apiKey, baseUrl = DEFAULT_BASE_URL, maxAttempts = 4, fetch = globalThis.fetch, sleep = wait }) {
  if (!apiKey) throw new Error('BLUETHREAD_API_KEY is not set');

  async function request(method, path, { body, headers = {} } = {}) {
    for (let attempt = 1; ; attempt++) {
      let res;
      try {
        res = await fetch(baseUrl + path, {
          method,
          headers: { authorization: `Bearer ${apiKey}`, ...(body ? { 'content-type': 'application/json' } : {}), ...headers },
          body: body ? JSON.stringify(body) : undefined,
        });
      } catch (err) {
        if (attempt >= maxAttempts) throw err;
        await sleep(backoffMs(attempt));
        continue;
      }
      if (res.ok) return res.json();
      if (isRetryable(res.status) && attempt < maxAttempts) {
        const retryAfter = Number(res.headers.get('retry-after'));
        await sleep(res.status === 429 && retryAfter > 0 ? retryAfter * 1000 : backoffMs(attempt));
        continue;
      }
      const json = await res.json().catch(() => ({}));
      throw new BlueThreadError(res.status, json.error?.code ?? 'unknown', json.error?.message ?? res.statusText, json.request_id);
    }
  }

  return {
    // { ok: true } for a live key
    ping: () => request('GET', '/v1/ping'),

    // Queues a message; resolves with it (status "queued"). What happens next comes as events.
    // - idempotencyKey: unique to this message in your system, e.g. "booking-4821-reminder"; the same on every retry
    // - message: { to, text, media?, line?, line_tag?, kind? }, as https://bluethread.ca/docs/send-a-message
    async sendMessage({ idempotencyKey, ...message }) {
      if (!idempotencyKey) throw new Error('sendMessage needs an idempotencyKey, so a retry never texts the contact twice');
      const { message: sent } = await request('POST', '/v1/messages', { body: message, headers: { 'idempotency-key': idempotencyKey } });
      return sent;
    },

    getMessage: (id) => request('GET', `/v1/messages/${encodeURIComponent(id)}`).then((r) => r.message),

    // A fresh download link for a file, when an event's link has expired
    getAttachment: (id) => request('GET', `/v1/attachments/${encodeURIComponent(id)}`).then((r) => r.attachment),
  };
}

// True when an event really came from BlueThread (Standard Webhooks)
// - rawBody: the body exactly as received, before JSON parsing
// - headers: lower-case names, as Node gives them
export function verifyEvent(rawBody, headers, secret, nowSeconds = Date.now() / 1000) {
  const id = headers['webhook-id'];
  const timestamp = headers['webhook-timestamp'];
  // Over five minutes from our clock: refused, so an old event can't be replayed
  if (!id || !/^\d+$/.test(timestamp ?? '') || Math.abs(nowSeconds - Number(timestamp)) > 300) return false;

  const key = Buffer.from(secret.replace(/^whsec_/, ''), 'base64');
  const want = Buffer.from(crypto.createHmac('sha256', key).update(`${id}.${timestamp}.${rawBody}`).digest('base64'));
  // Several signatures while a secret is being rotated: any one may match
  return (headers['webhook-signature'] ?? '').split(' ').some((signature) => {
    const [version, value = ''] = signature.split(',');
    const given = Buffer.from(value);
    return version === 'v1' && given.length === want.length && crypto.timingSafeEqual(given, want);
  });
}

// Event ids already handled. Fine for one process; with several servers, keep them in your database instead.
export function memorySeen(limit = 10_000) {
  const ids = new Set();
  return {
    has: async (id) => ids.has(id),
    add: async (id) => {
      ids.add(id);
      if (ids.size > limit) ids.delete(ids.values().next().value);
    },
  };
}

// Hands a verified event to your CRM; resolves with what was done, for logging
// - a repeat of an event already handled is skipped
// - an event type this code doesn't know is ignored, so new types never break you
// - throws when your CRM code does: answer non-2xx and BlueThread tries again
export async function handleEvent(event, crm, seen) {
  if (await seen.has(event.id)) return 'duplicate';
  const at = event.created_at;
  const message = event.data?.message;

  switch (event.type) {
    case 'message.sent':
    case 'message.delivered':
    case 'message.read':
    case 'message.failed':
      await crm.onStatus({
        messageId: message.id,
        status: event.type.slice('message.'.length),
        failureReason: message.failure?.reason ?? null,
        at,
      });
      break;
    case 'message.received':
      await crm.onReply({ messageId: message.id, from: message.from, line: message.line, text: message.text, attachments: message.attachments, at });
      break;
    case 'contact.opted_out':
      await crm.onOptOut({ address: event.data.contact.address, line: event.data.line, at });
      break;
    case 'webhook.test':
      break;
    default:
      return 'ignored';
  }
  await seen.add(event.id);
  return 'handled';
}
