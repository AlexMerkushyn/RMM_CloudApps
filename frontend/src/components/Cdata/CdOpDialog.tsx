/**
 * The one way to change anything in C-Data from the portal (backend services/cdata/ops.py): the server first describes
 * the operation (preview — what will happen, the cost, warnings, how to confirm), then a person writes a reason and
 * confirms (a tick, or the exact name for what cannot be undone). While the safety switch is off the dialog only shows
 * the preview. The result (done / failed + C-Data's message) stays in «יומן פעולות».
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, TextField, Typography,
} from '@mui/material';
import { Lock as LockIcon, WarningAmber as WarnIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { CdOpResult, CdPreview } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { HELP, OP_HELP } from './cdUtil';
import { Tip } from './cdParts';

export interface CdOpRequest { kind: string; payload: Record<string, unknown>; title?: string }

export const CdOpDialog: React.FC<{ op: CdOpRequest | null; onClose: () => void; onDone?: (r: CdOpResult) => void }> = ({ op, onClose, onDone }) => {
    const [preview, setPreview] = useState<CdPreview | null>(null);
    const [err, setErr] = useState('');
    const [reason, setReason] = useState('');
    const [tick, setTick] = useState(false);
    const [typed, setTyped] = useState('');
    const [busy, setBusy] = useState(false);
    const [result, setResult] = useState<CdOpResult | null>(null);
    useEffect(() => {
        setPreview(null); setErr(''); setReason(''); setTick(false); setTyped(''); setResult(null);
        if (!op) return;
        let alive = true;
        api.cdPreview(op.kind, op.payload).then(p => { if (alive) setPreview(p); }).catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן להכין את הפעולה')); });
        return () => { alive = false; };
    }, [op]);
    if (!op) return null;
    const needText = preview?.confirm.type === 'text';
    const expected = preview?.confirm.type === 'text' ? preview.confirm.value : '';
    const confirmed = needText ? typed.trim().toLowerCase() === expected.trim().toLowerCase() : tick;
    const ready = !!preview && preview.writes_enabled && reason.trim().length >= 3 && confirmed && !busy;
    const run = async () => {
        if (!preview) return;
        setBusy(true); setErr('');
        try {
            const r = await api.cdExecute(op.kind, op.payload, reason.trim(), needText ? typed.trim() : true);
            setResult(r);
            onDone?.(r);
        } catch (e) { setErr(apiErrorText(e, 'הפעולה נכשלה')); } finally { setBusy(false); }
    };
    return (
        <Dialog open onClose={busy ? undefined : onClose} maxWidth="sm" fullWidth data-testid="cd-op-dialog">
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Box sx={{ flex: 1 }}>{op.title || preview?.label || 'פעולה ב-C-Data'}</Box>
                {preview && <Tip title="השיטה ב-C-Data שתישלח"><Chip size="small" variant="outlined" label={preview.method} sx={{ direction: 'ltr' }} /></Tip>}
            </DialogTitle>
            <DialogContent dividers>
                {OP_HELP[op.kind] && <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{OP_HELP[op.kind]}</Typography>}
                {!preview && !err && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><CircularProgress size={18} /> בודק מול C-Data…</Box>}
                {preview && <>
                    <Alert severity="info" icon={false} sx={{ mb: 1.5 }} data-testid="cd-op-summary">
                        <Typography fontWeight={700} dir="auto">{preview.summary}</Typography>
                        {preview.cost && <Typography variant="body2" sx={{ mt: 0.5 }} dir="auto">עלות ללקוח: <b>{preview.cost}</b></Typography>}
                    </Alert>
                    {preview.warnings.map(w => <Alert key={w} severity="warning" icon={<WarnIcon />} sx={{ mb: 1 }}>{w}</Alert>)}
                    {!preview.writes_enabled && <Alert severity="error" icon={<LockIcon />} sx={{ mb: 1.5 }} data-testid="cd-op-locked">
                        <Typography fontWeight={700}>שינויים ב-C-Data חסומים</Typography>{HELP.writesOff}</Alert>}
                    {!result && preview.writes_enabled && <>
                        <TextField fullWidth size="small" label="סיבה (נשמרת ביומן ונשלחת במייל)" value={reason} onChange={e => setReason(e.target.value)} multiline minRows={2}
                            sx={{ mb: 1.5 }} inputProps={{ maxLength: 1000, 'data-testid': 'cd-op-reason' }} helperText="למשל: «הלקוח ביקש בטלפון — 3 עובדים חדשים»" />
                        {needText
                            ? <TextField fullWidth size="small" label={`להקלדה בדיוק: ${expected}`} value={typed} onChange={e => setTyped(e.target.value)}
                                error={!!typed && !confirmed} helperText="פעולה שאי אפשר לבטל — מקלידים את השם כדי לאשר" inputProps={{ dir: 'auto', 'data-testid': 'cd-op-typed' }} />
                            : <FormControlLabel control={<Checkbox checked={tick} onChange={e => setTick(e.target.checked)} data-testid="cd-op-tick" />}
                                label="בדקתי — זה שינוי בחשבון C-Data החי ויכול לעלות כסף" />}
                    </>}
                </>}
                {result && <Alert severity={result.status === 'done' ? 'success' : 'error'} sx={{ mt: 1 }} data-testid="cd-op-result">
                    <Typography fontWeight={700}>{result.status === 'done' ? 'בוצע ב-C-Data' : 'C-Data סירבה'}</Typography>
                    {result.error && <Typography variant="body2" dir="auto">{result.error}</Typography>}
                    <Typography variant="caption">נרשם ביומן הפעולות (מספר {result.id})</Typography>
                </Alert>}
                {err && <Alert severity="error" sx={{ mt: 1 }} data-testid="cd-op-error">{err}</Alert>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={busy}>{result ? 'סגירה' : 'ביטול'}</Button>
                {!result && <Tip title={!preview?.writes_enabled ? HELP.writesOff : !confirmed || reason.trim().length < 3 ? 'כתבו סיבה ואשרו' : 'שולח את הפעולה ל-C-Data עכשיו'}>
                    <Button variant="contained" color="error" onClick={run} disabled={!ready} data-testid="cd-op-execute"
                        startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}>ביצוע ב-C-Data</Button>
                </Tip>}
            </DialogActions>
        </Dialog>
    );
};
