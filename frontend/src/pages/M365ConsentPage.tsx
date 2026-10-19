/**
 * Back from Microsoft's admin-consent page (/m365/consent?admin_consent=True&tenant=…&state=… or ?error=…):
 * the backend checks the one-time state (which company, which user), links the tenant and starts the first sync.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Link as RouterLink, useNavigate, useSearchParams } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, Paper, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { checkPermission } from '../components/PermissionGuard';
import { useAuth } from '../contexts/AuthContext';
import { apiErrorText } from '../utils/passwords';

const M365ConsentPage: React.FC = () => {
    const [params] = useSearchParams();
    const navigate = useNavigate();
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [error, setError] = useState('');
    const done = useRef(false);
    useEffect(() => {
        if (done.current) return;
        done.current = true;
        const get = (k: string) => params.get(k);
        api.m365ConnectFinish({ state: get('state') || '', tenant: get('tenant'), admin_consent: get('admin_consent'), error: get('error'),
            error_description: get('error_description') })
            .then(r => {
                const missing = r.tenant.missing_permissions || [];
                if (r.tenant.status !== 'ok') {
                    // stays on the screen (owner 2026-10-19: a short message was missed — «nothing happened»)
                    setError(`Microsoft אישר, אבל הבדיקה של ${r.company} נכשלה: ${r.tenant.last_error || 'לא ידוע'}. לפעמים לוקח ל-Microsoft כמה דקות — נסו «בדיקה» או «סנכרון עכשיו» בדף החברה בעוד רגע.`);
                    return;
                } else if (r.refreshed) {        // «עדכון הרשאות»
                    enqueueSnackbar(`ההרשאות של ${r.company} עודכנו${r.added?.length ? ` — נוספו: ${r.added.join(', ')}` : ''}.`
                        + (missing.length ? ` עדיין חסרות: ${missing.join(', ')} (לפעמים לוקח ל-Microsoft כמה דקות — נסו «סנכרון עכשיו» בעוד רגע).` : ' הסנכרון רץ ברקע.'),
                    { variant: missing.length ? 'warning' : 'success', autoHideDuration: 12000 });
                } else {
                    enqueueSnackbar(`${r.company} חוברה ל-Microsoft 365 — הסנכרון הראשון רץ ברקע`, { variant: 'success', autoHideDuration: 9000 });
                }
                const tab = r.refreshed ? 'overview' : 'sync';
                // back to where the connection was started (the company's «תיק לקוח» tab or the module's company page)
                let started = '';
                try { started = sessionStorage.getItem('m365.consent.back') || ''; sessionStorage.removeItem('m365.consent.back'); } catch { /* private mode */ }
                const fromPortfolio = started.startsWith(`/portfolio/${r.company_id}`);
                navigate(fromPortfolio || !checkPermission(user, 'm365.view', 'read') ? `/portfolio/${r.company_id}/m365?tab=${tab}` : `/m365/companies/${r.company_id}?tab=${tab}`, { replace: true });
            })
            .catch(e => setError(apiErrorText(e, 'החיבור נכשל')));
    }, [params, navigate, enqueueSnackbar, user]);
    const moduleScreens = checkPermission(user, 'm365.view', 'read');
    let back = moduleScreens ? '/m365/companies' : '/portfolio';
    try {
        const c = sessionStorage.getItem('m365.consent.company');
        const started = sessionStorage.getItem('m365.consent.back') || '';
        if (c) back = (started.startsWith(`/portfolio/${c}`) || !moduleScreens) ? `/portfolio/${c}/m365` : `/m365/companies/${c}`;
    } catch { /* private mode */ }
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Paper variant="outlined" sx={{ p: 4, borderRadius: 3, textAlign: 'center' }}>
                {error ? (
                    <>
                        <Alert severity="error" sx={{ mb: 2, textAlign: 'right' }}>{error}</Alert>
                        <Button variant="contained" component={RouterLink} to={back}>חזרה</Button>
                    </>
                ) : (
                    <>
                        <CircularProgress />
                        <Typography sx={{ mt: 2 }}>מחברים את הטננט ובודקים את ההרשאות…</Typography>
                    </>
                )}
            </Paper>
        </Box>
    );
};

export default M365ConsentPage;
