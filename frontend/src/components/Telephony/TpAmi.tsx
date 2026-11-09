/**
 * «שיחות מהמרכזייה (AMI)» — the listener that brings the real calls into the journal (docs/asterisc/PBX_REPORT_2026-11-09.md). Read-only: the AMI user can
 * only listen. The tunnel to the AMI port is a separate SSH account with its own key (made here, the private part never shown); the password of the AMI
 * user is stored encrypted and never returned. The service `servicedesk-pbx` does the listening; this card only switches it and shows what it says.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, FormControlLabel, Paper, Switch, TextField, Typography } from '@mui/material';
import { ContentCopy as CopyIcon, VpnKey as KeyIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpAmi } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const STATE: Record<string, { label: string; color: 'default' | 'success' | 'warning' | 'error' }> = {
    connected: { label: 'מחובר — מאזין לשיחות', color: 'success' }, connecting: { label: 'מתחבר…', color: 'warning' }, disabled: { label: 'כבוי', color: 'default' },
    error: { label: 'שגיאה', color: 'error' }, stopped: { label: 'השירות נעצר', color: 'warning' },
};
const ERR: Record<string, string> = {
    login: 'המרכזייה דחתה את שם המשתמש או הסיסמה של AMI', ssh_auth: 'המרכזייה לא מכירה את מפתח המנהרה (לא הוכנס ל-authorized_keys של portalami)',
    host_key: 'מפתח השרת לא תואם למה ששמור', unreachable: 'המרכזייה לא עונה', tunnel: 'החשבון portalami לא מאפשר מנהרה ל-AMI', closed: 'החיבור נותק', protocol: 'תשובה לא צפויה', internal: 'תקלה פנימית בשירות',
};
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

export const TpAmiPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [a, setA] = useState<TpAmi | null>(null);
    const [form, setForm] = useState({ enabled: false, ssh_user: 'portalami', ami_user: 'portal_ro', secret: '' });
    const [busy, setBusy] = useState(false);
    const load = useCallback(async () => {
        try { const r = await api.tpAmi(); setA(r); setForm(f => ({ ...f, enabled: r.enabled, ssh_user: r.ssh_user, ami_user: r.ami_user, secret: '' })); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הגדרות AMI'), { variant: 'error' }); }
    }, [enqueueSnackbar]);
    useEffect(() => { load(); const t = setInterval(() => { api.tpAmi().then(setA).catch(() => undefined); }, 15000); return () => clearInterval(t); }, [load]);
    if (!a) return null;
    const st = a.status;
    const chip = a.demo ? { label: 'מצב הדגמה — לא מאזין', color: 'default' as const } : !a.enabled ? STATE.disabled : st ? (STATE[st.state] || STATE.error) : STATE.stopped;
    const keypair = async () => {
        if (a.has_key && !window.confirm('מפתח חדש מחליף את הישן: המנהרה תפסיק לעבוד עד שהמפתח החדש יוכנס במרכזייה, והאזנה תיכבה. להמשיך?')) return;
        setBusy(true);
        try { setA(await api.tpAmiKeypair()); setForm(f => ({ ...f, enabled: false })); enqueueSnackbar('נוצר מפתח חדש למנהרה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'יצירת המפתח נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const save = async () => {
        setBusy(true);
        try { setA(await api.tpAmiSave(form)); setForm(f => ({ ...f, secret: '' })); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const copy = async () => { try { await navigator.clipboard.writeText(a.authorized_line); enqueueSnackbar('הועתק', { variant: 'success' }); } catch { enqueueSnackbar('ההעתקה נכשלה — סמנו ידנית', { variant: 'warning' }); } };
    return (
        <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }} data-testid="tp-ami">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography fontWeight={600} sx={{ flexGrow: 1 }}>4. שיחות מהמרכזייה (AMI) — קריאה בלבד</Typography>
                <Chip size="small" color={chip.color} label={chip.label} data-testid="tp-ami-state" />
            </Box>
            <Typography variant="body2" color="text.secondary">שירות נפרד (servicedesk-pbx) מאזין לאירועי השיחות דרך מנהרת SSH בחשבון נפרד. משתמש ה-AMI יכול רק להאזין — לא לחייג, לא לשנות ולא לשאול. שיחה שהתחילה לפני חיבור השירות לא תוצג במלואה.</Typography>
            {!a.demo && st?.state === 'error' && <Alert severity="error">{ERR[st.error || ''] || st.error}{st.message ? ` (${st.message})` : ''}</Alert>}
            {!a.demo && a.enabled && !st && <Alert severity="warning">השירות servicedesk-pbx לא דיווח ב-2 הדקות האחרונות — הוא לא רץ בשרת (ראו הוראות ההתקנה).</Alert>}
            {st?.state === 'connected' && <Typography variant="caption" color="text.secondary">אירועים שנקלטו: {st.events ?? 0} · האחרון: {when(st.last_event_at)} · שיחות פתוחות: {st.open_calls ?? 0}</Typography>}
            {!a.pbx_ready && <Alert severity="info">קודם מגדירים כתובת ומפתח שרת בשלב 2.</Alert>}
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                {canWrite && <Button variant="outlined" startIcon={<KeyIcon />} onClick={keypair} disabled={busy} data-testid="tp-ami-keypair">{a.has_key ? 'מפתח חדש למנהרה' : 'יצירת מפתח למנהרה'}</Button>}
                {a.fingerprint && <Typography variant="caption" color="text.secondary" dir="ltr">{a.fingerprint}</Typography>}
            </Box>
            {a.authorized_line && <Box sx={{ display: 'grid', gap: 0.5 }}>
                <Typography variant="body2">את השורה הזו מוסר מנהל המרכזייה לקובץ authorized_keys של המשתמש {a.ssh_user} (לא מפתח פרטי — אפשר לשלוח):</Typography>
                <TextField multiline minRows={3} value={a.authorized_line} slotProps={{ input: { readOnly: true }, htmlInput: { dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 12 }, 'data-testid': 'tp-ami-line' } }} />
                <Box><Button size="small" startIcon={<CopyIcon />} onClick={copy}>העתקה</Button></Box>
            </Box>}
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr 1fr' } }}>
                <TextField label="משתמש SSH של המנהרה" size="small" value={form.ssh_user} onChange={e => setForm({ ...form, ssh_user: e.target.value })} disabled={!canWrite} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                <TextField label="משתמש AMI" size="small" value={form.ami_user} onChange={e => setForm({ ...form, ami_user: e.target.value })} disabled={!canWrite} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                <TextField label="סיסמת AMI" size="small" type="password" value={form.secret} onChange={e => setForm({ ...form, secret: e.target.value })} disabled={!canWrite} autoComplete="new-password"
                    placeholder={a.has_secret ? '•••••••• (שמורה — ריק = ללא שינוי)' : ''} slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': 'tp-ami-secret' } }} helperText="מקבלים אותה ממנהל המרכזייה; נשמרת מוצפנת ולא מוצגת שוב" />
            </Box>
            <FormControlLabel control={<Switch checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} disabled={!canWrite} data-testid="tp-ami-enabled" />} label="האזנה לשיחות פעילה" />
            {canWrite && <Box><Button variant="contained" onClick={save} disabled={busy} data-testid="tp-ami-save">שמירה</Button></Box>}
        </Paper>
    );
};
