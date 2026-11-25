/**
 * The data and helpers of the boards page «יציאות, מעבדה והצעות» (owner 2026-11-24, the «Service Calls Boards» handoff,
 * design_handoff_service_calls/README.md §12). The page loads every board it may see at once — the segmented control shows a count
 * next to each — and the shared side panel reads its record from the same data. The same API as before.
 */
import { useCallback, useEffect, useState } from 'react';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

export type BoardTab = 'field' | 'my' | 'lab' | 'quotes';
export type FieldData = Awaited<ReturnType<typeof api.svcField>>;
export type MyData = Awaited<ReturnType<typeof api.svcMyField>>;
export type LabData = Awaited<ReturnType<typeof api.svcLabBoard>>;
export type QuotesData = Awaited<ReturnType<typeof api.svcQuotes>>;
/** the record of the boards' side panel (`?r=visit:12`) */
export type RouteSel = { kind: 'visit' | 'lab' | 'quote'; id: number };

/** owner 2026-11-25: «התקבל» → «הכנה / תיקון» (the work) → optionally «ממתין לחלקים / ספק» or «מעבדה חיצונית» → «מוכן להחזרה» */
export const LAB_COLS = ['received', 'diagnosis', 'waiting_parts', 'external', 'ready'];
export const LAB_OPTIONAL = ['waiting_parts', 'external'];
export const LAB_DOT: Record<string, string> = { received: '#90A4AE', diagnosis: '#0277BD', waiting_parts: '#FFB300', external: '#7E57C2', ready: '#00C853' };
export const QUOTE_COLS = ['prepare', 'sent', 'expired'];
export const PATH_LABEL: Record<string, string> = { quote: 'הצעת מחיר', lab: 'מעבדה', onsite: 'יציאה' };
/** the colours of the boards page (the handoff's values) */
export const BOARD = {
    segBg: '#EEF2F7', colBg: '#F1F4F8', pillBg: '#F1F4F8', ink: '#1A2332', sub: '#546E7A', navy: '#1E3A5F',
    selBg: '#E1F5FE', selBorder: '#4FC3F7', lateBorder: '#EF9A9A', current: '#00A8E8',
} as const;

const AV = ['#00897B', '#1E88E5', '#1E3A5F', '#7E57C2', '#F4511E', '#6D4C41', '#00ACC1'];

export const todayIso = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' });
export const daysSince = (v?: string | null) => (v ? Math.max(0, Math.floor((Date.now() - new Date(v).getTime()) / 86400000)) : 0);
/** «~1:30 ש׳» */
export const hours = (min: number) => (min ? `~${Math.floor(min / 60)}:${String(min % 60).padStart(2, '0')} ש׳` : '');
/** «24.11» */
export const dm = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL', { day: '2-digit', month: '2-digit' }) : '');
export const hhmm = (v?: string | null) => (v ? new Date(v).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '');
export const avatarBg = (name: string) => AV[[...(name || '?')].reduce((a, c) => a + c.charCodeAt(0), 0) % AV.length];
export const initial = (name: string) => (name || '?').trim().slice(0, 1).toUpperCase();
export const matches = (q: string, ...parts: (string | null | undefined)[]) => !q.trim() || parts.filter(Boolean).join(' ').toLowerCase().includes(q.trim().toLowerCase());
/** where the ticket came from to this board — the route before the last one of its way («quote» → «הצעת מחיר») */
export const cameFrom = (path?: string[]) => (path && path.length > 1 ? PATH_LABEL[path[path.length - 2]] || '' : '');
export const days = (n: number) => (n === 1 ? 'יום' : `${n} ימים`);

export const parseSel = (r: string | null): RouteSel | null => {
    const m = /^(visit|lab|quote):(\d+)$/.exec(r || '');
    return m ? { kind: m[1] as RouteSel['kind'], id: Number(m[2]) } : null;
};

/** every board this person may see, loaded together (the counts) and again after each change */
export function useBoards(may: Record<BoardTab, boolean>, day: string, myDay = '') {
    const { enqueueSnackbar } = useSnackbar();
    const [field, setField] = useState<FieldData | null>(null);
    const [my, setMy] = useState<MyData | null>(null);
    const [lab, setLab] = useState<LabData | null>(null);
    const [quotes, setQuotes] = useState<QuotesData | null>(null);
    const fail = useCallback((e: unknown) => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }), [enqueueSnackbar]);
    const { field: mf, lab: ml, quotes: mq } = may;
    const reload = useCallback(() => Promise.all([
        mf ? api.svcField(day || undefined).then(setField).catch(fail) : null,
        api.svcMyField(myDay || undefined).then(setMy).catch(fail),      // «היציאה שלי» of the chosen day (owner 2026-11-25)
        ml ? api.svcLabBoard().then(setLab).catch(fail) : null,
        mq ? api.svcQuotes().then(setQuotes).catch(fail) : null,
    ]).then(() => undefined), [mf, ml, mq, day, myDay, fail]);
    useEffect(() => { reload(); }, [reload]);
    return { field, my, lab, quotes, reload };
}
