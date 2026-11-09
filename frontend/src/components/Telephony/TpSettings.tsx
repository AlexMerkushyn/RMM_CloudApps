/**
 * Telephony connection — «ניהול» → «מודולים ואינטגרציות» → טלפוניה (docs/asterisc/INTEGRATION_PLAN.md).
 * The portal talks to the PBX only through the narrow helper over SSH. The portal's SSH key is made here: the private part is stored
 * encrypted and never shown; the public line is given to the PBX administrator. The PBX host key is pinned (no trust on first use).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, CircularProgress, FormControlLabel, Paper, Switch, TextField, Typography } from '@mui/material';
import { ContentCopy as CopyIcon, FactCheck as TestIcon, VpnKey as KeyIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpSettings } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';
import { TpAmiPanel } from './TpAmi';
import { TpSecretsPanel } from './TpSecrets';

const when = (v: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

export const TpSettingsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<TpSettings | null>(null);
    const [form, setForm] = useState({ enabled: false, simulate: false, host: '', ssh_port: 22, ssh_user: 'portalprov', host_key: '' });
    const [busy, setBusy] = useState('');
    const [check, setCheck] = useState<{ ok: boolean; text: string } | null>(null);
    const fetchData = useCallback(async () => {
        try {
            const row = await api.tpSettings();
            setS(row);
            setForm({ enabled: row.enabled, simulate: row.simulate, host: row.host || '', ssh_port: row.ssh_port, ssh_user: row.ssh_user, host_key: row.host_key || '' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההגדרות'), { variant: 'error' }); }
    }, [enqueueSnackbar]);
    useEffect(() => { fetchData(); }, [fetchData]);
    if (!s) return null;
    const dirty = form.enabled !== s.enabled || form.simulate !== s.simulate || form.host !== (s.host || '') || form.ssh_port !== s.ssh_port
        || form.ssh_user !== s.ssh_user || form.host_key.trim() !== (s.host_key || '');
    const save = async () => {
        setBusy('save');
        try { await api.tpSaveSettings(form); enqueueSnackbar('נשמר', { variant: 'success' }); await fetchData(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const makeKey = async () => {
        if (s.has_key && !window.confirm('מפתח חדש מחליף את הקיים — עד שמנהל המרכזייה יעדכן אותו, החיבור לא יעבוד. להמשיך?')) return;
        setBusy('key');
        try { await api.tpKeypair(); enqueueSnackbar('נוצר מפתח חדש — יש להעביר את השורה למנהל המרכזייה', { variant: 'success' }); await fetchData(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'יצירת המפתח נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const test = async () => {
        setBusy('test');
        setCheck(null);
        try {
            const r = await api.tpCheck();
            setCheck(r.ok ? { ok: true, text: `שרת הטלפוניה ענה (גרסת helper ${r.status?.helper_version})${r.status?.demo ? ' — מצב הדגמה, נתונים מדומים' : ''}` }
                : { ok: false, text: r.error || 'הבדיקה נכשלה' });
            await fetchData();
        } catch (e) { setCheck({ ok: false, text: apiErrorText(e, 'הבדיקה נכשלה') }); } finally { setBusy(''); }
    };
    const copy = async () => { try { await navigator.clipboard.writeText(s.public_key); enqueueSnackbar('הועתק', { variant: 'success' }); } catch { enqueueSnackbar('ההעתקה נכשלה — סמנו ידנית', { variant: 'warning' }); } };
    const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.type === 'number' ? Number(e.target.value) : e.target.value });
    return (
        <Box sx={{ display: 'grid', gap: 2, maxWidth: 820 }}>
            <Alert severity="info">הפורטל מנהל במרכזייה רק את ההקצאה של הטלפונים (קבצי הגדרות, קישורי Linphone, תעודה) דרך helper צר בשרת המרכזייה. ניתובים, קווים ותוכנית חיוג — לעולם לא.</Alert>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>1. מפתח הפורטל</Typography>
                {s.has_key ? <>
                    <Typography variant="body2" color="text.secondary">את השורה הזו מוסיף מנהל המרכזייה ל-authorized_keys של המשתמש {form.ssh_user} (המפתח הפרטי נשמר מוצפן בפורטל ואינו מוצג). נוצר: {when(s.key_created_at)}</Typography>
                    <TextField value={s.public_key} multiline minRows={2} size="small" slotProps={{ input: { readOnly: true, sx: { fontFamily: 'monospace', fontSize: 12, direction: 'ltr' } } }} data-testid="tp-public-key" />
                    <Typography variant="caption" color="text.secondary" dir="ltr" sx={{ textAlign: 'left' }}>{s.public_key_fingerprint}</Typography>
                </> : <Typography variant="body2" color="text.secondary">עוד לא נוצר מפתח.</Typography>}
                <Box sx={{ display: 'flex', gap: 1 }}>
                    {canWrite && <Button variant="outlined" startIcon={busy === 'key' ? <CircularProgress size={14} /> : <KeyIcon />} onClick={makeKey} disabled={!!busy} data-testid="tp-keypair">{s.has_key ? 'מפתח חדש' : 'יצירת מפתח'}</Button>}
                    {s.has_key && <Button variant="outlined" startIcon={<CopyIcon />} onClick={copy}>העתקת השורה</Button>}
                </Box>
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>2. שרת המרכזייה</Typography>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: '2fr 1fr 1fr' } }}>
                    <TextField label="כתובת" size="small" value={form.host} onChange={set('host')} disabled={!canWrite} slotProps={{ htmlInput: { dir: 'ltr' } }} helperText="למשל 176.88.15.10" />
                    <TextField label="פורט SSH" size="small" type="number" value={form.ssh_port} onChange={set('ssh_port')} disabled={!canWrite} />
                    <TextField label="משתמש" size="small" value={form.ssh_user} onChange={set('ssh_user')} disabled={!canWrite} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                </Box>
                <TextField label="מפתח הציבורי של השרת (host key)" size="small" multiline minRows={2} value={form.host_key} onChange={set('host_key')} disabled={!canWrite}
                    slotProps={{ htmlInput: { dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 12 } } }}
                    helperText="התוכן של /etc/ssh/ssh_host_ed25519_key.pub בשרת המרכזייה. הפורטל מתחבר רק לשרת עם המפתח הזה — לא סומך על חיבור ראשון." />
                {s.host_key_fingerprint && <Typography variant="caption" color="text.secondary" dir="ltr" sx={{ textAlign: 'left' }}>{s.host_key_fingerprint}</Typography>}
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1 }}>
                <Typography fontWeight={600}>3. הפעלה</Typography>
                <FormControlLabel control={<Switch checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} disabled={!canWrite} />} label="המודול פעיל (חיבור למרכזייה)" />
                <FormControlLabel control={<Switch checked={form.simulate} onChange={e => setForm({ ...form, simulate: e.target.checked })} disabled={!canWrite} />}
                    label="מצב הדגמה — נתונים מדומים, בלי חיבור למרכזייה (לפיתוח והדרכה בלבד)" />
                {form.simulate && <Alert severity="warning">במצב הדגמה כל מה שמוצג בדף «טלפוניה» מדומה.</Alert>}
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    {canWrite && <Button variant="contained" onClick={save} disabled={!dirty || !!busy} data-testid="tp-save">שמירה</Button>}
                    {canWrite && <Button variant="outlined" startIcon={busy === 'test' ? <CircularProgress size={14} /> : <TestIcon />} onClick={test} disabled={!!busy || dirty} data-testid="tp-check">בדיקת חיבור (לפי מה ששמור)</Button>}
                    <Typography variant="caption" color="text.secondary">בדיקה אחרונה: {when(s.last_check_at)}{s.last_check_ok === true ? ' — תקינה' : s.last_check_ok === false ? ` — נכשלה: ${s.last_error || ''}` : ''}</Typography>
                </Box>
                {check && <Alert severity={check.ok ? 'success' : 'error'}>{check.text}</Alert>}
            </Paper>
            <TpAmiPanel canWrite={canWrite} />
            <TpSecretsPanel canWrite={canWrite} />
        </Box>
    );
};
