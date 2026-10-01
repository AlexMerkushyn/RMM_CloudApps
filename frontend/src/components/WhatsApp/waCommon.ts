/** Shared helpers of the WhatsApp module UI. */
import type { WaStatus } from '../../types/whatsapp';

export const STATUS_COLOR: Record<WaStatus, 'default' | 'primary' | 'secondary' | 'success' | 'warning' | 'error' | 'info'> = {
    choosing: 'info', collecting: 'info', submitting: 'primary', done: 'success', cancelled: 'default', review: 'warning',
    rejected_unknown: 'default', rejected_limit: 'secondary', expired: 'default', error: 'error', resolved: 'success',
};

export const PROVIDER_LABEL: Record<string, string> = { meta: 'Meta Cloud API', green: 'Green-API', simulator: 'סימולטור' };

export const fmtTime = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'medium' }) : '—');
export const fmtClock = (v?: string | null) => (v ? new Date(v).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '');
export const fmtAgo = (unix?: string) => {
    if (!unix) return 'אף פעם';
    const s = Math.max(0, Math.round(Date.now() / 1000 - Number(unix)));
    if (s < 60) return `לפני ${s} שנ׳`;
    if (s < 3600) return `לפני ${Math.round(s / 60)} דק׳`;
    if (s < 86400) return `לפני ${Math.round(s / 3600)} שע׳`;
    return `לפני ${Math.round(s / 86400)} ימים`;
};
export const displayPhone = (p?: string | null) => {
    if (!p) return '';
    const d = p.replace(/^sim/, '');
    return d.startsWith('972') ? `0${d.slice(3)}` : d;
};

/** event kind → Hebrew label for the timeline */
export const KIND_LABEL: Record<string, string> = {
    start: 'פנייה חדשה', status: 'שינוי סטטוס', contact_lookup: 'זיהוי ב-Priority', open_tickets: 'בדיקת קריאות פתוחות',
    choice: 'בחירת חברה', 'command:finish': 'פקודת סיום', 'command:cancel': 'פקודת ביטול', file_stored: 'קובץ נשמר',
    file_rejected: 'קובץ נדחה', file_download: 'הורדת קובץ', ticket_create: 'פתיחת קריאה', ticket_lookup: 'חיפוש קריאה קיימת',
    ticket_found: 'קריאה נמצאה', attachment: 'צירוף קובץ', credentials: 'פרטי כניסה', retry: 'ניסיון חוזר',
    retry_requested: 'ניסיון חוזר התבקש', internal: 'תקלה פנימית', delivery: 'מסירה', manual: 'הודעה ידנית', test_send: 'הודעת בדיקה',
};
export const kindLabel = (kind: string, messageLabels: Record<string, string> = {}) => {
    if (kind.startsWith('message:')) return messageLabels[kind.slice(8)] || kind.slice(8);
    if (kind.startsWith('skip:')) return `לא נשלח: ${messageLabels[kind.slice(5)] || kind.slice(5)}`;
    return KIND_LABEL[kind] || kind;
};
export const DELIVERY_MARK: Record<string, string> = { sent: '✓', delivered: '✓✓', read: '✓✓ נקרא', failed: '✗ לא נמסר' };
