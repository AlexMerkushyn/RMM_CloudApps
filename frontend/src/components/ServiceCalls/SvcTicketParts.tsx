/**
 * Parts of a ticket view shared by the ticket page (pages/ServiceCallPage.tsx) and the side summary in the queue:
 * «קח אליי» and the moves (TicketActions), the writes to Priority (OutboxList), the messages and the composer.
 */
import React, { useState } from 'react';
import { Alert, Box, Button, Chip, Collapse, InputBase, MenuItem, TextField, Tooltip, Typography } from '@mui/material';
import { ExpandLess as LessIcon, ExpandMore as ExpandIcon, MoreHoriz as MoreIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcMessage, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { ActionButton } from './SvcKits';
import { MOVE_LABEL, OUT_COLOR, dt, payloadText } from './svcTicketUtil';
import { SVC } from './svcStyle';

export const Field: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ display: 'flex', gap: 1, py: 0.5 }}>
        <Typography variant="body2" color="text.secondary" sx={{ width: 130, flexShrink: 0 }}>{label}</Typography>
        <Typography variant="body2" sx={{ wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

/** what each move does — on hover (owner 2026-11-23) */
const MOVE_HINT: Record<string, string> = {
    in_progress: 'תחילת טיפול — הקריאה עוברת ל«בטיפול» והטיימר שלך מתחיל לרוץ (אם לא רץ לך טיימר על קריאה אחרת)',
    waiting: 'המתנה… — בוחרים למה ממתינים ועד מתי; הקריאה עוברת ל«ממתינה» והטיימר נעצר',
    closed: 'נסגרה… — בוחרים איך נסגרה; הקריאה נסגרת, הטיימר נעצר ול-Priority נשלח «סוג קריאה» לפי איך שנסגרה',
};
/** what each state of a write to Priority means */
const OUT_HINT: Record<string, string> = {
    pending: 'ממתין — העדכון עוד לא נשלח ל-Priority',
    sent: 'נשלח — Priority עודכן',
    failed: 'נכשל — Priority סירב; ההודעה שלו כתובה מתחת. «שוב» שולח שוב, «ביטול» מוותר',
    conflict: 'התנגשות — ב-Priority «סוג קריאה» כבר לא היה מה שהפורטל ציפה, או שהקריאה נסגרה שם; שום דבר לא נשלח. «שוב» שולח לפי מה שיש ב-Priority עכשיו',
    cancelled: 'בוטל — העדכון לא יישלח',
};

/**
 * «קח אליי» and the moves (stage 1B): the portal changes at once, Priority gets the status / technician through the outbox.
 * Redesign 2026-11-22: only the main buttons of the moment are shown; «⋯ עוד» opens the rest (the prepared actions, «שחרור», «העברה…»,
 * and what the page passes in `extra` — the special routes and «מאמר למאגר»). The forms still open under the row.
 */
export const TicketActions: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void; extra?: React.ReactNode }> = ({ t, onCard, reload, extra }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const [more, setMore] = useState(false);
    const [form, setForm] = useState<'' | 'waiting' | 'closed' | 'transfer' | 'assign'>('');
    const [people, setPeople] = useState<{ id: string; name: string; username: string }[]>([]);
    const [here, setHere] = useState<Record<string, string>>({});       // «שיבוץ ל…» shows who is at work and where (owner 2026-11-22)
    const [to, setTo] = useState('');
    const [note, setNote] = useState('');
    const [reason, setReason] = useState('customer');
    const [until, setUntil] = useState('');        // optional (owner 2026-11-23)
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
        <Box data-testid="svc-actions">
            {t.state === 'waiting' && t.wait_reason_label && <Typography variant="body2" sx={{ mb: 1 }}>ממתינה: {t.wait_reason_label}{t.follow_up_at ? ` · עד ${dt(t.follow_up_at)}` : ''}</Typography>}
            {t.close_label && <Typography variant="body2" sx={{ mb: 1 }}>נסגרה: {t.close_label} · {dt(t.closed_at)}</Typography>}
            {t.transfer && (
                <Alert severity="info" sx={{ mb: 1 }} data-testid="svc-transfer-pending">
                    <Typography variant="body2" fontWeight={700}>הועברה ל{t.transfer.to} — ממתינה לקבלה (עד אז הקריאה אצל {t.transfer.from})</Typography>
                    <Typography variant="body2">למה: {t.transfer.reason}</Typography>
                    {t.transfer.checked && <Typography variant="body2">מה כבר נבדק: {t.transfer.checked}</Typography>}
                    {t.transfer.next_step && <Typography variant="body2">הצעד הבא: {t.transfer.next_step}</Typography>}
                    {t.transfer.customer_due && <Typography variant="body2">הובטח ללקוח עד: {dt(t.transfer.customer_due)}</Typography>}
                    <Box sx={{ display: 'flex', gap: 1, mt: 1, flexWrap: 'wrap' }}>
                        {t.transfer.can_accept && <Tooltip describeChild title="קבלה — הקריאה עוברת אליך; ב-Priority הטכנאי משתנה לשם שלך"><span><Button size="small" variant="contained" disabled={busy} data-testid="svc-transfer-accept"
                            onClick={() => run(() => api.svcTransferAct(t.transfer!.id, 'accept'), 'הקריאה אצלך')}>קבלה</Button></span></Tooltip>}
                        {t.transfer.can_accept && <Tooltip describeChild title="דחייה — כותבים למה (חובה); מי שהעביר מקבל את התשובה בפעמון, והקריאה נשארת אצלו"><span><Button size="small" color="inherit" disabled={busy} onClick={() => {
                            const answer = window.prompt('למה לא מקבלים? (חובה — יישלח למי שהעביר)', '');
                            if (answer && answer.trim()) run(() => api.svcTransferAct(t.transfer!.id, 'decline', answer), 'ההעברה נדחתה');
                        }}>דחייה</Button></span></Tooltip>}
                        {t.transfer.can_cancel && <Tooltip describeChild title="ביטול ההעברה — הקריאה נשארת אצל מי שהעביר"><span><Button size="small" color="inherit" disabled={busy} data-testid="svc-transfer-cancel"
                            onClick={() => run(() => api.svcTransferAct(t.transfer!.id, 'cancel'), 'ההעברה בוטלה')}>ביטול ההעברה</Button></span></Tooltip>}
                    </Box>
                </Alert>
            )}
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                {!t.mine && !t.owner && !closedState && <Tooltip describeChild title="קח אליי — הקריאה עוברת אליך (מ«ממתינה להקצאה» — ל«משויכת»); ל-Priority נשלחים «סוג קריאה» «בטיפול» והטכנאי שלך">
                    <span><Button variant="contained" disabled={busy} data-testid="svc-take"
                        onClick={() => run(() => api.svcTake(t.docno, t.version), 'הקריאה אצלך')}>קח אליי</Button></span>
                </Tooltip>}
                {!t.mine && t.owner && <Typography variant="body2" color="text.secondary" title="הקריאה אצל טכנאי אחר — רק הוא מעביר אותה הלאה">בטיפול של {t.owner}</Typography>}
                {t.can_assign && !closedState && <Tooltip describeChild title="שיבוץ ל… — נותן את הקריאה לטכנאי שבוחרים, מיד ובלי קבלה (המנהל התורן / «שיבוץ וניהול»); ההערה נשמרת כהערה פנימית">
                    <span><Button variant="outlined" disabled={busy} data-testid="svc-assign" onClick={async () => {
                    setForm('assign');
                    if (!people.length) { try { setPeople(await api.svcPeople()); } catch { /* shown empty */ } }
                    api.svcPresence().then(r => setHere(Object.fromEntries(r.team.filter(p => p.on_shift)
                        .map(p => [p.user_id, [p.status_label, p.place_label].filter(Boolean).join(' · ')])))).catch(() => undefined);
                }}>שיבוץ ל…</Button></span>
                </Tooltip>}
                {t.mine && t.moves.map(m => {
                    const solid = m === 'in_progress' || (m === 'closed' && t.state === 'in_progress');
                    return (
                        <Tooltip describeChild key={m} title={MOVE_HINT[m] || ''}>
                            <span>
                                <Button variant={solid ? 'contained' : 'outlined'} color={m === 'closed' ? 'success' : 'primary'} disabled={busy} data-testid={`svc-move-${m}`}
                                    onClick={() => (m === 'in_progress' ? run(() => api.svcMove(t.docno, { version: t.version, state: m }), 'בטיפול') : setForm(m as 'waiting' | 'closed'))}>
                                    {MOVE_LABEL[m] || m}
                                </Button>
                            </span>
                        </Tooltip>
                    );
                })}
                {t.mine && t.moves.length === 0 && <Typography variant="body2" color="text.secondary" title="את/ה המטפל/ת בקריאה — אין עכשיו מעבר מצב זמין">הקריאה אצלך</Typography>}
                <Box sx={{ flex: 1 }} />
                <Tooltip describeChild title={more ? 'הסתרת הפעולות הנוספות' : 'עוד פעולות: «פעולה מוכנה…», «שחרור», «העברה…», «מאמר למאגר», הגעה ללקוח / הצעת מחיר / מעבדה'}>
                    <Button color="inherit" size="small" startIcon={<MoreIcon />} onClick={() => setMore(!more)} aria-expanded={more} data-testid="svc-more-actions"
                        sx={{ color: 'text.secondary' }}>עוד</Button>
                </Tooltip>
            </Box>
            <Collapse in={more} unmountOnExit>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'flex-start', mt: 1.25, pt: 1.25, borderTop: 1, borderColor: 'divider' }} data-testid="svc-more-row">
                    {t.can_assign && !t.mine && openReq && !closedState && <Tooltip describeChild title="סגירה למרות משימת חובה… — למנהל התורן: סוגר את הקריאה למרות משימת חובה פתוחה, עם סיבה שנרשמת">
                        <span><Button size="small" color="warning" disabled={busy} data-testid="svc-close-override"
                            onClick={() => setForm('closed')}>סגירה למרות משימת חובה…</Button></span>
                    </Tooltip>}
                    {!closedState && <ActionButton t={t} onCard={onCard} />}
                    {t.mine && !closedState && <>
                        <Tooltip describeChild title="שחרור — הקריאה חוזרת ל«ממתינה להקצאה» בלי מטפל והטיימר נעצר; ל-Priority נשלחים «לשיבוץ» והטכנאי «מעבדה», כמו קריאה חדשה">
                            <span><Button size="small" color="inherit" disabled={busy} data-testid="svc-release" onClick={() => {
                                const reason = window.prompt('לשחרר את הקריאה? היא תחזור ל«ממתינה להקצאה». סיבה (לא חובה):', '');
                                if (reason !== null) run(() => api.svcRelease(t.docno, t.version, reason), 'הקריאה שוחררה');
                            }}>שחרור</Button></span>
                        </Tooltip>
                        {!t.transfer && <Tooltip describeChild title="העברה… — מעבירים לעמית עם הסבר; הקריאה נשארת אצלך עד שהוא לוחץ «קבלה», והטיימר שלך נעצר">
                            <span><Button size="small" color="inherit" disabled={busy} data-testid="svc-transfer" onClick={async () => {
                                setForm('transfer');
                                if (!people.length) { try { setPeople(await api.svcPeople()); } catch { /* shown empty */ } }
                            }}>העברה…</Button></span>
                        </Tooltip>}
                    </>}
                    {extra}
                </Box>
            </Collapse>
            {form === 'assign' && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5, alignItems: 'center' }}>
                    <TextField select size="small" label="לשבץ ל" value={to} onChange={e => setTo(e.target.value)} sx={{ minWidth: 170 }}
                        SelectProps={{ renderValue: v => people.find(p => p.id === v)?.name || '' }}>
                        {[...people].sort((a, b) => Number(!here[a.id]) - Number(!here[b.id])).map(p => (
                            <MenuItem key={p.id} value={p.id}>
                                <Box sx={{ display: 'flex', flexDirection: 'column' }}>
                                    <span>{p.name}</span>
                                    <Typography component="span" sx={{ fontSize: 12, color: here[p.id] ? 'success.dark' : 'text.disabled' }}>{here[p.id] || 'לא בעבודה עכשיו'}</Typography>
                                </Box>
                            </MenuItem>
                        ))}
                    </TextField>
                    <TextField size="small" label="הערה (תישמר כהערה פנימית ותוצג למשובץ)" value={note} onChange={e => setNote(e.target.value)} sx={{ flex: 1, minWidth: 220 }} inputProps={{ maxLength: 300 }} />
                    <Tooltip describeChild title="הקריאה עוברת מיד למי שנבחר, בלי קבלה; הוא רואה חלון «שובצה אליך קריאה»">
                        <span><Button size="small" variant="contained" disabled={busy || !to} onClick={() => run(() => api.svcAssign(t.docno, t.version, to, note), 'שובץ')}>שיבוץ</Button></span>
                    </Tooltip>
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
                        <Tooltip describeChild title="שולח את ההעברה — המקבל רואה אותה בפעמון וב«היום שלי» ולוחץ «קבלה» או «דחייה»">
                            <span><Button size="small" variant="contained" disabled={busy || !to || !note.trim()}
                                onClick={() => run(() => api.svcTransfer(t.docno, t.version, { user_id: to, reason: note, checked, next_step: nextStep, customer_due: due ? new Date(due).toISOString() : undefined }),
                                    'ההעברה נשלחה — הקריאה אצלך עד שיקבלו אותה')}>העברה</Button></span>
                        </Tooltip>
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
                    <TextField type="datetime-local" size="small" label="חוזרים לטיפול עד (לא חובה)" value={until} onChange={e => setUntil(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <Tooltip describeChild title="הקריאה עוברת ל«ממתינה» עם הסיבה; עם «חוזרים לטיפול עד» — תזכורת «מועד המעקב הגיע» בפעמון">
                        <span><Button size="small" variant="contained" disabled={busy}
                            onClick={() => run(() => api.svcMove(t.docno, { version: t.version, state: 'waiting', wait_reason: reason, follow_up_at: until ? new Date(until).toISOString() : undefined }), 'הקריאה ממתינה')}>שמירה</Button></span>
                    </Tooltip>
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
                    <Tooltip describeChild title="הקריאה עוברת ל«נסגרה»; ל-Priority נשלח «סוג קריאה» לפי «איך נסגרה»">
                        <span><Button size="small" variant="contained" color="success" disabled={busy || (!!openReq && (!t.can_assign || !override.trim()))}
                            onClick={() => run(() => api.svcMove(t.docno, { version: t.version, state: 'closed', close_code: code, override_reason: openReq ? override : undefined }), 'הקריאה נסגרה')}>סגירת הקריאה</Button></span>
                    </Tooltip>
                    <Button size="small" onClick={() => setForm('')}>ביטול</Button>
                </Box>
            )}
        </Box>
    );
};

