/**
 * «קריאות שירות» — the queue of the Priority tickets (docs/service_calls/CONCEPT.md §9; stage 1B: «קח אליי», the moves and
 * the writes to Priority in the card).
 * The tickets are read from Priority by Celery (routers/service_calls.py, services/service_calls/sync.py); this page
 * only reads our copy. Click a row → the ticket's side panel (?t=<DOCNO> opens it directly), docked on the right from 1200px.
 * Owner 2026-11-24 («Service Calls v3», design_handoff_service_calls/README.md §1, §8, §10, §11): hover hints only where they explain
 * something (VIP, «הלקוח השיב» — an envelope since 2026-11-25, its own column «הודעה» since 2026-12-04: an open ticket with a new customer
 * message is first whatever the sort and its row is lit — `newMessage`, the server's `_new_message_first`; SLA, the state); beside the open panel the table is compact (no contact / opened columns, the state chip
 * alone, SLA as a dot + the time left); a link may carry the filters (?state= / sla= / tag= / replied=1 / vip=1 / no_tech=1 / mine=1 / q=) — the dashboard's tiles use them — and the ones from «+ מסננים» show as removable chips; the 30-second
 * reload never puts new rows in silently: «N קריאות חדשות נכנסו · הצגה».
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Badge, Box, Button, Checkbox, Chip, CircularProgress, Drawer, IconButton, useMediaQuery, useTheme, InputAdornment, ListItemIcon, ListItemText, Menu, MenuItem, Paper, Tab, Tabs, TextField,
    ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef, type GridPaginationModel, type GridRowSelectionModel, type GridSortModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Add as AddIcon, MailOutline as MailIcon, Refresh as RefreshIcon, Search as SearchIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcTicketList, SvcTicketRow } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { BulkBar, ViewsMenu } from '../components/ServiceCalls/SvcQueueTools';
import { NO_OWNER, OwnersFilter } from '../components/ServiceCalls/SvcOwnerFilter';
import { SlaChip } from '../components/ServiceCalls/SvcSla';
import { UrgencyChip } from '../components/ServiceCalls/SvcUrgency';
import { CallTicketsDialog } from '../components/ServiceCalls/SvcCalls';
import { TicketPeek } from '../components/ServiceCalls/SvcTicketPeek';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { StateChip, StateTip, WaitReturnedMark } from '../components/ServiceCalls/SvcStateChip';
import { STATE_ORDER, dt } from '../components/ServiceCalls/svcTicketUtil';
import { STATE_DOT, SVC, V3, cardSx } from '../components/ServiceCalls/svcStyle';
import type { SvcViewQuery } from '../types/serviceCalls';

const NO_SELECTION: GridRowSelectionModel = { type: 'include', ids: new Set() };
// owner 2026-11-22: the queue opens on «ממתינה להקצאה» (the most important list — its tab is first), «הכול» is the last tab
const DEFAULT_STATE = 'unassigned';
const REFRESH_MS = 20000;                   // the queue reads itself (only the portal's DB — no Priority call)

const day = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL', { day: '2-digit', month: '2-digit', year: '2-digit' }) : '—');
const time = (v?: string | null) => (v ? new Date(v).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '');

/** the filters a link may carry (owner 2026-11-24: the dashboard's tiles open a filtered queue) */
const ALWAYS_TABS = ['in_progress', 'waiting', 'onsite', 'quote', 'lab'];
const URL_KEYS = ['state', 'sla', 'tag', 'replied', 'vip', 'no_tech', 'mine', 'q', 'owners'];
const fromUrl = (p: URLSearchParams) => {
    const any = URL_KEYS.some(k => p.has(k));
    return {
        any, q: p.get('q') || '', sla: p.get('sla') || '', tag: p.get('tag') || '', replied: p.get('replied') === '1', vip: p.get('vip') === '1', noTech: p.get('no_tech') === '1', mine: p.get('mine') === '1',
        owners: (p.get('owners') || '').split(',').filter(Boolean),
        // a link with its own filter shows every state (those tickets are not only unassigned) unless it names one
        state: p.has('state') ? (p.get('state') || '') : any ? '' : DEFAULT_STATE,
    };
};

