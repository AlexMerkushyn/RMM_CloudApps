/**
 * «קריאות שירות» — the queue of the Priority tickets (docs/service_calls/CONCEPT.md §9; stage 1B: «קח אליי», the moves and
 * the writes to Priority in the card).
 * The tickets are read from Priority by Celery (routers/service_calls.py, services/service_calls/sync.py); this page
 * only reads our copy. Click a row → the card on the side with the ticket's timeline. ?t=<DOCNO> opens a card directly.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Divider, Drawer, IconButton, InputAdornment, MenuItem, Paper, Tab, Tabs, TextField, ToggleButton, ToggleButtonGroup,
    Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef, type GridPaginationModel, type GridRowSelectionModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Close as CloseIcon, Search as SearchIcon, Star as StarIcon, StarBorder as StarBorderIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcMessage, SvcTicketCard, SvcTicketList, SvcTicketRow } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { TimeTab } from '../components/ServiceCalls/SvcTime';
import { RouteButtons, RoutePanels } from '../components/ServiceCalls/SvcRoutes';
import { TaskList } from '../components/ServiceCalls/SvcTasks';
import { BulkBar, ViewsMenu } from '../components/ServiceCalls/SvcQueueTools';
import { ActionButton } from '../components/ServiceCalls/SvcKits';
import { SlaChip, SlaPanel } from '../components/ServiceCalls/SvcSla';
import { CallsBlock, CallTicketsDialog, DialButton } from '../components/ServiceCalls/SvcCalls';
import { DevicesBlock } from '../components/ServiceCalls/SvcDevices';
import { KmsButton } from '../components/ServiceCalls/SvcKnowledge';
import { IncidentBanner } from '../components/ServiceCalls/SvcIncidents';
import { FollowBar, MentionList, NoteComposer } from '../components/ServiceCalls/SvcTeam';
import { LabelsBar } from '../components/ServiceCalls/SvcLabels';
import { FileList, UploadButton } from '../components/ServiceCalls/SvcFiles';
import { INTERNAL_ACCEPT } from '../components/ServiceCalls/svcFileTypes';
import type { SvcViewQuery } from '../types/serviceCalls';

const NO_SELECTION: GridRowSelectionModel = { type: 'include', ids: new Set() };

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const ago = (v?: string | null) => {
    if (!v) return 'אף פעם';
    const m = Math.round((Date.now() - new Date(v).getTime()) / 60000);
    return m < 1 ? 'עכשיו' : m < 60 ? `לפני ${m} דק׳` : m < 1440 ? `לפני ${Math.round(m / 60)} שע׳` : `לפני ${Math.round(m / 1440)} ימים`;
};
const STATE_ORDER = ['unassigned', 'assigned', 'in_progress', 'waiting', 'onsite', 'quote', 'lab', 'closed', 'final', 'cancelled'];
const STATE_COLOR: Record<string, 'default' | 'warning' | 'info' | 'success' | 'secondary' | 'primary'> = {
    unassigned: 'warning', assigned: 'info', in_progress: 'primary', waiting: 'default', onsite: 'secondary', quote: 'secondary', lab: 'secondary',
    closed: 'success', final: 'success', cancelled: 'default',
};

const Field: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ display: 'flex', gap: 1, py: 0.5 }}>
        <Typography variant="body2" color="text.secondary" sx={{ width: 130, flexShrink: 0 }}>{label}</Typography>
        <Typography variant="body2" sx={{ wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

const MOVE_LABEL: Record<string, string> = { in_progress: 'תחילת טיפול', waiting: 'המתנה…', closed: 'נסגרה…' };
const OUT_COLOR: Record<string, 'default' | 'warning' | 'success' | 'error'> = { pending: 'warning', sent: 'success', failed: 'error', conflict: 'error', cancelled: 'default' };
const payloadText = (p: Record<string, string>) => [p.CALLSTATUSCODE && `סטטוס ← ${p.CALLSTATUSCODE}`, p.TECHNICIANLOGIN && `טכנאי ← ${p.TECHNICIANLOGIN}`].filter(Boolean).join(' · ');
const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

/** «קח אליי» and the moves (stage 1B): the portal changes at once, Priority gets the status / technician through the outbox */
const TicketActions: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void }> = ({ t, onCard, reload }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const [form, setForm] = useState<'' | 'waiting' | 'closed' | 'transfer' | 'assign'>('');
    const [people, setPeople] = useState<{ id: string; name: string; username: string }[]>([]);
    const [to, setTo] = useState('');
    const [note, setNote] = useState('');
    const [reason, setReason] = useState('customer');
    const [until, setUntil] = useState(() => localInput(new Date(Date.now() + 24 * 3600 * 1000)));
    const [code, setCode] = useState('solved');
    const [override, setOverride] = useState('');
    const [checked, setChecked] = useState('');
    const [nextStep, setNextStep] = useState('');
    const [due, setDue] = useState('');
    const run = async (fn: () => Promise<SvcTicketCard>, ok: string) => {
        setBusy(true);
        try { onCard(await fn()); setForm(''); enqueueSnackbar(ok, { variant: 'success' }); window.dispatchEvent(new Event('svc-timer')); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); reload(); }
        finally { setBusy(false); }
    };
    if (!t.can_work) return null;
    const closedState = ['closed', 'final', 'cancelled'].includes(t.state) || !t.prio_active;
    const openReq = t.tasks.find(k => k.required && !k.done_at);       // blocks «נסגרה» — except the manager of the day, with a reason
    return (
        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, mb: 1.5 }} data-testid="svc-actions">
            {t.state === 'waiting' && t.wait_reason_label && <Typography variant="body2" sx={{ mb: 1 }}>ממתינה: {t.wait_reason_label} · עד {dt(t.follow_up_at)}</Typography>}
            {t.close_label && <Typography variant="body2" sx={{ mb: 1 }}>נסגרה: {t.close_label} · {dt(t.closed_at)}</Typography>}
            {t.transfer && (
                <Alert severity="info" sx={{ mb: 1 }} data-testid="svc-transfer-pending">
                    <Typography variant="body2" fontWeight={700}>הועברה ל{t.transfer.to} — ממתינה לקבלה (עד אז הקריאה אצל {t.transfer.from})</Typography>
                    <Typography variant="body2">למה: {t.transfer.reason}</Typography>
                    {t.transfer.checked && <Typography variant="body2">מה כבר נבדק: {t.transfer.checked}</Typography>}
                    {t.transfer.next_step && <Typography variant="body2">הצעד הבא: {t.transfer.next_step}</Typography>}
                    {t.transfer.customer_due && <Typography variant="body2">הובטח ללקוח עד: {dt(t.transfer.customer_due)}</Typography>}
                    <Box sx={{ display: 'flex', gap: 1, mt: 1, flexWrap: 'wrap' }}>
                        {t.transfer.can_accept && <Button size="small" variant="contained" disabled={busy} data-testid="svc-transfer-accept"
                            onClick={() => run(() => api.svcTransferAct(t.transfer!.id, 'accept'), 'הקריאה אצלך')}>קבלה</Button>}
                        {t.transfer.can_accept && <Button size="small" color="inherit" disabled={busy} onClick={() => {
                            const answer = window.prompt('למה לא מקבלים? (חובה — יישלח למי שהעביר)', '');
                            if (answer && answer.trim()) run(() => api.svcTransferAct(t.transfer!.id, 'decline', answer), 'ההעברה נדחתה');
                        }}>דחייה</Button>}
                        {t.transfer.can_cancel && <Button size="small" color="inherit" disabled={busy} data-testid="svc-transfer-cancel"
                            onClick={() => run(() => api.svcTransferAct(t.transfer!.id, 'cancel'), 'ההעברה בוטלה')}>ביטול ההעברה</Button>}
                    </Box>
                </Alert>
            )}
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                {!t.mine && !t.owner && !closedState && <Button variant="contained" size="small" disabled={busy} data-testid="svc-take"
                    onClick={() => run(() => api.svcTake(t.docno, t.version), 'הקריאה אצלך')}>קח אליי</Button>}
                {!t.mine && t.owner && <Typography variant="body2" color="text.secondary">בטיפול של {t.owner}</Typography>}
                {t.can_assign && !closedState && <Button size="small" color="inherit" disabled={busy} data-testid="svc-assign" onClick={async () => {
                    setForm('assign');
                    if (!people.length) { try { setPeople(await api.svcPeople()); } catch { /* shown empty */ } }
                }}>שיבוץ ל…</Button>}
                {t.can_assign && !t.mine && openReq && !closedState && <Button size="small" color="warning" disabled={busy} data-testid="svc-close-override"
                    onClick={() => setForm('closed')}>סגירה למרות משימת חובה…</Button>}
                {t.mine && t.moves.map(m => (
                    <Button key={m} size="small" variant={m === 'in_progress' ? 'contained' : 'outlined'} disabled={busy} data-testid={`svc-move-${m}`}
                        onClick={() => (m === 'in_progress' ? run(() => api.svcMove(t.docno, { version: t.version, state: m }), 'בטיפול') : setForm(m as 'waiting' | 'closed'))}>
                        {MOVE_LABEL[m] || m}
                    </Button>
                ))}
                {t.mine && t.moves.length === 0 && <Typography variant="body2" color="text.secondary">הקריאה אצלך</Typography>}
                {!closedState && <ActionButton t={t} onCard={onCard} />}
                {t.mine && !closedState && <>
                    <Button size="small" color="inherit" disabled={busy} data-testid="svc-release" onClick={() => {
                        const reason = window.prompt('לשחרר את הקריאה? היא תחזור ל«ממתינה להקצאה». סיבה (לא חובה):', '');
                        if (reason !== null) run(() => api.svcRelease(t.docno, t.version, reason), 'הקריאה שוחררה');
                    }}>שחרור</Button>
                    {!t.transfer && <Button size="small" color="inherit" disabled={busy} data-testid="svc-transfer" onClick={async () => {
                        setForm('transfer');
                        if (!people.length) { try { setPeople(await api.svcPeople()); } catch { /* shown empty */ } }
                    }}>העברה…</Button>}
                </>}
            </Box>
            {form === 'assign' && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5, alignItems: 'center' }}>
                    <TextField select size="small" label="לשבץ ל" value={to} onChange={e => setTo(e.target.value)} sx={{ minWidth: 170 }}>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="הערה" value={note} onChange={e => setNote(e.target.value)} sx={{ flex: 1, minWidth: 140 }} />
                    <Button size="small" variant="contained" disabled={busy || !to} onClick={() => run(() => api.svcAssign(t.docno, t.version, to, note), 'שובץ')}>שיבוץ</Button>
                    <Button size="small" onClick={() => setForm('')}>ביטול</Button>
                </Box>
            )}
            {form === 'transfer' && (
                <Box sx={{ display: 'grid', gap: 1, mt: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }} data-testid="svc-transfer-form">
                    <TextField select size="small" label="למי" value={to} onChange={e => setTo(e.target.value)}>
                        {people.filter(p => p.username !== t.owner).map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="למה מעבירים (חובה)" value={note} onChange={e => setNote(e.target.value)} />
                    <TextField size="small" label="מה כבר נבדק" value={checked} onChange={e => setChecked(e.target.value)} />
                    <TextField size="small" label="הצעד הבא" value={nextStep} onChange={e => setNextStep(e.target.value)} />
                    <TextField type="datetime-local" size="small" label="מה הובטח ללקוח — עד (לא חובה)" value={due} onChange={e => setDue(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                        <Button size="small" variant="contained" disabled={busy || !to || !note.trim()}
                            onClick={() => run(() => api.svcTransfer(t.docno, t.version, { user_id: to, reason: note, checked, next_step: nextStep, customer_due: due ? new Date(due).toISOString() : undefined }),
                                'ההעברה נשלחה — הקריאה אצלך עד שיקבלו אותה')}>העברה</Button>
                        <Button size="small" onClick={() => setForm('')}>ביטול</Button>
                    </Box>
                    <Typography variant="caption" color="text.secondary" sx={{ gridColumn: '1 / -1' }}>
                        הקריאה נשארת אצלך עד שמי שמקבל אותה לוחץ «קבלה». הטיימר שלך נעצר עכשיו. המנהל התורן יכול לשבץ מיד («שיבוץ ל…»).
                    </Typography>
                </Box>
            )}
            {form === 'waiting' && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5, alignItems: 'center' }}>
                    <TextField select size="small" label="ממתינים ל" value={reason} onChange={e => setReason(e.target.value)} sx={{ minWidth: 170 }}>
                        {Object.entries(t.wait_reasons).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    <TextField type="datetime-local" size="small" label="חוזרים לטיפול עד" value={until} onChange={e => setUntil(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <Button size="small" variant="contained" disabled={busy || !until}
                        onClick={() => run(() => api.svcMove(t.docno, { version: t.version, state: 'waiting', wait_reason: reason, follow_up_at: new Date(until).toISOString() }), 'הקריאה ממתינה')}>שמירה</Button>
                    <Button size="small" onClick={() => setForm('')}>ביטול</Button>
                </Box>
            )}
            {form === 'closed' && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5, alignItems: 'center' }}>
                    <TextField select size="small" label="איך נסגרה" value={code} onChange={e => setCode(e.target.value)} sx={{ minWidth: 170 }}>
                        {Object.entries(t.close_codes).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    {openReq && t.can_assign && <TextField size="small" label={`סגירה למרות «${openReq.title.slice(0, 40)}» — סיבה`} value={override}
                        onChange={e => setOverride(e.target.value)} sx={{ minWidth: 300, flex: 1 }} inputProps={{ maxLength: 500, 'data-testid': 'svc-close-override-reason' }} />}
                    {openReq && !t.can_assign && <Typography variant="body2" color="warning.main">יש משימת חובה פתוחה — סוגרים אותה קודם, או המנהל התורן סוגר עם סיבה</Typography>}
                    <Button size="small" variant="contained" color="success" disabled={busy || (!!openReq && (!t.can_assign || !override.trim()))}
                        onClick={() => run(() => api.svcMove(t.docno, { version: t.version, state: 'closed', close_code: code, override_reason: openReq ? override : undefined }), 'הקריאה נסגרה')}>סגירת הקריאה</Button>
                    <Button size="small" onClick={() => setForm('')}>ביטול</Button>
                </Box>
            )}
        </Paper>
    );
};

