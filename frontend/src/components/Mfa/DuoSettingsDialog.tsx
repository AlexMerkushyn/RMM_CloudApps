import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, CircularProgress, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem,
    Switch, TextField, Typography,
} from '@mui/material';
import { PanelOrDialog } from '../Admin/PanelOrDialog';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { DuoSettings, DuoSettingsUpdate } from '../../types/mfa';
import { apiErrorText } from '../../utils/passwords';

/** Creator: Duo Web SDK application (Client ID / Secret / API hostname), portal URL for the redirect, test. */
export default function DuoSettingsDialog({ open, onClose, inline }: { open: boolean; onClose: () => void; inline?: boolean }) {
    const { enqueueSnackbar } = useSnackbar();
    const [current, setCurrent] = useState<DuoSettings | null>(null);
    const [form, setForm] = useState<DuoSettingsUpdate | null>(null);
    const [secret, setSecret] = useState<string | undefined>(undefined);
    const [testing, setTesting] = useState(false);
    const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null);

    useEffect(() => {
        if (!open) return;
        setTest(null);
        setSecret(undefined);
        api.getDuoSettings().then(s => {
            setCurrent(s);
            setForm({ enabled: s.enabled, client_id: s.client_id, api_host: s.api_host, username_field: s.username_field,
                portal_url: s.portal_url || window.location.origin.replace(/^http:/, 'https:') });
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' }));
    }, [open, enqueueSnackbar]);

    const save = async (enabled?: boolean) => {
        if (!form) return false;
        try {
            const s = await api.updateDuoSettings({ ...form, enabled: enabled ?? form.enabled, ...(secret !== undefined ? { client_secret: secret } : {}) });
            setCurrent(s);
            setForm({ ...form, enabled: s.enabled });
            setSecret(undefined);
            return true;
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירה'), { variant: 'error' });
            return false;
        }
    };

    const runTest = async () => {
        setTesting(true);
        setTest(null);
        try {
            if (await save()) setTest(await api.testDuo());
        } catch (e) {
            setTest({ ok: false, message: apiErrorText(e, 'הבדיקה נכשלה') });
        } finally {
            setTesting(false);
        }
    };

    const set = <K extends keyof DuoSettingsUpdate>(k: K, v: DuoSettingsUpdate[K]) => form && setForm({ ...form, [k]: v });

    return (
        <PanelOrDialog inline={inline} open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>אימות דו-שלבי — Cisco Duo</DialogTitle>
            <DialogContent>
                {!form || !current ? <CircularProgress /> : (
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                        <Alert severity="info">
                            ב-Duo Admin Panel: Applications → Protect an Application → <b>Web SDK</b>. מעתיקים את Client ID, Client Secret ו-API hostname.
                            האימות מופעל לכל משתמש בנפרד (ברירת מחדל: כבוי); משתמש יכול להפעיל לעצמו; לבטל — רק מי שיש לו הרשאת «אימות דו-שלבי של משתמשים» (ו-Creator).
                        </Alert>
                        <TextField label="Client ID" value={form.client_id || ''} onChange={e => set('client_id', e.target.value)} inputProps={{ dir: 'ltr' }} />
                        <TextField label="Client Secret" type="password" value={secret ?? ''} onChange={e => setSecret(e.target.value)} inputProps={{ dir: 'ltr' }}
                            placeholder={current.has_secret ? '•••••••• (שמור — השאר ריק כדי לא לשנות)' : ''} helperText="נשמר מוצפן ואינו מוצג" />
                        <TextField label="API hostname" value={form.api_host || ''} onChange={e => set('api_host', e.target.value)}
                            placeholder="api-xxxxxxxx.duosecurity.com" inputProps={{ dir: 'ltr' }} />
                        <TextField select label="שם המשתמש שנשלח ל-Duo" value={form.username_field} onChange={e => set('username_field', e.target.value as 'username' | 'email')}
                            helperText="חייב להתאים לשם המשתמש של העובד ב-Duo">
                            <MenuItem value="username">שם המשתמש בפורטל</MenuItem>
                            <MenuItem value="email">כתובת המייל</MenuItem>
                        </TextField>
                        <TextField label="כתובת הפורטל" value={form.portal_url || ''} onChange={e => set('portal_url', e.target.value)} inputProps={{ dir: 'ltr' }}
                            helperText={`חייבת להתחיל ב-https:// (דרישה של Duo). Duo יחזיר את הדפדפן אל ${(form.portal_url || window.location.origin.replace(/^http:/, 'https:')).replace(/\/$/, '')}/login/duo-callback`}
                            error={!!form.portal_url && !form.portal_url.startsWith('https://')} />
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <FormControlLabel label={form.enabled ? 'Duo פעיל' : 'Duo כבוי'}
                                control={<Switch checked={form.enabled} onChange={e => set('enabled', e.target.checked)} />} />
                            <Typography variant="caption" color="text.secondary">משתמשים עם אימות דו-שלבי מופעל: {current.users_with_mfa}</Typography>
                        </Box>
                        {!form.enabled && current.users_with_mfa > 0 && (
                            <Alert severity="warning">כש-Duo כבוי, משתמשים שהפעילו אימות דו-שלבי נכנסים עם סיסמה בלבד.</Alert>
                        )}
                        {test && <Alert severity={test.ok ? 'success' : 'error'}>{test.message}</Alert>}
                        <Alert severity="info" icon={false}>
                            כש-Duo לא זמין: משתמשי Creator יכולים לקבל קוד חד-פעמי למייל שבפרופיל שלהם (לוודא שהכתובת נכונה!). שאר המשתמשים לא יוכלו להיכנס עד ש-Duo יחזור.
                        </Alert>
                    </Box>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={runTest} disabled={testing || !form} startIcon={testing ? <CircularProgress size={16} /> : undefined}>שמור ובדוק חיבור</Button>
                <Box sx={{ flexGrow: 1 }} />
                {!inline && <Button onClick={onClose}>סגור</Button>}
                <Button variant="contained" onClick={async () => { if (await save()) { enqueueSnackbar('נשמר', { variant: 'success' }); if (!inline) onClose(); } }}>שמור</Button>
            </DialogActions>
        </PanelOrDialog>
    );
}
