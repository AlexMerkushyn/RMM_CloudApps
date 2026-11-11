/**
 * The confirmation of a change of the PBX limits (docs/asterisc/STAGE_C_DESIGN.md, step C2): the portal first asks the PBX what WOULD change (nothing is
 * written), shows «was → will be», asks for a reason, and writes only what was shown (the digest of the preview travels with the confirmation).
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { api } from '../../api/client';
import type { TpChangeItem, TpChangePreview } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const show = (v: unknown) => (Array.isArray(v) ? v.join('  ') : v === null || v === undefined ? 'ללא הגבלה' : String(v));
const FIELD: Record<string, string> = { patterns: 'תבניות', maxchans: 'שיחות בו-זמנית', max_contacts: 'מכשירים למספר' };

export const TpRestChange: React.FC<{ items: TpChangeItem[]; onClose: () => void; onDone: () => void }> = ({ items, onClose, onDone }) => {
    const [previews, setPreviews] = useState<TpChangePreview[] | null>(null);
    const [error, setError] = useState('');
    const [reason, setReason] = useState('');
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState<string[] | null>(null);
    useEffect(() => {
        let live = true;
        (async () => {
            try {
                const out: TpChangePreview[] = [];
                for (const it of items) out.push(await api.tpRestrictionPreview(it.op, it.args));
                if (live) setPreviews(out);
            } catch (e) { if (live) setError(apiErrorText(e, 'התצוגה המקדימה נכשלה')); }
        })();
        return () => { live = false; };
    }, [items]);
    const changed = (previews ?? []).map((p, i) => ({ p, it: items[i] })).filter(x => x.p.changed);
    const apply = async () => {
        setBusy(true); setError('');
        const ids: string[] = [];
        try {
            for (const { p, it } of changed) {
                const r = await api.tpRestrictionApply(it.op, it.args, reason.trim(), p.digest);
                if (r.change_id) ids.push(r.change_id);
            }
            setDone(ids);
        } catch (e) { setError(`${apiErrorText(e, 'הכתיבה נכשלה')}${ids.length ? ` — בוצעו ${ids.length} שינויים לפני הכשל` : ''}`); }
        finally { setBusy(false); }
    };
    return (
        <Dialog open onClose={busy ? undefined : (done ? () => { onDone(); onClose(); } : onClose)} maxWidth="md" fullWidth data-testid="tp-rest-dialog">
            <DialogTitle>{done ? 'השינוי בוצע' : 'אישור שינוי הגבלות במרכזייה'}</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 1.5 }}>
                {!previews && !error && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><CircularProgress size={18} /><Typography variant="body2">בודקים מול המרכזייה מה ישתנה…</Typography></Box>}
                {error && <Alert severity="error">{error}</Alert>}
                {previews && !done && (changed.length === 0
                    ? <Alert severity="info">אין מה לשנות — המרכזייה כבר במצב הזה.</Alert>
                    : <>
                        <Typography variant="body2">זה מה שישתנה במרכזייה (עדיין לא נכתב דבר). השינוי נשמר עם אפשרות ביטול, הפעלה מחדש של ההגדרות לוקחת כמה שניות ושיחות פעילות לא נקטעות.</Typography>
                        <Table size="small"><TableHead><TableRow><TableCell>איפה</TableCell><TableCell>מה</TableCell><TableCell>היה</TableCell><TableCell>יהיה</TableCell></TableRow></TableHead>
                            <TableBody>{changed.flatMap(({ p }) => p.diff).map((d, i) => (
                                <TableRow key={i}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{d.object}</TableCell><TableCell>{FIELD[d.field] ?? d.field}</TableCell>
                                    <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{show(d.before)}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'start', fontWeight: 600 }}>{show(d.after)}</TableCell></TableRow>))}</TableBody></Table>
                        {changed.some(c => c.p.op === 'ext.max_contacts.set') && <Alert severity="warning">אם על מספר רשומים יותר מכשירים מהמגבלה החדשה, מכשיר קיים לא יוסר מיד — כשיירשם מכשיר חדש, המרכזייה תנתק את הוותיק ביותר.</Alert>}
                        {changed.some(c => c.p.note) && <Alert severity="info">{changed.map(c => c.p.note).filter(Boolean).join(' · ')}</Alert>}
                        <TextField size="small" label="סיבה לשינוי (חובה)" value={reason} onChange={e => setReason(e.target.value)} slotProps={{ htmlInput: { maxLength: 200, 'data-testid': 'tp-rest-reason' } }} />
                    </>)}
                {done && <Alert severity="success">{done.length ? `בוצע (${done.length}). מזהי שינוי לביטול: ${done.join(', ')}` : 'לא היה מה לשנות.'} Creator קיבל הודעה במייל.</Alert>}
            </DialogContent>
            <DialogActions>
                {done ? <Button variant="contained" onClick={() => { onDone(); onClose(); }}>סגירה</Button> : <>
                    <Button onClick={onClose} disabled={busy}>ביטול</Button>
                    {changed.length > 0 && <Button variant="contained" color="warning" onClick={apply} disabled={busy || reason.trim().length < 3} data-testid="tp-rest-apply">{busy ? 'כותבים…' : 'אישור וביצוע'}</Button>}
                </>}
            </DialogActions>
        </Dialog>
    );
};
