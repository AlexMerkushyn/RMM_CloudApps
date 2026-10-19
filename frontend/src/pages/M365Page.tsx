/**
 * Microsoft 365 of the customers (docs/m365/README.md): overview of all customers, companies (connect), users,
 * licenses & renewals, security / 2FA, reports, connection & settings. Read-only in Microsoft 365.
 */
import React from 'react';
import { Link, Navigate, useLocation, useParams, useSearchParams } from 'react-router-dom';
import { Box, Button, Tab, Tabs, Typography } from '@mui/material';
import { ArrowForward as BackIcon } from '@mui/icons-material';
import { Microsoft as MsIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { M365CompaniesTab, M365OverviewTab } from '../components/M365/M365Overview';
import { M365CompanyView } from '../components/M365/M365CompanyView';
import { M365Licenses } from '../components/M365/M365Licenses';
import { M365Reports } from '../components/M365/M365Reports';
import { M365Security } from '../components/M365/M365Security';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { M365Users } from '../components/M365/M365Users';
import { M365Events } from '../components/M365/M365Events';
import { M365Devices } from '../components/M365/M365Devices';
import { M365Alerts } from '../components/M365/M365Alerts';

const M365Page: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const params = useParams();
    const [search] = useSearchParams();
    const canView = checkPermission(user, 'm365.view', 'read');
    // Microsoft's answer to an admin consent that landed on another M365 address (e.g. a doubled /m365/consent/m365/consent,
    // owner 2026-10-19): finish it on the consent page instead of losing it silently
    if (search.get('state') && (search.get('admin_consent') || search.get('error')) && pathname !== '/m365/consent')
        return <Navigate to={`/m365/consent?${search.toString()}`} replace />;
    // the module page needs m365.view; «התראות במייל» also opens with m365.settings alone
    const tabs = [
        { path: '/m365', label: 'סקירה', show: canView },
        { path: '/m365/companies', label: 'חברות', show: canView },
        { path: '/m365/users', label: 'משתמשים', show: canView },
        { path: '/m365/licenses', label: 'רישיונות וחידושים', show: canView },
        { path: '/m365/security', label: 'אבטחה ו-2FA', show: canView },
        { path: '/m365/events', label: 'אירועי אבטחה', show: canView },
        { path: '/m365/devices', label: 'מכשירים', show: canView },
        { path: '/m365/reports', label: 'דוחות', show: canView },
        { path: '/m365/alerts', label: 'התראות במייל', show: checkPermission(user, 'm365.settings', 'read') },
    ].filter(t => t.show);
    const clean = pathname.replace(/\/$/, '');
    // the settings moved to «ניהול» → «מודולים» → Microsoft 365 (2026-10-08); old links land there
    if (clean === '/m365/settings') return <Navigate to="/admin/modules/m365" replace />;
    const current = tabs.find(t => t.path === clean) || tabs.find(t => t.path !== '/m365' && clean.startsWith(t.path + '/'));
    if (!current) return tabs.length ? <Navigate to={tabs[0].path} replace /> : <Navigate to="/" replace />;
    const companyId = params['*']?.startsWith('companies/') ? params['*'].split('/')[1] : undefined;
    const quick = search.get('quick') as 'nomfa' | 'inactive' | null;
    // one company: no module header / tabs — its users get the room; a link back to the list (owner's request 2026-10-08)
    if (current.path === '/m365/companies' && companyId) return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Button component={Link} to="/m365/companies" size="small" startIcon={<BackIcon />} sx={{ mb: 1 }} data-testid="m365-back">כל החברות</Button>
            <M365CompanyView key={companyId} companyId={companyId} />
        </Box>
    );
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <MsIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>Microsoft 365</Typography>
                    <Typography variant="body2" color="text.secondary">משתמשים, רישיונות ומועדי חידוש, 2FA ואבטחה של כל הלקוחות — קריאה בלבד מ-Microsoft 365, עם אישור לעובדים וסנכרון ל-Priority בלחיצה</Typography>
                </Box>
                {checkPermission(user, 'm365.settings', 'read') && <ModuleSettingsLink module="m365" />}
            </Box>
            <Tabs value={current.path} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }} variant="scrollable">
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current.path === '/m365' && <M365OverviewTab />}
            {current.path === '/m365/companies' && (companyId ? <M365CompanyView key={companyId} companyId={companyId} /> : <M365CompaniesTab />)}
            {current.path === '/m365/users' && <M365Users initialQuick={quick || 'all'} />}
            {current.path === '/m365/licenses' && <M365Licenses />}
            {current.path === '/m365/security' && <M365Security />}
            {current.path === '/m365/reports' && <M365Reports />}
            {current.path === '/m365/events' && <M365Events days={30} />}
            {current.path === '/m365/devices' && <M365Devices />}
            {current.path === '/m365/alerts' && <M365Alerts canWrite={checkPermission(user, 'm365.settings', 'write')} />}
        </Box>
    );
};

export default M365Page;
