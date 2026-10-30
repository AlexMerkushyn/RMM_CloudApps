/** «סקירה» (the whole account at a glance) and «לקוחות» (all customers → one customer with its tabs). */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Autocomplete, Box, Button, ButtonBase, Card, CardActionArea, CardContent, Chip, CircularProgress, IconButton, InputAdornment, LinearProgress, Menu, MenuItem, Paper, Tab, Table, TableBody,
    TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, Assessment as ReportIcon, LinkOff as LinkOffIcon, OpenInNew, Search as SearchIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { AcrCustomer, AcrCustomerRow, AcrOverview } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { AlertsFeed, ArchivesTable, DevicesTable } from './AcrTables';
import { AcrTrends } from './AcrTrends';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { useSnackbar } from 'notistack';
import type { Company } from '../../api/client';
import { DeviceDrawer } from './DeviceDrawer';
import { PRESETS } from './reportPresets';
import { CustomerSwitcher, StatusChip } from './acrCommon';
import { STATUS, ago, bytes, dt, rememberCustomer } from './acrUtil';

const Kpi: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: string; onClick?: () => void }> = ({ label, value, sub, tone, onClick }) => {
    const body = (
        <CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
            <Typography variant="caption" color="text.secondary">{label}</Typography>
            <Typography variant="h5" fontWeight={700} color={tone}>{value}</Typography>
            {sub && <Typography variant="caption" color="text.secondary">{sub}</Typography>}
        </CardContent>
    );
    return <Card variant="outlined" sx={{ borderRadius: 3 }}>{onClick ? <CardActionArea onClick={onClick} sx={{ height: '100%' }}>{body}</CardActionArea> : body}</Card>;
};

const StatusBar: React.FC<{ counts: Record<string, number> }> = ({ counts }) => {
    const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
    const order = ['critical', 'error', 'warning', 'running', 'idle', 'no_policies_applied'];
    const color: Record<string, string> = { critical: '#c62828', error: '#e53935', warning: '#f9a825', running: '#0288d1', idle: '#2e7d32', no_policies_applied: '#9e9e9e' };
    return (
        <Box>
            <Box sx={{ display: 'flex', height: 18, borderRadius: 2, overflow: 'hidden', mb: 1 }}>
                {order.filter(k => counts[k]).map(k => <Box key={k} sx={{ width: `${100 * counts[k] / total}%`, bgcolor: color[k] }} title={`${STATUS[k]?.label || k}: ${counts[k]}`} />)}
            </Box>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                {order.filter(k => counts[k]).map(k => (
                    <Box key={k} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                        <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: color[k] }} />
                        <Typography variant="body2">{STATUS[k]?.label || k}: <b>{counts[k]}</b></Typography>
                    </Box>
                ))}
            </Box>
        </Box>
    );
};

