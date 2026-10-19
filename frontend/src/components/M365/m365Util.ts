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
    security_defaults: 'Security defaults', conditional_access: 'גישה מותנית', reports: 'דוחות שימוש', home: 'דף הבית', employees: 'עובדים',
    secure_score: 'Secure Score', secure_score_actions: 'פעולות לשיפור Secure Score', risky_users: 'משתמשים בסיכון', risk_detections: 'זיהויי סיכון',
    sign_ins: 'יומן כניסות', audit: 'יומן ביקורת', defender: 'התראות Defender', mail_rules: 'כללי דואר', app_consents: 'הסכמות לאפליקציות',
    service_health: 'תקינות שירותי Microsoft', devices: 'מכשירים (Intune)',
};
/** severities of findings / events — always shown with their label */
export const SEV: Record<string, { label: string; color: 'error' | 'warning' | 'info' | 'default' | 'secondary'; dot: string }> = {
    critical: { label: 'קריטי', color: 'error', dot: '#b71c1c' }, high: { label: 'גבוה', color: 'error', dot: '#d03b3b' },
    medium: { label: 'בינוני', color: 'warning', dot: '#ef8a00' }, low: { label: 'נמוך', color: 'info', dot: '#5c7c99' },
    info: { label: 'מידע', color: 'default', dot: '#9e9e9e' },
};
export const CATEGORY: Record<string, string> = { security: 'אבטחה', licenses: 'רישיונות', usage: 'שימוש', devices: 'מכשירים', sync: 'חיבור' };
/** what each capability needs, for the «why is this empty» notes */
export const NEEDS: Record<string, string> = {
    secure_score: 'הרשאה SecurityEvents.Read.All', risky_users: 'הרשאה IdentityRiskyUser.Read.All (פרטים מלאים: Entra ID P2)',
    risk_detections: 'הרשאה IdentityRiskEvent.Read.All ו-Entra ID P2', sign_ins: 'הרשאה AuditLog.Read.All ו-Entra ID P1 (כלול ב-Business Premium)',
    audit: 'הרשאה AuditLog.Read.All', defender: 'הרשאה SecurityAlert.Read.All ו-Microsoft Defender (Business Premium / Defender for Office)',
    mail_rules: 'הרשאה MailboxSettings.Read', app_consents: 'הרשאה Directory.Read.All', service_health: 'הרשאה ServiceHealth.Read.All',
    devices: 'הרשאה DeviceManagementManagedDevices.Read.All ו-Intune', ca: 'Entra ID P1 והרשאה Policy.Read.All',
};
export const COUNTRY: Record<string, string> = {
    IL: 'ישראל', US: 'ארה״ב', GB: 'בריטניה', DE: 'גרמניה', FR: 'צרפת', NL: 'הולנד', RU: 'רוסיה', UA: 'אוקראינה', CN: 'סין', IN: 'הודו',
    NG: 'ניגריה', BR: 'ברזיל', TR: 'טורקיה', IT: 'איטליה', ES: 'ספרד', CY: 'קפריסין', GR: 'יוון', RO: 'רומניה', PL: 'פולין', IE: 'אירלנד',
    CA: 'קנדה', AE: 'איחוד האמירויות', SG: 'סינגפור', HK: 'הונג קונג', VN: 'וייטנאם', ID: 'אינדונזיה', '??': 'לא ידוע',
};
export const countryName = (c?: string | null) => (c ? `${COUNTRY[c.toUpperCase()] || c.toUpperCase()}` : '—');
export const flag = (c?: string | null) => (c && /^[A-Za-z]{2}$/.test(c) ? String.fromCodePoint(...c.toUpperCase().split('').map(ch => 0x1f1e6 + ch.charCodeAt(0) - 65)) : '🌐');
export const ACTION: Record<string, { label: string; color: 'success' | 'info' | 'error' | 'default' | 'warning' }> = {
    create: { label: 'חדש ב-Priority', color: 'success' }, update: { label: 'עדכון', color: 'info' },
    deactivate: { label: 'סימון כלא פעיל', color: 'error' }, unchanged: { label: 'מעודכן', color: 'default' }, none: { label: '—', color: 'default' },
    add_local: { label: 'הוספה ל«עובדים»', color: 'success' }, in_employees: { label: 'ב«עובדים»', color: 'default' },
    skipped: { label: 'ממתין להחלטה', color: 'warning' },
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

/** the health / Secure Score color: green ≥ 90, olive ≥ 75, amber ≥ 55, red below — always with the number */
export const scoreColor = (s: number) => (s >= 90 ? '#0ca30c' : s >= 75 ? '#5b9e2d' : s >= 55 ? '#ef8a00' : '#d03b3b');
