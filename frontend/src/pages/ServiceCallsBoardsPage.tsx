/**
 * «קריאות שירות» — the boards of the special routes (CONCEPT.md §6, stage 2a): «יציאות לשטח» (the pool and planning a trip),
 * «היציאה שלי» (the technician's day, phone-friendly), «מעבדה» and «הצעות מחיר». Backend: routers/service_calls.py.
 * Owner 2026-11-23:
 * - «יציאות לשטח» only with its permission `service_calls.field` (read: the board; write: planning, editing, «החזרה לתור»);
 *   2026-11-24: «מעבדה» (`service_calls.lab`) and «הצעות מחיר» (`service_calls.quotes`) the same way;
 * - a ticket opens in the side panel on the same page (`PeekDrawer`, `?t=`), not in the queue;
 * - several are chosen and go back to the queue («החזרה לתור»), on every board; what was typed is editable;
 * - a ticket is on one board at a time (the server shows a record only while its ticket is in that state);
 * - the way a ticket went («הצעת מחיר ← מעבדה ← יציאה») is one small line; the lab shows the quote it prepares by, with its PDF.
 * Owner 2026-11-24: every record «העברה ל…» any other stage (`MoveMenu`); a planned visit «ביטול תכנון»; «החזרה ללקוח…» from the lab
 * is a visit «החזרת מכשיר», and in «היציאה שלי» the technician closes the ticket with a summary he edits («נמסר ללקוח»).
 */
import React, { useCallback, useContext, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Link, MenuItem, Paper, Tab, Tabs, TextField, Typography, Tooltip } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { ReceiptButton } from '../components/ServiceCalls/SvcReceipt';
import type { SvcLab, SvcQuote, SvcTicketBrief, SvcVisit } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { LabQuoteBox, LabSteps, MoveMenu, PathLine, QuotePdf, QuoteSteps, RouteEditDialog, type RouteKind } from '../components/ServiceCalls/SvcRoutes';
import { FileList } from '../components/ServiceCalls/SvcFiles';
import { PeekDrawer } from '../components/ServiceCalls/SvcTicketPeek';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';

const d = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const daysSince = (v?: string | null) => (v ? Math.floor((Date.now() - new Date(v).getTime()) / 86400000) : 0);

/** opens a ticket in the side panel of this page (owner 2026-11-23) */
const PeekCtx = React.createContext<(docno: string) => void>(() => undefined);

const TicketLine: React.FC<{ v: { ticket?: SvcTicketBrief } }> = ({ v }) => {
    const open = useContext(PeekCtx);
    return v.ticket ? (
        <Typography variant="body2" fontWeight={600}>
            {v.ticket.vip && <Tooltip title="קריאת VIP"><StarIcon fontSize="inherit" color="warning" sx={{ verticalAlign: 'middle', mr: 0.5 }} /></Tooltip>}
            <Link component="button" type="button" onClick={() => open(v.ticket!.docno)} title="פתיחת הקריאה בחלון הצד — בלי לצאת מהדף" data-testid="svc-board-open"
                sx={{ fontWeight: 600, verticalAlign: 'baseline' }}><bdi dir="ltr">{v.ticket.docno}</bdi></Link> · {v.ticket.company || '—'} · {v.ticket.details || ''}
            {' '}<PathLine path={v.ticket.path} />
        </Typography>
    ) : null;
};

/** «החזרה לתור» for the chosen records of a board */
const BackSelected: React.FC<{ kind: RouteKind; ids: number[]; onDone: () => void }> = ({ kind, ids, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <Tooltip describeChild title="החזרה לתור — הקריאות שסומנו יוצאות מהלוח הזה וחוזרות לתור הקריאות: «משויכת» למטפל שלהן, או «ממתינה להקצאה» כשאין">
            <span><Button size="small" variant="outlined" disabled={!ids.length} data-testid={`svc-back-selected-${kind}`} onClick={async () => {
                try {
                    const r = await api.svcRoutesBack(kind, ids);
                    if (r.done.length) enqueueSnackbar(`הוחזרו לתור: ${r.done.length}`, { variant: 'success' });
                    if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning', autoHideDuration: 10000 });
                    onDone();
                } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
            }}>החזרה לתור{ids.length ? ` (${ids.length})` : ''}</Button></span>
        </Tooltip>
    );
};