export const AcrOverviewTab: React.FC = () => {
    const navigate = useNavigate();
    const [d, setD] = useState<AcrOverview | null>(null);
    const [err, setErr] = useState('');
    const [open, setOpen] = useState<string | null>(null);
    useEffect(() => { api.acrOverview().then(setD).catch(e => setErr(apiErrorText(e, 'שגיאה'))); }, []);
    if (err) return <Alert severity="error">{err}</Alert>;
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (!d.devices && !d.customers) return <Alert severity="info">אין עדיין נתונים — הפעילו סנכרון בלשונית «חיבור והגדרות».</Alert>;
    const bad = (d.by_status.critical || 0) + (d.by_status.error || 0);
    const storageTotal = Object.values(d.storage_by_type).reduce((a, b) => a + b, 0);
    const alerts = d.alerts_24h;
    return (
        <Box>
            {d.last_sync && <Typography variant="caption" color="text.secondary">סנכרון אחרון: {dt(d.last_sync.at)} ({d.last_sync.status})</Typography>}
            <Box sx={{ display: 'grid', gap: 1.5, my: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(3, 1fr)', lg: 'repeat(6, 1fr)' } }}>
                <Kpi label="לקוחות" value={d.customers} sub={`${d.partners} שותפים`} onClick={() => navigate('/acronis/customers')} />
                <Kpi label="מכשירים מוגנים" value={d.devices - d.unprotected} sub={`${d.unprotected} ללא תוכנית · ${d.workloads} עומסים בסה"כ`} onClick={() => navigate('/acronis/devices')} />
                <Kpi label="קריטי / שגיאה" value={bad} tone={bad ? 'error.main' : 'success.main'} sub={`${d.by_status.warning || 0} באזהרה`} onClick={() => navigate('/acronis/devices?status=critical,error')} />
                <Kpi label={`ללא גיבוי מוצלח ${d.stale_days}+ ימים`} value={d.stale} tone={d.stale ? 'warning.dark' : undefined} sub={`${d.offline} מכשירים מנותקים`} onClick={() => navigate('/acronis/devices?status=stale')} />
                <Kpi label="נפח בגיבוי" value={bytes(storageTotal)} sub={`${d.archives} ארכיונים · ${d.backups?.toLocaleString()} נקודות שחזור`} />
                <Kpi label="התראות 24 שעות" value={(alerts.critical || 0) + (alerts.error || 0) + (alerts.warning || 0)} tone={alerts.critical ? 'error.main' : undefined}
                    sub={`${alerts.critical || 0} קריטיות · ${alerts.information || 0} מידע`} onClick={() => navigate('/acronis/alerts')} />
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>מצב ההגנה ({d.devices} מחשבים ומכונות וירטואליות)</Typography>
                    <StatusBar counts={d.by_status} />
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2.5 }} gutterBottom>נפח לפי יעד</Typography>
                    {Object.entries(d.storage_by_type).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                        <Box key={k} sx={{ mb: 1 }}>
                            <Box sx={{ display: 'flex' }}><Typography variant="body2" sx={{ flex: 1 }}>{k}</Typography><Typography variant="body2" fontWeight={600}>{bytes(v)}</Typography></Box>
                            <LinearProgress variant="determinate" value={100 * v / (storageTotal || 1)} sx={{ height: 8, borderRadius: 4 }} />
                        </Box>
                    ))}
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>לקוחות עם בעיות</Typography>
                    <Table size="small"><TableHead><TableRow><TableCell>לקוח</TableCell><TableCell>קריטי</TableCell><TableCell>שגיאה</TableCell><TableCell>אזהרה</TableCell></TableRow></TableHead>
                        <TableBody>{d.problem_customers.map(c => (
                            <TableRow key={c.customer_uuid} hover sx={{ cursor: 'pointer' }} onClick={() => { rememberCustomer(c.customer_uuid); navigate(`/acronis/customers/${c.customer_uuid}`); }}>
                                <TableCell>{c.customer}</TableCell><TableCell sx={{ color: 'error.main', fontWeight: 700 }}>{c.critical || ''}</TableCell>
                                <TableCell sx={{ color: 'error.main' }}>{c.error || ''}</TableCell><TableCell sx={{ color: 'warning.dark' }}>{c.warning || ''}</TableCell>
                            </TableRow>))}</TableBody></Table>
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>מכשירים במצב קריטי — הכי הרבה זמן בלי גיבוי</Typography>
                    <Table size="small"><TableBody>{d.worst_devices.map(x => (
                        <TableRow key={x.resource_id} hover sx={{ cursor: 'pointer' }} onClick={() => setOpen(x.resource_id)}>
                            <TableCell><b>{x.name}</b><Typography variant="caption" display="block" color="text.secondary">{x.customer}</Typography></TableCell>
                            <TableCell><StatusChip status={x.status} /></TableCell>
                            <TableCell>{x.last_success ? ago(x.last_success) : 'אף פעם'}</TableCell>
                        </TableRow>))}</TableBody></Table>
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>הלקוחות עם הנפח הגדול ביותר</Typography>
                    {d.top_storage.map(c => (
                        <Box key={c.customer_uuid} sx={{ mb: 1, cursor: 'pointer' }} onClick={() => navigate(`/acronis/customers/${c.customer_uuid}`)}>
                            <Box sx={{ display: 'flex' }}><Typography variant="body2" sx={{ flex: 1 }}>{c.customer}</Typography><Typography variant="body2" fontWeight={600}>{bytes(c.size)}</Typography></Box>
                            <LinearProgress variant="determinate" color="secondary" value={100 * c.size / (d.top_storage[0]?.size || 1)} sx={{ height: 6, borderRadius: 3 }} />
                        </Box>
                    ))}
                </Paper>
            </Box>
            <Typography variant="h6" fontWeight={700} sx={{ mt: 3, mb: 1 }}>מגמות</Typography>
            <AcrTrends />
            <DeviceDrawer id={open} onClose={() => setOpen(null)} />
        </Box>
    );
};

