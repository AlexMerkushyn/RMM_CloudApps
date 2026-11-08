/**
 * «אפליקציה» — Linphone on a mobile phone by QR (docs/asterisc/INTEGRATION_PLAN.md, stage 3). The link behind the QR equals the SIP password of the
 * extension for 24 h: the portal draws it from one response and keeps nothing; this page shows the picture for a few minutes and then lets it go.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { QrCode2 as QrIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { TpProvision } from '../../types/telephony';

const SHOW_SECONDS = 300;      // the picture leaves the screen after 5 minutes (the link itself is valid 24 h until scanned)

/** The error text of a failed blob request: the body is a Blob with the JSON the API sent. */
async function blobError(e: unknown): Promise<string> {
    const r = (e as { response?: { data?: unknown; status?: number } })?.response;
    if (r?.data instanceof Blob) {
        try { const j = JSON.parse(await r.data.text()); if (typeof j?.detail === 'string') return j.detail; } catch { /* not JSON */ }
    }
    return r?.status === 429 ? 'חרגתם ממגבלת הבקשות — נסו שוב מאוחר יותר' : 'יצירת הקוד נכשלה';
}

export const TpApp: React.FC = () => {
    const [o, setO] = useState<TpProvision | null>(null);
    const [error, setError] = useState('');
    const [ext, setExt] = useState('');
    const [busy, setBusy] = useState(false);
    const [img, setImg] = useState<{ url: string; ext: string } | null>(null);
    const [left, setLeft] = useState(0);
    const timer = useRef<number | undefined>(undefined);
    const drop = useCallback(() => {
        window.clearInterval(timer.current);
        setImg(prev => { if (prev) URL.revokeObjectURL(prev.url); return null; });
    }, []);
    useEffect(() => () => drop(), [drop]);
    useEffect(() => { api.tpProvision().then(d => { setO(d); setExt(d.own?.extension || ''); }).catch(() => setError('לא ניתן לטעון את הנתונים')); }, []);
    const make = async () => {
        drop();
        setBusy(true);
        setError('');
        try {
            const blob = await api.tpQr(ext);
            setImg({ url: URL.createObjectURL(blob), ext });
            setLeft(SHOW_SECONDS);
            timer.current = window.setInterval(() => setLeft(n => { if (n <= 1) { drop(); return 0; } return n - 1; }), 1000);
        } catch (e) { setError(await blobError(e)); } finally { setBusy(false); }
    };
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
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField select size="small" label="מספר פנימי" value={ext} onChange={e => { setExt(e.target.value); drop(); }} sx={{ minWidth: 240 }} disabled={choices.length < 2 && !o.can_any}
                        slotProps={{ htmlInput: { 'data-testid': 'tp-qr-ext' } }}>
                        {choices.map(c => <MenuItem key={c.ext} value={c.ext}>{c.label}</MenuItem>)}
                    </TextField>
                    <Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <QrIcon />} onClick={make} disabled={busy || !ext} data-testid="tp-qr-make">יצירת QR</Button>
                </Box>
                {error && <Alert severity="error" data-testid="tp-qr-error">{error}</Alert>}
                {img && <Box sx={{ display: 'grid', justifyItems: 'center', gap: 1 }} data-testid="tp-qr-box">
                    <img src={img.url} alt={`QR ל-Linphone, מספר ${img.ext}`} width={280} height={280} style={{ imageRendering: 'pixelated', background: '#fff', padding: 8, border: '1px solid #ddd' }} />
                    <Typography variant="body2">מספר {img.ext} · הקוד יוסתר בעוד {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</Typography>
                    <Button size="small" onClick={drop} data-testid="tp-qr-hide">הסתרה עכשיו</Button>
                </Box>}
            </Paper>
        </Box>
    );
};