const OutboxList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    if (!t.outbox.length) return null;
    const act = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Box sx={{ mb: 1.5 }} data-testid="svc-outbox">
            <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 0.5 }}>עדכונים ל-Priority</Typography>
            {!t.writes_enabled && t.outbox.some(o => o.state === 'pending') && (
                <Alert severity="info" sx={{ mb: 1 }}>הכתיבה ל-Priority כבויה (בהגדרות המודול) — העדכונים ממתינים ויישלחו כשהיא תופעל.</Alert>
            )}
            {t.outbox.map(o => (
                <Box key={o.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Chip size="small" color={OUT_COLOR[o.state]} label={o.state_label} />
                        <Typography variant="body2" sx={{ flex: 1 }}>{payloadText(o.payload)}</Typography>
                        {(o.state === 'failed' || o.state === 'conflict') && t.can_work && <Button size="small" onClick={() => act(() => api.svcOutboxRetry(t.docno, o.id))}>שוב</Button>}
                        {['pending', 'failed', 'conflict'].includes(o.state) && t.can_work && <Button size="small" color="inherit" onClick={() => act(() => api.svcOutboxCancel(t.docno, o.id))}>ביטול</Button>}
                    </Box>
                    {o.error && <Typography variant="caption" color={o.state === 'pending' ? 'text.secondary' : 'error'} display="block">{o.error}</Typography>}
                    <Typography variant="caption" color="text.secondary">{dt(o.sent_at || o.created_at)}</Typography>
                </Box>
            ))}
        </Box>
    );
};

