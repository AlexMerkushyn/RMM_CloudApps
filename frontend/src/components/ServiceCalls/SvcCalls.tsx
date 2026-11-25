/**
 * «קריאות שירות» ↔ «טלפוניה» (CONCEPT.md Т31, stage 4a) — the portal's call journal only, nothing is sent to the PBX.
 * CallsBlock — «שיחות» in the ticket card: tied calls (one click → «טלפון» time, never twice) and suggestions by the contact's number.
 * CallTicketsDialog — from a call (the journal row, the incoming-call card): the open tickets of its company / its number, «קישור».
 * Who sees a call is «טלפוניה»'s rule (services/service_calls/calls.visible_cond).
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Paper, Typography, Tooltip } from '@mui/material';
import type { TpMyDevice } from '../../types/telephony';
import { DevicePickDialog } from '../Telephony/TpDevicePick';
import { CallMade as OutIcon, CallReceived as InIcon, Phone as PhoneIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcCallRow, SvcCallTicket, SvcTicketCard } from '../../types/serviceCalls';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const dur = (s: number | null) => (s == null ? '' : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`);

const CallLine: React.FC<{ c: SvcCallRow; children?: React.ReactNode }> = ({ c, children }) => (
    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, flexWrap: 'wrap' }}>
        <Tooltip describeChild title={c.direction === 'out' ? 'שיחה יוצאת' : 'שיחה נכנסת'}>{c.direction === 'out' ? <OutIcon fontSize="small" color="action" /> : <InIcon fontSize="small" color="action" />}</Tooltip>
        <Typography variant="body2" title="מתי השיחה התחילה">{when(c.started_at)}</Typography>
        {c.number && <Typography variant="body2" dir="ltr" title="המספר החיצוני של השיחה">{c.number}</Typography>}
        {c.ext && <Tooltip describeChild title="המספר הפנימי שענה / התקשר"><Chip size="small" variant="outlined" label={`פנימי ${c.ext}`} /></Tooltip>}
        <Tooltip describeChild title="איך השיחה הסתיימה, ומשך השיחה (דקות:שניות)"><Chip size="small" variant="outlined" color={c.disposition === 'answered' ? 'success' : 'default'} label={`${c.disposition_label || '—'}${c.duration_s ? ` · ${dur(c.duration_s)}` : ''}`} /></Tooltip>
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
            <Typography variant="subtitle2" fontWeight={700} title="שיחות מ«טלפוניה» שקושרו לקריאה, והצעות לקישור">שיחות</Typography>
            {calls.linked.map(c => (
                <CallLine key={c.id} c={c}>
                    {c.timed ? <Tooltip describeChild title="השיחה כבר נרשמה כזמן «טלפון» על הקריאה"><Chip size="small" color="success" variant="outlined" label="נרשם כזמן" /></Tooltip>
                        : t.can_work && c.mine && c.duration_s ? <Tooltip describeChild title="רישום כזמן — מוסיף לקריאה רשומת זמן «טלפון» באורך השיחה (לא פעמיים על אותו זמן)">
                            <span><Button size="small" disabled={busy} onClick={() => run(() => api.svcCallTime(t.docno, c.id), 'נרשם זמן «טלפון»')} data-testid="svc-call-time">רישום כזמן</Button></span>
                        </Tooltip> : null}
                    {t.can_work && !c.timed && <Tooltip describeChild title="ביטול קישור — השיחה כבר לא תהיה קשורה לקריאה"><span><Button size="small" color="inherit" disabled={busy} onClick={() => run(() => api.svcCallUnlink(t.docno, c.id))}>ביטול קישור</Button></span></Tooltip>}
                </CallLine>
            ))}
            {calls.hidden > 0 && <Typography variant="caption" color="text.secondary">ועוד {calls.hidden} שיחות שאין לך הרשאה לראות</Typography>}
            {calls.suggested.length > 0 && <>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>שיחות מהמספר של איש הקשר — לקשר לקריאה?</Typography>
                {calls.suggested.map(c => (
                    <CallLine key={c.id} c={c}>
                        {t.can_work && <Tooltip describeChild title="קישור — מקשר את השיחה לקריאה"><span><Button size="small" disabled={busy} onClick={() => run(() => api.svcCallLink(t.docno, c.id))} data-testid="svc-call-link">קישור</Button></span></Tooltip>}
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
                                {t.vip && <Tooltip describeChild title="קריאת VIP"><StarIcon color="warning" fontSize="small" /></Tooltip>}
                                <Tooltip describeChild title="פתיחת הקריאה בתור"><RouterLink to={`/service-calls?t=${t.docno}`} onClick={close}><bdi dir="ltr">{t.docno}</bdi></RouterLink></Tooltip>
                                <Typography variant="body2" sx={{ flex: 1, minWidth: 140 }}>{t.details || '—'}{t.contact_name ? ` · ${t.contact_name}` : ''}</Typography>
                                <Chip size="small" variant="outlined" label={t.state_label} />
                                {t.linked ? <Tooltip describeChild title="השיחה כבר מקושרת לקריאה הזו"><Chip size="small" color="success" label="מקושרת" /></Tooltip>
                                    : canWrite && callId && <Tooltip describeChild title="קישור — מקשר את השיחה לקריאה הזו"><Button size="small" onClick={async () => {
                                        try { await api.svcCallLink(t.docno, callId); setTick(x => x + 1); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הקישור נכשל'), { variant: 'error' }); }
                                    }}>קישור</Button></Tooltip>}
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
/**
 * «התקשרות» in a ticket (owner 2026-11-21; 2026-11-22: it asks like «שיחות» — which number of the ticket and from which of my devices,
 * the same picker as the call journal). The PBX rings the chosen device and dials the ticket's own number (never a typed one — the
 * server checks). Without the right / an internal number it is the plain «tel:» link of the device in hand.
 */
