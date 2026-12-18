// One send, the way your system should do it: opted-out check, idempotency key, record the message
import { BlueThreadError } from './bluethread.js';

export async function sendText(client, crm, { to, text, line, kind, idempotencyKey }) {
  if (await crm.isOptedOut(to)) return { skipped: 'opted_out' };
  try {
    const message = await client.sendMessage({ to, text, line, kind, idempotencyKey });
    // Optional: a CRM that records each message as it goes out
    await crm.onSent?.(message);
    return { message };
  } catch (err) {
    // Final: they opted out where we hadn't heard yet. Record it, don't retry.
    if (err instanceof BlueThreadError && err.code === 'recipient_opted_out') {
      await crm.onOptOut({ address: to, line: line ?? null, at: new Date().toISOString() });
      return { skipped: 'opted_out' };
    }
    throw err;
  }
}
