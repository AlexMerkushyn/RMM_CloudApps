/**
 * Parts of a ticket view shared by the ticket page (pages/ServiceCallPage.tsx) and the side summary in the queue:
 * «קח אליי» and the moves (TicketActions), the writes to Priority (OutboxList), the messages and the composer.
 */
import React, { useState } from 'react';
import { Alert, Box, Button, Chip, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcMessage, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { ActionButton } from './SvcKits';
import { MOVE_LABEL, OUT_COLOR, dt, localInput, payloadText } from './svcTicketUtil';

export const Field: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ display: 'flex', gap: 1, py: 0.5 }}>
        <Typography variant="body2" color="text.secondary" sx={{ width: 130, flexShrink: 0 }}>{label}</Typography>
        <Typography variant="body2" sx={{ wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

/** «קח אליי» and the moves (stage 1B): the portal changes at once, Priority gets the status / technician through the outbox */
export const TicketActions: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void }> = ({ t, onCard, reload }) => {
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

export const OutboxList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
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

export const MessageList: React.FC<{ items: SvcMessage[]; empty: string }> = ({ items, empty }) => (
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

export const Composer: React.FC<{ label: string; button: string; testid: string; confirm?: string; onSend: (text: string) => Promise<boolean>; templates?: { id: number; title: string; text: string }[]; initialText?: string }> = ({ label, button, testid, confirm, onSend, templates, initialText }) => {
    const [text, setText] = useState(initialText || '');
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