const MSG_STYLE: Record<string, { bg: string; label: string }> = {
    customer: { bg: 'action.hover', label: 'לקוח' },
    reply: { bg: 'rgba(25,118,210,0.08)', label: 'טכנאי' },
    unknown: { bg: 'action.hover', label: 'לא מזוהה' },
    internal: { bg: 'rgba(237,108,2,0.10)', label: 'פנימי בלבד' },
};
const SOURCE: Record<string, string> = { bots: 'מייל / WhatsApp / עוזר קולי', priority: 'Priority', portal: 'הפורטל', internal: 'הפורטל', unknown: '' };

const MessageList: React.FC<{ items: SvcMessage[]; empty: string }> = ({ items, empty }) => (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
        {items.length === 0 && <Typography variant="body2" color="text.secondary">{empty}</Typography>}
        {items.map(m => (
            <Box key={m.id} sx={{ p: 1.25, borderRadius: 2, bgcolor: MSG_STYLE[m.kind]?.bg }} data-testid={`svc-msg-${m.kind}`}>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 0.5 }}>
                    <Typography variant="body2" fontWeight={600}>{m.author || MSG_STYLE[m.kind]?.label}</Typography>
                    <Chip size="small" variant="outlined" label={MSG_STYLE[m.kind]?.label} color={m.kind === 'internal' ? 'warning' : 'default'} />
                    {m.send_state && <Chip size="small" label={m.send_state} color={m.send_state === 'נשלח' ? 'success' : m.send_state === 'ממתין' ? 'warning' : 'error'} />}
                    <Typography variant="caption" color="text.secondary" sx={{ flex: 1, textAlign: 'left' }}>{dt(m.at)}{SOURCE[m.source] ? ` · ${SOURCE[m.source]}` : ''}</Typography>
                </Box>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{m.text}</Typography>
                {m.send_error && <Typography variant="caption" color="error" display="block">{m.send_error}</Typography>}
            </Box>
        ))}
    </Box>
);

