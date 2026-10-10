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
                    enqueueSnackbar(`${r.company} חוברה, אבל הבדיקה נכשלה: ${r.tenant.last_error}`, { variant: 'warning', autoHideDuration: 10000 });
                } else if (r.refreshed) {        // «עדכון הרשאות»
                    enqueueSnackbar(`ההרשאות של ${r.company} עודכנו${r.added?.length ? ` — נוספו: ${r.added.join(', ')}` : ''}.`
                        + (missing.length ? ` עדיין חסרות: ${missing.join(', ')} (לפעמים לוקח ל-Microsoft כמה דקות — נסו «סנכרון עכשיו» בעוד רגע).` : ' הסנכרון רץ ברקע.'),
                    { variant: missing.length ? 'warning' : 'success', autoHideDuration: 12000 });
                } else {
                    enqueueSnackbar(`${r.company} חוברה ל-Microsoft 365 — הסנכרון הראשון רץ ברקע`, { variant: 'success', autoHideDuration: 9000 });
                }
                const tab = r.refreshed ? 'overview' : 'sync';
                // without the module's own screens (only «תיק לקוח» → Microsoft 365) back to the company's tab
                navigate(checkPermission(user, 'm365.view', 'read') ? `/m365/companies/${r.company_id}?tab=${tab}` : `/portfolio/${r.company_id}/m365?tab=${tab}`, { replace: true });
            })
            .catch(e => setError(apiErrorText(e, 'החיבור נכשל')));
    }, [params, navigate, enqueueSnackbar, user]);
    const moduleScreens = checkPermission(user, 'm365.view', 'read');
    let back = moduleScreens ? '/m365/companies' : '/portfolio';
    try {
        const c = sessionStorage.getItem('m365.consent.company');
        if (c) back = moduleScreens ? `/m365/companies/${c}` : `/portfolio/${c}/m365`;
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