/** The writes to Priority: one status line (redesign 2026-11-22); a click — or a failed write — opens the list. */
export const OutboxList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    if (!t.outbox.length) return null;
    const act = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const pending = t.outbox.filter(o => o.state === 'pending').length;
    const failed = t.outbox.filter(o => o.state === 'failed' || o.state === 'conflict').length;
    const [color, text] = failed ? ['#D32F2F', `${failed === 1 ? 'עדכון אחד' : `${failed} עדכונים`} ל-Priority נכשל${failed === 1 ? '' : 'ו'}`]
        : pending ? ['#FFB300', `${pending === 1 ? 'עדכון אחד ממתין' : `${pending} עדכונים ממתינים`} ל-Priority`] : ['#00C853', 'כל העדכונים נשלחו ל-Priority'];
    const shown = open || failed > 0;
    return (
        <Box sx={{ mt: 1.5 }} data-testid="svc-outbox">
            <Tooltip describeChild title="העדכונים ל-Priority — מה שהפורטל שולח ל-Priority אחרי כל פעולה («סוג קריאה», הטכנאי, תשובות ללקוח). לחיצה פותחת / סוגרת את הרשימה" placement="top-start">
                <Box component="div" role="button" tabIndex={0} onClick={() => setOpen(!shown)} onKeyDown={e => { if (e.key === 'Enter') setOpen(!shown); }} data-testid="svc-outbox-toggle"
                    sx={{ display: 'flex', alignItems: 'center', gap: 1, cursor: 'pointer', py: 0.5, color: failed ? 'error.dark' : 'text.secondary', fontSize: 13 }}>
                    <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: color, flexShrink: 0 }} />
                    <span>{text}</span>
                    {shown ? <LessIcon sx={{ fontSize: 18 }} /> : <ExpandIcon sx={{ fontSize: 18 }} />}
                </Box>
            </Tooltip>
            {!t.writes_enabled && pending > 0 && (
                <Alert severity="info" sx={{ my: 0.5, py: 0 }}>הכתיבה ל-Priority כבויה (בהגדרות המודול) — העדכונים ממתינים ויישלחו כשהיא תופעל.</Alert>
            )}
            <Collapse in={shown}>
                {t.outbox.map(o => (
                    <Box key={o.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Tooltip describeChild title={OUT_HINT[o.state] || ''}><Chip size="small" color={OUT_COLOR[o.state]} label={o.state_label} /></Tooltip>
                            <Typography variant="body2" sx={{ flex: 1 }} title="מה נשלח / יישלח ל-Priority">{payloadText(o.payload)}</Typography>
                            {(o.state === 'failed' || o.state === 'conflict') && t.can_work && <Tooltip describeChild title="שוב — שולח את העדכון שוב, לפי מה שיש ב-Priority עכשיו"><Button size="small" onClick={() => act(() => api.svcOutboxRetry(t.docno, o.id))}>שוב</Button></Tooltip>}
                            {['pending', 'failed', 'conflict'].includes(o.state) && t.can_work && <Tooltip describeChild title="ביטול — מוותרים על העדכון; הוא לא יישלח ל-Priority"><Button size="small" color="inherit" onClick={() => act(() => api.svcOutboxCancel(t.docno, o.id))}>ביטול</Button></Tooltip>}
                        </Box>
                        {o.error && <Typography variant="caption" color={o.state === 'pending' ? 'text.secondary' : 'error'} display="block">{o.error}</Typography>}
                        <Typography variant="caption" color="text.secondary" title={o.sent_at ? 'מתי נשלח' : 'מתי נכנס לתור'}>{dt(o.sent_at || o.created_at)}</Typography>
                    </Box>
                ))}
            </Collapse>
        </Box>
    );
};