const DeliveryChip: React.FC<{ v: SvcVisit }> = ({ v }) => (v.delivery ? (
    <Tooltip describeChild title="החזרת מכשיר — לוקחים ללקוח את המכשיר מהמעבדה; הטכנאי סוגר את הקריאה כשמסר">
        <Chip size="small" color="warning" variant="outlined" label="החזרת מכשיר" data-testid="svc-delivery" />
    </Tooltip>
) : null);
const DELIVERED = 'המכשיר נמסר ללקוח.';

const EditButton: React.FC<{ onClick: () => void }> = ({ onClick }) => (
    <Tooltip describeChild title="עריכה — תיקון מה שנכתב (גם הכתובת); נרשם ב«ציר זמן» של הקריאה">
        <Button size="small" color="inherit" onClick={onClick} data-testid="svc-board-edit">עריכה</Button>
    </Tooltip>
);

const FieldBoard: React.FC<{ tick: number }> = ({ tick }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ day: string; can_plan_others: boolean; can_write: boolean; pool: SvcVisit[]; planned: SvcVisit[] } | null>(null);
    const [day, setDay] = useState('');           // '' = the server's today (Israel), not the browser's
    const [pick, setPick] = useState<number[]>([]);
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [tech, setTech] = useState('');
    const [q, setQ] = useState('');
    const [edit, setEdit] = useState<SvcVisit | null>(null);
    const load = useCallback(() => api.svcField(day || undefined).then(x => { setData(x); setPick(p => p.filter(id => x.pool.some(v => v.id === id))); })
        .catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [day, enqueueSnackbar]);
    useEffect(() => { load(); }, [load, tick]);
    useEffect(() => { api.svcPeople().then(setPeople).catch(() => undefined); }, []);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const pool = data.pool.filter(v => !q || `${v.address} ${v.ticket?.company} ${v.what} ${v.ticket?.docno}`.includes(q));
    const minutes = pool.filter(v => pick.includes(v.id)).reduce((a, v) => a + (v.duration_min || 0), 0);
    const target = tech || user?.id || '';
    return (
        <Box data-testid="svc-field">
            {data.can_write ? (
                <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, mb: 2, display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Typography fontWeight={700} sx={{ flex: 1 }} title="בוחרים תאריך ומי יוצא, מסמנים ביקורים מהרשימה — הסדר שבו מסמנים הוא סדר הביקורים — ולוחצים «תכנון»">תכנון יציאה</Typography>
                    <TextField size="small" type="date" label="תאריך" value={day || data.day} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <TextField select size="small" label="מי יוצא" value={target} onChange={e => setTech(e.target.value)} sx={{ minWidth: 160 }} title="הטכנאי שיוצא — הקריאות עוברות אליו">
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <Tooltip describeChild title="כמה ביקורים סומנו, וכמה זמן הם אמורים לקחת לפי «משך משוער»"><Chip label={`נבחרו ${pick.length}${minutes ? ` · ~${Math.round(minutes / 6) / 10} שעות` : ''}`} /></Tooltip>
                    <Tooltip describeChild title="תכנון — הביקורים המסומנים נקבעים ליום שנבחר לפי הסדר, והקריאות עוברות לטכנאי שיוצא (ב-Priority — הטכנאי שלו, כשהכתיבה פעילה)">
                        <span><Button variant="contained" size="small" disabled={!pick.length} data-testid="svc-plan" onClick={async () => {
                            try { const r = await api.svcPlan({ day: day || data.day, user_id: target, visit_ids: pick }); enqueueSnackbar(`תוכננו ${r.planned} ביקורים`, { variant: 'success' }); setPick([]); load(); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'התכנון נכשל'), { variant: 'error' }); }
                        }}>תכנון</Button></span>
                    </Tooltip>
                    <BackSelected kind="onsite" ids={pick} onDone={() => { setPick([]); load(); }} />
                </Paper>
            ) : (
                <Alert severity="info" sx={{ mb: 2 }}>צפייה בלבד — תכנון יציאות, עריכה ו«החזרה לתור» בהרשאה «יציאות לשטח» בעריכה.</Alert>
            )}
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                <TextField size="small" placeholder="חיפוש: כתובת, עיר, לקוח, מספר" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', md: 360 } }} />
                {!data.can_write && <TextField size="small" type="date" label="תאריך" value={day || data.day} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />}
                {data.can_write && <Typography variant="caption" color="text.secondary">הסדר שבו מסמנים הוא סדר הביקורים. קריאות VIP — ראשונות.</Typography>}
            </Box>
            <Typography variant="subtitle1" fontWeight={700} title="קריאות שצריך להגיע בהן ללקוח ועוד לא תוכננו — VIP ראשונות, אחר כך לפי «עד תאריך»">ממתינות להגעה ({data.pool.length})</Typography>
            {pool.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>אין.</Typography>}
            {pool.map(v => (
                <Paper key={v.id} variant="outlined" sx={{ p: 1.25, mb: 1, borderRadius: 2, display: 'flex', gap: 1, alignItems: 'flex-start' }} data-testid="svc-pool-item">
                    {data.can_write && <Checkbox title="סימון — לתכנון (הסדר שבו מסמנים הוא סדר הביקורים) או ל«החזרה לתור»" checked={pick.includes(v.id)} onChange={e => setPick(e.target.checked ? [...pick, v.id] : pick.filter(x => x !== v.id))} inputProps={{ 'aria-label': `בחירת ${v.ticket?.docno}` }} />}
                    <Box sx={{ flex: 1 }}>
                        <TicketLine v={v} />
                        <Typography variant="body2">{v.address} · {v.what}</Typography>
                        <Typography variant="caption" color="text.secondary" title="משך משוער, מתי הלקוח במקום, עד תאריך, מה לקחת והערה">
                            {v.duration_min ? `${v.duration_min} דק׳ · ` : ''}{v.window ? `${v.window} · ` : ''}{v.due_date ? `עד ${d(v.due_date)} · ` : ''}{v.bring ? `לקחת: ${v.bring} · ` : ''}{v.outcome_note || ''}
                        </Typography>
                    </Box>
                    <DeliveryChip v={v} />
                    {pick.includes(v.id) && <Tooltip describeChild title="המקום של הביקור בסדר היציאה"><Chip size="small" color="primary" label={pick.indexOf(v.id) + 1} /></Tooltip>}
                    {v.can_edit && <EditButton onClick={() => setEdit(v)} />}
                    {data.can_write && <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={load} />}
                </Paper>
            ))}
            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2 }} title="הביקורים שכבר תוכננו לתאריך שנבחר: מי יוצא, הסדר והכתובת">מתוכננות ל-{d(data.day)}</Typography>
            {data.planned.length === 0 && <Typography variant="body2" color="text.secondary">אין.</Typography>}
            {data.planned.map(v => (
                <Box key={v.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2">{v.technician} · {v.order_no}. {v.address} {v.outcome_label ? `— ${v.outcome_label}` : ''}</Typography>
                        <TicketLine v={v} />
                    </Box>
                    <DeliveryChip v={v} />
                    {v.can_edit && <EditButton onClick={() => setEdit(v)} />}
                    {data.can_write && v.status === 'planned' && <Tooltip describeChild title="ביטול תכנון — הביקור חוזר ל«ממתינות להגעה» ואפשר לתכנן אותו מחדש">
                        <Button size="small" color="inherit" data-testid="svc-unplan" onClick={async () => {
                            try { await api.svcVisit(v.id, 'unplan'); enqueueSnackbar('הביקור חזר לממתינות', { variant: 'success' }); load(); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
                        }}>ביטול תכנון</Button>
                    </Tooltip>}
                    {data.can_write && v.status === 'planned' && <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={load} />}
                </Box>
            ))}
            <RouteEditDialog kind="onsite" rec={edit} onClose={() => setEdit(null)} onSaved={load} />
        </Box>
    );
};

