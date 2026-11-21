/**
 * «קריאות שירות» — the queue of the Priority tickets (docs/service_calls/CONCEPT.md §9; stage 1B: «קח אליי», the moves and
 * the writes to Priority in the card).
 * The tickets are read from Priority by Celery (routers/service_calls.py, services/service_calls/sync.py); this page
 * only reads our copy. Click a row → a short summary on the side (?t=<DOCNO> opens it directly) with «פתיחת דף הקריאה» —
 * the work on a ticket is done on its page (pages/ServiceCallPage.tsx, /service-calls/ticket/:docno).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Divider, Drawer, IconButton, InputAdornment, Paper, TextField, ToggleButton, ToggleButtonGroup,
    Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef, type GridPaginationModel, type GridRowSelectionModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Close as CloseIcon, OpenInFull as OpenIcon, Search as SearchIcon, Star as StarIcon, StarBorder as StarBorderIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcTicketCard, SvcTicketList, SvcTicketRow } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { BulkBar, ViewsMenu } from '../components/ServiceCalls/SvcQueueTools';
import { SlaChip } from '../components/ServiceCalls/SvcSla';
import { CallTicketsDialog } from '../components/ServiceCalls/SvcCalls';
import { Field, MessageList } from '../components/ServiceCalls/SvcTicketParts';
import { STATE_COLOR, STATE_ORDER, ago, dt } from '../components/ServiceCalls/svcTicketUtil';
import type { SvcViewQuery } from '../types/serviceCalls';

const NO_SELECTION: GridRowSelectionModel = { type: 'include', ids: new Set() };

const DONE_STATES = ['closed', 'final', 'cancelled'];

/** The side summary of a ticket (owner 2026-11-21): the main details and «פתיחת דף הקריאה» — the work is done on the ticket page. */
const TicketPeek: React.FC<{ docno: string; onClose: () => void; onChanged: () => void }> = ({ docno, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) { setT(r); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno]);
    const take = async () => {
        if (!t) return;
        setBusy(true);
        try { setT(await api.svcTake(t.docno, t.version)); onChanged(); enqueueSnackbar('הקריאה אצלך', { variant: 'success' }); window.dispatchEvent(new Event('svc-timer')); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); }
        finally { setBusy(false); }
    };
    const openTasks = t ? t.tasks.filter(k => !k.done_at) : [];
    return (
        <Box sx={{ width: { xs: '100vw', sm: 440 }, p: 2 }} data-testid="svc-peek">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}><bdi dir="ltr">{docno}</bdi></Typography>
                <IconButton aria-label="סגירה" onClick={onClose}><CloseIcon /></IconButton>
            </Box>
            <Button component={RouterLink} to={`/service-calls/ticket/${encodeURIComponent(docno)}`} variant="contained" fullWidth startIcon={<OpenIcon />}
                sx={{ mb: 1.5 }} data-testid="svc-open-page">פתיחת דף הקריאה</Button>
            {err ? <Alert severity="error">{err}</Alert> : !t || t.docno !== docno ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                    <Chip size="small" color={STATE_COLOR[t.state] || 'default'} label={t.state_label} />
                    <Chip size="small" variant="outlined" label={`Priority: ${t.prio_status || '—'}`} />
                    {t.vip && <Chip size="small" color="warning" icon={<StarIcon />} label="VIP" />}
                    {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" />}
                    <SlaChip sla={t.sla} />
                </Box>
                <Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>{t.details || '—'}</Typography>
                {(t.tags.length > 0 || t.due_at) && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mb: 1 }}>
                    {t.tags.map(x => <Chip key={x} size="small" variant="outlined" color="secondary" label={x} />)}
                    {t.due_at && <Chip size="small" variant="outlined" label={`מועד יעד: ${dt(t.due_at)}`} />}
                </Box>}
                {t.state === 'waiting' && t.wait_reason_label && <Alert severity="info" sx={{ mb: 1, py: 0 }}>ממתינה: {t.wait_reason_label} · עד {dt(t.follow_up_at)}</Alert>}
                {t.transfer && <Alert severity="info" sx={{ mb: 1, py: 0 }}>הועברה ל{t.transfer.to} — ממתינה לקבלה</Alert>}
                <Field label="לקוח" value={t.company || <>{t.cust_des} <Chip size="small" variant="outlined" label="לקוח לא מקושר" /></>} />
                <Field label="איש קשר" value={t.contact_name} />
                <Field label="טלפון" value={t.contact_phone && <><bdi dir="ltr">{t.contact_phone}</bdi>{' '}<a href={`tel:${t.contact_phone.replace(/[^\d+]/g, '')}`} data-testid="svc-tel">התקשרות</a></>} />
                <Field label="נפתחה" value={dt(t.started_at)} />
                <Field label="אצל" value={t.owner} />
                <Field label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
                {openTasks.length > 0 && <Field label="משימות פתוחות" value={openTasks.slice(0, 3).map(k => k.title).join(' · ') + (openTasks.length > 3 ? ` (+${openTasks.length - 3})` : '')} />}
                {t.can_work && !t.owner && !t.mine && !DONE_STATES.includes(t.state) && t.prio_active && (
                    <Button variant="outlined" size="small" disabled={busy} onClick={take} sx={{ mt: 1 }} data-testid="svc-take">קח אליי</Button>
                )}
                <Divider sx={{ my: 1.5 }} />
                <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>הודעות אחרונות</Typography>
                <MessageList items={t.messages.filter(m => m.kind !== 'internal').slice(0, 3)} empty={t.body_read_at ? 'אין הודעות.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority.'} />
            </>}
        </Box>
    );
};

