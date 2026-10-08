/**
 * «ניהול» — every administrative setting of the portal in one place (docs/ADMIN_MODULE.md).
 * /admin/:section; each section is shown only with its permission (the backend checks them anyway).
 */
import React from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import { Box, List, ListItemButton, ListItemIcon, ListItemText, Paper, Tab, Tabs, Typography, useMediaQuery, useTheme } from '@mui/material';
import {
    Backup as BackupIcon, Business as CompaniesIcon, Dashboard as OverviewIcon, Email as MailIcon, Extension as ModulesIcon,
    Lock as SslIcon, Public as RemoteIcon, Security as SecurityIcon, SyncAlt as SyncIcon,
} from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkAnyPermission, checkPermission } from '../components/PermissionGuard';
import { AdminOverview } from '../components/Admin/AdminOverview';
import { CompaniesSection } from '../components/Admin/CompaniesSection';
import { MailSection } from '../components/Admin/MailSection';
import { RemoteAccessSection } from '../components/Admin/RemoteAccessSection';
import { PrioritySyncSection } from '../components/Admin/PrioritySyncSection';
import { ModuleManagementModal } from '../components/ModuleManagementModal';
import { BackupRestoreDialog } from '../components/BackupRestoreDialog';
import DuoSettingsDialog from '../components/Mfa/DuoSettingsDialog';
import SslPage from './SslPage';

export interface AdminSection {
    key: string;
    label: string;
    hint: string;
    icon: React.ReactElement;
    show: boolean;
}

const noop = () => undefined;

export default function AdminPage() {
    const { section } = useParams<{ section?: string }>();
    const navigate = useNavigate();
    const { user } = useAuth();
    const theme = useTheme();
    const narrow = useMediaQuery(theme.breakpoints.down('md'));
    const su = !!user?.is_superuser;

    const sections: AdminSection[] = [
        { key: 'overview', label: 'סקירה', hint: 'מצב ההגדרות במבט אחד', icon: <OverviewIcon />, show: true },
        { key: 'companies', label: 'חברות', hint: 'לקוחות, היררכיה, ייבוא', icon: <CompaniesIcon />,
          show: checkAnyPermission(user, ['companies', 'tickets.forms', 'system.smtp'], 'read') },
        { key: 'mail', label: 'דואר יוצא', hint: 'SMTP של המערכת, התראות, מיילים למשתמשים', icon: <MailIcon />, show: checkPermission(user, 'system.smtp', 'read') },
        { key: 'modules', label: 'מודולים', hint: 'הפעלה וכיבוי של חלקי הפורטל', icon: <ModulesIcon />, show: checkPermission(user, 'system.modules', 'write') },
        { key: 'priority-sync', label: 'סנכרון עובדים ↔ Priority', hint: 'עובדים מול אנשי קשר, מחיקות ממתינות', icon: <SyncIcon />,
          show: checkAnyPermission(user, ['priority_sync.settings', 'priority_sync.run', 'priority_sync.cancel'], 'read') },
        { key: 'backup', label: 'גיבוי ושחזור', hint: 'גיבוי ידני ואוטומטי', icon: <BackupIcon />, show: checkPermission(user, 'system.backup', 'read') },
        { key: 'ssl', label: 'תעודת SSL', hint: 'HTTPS של הפורטל', icon: <SslIcon />, show: su },
        { key: 'security', label: 'אבטחת כניסה', hint: 'אימות דו-שלבי (Duo)', icon: <SecurityIcon />, show: su },
        { key: 'remote', label: 'גישה מרחוק', hint: 'Cloudflare Tunnel + Duo', icon: <RemoteIcon />, show: su },
    ].filter(s => s.show);

    const current = sections.find(s => s.key === (section || 'overview'));
    if (!current) return <Navigate to="/admin" replace />;
    const go = (key: string) => navigate(key === 'overview' ? '/admin' : `/admin/${key}`);

    const content = (() => {
        switch (current.key) {
            case 'companies': return <CompaniesSection />;
            case 'mail': return <MailSection />;
            case 'modules': return <Box sx={{ maxWidth: 560 }}><ModuleManagementModal open onClose={noop} inline /></Box>;
            case 'backup': return <BackupRestoreDialog open onClose={noop} inline />;
            case 'ssl': return <SslPage embedded />;
            case 'remote': return <RemoteAccessSection />;
            case 'priority-sync': return <PrioritySyncSection />;
            case 'security': return <Box sx={{ maxWidth: 720 }}><DuoSettingsDialog open onClose={noop} inline /></Box>;
            default: return <AdminOverview sections={sections} onOpen={go} />;
        }
    })();

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Typography variant="h4" fontWeight={700} sx={{ mb: 2 }}>ניהול</Typography>
            <Box sx={{ display: 'flex', gap: 3, alignItems: 'flex-start', flexDirection: narrow ? 'column' : 'row' }}>
                {narrow ? (
                    <Tabs value={current.key} onChange={(_, v) => go(v)} variant="scrollable" scrollButtons="auto" allowScrollButtonsMobile
                        sx={{ width: '100%', borderBottom: 1, borderColor: 'divider' }} aria-label="אזורי ניהול">
                        {sections.map(s => <Tab key={s.key} value={s.key} label={s.label} icon={s.icon} iconPosition="start" sx={{ minHeight: 48 }} />)}
                    </Tabs>
                ) : (
                    <Paper variant="outlined" component="nav" aria-label="אזורי ניהול"
                        sx={{ width: 250, flexShrink: 0, borderRadius: 3, position: 'sticky', top: 80, overflow: 'hidden' }}>
                        <List disablePadding>
                            {sections.map(s => (
                                <ListItemButton key={s.key} selected={s.key === current.key} onClick={() => go(s.key)}
                                    sx={{ py: 1.25, '&.Mui-selected': { bgcolor: 'rgba(25,118,210,.10)', borderInlineStart: '3px solid', borderColor: 'primary.main' } }}>
                                    <ListItemIcon sx={{ minWidth: 38, color: s.key === current.key ? 'primary.main' : undefined }}>{s.icon}</ListItemIcon>
                                    <ListItemText primary={s.label} secondary={s.hint}
                                        primaryTypographyProps={{ fontWeight: s.key === current.key ? 700 : 500 }}
                                        secondaryTypographyProps={{ fontSize: 12 }} />
                                </ListItemButton>
                            ))}
                        </List>
                    </Paper>
                )}
                <Box sx={{ flex: 1, minWidth: 0, width: '100%' }} data-testid={`admin-section-${current.key}`}>{content}</Box>
            </Box>
        </Box>
    );
}
