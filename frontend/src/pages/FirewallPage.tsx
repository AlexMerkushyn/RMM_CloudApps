import React, { useEffect, useMemo, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Alert, Box, Button, Card, CardContent, Chip, InputAdornment, Tab, Tabs, TextField, Typography } from '@mui/material';
import { ArrowForward as BackIcon, Search as SearchIcon, Security as FwIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import type { FwAdvisory, FwDevice, FwOverview, FwUpdatesShort } from '../types/firewall';
import { FwCompanyView } from '../components/Firewall/FwCompanyView';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { ago, dt } from '../components/M365/m365Util';

/**
 * Firewalls of the customers — FortiGate (docs/FIREWALL.md): every FortiGate (model, firmware, reporting, VPN, checks,
 * licences), the companies (connect = token + FortiOS block), one company with its devices. The FortiGate pushes by itself.
 */
const Stat: React.FC<{ label: string; value: React.ReactNode; tone?: string }> = ({ label, value, tone }) => (
    <Card variant="outlined" sx={{ borderRadius: 3 }}><CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
        <Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="h5" fontWeight={700} color={tone}>{value}</Typography>
    </CardContent></Card>
);

const Devices: React.FC = () => {
    const navigate = useNavigate();
    const [d, setD] = useState<FwOverview | null>(null);
    const [q, setQ] = useState('');
    useEffect(() => { api.fwOverview().then(setD).catch(() => undefined); }, []);
    const rows = useMemo(() => (d?.devices || []).filter(x => !q.trim() || `${x.company} ${x.name} ${x.hostname} ${x.model} ${x.serial} ${x.version}`.toLowerCase().includes(q.trim().toLowerCase())), [d, q]);
    const columns: GridColDef<FwDevice>[] = [
        { field: 'company', headerName: 'לקוח', flex: 1, minWidth: 150 },
        { field: 'name', headerName: 'שם', flex: 1, minWidth: 140 },
        { field: 'model', headerName: 'דגם', width: 150 },
        { field: 'version', headerName: 'קושחה', width: 110, renderCell: p => <b dir="ltr">v{p.row.version}</b> },
        { field: 'firmware', headerName: 'פגיעויות', width: 150, sortable: true, valueGetter: (_v, r) => (r.firmware?.exploited || 0) * 1000 + (r.firmware?.count || 0),
            renderCell: p => { const f = p.row.firmware; if (!f) return '—';
                return f.count ? <Chip size="small" color={f.exploited || f.critical ? 'error' : 'warning'} label={`${f.count}${f.exploited ? ` · ${f.exploited} מנוצלות` : ''}`} />
                    : <Chip size="small" color="success" variant="outlined" label="אין ידועות" />; } },
        { field: 'updates', headerName: 'עדכון מומלץ', width: 130, valueGetter: (_v, r) => (r.updates as FwUpdatesShort | undefined)?.recommended || '',
            renderCell: p => { const u = p.row.updates as FwUpdatesShort | undefined; if (!u?.recommended) return '—';
                return u.update ? <Chip size="small" color="warning" label={<span dir="ltr">→ {u.recommended}</span>} /> : <Chip size="small" color="success" variant="outlined" label="מעודכן" />; } },
        { field: 'online', headerName: 'מדווח', width: 110, renderCell: p => <Chip size="small" label={p.row.online ? 'כן' : 'לא'} color={p.row.online ? 'success' : 'warning'} variant="outlined" /> },
        { field: 'vpn_down', headerName: 'VPN למטה', width: 100, type: 'number', renderCell: p => (p.row.vpn_down ? <b style={{ color: '#c62828' }}>{p.row.vpn_down}</b> : `0/${p.row.vpn_total}`) },
        { field: 'checks_high', headerName: 'בעיות אבטחה', width: 120, type: 'number', renderCell: p => (p.row.checks_high ? <Chip size="small" color="error" label={p.row.checks_high} /> : p.row.checks) },
        { field: 'license_next', headerName: 'רישיון קרוב', width: 130, valueGetter: (_v, r) => (r.license_next ? new Date(r.license_next).toLocaleDateString('he-IL') : '—') },
        { field: 'last_status_at', headerName: 'דיווח אחרון', width: 140, valueGetter: (_v, r) => (r.last_status_at ? ago(r.last_status_at) : '—') },
        { field: 'serial', headerName: 'מספר סידורי', width: 160 },
    ];
    if (!d) return null;
    return (
        <Box>
            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(7, 1fr)' } }}>
                <Stat label="פיירוולים" value={d.totals.devices} /><Stat label="מדווחים" value={d.totals.online} tone={d.totals.online < d.totals.devices ? 'warning.dark' : undefined} />
                <Stat label="לקוחות" value={d.totals.companies} /><Stat label="מנהרות VPN למטה" value={d.totals.vpn_down} tone={d.totals.vpn_down ? 'error.main' : undefined} />
                <Stat label="בעיות אבטחה חמורות" value={d.totals.checks_high} tone={d.totals.checks_high ? 'error.main' : undefined} />
                <Stat label="קושחה פגיעה" value={d.totals.vulnerable ?? 0} tone={d.totals.exploited ? 'error.main' : d.totals.vulnerable ? 'warning.dark' : undefined} />
                <Stat label="עדכון קושחה מומלץ" value={d.totals.updates ?? 0} tone={d.totals.updates ? 'warning.dark' : undefined} />
            </Box>
            {!d.devices.length && <Alert severity="info" sx={{ mb: 2 }}>עוד לא דיווח אף FortiGate. בלשונית «חברות» בוחרים חברה ← «חיבור FortiGate».</Alert>}
            <TextField size="small" placeholder="חיפוש…" value={q} onChange={e => setQ(e.target.value)} sx={{ mb: 1, width: 280 }}
                InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
            <Box sx={{ height: 'calc(100vh - 430px)', minHeight: 320 }}>
                <DataGrid rows={rows} columns={columns} density="compact" disableRowSelectionOnClick localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    onRowClick={p => navigate(`/firewall/companies/${p.row.company_id}`)} sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Box>
            {d.events.length > 0 && <Box sx={{ mt: 2 }}><Typography variant="subtitle1" fontWeight={700}>אירועים (7 ימים)</Typography>
                {d.events.slice(0, 15).map(e => <Typography key={e.id} variant="body2">{dt(e.received_at)} · {e.company} · {e.title}</Typography>)}</Box>}
        </Box>
    );
};

const Advisories: React.FC = () => {
    const navigate = useNavigate();
    const [d, setD] = useState<{ advisories: FwAdvisory[]; refreshed_at: string | null; error: string | null } | null>(null);
    const [only, setOnly] = useState(true);
    useEffect(() => { api.fwAdvisories().then(setD).catch(() => undefined); }, []);
    if (!d) return null;
    const rows = d.advisories.filter(a => !only || a.devices.length);
    return (
        <Box data-testid="fw-advisories">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1, flexWrap: 'wrap' }}>
                <Chip label="רק כאלה שנוגעים לפיירוולים שלנו" color={only ? 'primary' : 'default'} variant={only ? 'filled' : 'outlined'} onClick={() => setOnly(!only)} />
                <Typography variant="body2" color="text.secondary">{d.advisories.length} עלונים של FortiOS · עודכן {d.refreshed_at ? ago(d.refreshed_at) : 'עוד לא'}</Typography>
                {d.error && <Alert severity="warning" sx={{ py: 0 }}>{d.error}</Alert>}
            </Box>
            {!rows.length ? <Alert severity="success">אין עלונים שנוגעים לגרסאות של הפיירוולים 👍</Alert> : rows.map(a => (
                <Card key={a.id} variant="outlined" sx={{ borderRadius: 3, mb: 1 }}><CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Chip size="small" label={`CVSS ${a.cvss ?? '—'}`} color={Number(a.cvss) >= 9 ? 'error' : Number(a.cvss) >= 7 ? 'warning' : 'default'} />
                        {a.exploited && <Chip size="small" color="error" label="מנוצל בפועל (CISA)" />}
                        <a href={a.url || '#'} target="_blank" rel="noreferrer" dir="ltr">{a.id}</a>
                        <Typography variant="body2" dir="ltr" sx={{ flex: 1 }}>{a.title}</Typography>
                        <Typography variant="caption" color="text.secondary">{a.published ? new Date(a.published).toLocaleDateString('he-IL') : ''}</Typography>
                    </Box>
                    <Typography variant="caption" color="text.secondary" display="block" dir="ltr" sx={{ textAlign: 'start' }}>
                        affected: {a.affected.join(', ')} · fix: {Object.entries(a.fixed).map(([b, v]) => `${b} → ${v === 'migrate' ? 'migrate' : v}`).join(', ')}
                    </Typography>
                    {a.devices.length > 0 && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }}>
                        {a.devices.map(x => <Chip key={x.id} size="small" variant="outlined" label={`${x.company} · ${x.name} · v${x.version}`} onClick={() => navigate(`/firewall/companies/${x.company_id}`)} />)}
                    </Box>}
                </CardContent></Card>
            ))}
        </Box>
    );
};

