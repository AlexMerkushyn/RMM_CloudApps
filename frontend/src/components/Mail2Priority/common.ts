/** Shared helpers of the Mail2Priority pages (ported from the original static/js/common.js). */

/** Server time (UTC without zone, or ISO with zone) → local string with seconds. */
export function formatDateTime(value?: string | null): string {
    if (!value) return '';
    const iso = /[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z';
    return new Date(iso).toLocaleString('he-IL', {
        day: '2-digit', month: '2-digit', year: 'numeric',
        hour: '2-digit', minute: '2-digit', second: '2-digit',
    });
}

/** Error text of an API call; a 422 list of validation errors is joined like in the original panel. */
export function m2pError(err: unknown, fallback = 'שגיאה'): string {
    const resp = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
    const detail = resp?.data?.detail;
    if (Array.isArray(detail)) {
        return detail.map(d => String((d as { msg?: string })?.msg || '').replace(/^Value error,\s*/, '')).join('; ');
    }
    if (typeof detail === 'string' && detail) return detail;
    if (resp?.status) return `HTTP ${resp.status}`;
    return (err as Error)?.message || fallback;
}

export type BadgeTone = 'ok' | 'warn' | 'err' | 'muted' | 'info';

export const TONE_COLOR: Record<BadgeTone, 'success' | 'warning' | 'error' | 'default' | 'info'> = {
    ok: 'success', warn: 'warning', err: 'error', muted: 'default', info: 'info',
};
