/**
 * The work zone's buttons of a ticket (owner 2026-11-24, the «Service Calls v3» handoff §3–§4): the hand-over card, the main
 * buttons of the moment (height 36) and «עוד» — a menu with the rest (hand-over, release, prepared actions, «שמירה למאגר הידע», the
 * special routes; in the side panel also the route records, «עדכון ללקוח…» and «Claude…»). Every action opens its own dialog
 * (`SvcActionDialog`) instead of a form under the row or the browser's prompt. Only the look changed: the same API calls, the same
 * server checks, the same test ids.
 */
import React, { useState } from 'react';
import { Box, Button, Divider, FormControlLabel, ListItemIcon, ListItemText, Menu, MenuItem, Switch, TextField, Typography } from '@mui/material';
import {
    AutoAwesome as AiIcon, Build as LabIcon, DirectionsCar as CarIcon, DoneAll as OverrideIcon, Bolt as ActionIcon, ListAlt as RouteIcon,
    LogoutOutlined as ReleaseIcon, MailOutline as MailIcon, MenuBook as KmsIcon, MoreHoriz as MoreIcon, PersonAddAlt as AssignIcon,
    RequestQuote as QuoteIcon, SwapHoriz as TransferIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcDueMode, SvcPreparedAction, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { ActionDialog } from './SvcKits';
import { KmsDialog } from './SvcKnowledge';
import { RouteDialog } from './SvcRoutes';
import { PeoplePicker, SvcActionDialog } from './SvcActionDialog';
import { ROUTE_ITEM, dt, routeKinds, type RouteKind } from './svcTicketUtil';
import { V3 } from './svcStyle';
import { DuePicker, ReminderPill } from './SvcTaskUi';
import { HelpersButton, HelpersPick } from './SvcHelpers';
import { WaitMailBox } from './SvcWaitMail';
import { NO_MAIL, waitMailFor, waitMailProblem, waitMailStart, waitMailTemplate, type WaitMail } from './svcWaitMailUtil';

type Form = '' | 'waiting' | 'closed' | 'transfer' | 'assign' | 'release' | 'decline';
const ROUTE_ICON: Record<RouteKind, React.ReactNode> = { onsite: <CarIcon fontSize="small" />, lab: <LabIcon fontSize="small" />, quote: <QuoteIcon fontSize="small" /> };
const BTN = { height: 36 } as const;

/** the side panel's own items of «עוד» (the full page shows these blocks in its side column) */
export interface PeekItems { routes?: () => void; notice?: () => void; assist?: () => void }

export const TicketActions: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void; between?: React.ReactNode; peek?: PeekItems }> = ({ t, onCard, reload, between, peek }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    const [pick, setPick] = useState<HTMLElement | null>(null);           // «פעולה מוכנה…» — which one
    const [action, setAction] = useState<SvcPreparedAction | null>(null);
    const [kms, setKms] = useState(false);
    const [route, setRoute] = useState<RouteKind | null>(null);
    const [form, setForm] = useState<Form>('');
    const [to, setTo] = useState('');
    const [note, setNote] = useState('');
    const [reason, setReason] = useState('customer');
    const [until, setUntil] = useState('');        // optional (owner 2026-11-23)
    const [remind, setRemind] = useState(false);   // «עד תאריך» + «חלון תזכורת» at `until` (owner 2026-11-28, 3rd round)
    const [helpersPick, setHelpersPick] = useState<string[]>([]);   // «טכנאים נוספים» with «שיבוץ ל…» (owner 2026-11-29)
    const [waitMode, setWaitMode] = useState<SvcDueMode>('by');   // «מועד קבוע מראש» — back to it AT that moment, with the pop-up
    const [waitNote, setWaitNote] = useState('');  // «תיאור / סיבה» (owner 2026-11-28) — goes with the task «ממתינה»
    const [waitMail, setWaitMail] = useState<WaitMail>(NO_MAIL);   // «שליחת מייל ללקוח» (owner 2026-12-01) — the «תיאור» is the e-mail
    const [code, setCode] = useState('solved');
    const [dupOf, setDupOf] = useState('');       // «קריאה כפולה» — the original's number (optional, owner 2026-12-04)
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
    if (!t.can_work) return <>{between}</>;
    const closedState = ['closed', 'final', 'cancelled'].includes(t.state) || !t.prio_active;
    const openReq = t.tasks.find(k => k.required && !k.done_at);       // blocks «נסגרה» — except the manager of the day, with a reason
    const open = (f: Form) => {
        setMenu(null); setDupOf(''); setTo(''); setNote(''); setChecked(''); setNextStep(''); setDue(''); setOverride(''); setUntil(''); setWaitNote(''); setRemind(false); setWaitMode('by'); setHelpersPick((t.helpers || []).map(x => x.id));
        if (f === 'waiting') pickReason('customer' in t.wait_reasons ? 'customer' : Object.keys(t.wait_reasons)[0] || 'customer', '');
        if (f === 'closed') setCode('solved' in t.close_codes ? 'solved' : Object.keys(t.close_codes)[0] || 'solved');
        setForm(f);
    };
    /** a reason of the e-mail (settings) starts the box as the settings say, with the default template when «תיאור» is empty */
    function pickReason(r: string, text: string) {
        setReason(r);
        const m = waitMailStart(t, r);
        setWaitMail(m);
        if (m.on && !text.trim()) setWaitNote(waitMailTemplate(t));
    }
    const mailOn = waitMail.on && waitMailFor(t, reason);
    const mailProblem = mailOn ? waitMailProblem(waitMail, waitNote) : null;
    const waitSave = async () => {
        const r = await api.svcMove(t.docno, { version: t.version, state: 'waiting', wait_reason: reason, wait_note: waitNote.trim() || undefined,
            follow_up_at: until ? new Date(until).toISOString() : undefined, due_mode: until ? waitMode : 'by',
            remind: !!until && (waitMode === 'at' || remind) && t.task_features?.reminders !== false,
            ...(mailOn ? { mail: true, mail_to: waitMail.to.trim() } : {}) });
        if (r.mail) enqueueSnackbar(r.mail.state === 'sent' ? `המייל נשלח ל-${r.mail.to}` : `הקריאה עברה ל«ממתינה», אבל המייל לא נשלח: ${r.mail.error || ''}`,
            { variant: r.mail.state === 'sent' ? 'success' : 'error', autoHideDuration: 8000 });
        return r;
    };
    const item = (key: string, icon: React.ReactNode, label: string, onClick: (e: React.MouseEvent<HTMLElement>) => void, testid?: string, color?: string) => (
        <MenuItem key={key} onClick={onClick} data-testid={testid} sx={{ fontSize: 14, py: 0.9, color }}>
            <ListItemIcon sx={{ color: color || 'text.secondary' }}>{icon}</ListItemIcon><ListItemText primaryTypographyProps={{ fontSize: 14 }}>{label}</ListItemText>
        </MenuItem>
    );
    // «עוד» in groups split by a line (the handoff's order)
    const kinds = routeKinds(t);
    const groups: React.ReactNode[][] = [];
    if (!closedState && t.mine) groups.push([
        !t.transfer && item('transfer', <TransferIcon fontSize="small" />, 'העברה לעמית…', () => open('transfer'), 'svc-transfer'),
        item('release', <ReleaseIcon fontSize="small" />, 'שחרור…', () => open('release'), 'svc-release'),
    ].filter(Boolean));
    if (!closedState && !t.mine && t.owner && t.can_assign) groups.push([item('assign', <AssignIcon fontSize="small" />, 'שיבוץ מחדש…', () => open('assign'), 'svc-assign')]);
    groups.push([
        !closedState && t.mine && t.actions.length > 0 && item('action', <ActionIcon fontSize="small" />, 'פעולה מוכנה…', e => setPick(e.currentTarget), 'svc-action'),
        t.kms_on && item('kms', <KmsIcon fontSize="small" />, 'שמירה למאגר הידע', () => { setMenu(null); setKms(true); }, 'svc-kms'),
    ].filter(Boolean));
    groups.push(kinds.map(k => item(k, ROUTE_ICON[k], ROUTE_ITEM[k], () => { setMenu(null); setRoute(k); }, `svc-to-${k}`)));
    if (peek) groups.push([
        peek.routes && (t.visit || t.quote || t.lab) && item('routes', <RouteIcon fontSize="small" />, 'הגעה / מעבדה / הצעה — פרטים…', () => { setMenu(null); peek.routes!(); }, 'svc-routes-open'),
        peek.notice && (t.notify.enabled || t.notify.notices.length > 0 || !!t.notify.survey) && item('notice', <MailIcon fontSize="small" />, 'עדכון ללקוח…', () => { setMenu(null); peek.notice!(); }, 'svc-notice-item'),
        peek.assist && t.ai_on && item('assist', <AiIcon fontSize="small" />, 'Claude…', () => { setMenu(null); peek.assist!(); }, 'svc-assist-item'),
    ].filter(Boolean));
    if (!closedState && !t.mine && t.can_assign && openReq) groups.push([
        item('override', <OverrideIcon fontSize="small" />, 'סגירה למרות משימת חובה…', () => open('closed'), 'svc-close-override', '#B26A00'),
    ]);
    const shown = groups.filter(g => g.length);
    const moveLabel = (m: string) => (m === 'in_progress' ? (t.state === 'waiting' ? 'חזרה לטיפול' : 'תחילת טיפול') : m === 'waiting' ? 'המתנה…' : m === 'closed' ? 'נסגרה…' : m);
    const tr = t.transfer;
    return (
        <Box data-testid="svc-actions">
            {t.close_label && <Typography sx={{ fontSize: 13.5, mb: 1 }}>נסגרה: {t.close_label} · {dt(t.closed_at)}</Typography>}
            {tr && (tr.can_accept ? (
                <Box sx={{ p: 1.5, mb: 1.5, borderRadius: '10px', border: 1, borderColor: V3.transferIn.border, bgcolor: V3.transferIn.bg }} data-testid="svc-transfer-pending">
                    <Typography sx={{ fontSize: 14, fontWeight: 600 }}>{tr.from || 'עמית'} העביר/ה אליך — ממתינה לקבלה</Typography>
                    <Typography sx={{ fontSize: 13.5, mt: 0.25 }}>«{tr.reason}»</Typography>
                    {(tr.checked || tr.next_step || tr.customer_due) && <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mt: 0.25 }}>
                        {[tr.checked && `נבדק: ${tr.checked}`, tr.next_step && `הצעד הבא: ${tr.next_step}`, tr.customer_due && `הובטח ללקוח עד ${dt(tr.customer_due)}`].filter(Boolean).join(' · ')}
                    </Typography>}
                    <Box sx={{ display: 'flex', gap: 1, mt: 1.25 }}>
                        <Button size="small" variant="contained" disabled={busy} data-testid="svc-transfer-accept" onClick={() => run(() => api.svcTransferAct(tr.id, 'accept'), 'הקריאה אצלך')}>קבלה</Button>
                        <Button size="small" color="inherit" disabled={busy} data-testid="svc-transfer-decline" onClick={() => open('decline')}>דחייה…</Button>
                    </Box>
                </Box>
            ) : (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.5, py: 0.75, mb: 1.5, borderRadius: '10px', border: 1, borderColor: V3.transferOut.border, bgcolor: V3.transferOut.bg }} data-testid="svc-transfer-pending">
                    <Typography sx={{ fontSize: 13.5, flex: 1 }}>הועברה ל{tr.to} — ממתינה לקבלה…</Typography>
                    {tr.can_cancel && <Button size="small" variant="text" disabled={busy} data-testid="svc-transfer-cancel" onClick={() => run(() => api.svcTransferAct(tr.id, 'cancel'), 'ההעברה בוטלה')}>ביטול ההעברה</Button>}
                </Box>
            ))}
            {between}
            {t.state === 'waiting' && t.wait_reason_label && <Typography sx={{ fontSize: 13.5, mb: 1 }} data-testid="svc-wait-line">ממתינה: {t.wait_reason_label}{t.follow_up_at ? ` · ${t.reminder ? 'חוזרים לטיפול ב' : 'עד'} ${dt(t.follow_up_at)}` : ''}
                {t.reminder && <Box component="span" sx={{ marginInlineStart: '8px', display: 'inline-flex', verticalAlign: 'middle' }}><ReminderPill r={t.reminder} /></Box>}
                {t.wait_note && <Box component="span" sx={{ display: 'block', color: 'text.secondary', whiteSpace: 'pre-wrap' }}>{t.wait_note}</Box>}</Typography>}
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                {!t.mine && !t.owner && !closedState && <Button variant="contained" sx={BTN} disabled={busy} data-testid="svc-take"
                    onClick={() => run(() => api.svcTake(t.docno, t.version), 'הקריאה אצלך')}>קח אליי</Button>}
                {!t.owner && t.can_assign && !closedState && <Button variant="outlined" sx={BTN} disabled={busy} data-testid="svc-assign" onClick={() => open('assign')}>שיבוץ ל…</Button>}
                {!t.mine && t.owner && <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>בטיפול של {t.owner}</Typography>}
                {t.mine && t.moves.map(m => {
                    const solid = m === 'in_progress' || (m === 'closed' && t.state === 'in_progress');
                    return (
                        <Button key={m} variant={solid ? 'contained' : 'outlined'} color={m === 'closed' ? 'success' : 'primary'} sx={BTN} disabled={busy} data-testid={`svc-move-${m}`}
                            onClick={() => (m === 'in_progress' ? run(() => api.svcMove(t.docno, { version: t.version, state: m }), 'בטיפול') : open(m as Form))}>
                            {moveLabel(m)}
                        </Button>
                    );
                })}
                {t.mine && t.moves.length === 0 && !closedState && <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>הקריאה אצלך</Typography>}
                {!closedState && <HelpersButton t={t} onCard={onCard} />}
                <Box sx={{ flex: 1 }} />
                {shown.length > 0 && <Button color="inherit" sx={{ ...BTN, color: 'text.secondary' }} startIcon={<MoreIcon />} onClick={e => setMenu(e.currentTarget)}
                    aria-haspopup="menu" aria-expanded={!!menu} data-testid="svc-more-actions">עוד</Button>}
            </Box>
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }} transformOrigin={{ vertical: 'top', horizontal: 'left' }}
                slotProps={{ paper: { sx: { width: V3.menu.width, borderRadius: V3.menu.radius, boxShadow: V3.menu.shadow, mt: 0.5 } } }} data-testid="svc-more-menu-actions">
                {shown.flatMap((g, i) => (i ? [<Divider key={`d${i}`} sx={{ my: '4px !important' }} />, ...g] : g))}
            </Menu>
            <Menu anchorEl={pick} open={!!pick} onClose={() => setPick(null)}>
                {t.actions.map(x => <MenuItem key={x.id} onClick={() => { setPick(null); setMenu(null); setAction(x); }}>{x.title}</MenuItem>)}
            </Menu>
            <ActionDialog t={t} action={action} onClose={() => setAction(null)} onCard={onCard} />
            <KmsDialog t={t} open={kms} onClose={() => setKms(false)} onSaved={reload} />
            <RouteDialog t={t} kind={route} onClose={() => setRoute(null)} onCard={onCard} />

            <SvcActionDialog open={form === 'waiting'} title="המתנה" docno={t.docno} confirm={mailOn ? 'שמירה ושליחה' : 'שמירה'} busy={busy} testid="svc-wait-dialog"
                description="הקריאה עוברת ל«ממתינה» והטיימר נעצר. נוצרת משימה «ממתינה» עם התיאור (ב«משימות» וב«היום שלי» של מי שהקריאה אצלו); «עד תאריך» — זה מועד המשימה; «מועד קבוע מראש» — חוזרים לטיפול בדיוק בזמן הזה, וקופץ חלון בכל הלשוניות."
                disabled={!!mailProblem} onClose={() => setForm('')}
                onConfirm={() => run(waitSave, 'ממתינה')}>
                <TextField select size="small" label="ממתינים ל" value={reason} onChange={e => pickReason(e.target.value, waitNote)} inputProps={{ 'data-testid': 'svc-wait-reason' }}>
                    {Object.entries(t.wait_reasons).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                </TextField>
                {waitMailFor(t, reason) && <WaitMailBox t={t} value={waitMail} onChange={setWaitMail} text={waitNote} onText={setWaitNote} />}
                <TextField size="small" label={mailOn ? 'תיאור — נשלח ללקוח במייל' : 'תיאור / סיבה'} multiline minRows={mailOn ? 4 : 2} maxRows={10} value={waitNote} onChange={e => setWaitNote(e.target.value)}
                    placeholder={mailOn ? 'מה כותבים ללקוח — או בוחרים תבנית' : 'למה ממתינים ולמה לשים לב — יופיע במשימה'} inputProps={{ maxLength: 4000, 'data-testid': 'svc-wait-note' }}
                    error={mailOn && !!mailProblem && mailProblem.includes('תיאור')} helperText={mailOn ? (mailProblem || 'גם המשימה «ממתינה» מקבלת את הטקסט הזה') : undefined} />
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: -0.5 }}>חוזרים לטיפול (לא חובה)</Typography>
                <DuePicker value={until} mode={waitMode} onChange={(v, m) => { setUntil(v); setWaitMode(m); }} testid="svc-wait-until" popup={t.task_features?.reminders !== false} />
                {until && waitMode === 'by' && t.task_features?.reminders !== false && <Box sx={{ border: 1, borderColor: '#D1C4E9', bgcolor: '#F7F4FC', borderRadius: 2, px: 1.5, py: 0.75 }}>
                    <FormControlLabel sx={{ m: 0 }} control={<Switch size="small" checked={remind} onChange={e => setRemind(e.target.checked)} data-testid="svc-wait-remind" />}
                        label={<Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>חלון תזכורת בדיוק בזמן הזה</Typography>} />
                    <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                        קופץ בכל הלשוניות הפתוחות של הפורטל — אצל מי שהקריאה אצלו (בלי מטפל — אצל כל מי שעובד על קריאות), ונסגר רק ב«אישור».</Typography>
                </Box>}
            </SvcActionDialog>

            <SvcActionDialog open={form === 'closed'} title={t.mine ? 'סגירת הקריאה' : 'סגירה למרות משימת חובה'} docno={t.docno} confirm="סגירת הקריאה" tone="success" busy={busy} testid="svc-close-dialog"
                description="הקריאה עוברת ל«נסגרה» והטיימר נעצר; ל-Priority נשלח «סוג קריאה» לפי «איך נסגרה»."
                disabled={!!openReq && (!t.can_assign || !override.trim())} onClose={() => setForm('')}
                onConfirm={() => run(() => api.svcMove(t.docno, { version: t.version, state: 'closed', close_code: code, duplicate_of: code === 'duplicate' && dupOf.trim() ? dupOf.trim() : undefined, override_reason: openReq ? override : undefined }), 'נסגרה')}>
                <TextField select size="small" label="איך נסגרה" value={code} onChange={e => setCode(e.target.value)}>
                    {Object.entries(t.close_codes).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                </TextField>
                {code === 'duplicate' && <TextField size="small" label="מספר הקריאה המקורית (לא חובה)" value={dupOf} onChange={e => setDupOf(e.target.value.toUpperCase())}
                    placeholder="SC26001234" helperText="הלקוח פתח את אותה קריאה כמה פעמים — כאן נסגרת הכפולה, והטיפול ממשיך בקריאה המקורית. בשתיהן נרשם קישור לשנייה."
                    inputProps={{ dir: 'ltr', maxLength: 20, 'data-testid': 'svc-close-duplicate-of' }} />}
                {openReq && t.can_assign && <TextField size="small" label={`סגירה למרות «${openReq.title.slice(0, 40)}» — סיבה`} value={override} required
                    onChange={e => setOverride(e.target.value)} inputProps={{ maxLength: 500, 'data-testid': 'svc-close-override-reason' }} />}
                {openReq && !t.can_assign && <Typography sx={{ fontSize: 13, color: 'warning.dark' }}>יש משימת חובה פתוחה — סוגרים אותה קודם, או המנהל התורן סוגר עם סיבה.</Typography>}
            </SvcActionDialog>

            <SvcActionDialog open={form === 'transfer'} title="העברה לעמית" docno={t.docno} confirm="העברה" busy={busy} testid="svc-transfer-form"
                description="הקריאה נשארת אצלך עד שמי שמקבל אותה לוחץ «קבלה». הטיימר שלך נעצר עכשיו."
                disabled={!to || !note.trim()} onClose={() => setForm('')}
                onConfirm={() => run(() => api.svcTransfer(t.docno, t.version, { user_id: to, reason: note, checked, next_step: nextStep, customer_due: due ? new Date(due).toISOString() : undefined }), 'ההעברה נשלחה')}>
                <PeoplePicker value={to} onChange={setTo} exclude={t.owner} />
                <TextField size="small" label="למה מעבירים" required value={note} onChange={e => setNote(e.target.value)} />
                <TextField size="small" label="מה כבר נבדק" value={checked} onChange={e => setChecked(e.target.value)} />
                <TextField size="small" label="הצעד הבא" value={nextStep} onChange={e => setNextStep(e.target.value)} />
                <TextField type="datetime-local" size="small" label="הובטח ללקוח עד (לא חובה)" value={due} onChange={e => setDue(e.target.value)} InputLabelProps={{ shrink: true }} />
            </SvcActionDialog>

            <SvcActionDialog open={form === 'assign'} title={t.owner ? 'שיבוץ מחדש' : 'שיבוץ ל…'} docno={t.docno} confirm="שיבוץ" busy={busy} testid="svc-assign-dialog"
                description="הקריאה עוברת מיד למי שנבחר, בלי קבלה; הוא רואה חלון «שובצה אליך קריאה». ההערה נשמרת כהערה פנימית."
                disabled={!to} onClose={() => setForm('')}
                onConfirm={() => run(() => api.svcAssign(t.docno, t.version, to, note, helpersPick.filter(x => x !== to)), 'שובץ')}>
                <PeoplePicker value={to} onChange={setTo} />
                <HelpersPick value={helpersPick} onChange={setHelpersPick} exclude={to} max={t.helpers_max || 2} />
                <TextField size="small" label="הערה" value={note} onChange={e => setNote(e.target.value)} inputProps={{ maxLength: 300 }} />
            </SvcActionDialog>

            <SvcActionDialog open={form === 'release'} title="שחרור הקריאה" docno={t.docno} confirm="שחרור" busy={busy} testid="svc-release-dialog"
                description="הקריאה חוזרת ל«ממתינה להקצאה» בלי מטפל והטיימר נעצר; ל-Priority נשלח «סוג קריאה» כמו לקריאה חדשה."
                onClose={() => setForm('')} onConfirm={() => run(() => api.svcRelease(t.docno, t.version, note), 'שוחררה')}>
                <TextField size="small" label="סיבה (לא חובה)" value={note} onChange={e => setNote(e.target.value)} inputProps={{ 'data-testid': 'svc-release-reason' }} />
            </SvcActionDialog>

            {tr && <SvcActionDialog open={form === 'decline'} title="דחיית ההעברה" docno={t.docno} confirm="דחייה" busy={busy} testid="svc-decline-dialog"
                description={`הקריאה נשארת אצל ${tr.from || 'מי שהעביר'}, והוא מקבל את התשובה בפעמון.`}
                disabled={!note.trim()} onClose={() => setForm('')} onConfirm={() => run(() => api.svcTransferAct(tr.id, 'decline', note), 'ההעברה נדחתה')}>
                <TextField size="small" label="למה לא מקבלים" required value={note} onChange={e => setNote(e.target.value)} autoFocus />
            </SvcActionDialog>}
        </Box>
    );
};