const MyDay: React.FC<{ tick: number }> = ({ tick }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ day: string; visits: SvcVisit[]; outcomes: Record<string, string> } | null>(null);
    const [form, setForm] = useState<{ id: number; outcome: string; note: string } | null>(null);
    const [edit, setEdit] = useState<SvcVisit | null>(null);
    const load = useCallback(() => api.svcMyField().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load, tick]);
    const act = async (fn: () => Promise<unknown>) => { try { await fn(); load(); window.dispatchEvent(new Event('svc-timer')); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    return (
        <Box data-testid="svc-my-day">
            {data.visits.length === 0 && <Alert severity="info">אין לך יציאות מתוכננות להיום.</Alert>}
            {data.visits.map(v => (
                <Paper key={v.id} variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: 3 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center' }}>
                        <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>{v.order_no}. {v.ticket?.company}</Typography>
                        <DeliveryChip v={v} />
                        {v.can_edit && <EditButton onClick={() => setEdit(v)} />}
                    </Box>
                    <TicketLine v={v} />
                    <Typography variant="body2" sx={{ mt: 0.5 }}>
                        {v.address} · <Link href={`https://waze.com/ul?q=${encodeURIComponent(v.address || '')}`} target="_blank" rel="noopener noreferrer" title="ניווט לכתובת ב-Waze">ניווט</Link>
                    </Typography>
                    {v.ticket?.contact_phone && <Typography variant="body2">{v.ticket.contact_name} · <Link href={`tel:${v.ticket.contact_phone}`} title="התקשרות לאיש הקשר מהמכשיר שבידך"><bdi dir="ltr">{v.ticket.contact_phone}</bdi></Link></Typography>}
                    <Typography variant="body2">מה לעשות: {v.what}{v.bring ? ` · לקחת: ${v.bring}` : ''}</Typography>
                    {v.status === 'done' ? <Tooltip describeChild title="הביקור סוכם — זה הסיכום שנבחר"><Chip size="small" color="success" label={v.outcome_label || 'בוצע'} sx={{ mt: 1 }} /></Tooltip> : (
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                            {!v.arrived_at && <Tooltip describeChild title="הגעתי — מתחיל טיימר «באתר» על הקריאה"><Button size="small" variant="contained" onClick={() => act(() => api.svcVisit(v.id, 'arrive'))}>הגעתי</Button></Tooltip>}
                            {v.arrived_at && !v.left_at && <Tooltip describeChild title="יצאתי — עוצר את הטיימר «באתר»"><Button size="small" variant="outlined" onClick={() => act(() => api.svcVisit(v.id, 'leave'))}>יצאתי</Button></Tooltip>}
                            {v.delivery && <Tooltip describeChild title="נמסר ללקוח — סגירת הקריאה: הסיכום כבר כתוב, אפשר לשנות ולהוסיף; המכשיר נרשם «הוחזר ללקוח»">
                                <Button size="small" variant="contained" color="success" data-testid="svc-delivered" onClick={() => setForm({ id: v.id, outcome: 'solved', note: DELIVERED })}>נמסר — סגירת הקריאה…</Button>
                            </Tooltip>}
                            <Tooltip describeChild title="סיכום הביקור… — «נפתר במקום» (הקריאה נסגרת), הגעה נוספת, מעבדה, הצעת מחיר או «לא בוצע»"><Button size="small" onClick={() => setForm({ id: v.id, outcome: v.delivery ? 'not_done' : 'solved', note: '' })}>סיכום הביקור…</Button></Tooltip>
                        </Box>
                    )}
                    {form?.id === v.id && (
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                            <TextField select size="small" label="סיכום" value={form.outcome} onChange={e => setForm({ ...form, outcome: e.target.value })} sx={{ minWidth: 170 }}>
                                {Object.entries(data.outcomes).map(([k, l]) => <MenuItem key={k} value={k}>{v.delivery && k === 'solved' ? 'נמסר ללקוח — הקריאה נסגרת' : l}</MenuItem>)}
                            </TextField>
                            <TextField size="small" label={form.outcome === 'solved' ? 'סיכום (אפשר לשנות ולהוסיף)' : 'הערה'} multiline={form.outcome === 'solved'} required={form.outcome === 'not_done' || form.outcome === 'again'} value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} sx={{ flex: 1, minWidth: 220 }}
                                inputProps={{ 'data-testid': 'svc-outcome-note' }} helperText={form.outcome === 'not_done' || form.outcome === 'again' ? 'שדה חובה — למה' : undefined} />
                            <Tooltip describeChild title="שמירת סיכום הביקור — לפי הסיכום הקריאה נסגרת, חוזרת ל«יציאות לשטח» או עוברת למעבדה / להצעת מחיר"><Button size="small" variant="contained" onClick={() => {
                                if ((form.outcome === 'not_done' || form.outcome === 'again') && !form.note.trim()) { enqueueSnackbar('חסר שדה חובה: «הערה» — למה', { variant: 'warning' }); return; }
                                act(async () => { await api.svcVisitOutcome(form.id, form.outcome, form.note); setForm(null); });
                            }}>{form.outcome === 'solved' ? 'סגירת הקריאה' : 'שמירה'}</Button></Tooltip>
                            <Button size="small" onClick={() => setForm(null)}>ביטול</Button>
                        </Box>
                    )}
                </Paper>
            ))}
            <RouteEditDialog kind="onsite" rec={edit} onClose={() => setEdit(null)} onSaved={load} />
        </Box>
    );
};

