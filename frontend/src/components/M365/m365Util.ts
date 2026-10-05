/** Labels and formatting of the Microsoft 365 screens (no components — see m365Common.tsx). */
export { ago, bytes, dt } from '../Acronis/acrUtil';

export const MFA: Record<string, { label: string; color: 'success' | 'warning' | 'error' | 'default'; hint: string }> = {
    protected: { label: '2FA פעיל', color: 'success', hint: 'רשום לאימות דו-שלבי והוא נאכף (Security defaults / גישה מותנית / MFA אישי)' },
    registered: { label: 'רשום — לא נאכף', color: 'warning', hint: 'יש שיטת אימות רשומה, אבל אין מדיניות שמחייבת אותה בכניסה' },
    missing: { label: 'ללא 2FA', color: 'error', hint: 'לא נרשמה אף שיטת אימות דו-שלבי' },
    unknown: { label: 'לא ידוע', color: 'default', hint: 'אין הרשאה או רישוי לקריאת נתוני 2FA בטננט הזה' },
};
export const KIND: Record<string, { label: string; color: 'primary' | 'default' | 'info' | 'secondary' }> = {
    person: { label: 'משתמש', color: 'primary' }, unlicensed: { label: 'ללא רישיון', color: 'default' },
    shared: { label: 'תיבה משותפת', color: 'info' }, room: { label: 'חדר / ציוד', color: 'info' }, guest: { label: 'אורח', color: 'secondary' },
};
export const TENANT_STATUS: Record<string, { label: string; color: 'success' | 'warning' | 'error' | 'default' }> = {
    ok: { label: 'מחובר', color: 'success' }, pending: { label: 'ממתין לאישור', color: 'warning' },
    error: { label: 'שגיאה', color: 'error' }, revoked: { label: 'האישור בוטל', color: 'error' },
};
export const MODE: Record<string, string> = { multi: 'אפליקציית הפורטל', own: 'אפליקציה של הלקוח', demo: 'הדגמה' };
export const METHOD: Record<string, string> = {
    authenticator: 'Authenticator', phone: 'SMS / שיחה', fido2: 'מפתח FIDO2', hello: 'Windows Hello', otp: 'קוד חד-פעמי',
    passkey: 'Passkey', email: 'דוא"ל', tap: 'קוד זמני',
};
export const PART: Record<string, string> = {
    organization: 'פרטי הארגון', licenses: 'רישיונות', subscriptions: 'מנויים ומועדי חידוש', managers: 'מנהלים ישירים',
    sign_in: 'כניסה אחרונה', mfa_report: 'דוח רישום 2FA', mfa_methods: 'שיטות 2FA', per_user_mfa: 'MFA אישי', admins: 'תפקידי ניהול',
    security_defaults: 'Security defaults', conditional_access: 'גישה מותנית', reports: 'דוחות שימוש',
};
export const ACTION: Record<string, { label: string; color: 'success' | 'info' | 'error' | 'default' | 'warning' }> = {
    create: { label: 'חדש ב-Priority', color: 'success' }, update: { label: 'עדכון', color: 'info' },
    deactivate: { label: 'סימון כלא פעיל', color: 'error' }, unchanged: { label: 'מעודכן', color: 'default' }, none: { label: '—', color: 'default' },
};
export const MATCH: Record<string, string> = { key: 'קישור קודם', email: 'דוא"ל', phone: 'טלפון', name: 'שם' };

export const days = (v?: string | null) => (v ? Math.ceil((new Date(v).getTime() - Date.now()) / 86400000) : null);
export const date = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
export const pct = (a?: number | null, b?: number | null) => (a != null && b ? Math.round((100 * a) / b) : null);
/** the color of a renewal date: past / ≤14 days red, ≤45 amber */
export const dueColor = (d: number | null, status?: string): 'error' | 'warning' | 'default' =>
    (status && status !== 'Enabled') || (d !== null && d <= 14) ? 'error' : d !== null && d <= 45 ? 'warning' : 'default';

/** status colors (good / warning / critical; validated set of the Acronis charts) — always shown with a label */
export const COLORS = { good: '#0ca30c', warn: '#fab219', bad: '#d03b3b', none: '#c9c8c3' };
