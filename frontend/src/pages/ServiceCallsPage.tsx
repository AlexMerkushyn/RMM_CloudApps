/**
 * «קריאות שירות» — the queue of the Priority tickets (docs/service_calls/CONCEPT.md §9; stage 1B: «קח אליי», the moves and
 * the writes to Priority in the card).
 * The tickets are read from Priority by Celery (routers/service_calls.py, services/service_calls/sync.py); this page
 * only reads our copy. Click a row → a short summary on the side (?t=<DOCNO> opens it directly) with «פתיחת דף הקריאה» —
 * the work on a ticket is done on its page (pages/ServiceCallPage.tsx, /service-calls/ticket/:docno).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Badge, Box, Button, Checkbox, Chip, Drawer, useMediaQuery, useTheme, InputAdornment, ListItemIcon, ListItemText, Menu, MenuItem, Paper, Tab, Tabs, TextField,
    ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef, type GridPaginationModel, type GridRowSelectionModel, type GridSortModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Add as AddIcon, Search as SearchIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcTicketList, SvcTicketRow } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { BulkBar, ViewsMenu } from '../components/ServiceCalls/SvcQueueTools';
import { SlaChip } from '../components/ServiceCalls/SvcSla';
import { CallTicketsDialog } from '../components/ServiceCalls/SvcCalls';
import { TicketPeek } from '../components/ServiceCalls/SvcTicketPeek';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { StateChip, StateTip } from '../components/ServiceCalls/SvcStateChip';
import { STATE_ORDER, dt } from '../components/ServiceCalls/svcTicketUtil';
import { STATE_DOT, SVC, cardSx } from '../components/ServiceCalls/svcStyle';
import type { SvcViewQuery } from '../types/serviceCalls';

const NO_SELECTION: GridRowSelectionModel = { type: 'include', ids: new Set() };
// owner 2026-11-22: the queue opens on «ממתינה להקצאה» (the most important list — its tab is first), «הכול» is the last tab
const DEFAULT_STATE = 'unassigned';

const day = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL', { day: '2-digit', month: '2-digit', year: '2-digit' }) : '—');
const time = (v?: string | null) => (v ? new Date(v).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '');

/** A quick filter chip of the queue (outlined when off, filled when on); `tip` — what it shows, on hover. */
const FilterChip: React.FC<{ label: string; on: boolean; onClick: () => void; color?: 'primary' | 'error'; testid?: string; tip?: string }> = ({ label, on, onClick, color = 'primary', testid, tip }) => (
    <Tooltip describeChild title={tip ? `${tip}${on ? ' — לחיצה מבטלת' : ''}` : ''}>
        <Chip label={label} onClick={onClick} color={on ? color : 'default'} variant={on ? 'filled' : 'outlined'} data-testid={testid}
            sx={{ height: 32, borderRadius: '8px', fontWeight: on ? 600 : 400, ...(on ? {} : { borderColor: '#CFD8DC' }) }} />
    </Tooltip>
);
/** a column header's hover text: what the column shows, and that a click sorts the whole queue */
const sortTip = (what: string) => `${what}. לחיצה על הכותרת ממיינת את כל התור`;

