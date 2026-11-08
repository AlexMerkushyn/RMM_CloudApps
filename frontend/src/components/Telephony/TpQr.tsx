/**
 * The Linphone QR of one extension (docs/asterisc/INTEGRATION_PLAN.md, stage 3). The link behind the QR equals the SIP password of the extension for 24 h:
 * the portal draws it from one no-store response and keeps nothing; the picture leaves the screen after 5 minutes (or «הסתרה עכשיו»).
 * Used by the «אפליקציה» tab, the user's profile and the user card.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import { QrCode2 as QrIcon } from '@mui/icons-material';
import { api } from '../../api/client';

const SHOW_SECONDS = 300;

/** The error text of a failed blob request: the body is a Blob with the JSON the API sent. */
async function blobError(e: unknown): Promise<string> {
    const r = (e as { response?: { data?: unknown; status?: number } })?.response;
    if (r?.data instanceof Blob) {
        try { const j = JSON.parse(await r.data.text()); if (typeof j?.detail === 'string') return j.detail; } catch { /* not JSON */ }
    }
    return r?.status === 429 ? 'חרגתם ממגבלת הבקשות — נסו שוב מאוחר יותר' : 'יצירת הקוד נכשלה';
}

export const TpQrPanel: React.FC<{ ext: string }> = ({ ext }) => {
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [img, setImg] = useState<{ url: string; ext: string } | null>(null);
    const [left, setLeft] = useState(0);
    const timer = useRef<number | undefined>(undefined);
    const drop = useCallback(() => {
        window.clearInterval(timer.current);
        setImg(prev => { if (prev) URL.revokeObjectURL(prev.url); return null; });
    }, []);
    useEffect(() => () => drop(), [drop]);
    useEffect(() => { drop(); setError(''); }, [ext, drop]);                    // another number: the old picture goes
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
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }}>
            <Box><Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <QrIcon />} onClick={make} disabled={busy || !ext} data-testid="tp-qr-make">יצירת QR</Button></Box>
            {error && <Alert severity="error" data-testid="tp-qr-error">{error}</Alert>}
            {img && <Box sx={{ display: 'grid', justifyItems: 'center', gap: 1 }} data-testid="tp-qr-box">
                <img src={img.url} alt={`QR ל-Linphone, מספר ${img.ext}`} width={280} height={280} style={{ imageRendering: 'pixelated', background: '#fff', padding: 8, border: '1px solid #ddd' }} />
                <Typography variant="body2">מספר {img.ext} · הקוד יוסתר בעוד {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</Typography>
                <Button size="small" onClick={drop} data-testid="tp-qr-hide">הסתרה עכשיו</Button>
            </Box>}
        </Box>
    );
};

/** «QR לנייד» next to a number: opens a dialog with the instructions and the code. */
export const TpQrButton: React.FC<{ ext: string; testId?: string }> = ({ ext, testId = 'tp-qr-open' }) => {
    const [open, setOpen] = useState(false);
    return (
        <>
            <Button size="small" variant="outlined" startIcon={<QrIcon />} onClick={() => setOpen(true)} data-testid={testId}>QR לנייד</Button>
            <Dialog open={open} onClose={() => setOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>Linphone בנייד — מספר {ext}</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 1.5 }}>
                    <Typography variant="body2" color="text.secondary">ב-Linphone: «עוזר ההגדרה» ← «Fetch remote configuration» (או «הגדרה מ-QR»), וסורקים. הקוד תקף 24 שעות עד הסריקה הראשונה.</Typography>
                    <Alert severity="warning">הקוד שווה לסיסמת ה-SIP של המספר: אל תצלמו ואל תשלחו אותו. לכל מספר עד 3 מכשירים.</Alert>
                    {open && <TpQrPanel ext={ext} />}
                </DialogContent>
                <DialogActions><Button onClick={() => setOpen(false)}>סגירה</Button></DialogActions>
            </Dialog>
        </>
    );
};
