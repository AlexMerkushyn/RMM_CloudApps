import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { CircularProgress, Box, Paper, Typography } from '@mui/material';
import LockOutlinedIcon from '@mui/icons-material/LockOutlined';
import { checkAnyPermission, MANAGEMENT_KEYS } from './PermissionGuard';

export const NoAccess = ({ message }: { message?: string }) => (
    <Box display="flex" justifyContent="center" mt={6}>
        <Paper variant="outlined" sx={{ p: 4, textAlign: 'center', maxWidth: 420 }}>
            <LockOutlinedIcon color="disabled" sx={{ fontSize: 48 }} />
            <Typography variant="h6" mt={1}>אין הרשאה</Typography>
            <Typography variant="body2" color="text.secondary" mt={1}>
                {message || 'אין לך הרשאה לצפות בדף זה. לקבלת גישה פנו למנהל המערכת.'}
            </Typography>
        </Paper>
    </Box>
);

interface Props {
    children: React.ReactElement;
    /** Catalog keys (or category prefixes); at least one is required at `level` */
    permission?: string | string[];
    level?: 'read' | 'write';
    /** Module switch that must be on (see SettingsContext.isModuleEnabled) */
    module?: string;
    /** Only Creator */
    superuser?: boolean;
}

/**
 * Route guard: signed in, and optionally a permission / module switch. Direct navigation to a page
 * the user may not open shows "no access" instead of a broken page (the API refuses it anyway).
 */
export const RequireAuth = ({ children, permission, level = 'read', module, superuser }: Props) => {
    const { user, isLoading } = useAuth();
    const { isModuleEnabled, isLoading: settingsLoading } = useSettings();
    const location = useLocation();

    if (isLoading || (user && settingsLoading)) {
        return (
            <Box display="flex" justifyContent="center" mt={4}>
                <CircularProgress />
            </Box>
        );
    }

    if (!user) {
        // where to come back after the login — also after Duo / Cloudflare (they leave the page) and with the query
        // (e.g. Microsoft's answer on /m365/consent, owner 2026-10-19)
        try { sessionStorage.setItem('login.return', `${location.pathname}${location.search}${location.hash}`); } catch { /* private mode */ }
        return <Navigate to="/login" state={{ from: location }} replace />;
    }
    if (module && !isModuleEnabled(module)) {
        return <NoAccess message="המודול כבוי במערכת." />;
    }
    if (superuser && !user.is_superuser) {
        return <NoAccess />;
    }
    if (permission && !checkAnyPermission(user, Array.isArray(permission) ? permission : [permission], level)) {
        return <NoAccess />;
    }
    return children;
};

/** "/" → the first section the user can open */
export const HomeRedirect = () => {
    const { user, isLoading } = useAuth();
    const { isModuleEnabled, isLoading: settingsLoading } = useSettings();
    if (isLoading || (user && settingsLoading)) {
        return <Box display="flex" justifyContent="center" mt={4}><CircularProgress /></Box>;
    }
    if (!user) return <Navigate to="/login" replace />;
    const can = (keys: string[]) => checkAnyPermission(user, keys, 'read');
    const target =
        (isModuleEnabled('portfolio') && can(['portfolio'])) ? '/portfolio'
        : can(MANAGEMENT_KEYS) ? '/admin'
        : can(['users', 'users.groups', 'users.audit']) ? '/users'
        : (isModuleEnabled('domain_tracking') && can(['domains'])) ? '/domains'
        : (isModuleEnabled('mail2priority') && can(['mail2priority'])) ? '/mail2priority'
        : (isModuleEnabled('whatsapp') && can(['whatsapp'])) ? '/whatsapp'
        : (isModuleEnabled('service_calls') && can(['service_calls.work'])) ? '/service-calls'
        : (isModuleEnabled('service_calls') && can(['service_calls.tv'])) ? '/service-calls/tv'     // the office TV's own user
        : isModuleEnabled('internal_kms') ? '/internal-kms'
        : null;
    if (!target) return <NoAccess message="לא הוגדרו לך הרשאות במערכת. פנו למנהל המערכת." />;
    return <Navigate to={target} replace />;
};