const LabBoard: React.FC<{ tick: number }> = ({ tick }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ steps: Record<string, string>; can_write: boolean; jobs: SvcLab[] } | null>(null);
    const [pick, setPick] = useState<number[]>([]);
    const [edit, setEdit] = useState<SvcLab | null>(null);
    const load = useCallback(() => api.svcLabBoard().then(x => { setData(x); setPick(p => p.filter(id => x.jobs.some(j => j.id === id))); })
        .catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load, tick]);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const cols = Object.entries(data.steps).filter(([k]) => k !== 'returned');
    return (
        <Box data-testid="svc-lab">
            {data.can_write && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1.5 }}>
                <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>מסמנים מכשירים כדי להחזיר את הקריאות לתור. «לפי הצעת מחיר» — מכינים לפי ההצעה שאושרה.</Typography>
                <BackSelected kind="lab" ids={pick} onDone={() => { setPick([]); load(); }} />
            </Box>}
            {!data.can_write && <Alert severity="info" sx={{ mb: 2 }}>צפייה בלבד — מעבר בין שלבים, עריכה ו«החזרה לתור» בהרשאה «מעבדה» בעריכה.</Alert>}
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: `repeat(${cols.length}, minmax(0, 1fr))` } }}>
                {cols.map(([k, label]) => {
                    const jobs = data.jobs.filter(j => j.step === k);
                    return (
                        <Paper key={k} variant="outlined" sx={{ p: 1, borderRadius: 2, bgcolor: 'action.hover' }}>
                            <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }} title="שלב במעבדה, וכמה מכשירים בו">{label} · {jobs.length}</Typography>
                            {jobs.map(j => (
                                <Paper key={j.id} sx={{ p: 1, mb: 1, borderRadius: 2 }} data-testid="svc-lab-item">
                                    <Box sx={{ display: 'flex', alignItems: 'flex-start' }}>
                                        {data.can_write && <Checkbox size="small" sx={{ p: 0.25 }} title="סימון ל«החזרה לתור»" checked={pick.includes(j.id)} onChange={e => setPick(e.target.checked ? [...pick, j.id] : pick.filter(x => x !== j.id))} inputProps={{ 'aria-label': `בחירת ${j.ticket?.docno}` }} />}
                                        <Box sx={{ flex: 1, minWidth: 0 }}><TicketLine v={j} /></Box>
                                    </Box>
                                    <Typography variant="caption" display="block" title="המכשיר: סוג, דגם, מספר סידורי">{j.device ? [j.device.kind, j.device.model, j.device.serial].filter(Boolean).join(' · ') : '—'}</Typography>
                                    {j.complaint && <Typography variant="caption" display="block" title="התקלה / מה צריך לעשות">{j.complaint}</Typography>}
                                    <Typography variant="caption" color={daysSince(j.received_at) > 7 ? 'error' : 'text.secondary'} display="block" title="כמה ימים המכשיר במעבדה (אדום אחרי שבוע), והחלק שממתינים לו">
                                        {daysSince(j.received_at)} ימים במעבדה{j.part ? ` · חלק: ${j.part}${j.part_eta ? ` (צפי ${d(j.part_eta)})` : ''}` : ''}
                                    </Typography>
                                    <LabQuoteBox j={j} canWork={data.can_write} onDone={load} />
                                    <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>
                                        <ReceiptButton jobId={j.id} />
                                        {data.can_write && <EditButton onClick={() => setEdit(j)} />}
                                        {data.can_write && <MoveMenu from="lab" id={j.id} ticket={j.ticket} onDone={load} />}
                                    </Box>
                                    {data.can_write && <LabSteps j={j} steps={data.steps} ticket={j.ticket} onDone={load} />}
                                </Paper>
                            ))}
                        </Paper>
                    );
                })}
            </Box>
            <RouteEditDialog kind="lab" rec={edit} onClose={() => setEdit(null)} onSaved={load} />
        </Box>
    );
};

