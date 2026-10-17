import React, { useEffect, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { Box, Chip, Tab, Tabs, Typography } from '@mui/material';
import { WhatsApp as BrandIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import { BotStatsPanel } from '../components/WhatsApp/BotStatsPanel';
import { WaDashboard } from '../components/WhatsApp/WaDashboard';
import { WaSimulator } from '../components/WhatsApp/WaSimulator';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { PROVIDER_LABEL } from '../components/WhatsApp/waCommon';

/**
 * WhatsApp → Priority service calls (docs/WHATSAPP_MODULE.md). Tabs by permission:
 * requests and log (whatsapp.journal), simulator (whatsapp.journal write); the settings are in «ניהול» → «מודולים» → WhatsApp (2026-10-08).
 */
const WhatsAppPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const [head, setHead] = useState<{ enabled: boolean; provider: string; mock: boolean } | null>(null);

    const canJournal = checkPermission(user, 'whatsapp.journal', 'read');
    useEffect(() => {
        if (canJournal) api.waStatus().then(s => setHead({ enabled: s.enabled, provider: s.provider, mock: s.is_mock })).catch(() => undefined);
    }, [canJournal, pathname]);

    const tabs = [
        { path: '/whatsapp', label: 'פניות ויומן', show: canJournal },
        { path: '/whatsapp/simulator', label: 'סימולטור', show: checkPermission(user, 'whatsapp.journal', 'write') },
    ].filter(t => t.show);
    // the settings moved to «ניהול» → «מודולים» → WhatsApp (2026-10-08); old links land there
    if (pathname.replace(/\/$/, '') === '/whatsapp/settings') return <Navigate to="/admin/modules/whatsapp" replace />;
    const current = tabs.find(t => t.path === pathname.replace(/\/$/, ''));
    if (!current) return tabs.length ? <Navigate to={tabs[0].path} replace /> : <Navigate to="/" replace />;

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <BrandIcon sx={{ color: '#25d366' }} fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>WhatsApp</Typography>
                    <Typography variant="body2" color="text.secondary">פתיחת קריאות שירות ב-Priority מהודעות וואטסאפ</Typography>
                </Box>
                {checkPermission(user, 'whatsapp.settings', 'read') && <ModuleSettingsLink module="whatsapp" />}
                {head && <Chip label={`${PROVIDER_LABEL[head.provider] || head.provider} · ${head.enabled ? 'פעיל' : 'כבוי'}`} color={head.enabled ? 'success' : 'default'} />}
                {head && <Chip label={head.mock ? 'Priority: MOCK' : 'Priority: LIVE'} color={head.mock ? 'warning' : 'success'} sx={{ fontWeight: 700 }} />}
            </Box>
            <Tabs value={current.path} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current.path === '/whatsapp' && <BotStatsPanel base="whatsapp" canSettings={checkPermission(user, 'whatsapp.settings', 'write')} />}
            {current.path === '/whatsapp' && <WaDashboard canWrite={checkPermission(user, 'whatsapp.journal', 'write')} />}
            {current.path === '/whatsapp/simulator' && <WaSimulator />}
        </Box>
    );
};

export default WhatsAppPage;