const ServiceCallsPage: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [data, setData] = useState<SvcTicketList | null>(null);
    const [loading, setLoading] = useState(false);
    const [q, setQ] = useState('');
    const [query, setQuery] = useState('');
    const [state, setState] = useState<string>('');
    const [active, setActive] = useState(true);
    const [vip, setVip] = useState(false);
    const [noTech, setNoTech] = useState(false);
    const [mine, setMine] = useState(false);
    const [replied, setReplied] = useState(false);
    const [sla, setSla] = useState<string>(() => params.get('sla') || '');
    const [tag, setTag] = useState<string>(() => params.get('tag') || '');
    const [page, setPage] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
    const open = params.get('t');
    const canSettings = checkPermission(user, 'service_calls.settings', 'read');
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const canAgreements = checkPermission(user, 'service_calls.agreements', 'read');
    const canReports = checkPermission(user, 'service_calls.reports', 'read');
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

    useEffect(() => { const h = setTimeout(() => setQuery(q.trim()), 350); return () => clearTimeout(h); }, [q]);
    useEffect(() => { setPage(p => ({ ...p, page: 0 })); setSelection(NO_SELECTION); }, [query, state, sla, active, vip, noTech, mine, replied, tag]);
    const load = useCallback(async () => {
        setLoading(true);
        try {
            setData(await api.svcTickets({ q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip: vip || undefined, no_technician: noTech || undefined, mine: mine || undefined, replied: replied || undefined, tag: tag || undefined, page: page.page, page_size: page.pageSize }));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }); } finally { setLoading(false); }
    }, [query, state, sla, active, vip, noTech, mine, replied, tag, page, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { const h = setInterval(load, 60000); return () => clearInterval(h); }, [load]);

    const columns = useMemo<GridColDef<SvcTicketRow>[]>(() => [
        { field: 'vip', headerName: '', width: 44, sortable: false, renderCell: p => (p.row.vip ? <Tooltip title="VIP"><StarIcon color="warning" fontSize="small" /></Tooltip> : null) },
        { field: 'docno', headerName: 'מספר', width: 140, sortable: false, renderCell: p => <>{p.row.replied && <Tooltip title="הלקוח השיב"><Box component="span" sx={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', bgcolor: 'error.main', mr: 0.75 }} aria-label="הלקוח השיב" /></Tooltip>}<bdi dir="ltr">{p.row.docno}</bdi></> },
        { field: 'company', headerName: 'לקוח', flex: 1, minWidth: 160, sortable: false, valueGetter: (_v, r) => r.company || r.cust_des || r.custname },
        { field: 'details', headerName: 'נושא', flex: 1, minWidth: 160, sortable: false },
        { field: 'contact_name', headerName: 'איש קשר', width: 140, sortable: false },
        { field: 'state', headerName: 'מצב', width: 140, sortable: false, renderCell: p => <Chip size="small" color={STATE_COLOR[p.row.state] || 'default'} label={p.row.state_label} /> },
        { field: 'prio_status', headerName: 'סטטוס ב-Priority', width: 140, sortable: false },
        { field: 'owner', headerName: 'אצל', width: 110, sortable: false },
        { field: 'prio_technician', headerName: 'טכנאי', width: 130, sortable: false, valueGetter: (_v, r) => (r.technician_assigned ? r.technician_user || r.prio_technician : 'לא שובץ') },
        { field: 'sla', headerName: 'SLA', width: 90, sortable: false, renderCell: p => <SlaChip sla={p.row.sla} /> },
        { field: 'tags', headerName: 'תוויות', width: 170, sortable: false, renderCell: p => (
            <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center', height: '100%', overflow: 'hidden' }}>
                {p.row.tags.map(x => <Chip key={x} size="small" variant="outlined" color="secondary" label={x} onClick={e => { e.stopPropagation(); setTag(x); }} />)}
            </Box>) },
        { field: 'due_at', headerName: 'מועד יעד', width: 130, sortable: false, valueGetter: (_v, r) => (r.due_at ? dt(r.due_at) : '') },
        { field: 'started_at', headerName: 'נפתחה', width: 140, sortable: false, valueGetter: (_v, r) => dt(r.started_at) },
    ], []);

    const states = data ? STATE_ORDER.filter(s => (data.by_state[s] || 0) > 0 || s === state) : [];
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-page">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>קריאות שירות</Typography>
                {data && <Chip size="small" color={data.sync_ok === false ? 'error' : 'default'} variant="outlined"
                    label={data.sync_ok === false ? 'הסנכרון האחרון נכשל' : `עודכן מ-Priority ${ago(data.synced_at)}`} data-testid="svc-freshness" />}
                <Button component={RouterLink} to="/service-calls/my-day" variant="outlined" size="small" data-testid="svc-myday-link">היום שלי</Button>
                <Button component={RouterLink} to="/service-calls/dashboard" variant="outlined" size="small" data-testid="svc-dashboard-link">לוח המנהל</Button>
                <Button component={RouterLink} to="/service-calls/boards" variant="outlined" size="small" data-testid="svc-boards-link">יציאות, מעבדה והצעות</Button>
                {canAgreements && <Button component={RouterLink} to="/service-calls/agreements" variant="outlined" size="small" data-testid="svc-agreements-link">הסכמי שירות</Button>}
                {canReports && <Button component={RouterLink} to="/service-calls/reports" variant="outlined" size="small" data-testid="svc-reports-link">דוחות</Button>}
                {canSettings && <ModuleSettingsLink module="service_calls" />}
            </Box>
            {data && !data.monitor_from && (
                <Alert severity="warning" sx={{ mb: 2 }}>עוד לא נקבע «מעקב מתאריך» — הקריאות לא נקראות מ-Priority. {canSettings ? 'קובעים אותו בהגדרות המודול.' : 'פנו למנהל המערכת.'}</Alert>
            )}
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 1.5, mb: 2 }}>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField size="small" placeholder="חיפוש: מספר, לקוח, נושא, איש קשר, טלפון" value={q} onChange={e => setQ(e.target.value)} sx={{ flex: 1, minWidth: 220 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'svc-search' }} />
                    <ToggleButtonGroup size="small" exclusive value={active ? 'open' : 'closed'} onChange={(_, v) => v && setActive(v === 'open')}>
                        <ToggleButton value="open">פתוחות</ToggleButton>
                        <ToggleButton value="closed">סגורות</ToggleButton>
                    </ToggleButtonGroup>
                    <Chip icon={vip ? <StarIcon /> : <StarBorderIcon />} label="VIP" color={vip ? 'warning' : 'default'} variant={vip ? 'filled' : 'outlined'} onClick={() => setVip(!vip)} />
                    <Chip label="הלקוח השיב" color={replied ? 'primary' : 'default'} variant={replied ? 'filled' : 'outlined'} onClick={() => setReplied(!replied)} data-testid="svc-replied" />
                    <Chip label="הקריאות שלי" color={mine ? 'primary' : 'default'} variant={mine ? 'filled' : 'outlined'} onClick={() => setMine(!mine)} data-testid="svc-mine" />
                    <Chip label="ללא טכנאי" color={noTech ? 'primary' : 'default'} variant={noTech ? 'filled' : 'outlined'} onClick={() => setNoTech(!noTech)} data-testid="svc-no-tech" />
                    <Chip label="חריגה מ-SLA" color={sla === 'breached' ? 'error' : 'default'} variant={sla === 'breached' ? 'filled' : 'outlined'} onClick={() => setSla(sla === 'breached' ? '' : 'breached')} data-testid="svc-sla-breached" />
                    <Chip label="בסיכון SLA" color={sla === 'risk' ? 'warning' : 'default'} variant={sla === 'risk' ? 'filled' : 'outlined'} onClick={() => setSla(sla === 'risk' ? '' : 'risk')} />
                    {tag && <Chip color="secondary" label={`תווית: ${tag}`} onDelete={() => setTag('')} data-testid="svc-tag-filter" />}
                    <ViewsMenu current={current} onApply={applyView} />
                </Box>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5 }} data-testid="svc-states">
                    <Chip label={`הכול${data ? ` · ${Object.values(data.by_state).reduce((a, b) => a + b, 0)}` : ''}`} color={!state ? 'primary' : 'default'} onClick={() => setState('')} />
                    {data && states.map(s => (
                        <Chip key={s} label={`${data.states[s] || s} · ${data.by_state[s] || 0}`} color={state === s ? 'primary' : 'default'} variant={state === s ? 'filled' : 'outlined'}
                            onClick={() => setState(state === s ? '' : s)} />
                    ))}
                </Box>
            </Paper>
            {canWrite && selected.length > 0 && (
                <BulkBar docnos={selected} canAssign={isManager} onClear={() => setSelection(NO_SELECTION)} onDone={() => { setSelection(NO_SELECTION); load(); }} />
            )}
            <Paper variant="outlined" sx={{ borderRadius: 3, height: { xs: 520, md: 'calc(100vh - 300px)' }, minHeight: 420 }}>
                <DataGrid rows={data?.rows || []} columns={columns} getRowId={r => r.docno} loading={loading} rowCount={data?.total || 0}
                    paginationMode="server" paginationModel={page} onPaginationModelChange={m => { setPage(m); setSelection(NO_SELECTION); }} pageSizeOptions={[25, 50, 100, 200]}
                    checkboxSelection={canWrite} rowSelectionModel={selection} onRowSelectionModelChange={setSelection}
                    disableColumnMenu disableRowSelectionOnClick density="compact"
                    onRowClick={(p, e) => { if (!(e.target as HTMLElement).closest('.MuiDataGrid-cellCheckbox')) setParams({ t: String(p.id) }); }}
                    localeText={heIL.components.MuiDataGrid.defaultProps.localeText} sx={{ border: 0, '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Paper>
            <CallTicketsDialog callId={params.get('call')} canWrite={canWrite} onClose={() => setParams({})} />
            <Drawer anchor="left" open={!!open} onClose={() => setParams({})}>
                {open && <TicketPeek docno={open} onClose={() => setParams({})} onChanged={load} />}
            </Drawer>
        </Box>
    );
};

export default ServiceCallsPage;
