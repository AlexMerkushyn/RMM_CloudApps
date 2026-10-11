import { differenceInDays, format, formatDistanceToNow } from 'date-fns';
import { he } from 'date-fns/locale';
import type { Health, Severity } from '../../types/domain';

/** Labels, colours and formatters of the domain monitoring pages (components: domainUi.tsx). */

export const SSL_STATUS_HE: Record<string, string> = {
    valid: 'תקינה',
    expired: 'פג תוקף',
    hostname_mismatch: 'לא תואמת לשם',
    self_signed: 'חתומה עצמית',
    incomplete_chain: 'שרשרת חסרה',
    untrusted: 'לא מאושרת',
    not_yet_valid: 'עדיין לא בתוקף',
    old_protocol: 'TLS ישן',
    no_tls: 'אין HTTPS',
    unreachable: 'לא זמין',
    none: 'אין אתר',
};

export const HEALTH_HE: Record<Health, string> = { ok: 'תקין', warn: 'אזהרות', fail: 'בעיות' };
export const SEVERITY_HE: Record<Severity, string> = { ok: 'תקין', info: 'מידע', warn: 'אזהרה', fail: 'בעיה' };
export const SEVERITY_COLOR: Record<Severity, 'success' | 'info' | 'warning' | 'error'> = {
    ok: 'success', info: 'info', warn: 'warning', fail: 'error',
};

export const SOURCE_HE: Record<string, string> = {
    apex: 'שם ראשי', common: 'www', dns: 'DNS', wordlist: 'מילון', 'crt.sh': 'crt.sh', certspotter: 'Cert Spotter',
    hackertarget: 'HackerTarget', axfr: 'AXFR', cloudflare: 'Cloudflare', securitytrails: 'SecurityTrails',
    virustotal: 'VirusTotal', otx: 'OTX',
};

export const SOURCE_STATUS_HE: Record<string, string> = {
    ok: 'פעיל', error: 'שגיאה', disabled: 'כבוי', skipped: 'דולג', not_configured: 'לא מוגדר', not_found: 'האזור לא נמצא', no_access: 'אין הרשאה לאזור', blocked: 'פורט 25 חסום בשרת',
};

export const CHANGE_CATEGORY_HE: Record<string, string> = {
    ns: 'שרתי שמות', mx: 'MX', dns: 'רשומת DNS', hosts: 'שם באזור', registration: 'רישום', ssl: 'תעודה',
    ssl_status: 'סטטוס תעודה', blacklist: 'רשימה שחורה',
};
export const CHANGE_KIND_HE: Record<string, string> = { added: 'נוסף', removed: 'הוסר', changed: 'השתנה' };

export const NOTIFY_TYPE_HE: Record<string, string> = {
    domain_expiry: 'תפוגת רישום הדומיין',
    ssl_expiry: 'תפוגת תעודת SSL',
    ssl_invalid: 'תעודת SSL הפכה ללא תקינה',
    ns_change: 'שינוי בשרתי השמות',
    mx_change: 'שינוי בשרתי הדואר (MX)',
    registration_change: 'שינוי ברישום (רשם, בעלים, סטטוס, תפוגה)',
    blacklist: 'כניסה לרשימה שחורה',
    dns_change: 'כל שינוי ברשומות DNS',
    new_host: 'שם חדש שהתגלה באזור',
};

export const NOTIFICATION_KIND_HE: Record<string, string> = {
    ssl_expiry: 'תפוגת SSL', domain_expiry: 'תפוגת דומיין', manual: 'ידני', ssl_invalid: 'תעודה לא תקינה',
    changes: 'שינויים',
};

export const fmtDate = (v?: string | null) => (v ? format(new Date(v), 'dd/MM/yyyy') : '—');
export const fmtDateTime = (v?: string | null) => (v ? format(new Date(v), 'dd/MM/yyyy HH:mm') : '—');
export const fmtAgo = (v?: string | null) => (v ? formatDistanceToNow(new Date(v), { addSuffix: true, locale: he }) : '—');
export const daysLeft = (v?: string | null) => (v ? differenceInDays(new Date(v), new Date()) : null);

export const expiryColor = (days: number | null): 'default' | 'error' | 'warning' | 'success' => {
    if (days === null) return 'default';
    if (days < 14) return 'error';
    if (days < 45) return 'warning';
    return 'success';
};

export const downloadCsv = (filename: string, rows: (string | number | null | undefined)[][]) => {
    const esc = (v: string | number | null | undefined) => {
        const s = v === null || v === undefined ? '' : String(v);
        return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const blob = new Blob(['﻿' + rows.map(r => r.map(esc).join(',')).join('\n')], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
};
