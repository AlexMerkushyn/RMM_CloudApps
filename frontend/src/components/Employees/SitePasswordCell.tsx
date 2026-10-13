/**
 * «סיסמה לאתר» of one employee (Priority EPIL_SITEPASS, backend routers/employee_site.py): hidden as •••• — the eye
 * shows it (every view is written to the audit log), the key makes a new one by the rules of the Priority sync
 * settings, and the highlighted sync button sends a new password to Priority. Shown only with
 * portfolio.employee_passwords; making / sending needs its write level.
 */
import React, { useState } from 'react';
import { Box, CircularProgress, IconButton, Tooltip, Typography } from '@mui/material';
import {
    ContentCopy as CopyIcon, Key as KeyIcon, Sync as SyncIcon, Visibility as ShowIcon, VisibilityOff as HideIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type Employee } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

export const SitePasswordCell: React.FC<{ companyId: string; employee: Employee; canWrite: boolean; onChanged: (patch: Partial<Employee>) => void }> = (
    { companyId, employee: e, canWrite, onChanged },
) => {
    const { enqueueSnackbar } = useSnackbar();
    const [shown, setShown] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const run = async (fn: () => Promise<void>) => {
        setBusy(true);
        try { await fn(); } catch (err) { enqueueSnackbar(apiErrorText(err, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const toggle = () => (shown !== null ? setShown(null) : run(async () => setShown((await api.getSitePassword(companyId, e.id)).password || '')));
    const make = () => {
        if (e.has_site_password && !window.confirm(`ליצור סיסמה חדשה ל«${e.full_name}»? הסיסמה הנוכחית תוחלף אחרי הסנכרון עם Priority.`)) return;
        run(async () => {
            const r = await api.newSitePassword(companyId, e.id);
            setShown(r.password);
            onChanged({ has_site_password: true, site_password_dirty: true });
        });
    };
    const push = () => run(async () => {
        await api.pushSitePassword(companyId, e.id);
        onChanged({ site_password_dirty: false });
        enqueueSnackbar('הסיסמה עודכנה ב-Priority', { variant: 'success' });
    });
    const copy = () => shown && navigator.clipboard?.writeText(shown).then(() => enqueueSnackbar('הועתק', { variant: 'success' }), () => undefined);

    return (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, width: '100%' }} onClick={ev => ev.stopPropagation()} onDoubleClick={ev => ev.stopPropagation()}
            data-testid="emp-sitepass">
            <Typography dir="ltr" variant="body2" sx={{ fontFamily: 'monospace', flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}
                color={e.has_site_password ? 'text.primary' : 'text.disabled'} data-testid="emp-sitepass-value">
                {shown !== null ? (shown || '—') : e.has_site_password ? '••••••••' : '—'}
            </Typography>
            {busy && <CircularProgress size={14} />}
            {e.has_site_password && <Tooltip title={shown !== null ? 'הסתרה' : 'הצגת הסיסמה (נרשם ביומן)'}>
                <IconButton size="small" onClick={toggle} aria-label="הצגת הסיסמה" data-testid="emp-sitepass-show">
                    {shown !== null ? <HideIcon fontSize="small" /> : <ShowIcon fontSize="small" />}</IconButton></Tooltip>}
            {shown && <Tooltip title="העתקה"><IconButton size="small" onClick={copy} aria-label="העתקה"><CopyIcon fontSize="small" /></IconButton></Tooltip>}
            {canWrite && <Tooltip title="יצירת סיסמה חדשה"><IconButton size="small" onClick={make} aria-label="יצירת סיסמה" data-testid="emp-sitepass-new">
                <KeyIcon fontSize="small" /></IconButton></Tooltip>}
            {canWrite && e.site_password_dirty && <Tooltip title={e.priority_linked ? 'הסיסמה החדשה עדיין לא ב-Priority — לחצו לסנכרון' : 'תישלח ל-Priority כשהעובד ייווצר שם'}>
                <span><IconButton size="small" color="warning" onClick={push} disabled={!e.priority_linked || busy} aria-label="סנכרון עם Priority"
                    data-testid="emp-sitepass-push" sx={{ bgcolor: 'warning.light', '&:hover': { bgcolor: 'warning.main' }, animation: 'sitepassPulse 1.6s ease-in-out infinite',
                        '@keyframes sitepassPulse': { '50%': { opacity: 0.6 } } }}>
                    <SyncIcon fontSize="small" /></IconButton></span></Tooltip>}
        </Box>
    );
};
