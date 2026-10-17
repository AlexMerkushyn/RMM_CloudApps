import React, { useEffect, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { Box, Chip, Tab, Tabs, Typography } from '@mui/material';
import { Engineering as BrandIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import { BotStatsPanel } from '../components/WhatsApp/BotStatsPanel';
import { WrDashboard } from '../components/WaRelay/WrDashboard';
import { WrSimulator } from '../components/WaRelay/WrSimulator';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';

/**
 * «בוט טכנאים» (docs/WA_RELAY.md): customers send photos to a technician through the bot's WhatsApp number; the
 * technician's number stays hidden. Tabs: requests / channels and log (wa_relay.journal), simulator (journal write);
 * the settings are in «ניהול» → «מודולים» → בוט טכנאים.
 */
const WaRelayPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const [head, setHead] = useState<{ enabled: boolean; provider: string; techs: number } | null>(null);
    const canJournal = checkPermission(user, 'wa_relay.journal', 'read');
    useEffect(() => {
        if (canJournal) api.wrStatus().then(s => setHead({ enabled: s.enabled, provider: s.provider, techs: s.technicians })).catch(() => undefined);
    }, [canJournal, pathname]);

    const tabs = [
        { path: '/wa-relay', label: 'ערוצים ויומן', show: canJournal },
        { path: '/wa-relay/simulator', label: 'סימולטור', show: checkPermission(user, 'wa_relay.journal', 'write') },
    ].filter(t => t.show);
    const current = tabs.find(t => t.path === pathname.replace(/\/$/, ''));
    if (!current) return tabs.length ? <Navigate to={tabs[0].path} replace /> : <Navigate to="/" replace />;

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <BrandIcon sx={{ color: '#1565c0' }} fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>בוט טכנאים</Typography>
                    <Typography variant="body2" color="text.secondary">לקוחות שולחים תמונות והודעות לטכנאי דרך WhatsApp — בלי לראות את המספר שלו</Typography>
                </Box>
                {checkPermission(user, 'wa_relay.settings', 'read') && <ModuleSettingsLink module="wa_relay" />}
                {head && <Chip label={`${head.provider === 'meta' ? 'Meta' : 'סימולטור'} · ${head.enabled ? 'פעיל' : 'כבוי'}`} color={head.enabled ? 'success' : 'default'} />}
                {head && <Chip label={`${head.techs} טכנאים`} variant="outlined" />}
            </Box>
            <Tabs value={current.path} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current.path === '/wa-relay' && <BotStatsPanel base="wa-relay" canSettings={checkPermission(user, 'wa_relay.settings', 'write')} />}
            {current.path === '/wa-relay' && <WrDashboard canWrite={checkPermission(user, 'wa_relay.journal', 'write')} />}
            {current.path === '/wa-relay/simulator' && <WrSimulator />}
        </Box>
    );
};

export default WaRelayPage;
