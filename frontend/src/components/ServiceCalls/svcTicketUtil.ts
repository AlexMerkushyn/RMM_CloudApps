import type { SvcTicketCard } from '../../types/serviceCalls';
/** Shared helpers of the ticket views (queue, side summary, ticket page) — «קריאות שירות». */
export const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
export const ago = (v?: string | null) => {
    if (!v) return 'אף פעם';
    const m = Math.round((Date.now() - new Date(v).getTime()) / 60000);
    return m < 1 ? 'עכשיו' : m < 60 ? `לפני ${m} דק׳` : m < 1440 ? `לפני ${Math.round(m / 60)} שע׳` : `לפני ${Math.round(m / 1440)} ימים`;
};
export const STATE_ORDER = ['unassigned', 'assigned', 'in_progress', 'waiting', 'onsite', 'quote', 'lab', 'closed', 'final', 'cancelled'];
export const STATE_COLOR: Record<string, 'default' | 'warning' | 'info' | 'success' | 'secondary' | 'primary'> = {
    unassigned: 'warning', assigned: 'info', in_progress: 'primary', waiting: 'default', onsite: 'secondary', quote: 'secondary', lab: 'secondary',
    closed: 'success', final: 'success', cancelled: 'default',
};
export const MOVE_LABEL: Record<string, string> = { in_progress: 'תחילת טיפול', waiting: 'המתנה…', closed: 'נסגרה…' };
export const OUT_COLOR: Record<string, 'default' | 'warning' | 'success' | 'error'> = { pending: 'warning', sent: 'success', failed: 'error', conflict: 'error', cancelled: 'default' };
export const payloadText = (p: Record<string, string>) => [
    p.CALLTYPECODE && `סוג קריאה ← ${p.CALLTYPECODE}`,
    p.CALLSTATUSCODE && `סטטוס ← ${p.CALLSTATUSCODE}`,          // a write queued before 2026-11-23 (cancelled, kept in the history)
    p.TECHNICIANLOGIN && `טכנאי ← ${p.TECHNICIANLOGIN}`,
    p.file_id && `קובץ ← ${p.des || ''}`,                       // a file of a reply → the ticket's attachments (owner 2026-11-25)
    p.TEXT && 'תשובה ללקוח',
].filter(Boolean).join(' · ');
export const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

/** the special routes (SvcRoutes.tsx) */
export type RouteKind = 'onsite' | 'quote' | 'lab';
const ROUTES_FROM = ['unassigned', 'assigned', 'in_progress', 'waiting', 'onsite', 'quote', 'lab'];
/** the routes a ticket can enter from its card now (owner 2026-11-24, «Service Calls v3»: they are items of «עוד») */
export const routeKinds = (t: Pick<SvcTicketCard, 'can_route' | 'prio_active' | 'state'>): RouteKind[] => (!t.can_route || !t.prio_active || !ROUTES_FROM.includes(t.state) ? []
    : (['onsite', 'lab', 'quote'] as RouteKind[]).filter(k => k !== t.state));
/** the items of «עוד» that open the route forms */
export const ROUTE_ITEM: Record<RouteKind, string> = { onsite: 'הגעה ללקוח…', lab: 'מעבדה…', quote: 'הצעת מחיר…' };