const Companies: React.FC = () => {
    const navigate = useNavigate();
    const [rows, setRows] = useState<{ company_id: string; company: string; token_set: boolean; last_push_at: string | null; devices: number }[]>([]);
    const [q, setQ] = useState('');
    useEffect(() => { api.fwCompanies().then(setRows).catch(() => undefined); }, []);
    const shown = rows.filter(r => !q.trim() || r.company.toLowerCase().includes(q.trim().toLowerCase()));
    return (
        <Box>
            <TextField size="small" placeholder="חיפוש חברה…" value={q} onChange={e => setQ(e.target.value)} sx={{ mb: 1, width: 280 }} />
            <Box sx={{ height: 'calc(100vh - 330px)', minHeight: 320 }}>
                <DataGrid rows={shown} getRowId={r => r.company_id} density="compact" disableRowSelectionOnClick localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    onRowClick={p => navigate(`/firewall/companies/${p.id}`)} sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' } }}
                    columns={[
                        { field: 'company', headerName: 'חברה', flex: 1 },
                        { field: 'token_set', headerName: 'מחובר', width: 120, renderCell: p => (p.row.token_set ? <Chip size="small" color="success" label="כן" variant="outlined" /> : <Chip size="small" label="לא" />) },
                        { field: 'devices', headerName: 'פיירוולים', width: 100, type: 'number' },
                        { field: 'last_push_at', headerName: 'דיווח אחרון', width: 160, valueGetter: (_v, r) => (r.last_push_at ? ago(r.last_push_at) : '—') },
                    ]} />
            </Box>
        </Box>
    );
};

const FirewallPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const params = useParams();
    const canView = checkPermission(user, 'firewall.view', 'read');
    const tabs = [{ path: '/firewall', label: 'פיירוולים' }, { path: '/firewall/advisories', label: 'פגיעויות FortiOS' }, { path: '/firewall/companies', label: 'חברות' }];
    const clean = pathname.replace(/\/$/, '');
    const companyId = params['*']?.startsWith('companies/') ? params['*'].split('/')[1] : undefined;
    if (!canView) return <Navigate to="/" replace />;
    if (companyId) return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Button component={Link} to="/firewall/companies" size="small" startIcon={<BackIcon />} sx={{ mb: 1 }}>כל החברות</Button>
            <FwCompanyView key={companyId} companyId={companyId} />
        </Box>
    );
    const current = tabs.find(t => t.path === clean) ? clean : '/firewall';
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <FwIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>פיירוולים</Typography>
                    <Typography variant="body2" color="text.secondary">FortiGate של הלקוחות: דגם, קושחה, רישיונות, VPN, בדיקות אבטחה וגיבויי תצורה — ה-FortiGate מדווח בעצמו, הפורטל לא מתחבר אליו</Typography>
                </Box>
                {checkPermission(user, 'firewall.settings', 'read') && <ModuleSettingsLink module="firewall" />}
            </Box>
            <Tabs value={current} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current === '/firewall' && <Devices />}
            {current === '/firewall/companies' && <Companies />}
            {current === '/firewall/advisories' && <Advisories />}
        </Box>
    );
};

export default FirewallPage;
