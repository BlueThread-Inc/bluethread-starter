import assert from 'node:assert/strict';
import fs from 'node:fs';
import { describe, it } from 'node:test';
import { BlueThreadError, createClient, handleEvent, memorySeen, verifyEvent } from '../src/bluethread.js';

// An event signed the way BlueThread signs them
const vector = JSON.parse(fs.readFileSync(new URL('../../testdata/signed-event.json', import.meta.url), 'utf8'));
const headers = { 'webhook-id': vector.id, 'webhook-timestamp': String(vector.timestamp), 'webhook-signature': vector.signature };

describe('verifyEvent', () => {
  it('accepts an event BlueThread signed', () => {
    assert.equal(verifyEvent(vector.body, headers, vector.secret, vector.timestamp + 10), true);
  });

  it('accepts it when one of several signatures matches (a secret being rotated)', () => {
    const rotating = { ...headers, 'webhook-signature': `v1,c29tZXRoaW5nIGVsc2U= ${vector.signature}` };
    assert.equal(verifyEvent(vector.body, rotating, vector.secret, vector.timestamp), true);
  });

  it('refuses a changed body, a wrong secret or a missing signature', () => {
    assert.equal(verifyEvent(vector.body.replace('Perfect', 'Perfekt'), headers, vector.secret, vector.timestamp), false);
    assert.equal(verifyEvent(vector.body, headers, 'whsec_' + Buffer.alloc(32).toString('base64'), vector.timestamp), false);
    assert.equal(verifyEvent(vector.body, { ...headers, 'webhook-signature': undefined }, vector.secret, vector.timestamp), false);
  });

  it('refuses a timestamp more than five minutes from now', () => {
    assert.equal(verifyEvent(vector.body, headers, vector.secret, vector.timestamp + 301), false);
    assert.equal(verifyEvent(vector.body, headers, vector.secret, vector.timestamp - 301), false);
  });
});

// A CRM that records what it's told
const recordingCrm = () => {
  const calls = [];
  const record = (name) => async (args) => void calls.push([name, args]);
  return { calls, onStatus: record('onStatus'), onReply: record('onReply'), onOptOut: record('onOptOut') };
};
const message = (overrides) => ({ id: 'msg_1', from: '+14165550142', line: 'main', text: 'hi', attachments: [], ...overrides });

describe('handleEvent', () => {
  it('passes a reply to onReply, once however often it arrives', async () => {
    const crm = recordingCrm();
    const seen = memorySeen();
    const event = JSON.parse(vector.body);
    assert.equal(await handleEvent(event, crm, seen), 'handled');
    assert.equal(await handleEvent(event, crm, seen), 'duplicate');
    assert.deepEqual(crm.calls, [
      ['onReply', { messageId: 'msg_3e5a7c9b1d2f4a6b8c0d2e4f6a8b0c1d', from: '+14165550142', line: 'main', text: 'Perfect, thanks!', attachments: [], at: '2026-12-05T15:31:48Z' }],
    ]);
  });

  it('passes each status to onStatus, with the failure reason', async () => {
    const crm = recordingCrm();
    const seen = memorySeen();
    await handleEvent({ id: 'evt_1', type: 'message.delivered', created_at: 't1', data: { message: message() } }, crm, seen);
    await handleEvent({ id: 'evt_2', type: 'message.failed', created_at: 't2', data: { message: message({ failure: { reason: 'unreachable' } }) } }, crm, seen);
    assert.deepEqual(crm.calls, [
      ['onStatus', { messageId: 'msg_1', status: 'delivered', failureReason: null, at: 't1' }],
      ['onStatus', { messageId: 'msg_1', status: 'failed', failureReason: 'unreachable', at: 't2' }],
    ]);
  });

  it('passes an opt-out to onOptOut', async () => {
    const crm = recordingCrm();
    const event = { id: 'evt_3', type: 'contact.opted_out', created_at: 't3', data: { contact: { address: '+14165550142' }, line: 'main' } };
    await handleEvent(event, crm, memorySeen());
    assert.deepEqual(crm.calls, [['onOptOut', { address: '+14165550142', line: 'main', at: 't3' }]]);
  });

  it('handles the portal\'s test event without calling the CRM (its data.message is a sentence)', async () => {
    const crm = recordingCrm();
    const event = { id: 'evt_t', type: 'webhook.test', created_at: 't', data: { message: 'A test event from the BlueThread API.' } };
    assert.equal(await handleEvent(event, crm, memorySeen()), 'handled');
    assert.deepEqual(crm.calls, []);
  });

  it('ignores an event type it does not know', async () => {
    const crm = recordingCrm();
    assert.equal(await handleEvent({ id: 'evt_4', type: 'line.renamed', data: {} }, crm, memorySeen()), 'ignored');
    assert.deepEqual(crm.calls, []);
  });

  it('leaves an event unhandled when the CRM throws, so its retry is handled', async () => {
    const seen = memorySeen();
    const event = { id: 'evt_5', type: 'contact.opted_out', created_at: 't', data: { contact: { address: 'a' }, line: 'main' } };
    const failing = { onOptOut: async () => { throw new Error('CRM down'); } };
    await assert.rejects(handleEvent(event, failing, seen), /CRM down/);
    assert.equal(await handleEvent(event, recordingCrm(), seen), 'handled');
  });
});