const ServiceCallsPage: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [data, setData] = useState<SvcTicketList | null>(null);
    const [loading, setLoading] = useState(false);
    const [q, setQ] = useState('');
    const [query, setQuery] = useState('');
    // a link with its own filter (?sla= / ?tag= from the dashboard) shows every state — those tickets are not only unassigned
    const [state, setState] = useState<string>(() => (params.get('sla') || params.get('tag') ? '' : DEFAULT_STATE));
    const [active, setActive] = useState(true);
    const [vip, setVip] = useState(false);
    const [noTech, setNoTech] = useState(false);
    const [mine, setMine] = useState(false);
    const [replied, setReplied] = useState(false);
    const [sla, setSla] = useState<string>(() => params.get('sla') || '');
    const [tag, setTag] = useState<string>(() => params.get('tag') || '');
    const [page, setPage] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
    // owner 2026-11-22: every column sorts — on the server (the list is paged); nothing chosen = VIP first, the newest first
    const [sort, setSort] = useState<GridSortModel>([]);
    const open = params.get('t');
    const theme = useTheme();
    const docked = useMediaQuery(theme.breakpoints.up('lg'));     // ≥1200px: the ticket beside the queue
    useEffect(() => {      // Esc closes the docked panel like it closed the drawer (not while a dialog / menu of it is open)
        if (!open || !docked) return;
        const h = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.MuiModal-root:not(.MuiModal-hidden)')) setParams({}); };
        window.addEventListener('keydown', h);
        return () => window.removeEventListener('keydown', h);
    }, [open, docked, setParams]);
    const canSettings = checkPermission(user, 'service_calls.settings', 'read');
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const [more, setMore] = useState<HTMLElement | null>(null);
    const [selection, setSelection] = useState<GridRowSelectionModel>(NO_SELECTION);
    const [isManager, setIsManager] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcDuty().then(d => { if (alive) setIsManager(d.is_manager); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    const current: SvcViewQuery = { q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip, mine, replied, no_technician: noTech, tag: tag || undefined };
    const applyView = (v: SvcViewQuery) => {
        setQ(v.q || ''); setQuery(v.q || ''); setState(v.state || ''); setSla(v.sla || ''); setActive(v.active ?? true);
        setVip(!!v.vip); setMine(!!v.mine); setReplied(!!v.replied); setNoTech(!!v.no_technician); setTag(v.tag || '');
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
    useEffect(() => { setPage(p => ({ ...p, page: 0 })); setSelection(NO_SELECTION); }, [query, state, sla, active, vip, noTech, mine, replied, tag, sort]);
    const load = useCallback(async (quiet?: boolean) => {
        if (quiet !== true) setLoading(true);           // the 30-second round reads without the grid's loading overlay
        try {
            setData(await api.svcTickets({ q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip: vip || undefined, no_technician: noTech || undefined, mine: mine || undefined, replied: replied || undefined, tag: tag || undefined,
                sort: sort[0]?.field, dir: sort[0]?.sort || undefined, page: page.page, page_size: page.pageSize }));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }); } finally { setLoading(false); }
    }, [query, state, sla, active, vip, noTech, mine, replied, tag, sort, page, enqueueSnackbar]);
    // owner 2026-11-22: «הקריאות שלי» on «ממתינה להקצאה» never matches (mine are taken) — it moves to «משויכת», and back when turned off
    const toggleMine = () => {
        const next = !mine;
        setMine(next);
        if (next && state === DEFAULT_STATE) setState('assigned');
        else if (!next && state === 'assigned') setState(DEFAULT_STATE);
    };
    useEffect(() => { load(); }, [load]);
    // the queue reads itself every 30 s (owner 2026-11-23: changes showed only after a manual reload); not while the tab is hidden
    useEffect(() => { const h = setInterval(() => { if (!document.hidden) load(true); }, 30000); return () => clearInterval(h); }, [load]);

    const take = useCallback(async (r: SvcTicketRow) => {
        try { await api.svcTake(r.docno, r.version); enqueueSnackbar(`הקריאה ${r.docno} אצלך`, { variant: 'success' }); window.dispatchEvent(new Event('svc-timer')); load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); }
    }, [enqueueSnackbar, load]);

    const columns = useMemo<GridColDef<SvcTicketRow>[]>(() => [
        { field: 'flags', headerName: '', description: sortTip('כוכב — קריאת VIP; נקודה אדומה — הלקוח השיב'), width: 26, minWidth: 26, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 0.5, height: '100%' }}>
                {p.row.vip && <Tooltip describeChild title="VIP — קריאה של לקוח VIP; קריאות VIP מופיעות תמיד ראשונות בתור"><StarIcon sx={{ fontSize: 16, color: '#FFB300' }} aria-label="VIP" /></Tooltip>}
                {p.row.replied && <Tooltip describeChild title="הלקוח השיב — הגיעה הודעה חדשה אחרי הפעולה האחרונה של טכנאי בפורטל"><Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'error.main' }} aria-label="הלקוח השיב" /></Tooltip>}
            </Box>) },
        { field: 'docno', headerName: 'מספר', description: sortTip('מספר הקריאה ב-Priority'), width: 118, renderCell: p => (
            <Tooltip describeChild title="מספר הקריאה ב-Priority — לחיצה על השורה פותחת את הקריאה בצד">
                <Typography component="span" sx={{ fontFamily: SVC.mono, fontSize: 12.5, color: 'primary.dark' }}><bdi dir="ltr">{p.row.docno}</bdi></Typography>
            </Tooltip>) },
        { field: 'details', headerName: 'לקוח · נושא', description: sortTip('הנושא של הקריאה, ומתחתיו הלקוח והתוויות'), flex: 2, minWidth: 260, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%', minWidth: 0, lineHeight: 1.35 }}>
                <Typography noWrap title={p.row.details ? `הנושא: ${p.row.details}` : undefined} sx={{ fontSize: 14, fontWeight: 500 }}>{p.row.details || '—'}</Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
                    <Typography noWrap title={`הלקוח: ${p.row.company || p.row.cust_des || p.row.custname || '—'}`} sx={{ fontSize: 12.5, color: 'text.secondary', flexShrink: 1 }}>{p.row.company || p.row.cust_des || p.row.custname}</Typography>
                    {p.row.tags.map(x => <Tooltip describeChild key={x} title={`תווית «${x}» — לחיצה מציגה רק את הקריאות עם התווית הזו`}>
                        <Chip size="small" variant="outlined" color="secondary" label={x} sx={{ height: 18, fontSize: 11 }}
                            onClick={e => { e.stopPropagation(); setTag(x); }} />
                    </Tooltip>)}
                </Box>
            </Box>) },
        { field: 'contact_name', headerName: 'איש קשר', description: sortTip('איש הקשר של הלקוח בקריאה'), flex: 0.8, minWidth: 120,
            renderCell: p => <Typography noWrap title={p.row.contact_name ? `איש הקשר: ${p.row.contact_name}` : undefined} sx={{ fontSize: 13, color: 'text.secondary', lineHeight: '56px' }}>{p.row.contact_name}</Typography> },
        { field: 'state', headerName: 'מצב', description: sortTip('המצב בפורטל, ומתחתיו הסטטוס ב-Priority'), width: 150, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'flex-start', gap: 0.25, height: '100%' }}>
                <StateChip state={p.row.state} label={p.row.state_label} />
                <Tooltip describeChild title="הסטטוס של הקריאה ב-Priority, כמו שהוא שם">
                    <Typography noWrap sx={{ fontSize: 11.5, color: SVC.hint, maxWidth: '100%' }}>Priority: {p.row.prio_status || '—'}</Typography>
                </Tooltip>
            </Box>) },
        { field: 'owner', headerName: 'מטפל', description: sortTip('מי שלקח את הקריאה בפורטל; בקריאה פתוחה בלי מטפל — «קח אליי»'), width: 150, renderCell: p => (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, height: '100%', minWidth: 0 }}>
                {p.row.owner ? <Tooltip describeChild title={`המטפל: ${p.row.owner} — מי שלקח את הקריאה בפורטל`}><Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
                    <Box sx={{ width: 24, height: 24, borderRadius: '50%', bgcolor: SVC.sky, color: 'primary.dark', fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{p.row.owner.trim().charAt(0)}</Box>
                    <Typography noWrap sx={{ fontSize: 13 }}>{p.row.owner}</Typography>
                </Box></Tooltip> : canWrite && p.row.prio_active && !['closed', 'final', 'cancelled'].includes(p.row.state)
                    ? <Tooltip describeChild title="קח אליי — הקריאה עוברת אליך ונהיית «משויכת»; ל-Priority נשלחים «סוג קריאה» «בטיפול» והטכנאי שלך">
                        <Button size="small" variant="outlined" onClick={e => { e.stopPropagation(); take(p.row); }} data-testid="svc-row-take"
                            sx={{ borderStyle: 'dashed', borderRadius: '12px', height: 26, minWidth: 0, px: 1.25, fontSize: 12.5, '&:hover': { borderStyle: 'dashed', bgcolor: SVC.sky } }}>קח אליי</Button>
                    </Tooltip>
                    : <Tooltip describeChild title="אין מטפל בפורטל"><Typography sx={{ fontSize: 13, color: SVC.hint }}>—</Typography></Tooltip>}
            </Box>) },
        { field: 'sla', headerName: 'SLA', description: sortTip('היעד הפתוח הגרוע ביותר: ירוק — בזמן, כתום — בסיכון (80% ומעלה), אדום — חריגה; מתחת — «מועד יעד»'), width: 120, renderCell: p => (
            <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 0.25, height: '100%' }}>
                <SlaChip sla={p.row.sla} />
                {p.row.due_at && <Tooltip describeChild title="מועד יעד — תאריך פנימי של הפורטל שנקבע לקריאה (לא נשלח ל-Priority)"><Typography sx={{ fontSize: 11.5, color: SVC.hint }}>יעד {dt(p.row.due_at)}</Typography></Tooltip>}
            </Box>) },
        { field: 'started_at', headerName: 'נפתחה', description: sortTip('מתי הקריאה נפתחה ב-Priority'), width: 96, renderCell: p => (
            <Tooltip describeChild title="מתי הקריאה נפתחה ב-Priority">
                <Box sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', height: '100%', lineHeight: 1.3 }}>
                    <Typography sx={{ fontSize: 13 }}>{day(p.row.started_at)}</Typography>
                    <Typography sx={{ fontSize: 11.5, color: SVC.hint }}>{time(p.row.started_at)}</Typography>
                </Box>
            </Tooltip>) },
    ], [canWrite, take]);

    const total = data ? Object.values(data.by_state).reduce((a, b) => a + b, 0) : 0;
    const states = data ? STATE_ORDER.filter(s => (data.by_state[s] || 0) > 0 || s === state || (s === DEFAULT_STATE && active && !mine)) : [];
    const hidden = Number(vip) + Number(noTech) + Number(sla === 'risk');
    const anyFilter = !!(q || state !== DEFAULT_STATE || sla || vip || noTech || mine || replied || tag || !active);
    const clear = () => { setQ(''); setQuery(''); setState(DEFAULT_STATE); setSla(''); setVip(false); setNoTech(false); setMine(false); setReplied(false); setTag(''); setActive(true); };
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
                <Paper variant="outlined" sx={{ ...cardSx, width: { lg: 480, xl: 540 }, flexShrink: 0, position: 'relative', overflow: 'hidden' }} data-testid="svc-peek-dock">
                    <Box sx={{ position: 'absolute', inset: 0 }}><TicketPeek docked docno={open} onClose={() => setParams({})} onChanged={load} /></Box>
                </Paper>
            )}
            <Paper variant="outlined" sx={{ ...cardSx, overflow: 'hidden', flex: 1, minWidth: 0 }}>
                <Tabs value={data ? state : false} onChange={(_, v) => setState(v)} variant="scrollable" allowScrollButtonsMobile data-testid="svc-states"
                    sx={{ minHeight: 44, px: 1, borderBottom: 1, borderColor: SVC.border, '& .MuiTab-root': { minHeight: 44, px: 1.5, fontSize: 13.5, color: 'text.secondary' }, '& .Mui-selected': { color: 'primary.dark', fontWeight: 600 } }}>
                    {data && states.map(s => (
                        <Tab key={s} value={s} label={<StateTip state={s} label={`${data.states[s] || s} (${data.by_state[s] || 0}${mine ? ' שלי' : ''})`}><Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center' }}>
                            <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: STATE_DOT[s] || '#B0BEC5' }} />
                            {data.states[s] || s}
                            <Typography component="span" sx={{ fontSize: 12, color: SVC.hint }}>{data.by_state[s] || 0}</Typography>
                        </Box></StateTip>} />
                    ))}
                    <Tab value="" data-testid="svc-state-all" label={<Tooltip describeChild title="הכול — כל הקריאות, בלי סינון לפי מצב"><Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center' }}>הכול<Typography component="span" sx={{ fontSize: 12, color: SVC.hint }}>{data ? total : ''}</Typography></Box></Tooltip>} />
                </Tabs>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', p: 1.5 }}>
                    <Tooltip describeChild title="חיפוש לפי מספר קריאה, לקוח, נושא, איש קשר או טלפון — חיפוש מ«ממתינה להקצאה» עובר לבד ל«הכול»" disableFocusListener>
                    <TextField size="small" placeholder="חיפוש: מספר, לקוח, נושא, איש קשר, טלפון" value={q} onChange={e => setQ(e.target.value)} sx={{ flex: 1, minWidth: 220, maxWidth: 440, '& .MuiInputBase-root': { height: 36 } }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'svc-search' }} />
                    </Tooltip>
                    <ToggleButtonGroup size="small" exclusive value={active ? 'open' : 'closed'} onChange={(_, v) => { if (!v) return; setActive(v === 'open'); setState(v === 'open' ? DEFAULT_STATE : ''); }} sx={{ height: 36 }}>
                        <Tooltip describeChild title="פתוחות — קריאות פעילות ב-Priority"><ToggleButton value="open">פתוחות</ToggleButton></Tooltip>
                        <Tooltip describeChild title="סגורות — קריאות שנסגרו או בוטלו"><ToggleButton value="closed">סגורות</ToggleButton></Tooltip>
                    </ToggleButtonGroup>
                    <FilterChip label="הקריאות שלי" on={mine} onClick={toggleMine} testid="svc-mine" tip="רק הקריאות שלקחת; המספרים בלשוניות סופרים רק אותן" />
                    <FilterChip label="הלקוח השיב" on={replied} onClick={() => setReplied(!replied)} testid="svc-replied" tip="קריאות שהגיעה בהן הודעה חדשה מהלקוח אחרי הפעולה האחרונה של טכנאי" />
                    <FilterChip label="חריגה מ-SLA" on={sla === 'breached'} color="error" onClick={() => setSla(sla === 'breached' ? '' : 'breached')} testid="svc-sla-breached" tip="קריאות שעברו את יעד ה-SLA" />
                    <Tooltip describeChild title="עוד מסננים: «★ VIP בלבד», «ללא טכנאי ב-Priority», «בסיכון SLA»; המספר — כמה מהם פעילים">
                    <Badge badgeContent={hidden} color="primary" invisible={!hidden}>
                        <Chip icon={<AddIcon />} label="מסננים" variant="outlined" onClick={e => setMore(e.currentTarget)} data-testid="svc-more-filters"
                            sx={{ height: 32, borderRadius: '8px', borderStyle: 'dashed', borderColor: '#B0BEC5' }} />
                    </Badge>
                    </Tooltip>
                    <Menu anchorEl={more} open={!!more} onClose={() => setMore(null)} data-testid="svc-more-menu">
                        <MenuItem onClick={() => setVip(!vip)} data-testid="svc-vip" title="רק קריאות VIP"><ListItemIcon><Checkbox size="small" checked={vip} sx={{ p: 0 }} /></ListItemIcon><ListItemText>★ VIP בלבד</ListItemText></MenuItem>
                        <MenuItem onClick={() => setNoTech(!noTech)} data-testid="svc-no-tech" title="קריאות שעוד לא שובצו ב-Priority: בלי טכנאי, או עם טכנאי שמשמעותו «עוד לא שובץ» (למשל «מעבדה»)"><ListItemIcon><Checkbox size="small" checked={noTech} sx={{ p: 0 }} /></ListItemIcon><ListItemText>ללא טכנאי ב-Priority</ListItemText></MenuItem>
                        <MenuItem onClick={() => setSla(sla === 'risk' ? '' : 'risk')} data-testid="svc-sla-risk" title="קריאות שעברו את סף ההתראה האחרון של ה-SLA"><ListItemIcon><Checkbox size="small" checked={sla === 'risk'} sx={{ p: 0 }} /></ListItemIcon><ListItemText>בסיכון SLA</ListItemText></MenuItem>
                    </Menu>
                    {tag && <Tooltip describeChild title="מוצגות רק הקריאות עם התווית הזו — ✕ מבטל את הסינון"><Chip color="secondary" label={`תווית: ${tag}`} onDelete={() => setTag('')} data-testid="svc-tag-filter" sx={{ height: 32, borderRadius: '8px' }} /></Tooltip>}
                    <Box sx={{ flex: 1 }} />
                    {anyFilter && <Tooltip describeChild title="מבטל את כל המסננים והחיפוש וחוזר ל«ממתינה להקצאה»"><Button size="small" color="inherit" onClick={clear} data-testid="svc-clear">ניקוי</Button></Tooltip>}
                    <ViewsMenu current={current} onApply={applyView} />
                </Box>
                {canWrite && selected.length > 0 && (
                    <BulkBar docnos={selected} canAssign={isManager} canState={checkPermission(user, 'service_calls.bulk_state', 'write')}
                        closeCodes={data?.close_codes} waitReasons={data?.wait_reasons} onClear={() => setSelection(NO_SELECTION)} onDone={() => { setSelection(NO_SELECTION); load(); }} />
                )}
                <Box sx={{ height: { xs: 560, md: 'calc(100vh - 330px)' }, minHeight: 420, borderTop: 1, borderColor: SVC.border }}>
                    <DataGrid rows={data?.rows || []} columns={columns} getRowId={r => r.docno} loading={loading} rowCount={data?.total || 0}
                        sortingMode="server" sortModel={sort} onSortModelChange={m => setSort(m.slice(0, 1))} sortingOrder={['asc', 'desc', null]}
                        paginationMode="server" paginationModel={page} onPaginationModelChange={m => { setPage(m); setSelection(NO_SELECTION); }} pageSizeOptions={[25, 50, 100]}
                        checkboxSelection={canWrite} rowSelectionModel={selection} onRowSelectionModelChange={setSelection}
                        disableColumnMenu disableRowSelectionOnClick rowHeight={56} columnHeaderHeight={38}
                        getRowClassName={p => (p.id === open ? 'svc-row-open' : '')} slots={{ noRowsOverlay: NoRows }}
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
                        }} />
                </Box>
            </Paper>
            </Box>
            <CallTicketsDialog callId={params.get('call')} canWrite={canWrite} onClose={() => setParams({})} />
            {/* the RTL theme flips horizontal anchors: «left» is drawn on the right side of the screen (owner 2026-11-22: the summary opens on the right) */}
            <Drawer anchor="left" open={!!open && !docked} onClose={() => setParams({})} slotProps={{ paper: { sx: { boxShadow: '0 8px 24px rgba(0,168,232,.16)' } } }}>
                {open && !docked && <TicketPeek docno={open} onClose={() => setParams({})} onChanged={load} />}
            </Drawer>
        </Box>
    );
};

export default ServiceCallsPage;
