import React, { useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { Box, Chip, Tab, Tabs, Typography } from '@mui/material';
import { ForwardToInbox as BrandIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import M2pDashboard from '../components/Mail2Priority/M2pDashboard';
import M2pContactsImport from '../components/Mail2Priority/M2pContactsImport';
import M2pSettingsTab from '../components/Mail2Priority/M2pSettingsTab';

/**
 * Mail2Priority: the support mailbox → Priority service calls (docs/PROJECT_STATE.md §5.15).
 * Tabs follow the permissions: panel/journal (mail2priority.journal), contact import
 * (mail2priority.contacts, write), settings (mail2priority.settings).
 */
const Mail2PriorityPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const [isMock, setIsMock] = useState<boolean | null>(null);

    const tabs = [
        { path: '/mail2priority', label: 'לוח בקרה', show: checkPermission(user, 'mail2priority.journal', 'read') },
        { path: '/mail2priority/contacts', label: 'ייבוא אנשי קשר', show: checkPermission(user, 'mail2priority.contacts', 'write') },
        { path: '/mail2priority/settings', label: 'הגדרות', show: checkPermission(user, 'mail2priority.settings', 'read') },
    ].filter(t => t.show);
    const current = tabs.find(t => t.path === pathname.replace(/\/$/, ''));
    if (!current) return tabs.length ? <Navigate to={tabs[0].path} replace /> : <Navigate to="/" replace />;

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 }, maxWidth: 1500, mx: 'auto' }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <BrandIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>Mail2Priority</Typography>
                    <Typography variant="body2" color="text.secondary">מערכת ניתוב קריאות שירות אוטומטית — מייל לקריאות ב-Priority</Typography>
                </Box>
                {isMock !== null && (
                    <Chip aria-label="מצב פעולה" color={isMock ? 'warning' : 'success'} label={isMock ? 'מצב MOCK' : 'מצב LIVE'} sx={{ fontWeight: 700 }} />
                )}
            </Box>
            <Tabs value={current.path} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current.path === '/mail2priority' && (
                <M2pDashboard canWrite={checkPermission(user, 'mail2priority.journal', 'write')} onModeChange={setIsMock} />
            )}
            {current.path === '/mail2priority/contacts' && <M2pContactsImport />}
            {current.path === '/mail2priority/settings' && (
                <M2pSettingsTab canWrite={checkPermission(user, 'mail2priority.settings', 'write')} onModeChange={setIsMock} />
            )}
        </Box>
    );
};

export default Mail2PriorityPage;