export const AcrCustomersTab: React.FC<{ uid?: string; back?: React.ReactNode }> = ({ uid, back }) => {
    const navigate = useNavigate();
    const [rows, setRows] = useState<AcrCustomerRow[] | null>(null);
    const [q, setQ] = useState('');
    const [onlyBad, setOnlyBad] = useState(false);
    useEffect(() => { api.acrCustomers().then(setRows).catch(() => setRows([])); }, []);
    const go = (id: string | null) => { if (id) { rememberCustomer(id); navigate(`/acronis/customers/${id}`); } else navigate('/acronis/customers'); };
    const list = useMemo(() => (rows || []).filter(r => r.kind === 'customer'
        && (!onlyBad || (r.critical || 0) + (r.error || 0) > 0) && (!q.trim() || `${r.name} ${r.path}`.toLowerCase().includes(q.trim().toLowerCase()))), [rows, q, onlyBad]);
    if (!rows) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (uid) return (
        <Box>
            <Box sx={{ mb: 2, display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>{back}<CustomerSwitcher customers={rows} value={uid} onChange={go} width={420} /></Box>
            <CustomerView key={uid} uid={uid} row={rows.find(r => r.uuid === uid)} />
        </Box>
    );
    const columns: GridColDef<AcrCustomerRow>[] = [
        { field: 'name', headerName: 'לקוח', flex: 1, minWidth: 200, renderCell: p => (
            <Box sx={{ lineHeight: 1.2, py: 0.5 }}><Typography variant="body2" fontWeight={600} noWrap>{p.row.name}{p.row.no_access && <Chip size="small" label="אין גישה" sx={{ mx: 1 }} />}{p.row.enabled === false && <Chip size="small" label="מושבת" sx={{ mx: 1 }} />}</Typography>
                {p.row.path && p.row.path.split(' / ').length > 2 && <Typography variant="caption" color="text.secondary" noWrap>{p.row.path}</Typography>}</Box>) },
        { field: 'devices', headerName: 'מכשירים', width: 95, type: 'number' },
        { field: 'critical', headerName: 'קריטי', width: 80, type: 'number', renderCell: p => <b style={{ color: p.row.critical ? '#c62828' : undefined }}>{p.row.critical || ''}</b> },
        { field: 'error', headerName: 'שגיאה', width: 80, type: 'number', renderCell: p => <span style={{ color: p.row.error ? '#e53935' : undefined }}>{p.row.error || ''}</span> },
        { field: 'warning', headerName: 'אזהרה', width: 80, type: 'number', renderCell: p => <span style={{ color: p.row.warning ? '#b26a00' : undefined }}>{p.row.warning || ''}</span> },
        { field: 'ok', headerName: 'תקין', width: 70, type: 'number' },
        { field: 'last_success', headerName: 'גיבוי מוצלח אחרון', width: 150, type: 'dateTime', valueGetter: (_v, r) => (r.last_success ? new Date(r.last_success) : null), renderCell: p => (p.row.last_success ? ago(p.row.last_success) : '—') },
        { field: 'storage', headerName: 'נפח בגיבוי', width: 110, type: 'number', renderCell: p => bytes(p.row.storage) },
        { field: 'alerts_7d', headerName: 'התראות 7 ימים', width: 120, type: 'number' },
    ];
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1.5, mb: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                <CustomerSwitcher customers={rows} value={null} onChange={go} width={360} />
                <TextField size="small" placeholder="סינון הטבלה…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 240 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <Chip label="רק עם בעיות" color={onlyBad ? 'error' : 'default'} variant={onlyBad ? 'filled' : 'outlined'} onClick={() => setOnlyBad(!onlyBad)} />
                <Typography variant="body2" color="text.secondary">{list.length} לקוחות</Typography>
            </Box>
            <Box sx={{ height: 'calc(100vh - 320px)' }}>
                <DataGrid rows={list} columns={columns} getRowId={r => r.uuid} density="compact" rowHeight={46} localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    onRowClick={p => go(String(p.id))} disableRowSelectionOnClick initialState={{ sorting: { sortModel: [{ field: 'critical', sort: 'desc' }] } }}
                    sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Box>
        </Box>
    );
};

/** Which portal company this Acronis customer is (its «תיק לקוח» then shows an Acronis tab). */
const CompanyLink: React.FC<{ uid: string }> = ({ uid }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'acronis.settings', 'write');
    const [companies, setCompanies] = useState<Company[]>([]);
    const [linked, setLinked] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const load = () => api.acrLinks().then(ls => {
        setLinked(ls.find(l => l.tenant_uuid === uid)?.company_id || null);
    }).catch(() => undefined);
    useEffect(() => {
        load();
        api.getCompanies().then(setCompanies).catch(() => undefined);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [uid]);
    const current = companies.find(c => c.id === linked) || null;
    const save = async (companyId: string | null) => {
        setBusy(true);
        try {
            // a company may have several Acronis customers (owner 2026-10-30); a customer belongs to one company — another only after cancelling (2026-10-21)
            if (!companyId && linked) await api.acrUnlink(linked, uid);
            if (companyId) await api.acrSetLink(companyId, uid);
            setLinked(companyId);
            enqueueSnackbar(companyId ? 'השיוך נשמר — בתיק הלקוח תופיע לשונית Acronis' : 'השיוך הוסר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2, display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }} data-testid="acr-link">
            <Typography fontWeight={700}>חברה בפורטל:</Typography>
            {canWrite && !current ? (
                <Autocomplete size="small" sx={{ width: 320 }} options={companies} value={null} getOptionLabel={c => c.name} disabled={busy}
                    onChange={(_, v) => v && save(v.id)} renderInput={p => <TextField {...p} placeholder="בחירת חברה…" />} />
            ) : <Typography>{current ? current.name : 'לא משויך'}</Typography>}
            {canWrite && current && <Button size="small" color="error" disabled={busy} data-testid="acr-unlink"
                onClick={() => window.confirm(`לבטל את השיוך ל«${current.name}»?`) && save(null)}>ביטול השיוך</Button>}
            {current && <Button size="small" href={`/portfolio/${current.id}/acronis`}>לתיק הלקוח</Button>}
            <Typography variant="caption" color="text.secondary">השיוך נשמר בפורטל בלבד; ב-Acronis לא משתנה דבר.</Typography>
        </Paper>
    );
};

const USAGE_LABEL: Record<string, string> = {
    storage: 'אחסון בענן', workstations: 'תחנות עבודה', servers: 'שרתים', vms: 'מכונות וירטואליות', mailboxes: 'תיבות דואר',
    local_storage: 'אחסון מקומי', c2c_storage: 'אחסון M365/Google', mobiles: 'מכשירים ניידים', websites: 'אתרים', nas: 'NAS',
};

/** Reports that make sense for one customer — open «דוחות» with the preset and this customer chosen. */
const CUSTOMER_REPORTS = ['full_status', 'stale', 'failed', 'unprotected', 'archives_old', 'usage', 'alerts_critical', 'inventory'];

const CustomerReportButton: React.FC<{ uid: string }> = ({ uid }) => {
    const { user } = useAuth();
    const navigate = useNavigate();
    const [el, setEl] = useState<HTMLElement | null>(null);
    if (!checkPermission(user, 'acronis.reports', 'read')) return null;
    return (
        <>
            <Button size="small" variant="outlined" startIcon={<ReportIcon />} onClick={e => setEl(e.currentTarget)} data-testid="acr-customer-report">דוח ללקוח</Button>
            <Menu open={!!el} anchorEl={el} onClose={() => setEl(null)}>
                {CUSTOMER_REPORTS.map(k => PRESETS.find(p => p.key === k)).filter(Boolean).map(p => (
                    <MenuItem key={p!.key} onClick={() => navigate(`/acronis/reports?preset=${p!.key}&customer=${uid}`)}>{p!.name}</MenuItem>
                ))}
            </Menu>
        </>
    );
};

/** The customer's name opens the Acronis management portal at this customer — on the data center its data comes from;
 * several connections → a menu to pick one (2026-10-10). Nothing changes in Acronis; the portal only opens a link. */
const ConsoleLink: React.FC<{ name: string; consoles: { connection_id: number; name: string; url: string; datacenter: string }[] }> = ({ name, consoles }) => {
    const [el, setEl] = useState<HTMLElement | null>(null);
    const sx = { color: 'inherit', textDecoration: 'none', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 0.5,
        '&:hover': { color: 'primary.main', textDecoration: 'underline' } };
    if (!consoles.length) return <Typography variant="h5" fontWeight={700}>{name}</Typography>;
    if (consoles.length === 1) return (
        <Tooltip title={`פתיחה במסוף הניהול של Acronis (${consoles[0].datacenter})`}>
            <Typography component="a" href={consoles[0].url} target="_blank" rel="noreferrer" variant="h5" fontWeight={700} sx={sx} data-testid="acr-console-link">
                {name}<OpenInNew sx={{ fontSize: 18, opacity: 0.6 }} />
            </Typography>
        </Tooltip>
    );
    return (
        <>
            <Tooltip title="הלקוח מגיע מכמה שרתים של Acronis — בחרו איזה לפתוח">
                <ButtonBase onClick={e => setEl(e.currentTarget)} data-testid="acr-console-link" sx={sx}>      {/* not a plain <button> (index.css) */}
                    <Typography component="span" variant="h5" fontWeight={700}>{name}</Typography><OpenInNew sx={{ fontSize: 18, opacity: 0.6 }} />
                </ButtonBase>
            </Tooltip>
            <Menu open={!!el} anchorEl={el} onClose={() => setEl(null)}>
                <MenuItem disabled sx={{ opacity: '1 !important', fontSize: 13 }}>באיזה שרת לפתוח?</MenuItem>
                {consoles.map(c => (
                    <MenuItem key={c.connection_id} component="a" href={c.url} target="_blank" rel="noreferrer" onClick={() => setEl(null)}>
                        <Box><Typography variant="body2" fontWeight={600}>{c.name}</Typography><Typography variant="caption" color="text.secondary" dir="ltr">{c.datacenter}</Typography></Box>
                    </MenuItem>
                ))}
            </Menu>
        </>
    );
};

export const CustomerView: React.FC<{ uid: string; row?: AcrCustomerRow; embedded?: boolean }> = ({ uid, row, embedded = false }) => {
    const [c, setC] = useState<AcrCustomer | null>(null);
    const [tab, setTab] = useState(0);
    useEffect(() => { api.acrCustomer(uid).then(setC).catch(() => undefined); }, [uid]);
    if (!c) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const contact = (c.info?.contact || {}) as Record<string, string>;
    const vaultTotal = c.vaults.reduce((s, v) => s + (v.occupied || 0), 0);
    return (
        <Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                <ConsoleLink name={c.name} consoles={c.consoles || []} />
                {c.enabled === false && <Chip label="מושבת" />}
                {row?.no_access && <Chip color="warning" label="הלקוח חסם גישה של השותף — נתוני גיבוי לא זמינים" />}
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{c.path}</Typography>
                <CustomerReportButton uid={uid} />
            </Box>
            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(5, 1fr)' } }}>
                <Kpi label="מכשירים" value={row?.devices ?? 0} sub={`${row?.ok ?? 0} תקינים`} />
                <Kpi label="קריטי / שגיאה" value={(row?.critical || 0) + (row?.error || 0)} tone={(row?.critical || row?.error) ? 'error.main' : 'success.main'} sub={`${row?.warning || 0} באזהרה`} />
                <Kpi label="גיבוי מוצלח אחרון" value={row?.last_success ? ago(row.last_success) : '—'} sub={dt(row?.last_success)} />
                <Kpi label="נפח בכספות" value={bytes(vaultTotal)} sub={`${c.vaults.length} כספות`} />
                <Kpi label="התראות 7 ימים" value={row?.alerts_7d ?? 0} />
            </Box>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }} variant="scrollable">
                <Tab label="מכשירים" /><Tab label="גיבויים" /><Tab label="כספות ושימוש" /><Tab label="התראות" /><Tab label="מגמות" /><Tab label="פרטים" />
            </Tabs>
            {tab === 0 && <DevicesTable customer={uid} showCustomer={false} height="calc(100vh - 470px)" />}
            {tab === 1 && <ArchivesTable customer={uid} height="calc(100vh - 480px)" />}
            {tab === 2 && (
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '3fr 2fr' } }}>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>כספות (יעדי גיבוי)</Typography>
                        <Table size="small"><TableHead><TableRow><TableCell>כספת</TableCell><TableCell>יעד</TableCell><TableCell>תפוס</TableCell><TableCell>מקורי</TableCell><TableCell>ארכיונים</TableCell><TableCell>נקודות</TableCell><TableCell>גיבוי אחרון</TableCell></TableRow></TableHead>
                            <TableBody>{c.vaults.map(v => (
                                <TableRow key={v.id}><TableCell>{v.name}<Typography variant="caption" display="block" color="text.secondary">{v.unit}</Typography></TableCell>
                                    <TableCell>{v.storage_type}</TableCell><TableCell>{bytes(v.occupied)}</TableCell><TableCell>{bytes(v.original)}</TableCell>
                                    <TableCell>{v.archives}</TableCell><TableCell>{v.backups}</TableCell><TableCell>{dt(v.last_backup)}</TableCell></TableRow>))}
                            </TableBody></Table>
                        {!c.vaults.length && <Typography variant="body2" color="text.secondary">אין כספות</Typography>}
                    </Paper>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>שימוש ומכסות (החודש)</Typography>
                        <Table size="small"><TableBody>{c.usages.filter(u => u.value || u.quota).map((u, i) => (
                            <TableRow key={i}><TableCell>{USAGE_LABEL[u.usage_name || ''] || u.usage_name || u.name}<Typography variant="caption" display="block" color="text.secondary">{u.edition}</Typography></TableCell>
                                <TableCell>{u.unit === 'bytes' ? bytes(u.value) : u.value}{u.quota ? ` / ${u.unit === 'bytes' ? bytes(u.quota) : u.quota}` : ''}</TableCell></TableRow>))}
                        </TableBody></Table>
                    </Paper>
                </Box>
            )}
            {tab === 3 && <AlertsFeed customer={uid} height="calc(100vh - 520px)" />}
            {tab === 4 && <AcrTrends customer={uid} />}
            {tab === 5 && !embedded && <CompanyLink uid={uid} />}
            {tab === 5 && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Table size="small"><TableBody>
                        {([['שם', c.name], ['נתיב', c.path], ['איש קשר', [contact.firstname, contact.lastname].filter(Boolean).join(' ')], ['דוא"ל', contact.email],
                           ['טלפון', contact.phone], ['כתובת', [contact.address1, contact.city, contact.country].filter(Boolean).join(', ')],
                           ['מצב תמחור', c.info?.pricing_mode as string], ['MFA', c.info?.mfa_status as string], ['נוצר', dt(c.info?.created_at as string)],
                           ['יחידות', c.units.map(u => u.name).join(', ')], ['מזהה', c.uuid]] as [string, string][]).filter(([, v]) => v).map(([k, v]) => (
                            <TableRow key={k}><TableCell sx={{ color: 'text.secondary', width: 160 }}>{k}</TableCell><TableCell><bdi>{v}</bdi></TableCell></TableRow>))}
                    </TableBody></Table>
                </Paper>
            )}
        </Box>
    );
};