const Composer: React.FC<{ label: string; button: string; testid: string; confirm?: string; onSend: (text: string) => Promise<boolean>; templates?: { id: number; title: string; text: string }[] }> = ({ label, button, testid, confirm, onSend, templates }) => {
    const [text, setText] = useState('');
    const [busy, setBusy] = useState(false);
    return (
        <Box sx={{ mb: 1.5 }}>
            {!!templates?.length && (
                <TextField select size="small" label="תבנית" value="" onChange={e => { const tp = templates.find(x => String(x.id) === e.target.value); if (tp) setText(tp.text); }}
                    sx={{ mb: 1, minWidth: 200 }} inputProps={{ 'data-testid': `${testid}-template` }}>
                    {templates.map(tp => <MenuItem key={tp.id} value={String(tp.id)}>{tp.title}</MenuItem>)}
                </TextField>
            )}
            <TextField fullWidth multiline minRows={2} maxRows={10} size="small" label={label} value={text} onChange={e => setText(e.target.value)} inputProps={{ 'data-testid': `${testid}-text`, maxLength: 8000 }} />
            <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: 1 }}>
                <Button size="small" variant="contained" disabled={busy || !text.trim()} data-testid={`${testid}-send`} onClick={async () => {
                    if (confirm && !window.confirm(confirm)) return;
                    setBusy(true);
                    try { if (await onSend(text.trim())) setText(''); } finally { setBusy(false); }
                }}>{button}</Button>
            </Box>
        </Box>
    );
};

