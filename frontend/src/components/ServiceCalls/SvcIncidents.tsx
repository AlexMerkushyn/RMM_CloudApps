/**
 * «תקלה כללית» (CONCEPT.md Т37, stage 4d): one problem behind tickets of several customers. A manager opens it, adds tickets,
 * writes ONE update — the server sends it to each open ticket separately, rendered with that ticket's own fields ({customer},
 * {contact}…), and refuses a text that names one of the customers. Always a preview first. Backend: services/service_calls/incidents.py.
 * IncidentsPanel — «לוח המנהל»; IncidentBanner — the ticket card; IncidentBulkButton — the queue's mass actions.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcIncident, SvcIncidentPlan, SvcIncidentRow, SvcTicketCard } from '../../types/serviceCalls';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const docnosOf = (s: string) => s.split(/[\s,;]+/).map(x => x.trim()).filter(Boolean);

const Detail: React.FC<{ id: number | null; onClose: () => void; onChanged: () => void }> = ({ id, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<SvcIncident | null>(null);
    const [text, setText] = useState('');
    const [plan, setPlan] = useState<SvcIncidentPlan | null>(null);
    const [add, setAdd] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (id == null) return undefined;
        let alive = true;
        api.svcIncident(id).then(x => { if (alive) { setD(x); setPlan(null); setText(''); } }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }));
        return () => { alive = false; };
    }, [id, enqueueSnackbar]);
    const run = async <T,>(fn: () => Promise<T>, then: (x: T) => void) => {
        setBusy(true);
        try { then(await fn()); onChanged(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    const manage = !!d?.can_manage && d.state === 'open';
    return (
        <Dialog open={id != null} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{d?.title || 'תקלה כללית'}{d?.state === 'closed' ? ' · נסגרה' : ''}</DialogTitle>
            <DialogContent data-testid="svc-incident">
                {!d ? <Box textAlign="center" py={3}><CircularProgress /></Box> : <>
                    {d.notes && <Typography variant="body2" color="text.secondary" sx={{ mb: 1, whiteSpace: 'pre-wrap' }}>פנימי: {d.notes}</Typography>}
                    <Typography variant="subtitle2" fontWeight={700}>קריאות ({d.tickets.length})</Typography>
                    {d.tickets.map(t => (
                        <Box key={t.docno} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.25 }}>
                            <RouterLink to={`/service-calls?t=${t.docno}`} title="פתיחת הקריאה בתור"><bdi dir="ltr">{t.docno}</bdi></RouterLink>
                            <Typography variant="body2" sx={{ flex: 1 }}>{t.company || '—'} · {t.details || ''}</Typography>
                            <Chip size="small" variant="outlined" label={t.state_label} title="המצב של הקריאה בפורטל" />
                            {manage && <Tooltip describeChild title="הוצאה — הקריאה כבר לא חלק מהתקלה הכללית (היא עצמה לא משתנה)"><span><Button size="small" color="inherit" disabled={busy} onClick={() => run(() => api.svcIncidentRemove(d.id, t.docno), setD)}>הוצאה</Button></span></Tooltip>}
                        </Box>
                    ))}
                    {manage && <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
                        <TextField size="small" placeholder="מספרי קריאות (רווח / פסיק)" value={add} onChange={e => setAdd(e.target.value)} sx={{ flex: 1 }} />
                        <Tooltip describeChild title="הוספת הקריאות שמספריהן כתובים לתקלה הכללית"><span><Button size="small" disabled={busy || !docnosOf(add).length} onClick={() => run(() => api.svcIncidentAdd(d.id, docnosOf(add)), x => {
                            setD(x); setAdd('');
                            if (x.result?.skipped.length) enqueueSnackbar(x.result.skipped.map(s => `${s.docno}: ${s.why}`).join(' · '), { variant: 'warning' });
                        })}>הוספה</Button></span></Tooltip>
                    </Box>}
                    {manage && <Paper variant="outlined" sx={{ p: 1.5, mt: 2, borderRadius: 2 }}>
                        <Typography variant="subtitle2" fontWeight={700}>עדכון ללקוחות</Typography>
                        <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>
                            העדכון נשלח לכל קריאה פתוחה בנפרד, כתשובה ל-Priority. אל תכתבו שם של לקוח — השתמשו ב-{'{customer}'} / {'{contact}'}, והם יוחלפו בפרטים של כל קריאה.
                        </Typography>
                        <TextField fullWidth multiline minRows={3} value={text} onChange={e => { setText(e.target.value); setPlan(null); }} inputProps={{ 'data-testid': 'svc-incident-text', maxLength: 8000 }} />
                        {plan && <Box sx={{ mt: 1 }}>
                            <Alert severity="info">יישלח ל-{plan.send} קריאות{plan.skipped.length ? ` · דילוג: ${plan.skipped.map(s => `${s.docno} (${s.why})`).join(', ')}` : ''}</Alert>
                            {plan.preview?.map(p => <Typography key={p.docno} variant="body2" sx={{ mt: 0.5, whiteSpace: 'pre-wrap' }}><bdi dir="ltr">{p.docno}</bdi>: {p.text}</Typography>)}
                        </Box>}
                        <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
                            <Tooltip describeChild title="תצוגה מקדימה — מראה איך העדכון ייראה בכל קריאה ולאילו קריאות הוא יישלח; עוד לא שולח כלום"><span><Button size="small" variant="outlined" disabled={busy || !text.trim()} onClick={() => run(() => api.svcIncidentUpdate(d.id, text, true), setPlan)} data-testid="svc-incident-preview">תצוגה מקדימה</Button></span></Tooltip>
                            {plan && plan.send > 0 && <Tooltip describeChild title="שולח את העדכון לכל קריאה פתוחה בנפרד, כתשובה ללקוח ב-Priority"><span><Button size="small" variant="contained" disabled={busy} onClick={() => run(() => api.svcIncidentUpdate(d.id, text, false), r => {
                                enqueueSnackbar(`נשלח ל-${r.send} קריאות`, { variant: 'success' }); setText(''); setPlan(null); api.svcIncident(d.id).then(setD).catch(() => undefined);
                            })}>שליחה ל-{plan.send} קריאות</Button></span></Tooltip>}
                        </Box>
                    </Paper>}
                    {d.updates.length > 0 && <>
                        <Typography variant="subtitle2" fontWeight={700} sx={{ mt: 2 }}>עדכונים שנשלחו</Typography>
                        {d.updates.map(u => (
                            <Box key={u.id} sx={{ py: 0.5, borderBottom: 1, borderColor: 'divider' }}>
                                <Typography variant="caption" color="text.secondary">{when(u.at)} · {u.by} · נשלח ל-{u.sent}</Typography>
                                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{u.text}</Typography>
                            </Box>
                        ))}
                    </>}
                </>}
            </DialogContent>
            <DialogActions>
                {manage && <Tooltip describeChild title="סגירת התקלה הכללית — הקריאות עצמן נשארות פתוחות"><span><Button color="warning" disabled={busy} onClick={() => { if (window.confirm('לסגור את התקלה? הקריאות עצמן נשארות פתוחות.')) run(() => api.svcIncidentClose(d!.id), setD); }}>סגירת התקלה</Button></span></Tooltip>}
                <Button onClick={onClose}>סגירה</Button>
            </DialogActions>
        </Dialog>
    );
};

const NewDialog: React.FC<{ open: boolean; docnos?: string[]; onClose: () => void; onCreated: (x: SvcIncident) => void }> = ({ open, docnos, onClose, onCreated }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState({ title: '', notes: '', docnos: '' });
    useEffect(() => { if (open) Promise.resolve().then(() => setF({ title: '', notes: '', docnos: (docnos || []).join(' ') })); }, [open, docnos]);
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>תקלה כללית חדשה</DialogTitle>
            <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }}>
                <TextField size="small" label="כותרת" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} inputProps={{ maxLength: 200, 'data-testid': 'svc-incident-title' }} />
                <TextField size="small" label="הערות פנימיות (לא נשלחות)" multiline minRows={2} value={f.notes} onChange={e => setF({ ...f, notes: e.target.value })} />
                <TextField size="small" label="מספרי קריאות" title="מספרי הקריאות שקשורות לתקלה, מופרדים ברווח או בפסיק" multiline minRows={2} value={f.docnos} onChange={e => setF({ ...f, docnos: e.target.value })} />
            </DialogContent>
            <DialogActions>
                <Button color="inherit" onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={!f.title.trim()} onClick={async () => {
                    try {
                        const x = await api.svcIncidentCreate({ title: f.title, notes: f.notes, docnos: docnosOf(f.docnos) });
                        if (x.result?.skipped.length) enqueueSnackbar(x.result.skipped.map(s => `${s.docno}: ${s.why}`).join(' · '), { variant: 'warning' });
                        onCreated(x);
                    } catch (e) { enqueueSnackbar(apiErrorText(e, 'היצירה נכשלה'), { variant: 'error' }); }
                }}>יצירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/** «לוח המנהל» → «תקלות כלליות» */
