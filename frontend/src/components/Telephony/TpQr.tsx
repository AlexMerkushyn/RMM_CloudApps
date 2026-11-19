/**
 * The Linphone QR of one extension (docs/asterisc/INTEGRATION_PLAN.md, stage 3). The link behind the QR equals the SIP password of the extension for 24 h:
 * the portal draws it from one no-store response and keeps nothing; the picture and the link (Linphone on a computer has no camera — owner
 * 2026-11-18) leave the screen after 5 minutes (or «הסתרה עכשיו»). The link is shown and copied only — never stored, logged or put in a URL.
 * Used by the «אפליקציה» tab, the user's profile and the user card.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, TextField, Tooltip, Typography } from '@mui/material';
import { ContentCopy as CopyIcon, QrCode2 as QrIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

const SHOW_SECONDS = 300;

function qrError(e: unknown): string {
    const status = (e as { response?: { status?: number } })?.response?.status;
    return apiErrorText(e, status === 429 ? 'חרגתם ממגבלת הבקשות — נסו שוב מאוחר יותר' : 'יצירת הקוד נכשלה');
}

export const TpQrPanel: React.FC<{ ext: string }> = ({ ext }) => {
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [img, setImg] = useState<{ url: string; ext: string; link: string } | null>(null);
    const [copied, setCopied] = useState(false);
    const [left, setLeft] = useState(0);
    const timer = useRef<number | undefined>(undefined);
    const drop = useCallback(() => {
        window.clearInterval(timer.current);
        setImg(null);
        setCopied(false);
    }, []);
    useEffect(() => () => drop(), [drop]);
    useEffect(() => { drop(); setError(''); }, [ext, drop]);                    // another number: the old picture goes
    const make = async () => {
        drop();
        setBusy(true);
        setError('');
        try {
            const r = await api.tpQrLink(ext);
            setImg({ url: r.qr, ext, link: r.link });
            setLeft(SHOW_SECONDS);
            timer.current = window.setInterval(() => setLeft(n => { if (n <= 1) { drop(); return 0; } return n - 1; }), 1000);
        } catch (e) { setError(qrError(e)); } finally { setBusy(false); }
    };
    const copy = async () => {
        if (!img) return;
        try { await navigator.clipboard.writeText(img.link); setCopied(true); } catch { setCopied(false); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }}>
            <Box><Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <QrIcon />} onClick={make} disabled={busy || !ext} data-testid="tp-qr-make">יצירת QR</Button></Box>
            {error && <Alert severity="error" data-testid="tp-qr-error">{error}</Alert>}
            {img && <Box sx={{ display: 'grid', justifyItems: 'center', gap: 1 }} data-testid="tp-qr-box">
                <img src={img.url} alt={`QR ל-Linphone, מספר ${img.ext}`} width={280} height={280} style={{ imageRendering: 'pixelated', background: '#fff', padding: 8, border: '1px solid #ddd' }} />
                <Typography variant="body2">מספר {img.ext} · הקוד והקישור יוסתרו בעוד {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</Typography>
                <Box sx={{ display: 'flex', gap: 1, width: '100%', alignItems: 'center' }}>
                    <TextField size="small" fullWidth label="קישור הגדרה (Linphone במחשב)" value={img.link} slotProps={{ htmlInput: { readOnly: true, dir: 'ltr', 'data-testid': 'tp-qr-link' } }}
                        onFocus={e => e.target.select()} />
                    <Button size="small" variant="outlined" startIcon={<CopyIcon />} onClick={copy} data-testid="tp-qr-copy">{copied ? 'הועתק' : 'העתקה'}</Button>
                </Box>
                <Typography variant="caption" color="text.secondary">Linphone במחשב: «Assistant» ← «Fetch remote configuration» (או Settings ← Advanced ← «Remote provisioning»), מדביקים את הקישור ומאשרים.</Typography>
                <Button size="small" onClick={drop} data-testid="tp-qr-hide">הסתרה עכשיו</Button>
            </Box>}
        </Box>
    );
};

/** «QR לנייד» next to a number: opens a dialog with the instructions and the code. */
export const TpQrButton: React.FC<{ ext: string; testId?: string; compact?: boolean }> = ({ ext, testId = 'tp-qr-open', compact }) => {
    const [open, setOpen] = useState(false);
    return (
        <>
            {compact
                ? <Tooltip title="QR / קישור ל-Linphone"><IconButton size="small" aria-label="QR ל-Linphone" onClick={() => setOpen(true)} data-testid={testId}><QrIcon fontSize="small" /></IconButton></Tooltip>
                : <Button size="small" variant="outlined" startIcon={<QrIcon />} onClick={() => setOpen(true)} data-testid={testId}>QR לנייד</Button>}
            <Dialog open={open} onClose={() => setOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>Linphone — מספר {ext}</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 1.5 }}>
                    <Typography variant="body2" color="text.secondary">בנייד: ב-Linphone «עוזר ההגדרה» ← «Fetch remote configuration» (או «הגדרה מ-QR»), וסורקים. במחשב: מעתיקים את הקישור שמתחת לקוד. הקוד והקישור תקפים 24 שעות עד השימוש הראשון.</Typography>
                    <Alert severity="warning">הקוד והקישור שווים לסיסמת ה-SIP של המספר: אל תצלמו, אל תשמרו ואל תשלחו אותם בצ׳אט או במייל. לכל מספר עד 3 מכשירים.</Alert>
                    {open && <TpQrPanel ext={ext} />}
                </DialogContent>
                <DialogActions><Button onClick={() => setOpen(false)}>סגירה</Button></DialogActions>
            </Dialog>
        </>
    );
};
