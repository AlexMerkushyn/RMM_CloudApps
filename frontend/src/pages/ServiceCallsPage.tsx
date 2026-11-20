/**
 * «קריאות שירות» — the queue of the Priority tickets (docs/service_calls/CONCEPT.md §9, stage 1 part A: read-only).
 * The tickets are read from Priority by Celery (routers/service_calls.py, services/service_calls/sync.py); this page
 * only reads our copy. Click a row → the card on the side with the ticket's timeline. ?t=<DOCNO> opens a card directly.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Chip, CircularProgress, Divider, Drawer, IconButton, InputAdornment, Paper, TextField, ToggleButton, ToggleButtonGroup,
    Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef, type GridPaginationModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Close as CloseIcon, Search as SearchIcon, Star as StarIcon, StarBorder as StarBorderIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcTicketCard, SvcTicketList, SvcTicketRow } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const ago = (v?: string | null) => {
    if (!v) return 'אף פעם';
    const m = Math.round((Date.now() - new Date(v).getTime()) / 60000);
    return m < 1 ? 'עכשיו' : m < 60 ? `לפני ${m} דק׳` : m < 1440 ? `לפני ${Math.round(m / 60)} שע׳` : `לפני ${Math.round(m / 1440)} ימים`;
};
const STATE_ORDER = ['unassigned', 'assigned', 'in_progress', 'waiting', 'onsite', 'quote', 'lab', 'closed', 'final', 'cancelled'];
const STATE_COLOR: Record<string, 'default' | 'warning' | 'info' | 'success' | 'secondary' | 'primary'> = {
    unassigned: 'warning', assigned: 'info', in_progress: 'primary', waiting: 'default', onsite: 'secondary', quote: 'secondary', lab: 'secondary',
    closed: 'success', final: 'success', cancelled: 'default',
};

const Field: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ display: 'flex', gap: 1, py: 0.5 }}>
        <Typography variant="body2" color="text.secondary" sx={{ width: 130, flexShrink: 0 }}>{label}</Typography>
        <Typography variant="body2" sx={{ wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

const TicketCard: React.FC<{ docno: string; onClose: () => void }> = ({ docno, onClose }) => {
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) { setT(r); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno]);
    return (
        <Box sx={{ width: { xs: '100vw', sm: 460 }, p: 2 }} data-testid="svc-card">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}><bdi dir="ltr">{docno}</bdi></Typography>
                <IconButton aria-label="סגירה" onClick={onClose}><CloseIcon /></IconButton>
            </Box>
            {err ? <Alert severity="error">{err}</Alert> : !t || t.docno !== docno ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                    <Chip size="small" color={STATE_COLOR[t.state] || 'default'} label={t.state_label} />
                    <Chip size="small" variant="outlined" label={`Priority: ${t.prio_status || '—'}`} />
                    {t.vip && <Chip size="small" color="warning" icon={<StarIcon />} label="VIP" />}
                    {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" />}
                </Box>
                <Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>{t.details || '—'}</Typography>
                <Field label="לקוח" value={t.company || <>{t.cust_des} <Chip size="small" variant="outlined" label="לקוח לא מקושר" /></>} />
                <Field label="מספר לקוח" value={<bdi dir="ltr">{t.custname}</bdi>} />
                <Field label="איש קשר" value={t.contact_name} />
                <Field label="טלפון" value={t.contact_phone && <bdi dir="ltr">{t.contact_phone}</bdi>} />
                <Field label="נפתחה" value={dt(t.started_at)} />
                <Field label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{t.technician_user ? ` (${t.technician_user})` : ''}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
                <Field label="סטטוס עודכן" value={dt(t.prio_status_at)} />
                <Field label="סוג שירות" value={t.service_type} />
                <Field label="חוזה ב-Priority" value={t.contract_no && <bdi dir="ltr">{t.contract_no}</bdi>} />
                <Field label="מספר סידורי" value={t.serial_no && <bdi dir="ltr">{t.serial_no}</bdi>} />
                <Divider sx={{ my: 1.5 }} />
                <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }}>ציר זמן</Typography>
                {t.events.map((e, i) => (
                    <Box key={i} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                        <Typography variant="body2" fontWeight={500}>{e.text}</Typography>
                        <Typography variant="caption" color="text.secondary">
                            {dt(e.at)}{'before' in e.data || 'after' in e.data ? ` · ${String(e.data.before ?? '—')} ← ${String(e.data.after ?? '—')}` : ''}
                        </Typography>
                    </Box>
                ))}
                <Alert severity="info" sx={{ mt: 2 }}>בשלב הזה הקריאות מוצגות לקריאה בלבד. העבודה על הקריאה (לקיחה, טיימר, תשובה ללקוח) תתווסף בשלבים הבאים.</Alert>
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
    const [page, setPage] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
    const open = params.get('t');
    const canSettings = checkPermission(user, 'service_calls.settings', 'read');

    useEffect(() => { const h = setTimeout(() => setQuery(q.trim()), 350); return () => clearTimeout(h); }, [q]);
    useEffect(() => { setPage(p => ({ ...p, page: 0 })); }, [query, state, active, vip, noTech]);
    const load = useCallback(async () => {
        setLoading(true);
        try {
            setData(await api.svcTickets({ q: query || undefined, state: state || undefined, active, vip: vip || undefined, no_technician: noTech || undefined, page: page.page, page_size: page.pageSize }));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }); } finally { setLoading(false); }
    }, [query, state, active, vip, noTech, page, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { const h = setInterval(load, 60000); return () => clearInterval(h); }, [load]);

    const columns = useMemo<GridColDef<SvcTicketRow>[]>(() => [
        { field: 'vip', headerName: '', width: 44, sortable: false, renderCell: p => (p.row.vip ? <Tooltip title="VIP"><StarIcon color="warning" fontSize="small" /></Tooltip> : null) },
        { field: 'docno', headerName: 'מספר', width: 120, sortable: false, renderCell: p => <bdi dir="ltr">{p.row.docno}</bdi> },
        { field: 'company', headerName: 'לקוח', flex: 1, minWidth: 160, sortable: false, valueGetter: (_v, r) => r.company || r.cust_des || r.custname },
        { field: 'details', headerName: 'נושא', flex: 1, minWidth: 160, sortable: false },
        { field: 'contact_name', headerName: 'איש קשר', width: 140, sortable: false },
        { field: 'state', headerName: 'מצב', width: 140, sortable: false, renderCell: p => <Chip size="small" color={STATE_COLOR[p.row.state] || 'default'} label={p.row.state_label} /> },
        { field: 'prio_status', headerName: 'סטטוס ב-Priority', width: 140, sortable: false },
        { field: 'prio_technician', headerName: 'טכנאי', width: 130, sortable: false, valueGetter: (_v, r) => (r.technician_assigned ? r.technician_user || r.prio_technician : 'לא שובץ') },
        { field: 'started_at', headerName: 'נפתחה', width: 140, sortable: false, valueGetter: (_v, r) => dt(r.started_at) },
    ], []);

    const states = data ? STATE_ORDER.filter(s => (data.by_state[s] || 0) > 0 || s === state) : [];
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-page">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>קריאות שירות</Typography>
                {data && <Chip size="small" color={data.sync_ok === false ? 'error' : 'default'} variant="outlined"
                    label={data.sync_ok === false ? 'הסנכרון האחרון נכשל' : `עודכן מ-Priority ${ago(data.synced_at)}`} data-testid="svc-freshness" />}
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
                    <Chip label="ללא טכנאי" color={noTech ? 'primary' : 'default'} variant={noTech ? 'filled' : 'outlined'} onClick={() => setNoTech(!noTech)} data-testid="svc-no-tech" />
                </Box>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5 }} data-testid="svc-states">
                    <Chip label={`הכול${data ? ` · ${Object.values(data.by_state).reduce((a, b) => a + b, 0)}` : ''}`} color={!state ? 'primary' : 'default'} onClick={() => setState('')} />
                    {data && states.map(s => (
                        <Chip key={s} label={`${data.states[s] || s} · ${data.by_state[s] || 0}`} color={state === s ? 'primary' : 'default'} variant={state === s ? 'filled' : 'outlined'}
                            onClick={() => setState(state === s ? '' : s)} />
                    ))}
                </Box>
            </Paper>
            <Paper variant="outlined" sx={{ borderRadius: 3, height: { xs: 520, md: 'calc(100vh - 300px)' }, minHeight: 420 }}>
                <DataGrid rows={data?.rows || []} columns={columns} getRowId={r => r.docno} loading={loading} rowCount={data?.total || 0}
                    paginationMode="server" paginationModel={page} onPaginationModelChange={setPage} pageSizeOptions={[25, 50, 100, 200]}
                    disableColumnMenu disableRowSelectionOnClick density="compact" onRowClick={p => setParams({ t: String(p.id) })}
                    localeText={heIL.components.MuiDataGrid.defaultProps.localeText} sx={{ border: 0, '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Paper>
            <Drawer anchor="left" open={!!open} onClose={() => setParams({})}>
                {open && <TicketCard docno={open} onClose={() => setParams({})} />}
            </Drawer>
        </Box>
    );
};

export default ServiceCallsPage;