export const IncidentsPanel: React.FC = () => {
    const [rows, setRows] = useState<SvcIncidentRow[] | null>(null);
    const [canManage, setCanManage] = useState(false);
    const [open, setOpen] = useState<number | null>(null);
    const [creating, setCreating] = useState(false);
    const [tick, setTick] = useState(0);
    const reload = useCallback(() => setTick(x => x + 1), []);
    useEffect(() => {
        let alive = true;
        api.svcIncidents().then(r => {
            if (!alive) return;
            const week = Date.now() - 7 * 86400000;          // open ones, and the ones closed in the last week
            setRows(r.incidents.filter(x => x.state === 'open' || (x.closed_at && new Date(x.closed_at).getTime() > week)));
            setCanManage(r.can_manage);
        }).catch(() => undefined);
        return () => { alive = false; };
    }, [tick]);
    if (!rows) return null;
    const shown = rows;
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }} data-testid="svc-incidents">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }} title="תקלה אחת שפוגעת בכמה לקוחות — הקריאות שלה מקובצות, והעדכונים ללקוחות נשלחים מכאן לכל קריאה בנפרד">תקלות כלליות</Typography>
                {canManage && <Tooltip describeChild title="תקלה כללית חדשה — כותרת, הערות פנימיות ומספרי הקריאות שקשורות אליה"><Button size="small" variant="outlined" onClick={() => setCreating(true)} data-testid="svc-incident-new">תקלה כללית חדשה</Button></Tooltip>}
            </Box>
            {shown.length === 0 && <Typography variant="body2" color="text.secondary">אין תקלה כללית פתוחה.</Typography>}
            {shown.map(r => (
                <Box key={r.id} title="פתיחת התקלה: הקריאות שלה ועדכון ללקוחות" sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, cursor: 'pointer' }} onClick={() => setOpen(r.id)}>
                    <Chip size="small" color={r.state === 'open' ? 'error' : 'default'} label={r.state === 'open' ? 'פתוחה' : 'נסגרה'} />
                    <Typography variant="body2" fontWeight={600} sx={{ flex: 1 }}>{r.title}</Typography>
                    <Typography variant="caption" color="text.secondary">{r.tickets} קריאות · {when(r.created_at)}</Typography>
                </Box>
            ))}
            <Detail id={open} onClose={() => setOpen(null)} onChanged={reload} />
            <NewDialog open={creating} onClose={() => setCreating(false)} onCreated={x => { setCreating(false); reload(); setOpen(x.id); }} />
        </Paper>
    );
};