/** A quick filter chip of the queue (outlined when off, filled when on). */
const FilterChip: React.FC<{ label: string; on: boolean; onClick: () => void; color?: 'primary' | 'error'; testid?: string }> = ({ label, on, onClick, color = 'primary', testid }) => (
    <Chip label={label} onClick={onClick} color={on ? color : 'default'} variant={on ? 'filled' : 'outlined'} data-testid={testid}
        sx={{ height: 32, borderRadius: '8px', fontWeight: on ? 600 : 400, ...(on ? {} : { borderColor: '#CFD8DC' }) }} />
);
/** a filter that is on but not in the bar (it came from a link or «+ מסננים») — ✕ removes it */
const OnChip: React.FC<{ label: string; onDelete: () => void; testid?: string }> = ({ label, onDelete, testid }) => (
    <Chip label={label} onDelete={onDelete} data-testid={testid} sx={{ height: 32, borderRadius: '8px', bgcolor: V3.urlChip.bg, color: V3.urlChip.fg, fontWeight: 500, '& .MuiChip-deleteIcon': { color: V3.urlChip.fg, opacity: 0.7 } }} />
);

/** an open ticket with a new customer message (owner 2026-12-04) — the server puts it first (`_new_message_first`), the row is lit */
const newMessage = (r: SvcTicketRow) => r.replied && !['closed', 'final', 'cancelled'].includes(r.state);

