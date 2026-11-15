/**
 * Acronis Cyber Protect Cloud — read-only integration (docs/acronis/). Stage 1: connection, tenant tree,
 * API explorer (Creator, GET only) and the log of every request sent to Acronis.
 * Nothing is ever changed in Acronis: the backend client sends only GET (+ the token request).
 */
import React, { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, InputAdornment, MenuItem, Paper, Tab, Tabs, TextField, Typography,
} from '@mui/material';
import { ArrowForward as BackIcon, Shield as BrandIcon } from '@mui/icons-material';
import { api, type AcrConnection } from '../api/client';
import { AcrCustomersTab, AcrOverviewTab } from '../components/Acronis/AcrMonitor';
import { AlertsFeed, DevicesTable } from '../components/Acronis/AcrTables';
import { AcrReportsTab } from '../components/Acronis/AcrReports';
import { AcrBillingTab } from '../components/Acronis/AcrBilling';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { apiErrorText } from '../utils/passwords';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';


const ExplorerTab: React.FC = () => {
    const [path, setPath] = useState('/api/2/clients/');
    const [scope, setScope] = useState('');
    const [busy, setBusy] = useState(false);
    const [res, setRes] = useState<{ ok: boolean; data: unknown; status?: number; error?: string } | null>(null);
    const [conns, setConns] = useState<AcrConnection[]>([]);
    const [conn, setConn] = useState<number | ''>('');
    useEffect(() => { api.acrConnections().then(setConns).catch(() => undefined); }, []);
    const run = async () => {
        setBusy(true);
        setRes(null);
        try { setRes(await api.acrExplore(path.trim(), scope.trim() || undefined, conn || undefined)); }
        catch (e) { setRes({ ok: false, data: null, error: apiErrorText(e, 'הבקשה נכשלה') }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5 }}>
            <Alert severity="warning" sx={{ mb: 2 }}>חוקר API ל-Creator בלבד: שולח <b>GET</b> בלבד לנתיב /api/... של Acronis. אי אפשר לשנות כלום — פעולות אחרות חסומות.</Alert>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                <TextField size="small" label="נתיב (GET)" value={path} onChange={e => setPath(e.target.value)} sx={{ flex: 1, minWidth: 320 }} inputProps={{ dir: 'ltr', 'data-testid': 'acr-path' }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><Chip size="small" label="GET" /></InputAdornment> }}
                    onKeyDown={e => { if (e.key === 'Enter') run(); }} />
                {conns.length > 1 && <TextField select size="small" label="חיבור" value={conn || conns[0].id} onChange={e => setConn(Number(e.target.value))} sx={{ minWidth: 180 }}>
                    {conns.map(c => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
                </TextField>}
                <TextField size="small" label="Tenant ID לאסימון (לא חובה)" value={scope} onChange={e => setScope(e.target.value)} sx={{ width: 300 }} inputProps={{ dir: 'ltr' }} />
                <Button variant="contained" onClick={run} disabled={busy || !path.trim()}>{busy ? <CircularProgress size={20} /> : 'שליחה'}</Button>
            </Box>
            {res && (
                <Box sx={{ mt: 2 }}>
                    {!res.ok && <Alert severity="error" sx={{ mb: 1 }}>{res.error}</Alert>}
                    <Box component="pre" dir="ltr" sx={{ m: 0, p: 1.5, bgcolor: '#0f172a', color: '#e2e8f0', borderRadius: 2, fontSize: 12.5, maxHeight: '60vh', overflow: 'auto' }}>
                        {JSON.stringify(res.data, null, 2)}
                    </Box>
                </Box>
            )}
        </Paper>
    );
};


const AcronisPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const params = useParams();
    const [conns, setConns] = useState<AcrConnection[] | null>(null);
    const canView = checkPermission(user, 'acronis.view', 'read');
    const canSettings = checkPermission(user, 'acronis.settings', 'read');
    useEffect(() => { if (canSettings) api.acrConnections().then(setConns).catch(() => undefined); }, [canSettings]);
    // the settings moved to «ניהול» → «מודולים» → Acronis (2026-10-08); old links land there
    if (pathname.replace(/\/$/, '') === '/acronis/settings') return <Navigate to="/admin/modules/acronis" replace />;
    const tabs = [
        { path: '/acronis', label: 'סקירה', show: canView },
        { path: '/acronis/customers', label: 'לקוחות', show: canView },
        { path: '/acronis/devices', label: 'מכשירים', show: canView },
        { path: '/acronis/alerts', label: 'התראות', show: canView },
        { path: '/acronis/reports', label: 'דוחות', show: checkPermission(user, 'acronis.reports', 'read') },
        { path: '/acronis/billing', label: 'חיוב ושימוש', show: checkPermission(user, 'acronis.billing', 'read') || checkPermission(user, 'acronis.finance', 'read') },
        { path: '/acronis/explorer', label: 'חוקר API', show: !!user?.is_superuser },
    ].filter(t => t.show);
    const clean = pathname.replace(/\/$/, '');
    const current = tabs.find(t => t.path === clean) || tabs.find(t => t.path !== '/acronis' && clean.startsWith(t.path + '/'));
    if (!current) return tabs.length ? <Navigate to={tabs[0].path} replace /> : <Navigate to="/" replace />;
    const status = new URLSearchParams(window.location.search).get('status') || '';
    const uid = params['*']?.startsWith('customers/') ? params['*'].split('/')[1] : undefined;
    // one customer: no module header / tabs — its data gets the room; a link back to the list (owner's request 2026-10-08)
    if (current.path === '/acronis/customers' && uid) return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <AcrCustomersTab uid={uid} back={<Button component={Link} to="/acronis/customers" size="small" startIcon={<BackIcon />} data-testid="acr-back">כל הלקוחות</Button>} />
        </Box>
    );
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <BrandIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>Acronis</Typography>
                    <Typography variant="body2" color="text.secondary">ניטור גיבויים והגנה של כל הלקוחות — Acronis Cyber Protect Cloud (קריאה בלבד)</Typography>
                </Box>
                {canSettings && <ModuleSettingsLink module="acronis" />}
                {conns && conns.map(c => <Chip key={c.id} label={`${c.name}: ${c.enabled ? (c.last_check_ok ? 'מחובר' : 'פעיל — לא נבדק') : 'כבוי'}`} color={c.enabled && c.last_check_ok ? 'success' : 'default'} />)}
            </Box>
            <Tabs value={current.path} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }} variant="scrollable">
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current.path === '/acronis' && <AcrOverviewTab />}
            {current.path === '/acronis/customers' && <AcrCustomersTab uid={uid} />}
            {current.path === '/acronis/devices' && <DevicesTable initialStatus={status} />}
            {current.path === '/acronis/alerts' && <AlertsFeed />}
            {current.path === '/acronis/billing' && <AcrBillingTab canWrite={checkPermission(user, 'acronis.billing', 'write')} billing={checkPermission(user, 'acronis.billing', 'read')}
                finance={checkPermission(user, 'acronis.finance', 'read')} financeWrite={checkPermission(user, 'acronis.finance', 'write')} />}
            {current.path === '/acronis/reports' && <AcrReportsTab canSave={checkPermission(user, 'acronis.reports', 'write')} />}
            {current.path === '/acronis/explorer' && <ExplorerTab />}
        </Box>
    );
};

export default AcronisPage;
