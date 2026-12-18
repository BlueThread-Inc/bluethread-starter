// A stand-in CRM: contacts and messages in a JSON file, so the starter runs before you write any CRM code.
// Delete it once crm.js talks to your own system.

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const FILE = fileURLToPath(new URL('../.data/crm.json', import.meta.url));

function load() {
  try {
    return JSON.parse(fs.readFileSync(FILE, 'utf8'));
  } catch {
    return { contacts: {}, messages: {} };
  }
}
function save(data) {
  fs.mkdirSync(path.dirname(FILE), { recursive: true });
  fs.writeFileSync(FILE, JSON.stringify(data, null, 2));
}

// The API reads a 10-digit number as +1; events always give the full form
export const normalizeAddress = (address) => {
  const digits = address.replace(/[^\d]/g, '');
  if (address.includes('@')) return address.trim().toLowerCase();
  return digits.length === 10 ? `+1${digits}` : `+${digits}`;
};

const contact = (data, address) => (data.contacts[normalizeAddress(address)] ??= { optedOut: false, replies: [] });

export const demoCrm = {
  recordSent(message) {
    const data = load();
    data.messages[message.id] = { to: message.to, text: message.text, status: message.status, statusAt: message.created_at };
    contact(data, message.to);
    save(data);
  },
  setStatus({ messageId, status, failureReason, at }) {
    const data = load();
    const message = (data.messages[messageId] ??= {});
    // Events can arrive out of order: keep the latest by when it happened
    if (message.statusAt && message.statusAt > at) return;
    Object.assign(message, { status, statusAt: at, failureReason });
    save(data);
  },
  addReply({ messageId, from, text, attachments, at }) {
    const data = load();
    contact(data, from).replies.push({ messageId, text, files: attachments.length, at });
    save(data);
  },
  setOptedOut(address) {
    const data = load();
    contact(data, address).optedOut = true;
    save(data);
  },
  isOptedOut: (address) => load().contacts[normalizeAddress(address)]?.optedOut ?? false,
};
