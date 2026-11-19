/**
 * The PBX web certificate (pbx.cloudapps.co.il — Linphone provisioning), docs/asterisc/INTEGRATION_PLAN.md stage 4. The key stays on the PBX: the PBX makes a
 * CSR, the portal gets the certificate from Let's Encrypt (DNS-01, the portal's Cloudflare token), the PBX installs it and the portal checks from outside.
 * The automatic renewal opens only after a person's renewal has succeeded once.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, FormControlLabel, Paper, Switch, TextField, Tooltip, Typography } from '@mui/material';
import { Autorenew as RenewIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpCert } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const STEP: Record<string, string> = {
    status: 'קריאת התעודה במרכזייה', csr: 'יצירת בקשת תעודה (CSR)', issue: 'הנפקה מ-Let\'s Encrypt', install: 'התקנה במרכזייה', verify: 'בדיקה מבחוץ',
    token: 'טוקן Cloudflare', email: 'כתובת מייל', lock: 'חידוש אחר רץ', internal: 'שגיאה פנימית',
};
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

export const TpCertCard: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [c, setC] = useState<TpCert | null>(null);
    const [email, setEmail] = useState('');
    const [busy, setBusy] = useState(false);
    const [failed, setFailed] = useState('');
    const timer = useRef<number | undefined>(undefined);
    const load = useCallback(async () => {
        try { const d = await api.tpCert(); setC(d); setFailed(''); setEmail(e => e || d.email); return d; }
        catch (e) { setFailed(apiErrorText(e, 'לא ניתן לקרוא את מצב התעודה')); return null; }
    }, []);
    useEffect(() => { load(); return () => window.clearTimeout(timer.current); }, [load]);
    const poll = useCallback((started: number, before?: string) => {
        timer.current = window.setTimeout(async () => {
            const d = await load();
            const finished = !!d && !d.running && !!d.last.at && d.last.at !== before;           // a newer result than the one before the start
            if (!finished && Date.now() - started < 15 * 60_000) { poll(started, before); return; }
            setBusy(false);
            if (d?.last.ok) enqueueSnackbar('התעודה חודשה', { variant: 'success' });
            else if (d) enqueueSnackbar(`החידוש נכשל: ${d.last.error || ''}`, { variant: 'error' });
        }, 4000);
    }, [load, enqueueSnackbar]);
    useEffect(() => { if (c?.running && !busy) { setBusy(true); poll(Date.now(), c.last.at); } }, [c?.running]);   // eslint-disable-line react-hooks/exhaustive-deps
    if (!c) return failed ? <Alert severity="info" data-testid="tp-cert-unavailable">{failed}</Alert> : null;   // a settings tab of its own (2026-11-19): never an empty page
    const renew = async () => {
        if (!window.confirm('לחדש את תעודת ה-SSL של המרכזייה עכשיו? זה לוקח כדקה-שתיים: הפורטל מנפיק תעודה חדשה ל-pbx.cloudapps.co.il, המרכזייה מתקינה אותה וטוענת מחדש את Apache.')) return;
        setBusy(true);
        try { await api.tpCertRenew(); enqueueSnackbar('החידוש התחיל', { variant: 'info' }); poll(Date.now(), c.last.at); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל חידוש'), { variant: 'error' }); setBusy(false); }
    };
    const saveAuto = async (auto: boolean, mail = email) => {
        try { setC(await api.tpCertSettings({ auto, email: mail })); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const left = c.days_left;
    const tone = left === null ? 'default' : left < 14 ? 'error' : left < c.renew_before_days ? 'warning' : 'success';
    return (
        <Paper variant="outlined" sx={{ p: 2, mb: 2, display: 'grid', gap: 1.25 }} data-testid="tp-cert">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                <Typography fontWeight={600} sx={{ flexGrow: 1 }}>תעודת SSL של המרכזייה (קישורי Linphone והגדרות הטלפונים)</Typography>
                {left !== null && <Chip color={tone as 'error' | 'warning' | 'success'} label={left >= 0 ? `בעוד ${left} ימים` : 'פגה'} data-testid="tp-cert-days" />}
                {canWrite && <Button size="small" variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <RenewIcon />} onClick={renew} disabled={busy || c.running} data-testid="tp-cert-renew">חידוש עכשיו</Button>}
            </Box>
            <Typography variant="body2" color="text.secondary">{c.cn || 'pbx.cloudapps.co.il'} · תקפה עד {c.not_after || '—'}{c.issuer ? ` · ${c.issuer}` : ''}. המפתח נשאר במרכזייה; הפורטל מנפיק תעודה לפי בקשה (CSR) באמצעות Let's Encrypt (DNS-01).</Typography>
            {c.error && <Alert severity="warning">{c.error}</Alert>}
            {c.last.at && <Alert severity={c.last.ok ? 'success' : 'error'} data-testid="tp-cert-last">
                {c.last.ok ? `חודשה ב-${when(c.last.at)} (${c.last.manual ? 'ידני' : 'אוטומטי'}, ${c.last.by}) — תקפה עד ${c.last.not_after || ''}`
                    : `החידוש האחרון (${when(c.last.at)}) נכשל בשלב «${STEP[c.last.step || ''] || c.last.step || ''}»: ${c.last.error || ''}`}
            </Alert>}
            {!c.token_ready && !c.demo && <Alert severity="warning">לא הוגדר טוקן Cloudflare בפורטל (ניהול ← גישה מרחוק) — בלעדיו אי אפשר להנפיק תעודה.</Alert>}
            {canWrite && <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                <Tooltip title={c.auto_unlocked ? '' : 'נפתח רק אחרי שחידוש ידני אחד הצליח'}>
                    <span><FormControlLabel disabled={!c.auto_unlocked} label={`חידוש אוטומטי (כשנשארו פחות מ-${c.renew_before_days} ימים)`}
                        control={<Switch checked={c.auto} onChange={e => saveAuto(e.target.checked)} slotProps={{ input: { 'data-testid': 'tp-cert-auto' } as React.InputHTMLAttributes<HTMLInputElement> }} />} /></span>
                </Tooltip>
                <TextField size="small" label="מייל לחשבון Let's Encrypt (לא חובה)" value={email} onChange={e => setEmail(e.target.value)} onBlur={() => email !== c.email && saveAuto(c.auto, email)}
                    sx={{ minWidth: 280 }} slotProps={{ htmlInput: { dir: 'ltr' } }} helperText="ריק: המייל של תעודת הפורטל" />
            </Box>}
        </Paper>
    );
};