const QuotesBoard: React.FC<{ tick: number }> = ({ tick }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ steps: Record<string, string>; can_write: boolean; quotes: SvcQuote[] } | null>(null);
    const [pick, setPick] = useState<number[]>([]);
    const [edit, setEdit] = useState<SvcQuote | null>(null);
    const load = useCallback(() => api.svcQuotes().then(x => { setData(x); setPick(p => p.filter(id => x.quotes.some(q => q.id === id))); })
        .catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load, tick]);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const cols: [string, string][] = [['prepare', data.steps.prepare], ['sent', data.steps.sent], ['expired', data.steps.expired]];
    return (
        <Box data-testid="svc-quotes">
            {data.can_write && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1.5 }}>
                <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>מסמנים הצעות כדי להחזיר את הקריאות לתור (ההצעה מתבטלת). כשהלקוח מאשר — הקריאה עוברת למעבדה לבד.</Typography>
                <BackSelected kind="quote" ids={pick} onDone={() => { setPick([]); load(); }} />
            </Box>}
            {!data.can_write && <Alert severity="info" sx={{ mb: 2 }}>צפייה בלבד — שלבי ההצעה, עריכה, ה-PDF ו«החזרה לתור» בהרשאה «הצעות מחיר» בעריכה.</Alert>}
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' } }}>
                {cols.map(([k, label]) => {
                    const qs = data.quotes.filter(q => q.step === k);
                    const sum = qs.reduce((a, q) => a + (q.amount || 0), 0);
                    return (
                        <Paper key={k} variant="outlined" sx={{ p: 1, borderRadius: 2, bgcolor: 'action.hover' }}>
                            <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }} title="שלב של הצעות המחיר: כמה הצעות וסכום לפני מע״מ">{label} · {qs.length}{sum ? ` · ₪${sum.toLocaleString('he-IL')}` : ''}</Typography>
                            {qs.map(q => {
                                const late = (q.step === 'prepare' && q.due_date && q.due_date < todayIso()) || (q.step === 'sent' && daysSince(q.sent_at) >= 3);
                                return (
                                    <Paper key={q.id} sx={{ p: 1, mb: 1, borderRadius: 2 }} data-testid="svc-quote-item">
                                        <Box sx={{ display: 'flex', alignItems: 'flex-start' }}>
                                            {data.can_write && <Checkbox size="small" sx={{ p: 0.25 }} title="סימון ל«החזרה לתור»" checked={pick.includes(q.id)} onChange={e => setPick(e.target.checked ? [...pick, q.id] : pick.filter(x => x !== q.id))} inputProps={{ 'aria-label': `בחירת ${q.ticket?.docno}` }} />}
                                            <Box sx={{ flex: 1, minWidth: 0 }}><TicketLine v={q} /></Box>
                                        </Box>
                                        <Typography variant="caption" display="block">{q.description}{q.amount != null ? ` · ₪${q.amount.toLocaleString('he-IL')}` : ''}</Typography>
                                        <Typography variant="caption" color={late ? 'error' : 'text.secondary'} display="block" title={q.step === 'prepare' ? 'מי מכין ועד מתי לשלוח; באדום — באיחור' : 'מתי נשלחה ומספר ההצעה ב-Priority; באדום — 3 ימים בלי תשובה'}>
                                            {q.step === 'prepare' ? `מכין: ${q.preparer || '—'}${q.due_date ? ` · עד ${d(q.due_date)}` : ''}` : `נשלחה ${d(q.sent_at)}${q.prio_number ? ` · ${q.prio_number}` : ''}`}{late ? ' · באיחור' : ''}
                                        </Typography>
                                        <FileList files={q.files || []} onChanged={load} />
                                        {q.step !== 'prepare' && <QuotePdf q={q} canWork={data.can_write} onDone={load} />}
                                        {data.can_write && <Box sx={{ display: 'flex', gap: 0.5 }}><EditButton onClick={() => setEdit(q)} /><MoveMenu from="quote" id={q.id} ticket={q.ticket} onDone={load} /></Box>}
                                        {data.can_write && <QuoteSteps q={q} steps={data.steps} onDone={load} />}
                                    </Paper>
                                );
                            })}
                        </Paper>
                    );
                })}
            </Box>
            <RouteEditDialog kind="quote" rec={edit} onClose={() => setEdit(null)} onSaved={load} />
        </Box>
    );
};

