/**
 * «קריאות שירות» ↔ «טלפוניה» (CONCEPT.md Т31, stage 4a) — the portal's call journal only, nothing is sent to the PBX.
 * CallsBlock — «שיחות» in the ticket card: tied calls (one click → «טלפון» time, never twice) and suggestions by the contact's number.
 * CallTicketsDialog — from a call (the journal row, the incoming-call card): the open tickets of its company / its number, «קישור».
 * Who sees a call is «טלפוניה»'s rule (services/service_calls/calls.visible_cond).
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Typography } from '@mui/material';
import type { TpMyDevice } from '../../types/telephony';
import { CallMade as OutIcon, CallReceived as InIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcCallRow, SvcCallTicket, SvcTicketCard } from '../../types/serviceCalls';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const dur = (s: number | null) => (s == null ? '' : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`);

const CallLine: React.FC<{ c: SvcCallRow; children?: React.ReactNode }> = ({ c, children }) => (
    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, flexWrap: 'wrap' }}>
        {c.direction === 'out' ? <OutIcon fontSize="small" color="action" /> : <InIcon fontSize="small" color="action" />}
        <Typography variant="body2">{when(c.started_at)}</Typography>
        {c.number && <Typography variant="body2" dir="ltr">{c.number}</Typography>}
        {c.ext && <Chip size="small" variant="outlined" label={`פנימי ${c.ext}`} />}
        <Chip size="small" variant="outlined" color={c.disposition === 'answered' ? 'success' : 'default'} label={`${c.disposition_label || '—'}${c.duration_s ? ` · ${dur(c.duration_s)}` : ''}`} />
        <Box sx={{ flex: 1 }} />
        {children}
    </Box>
);

/** the card: «שיחות» (null = the module is off or I see no calls) */
export const CallsBlock: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const calls = t.calls;
    if (!calls || (calls.linked.length === 0 && calls.suggested.length === 0)) return null;
    const run = async (fn: () => Promise<SvcTicketCard>, ok?: string) => {
        setBusy(true);
        try { onCard(await fn()); if (ok) enqueueSnackbar(ok, { variant: 'success' }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: 2 }} data-testid="svc-calls">
            <Typography variant="subtitle2" fontWeight={700}>שיחות</Typography>
            {calls.linked.map(c => (
                <CallLine key={c.id} c={c}>
                    {c.timed ? <Chip size="small" color="success" variant="outlined" label="נרשם כזמן" />
                        : t.can_work && c.mine && c.duration_s ? <Button size="small" disabled={busy} onClick={() => run(() => api.svcCallTime(t.docno, c.id), 'נרשם זמן «טלפון»')} data-testid="svc-call-time">רישום כזמן</Button> : null}
                    {t.can_work && !c.timed && <Button size="small" color="inherit" disabled={busy} onClick={() => run(() => api.svcCallUnlink(t.docno, c.id))}>ביטול קישור</Button>}
                </CallLine>
            ))}
            {calls.hidden > 0 && <Typography variant="caption" color="text.secondary">ועוד {calls.hidden} שיחות שאין לך הרשאה לראות</Typography>}
            {calls.suggested.length > 0 && <>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>שיחות מהמספר של איש הקשר — לקשר לקריאה?</Typography>
                {calls.suggested.map(c => (
                    <CallLine key={c.id} c={c}>
                        {t.can_work && <Button size="small" disabled={busy} onClick={() => run(() => api.svcCallLink(t.docno, c.id))} data-testid="svc-call-link">קישור</Button>}
                    </CallLine>
                ))}
            </>}
        </Paper>
    );
};