const MSG_STYLE: Record<string, { bg: string; border: string; label: string }> = {
    customer: { bg: '#F5F7FA', border: '#E3E8EF', label: 'לקוח' },
    reply: { bg: '#EAF7FC', border: '#B3E5FC', label: 'טכנאי' },
    unknown: { bg: '#F5F7FA', border: '#E3E8EF', label: 'לא מזוהה' },
    internal: { bg: '#FFF8E1', border: '#FFE082', label: 'פנימי בלבד' },
};
const SOURCE: Record<string, string> = { bots: 'מייל / WhatsApp / עוזר קולי', priority: 'Priority', portal: 'הפורטל', internal: 'הפורטל', unknown: '' };

/**
 * The messages. `chat` (owner 2026-11-22, the «Service Calls v2» design): a conversation — oldest first, the customer's
 * bubbles on the left (the end), ours on the right (the start — owner 2026-11-23, as in Priority), at most 86% wide. The internal
 * notes are a conversation too (owner 2026-11-22: «like with the customer») — mine on the right, the colleagues' on the left. Without `chat`: full width, newest first.
 */
export const MessageList: React.FC<{ items: SvcMessage[]; empty: string; chat?: boolean }> = ({ items, empty, chat }) => {
    const list = chat ? [...items].reverse() : items;           // the API sends newest first
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
            {list.length === 0 && <Typography variant="body2" color="text.secondary">{empty}</Typography>}
            {list.map(m => {
                const st = MSG_STYLE[m.kind] || MSG_STYLE.unknown;
                return (
                    <Box key={m.id} sx={{ display: 'flex', justifyContent: chat && !(m.kind === 'reply' || (m.kind === 'internal' && m.mine)) ? 'flex-end' : 'flex-start' }}>
                        <Box sx={{ maxWidth: chat ? '86%' : '100%', width: chat ? 'auto' : '100%', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 0.75,
                            px: 1.75, py: 1.25, borderRadius: '10px', bgcolor: st.bg, border: 1, borderColor: st.border }} data-testid={`svc-msg-${m.kind}`}>
                            {/* one line: the author, «לקוח · מקור» (cut with «…» when narrow), the send state, the time at the far end */}
                            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'baseline', minWidth: 0 }}>
                                <Typography component="span" sx={{ fontSize: 12.5, fontWeight: 600, whiteSpace: 'nowrap', flexShrink: 0 }}>{m.author || st.label}</Typography>
                                <Typography component="span" title={SOURCE[m.source] || undefined} sx={{ fontSize: 12.5, color: SVC.hint, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', minWidth: 0 }}>
                                    {st.label}{SOURCE[m.source] ? ` · ${SOURCE[m.source]}` : ''}</Typography>
                                {m.send_state && <Chip size="small" label={m.send_state} title={m.send_state === 'נשלח' ? 'התשובה הגיעה ל-Priority' : m.send_state === 'ממתין' ? 'התשובה עוד לא נשלחה ל-Priority' : 'השליחה ל-Priority לא עברה — הסיבה מתחת'} color={m.send_state === 'נשלח' ? 'success' : m.send_state === 'ממתין' ? 'warning' : 'error'} sx={{ height: 20, alignSelf: 'center', flexShrink: 0 }} />}
                                <Typography component="span" sx={{ ml: 'auto', pl: 1, fontSize: 12, color: SVC.hint, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', flexShrink: 0 }}>{dt(m.at)}</Typography>
                            </Box>
                            <Typography sx={{ fontSize: 14, lineHeight: 1.55, color: '#37474F', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{m.text}</Typography>
                            {m.send_error && <Typography variant="caption" color="error" display="block">{m.send_error}</Typography>}
                        </Box>
                    </Box>
                );
            })}
        </Box>
    );
};

/** The reply box (redesign 2026-11-22): a framed text area, the template picker and the send button in its bottom bar. */
export const Composer: React.FC<{ label: string; button: string; testid: string; confirm?: string; onSend: (text: string) => Promise<boolean>; templates?: { id: number; title: string; text: string }[]; initialText?: string; tone?: 'reply' | 'note'; hint?: string }> = ({ label, button, testid, confirm, onSend, templates, initialText, tone = 'reply', hint }) => {
    const [text, setText] = useState(initialText || '');
    const [busy, setBusy] = useState(false);
    const note = tone === 'note';
    return (
        <Box sx={{ mb: 1.5, border: 1, borderColor: note ? '#FFD54F' : '#CFD8DC', bgcolor: note ? '#FFFDF5' : 'background.paper', borderRadius: '10px', overflow: 'hidden',
            '&:focus-within': { borderColor: note ? '#FFB300' : 'primary.main' } }}>
            <InputBase fullWidth multiline minRows={3} maxRows={12} placeholder={label} value={text} onChange={e => setText(e.target.value)}
                inputProps={{ 'data-testid': `${testid}-text`, maxLength: 8000, 'aria-label': label }} sx={{ px: 1.5, py: 1.25, fontSize: 14 }} />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1, py: 0.75, borderTop: 1, borderColor: note ? '#FFE082' : '#EEF4F8', bgcolor: note ? 'transparent' : '#F5F9FC' }}>
                {!!templates?.length && (
                    <Tooltip describeChild title="תבנית — מכניסה לתיבה טקסט מוכן (מחליפה את מה שכתוב בה)" placement="top">
                    <TextField select size="small" variant="standard" value="" onChange={e => { const tp = templates.find(x => String(x.id) === e.target.value); if (tp) setText(tp.text); }}
                        SelectProps={{ displayEmpty: true, renderValue: () => 'תבנית', disableUnderline: true } as object} sx={{ minWidth: 90, '& .MuiSelect-select': { fontSize: 13, color: 'text.secondary' } }}
                        inputProps={{ 'data-testid': `${testid}-template` }}>
                        {templates.map(tp => <MenuItem key={tp.id} value={String(tp.id)}>{tp.title}</MenuItem>)}
                    </TextField>
                    </Tooltip>
                )}
                <Box sx={{ flex: 1 }} />
                <Tooltip describeChild title={hint || ''}>
                    <span><Button size="small" variant="contained" color={note ? 'warning' : 'primary'} disabled={busy || !text.trim()} data-testid={`${testid}-send`} onClick={async () => {
                        if (confirm && !window.confirm(confirm)) return;
                        setBusy(true);
                        try { if (await onSend(text.trim())) setText(''); } finally { setBusy(false); }
                    }}>{button}</Button></span>
                </Tooltip>
            </Box>
        </Box>
    );
};
