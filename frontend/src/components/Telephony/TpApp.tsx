/**
 * «אפליקציה» — Linphone on a mobile phone by QR (docs/asterisc/INTEGRATION_PLAN.md, stage 3). The link behind the QR equals the SIP password of the
 * extension for 24 h: the portal draws it from one response and keeps nothing; this page shows the picture for a few minutes and then lets it go.
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Chip, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { api } from '../../api/client';
import type { TpProvision } from '../../types/telephony';
import { TpQrPanel } from './TpQr';

export const TpApp: React.FC = () => {
    const [o, setO] = useState<TpProvision | null>(null);
    const [error, setError] = useState('');
    const [ext, setExt] = useState('');
    useEffect(() => { api.tpProvision().then(d => { setO(d); setExt(d.own?.extension || ''); }).catch(() => setError('לא ניתן לטעון את הנתונים')); }, []);
    if (!o) return error ? <Alert severity="error">{error}</Alert> : null;
    const choices = o.can_any ? o.extensions.map(e => ({ ext: e.ext, label: `${e.ext} — ${e.name}` })) : (o.own ? [{ ext: o.own.extension, label: `${o.own.extension}${o.own.name ? ` — ${o.own.name}` : ''}` }] : []);
    return (
        <Box sx={{ display: 'grid', gap: 2, maxWidth: 760 }}>
            {o.pbx_error && <Alert severity="warning">{o.pbx_error}</Alert>}
            {!o.can_any && !o.own && <Alert severity="info">עוד לא שויך לך מספר פנימי. מנהל הטלפוניה משייך אותו ב«שיוך מספרים».</Alert>}
            {o.own && <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography fontWeight={600}>המספר שלי: {o.own.extension}{o.own.name ? ` — ${o.own.name}` : ''}</Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                    {o.own.devices.length ? o.own.devices.map((d, i) => <Chip key={i} size="small" color="success" label={`${d.user_agent || 'מכשיר'} · ${d.ip || ''}`} />)
                        : <Typography variant="body2" color="text.secondary">אין מכשיר רשום כרגע.</Typography>}
                </Box>
            </Paper>}
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>Linphone בנייד — קוד QR</Typography>
                <Typography variant="body2" color="text.secondary">ב-Linphone: «עוזר ההגדרה» ← «Fetch remote configuration» (או «הגדרה מ-QR»), וסורקים את הקוד. הקוד תקף 24 שעות עד הסריקה הראשונה.</Typography>
                <Alert severity="warning">הקוד שווה לסיסמת ה-SIP של המספר: אל תצלמו ואל תשלחו אותו. לכל מספר עד {o.max_devices} מכשירים — מכשיר רביעי דוחק את הוותיק ביותר. אפשר ליצור עד {o.per_hour} קודים בשעה.</Alert>
                <TextField select size="small" label="מספר פנימי" value={ext} onChange={e => setExt(e.target.value)} sx={{ minWidth: 240, maxWidth: 360 }} disabled={choices.length < 2 && !o.can_any}
                    slotProps={{ htmlInput: { 'data-testid': 'tp-qr-ext' } }}>
                    {choices.map(c => <MenuItem key={c.ext} value={c.ext}>{c.label}</MenuItem>)}
                </TextField>
                <TpQrPanel ext={ext} />
            </Paper>
        </Box>
    );
};