const TicketCard: React.FC<{ docno: string; canWrite: boolean; onClose: () => void; onChanged: () => void }> = ({ docno, canWrite, onClose, onChanged }) => {
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [tick, setTick] = useState(0);
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) { setT(r); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno, tick]);
    const { enqueueSnackbar } = useSnackbar();
    const [tab, setTab] = useState('chat');
    const onCard = (c: SvcTicketCard) => { setT(c); onChanged(); };
    const send = async (fn: () => Promise<SvcTicketCard>, ok: string) => {
        try { onCard(await fn()); enqueueSnackbar(ok, { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); return false; }
    };
    return (
        <Box sx={{ width: { xs: '100vw', sm: 480 }, p: 2 }} data-testid="svc-card">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}><bdi dir="ltr">{docno}</bdi></Typography>
                <IconButton aria-label="סגירה" onClick={onClose}><CloseIcon /></IconButton>
            </Box>
            {err ? <Alert severity="error">{err}</Alert> : !t || t.docno !== docno ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                    <Chip size="small" color={STATE_COLOR[t.state] || 'default'} label={t.state_label} />
                    <Chip size="small" variant="outlined" label={`Priority: ${t.prio_status || '—'}`} />
                    {t.vip && <Chip size="small" color="warning" icon={<StarIcon />} label="VIP" />}
                    {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" />}
                    {t.owner && <Chip size="small" variant="outlined" label={`אצל ${t.owner}`} />}
                </Box>
                <Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>{t.details || '—'}</Typography>
                <LabelsBar t={t} canWrite={canWrite} onCard={onCard} />
                <FollowBar t={t} onCard={onCard} />
                <IncidentBanner t={t} />
                <SlaPanel t={t} onCard={onCard} />
                <TicketActions t={t} onCard={onCard} reload={() => setTick(x => x + 1)} />
                <RouteButtons t={t} onCard={onCard} />
                <RoutePanels t={t} reload={() => { setTick(x => x + 1); onChanged(); }} />
                <CallsBlock t={t} onCard={onCard} />
                <DevicesBlock t={t} onCard={onCard} />
                {t.kms_on && t.can_work && <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 1 }}><KmsButton t={t} onSaved={() => setTick(x => x + 1)} /></Box>}
                <OutboxList t={t} onCard={onCard} />
                <Field label="לקוח" value={t.company || <>{t.cust_des} <Chip size="small" variant="outlined" label="לקוח לא מקושר" /></>} />
                <Field label="מספר לקוח" value={<bdi dir="ltr">{t.custname}</bdi>} />
                <Field label="איש קשר" value={t.employee && t.company_id
                    ? <><RouterLink to={`/portfolio/${t.company_id}/employees`}>{t.employee.name}</RouterLink>{t.contact_name && t.contact_name !== t.employee.name ? ` (${t.contact_name})` : ''}</>
                    : t.contact_name} />
                <Field label="טלפון" value={t.contact_phone && <><bdi dir="ltr">{t.contact_phone}</bdi>{' '}<a href={`tel:${t.contact_phone.replace(/[^\d+]/g, '')}`} data-testid="svc-tel">התקשרות</a>{' '}<DialButton t={t} onDone={() => setTick(x => x + 1)} /></>} />
                <Field label="נפתחה" value={dt(t.started_at)} />
                <Field label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{t.technician_user ? ` (${t.technician_user})` : ''}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
                <Field label="סטטוס עודכן" value={dt(t.prio_status_at)} />
                <Field label="סוג שירות" value={t.service_type} />
                <Field label="חוזה ב-Priority" value={t.contract_no && <bdi dir="ltr">{t.contract_no}</bdi>} />
                <Field label="מספר סידורי" value={t.serial_no && <bdi dir="ltr">{t.serial_no}</bdi>} />
                <Divider sx={{ my: 1.5 }} />
                <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="fullWidth"
                    sx={{ mb: 1.5, minHeight: 36, '& .MuiTab-root': { minHeight: 36, minWidth: 0, px: 0.5, fontSize: 13 } }}>
                    <Tab value="chat" label="התכתבות עם הלקוח" />
                    <Tab value="internal" label="עבודה פנימית" />
                    <Tab value="time" label="זמנים" />
                    <Tab value="timeline" label="ציר זמן" />
                    <Tab value="full" label="טקסט מלא" />
                </Tabs>
                {tab === 'chat' && <Box data-testid="svc-chat">
                    {t.mine && t.prio_active && <Composer label="תשובה ללקוח" button="שליחה ללקוח" testid="svc-reply"
                        confirm="לשלוח ללקוח? התשובה תתווסף לטקסט הקריאה ב-Priority, והלקוח יראה אותה."
                        templates={t.templates} onSend={text => send(() => api.svcReply(t.docno, text), 'התשובה נשמרה ותישלח ל-Priority')} />}
                    <MessageList items={t.messages.filter(m => m.kind !== 'internal')} empty={t.body_read_at ? 'אין הודעות.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority — הוא ייקרא בבדיקה הבאה.'} />
                    {t.body_read_at && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>הטקסט נקרא מ-Priority {dt(t.body_read_at)}</Typography>}
                </Box>}
                {tab === 'internal' && <Box data-testid="svc-internal">
                    <TaskList t={t} onCard={onCard} />
                    <MentionList t={t} onCard={onCard} />
                    {t.can_work && <NoteComposer t={t} onCard={onCard} />}
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1 }}>
                        <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>קבצים פנימיים</Typography>
                        {t.can_work && <UploadButton label="קובץ פנימי" accept={INTERNAL_ACCEPT} testId="svc-file-upload" upload={async f => onCard(await api.svcFileUpload(t.docno, f))} />}
                    </Box>
                    <FileList files={t.files} onChanged={() => setTick(x => x + 1)} />
                    <MessageList items={t.messages.filter(m => m.kind === 'internal')} empty="אין הערות פנימיות." />
                </Box>}
                {tab === 'timeline' && t.events.map((e, i) => (
                    <Box key={i} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                        <Typography variant="body2" fontWeight={500}>{e.text}</Typography>
                        <Typography variant="caption" color="text.secondary">
                            {dt(e.at)}{'before' in e.data || 'after' in e.data ? ` · ${String(e.data.before ?? '—')} ← ${String(e.data.after ?? '—')}` : ''}
                            {typeof e.data.reason === 'string' ? ` · ${e.data.reason}` : ''}{typeof e.data.code === 'string' ? ` · ${e.data.code}` : ''}
                            {typeof e.data.error === 'string' ? ` · ${e.data.error}` : ''}{typeof e.data.note === 'string' ? ` · ${e.data.note}` : ''}
                        </Typography>
                    </Box>
                ))}
                {tab === 'time' && <TimeTab t={t} onCard={c => { onCard(c); window.dispatchEvent(new Event('svc-timer')); }} />}
                {tab === 'full' && (t.full_text
                    ? <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', bgcolor: 'action.hover', p: 1.5, borderRadius: 2 }} data-testid="svc-full">{t.full_text}</Typography>
                    : <Typography variant="body2" color="text.secondary">הטקסט עוד לא נקרא מ-Priority.</Typography>)}
            </>}
        </Box>
    );
};