export const DialButton: React.FC<{ t: SvcTicketCard; onDone: () => void; round?: boolean }> = ({ t, onDone, round }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [opts, setOpts] = useState<{ which: string; label: string; number: string }[] | null>(null);
    const [devices, setDevices] = useState<TpMyDevice[] | null>(null);
    const [which, setWhich] = useState('contact');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcDialOptions(t.docno).then(r => { if (alive) setOpts(r.can ? r.numbers : []); }).catch(() => { if (alive) setOpts([]); });
        return () => { alive = false; };
    }, [t.docno]);
    const phone = t.contact_mobile || t.contact_phone;      // the mobile first (owner 2026-11-25)
    const tel = phone ? `tel:${phone.replace(/[^\d+]/g, '')}` : null;
    if (!opts) return null;
    // owner 2026-11-24 («Service Calls v3»): in the ticket's header a small round green button (an icon — it keeps its hover text)
    const roundSx = { width: 26, height: 26, bgcolor: '#00C853', color: '#fff', '&:hover': { bgcolor: '#00A844' }, '&.Mui-disabled': { bgcolor: '#A5D6A7', color: '#fff' } };
    if (opts.length === 0) return tel ? (round
        ? <Tooltip title="התקשרות מהמכשיר שבידך"><IconButton component="a" href={tel} aria-label="התקשרות" data-testid="svc-tel" sx={roundSx}><PhoneIcon sx={{ fontSize: 15 }} /></IconButton></Tooltip>
        : <a href={tel} data-testid="svc-tel" title="התקשרות — פותח את אפליקציית הטלפון של המכשיר שבידך">התקשרות</a>) : null;
    const number = opts.find(n => n.which === which)?.number || opts[0].number;
    const dial = async (device: TpMyDevice | null) => {
        setBusy(true);
        try {
            const r = await api.svcDial(t.docno, which, device?.id);
            enqueueSnackbar(`${device ? `«${device.label}»` : `הטלפונים של מספר ${r.ext}`} מצלצל${device ? '' : 'ים'} — הרימו, והמרכזייה תחייג ל-${r.number}`, { variant: 'success' });
            setDevices(null); onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההתקשרות נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    const start = async () => {
        setBusy(true);
        try {
            const d = await api.tpMyDevices();
            if (!d.ext || !d.ready) { enqueueSnackbar(d.reason || 'אי אפשר להתקשר מהפורטל עכשיו', { variant: 'warning' }); return; }
            if (!d.devices.length) { enqueueSnackbar(`אין מכשיר מחובר למספר ${d.ext} — פתחו את Linphone או בדקו את הטלפון השולחני`, { variant: 'warning' }); return; }
            setWhich(opts[0].which); setDevices(d.devices);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לקרוא את המכשירים שלך'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <>
            {round
                ? <Tooltip title="התקשרות דרך המרכזייה"><span><IconButton aria-label="התקשרות" disabled={busy} onClick={start} data-testid="svc-dial" sx={roundSx}><PhoneIcon sx={{ fontSize: 15 }} /></IconButton></span></Tooltip>
                : <Tooltip describeChild title="התקשרות — המרכזייה מצלצלת במכשיר שתבחר/י, וכשעונים היא מחייגת למספר של הקריאה">
                    <span><Button size="small" disabled={busy} onClick={start} data-testid="svc-dial" sx={{ minWidth: 0, py: 0, px: 0.75, verticalAlign: 'baseline' }}>התקשרות</Button></span>
                </Tooltip>}
            <DevicePickDialog open={!!devices} number={number} devices={devices || []} busy={busy} onPick={dial} onClose={() => setDevices(null)}
                footer={tel && <Typography variant="body2" color="text.secondary">או מהמכשיר שבידכם: <a href={tel} data-testid="svc-tel" onClick={() => setDevices(null)}>חיוג ישיר</a></Typography>}>
                {opts.length > 1 && <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', mb: 1.5 }} data-testid="svc-dial-numbers">
                    {opts.map(n => <Chip key={n.which} clickable color={which === n.which ? 'primary' : 'default'} variant={which === n.which ? 'filled' : 'outlined'}
                        onClick={() => setWhich(n.which)} label={<>{n.label}: <bdi dir="ltr">{n.number}</bdi></>} />)}
                </Box>}
            </DevicePickDialog>
        </>
    );
};
