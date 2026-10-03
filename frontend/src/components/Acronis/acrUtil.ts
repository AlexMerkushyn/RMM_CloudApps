/** Formatting and labels of the Acronis UI (no components — see acrCommon.tsx). */

export const STATUS: Record<string, { label: string; color: 'success' | 'warning' | 'error' | 'default' | 'info' }> = {
    idle: { label: 'תקין', color: 'success' }, ok: { label: 'תקין', color: 'success' }, running: { label: 'רץ כעת', color: 'info' },
    scheduled: { label: 'מתוזמן', color: 'info' }, warning: { label: 'אזהרה', color: 'warning' }, error: { label: 'שגיאה', color: 'error' },
    critical: { label: 'קריטי', color: 'error' }, no_policies_applied: { label: 'ללא תוכנית', color: 'default' },
    not_protected: { label: 'לא מוגן', color: 'default' }, interaction_required: { label: 'נדרשת התערבות', color: 'warning' },
};
export const SEVERITY: Record<string, { label: string; color: 'error' | 'warning' | 'info' | 'default' }> = {
    critical: { label: 'קריטי', color: 'error' }, error: { label: 'שגיאה', color: 'error' }, warning: { label: 'אזהרה', color: 'warning' },
    information: { label: 'מידע', color: 'info' }, info: { label: 'מידע', color: 'info' },
};
export const KIND_LABEL: Record<string, string> = { machine: 'מחשב/שרת', vm: 'מכונה וירטואלית', mssql: 'SQL', other: 'אחר' };

export const bytes = (v?: number | null) => {
    if (v === null || v === undefined) return '—';
    const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    let n = v, i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return `${n >= 100 || i === 0 ? Math.round(n) : n.toFixed(1)} ${units[i]}`;
};
export const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
export const ago = (v?: string | null) => {
    if (!v) return 'אף פעם';
    const s = (Date.now() - new Date(v).getTime()) / 1000;
    if (s < 0) return `בעוד ${Math.round(-s / 3600)} שע׳`;
    if (s < 3600) return `לפני ${Math.max(1, Math.round(s / 60))} דק׳`;
    if (s < 86400) return `לפני ${Math.round(s / 3600)} שע׳`;
    return `לפני ${Math.round(s / 86400)} ימים`;
};
export const daysSince = (v?: string | null) => (v ? Math.floor((Date.now() - new Date(v).getTime()) / 86400000) : null);

const RECENT = 'acr-recent-customers';
export const rememberCustomer = (uid: string) => {
    try {
        const list = JSON.parse(localStorage.getItem(RECENT) || '[]') as string[];
        localStorage.setItem(RECENT, JSON.stringify([uid, ...list.filter(x => x !== uid)].slice(0, 8)));
    } catch { /* private mode */ }
};
export const recentCustomers = (): string[] => { try { return JSON.parse(localStorage.getItem(RECENT) || '[]'); } catch { return []; } };