const ServiceCallsPage: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [data, setData] = useState<SvcTicketList | null>(null);
    const [loading, setLoading] = useState(false);
    const [q, setQ] = useState('');
    const [query, setQuery] = useState('');
    const [state, setState] = useState<string>('');
    const [active, setActive] = useState(true);
    const [vip, setVip] = useState(false);
    const [noTech, setNoTech] = useState(false);
    const [mine, setMine] = useState(false);
    const [replied, setReplied] = useState(false);
    const [sla, setSla] = useState<string>(() => params.get('sla') || '');
    const [tag, setTag] = useState<string>(() => params.get('tag') || '');
    const [page, setPage] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
    const open = params.get('t');
    const canSettings = checkPermission(user, 'service_calls.settings', 'read');
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const canAgreements = checkPermission(user, 'service_calls.agreements', 'read');
    const canReports = checkPermission(user, 'service_calls.reports', 'read');
    const [selection, setSelection] = useState<GridRowSelectionModel>(NO_SELECTION);
    const [isManager, setIsManager] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcDuty().then(d => { if (alive) setIsManager(d.is_manager); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    const current: SvcViewQuery = { q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip, mine, replied, no_technician: noTech, tag: tag || undefined };
    const applyView = (v: SvcViewQuery) => {
        setQ(v.q || ''); setQuery(v.q || ''); setState(v.state || ''); setSla(v.sla || ''); setActive(v.active ?? true);
        setVip(!!v.vip); setMine(!!v.mine); setReplied(!!v.replied); setNoTech(!!v.no_technician); setTag(v.tag || '');
    };
    const selected = selection.type === 'include' ? Array.from(selection.ids).map(String)
        : (data?.rows || []).map(r => r.docno).filter(d => !selection.ids.has(d));

    useEffect(() => { const h = setTimeout(() => setQuery(q.trim()), 350); return () => clearTimeout(h); }, [q]);
    useEffect(() => { setPage(p => ({ ...p, page: 0 })); setSelection(NO_SELECTION); }, [query, state, sla, active, vip, noTech, mine, replied, tag]);
    const load = useCallback(async () => {
        setLoading(true);
        try {
            setData(await api.svcTickets({ q: query || undefined, state: state || undefined, sla: sla || undefined, active, vip: vip || undefined, no_technician: noTech || undefined, mine: mine || undefined, replied: replied || undefined, tag: tag || undefined, page: page.page, page_size: page.pageSize }));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }); } finally { setLoading(false); }
    }, [query, state, sla, active, vip, noTech, mine, replied, tag, page, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { const h = setInterval(load, 60000); return () => clearInterval(h); }, [load]);

    const columns = useMemo<GridColDef<SvcTicketRow>[]>(() => [
        { field: 'vip', headerName: '', width: 44, sortable: false, renderCell: p => (p.row.vip ? <Tooltip title="VIP"><StarIcon color="warning" fontSize="small" /></Tooltip> : null) },
        { field: 'docno', headerName: 'מספר', width: 140, sortable: false, renderCell: p => <>{p.row.replied && <Tooltip title="הלקוח השיב"><Box component="span" sx={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', bgcolor: 'error.main', mr: 0.75 }} aria-label="הלקוח השיב" /></Tooltip>}<bdi dir="ltr">{p.row.docno}</bdi></> },
        { field: 'company', headerName: 'לקוח', flex: 1, minWidth: 160, sortable: false, valueGetter: (_v, r) => r.company || r.cust_des || r.custname },
        { field: 'details', headerName: 'נושא', flex: 1, minWidth: 160, sortable: false },
        { field: 'contact_name', headerName: 'איש קשר', width: 140, sortable: false },
        { field: 'state', headerName: 'מצב', width: 140, sortable: false, renderCell: p => <Chip size="small" color={STATE_COLOR[p.row.state] || 'default'} label={p.row.state_label} /> },
        { field: 'prio_status', headerName: 'סטטוס ב-Priority', width: 140, sortable: false },
        { field: 'owner', headerName: 'אצל', width: 110, sortable: false },
        { field: 'prio_technician', headerName: 'טכנאי', width: 130, sortable: false, valueGetter: (_v, r) => (r.technician_assigned ? r.technician_user || r.prio_technician : 'לא שובץ') },
        { field: 'sla', headerName: 'SLA', width: 90, sortable: false, renderCell: p => <SlaChip sla={p.row.sla} /> },
        { field: 'tags', headerName: 'תוויות', width: 170, sortable: false, renderCell: p => (
            <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center', height: '100%', overflow: 'hidden' }}>
                {p.row.tags.map(x => <Chip key={x} size="small" variant="outlined" color="secondary" label={x} onClick={e => { e.stopPropagation(); setTag(x); }} />)}
            </Box>) },
        { field: 'due_at', headerName: 'מועד יעד', width: 130, sortable: false, valueGetter: (_v, r) => (r.due_at ? dt(r.due_at) : '') },
        { field: 'started_at', headerName: 'נפתחה', width: 140, sortable: false, valueGetter: (_v, r) => dt(r.started_at) },
    ], []);

    const states = data ? STATE_ORDER.filter(s => (data.by_state[s] || 0) > 0 || s === state) : [];
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-page">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>קריאות שירות</Typography>
                {data && <Chip size="small" color={data.sync_ok === false ? 'error' : 'default'} variant="outlined"
                    label={data.sync_ok === false ? 'הסנכרון האחרון נכשל' : `עודכן מ-Priority ${ago(data.synced_at)}`} data-testid="svc-freshness" />}
                <Button component={RouterLink} to="/service-calls/my-day" variant="outlined" size="small" data-testid="svc-myday-link">היום שלי</Button>
                <Button component={RouterLink} to="/service-calls/dashboard" variant="outlined" size="small" data-testid="svc-dashboard-link">לוח המנהל</Button>
                <Button component={RouterLink} to="/service-calls/boards" variant="outlined" size="small" data-testid="svc-boards-link">יציאות, מעבדה והצעות</Button>
                {canAgreements && <Button component={RouterLink} to="/service-calls/agreements" variant="outlined" size="small" data-testid="svc-agreements-link">הסכמי שירות</Button>}
                {canReports && <Button component={RouterLink} to="/service-calls/reports" variant="outlined" size="small" data-testid="svc-reports-link">דוחות</Button>}
                {canSettings && <ModuleSettingsLink module="service_calls" />}
            </Box>
            {data && !data.monitor_from && (
                <Alert severity="warning" sx={{ mb: 2 }}>עוד לא נקבע «מעקב מתאריך» — הקריאות לא נקראות מ-Priority. {canSettings ? 'קובעים אותו בהגדרות המודול.' : 'פנו למנהל המערכת.'}</Alert>
            )}
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 1.5, mb: 2 }}>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField size="small" placeholder="חיפוש: מספר, לקוח, נושא, איש קשר, טלפון" value={q} onChange={e => setQ(e.target.value)} sx={{ flex: 1, minWidth: 220 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'svc-search' }} />
                    <ToggleButtonGroup size="small" exclusive value={active ? 'open' : 'closed'} onChange={(_, v) => v && setActive(v === 'open')}>
                        <ToggleButton value="open">פתוחות</ToggleButton>
                        <ToggleButton value="closed">סגורות</ToggleButton>
                    </ToggleButtonGroup>
                    <Chip icon={vip ? <StarIcon /> : <StarBorderIcon />} label="VIP" color={vip ? 'warning' : 'default'} variant={vip ? 'filled' : 'outlined'} onClick={() => setVip(!vip)} />
                    <Chip label="הלקוח השיב" color={replied ? 'primary' : 'default'} variant={replied ? 'filled' : 'outlined'} onClick={() => setReplied(!replied)} data-testid="svc-replied" />
                    <Chip label="הקריאות שלי" color={mine ? 'primary' : 'default'} variant={mine ? 'filled' : 'outlined'} onClick={() => setMine(!mine)} data-testid="svc-mine" />
                    <Chip label="ללא טכנאי" color={noTech ? 'primary' : 'default'} variant={noTech ? 'filled' : 'outlined'} onClick={() => setNoTech(!noTech)} data-testid="svc-no-tech" />
                    <Chip label="חריגה מ-SLA" color={sla === 'breached' ? 'error' : 'default'} variant={sla === 'breached' ? 'filled' : 'outlined'} onClick={() => setSla(sla === 'breached' ? '' : 'breached')} data-testid="svc-sla-breached" />
                    <Chip label="בסיכון SLA" color={sla === 'risk' ? 'warning' : 'default'} variant={sla === 'risk' ? 'filled' : 'outlined'} onClick={() => setSla(sla === 'risk' ? '' : 'risk')} />
                    {tag && <Chip color="secondary" label={`תווית: ${tag}`} onDelete={() => setTag('')} data-testid="svc-tag-filter" />}
                    <ViewsMenu current={current} onApply={applyView} />
                </Box>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5 }} data-testid="svc-states">
                    <Chip label={`הכול${data ? ` · ${Object.values(data.by_state).reduce((a, b) => a + b, 0)}` : ''}`} color={!state ? 'primary' : 'default'} onClick={() => setState('')} />
                    {data && states.map(s => (
                        <Chip key={s} label={`${data.states[s] || s} · ${data.by_state[s] || 0}`} color={state === s ? 'primary' : 'default'} variant={state === s ? 'filled' : 'outlined'}
                            onClick={() => setState(state === s ? '' : s)} />
                    ))}
                </Box>
            </Paper>
            {canWrite && selected.length > 0 && (
                <BulkBar docnos={selected} canAssign={isManager} onClear={() => setSelection(NO_SELECTION)} onDone={() => { setSelection(NO_SELECTION); load(); }} />
            )}
            <Paper variant="outlined" sx={{ borderRadius: 3, height: { xs: 520, md: 'calc(100vh - 300px)' }, minHeight: 420 }}>
                <DataGrid rows={data?.rows || []} columns={columns} getRowId={r => r.docno} loading={loading} rowCount={data?.total || 0}
                    paginationMode="server" paginationModel={page} onPaginationModelChange={m => { setPage(m); setSelection(NO_SELECTION); }} pageSizeOptions={[25, 50, 100, 200]}
                    checkboxSelection={canWrite} rowSelectionModel={selection} onRowSelectionModelChange={setSelection}
                    disableColumnMenu disableRowSelectionOnClick density="compact"
                    onRowClick={(p, e) => { if (!(e.target as HTMLElement).closest('.MuiDataGrid-cellCheckbox')) setParams({ t: String(p.id) }); }}
                    localeText={heIL.components.MuiDataGrid.defaultProps.localeText} sx={{ border: 0, '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Paper>
            <CallTicketsDialog callId={params.get('call')} canWrite={canWrite} onClose={() => setParams({})} />
            <Drawer anchor="left" open={!!open} onClose={() => setParams({})}>
                {open && <TicketCard docno={open} canWrite={canWrite} onClose={() => setParams({})} onChanged={load} />}
            </Drawer>
        </Box>
    );
};

export default ServiceCallsPage;
