import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { BlueThreadError } from '../src/bluethread.js';
import { sendText } from '../src/sendText.js';

const message = { id: 'msg_1', to: '+14165550142', status: 'queued' };
const send = { to: '4165550142', text: 'Hi', idempotencyKey: 'k1' };

describe('sendText', () => {
  it('sends with only the four CRM functions (no onSent)', async () => {
    const sent = [];
    const client = { sendMessage: async (args) => (sent.push(args), message) };
    const crm = { isOptedOut: async () => false };
    assert.deepEqual(await sendText(client, crm, send), { message });
    assert.deepEqual(sent, [{ to: '4165550142', text: 'Hi', line: undefined, kind: undefined, idempotencyKey: 'k1' }]);
  });

  it('tells onSent about the message when the CRM has one', async () => {
    const recorded = [];
    const crm = { isOptedOut: async () => false, onSent: async (m) => void recorded.push(m) };
    await sendText({ sendMessage: async () => message }, crm, send);
    assert.deepEqual(recorded, [message]);
  });

  it('sends nothing to a contact the CRM says has opted out', async () => {
    const client = { sendMessage: async () => assert.fail('nothing should be sent') };
    assert.deepEqual(await sendText(client, { isOptedOut: async () => true }, send), { skipped: 'opted_out' });
  });

  it('records an opt-out the API knew about, instead of failing', async () => {
    const optOuts = [];
    const client = { sendMessage: async () => { throw new BlueThreadError(409, 'recipient_opted_out', 'Opted out', 'req_1'); } };
    const crm = { isOptedOut: async () => false, onOptOut: async (o) => void optOuts.push(o.address) };
    assert.deepEqual(await sendText(client, crm, send), { skipped: 'opted_out' });
    assert.deepEqual(optOuts, ['4165550142']);
  });
});
