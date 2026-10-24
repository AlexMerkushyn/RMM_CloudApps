import React, { useEffect, useState } from 'react';
import { Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import { useLocation } from 'react-router-dom';
import { api } from '../../api/client';
import { MFA_RETURN_KEY, type MfaStatus } from '../../types/mfa';
import { apiErrorText } from '../../utils/passwords';

/** User menu → "אימות דו-שלבי": status and self-enrolment through one Duo login. Turning it off is Creator-only (Users page). */
export default function MfaDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
    const location = useLocation();
    const [status, setStatus] = useState<MfaStatus | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (!open) return;
        setError('');
        api.getMfaStatus().then(setStatus).catch(e => setError(apiErrorText(e, 'שגיאה בטעינת הסטטוס')));
    }, [open]);

    const enable = async () => {
        setBusy(true);
        setError('');
        try {
            const r = await api.mfaEnroll();
            if (!r.duo_auth_url) throw new Error(r.duo_error || 'Duo אינו זמין');
            try { sessionStorage.setItem(MFA_RETURN_KEY, location.pathname + location.search); } catch { /* storage unavailable */ }
            window.location.assign(r.duo_auth_url);
        } catch (e) {
            setError(apiErrorText(e, 'לא ניתן להפעיל כרגע'));
            setBusy(false);
        }
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>אימות דו-שלבי (Duo)</DialogTitle>
            <DialogContent>
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
                {!status ? <CircularProgress /> : status.mfa_enabled ? (
                    <Alert severity="success">
                        האימות הדו-שלבי מופעל{status.mfa_enabled_at ? ` מאז ${new Date(status.mfa_enabled_at).toLocaleDateString('he-IL')}` : ''}.
                        כל כניסה דורשת אישור ב-Duo.
                        {!status.can_disable && <Typography variant="body2" sx={{ mt: 1 }}>ביטול אפשרי רק למי שיש לו הרשאת «אימות דו-שלבי של משתמשים» (ובכל מקרה ל-Creator).</Typography>}
                        {status.can_disable && <Typography variant="body2" sx={{ mt: 1 }}>ביטול — בדף המשתמשים.</Typography>}
                    </Alert>
                ) : !status.duo_active ? (
                    <Alert severity="info">Duo עדיין לא הוגדר במערכת. פנה למנהל המערכת.</Alert>
                ) : (
                    <>
                        <Typography sx={{ mb: 1 }}>
                            אחרי ההפעלה כל כניסה לפורטל תדרוש, בנוסף לסיסמה, אישור באפליקציית Duo Mobile (או באמצעי אחר שמוגדר לך ב-Duo).
                        </Typography>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                            כדי לוודא שהחשבון שלך ב-Duo פעיל, תועבר עכשיו פעם אחת ל-Duo לאישור. שם המשתמש ב-Duo: <bdi dir="ltr"><b>{status.duo_username}</b></bdi>.
                        </Typography>
                        <Alert severity="warning">שים לב: אחרי ההפעלה רק מי שיש לו הרשאת «אימות דו-שלבי של משתמשים» (ו-Creator) יכול לבטל את האימות הדו-שלבי.</Alert>
                    </>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>סגור</Button>
                {status && !status.mfa_enabled && status.duo_active && (
                    <Button variant="contained" onClick={enable} disabled={busy} startIcon={busy ? <CircularProgress size={16} color="inherit" /> : undefined}>
                        הפעל דרך Duo
                    </Button>
                )}
            </DialogActions>
        </Dialog>
    );
}
