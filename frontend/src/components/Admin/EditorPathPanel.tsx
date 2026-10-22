/**
 * «עורך הדיאגרמות דרך Cloudflare» (owner 2026-10-22, services/editor_path.py): the live check from outside, the fix in one
 * click (the stored Cloudflare token — or one pasted here once, then the portal fixes it by itself every hour), for a
 * wizard setup and a hand-made one. Shown on both tabs of «גישה מרחוק».
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { Build as FixIcon, Refresh as RefreshIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type RaEditorPath } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { dt } from '../M365/m365Util';

type FixFail = { message: string; need?: string | null; accounts?: { id: string; name: string }[] };

export const EditorPathPanel: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<RaEditorPath | null>(null);
    const [busy, setBusy] = useState<'' | 'check' | 'fix'>('check');
    const [token, setToken] = useState('');
    const [account, setAccount] = useState('');
    const [fail, setFail] = useState<FixFail | null>(null);
    const load = useCallback(() => {
        setBusy('check');
        return api.raEditorPath().then(setS).catch(e => enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' })).finally(() => setBusy(''));
    }, [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const fix = async () => {
        setBusy('fix');
        setFail(null);
        try {
            const r = await api.raEditorPathFix({ token: token.trim() || undefined, account_id: account || undefined });
            setToken('');
            enqueueSnackbar(r.check?.ok ? 'תוקן — עורך הדיאגרמות נטען דרך Cloudflare' : `נוסף ב-Cloudflare; הבדיקה: ${r.check?.message}`, { variant: r.check?.ok ? 'success' : 'warning' });
            await load();
        } catch (e) {
            const d = (e as { response?: { data?: { detail?: FixFail | string } } })?.response?.data?.detail;
            setFail(typeof d === 'object' && d ? d : { message: apiErrorText(e, 'התיקון נכשל') });
        } finally { setBusy(''); }
    };
    if (!s) return <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2.5 }}><CircularProgress size={18} /> בודק את עורך הדיאגרמות דרך Cloudflare…</Paper>;
    const ok = !!s.check?.ok;
    const needToken = !s.has_token || fail?.need === 'token';
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2.5, borderColor: s.applies && !ok ? 'error.main' : undefined }} data-testid="ra-editor-panel">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                <Typography fontWeight={700} sx={{ flex: 1 }}>עורך הדיאגרמות דרך Cloudflare</Typography>
                {!s.applies ? <Chip size="small" label="הגישה מרחוק כבויה — לא נדרש" />
                    : ok ? <Chip size="small" color="success" label="תקין" data-testid="ra-editor-ok" />
                        : <Chip size="small" color="error" label="העורך נפתח לבן דרך Cloudflare" data-testid="ra-editor-bad" />}
                <Button size="small" startIcon={busy === 'check' ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={load} disabled={!!busy}>בדיקה</Button>
            </Box>
            <Typography variant="body2" color="text.secondary">
                העורך רץ בחלון מבודד, ולכן הקבצים שלו נטענים בלי עוגיית הכניסה של Cloudflare Access. כדי שייפתח דרך <bdi dir="ltr">{s.host || 'הכתובת'}</bdi>,
                צריך ב-Cloudflare נתיב <bdi dir="ltr">/drawio</bdi> בלי כניסה (Bypass). שם רק הקבצים הקבועים של draw.io — בלי נתוני הפורטל.
            </Typography>
            {s.applies && <Typography variant="body2" sx={{ mt: 1 }}>
                {s.check?.message}
                {' · '}תיקון אוטומטי: {s.has_token ? <b>פעיל</b> : <b>כבוי — חסר טוקן Cloudflare</b>} (בדיקה כל שעה, וגם מיד כשהעורך לא נטען אצל מישהו)
                {s.auto?.at ? ` · אחרון: ${dt(s.auto.at)} (${s.auto.by === 'auto' ? 'אוטומטי' : s.auto.by}) — ${s.auto.message || ''}` : ''}
            </Typography>}
            {s.applies && !ok && (
                <Box sx={{ mt: 1.5, display: 'grid', gap: 1.5 }}>
                    {needToken && <Alert severity="info">
                        פעם אחת: ב-Cloudflare ← My Profile ← API Tokens ← Create Token ← Custom token, עם ההרשאות
                        {' '}<b dir="ltr">Account · Access: Apps and Policies · Edit</b> ו-<b dir="ltr">Zone · Zone · Read</b> (כדי שהפורטל ימצא את החשבון לבד).
                        מדביקים כאן ולוחצים «תיקון». הטוקן נשמר מוצפן ולא מוצג — ומעכשיו הפורטל מתקן לבד.
                    </Alert>}
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                        {needToken && <TextField size="small" type="password" label="טוקן API של Cloudflare" value={token} onChange={e => setToken(e.target.value)}
                            sx={{ minWidth: 320 }} inputProps={{ dir: 'ltr', autoComplete: 'new-password', 'data-testid': 'ra-editor-token' }} />}
                        {!!fail?.accounts?.length && <TextField select size="small" label="חשבון Cloudflare" value={account} onChange={e => setAccount(e.target.value)} sx={{ minWidth: 220 }}>
                            {fail.accounts.map(a => <MenuItem key={a.id} value={a.id}>{a.name}</MenuItem>)}
                        </TextField>}
                        <Button variant="contained" color="error" startIcon={busy === 'fix' ? <CircularProgress size={14} color="inherit" /> : <FixIcon />}
                            onClick={fix} disabled={!!busy || (needToken && !token.trim())} data-testid="ra-editor-fix">תיקון</Button>
                    </Box>
                    {fail && <Alert severity="error" onClose={() => setFail(null)}>{fail.message}</Alert>}
                </Box>
            )}
        </Paper>
    );
};