/** from a call: the open tickets of its company / its number */
export const CallTicketsDialog: React.FC<{ callId: string | null; canWrite: boolean; onClose: () => void }> = ({ callId, canWrite, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<SvcCallTicket[] | null>(null);
    const [tick, setTick] = useState(0);
    useEffect(() => {
        if (!callId) return undefined;
        let alive = true;
        api.svcCallTickets(callId).then(x => { if (alive) setRows(x); })
            .catch(e => { if (alive) { setRows([]); enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }); } });
        return () => { alive = false; };
    }, [callId, tick, enqueueSnackbar]);
    const close = () => { setRows(null); onClose(); };
    return (
        <Dialog open={!!callId} onClose={close} maxWidth="sm" fullWidth>
            <DialogTitle>קריאות פתוחות לשיחה</DialogTitle>
            <DialogContent data-testid="svc-call-tickets">
                {!rows ? <Box textAlign="center" py={3}><CircularProgress /></Box>
                    : rows.length === 0 ? <Typography color="text.secondary">אין קריאות פתוחות של החברה או של המספר.</Typography>
                        : rows.map(t => (
                            <Box key={t.docno} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.75, borderBottom: 1, borderColor: 'divider', flexWrap: 'wrap' }}>
                                {t.vip && <StarIcon color="warning" fontSize="small" />}
                                <RouterLink to={`/service-calls?t=${t.docno}`} onClick={close}><bdi dir="ltr">{t.docno}</bdi></RouterLink>
                                <Typography variant="body2" sx={{ flex: 1, minWidth: 140 }}>{t.details || '—'}{t.contact_name ? ` · ${t.contact_name}` : ''}</Typography>
                                <Chip size="small" variant="outlined" label={t.state_label} />
                                {t.linked ? <Chip size="small" color="success" label="מקושרת" />
                                    : canWrite && callId && <Button size="small" onClick={async () => {
                                        try { await api.svcCallLink(t.docno, callId); setTick(x => x + 1); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הקישור נכשל'), { variant: 'error' }); }
                                    }}>קישור</Button>}
                            </Box>
                        ))}
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>הקריאות של החברה של השיחה, וקריאות שאיש הקשר שלהן מתקשר מהמספר הזה.</Typography>
            </DialogContent>
            <DialogActions><Button onClick={close}>סגירה</Button></DialogActions>
        </Dialog>
    );
};

/** «התקשרות דרך המרכזייה» next to the phone (owner 2026-11-21): the PBX rings my phone (one device or all), then dials the ticket's
 * number — only the ticket's own numbers; the server checks the telephony rights, my internal number and the number itself. */
export const DialButton: React.FC<{ t: SvcTicketCard; onDone: () => void }> = ({ t, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [opts, setOpts] = useState<{ which: string; label: string; number: string }[] | null>(null);
    const [pick, setPick] = useState<{ numbers: { which: string; label: string; number: string }[]; devices: TpMyDevice[] } | null>(null);
    const [which, setWhich] = useState('contact');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcDialOptions(t.docno).then(r => { if (alive) setOpts(r.can ? r.numbers : []); }).catch(() => { if (alive) setOpts([]); });
        return () => { alive = false; };
    }, [t.docno]);
    if (!opts || opts.length === 0) return null;
    const dial = async (w: string, device?: string | null) => {
        setBusy(true);
        try { const r = await api.svcDial(t.docno, w, device); enqueueSnackbar(`הטלפון שלך (${r.ext}) מצלצל — כשעונים, המרכזייה מחייגת ל-${r.number}`, { variant: 'success' }); setPick(null); onDone(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'ההתקשרות נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    const start = async () => {
        let devices: TpMyDevice[] = [];
        try { const d = await api.tpMyDevices(); if (!d.ready) { enqueueSnackbar(d.reason || 'אי אפשר להתקשר מהפורטל עכשיו', { variant: 'warning' }); return; } devices = d.devices; } catch { /* the server says why */ }
        if (opts.length === 1 && devices.length <= 1) { dial(opts[0].which); return; }
        setWhich(opts[0].which); setPick({ numbers: opts, devices });
    };
    return (
        <>
            <Button size="small" disabled={busy} onClick={start} data-testid="svc-dial">התקשרות דרך המרכזייה</Button>
            <Dialog open={!!pick} onClose={() => setPick(null)} maxWidth="xs" fullWidth>
                <DialogTitle>התקשרות דרך המרכזייה</DialogTitle>
                <DialogContent>
                    {pick && pick.numbers.length > 1 && <>
                        <Typography variant="body2" fontWeight={600}>לאיזה מספר</Typography>
                        {pick.numbers.map(n => <Box key={n.which}><Button size="small" variant={which === n.which ? 'contained' : 'text'} onClick={() => setWhich(n.which)}>{n.label}: <bdi dir="ltr">{n.number}</bdi></Button></Box>)}
                    </>}
                    <Typography variant="body2" fontWeight={600} sx={{ mt: 1 }}>מאיזה מכשיר שלי</Typography>
                    <Box><Button size="small" disabled={busy} onClick={() => dial(which)}>כל המכשירים שלי</Button></Box>
                    {pick?.devices.map(d => <Box key={d.id}><Button size="small" disabled={busy} onClick={() => dial(which, d.id)}>{d.kind_label} · {d.label}</Button></Box>)}
                </DialogContent>
                <DialogActions><Button onClick={() => setPick(null)}>ביטול</Button></DialogActions>
            </Dialog>
        </>
    );
};