/** «תיק לקוח» → Acronis: the linked Acronis customer of a portal company (link it here when it isn't yet). */
/** «תיק לקוח» → Acronis: a card for every Acronis customer linked to the company (like the firewalls' / Microsoft 365 cards); the chosen one with its own tabs. */
export const PortfolioAcronis: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [link, setLink] = useState<{ linked: boolean; tenants: { tenant_uuid: string; tenant: string | null }[] } | null>(null);
    const [rows, setRows] = useState<AcrCustomerRow[]>([]);
    const [adding, setAdding] = useState(false);
    const canWrite = checkPermission(user, 'acronis.settings', 'write') || checkPermission(user, 'portfolio.acronis', 'write');
    const load = useCallback(() => api.acrLinkOfCompany(companyId).then(r => setLink({ linked: r.linked, tenants: r.tenants || [] })).catch(() => setLink({ linked: false, tenants: [] })), [companyId]);
    useEffect(() => {
        load();
        api.acrCustomers().then(setRows).catch(() => undefined);
    }, [companyId, load]);
    if (!link) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    // an Acronis customer belongs to one company only (owner 2026-10-21): the server answers 409 for one linked elsewhere
    const add = async (uid: string | null) => {
        if (!uid) return;
        try { await api.acrSetLink(companyId, uid); await load(); setAdding(false); setParams(p => { const n = new URLSearchParams(p); n.set('account', uid); return n; }, { replace: true }); enqueueSnackbar('השיוך נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); }
    };
    const remove = async (uid: string, name: string) => {
        if (!window.confirm(`לבטל את השיוך של «${name}» לחברה? ב-Acronis לא משתנה דבר.`)) return;
        try { await api.acrUnlink(companyId, uid); await load(); enqueueSnackbar('השיוך הוסר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const linkedIds = new Set(link.tenants.map(t => t.tenant_uuid));
    const picker = (
        <CustomerSwitcher customers={rows.filter(r => !linkedIds.has(r.uuid))} value={null} label="שיוך ללקוח Acronis" width={420} onChange={add} />
    );
    if (!link.linked || !link.tenants.length) return (
        <Box sx={{ p: 2 }}>
            <Alert severity="info" sx={{ mb: 2 }}>החברה עדיין לא משויכת ללקוח ב-Acronis. אפשר לשייך כמה חשבונות — לכל אחד כרטיס ולשוניות משלו.</Alert>
            {canWrite && picker}
        </Box>
    );
    const wanted = params.get('account');
    const sel = link.tenants.find(t => t.tenant_uuid === wanted) || link.tenants[0];
    return (
        <Box sx={{ p: { xs: 1, md: 2 } }} data-testid="acr-portfolio">
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'stretch', mb: 2 }} data-testid="acr-accounts">
                {link.tenants.map(t => {
                    const row = rows.find(r => r.uuid === t.tenant_uuid);
                    const name = row?.name || t.tenant || t.tenant_uuid;
                    const on = t.tenant_uuid === sel.tenant_uuid;
                    const bad = (row?.error || 0) + (row?.critical || 0);
                    return (
                        <Paper key={t.tenant_uuid} variant="outlined" data-testid="acr-account-card" data-selected={on}
                            onClick={() => setParams(p => { const n = new URLSearchParams(p); n.set('account', t.tenant_uuid); return n; }, { replace: true })}
                            sx={{ p: 1.5, borderRadius: 3, cursor: 'pointer', minWidth: 240, borderColor: on ? 'primary.main' : undefined, borderWidth: on ? 2 : 1 }}>
                            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography fontWeight={700} noWrap data-testid="acr-account-name">{name}</Typography>
                                    <Typography variant="caption" color="text.secondary">
                                        {row?.devices != null ? `${row.devices} מכשירים` : ''}{row?.last_success ? ` · גיבוי אחרון ${ago(row.last_success)}` : ''}
                                    </Typography>
                                </Box>
                                {canWrite && <Tooltip title="ביטול השיוך של החשבון לחברה (רק בפורטל)">
                                    <IconButton size="small" aria-label="ביטול השיוך" data-testid="acr-account-unlink" onClick={e => { e.stopPropagation(); remove(t.tenant_uuid, name); }}><LinkOffIcon fontSize="small" /></IconButton>
                                </Tooltip>}
                            </Box>
                            <Box sx={{ display: 'flex', gap: 0.75, mt: 0.5, flexWrap: 'wrap' }}>
                                {row?.no_access && <Chip size="small" color="warning" variant="outlined" label="הלקוח חסם גישה" />}
                                {bad > 0 ? <Chip size="small" color="error" label={`${bad} בעיות`} /> : row?.devices ? <Chip size="small" color="success" variant="outlined" label="תקין" /> : null}
                                {(row?.alerts_7d || 0) > 0 && <Chip size="small" variant="outlined" label={`${row?.alerts_7d} התראות (7 ימים)`} />}
                            </Box>
                        </Paper>
                    );
                })}
                {canWrite && (adding ? (
                    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, display: 'flex', alignItems: 'center', gap: 1 }} data-testid="acr-add-picker">
                        {picker}<Button size="small" onClick={() => setAdding(false)}>ביטול</Button>
                    </Paper>
                ) : (
                    <Tooltip title="חשבון Acronis נוסף של החברה — עם כרטיס ולשוניות משלו. חשבון אפשר לשייך לחברה אחת בלבד">
                        <Button variant="outlined" startIcon={<AddIcon />} onClick={() => setAdding(true)} data-testid="acr-add-account" sx={{ minWidth: 200 }}>הוספת חשבון Acronis</Button>
                    </Tooltip>
                ))}
            </Box>
            <CustomerView key={sel.tenant_uuid} uid={sel.tenant_uuid} row={rows.find(r => r.uuid === sel.tenant_uuid)} embedded />
        </Box>
    );
};