const ServiceCallsBoardsPage: React.FC = () => {
    const { user } = useAuth();
    const [params, setParams] = useSearchParams();
    // each board its own permission (owner 2026-11-23/24); «שיבוץ וניהול» sees them too (the server also lets the manager of the day)
    const lead = checkPermission(user, 'service_calls.assign', 'write');
    const may: Record<string, boolean> = {
        field: lead || checkPermission(user, 'service_calls.field', 'read'), my: true,
        lab: lead || checkPermission(user, 'service_calls.lab', 'read'), quotes: lead || checkPermission(user, 'service_calls.quotes', 'read'),
    };
    const asked = params.get('tab') || (may.field ? 'field' : 'my');
    const tab = may[asked] ? asked : 'my';
    const canField = may.field;
    const peek = params.get('t');
    const [tick, setTick] = useState(0);
    const go = (next: Record<string, string | null>) => {
        const p = new URLSearchParams(params);
        Object.entries(next).forEach(([k, v]) => (v ? p.set(k, v) : p.delete(k)));
        setParams(p);
    };
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-boards">
            <SvcModuleNav />
            <Tabs value={tab} onChange={(_, v) => go({ tab: v, t: null })} variant="scrollable" sx={{ mb: 2 }}>
                {canField && <Tab value="field" label={<Tooltip describeChild title="קריאות שמחכות ליציאה ללקוח, ותכנון יציאה ליום (בהרשאה «יציאות לשטח»)"><span>יציאות לשטח</span></Tooltip>} />}
                <Tab value="my" label={<Tooltip describeChild title="הביקורים שלך היום לפי הסדר — ניווט, «הגעתי», «יצאתי», «סיכום הביקור…»"><span>היציאה שלי</span></Tooltip>} />
                {may.lab && <Tab value="lab" label={<Tooltip describeChild title="המכשירים במעבדה — עמודה לכל שלב (בהרשאה «מעבדה»)"><span>מעבדה</span></Tooltip>} />}
                {may.quotes && <Tab value="quotes" label={<Tooltip describeChild title="הצעות המחיר — להכנה, נשלחה, פג תוקף (בהרשאה «הצעות מחיר»)"><span>הצעות מחיר</span></Tooltip>} />}
            </Tabs>
            <PeekCtx.Provider value={docno => go({ t: docno })}>
                {tab === 'field' && <FieldBoard tick={tick} />}
                {tab === 'my' && <MyDay tick={tick} />}
                {tab === 'lab' && <LabBoard tick={tick} />}
                {tab === 'quotes' && <QuotesBoard tick={tick} />}
            </PeekCtx.Provider>
            <PeekDrawer docno={peek} onClose={() => go({ t: null })} onChanged={() => setTick(x => x + 1)} />
        </Box>
    );
};

export default ServiceCallsBoardsPage;