// A fetch that answers from a list, recording each request
const scriptedFetch = (answers) => {
  const requests = [];
  const fetch = async (url, init) => {
    requests.push({ url, ...init, headers: init.headers });
    const answer = answers.shift();
    if (answer instanceof Error) throw answer;
    return new Response(JSON.stringify(answer.body ?? {}), { status: answer.status, headers: answer.headers });
  };
  return { fetch, requests };
};
const queued = { status: 202, body: { message: { id: 'msg_1', status: 'queued' } } };

describe('sendMessage', () => {
  it('sends the Idempotency-Key and the key, and returns the message', async () => {
    const { fetch, requests } = scriptedFetch([queued]);
    const client = createClient({ apiKey: 'bt_live_test', baseUrl: 'https://api.test', fetch });
    const sent = await client.sendMessage({ idempotencyKey: 'booking-1-reminder', to: '4165550142', text: 'Hi' });
    assert.deepEqual(sent, { id: 'msg_1', status: 'queued' });
    assert.equal(requests[0].url, 'https://api.test/v1/messages');
    assert.equal(requests[0].headers.authorization, 'Bearer bt_live_test');
    assert.equal(requests[0].headers['idempotency-key'], 'booking-1-reminder');
    assert.deepEqual(JSON.parse(requests[0].body), { to: '4165550142', text: 'Hi' });
  });

  it('retries a network error, a 500 and a 429 with the same key, waiting retry-after on a 429', async () => {
    const waits = [];
    const { fetch, requests } = scriptedFetch([new TypeError('fetch failed'), { status: 500 }, { status: 429, headers: { 'retry-after': '7' } }, queued]);
    const client = createClient({ apiKey: 'k', fetch, sleep: async (ms) => void waits.push(ms) });
    await client.sendMessage({ idempotencyKey: 'k1', to: '4165550142', text: 'Hi' });
    assert.deepEqual(requests.map((r) => r.headers['idempotency-key']), ['k1', 'k1', 'k1', 'k1']);
    assert.deepEqual(waits, [1000, 2000, 7000]);
  });

  it('does not retry a refusal, and gives its code and request id', async () => {
    const refusal = { status: 409, body: { error: { code: 'recipient_opted_out', message: 'Opted out' }, request_id: 'req_1' } };
    const { fetch, requests } = scriptedFetch([refusal]);
    const client = createClient({ apiKey: 'k', fetch, sleep: async () => {} });
    await assert.rejects(client.sendMessage({ idempotencyKey: 'k1', to: '4165550142', text: 'Hi' }), (err) => {
      assert.ok(err instanceof BlueThreadError);
      assert.deepEqual([err.status, err.code, err.requestId], [409, 'recipient_opted_out', 'req_1']);
      return true;
    });
    assert.equal(requests.length, 1);
  });

  it('gives up after its last attempt', async () => {
    const { fetch, requests } = scriptedFetch([{ status: 500 }, { status: 500 }]);
    const client = createClient({ apiKey: 'k', fetch, maxAttempts: 2, sleep: async () => {} });
    await assert.rejects(client.sendMessage({ idempotencyKey: 'k1', to: 'x', text: 'y' }), (err) => err.status === 500);
    assert.equal(requests.length, 2);
  });

  it('refuses to send without an idempotency key', async () => {
    const client = createClient({ apiKey: 'k', fetch: async () => assert.fail('nothing should be sent') });
    await assert.rejects(client.sendMessage({ to: '4165550142', text: 'Hi' }), /idempotencyKey/);
  });
});
