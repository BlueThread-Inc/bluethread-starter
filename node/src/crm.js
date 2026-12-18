// Your CRM: the four things BlueThread needs from it. Replace each body with calls to your own system.
// These use the stand-in CRM (crm.demo.js) so the starter runs as it is.

import { demoCrm } from './crm.demo.js';

export const crm = {
  // A message you sent changed status: sent, delivered, read or failed
  // - at: when it happened; events can arrive out of order, so ignore one older than what you have
  async onStatus({ messageId, status, failureReason, at }) {
    demoCrm.setStatus({ messageId, status, failureReason, at });
  },

  // A contact wrote to you: log it on the contact, notify whoever owns the conversation
  // - attachments[].url works for up to an hour: download the files now (getAttachment gives a new link later)
  async onReply({ messageId, from, line, text, attachments, at }) {
    demoCrm.addReply({ messageId, from, text, attachments, at });
  },

  // A contact opted out (texted STOP): never send to them again
  async onOptOut({ address, line, at }) {
    demoCrm.setOptedOut(address);
  },

  // Checked before every send. BlueThread refuses a send to an opted-out contact too (409 recipient_opted_out).
  async isOptedOut(address) {
    return demoCrm.isOptedOut(address);
  },

  // Not one of the four: the stand-in keeps what you sent, so statuses have something to update
  async onSent(message) {
    demoCrm.recordSent(message);
  },
};