/** the card: «חלק מתקלה כללית» */
export const IncidentBanner: React.FC<{ t: SvcTicketCard }> = ({ t }) => {
    if (!t.incident) return null;
    const last = t.incident.updates[0];
    return (
        <Alert severity="warning" sx={{ mb: 1.5 }} data-testid="svc-incident-banner">
            חלק מתקלה כללית: <b>{t.incident.title}</b> ({t.incident.tickets} קריאות). העדכונים ללקוחות נשלחים מ«לוח המנהל».
            {last && <Typography variant="body2" sx={{ mt: 0.5 }}>עדכון אחרון ({when(last.at)}): {last.text}</Typography>}
        </Alert>
    );
};

/** the queue: the marked tickets → an open incident or a new one (a manager) */
export const IncidentBulkButton: React.FC<{ docnos: string[]; onDone: () => void }> = ({ docnos, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    const [rows, setRows] = useState<SvcIncidentRow[]>([]);
    const [pick, setPick] = useState<number | ''>('');
    const [creating, setCreating] = useState(false);
    return (
        <>
            <Tooltip describeChild title="תקלה כללית… — מצרף את הקריאות המסומנות לתקלה כללית פתוחה או חדשה; העדכונים ללקוחות נשלחים מ«לוח המנהל»">
                <Button size="small" variant="outlined" color="inherit" onClick={async () => {
                    try { setRows((await api.svcIncidents('open')).incidents); } catch { setRows([]); }
                    setPick(''); setOpen(true);
                }} data-testid="svc-bulk-incident">תקלה כללית…</Button>
            </Tooltip>
            <Dialog open={open} onClose={() => setOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>{docnos.length} קריאות לתקלה כללית</DialogTitle>
                <DialogContent sx={{ pt: '8px !important' }}>
                    <TextField select fullWidth size="small" label="תקלה פתוחה" value={pick} onChange={e => setPick(Number(e.target.value))}>
                        {rows.map(r => <MenuItem key={r.id} value={r.id}>{r.title} ({r.tickets})</MenuItem>)}
                    </TextField>
                    <Button size="small" sx={{ mt: 1 }} onClick={() => { setOpen(false); setCreating(true); }}>או תקלה כללית חדשה…</Button>
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setOpen(false)}>ביטול</Button>
                    <Button variant="contained" disabled={pick === ''} onClick={async () => {
                        try {
                            const x = await api.svcIncidentAdd(Number(pick), docnos);
                            enqueueSnackbar(`צורפו ${x.result?.added.length || 0}${x.result?.skipped.length ? ` · דילוג: ${x.result.skipped.map(s => `${s.docno} (${s.why})`).join(', ')}` : ''}`, { variant: 'success' });
                            setOpen(false); onDone();
                        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
                    }}>צירוף</Button>
                </DialogActions>
            </Dialog>
            <NewDialog open={creating} docnos={docnos} onClose={() => setCreating(false)} onCreated={() => { setCreating(false); onDone(); enqueueSnackbar('התקלה נוצרה — העדכונים נשלחים מ«לוח המנהל»', { variant: 'success' }); }} />
        </>
    );
};
