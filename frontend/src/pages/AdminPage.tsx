/**
 * «ניהול» — every administrative setting of the portal in one place (docs/ADMIN_MODULE.md).
 * /admin/:section; each section is shown only with its permission (the backend checks them anyway).
 */
import React from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import { Box, List, ListItemButton, ListItemIcon, ListItemText, Paper, Tab, Tabs, Typography, useMediaQuery, useTheme } from '@mui/material';
import {
    Backup as BackupIcon, Business as CompaniesIcon, Dashboard as OverviewIcon, Email as MailIcon, Extension as ModulesIcon,
    MonitorHeart as DiagIcon, Security as SecurityIcon,
} from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { MODULE_SETTINGS_KEYS, OVERVIEW_KEYS, checkAnyPermission, checkPermission } from '../components/PermissionGuard';
import { AdminOverview } from '../components/Admin/AdminOverview';
import { CompaniesSection } from '../components/Admin/CompaniesSection';
import { MailSection } from '../components/Admin/MailSection';
import { ModulesHub } from '../components/Modules/ModulesHub';
import { ModulePage } from '../components/Modules/ModulePage';
import { SecurityHub } from '../components/Modules/SecurityHub';
import { SECURITY } from '../components/Modules/securityCatalog';
import { api } from '../api/client';
import { BackupRestoreDialog } from '../components/BackupRestoreDialog';
import { DiagnosticsSection } from '../components/Admin/DiagnosticsSection';

export interface AdminSection {
    key: string;
    label: string;
    hint: string;
    icon: React.ReactElement;
    show: boolean;
}

const noop = () => undefined;

export default function AdminPage() {
    const { section, sub } = useParams<{ section?: string; sub?: string }>();
    const navigate = useNavigate();
    const { user } = useAuth();
    const theme = useTheme();
    const narrow = useMediaQuery(theme.breakpoints.down('md'));
    const su = !!user?.is_superuser;

    const sections: AdminSection[] = [
        { key: 'overview', label: 'סקירה', hint: 'מצב ההגדרות במבט אחד', icon: <OverviewIcon />, show: checkAnyPermission(user, OVERVIEW_KEYS, 'read') },
        { key: 'companies', label: 'חברות', hint: 'לקוחות, היררכיה, ייבוא', icon: <CompaniesIcon />,
          show: checkAnyPermission(user, ['companies', 'tickets.forms', 'system.smtp'], 'read') },
        { key: 'mail', label: 'דואר יוצא', hint: 'SMTP של המערכת, התראות, מיילים למשתמשים', icon: <MailIcon />, show: checkPermission(user, 'system.smtp', 'read') },
        { key: 'modules', label: 'מודולים ואינטגרציות', hint: 'הפעלה, אשפים והגדרות של כל מודול', icon: <ModulesIcon />,
          show: checkAnyPermission(user, MODULE_SETTINGS_KEYS, 'read') },
        { key: 'backup', label: 'גיבוי ושחזור', hint: 'גיבוי ידני ואוטומטי', icon: <BackupIcon />, show: checkPermission(user, 'system.backup', 'read') },
        { key: 'security', label: 'אבטחה וגישה', hint: 'SSL, אימות דו-שלבי, גישה מרחוק', icon: <SecurityIcon />, show: su },
        { key: 'diagnostics', label: 'אבחון מערכת', hint: 'השרת, השירותים, מסד הנתונים, בדיקה מלאה', icon: <DiagIcon />, show: checkPermission(user, 'system.diagnostics', 'read') },
    ].filter(s => s.show);

    // «סנכרון עובדים ↔ Priority» is a module since 2026-10-08 (docs/MODULES_HUB.md); old links land there
    if (section === 'priority-sync') return <Navigate to="/admin/modules/priority_sync" replace />;
    // SSL / Duo / remote access are one section since 2026-10-09 (docs/MODULES_HUB.md § אבטחה וגישה)
    if (section === 'ssl' || section === 'remote') return <Navigate to={`/admin/security/${section}`} replace />;
    const current = sections.find(s => s.key === (section || 'overview'));
    if (!current) return sections.length ? <Navigate to={`/admin/${sections[0].key}`} replace /> : <Navigate to="/" replace />;
    if (sub && current.key !== 'modules' && current.key !== 'security') return <Navigate to={`/admin/${current.key}`} replace />;
    const go = (key: string) => navigate(key === 'overview' ? '/admin' : `/admin/${key}`);

    const content = (() => {
        switch (current.key) {
            case 'companies': return <CompaniesSection />;
            case 'mail': return <MailSection />;
            case 'modules': return sub ? <ModulePage key={sub} moduleKey={sub} /> : <ModulesHub />;
            case 'backup': return <BackupRestoreDialog open onClose={noop} inline />;
            case 'diagnostics': return <DiagnosticsSection />;
            case 'security': return sub ? <ModulePage key={sub} moduleKey={sub} defs={SECURITY} base="/admin/security" backLabel="אבטחה וגישה" loader={api.securityStatus} />
                : <SecurityHub />;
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