const ServiceCallsPage: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [init] = useState(() => fromUrl(params));
    const [data, setData] = useState<SvcTicketList | null>(null);
    // owner 2026-11-26: the queue updates itself — new tickets go into the table without a reload. Only while the pointer is over the
    // grid they wait (rows must not jump under the cursor, owner 2026-11-24): the strip says how many, and they go in when it leaves.
    const [fresh, setFresh] = useState<SvcTicketList | null>(null);
    const [added, setAdded] = useState<Set<string>>(() => new Set());   // rows that came in by themselves — marked for a while
    const [loadedAt, setLoadedAt] = useState<Date | null>(null);
    const dataRef = useRef<SvcTicketList | null>(null);
    dataRef.current = data;
    const overGrid = useRef(false);
    const show = useCallback((r: SvcTicketList, was: SvcTicketList | null) => {
        const ids = was ? r.rows.filter(x => !was.rows.some(y => y.docno === x.docno)).map(x => x.docno) : [];
        setData(r); setFresh(null);
        setAdded(ids.length ? new Set(ids) : new Set());
    }, []);
    const [loading, setLoading] = useState(false);
    const [q, setQ] = useState(init.q);
    const [query, setQuery] = useState(init.q);
    const [state, setState] = useState<string>(init.state);
    const [active, setActive] = useState(true);
    const [vip, setVip] = useState(init.vip);
    const [noTech, setNoTech] = useState(init.noTech);
    const [mine, setMine] = useState(init.mine);
    const [replied, setReplied] = useState(init.replied);
    const [sla, setSla] = useState<string>(init.sla);
    const [tag, setTag] = useState<string>(init.tag);
    const [owners, setOwners] = useState<string[]>(init.owners);     // «מטפל» — one or several people (owner 2026-12-04)
    const [page, setPage] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
    // owner 2026-11-22: every column sorts — on the server (the list is paged); nothing chosen = VIP first, the newest first
    const [sort, setSort] = useState<GridSortModel>([]);
    const open = params.get('t');
    const theme = useTheme();
    const docked = useMediaQuery(theme.breakpoints.up('lg'));     // ≥1200px: the ticket beside the queue
    const compact = !!open && docked;                              // owner 2026-11-24: the table beside the panel needs no horizontal scroll
    // a link with filters (the dashboard, a label in the panel, «היום שלי»): apply them, then keep only the open ticket in the address
    useEffect(() => {
        const u = fromUrl(params);
        if (!u.any) return;
        setQ(u.q); setQuery(u.q); setState(u.state); setSla(u.sla); setTag(u.tag); setReplied(u.replied); setVip(u.vip); setNoTech(u.noTech); setMine(u.mine); setOwners(u.owners); setActive(true);
        const keep = new URLSearchParams();
        for (const k of ['t', 'call']) { const v = params.get(k); if (v) keep.set(k, v); }
        setParams(keep, { replace: true });
    }, [params, setParams]);
    const closePeek = useCallback(() => setParams({}), [setParams]);
    useEffect(() => {      // Esc closes the docked panel like it closed the drawer (not while a dialog / menu of it is open)
        if (!open || !docked) return;
        const h = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.MuiModal-root:not(.MuiModal-hidden)')) closePeek(); };
        window.addEventListener('keydown', h);
        return () => window.removeEventListener('keydown', h);
    }, [open, docked, closePeek]);
    const canSettings = checkPermission(user, 'service_calls.settings', 'read');
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const canUrgency = canWrite && checkPermission(user, 'service_calls.urgency', 'write');     // «קביעת דחיפות» (owner 2026-11-25)
    const [more, setMore] = useState<HTMLElement | null>(null);
    const [selection, setSelection] = useState<GridRowSelectionModel>(NO_SELECTION);
    const [isManager, setIsManager] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcDuty().then(d => { if (alive) setIsManager(d.is_manager); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    const current: SvcViewQuery = { q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip, mine, replied, no_technician: noTech, tag: tag || undefined, owners: owners.length ? owners : undefined };
    const applyView = (v: SvcViewQuery) => {
        setQ(v.q || ''); setQuery(v.q || ''); setState(v.state || ''); setSla(v.sla || ''); setActive(v.active ?? true);
        setVip(!!v.vip); setMine(!!v.mine); setReplied(!!v.replied); setNoTech(!!v.no_technician); setTag(v.tag || ''); setOwners(v.owners || []);
    };
    const selected = selection.type === 'include' ? Array.from(selection.ids).map(String)
        : (data?.rows || []).map(r => r.docno).filter(d => !selection.ids.has(d));

    useEffect(() => {
        const h = setTimeout(() => {
            const next = q.trim();
            // a search looks in every state: a number typed on the default tab would find nothing when the ticket is already taken
            if (next && !query && state === DEFAULT_STATE) setState('');
            setQuery(next);
        }, 350);
        return () => clearTimeout(h);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [q]);
    useEffect(() => { setPage(p => ({ ...p, page: 0 })); setSelection(NO_SELECTION); }, [query, state, sla, active, vip, noTech, mine, replied, tag, owners, sort]);
    const load = useCallback(async (quiet?: boolean) => {
        if (quiet !== true) setLoading(true);           // the 30-second round reads without the grid's loading overlay
        try {
            const r = await api.svcTickets({ q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip: vip || undefined, no_technician: noTech || undefined, mine: mine || undefined,
                replied: replied || undefined, tag: tag || undefined, owners: owners.length ? owners.join(',') : undefined,
                sort: sort[0]?.field, dir: sort[0]?.sort || undefined, page: page.page, page_size: page.pageSize });
            const was = dataRef.current;
            setLoadedAt(new Date());
            if (quiet !== true || !was) { setData(r); setFresh(null); setAdded(new Set()); }
            else if (overGrid.current && r.rows.some(x => !was.rows.some(y => y.docno === x.docno))) setFresh(r);
            else show(r, was);
        } catch (e) { if (quiet !== true) enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }); } finally { setLoading(false); }
    }, [query, state, sla, active, vip, noTech, mine, replied, tag, owners, sort, page, enqueueSnackbar, show]);
    // «מטפל» (owner 2026-12-04): somebody's tickets are never on «ממתינה להקצאה» — choosing a person shows every state
    const pickOwners = (v: string[]) => {
        setOwners(v);
        if (v.some(x => x !== NO_OWNER) && state === DEFAULT_STATE) setState('');
    };
    // owner 2026-11-22: «הקריאות שלי» on «ממתינה להקצאה» never matches (mine are taken) — it moves to «משויכת», and back when turned off
    const toggleMine = () => {
        const next = !mine;
        setMine(next);
        if (next && state === DEFAULT_STATE) setState('assigned');
        else if (!next && state === 'assigned') setState(DEFAULT_STATE);
    };
    useEffect(() => { load(); }, [load]);
    // the queue reads itself every 20 s (owner 2026-11-23 / 2026-11-26) — not while the browser tab is hidden, and at once when it is shown again
    useEffect(() => {
        const h = setInterval(() => { if (!document.hidden) load(true); }, REFRESH_MS);
        const v = () => { if (!document.hidden) load(true); };
        document.addEventListener('visibilitychange', v);
        return () => { clearInterval(h); document.removeEventListener('visibilitychange', v); };
    }, [load]);
    const leaveGrid = () => { overGrid.current = false; if (fresh) show(fresh, dataRef.current); };

    const take = useCallback(async (r: SvcTicketRow) => {
        try { await api.svcTake(r.docno, r.version); enqueueSnackbar('הקריאה אצלך', { variant: 'success' }); window.dispatchEvent(new Event('svc-timer')); load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); }
    }, [enqueueSnackbar, load]);

    const columns = useMemo<GridColDef<SvcTicketRow>[]>(() => [
        { field: 'flags', headerName: '', width: 26, minWidth: 26, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 0.5, height: '100%' }}>
                {p.row.vip && <Tooltip describeChild title="VIP — תמיד ראשונה בתור"><StarIcon sx={{ fontSize: 16, color: '#FFB300' }} aria-label="VIP" /></Tooltip>}
            </Box>) },
        // «הודעה» (owner 2026-12-04): the customer answered after the last thing a technician did — such an open ticket is on top and lit
        { field: 'message', headerName: compact ? '' : 'הודעה', width: compact ? 36 : 58, minWidth: 36, sortable: false, align: 'center', headerAlign: 'center', renderCell: p => (
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
                {p.row.replied && <Tooltip describeChild title={newMessage(p.row) ? 'הודעה חדשה מהלקוח — אחרי הפעולה האחרונה של טכנאי. הקריאה למעלה בתור עד שטכנאי עונה או עושה בה משהו' : 'הלקוח השיב אחרי הפעולה האחרונה של טכנאי'}>
                    <MailIcon data-testid="svc-row-replied" sx={{ fontSize: 18, color: 'error.main' }} aria-label="הלקוח השיב" /></Tooltip>}
            </Box>) },
        { field: 'urgency', headerName: 'דחיפות', width: compact ? 64 : 104, renderCell: p => (
            <Box sx={{ display: 'flex', alignItems: 'center', height: '100%' }}>
                <UrgencyChip docno={p.row.docno} u={p.row.urgency} can={canUrgency} onChanged={() => load(true)} compact={compact} />
            </Box>) },
        { field: 'docno', headerName: 'מספר', width: 118, renderCell: p => (
            <Typography component="span" sx={{ fontFamily: SVC.mono, fontSize: 12.5, color: 'primary.dark' }}><bdi dir="ltr">{p.row.docno}</bdi></Typography>) },
        { field: 'details', headerName: 'לקוח · נושא', flex: 2, minWidth: compact ? 200 : 260, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%', minWidth: 0, lineHeight: 1.35 }}>
                <Typography noWrap sx={{ fontSize: 14, fontWeight: 500 }}>{p.row.details || '—'}</Typography>
                <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                    {p.row.company || p.row.cust_des || p.row.custname}
                    {p.row.tags.length > 0 && <Box component="span" sx={{ color: V3.tag }}>{p.row.tags.map(x => ` · ${x}`).join('')}</Box>}
                </Typography>
            </Box>) },
        { field: 'contact_name', headerName: 'איש קשר', flex: 0.8, minWidth: 120,
            renderCell: p => <Typography noWrap sx={{ fontSize: 13, color: 'text.secondary', lineHeight: '56px' }}>{p.row.contact_name}</Typography> },
        { field: 'state', headerName: 'מצב', width: compact ? 112 : 150, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'flex-start', gap: 0.25, height: '100%' }}>
                <StateChip state={p.row.state} label={p.row.state_label} />
                {p.row.wait_returned ? <WaitReturnedMark mark={p.row.wait_returned} compact /> : p.row.prio_open
                    ? <Tooltip describeChild title={`נסגרה בפורטל, אבל ב-Priority היא עוד פתוחה («${p.row.prio_status || '—'}») — הסגירה לא הגיעה ל-Priority. בכרטיס: «שליחת הסגירה שוב ל-Priority»`}>
                        <Typography noWrap data-testid="svc-row-prio-open" sx={{ fontSize: 11.5, color: 'warning.dark', fontWeight: 600, maxWidth: '100%' }}>עוד פתוחה ב-Priority</Typography></Tooltip>
                    : !compact && <Typography noWrap sx={{ fontSize: 11.5, color: SVC.hint, maxWidth: '100%' }}>Priority: {p.row.prio_status || '—'}</Typography>}
            </Box>) },
        { field: 'owner', headerName: 'מטפל', width: compact ? 128 : 150, renderCell: p => (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, height: '100%', minWidth: 0 }}>
                {p.row.owner ? <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
                    <Box sx={{ width: 24, height: 24, borderRadius: '50%', bgcolor: SVC.sky, color: 'primary.dark', fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{p.row.owner.trim().charAt(0)}</Box>
                    <Typography noWrap sx={{ fontSize: 13 }}>{p.row.owner}</Typography>
                    {!!p.row.helpers?.length && <Tooltip title={`טכנאים נוספים: ${p.row.helpers.map((x: { name: string }) => x.name).join(', ')}`}>
                        <Typography component="span" sx={{ fontSize: 12, color: SVC.hint, flexShrink: 0 }} data-testid="svc-row-helpers">+{p.row.helpers.length}</Typography></Tooltip>}
                </Box> : canWrite && p.row.prio_active && !['closed', 'final', 'cancelled'].includes(p.row.state)
                    ? <Button size="small" variant="outlined" onClick={e => { e.stopPropagation(); take(p.row); }} data-testid="svc-row-take"
                        sx={{ borderStyle: 'dashed', borderRadius: '12px', height: 26, minWidth: 0, px: 1.25, fontSize: 12.5, '&:hover': { borderStyle: 'dashed', bgcolor: SVC.sky } }}>קח אליי</Button>
                    : <Typography sx={{ fontSize: 13, color: SVC.hint }}>—</Typography>}
            </Box>) },
        { field: 'sla', headerName: 'SLA', width: compact ? 66 : 120, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 0.25, height: '100%' }}>
                <SlaChip sla={p.row.sla} compact={compact} />
                {p.row.due_at && !compact && <Typography sx={{ fontSize: 11.5, color: SVC.hint }}>יעד {dt(p.row.due_at)}</Typography>}
            </Box>) },
        { field: 'started_at', headerName: 'נפתחה', width: 96, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%', lineHeight: 1.3 }}>
                <Typography sx={{ fontSize: 13 }}>{day(p.row.started_at)}</Typography>
                <Typography sx={{ fontSize: 11.5, color: SVC.hint }}>{time(p.row.started_at)}</Typography>
            </Box>) },
        // «סגורות» only (owner 2026-12-05): when it was closed and who closed it — none = closed in Priority
        { field: 'closed_at', headerName: 'נסגרה', width: 96, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%', lineHeight: 1.3 }} data-testid="svc-row-closed-at">
                <Typography sx={{ fontSize: 13 }}>{day(p.row.closed_at)}</Typography>
                <Typography sx={{ fontSize: 11.5, color: SVC.hint }}>{time(p.row.closed_at)}</Typography>
            </Box>) },
        { field: 'closed_by', headerName: 'נסגרה ע״י', width: compact ? 110 : 140, sortable: false, renderCell: p => (
            <Box sx={{ display: 'flex', alignItems: 'center', height: '100%', minWidth: 0 }} data-testid="svc-row-closed-by">
                {p.row.closed_by ? <Typography noWrap sx={{ fontSize: 13 }}>{p.row.closed_by}</Typography>
                    : <Tooltip describeChild title="הקריאה נסגרה ב-Priority ולא בפורטל"><Typography noWrap sx={{ fontSize: 13, color: SVC.hint }}>Priority</Typography></Tooltip>}
            </Box>) },
    ], [canWrite, canUrgency, take, compact, load]);

    const total = data ? Object.values(data.by_state).reduce((a, b) => a + b, 0) : 0;
    // the working tabs are always there on «פתוחות», also when empty (owner 2026-11-25: «בטיפול», «ממתינה», «מעבדה» and also the trips / the quotes)
    const states = data ? STATE_ORDER.filter(s => (data.by_state[s] || 0) > 0 || s === state || (s === DEFAULT_STATE && active && !mine) || (active && ALWAYS_TABS.includes(s))) : [];
    const hidden = Number(vip) + Number(noTech) + Number(sla === 'risk');
    const anyFilter = !!(q || state !== DEFAULT_STATE || sla || vip || noTech || mine || replied || tag || owners.length || !active);
    const clear = () => { setQ(''); setQuery(''); setState(DEFAULT_STATE); setSla(''); setVip(false); setNoTech(false); setMine(false); setReplied(false); setTag(''); setOwners([]); setActive(true); };
    const newRows = fresh && data ? fresh.rows.filter(x => !data.rows.some(y => y.docno === x.docno)).length : 0;
    const NoRows = () => (
        <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', gap: 0.5 }}>
            <Typography color="text.secondary">אין קריאות שמתאימות לסינון.</Typography>
            {anyFilter && <Button size="small" variant="text" onClick={clear}>ניקוי המסננים</Button>}
        </Box>
    );
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-page">
            <SvcModuleNav sync={data ? { synced_at: data.synced_at, sync_ok: data.sync_ok } : null} />
            {data && !data.monitor_from && (
                <Alert severity="warning" sx={{ mb: 2 }}>עוד לא נקבע «מעקב מתאריך» — הקריאות לא נקראות מ-Priority. {canSettings ? 'קובעים אותו בהגדרות המודול.' : 'פנו למנהל המערכת.'}</Alert>
            )}
            {/* a wide screen: the ticket is a column on the right and the queue narrows (owner 2026-11-22); narrower — a drawer over it */}
            <Box sx={{ display: 'flex', gap: 2, alignItems: 'stretch' }}>
            {open && docked && (
                <Paper variant="outlined" sx={{ ...cardSx, width: { lg: 500, xl: 540 }, flexShrink: 0, position: 'relative', overflow: 'hidden' }} data-testid="svc-peek-dock">
                    <Box sx={{ position: 'absolute', inset: 0 }}><TicketPeek docked docno={open} onClose={closePeek} onChanged={load} /></Box>
                </Paper>
            )}
            <Paper variant="outlined" sx={{ ...cardSx, overflow: 'hidden', flex: 1, minWidth: 0 }}>
                <Tabs value={data ? state : false} onChange={(_, v) => setState(v)} variant="scrollable" allowScrollButtonsMobile data-testid="svc-states"
                    sx={{ minHeight: 44, px: 1, borderBottom: 1, borderColor: SVC.border, '& .MuiTab-root': { minHeight: 44, px: 1.5, fontSize: 13.5, color: 'text.secondary' }, '& .Mui-selected': { color: 'primary.dark', fontWeight: 600 } }}>
                    {data && states.map(s => (
                        <Tab key={s} value={s} label={<StateTip state={s}><Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center' }}>
                            <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: STATE_DOT[s] || '#B0BEC5' }} />
                            {data.states[s] || s}
                            <Typography component="span" sx={{ fontSize: 12, color: SVC.hint }}>{data.by_state[s] || 0}</Typography>
                        </Box></StateTip>} />
                    ))}
                    <Tab value="" data-testid="svc-state-all" label={<Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center' }}>הכול<Typography component="span" sx={{ fontSize: 12, color: SVC.hint }}>{data ? total : ''}</Typography></Box>} />
                </Tabs>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', p: 1.5 }}>
                    <TextField size="small" placeholder="חיפוש: מספר, לקוח, נושא, איש קשר, טלפון, דומיין, תגית" value={q} onChange={e => setQ(e.target.value)} sx={{ flex: 1, minWidth: 220, maxWidth: 440, '& .MuiInputBase-root': { height: 36 } }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'svc-search' }} />
                    <ToggleButtonGroup size="small" exclusive value={active ? 'open' : 'closed'} onChange={(_, v) => { if (!v) return; setActive(v === 'open'); setState(v === 'open' ? DEFAULT_STATE : ''); if (sort[0]?.field === 'closed_at') setSort([]); }} sx={{ height: 36 }}>
                        <ToggleButton value="open">פתוחות</ToggleButton>
                        <ToggleButton value="closed">סגורות</ToggleButton>
                    </ToggleButtonGroup>
                    <FilterChip label="הקריאות שלי" on={mine} onClick={toggleMine} testid="svc-mine" />
                    <OwnersFilter value={owners} onChange={pickOwners} />
                    <FilterChip label="הלקוח השיב" on={replied} onClick={() => setReplied(!replied)} testid="svc-replied" />
                    <FilterChip label="חריגה מ-SLA" on={sla === 'breached'} color="error" onClick={() => setSla(sla === 'breached' ? '' : 'breached')} testid="svc-sla-breached" />
                    <Badge badgeContent={hidden} color="primary" invisible={!hidden}>
                        <Chip icon={<AddIcon />} label="מסננים" variant="outlined" onClick={e => setMore(e.currentTarget)} data-testid="svc-more-filters"
                            sx={{ height: 32, borderRadius: '8px', borderStyle: 'dashed', borderColor: '#B0BEC5' }} />
                    </Badge>
                    <Menu anchorEl={more} open={!!more} onClose={() => setMore(null)} data-testid="svc-more-menu">
                        <MenuItem onClick={() => setVip(!vip)} data-testid="svc-vip"><ListItemIcon><Checkbox size="small" checked={vip} sx={{ p: 0 }} /></ListItemIcon><ListItemText>★ VIP בלבד</ListItemText></MenuItem>
                        <MenuItem onClick={() => setNoTech(!noTech)} data-testid="svc-no-tech"><ListItemIcon><Checkbox size="small" checked={noTech} sx={{ p: 0 }} /></ListItemIcon><ListItemText>ללא טכנאי ב-Priority</ListItemText></MenuItem>
                        <MenuItem onClick={() => setSla(sla === 'risk' ? '' : 'risk')} data-testid="svc-sla-risk"><ListItemIcon><Checkbox size="small" checked={sla === 'risk'} sx={{ p: 0 }} /></ListItemIcon><ListItemText>בסיכון SLA</ListItemText></MenuItem>
                    </Menu>
                    {vip && <OnChip label="★ VIP בלבד" onDelete={() => setVip(false)} />}
                    {noTech && <OnChip label="ללא טכנאי ב-Priority" onDelete={() => setNoTech(false)} />}
                    {sla === 'risk' && <OnChip label="בסיכון SLA" onDelete={() => setSla('')} />}
                    {tag && <OnChip label={`תווית: ${tag}`} onDelete={() => setTag('')} testid="svc-tag-filter" />}
                    <Box sx={{ flex: 1 }} />
                    {anyFilter && <Button size="small" color="inherit" onClick={clear} data-testid="svc-clear">ניקוי</Button>}
                    <ViewsMenu current={current} onApply={applyView} />
                    <Tooltip title={`רענון${loadedAt ? ` · עודכן ב-${loadedAt.toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}` : ''} · הרשימה מתעדכנת לבד כל ${REFRESH_MS / 1000} שניות`}>
                        <span><IconButton size="small" onClick={() => load()} disabled={loading} data-testid="svc-refresh" aria-label="רענון הרשימה">
                            {loading ? <CircularProgress size={18} /> : <RefreshIcon fontSize="small" />}
                        </IconButton></span>
                    </Tooltip>
                </Box>
                {newRows > 0 && (
                    <Box role="button" tabIndex={0} onClick={() => fresh && show(fresh, data)} onKeyDown={e => { if (e.key === 'Enter' && fresh) show(fresh, data); }} data-testid="svc-new-rows"
                        sx={{ height: 32, display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', bgcolor: V3.newRows.bg, borderTop: 1, borderColor: V3.newRows.border, color: V3.newRows.fg, fontSize: 13, fontWeight: 500 }}>
                        {newRows === 1 ? 'קריאה חדשה נכנסה' : `${newRows} קריאות חדשות נכנסו`} · הצגה
                    </Box>
                )}
                {canWrite && selected.length > 0 && (
                    <BulkBar docnos={selected} canAssign={isManager} canState={checkPermission(user, 'service_calls.bulk_state', 'write')}
                        closeCodes={data?.close_codes} waitReasons={data?.wait_reasons} onClear={() => setSelection(NO_SELECTION)} onDone={() => { setSelection(NO_SELECTION); load(); }} />
                )}
                <Box sx={{ height: { xs: 560, md: 'calc(100vh - 330px)' }, minHeight: 420, borderTop: 1, borderColor: SVC.border }}
                    onMouseEnter={() => { overGrid.current = true; }} onMouseLeave={leaveGrid}>
                    <DataGrid rows={data?.rows || []} columns={columns} getRowId={r => r.docno} loading={loading} rowCount={data?.total || 0}
                        columnVisibilityModel={{ ...(compact ? { contact_name: false, started_at: false } : {}), ...(active ? { closed_at: false, closed_by: false } : {}) }}
                        sortingMode="server" sortModel={sort} onSortModelChange={m => setSort(m.slice(0, 1))} sortingOrder={['asc', 'desc', null]}
                        paginationMode="server" paginationModel={page} onPaginationModelChange={m => { setPage(m); setSelection(NO_SELECTION); }} pageSizeOptions={[25, 50, 100]}
                        checkboxSelection={canWrite} rowSelectionModel={selection} onRowSelectionModelChange={setSelection}
                        disableColumnMenu disableRowSelectionOnClick rowHeight={56} columnHeaderHeight={38}
                        getRowClassName={p => (p.id === open ? 'svc-row-open' : added.has(String(p.id)) ? 'svc-row-new' : newMessage(p.row) ? 'svc-row-msg' : '')} slots={{ noRowsOverlay: NoRows }}
                        onRowClick={(p, e) => { if (!(e.target as HTMLElement).closest('.MuiDataGrid-cellCheckbox')) setParams({ t: String(p.id) }); }}
                        localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                        sx={{
                            border: 0,
                            '& .MuiDataGrid-columnHeaders, & .MuiDataGrid-columnHeader': { bgcolor: SVC.elevated },
                            '& .MuiDataGrid-columnHeaderTitle': { fontSize: 12.5, fontWeight: 600, color: 'text.secondary' },
                            '& .MuiDataGrid-row': { cursor: 'pointer' },
                            '& .MuiDataGrid-row:hover': { bgcolor: SVC.elevated },
                            '& .MuiDataGrid-cell': { borderColor: SVC.rowLine, '&:focus, &:focus-within': { outline: 'none' } },
                            '& .svc-row-open, & .svc-row-open:hover': { bgcolor: SVC.sky, boxShadow: 'inset 3px 0 0 #00A8E8' },
                            '& .svc-row-new': { bgcolor: V3.newRows.bg, boxShadow: `inset 3px 0 0 ${V3.newRows.fg}` },
                            '& .svc-row-msg': { bgcolor: '#FFF6EF', boxShadow: 'inset 3px 0 0 #F2B8A0' },
                            '& .svc-row-msg:hover': { bgcolor: '#FDEDE2' },
                        }} />
                </Box>
            </Paper>
            </Box>
            <CallTicketsDialog callId={params.get('call')} canWrite={canWrite} onClose={() => setParams({})} />
            {/* the RTL theme flips horizontal anchors: «left» is drawn on the right side of the screen (owner 2026-11-22: the summary opens on the right) */}
            <Drawer anchor="left" open={!!open && !docked} onClose={closePeek} slotProps={{ paper: { sx: { boxShadow: '0 8px 24px rgba(0,168,232,.16)' } } }}>
                {open && !docked && <TicketPeek docno={open} onClose={closePeek} onChanged={load} />}
            </Drawer>
        </Box>
    );
};

export default ServiceCallsPage;
