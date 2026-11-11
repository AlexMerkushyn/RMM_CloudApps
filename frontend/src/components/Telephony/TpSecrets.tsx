/**
 * «סיסמאות» — the two writing operations of stage 5: a new SIP password for one extension (a lost phone / a person who left) and the one admin password of
 * all the M7 phones. The PBX helper does the writing (FreePBX's own API); the portal never sees a SIP secret. The admin password is generated here,
 * kept encrypted, and shown only on a click (every look is in the audit).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpAdminPwd, TpExtension } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

export const TpSecretsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [exts, setExts] = useState<TpExtension[]>([]);
    const [ext, setExt] = useState('');
    const [adm, setAdm] = useState<TpAdminPwd | null>(null);
    const [typed, setTyped] = useState('');
    const [shown, setShown] = useState('');
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => {
        api.tpAdminPwd().then(setAdm).catch(() => setAdm(null));
        api.tpExtensions().then(setExts).catch(() => setExts([]));
    }, []);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { if (!shown) return; const t = setTimeout(() => setShown(''), 30000); return () => clearTimeout(t); }, [shown]);
    const rotate = async () => {
        if (!ext || !window.confirm(`להחליף את סיסמת SIP של מספר ${ext}? הסיסמה הישנה מפסיקה לעבוד מיד. במספר עם טלפון שולחני המרכזייה מגינה על כתובת המשרד מחסימה (עד 30 דקות) ושולחת לטלפון פקודת עדכון (דורש helper גרסה 3; אחרת ההחלפה תידחה); נייד (Linphone) צריך QR חדש.`)) return;
        setBusy(true);
        try {
            const r = await api.tpRotateSecret(ext);
            enqueueSnackbar(r.protected_s
                ? `הסיסמה של ${ext} הוחלפה. כתובת המשרד מוגנת מחסימה עד ${Math.round(r.protected_s / 60)} דקות. ` + (r.resync_sent ? 'הטלפון קיבל פקודת עדכון.' : 'הטלפון לא קיבל פקודת עדכון — יש ללחוץ בו «Auto Provision Now».')
                : `הסיסמה של ${ext} הוחלפה`, { variant: r.protected_s && !r.resync_sent ? 'warning' : 'success' }); setExt('');
        }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחלפה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const setAdmin = async () => {
        const msg = adm?.configured ? 'להחליף את סיסמת המנהל של כל טלפוני M7? הם יקבלו אותה בקריאה הבאה (עד יממה).' : 'להגדיר סיסמת מנהל אחת לכל טלפוני M7?';
        if (!window.confirm(msg)) return;
        setBusy(true);
        try { setAdm(await api.tpAdminPwdSet(typed)); setTyped(''); setShown(''); enqueueSnackbar('סיסמת המנהל נשמרה במרכזייה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const reveal = async () => {
        try { setShown(await api.tpAdminPwdReveal()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להציג'), { variant: 'error' }); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="tp-secrets">
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>החלפת סיסמת מספר פנימי</Typography>
                <Typography variant="body2" color="text.secondary">לטלפון שאבד או לעובד שעזב. הסיסמה החדשה נוצרת במרכזייה ולא מוצגת כאן.</Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <TextField select size="small" label="מספר" value={ext} onChange={e => setExt(e.target.value)} sx={{ minWidth: 220 }} disabled={!canWrite} slotProps={{ htmlInput: { 'data-testid': 'tp-rotate-ext' } }}>
                        {exts.map(x => <MenuItem key={x.ext} value={x.ext}>{x.ext} — {x.name}</MenuItem>)}
                    </TextField>
                    <Button variant="outlined" color="warning" onClick={rotate} disabled={!canWrite || busy || !ext} data-testid="tp-rotate">החלפת סיסמה</Button>
                </Box>
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>סיסמת מנהל אחת לכל טלפוני M7</Typography>
                <Typography variant="body2" color="text.secondary">הסיסמה לכניסה לממשק הווב של הטלפון ולהגדרות המנהל שלו. נשמרת מוצפנת בפורטל ונשלחת למרכזייה; הטלפונים מקבלים אותה עם הקובץ הבא (עד יממה).</Typography>
                {adm && <Alert severity={adm.configured ? 'success' : 'info'}>
                    {adm.configured ? `הוגדרה ${when(adm.set_at)} על ידי ${adm.set_by || '—'}.` : 'עוד לא הוגדרה סיסמת מנהל.'}
                    {adm.pbx && !adm.pbx.set && adm.configured ? ' במרכזייה היא לא מופיעה — שמרו שוב.' : ''}
                    {adm.pbx === null ? ' (המרכזייה לא דיווחה על מצב — ייתכן ש-helper ישן.)' : ''}
                </Alert>}
                {canWrite && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField size="small" label="סיסמה (ריק = ליצור אוטומטית)" value={typed} onChange={e => setTyped(e.target.value)} sx={{ minWidth: 260 }} slotProps={{ htmlInput: { dir: 'ltr', maxLength: 32, autoComplete: 'off', 'data-testid': 'tp-admin-pwd' } }} helperText="12–32 אותיות באנגלית וספרות" />
                    <Button variant="contained" onClick={setAdmin} disabled={busy} data-testid="tp-admin-set">{adm?.configured ? 'החלפה' : 'הגדרה'}</Button>
                    {adm?.configured && <Button variant="outlined" onClick={reveal} data-testid="tp-admin-reveal">הצגת הסיסמה</Button>}
                </Box>}
                {shown && <Alert severity="warning" data-testid="tp-admin-shown">הסיסמה: <b dir="ltr" style={{ fontFamily: 'monospace' }}>{shown}</b> (תוסתר בעוד 30 שניות; ההצגה נרשמת ביומן)</Alert>}
            </Paper>
        </Box>
    );
};
