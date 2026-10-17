import React, { useCallback, useEffect, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { Alert, Box, Card, CardContent, Chip, Tab, Tabs, Typography } from '@mui/material';
import { Computer as PcIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkAnyPermission, checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import type { ScMachine, ScOverview } from '../types/screenconnect';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { ScMachinesGrid } from '../components/ScreenConnect/ScMachinesGrid';
import { ScGroups } from '../components/ScreenConnect/ScGroups';
import { syncText } from '../components/ScreenConnect/scUtil';

/**
 * ScreenConnect — the computers of all customers, read-only (docs/screenconnect/README.md): every computer (connected
 * or not) with everything ScreenConnect knows about it, and the groups (CustomProperty1) ↔ portal companies.
 */
const Stat: React.FC<{ label: string; value: React.ReactNode; tone?: string }> = ({ label, value, tone }) => (
    <Card variant="outlined" sx={{ borderRadius: 3 }}><CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
        <Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="h5" fontWeight={700} color={tone}>{value}</Typography>
    </CardContent></Card>
);

const Machines: React.FC = () => {
    const [o, setO] = useState<ScOverview | null>(null);
    const [rows, setRows] = useState<ScMachine[] | null>(null);
    const [removed, setRemoved] = useState(false);
    const fetchData = useCallback(() => Promise.all([api.scOverview(), api.scMachines(removed)])
        .then(([ov, ms]) => { setO(ov); setRows(ms); }).catch(() => undefined), [removed]);
    useEffect(() => { fetchData(); }, [fetchData]);
    if (!o || !rows) return null;
    const t = o.totals;
    return (
        <Box>
            {!o.configured && <Alert severity="info" sx={{ mb: 2 }}>החיבור ל-ScreenConnect עוד לא הוגדר — «הגדרות» למעלה.</Alert>}
            {o.last_sync?.ok === false && <Alert severity="error" sx={{ mb: 2 }}>הסנכרון האחרון נכשל: {o.last_sync.error}</Alert>}
            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(7, 1fr)' } }}>
                <Stat label="מחשבים" value={t.machines} />
                <Stat label="מחוברים עכשיו" value={t.online} tone="success.main" />
                <Stat label="לא מחוברים" value={t.offline} />
                <Stat label="לא התחברו מעולם" value={t.never} tone={t.never ? 'warning.dark' : undefined} />
                <Stat label="שרתים" value={t.servers} />
                <Stat label="בלי חברה" value={t.unlinked} tone={t.unlinked ? 'warning.dark' : undefined} />
                <Stat label="סוכן ישן" value={t.old_agent} tone={t.old_agent ? 'warning.dark' : undefined} />
            </Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1, flexWrap: 'wrap' }}>
                <Typography variant="body2" color="text.secondary">סנכרון אחרון: {syncText(o.last_sync)}{o.newest_version ? ` · הגרסה החדשה של הסוכן: ${o.newest_version}` : ''}</Typography>
                <Box sx={{ flex: 1 }} />
                <Chip size="small" label={`כולל מחשבים שהוסרו מ-ScreenConnect${t.removed_week ? ` (${t.removed_week} השבוע)` : ''}`} color={removed ? 'primary' : 'default'}
                    variant={removed ? 'filled' : 'outlined'} onClick={() => setRemoved(!removed)} />
            </Box>
            <ScMachinesGrid rows={rows} showCompany newest={o.newest_version} onChanged={fetchData} />
        </Box>
    );
};

const ScreenConnectPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const canView = checkPermission(user, 'screenconnect.view', 'read');
    const canSettings = checkPermission(user, 'screenconnect.settings', 'read');
    const tabs = [
        { path: '/screenconnect', label: 'מחשבים', show: canView },
        { path: '/screenconnect/groups', label: 'קבוצות וחברות', show: canView || canSettings },
    ].filter(x => x.show);
    if (!checkAnyPermission(user, ['screenconnect.view', 'screenconnect.settings'], 'read')) return <Navigate to="/" replace />;
    const clean = pathname.replace(/\/$/, '');
    const current = tabs.find(x => x.path === clean)?.path || tabs[0]?.path;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <PcIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>מחשבים — ScreenConnect</Typography>
                    <Typography variant="body2" color="text.secondary">כל המחשבים של הלקוחות מ-ScreenConnect: מערכת, חומרה, רשת, משתמשים ומצב חיבור — קריאה בלבד, הפורטל לא משנה דבר ב-ScreenConnect</Typography>
                </Box>
                {canSettings && <ModuleSettingsLink module="screenconnect" />}
            </Box>
            <Tabs value={current} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(x => <Tab key={x.path} value={x.path} label={x.label} component={Link} to={x.path} />)}
            </Tabs>
            {current === '/screenconnect' && <Machines />}
            {current === '/screenconnect/groups' && <ScGroups canWrite={checkPermission(user, 'screenconnect.settings', 'write')} />}
        </Box>
    );
};

export default ScreenConnectPage;
