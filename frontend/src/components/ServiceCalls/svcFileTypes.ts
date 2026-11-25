/** What each kind of service-call file accepts — the same lists as backend services/service_calls/files.FOR_KIND (stage 5b-1). */
export const INTERNAL_ACCEPT = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.docx,.xlsx,.doc,.xls,.msg,.zip,.txt,.log,.csv,.eml';
export const QUOTE_OK_ACCEPT = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.eml,.msg,.docx';
export const AGREEMENT_ACCEPT = '.pdf,.png,.jpg,.jpeg,.docx,.doc';
/** «תעודת משלוח חתומה» of a visit (owner 2026-11-24) — a scan or a phone photo */
export const DELIVERY_ACCEPT = '.pdf,.png,.jpg,.jpeg,.gif,.webp';
/** a file attached to a reply to the customer (owner 2026-11-25) — goes to the ticket's attachments in Priority; ≤ 10MB, ≤ 5 files */
export const REPLY_ACCEPT = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.docx,.xlsx,.doc,.xls,.zip,.txt,.csv,.log,.eml,.msg';
export const REPLY_MAX_FILES = 5;
export const REPLY_MAX_MB = 10;
