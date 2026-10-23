/**
 * «שינויים»: what changed in the C-Data account between two reads (services/cdata/changes.py) — quantities, renewals, new /
 * removed subscriptions, prices, customers' details, credit limits — and where from: the portal (an operation), by itself
 * (a renewal, prices), or NOT from the portal (someone worked in C-Data's own site / another API user). Those stay in the
 * bell and the overview until a person marks them checked (with a note); nothing here changes anything in C-Data.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, InputAdornment, MenuItem, Paper, Table, TableBody, TableCell,
    TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { alpha } from '@mui/material/styles';
import { DoneAll as ReviewIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { CdChange, CdChangesList } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { apiErrorText } from '../../utils/passwords';
import { CHANGE_SOURCE, HELP, type CdPerms, dt } from './cdUtil';
import { ChangeDiff, Help, SourceChip, Tip, TipButton } from './cdParts';
import { ProductTip } from './CdProductTip';

const DAYS = [{ v: 7, label: '7 ימים' }, { v: 30, label: '30 יום' }, { v: 90, label: '3 חודשים' }, { v: 365, label: 'שנה' }];

export const CdChanges: React.FC<{ reload: number; perms: CdPerms; onOpenSub: (id: number) => void; onOpenCustomer: (id: number) => void }> = (
    { reload, perms, onOpenSub, onOpenCustomer }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<CdChangesList | null>(null);
    const [source, setSource] = useState('');
    const [open, setOpen] = useState(false);
    const [days, setDays] = useState(90);
    const [q, setQ] = useState('');
    const [picked, setPicked] = useState<number[]>([]);
    const [ask, setAsk] = useState<number[] | null>(null);
    const [note, setNote] = useState('');
    const [busy, setBusy] = useState(false);
    const [tick, setTick] = useState(0);
    const canReview = perms.orders || perms.customers || perms.admin || perms.settingsWrite;
    useEffect(() => {
        api.cdChanges({ days, limit: 1000, ...(open ? { unreviewed: true } : source ? { source } : {}) })
            .then(d => { setData(d); setPicked([]); }).catch(() => setData({ items: [], counts: {}, unreviewed: 0 }));
    }, [reload, days, source, open, tick]);
    const rows = useMemo(() => (data?.items || []).filter(c => !q.trim()
        || `${c.name} ${c.customer_name} ${c.text} ${c.reviewed_by || ''} ${c.review_note || ''}`.toLowerCase().includes(q.trim().toLowerCase())), [data, q]);
    if (!data) return null;
    const reviewable = (c: CdChange) => c.source === 'outside' && !c.reviewed_at;
    const openRow = (c: CdChange) => (c.entity === 'subscription' ? onOpenSub(c.account_id) : onOpenCustomer(c.account_id));
    const review = async () => {
        if (!ask) return;
        setBusy(true);
        try {
            const r = await api.cdReviewChanges(ask, note.trim());
            enqueueSnackbar(`סומנו כנבדקו: ${r.reviewed}`, { variant: 'success' });
            setAsk(null); setNote(''); setTick(n => n + 1);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לסמן'), { variant: 'error' }); }
        setBusy(false);
    };
    const shownReviewable = rows.filter(reviewable).map(c => c.id);
    return (
        <Box data-testid="cd-changes">
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="body2" color="text.secondary">מה השתנה בחשבון C-Data בין קריאה לקריאה, ומאיפה</Typography><Help text={HELP.changes} />
                <Box sx={{ flex: 1 }} />
                <TextField size="small" placeholder="חיפוש: לקוח, מוצר, שינוי, הערה…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 260 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <TextField select size="small" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 120 }} label="תקופה">
                    {DAYS.map(d => <MenuItem key={d.v} value={d.v}>{d.label}</MenuItem>)}
                </TextField>
            </Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Tip title="שינויים שלא נעשו מהפורטל ועוד לא נבדקו — הם בפעמון ובסקירה עד שמסמנים «נבדק»">
                    <Chip label={`לבדיקה (${data.unreviewed})`} color={open ? 'error' : data.unreviewed ? 'error' : 'default'} variant={open ? 'filled' : 'outlined'}
                        onClick={() => { setOpen(!open); setSource(''); }} data-testid="cd-changes-open" />
                </Tip>
                {(['outside', 'portal', 'auto'] as const).map(k => <Tip key={k} title={CHANGE_SOURCE[k].help}>
                    <Chip label={`${CHANGE_SOURCE[k].label} (${data.counts[k] || 0})`} color={source === k ? CHANGE_SOURCE[k].color : 'default'}
                        variant={source === k ? 'filled' : 'outlined'} onClick={() => { setSource(source === k ? '' : k); setOpen(false); }} data-testid={`cd-changes-${k}`} />
                </Tip>)}
                <Box sx={{ flex: 1 }} />
                {canReview && shownReviewable.length > 0 && <TipButton help={HELP.review} size="small" variant="outlined" startIcon={<ReviewIcon />}
                    disabled={!picked.length} onClick={() => setAsk(picked)} data-testid="cd-changes-review">סימון כנבדק ({picked.length})</TipButton>}
            </Box>
            {data.unreviewed > 0 && !open && <Alert severity="error" sx={{ mb: 1 }}>
                {data.unreviewed} שינויים בחשבון לא נעשו מהפורטל ועוד לא נבדקו. אם אף אחד מאיתנו לא עשה אותם באתר של C-Data — בדקו מי נכנס לחשבון והחליפו את הסיסמה.
            </Alert>}
            {!data.items.length && <Typography color="text.secondary">אין שינויים בתקופה הזו. השינויים נרשמים מהקריאה השנייה של החשבון ואילך (הראשונה היא נקודת ההתחלה).</Typography>}
            {data.items.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 340px)' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow>
                        {canReview && <TableCell padding="checkbox">
                            <Tip title="בחירת כל מה שמוצג ועוד לא נבדק"><Checkbox size="small" disabled={!shownReviewable.length}
                                checked={!!shownReviewable.length && shownReviewable.every(id => picked.includes(id))}
                                onChange={e => setPicked(e.target.checked ? shownReviewable : [])} /></Tip></TableCell>}
                        <TableCell>מתי</TableCell><TableCell>מקור</TableCell><TableCell>לקוח</TableCell><TableCell>מה</TableCell><TableCell>השינוי</TableCell>
                        <TableCell><Tip title="סנכרון — נמצא בקריאה התקופתית; פעולה — בקריאה מיד אחרי פעולה מהפורטל"><span>זוהה ב</span></Tip></TableCell>
                    </TableRow></TableHead>
                    <TableBody>{rows.map(c => <TableRow key={c.id} hover data-testid="cd-change" sx={{ bgcolor: reviewable(c) ? t => alpha(t.palette.error.main, 0.06) : undefined }}>
                        {canReview && <TableCell padding="checkbox">{reviewable(c) && <Checkbox size="small" checked={picked.includes(c.id)}
                            onChange={e => setPicked(e.target.checked ? [...picked, c.id] : picked.filter(x => x !== c.id))} />}</TableCell>}
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(c.at)}</TableCell>
                        <TableCell><SourceChip c={c} /></TableCell>
                        <TableCell dir="auto">{c.customer_name}</TableCell>
                        <TableCell dir="auto"><Box component="span" sx={{ cursor: 'pointer', '&:hover': { textDecoration: 'underline' } }} onClick={() => openRow(c)}>
                            {c.entity === 'subscription' ? <ProductTip name={c.name} /> : 'פרטי הלקוח'}</Box></TableCell>
                        <TableCell><ChangeDiff c={c} /></TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{c.detected_by === 'operation' ? 'פעולה' : 'סנכרון'}{c.operation_id ? ` · #${c.operation_id}` : ''}
                            {canReview && reviewable(c) && <Button size="small" sx={{ ml: 1 }} onClick={() => setAsk([c.id])}>נבדק</Button>}</TableCell>
                    </TableRow>)}</TableBody>
                </Table>
            </Paper>}
            <Dialog open={!!ask} onClose={() => !busy && setAsk(null)} maxWidth="sm" fullWidth>
                <DialogTitle>סימון כנבדק — {ask?.length} שינויים</DialogTitle>
                <DialogContent>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{HELP.review}</Typography>
                    <TextField autoFocus fullWidth multiline minRows={2} label="מה זה היה? (לא חובה)" placeholder="למשל: אני הגדלתי באתר של C-Data לבקשת הלקוח"
                        value={note} onChange={e => setNote(e.target.value)} inputProps={{ maxLength: 1000 }} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setAsk(null)} disabled={busy}>ביטול</Button>
                    <Button variant="contained" onClick={review} disabled={busy} data-testid="cd-changes-review-ok">סימון כנבדק</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
