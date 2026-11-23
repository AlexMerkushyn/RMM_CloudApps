/**
 * «קריאות שירות» — the boards of the special routes (CONCEPT.md §6, stage 2a): «יציאות לשטח» (the pool and planning a trip),
 * «היציאה שלי» (the technician's day, phone-friendly), «מעבדה» and «הצעות מחיר». Backend: routers/service_calls.py.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Link, MenuItem, Paper, Tab, Tabs, TextField, Typography, Tooltip } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { ReceiptButton } from '../components/ServiceCalls/SvcReceipt';
import type { SvcLab, SvcQuote, SvcVisit } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { LabSteps, QuoteSteps } from '../components/ServiceCalls/SvcRoutes';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';

const d = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const daysSince = (v?: string | null) => (v ? Math.floor((Date.now() - new Date(v).getTime()) / 86400000) : 0);

const TicketLine: React.FC<{ v: { ticket?: { docno: string; company: string | null; details: string | null; vip: boolean } } }> = ({ v }) => (
    v.ticket ? (
        <Typography variant="body2" fontWeight={600}>
            {v.ticket.vip && <Tooltip title="קריאת VIP"><StarIcon fontSize="inherit" color="warning" sx={{ verticalAlign: 'middle', mr: 0.5 }} /></Tooltip>}
            <Link component={RouterLink} to={`/service-calls?t=${v.ticket.docno}`} title="פתיחת הקריאה בתור"><bdi dir="ltr">{v.ticket.docno}</bdi></Link> · {v.ticket.company || '—'} · {v.ticket.details || ''}
        </Typography>
    ) : null
);

const FieldBoard: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ day: string; can_plan_others: boolean; pool: SvcVisit[]; planned: SvcVisit[] } | null>(null);
    const [day, setDay] = useState('');           // '' = the server's today (Israel), not the browser's
    const [pick, setPick] = useState<number[]>([]);
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [tech, setTech] = useState('');
    const [q, setQ] = useState('');
    const load = useCallback(() => api.svcField(day || undefined).then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [day, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { api.svcPeople().then(setPeople).catch(() => undefined); }, []);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const pool = data.pool.filter(v => !q || `${v.address} ${v.ticket?.company} ${v.what}`.includes(q));
    const minutes = pool.filter(v => pick.includes(v.id)).reduce((a, v) => a + (v.duration_min || 0), 0);
    const target = tech || user?.id || '';
    return (
        <Box data-testid="svc-field">
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, mb: 2, display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <Typography fontWeight={700} sx={{ flex: 1 }} title="בוחרים תאריך (ומי יוצא), מסמנים ביקורים מהרשימה — הסדר שבו מסמנים הוא סדר הביקורים — ולוחצים «תכנון»">תכנון יציאה</Typography>
                <TextField size="small" type="date" label="תאריך" value={day || data.day} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />
                {data.can_plan_others && <TextField select size="small" label="מי יוצא" value={target} onChange={e => setTech(e.target.value)} sx={{ minWidth: 160 }}>
                    {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                </TextField>}
                <Tooltip describeChild title="כמה ביקורים סומנו, וכמה זמן הם אמורים לקחת לפי «משך משוער»"><Chip label={`נבחרו ${pick.length}${minutes ? ` · ~${Math.round(minutes / 6) / 10} שעות` : ''}`} /></Tooltip>
                <Tooltip describeChild title="תכנון — הביקורים המסומנים נקבעים ליום שנבחר לפי הסדר, והקריאות עוברות לטכנאי שיוצא (ב-Priority — הטכנאי שלו, כשהכתיבה פעילה)">
                <span><Button variant="contained" size="small" disabled={!pick.length} data-testid="svc-plan" onClick={async () => {
                    try { const r = await api.svcPlan({ day: day || data.day, user_id: target, visit_ids: pick }); enqueueSnackbar(`תוכננו ${r.planned} ביקורים`, { variant: 'success' }); setPick([]); load(); }
                    catch (e) { enqueueSnackbar(apiErrorText(e, 'התכנון נכשל'), { variant: 'error' }); }
                }}>תכנון</Button></span>
                </Tooltip>
            </Paper>
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>הסדר שבו מסמנים הוא סדר הביקורים. קריאות VIP — ראשונות.</Typography>
            <TextField size="small" placeholder="חיפוש: כתובת, עיר, לקוח" value={q} onChange={e => setQ(e.target.value)} sx={{ mb: 1.5, width: { xs: '100%', md: 360 } }} />
            <Typography variant="subtitle1" fontWeight={700} title="קריאות שצריך להגיע בהן ללקוח ועוד לא תוכננו — VIP ראשונות, אחר כך לפי «עד תאריך»">ממתינות להגעה ({data.pool.length})</Typography>
            {pool.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>אין.</Typography>}
            {pool.map(v => (
                <Paper key={v.id} variant="outlined" sx={{ p: 1.25, mb: 1, borderRadius: 2, display: 'flex', gap: 1, alignItems: 'flex-start' }} data-testid="svc-pool-item">
                    <Checkbox title="סימון לתכנון — הסדר שבו מסמנים הוא סדר הביקורים" checked={pick.includes(v.id)} onChange={e => setPick(e.target.checked ? [...pick, v.id] : pick.filter(x => x !== v.id))} inputProps={{ 'aria-label': `בחירת ${v.ticket?.docno}` }} />
                    <Box sx={{ flex: 1 }}>
                        <TicketLine v={v} />
                        <Typography variant="body2">{v.address} · {v.what}</Typography>
                        <Typography variant="caption" color="text.secondary" title="משך משוער, מתי הלקוח במקום, עד תאריך, מה לקחת והערה">
                            {v.duration_min ? `${v.duration_min} דק׳ · ` : ''}{v.window ? `${v.window} · ` : ''}{v.due_date ? `עד ${d(v.due_date)} · ` : ''}{v.bring ? `לקחת: ${v.bring} · ` : ''}{v.outcome_note || ''}
                        </Typography>
                    </Box>
                    {pick.includes(v.id) && <Tooltip describeChild title="המקום של הביקור בסדר היציאה"><Chip size="small" color="primary" label={pick.indexOf(v.id) + 1} /></Tooltip>}
                </Paper>
            ))}
            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2 }} title="הביקורים שכבר תוכננו לתאריך שנבחר: מי יוצא, הסדר והכתובת">מתוכננות ל-{d(data.day)}</Typography>
            {data.planned.length === 0 && <Typography variant="body2" color="text.secondary">אין.</Typography>}
            {data.planned.map(v => (
                <Box key={v.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                    <Typography variant="body2">{v.technician} · {v.order_no}. {v.address} {v.outcome_label ? `— ${v.outcome_label}` : ''}</Typography>
                    <TicketLine v={v} />
                </Box>
            ))}
        </Box>
    );
};

const MyDay: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ day: string; visits: SvcVisit[]; outcomes: Record<string, string> } | null>(null);
    const [form, setForm] = useState<{ id: number; outcome: string; note: string } | null>(null);
    const load = useCallback(() => api.svcMyField().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const act = async (fn: () => Promise<unknown>) => { try { await fn(); load(); window.dispatchEvent(new Event('svc-timer')); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    return (
        <Box data-testid="svc-my-day">
            {data.visits.length === 0 && <Alert severity="info">אין לך יציאות מתוכננות להיום.</Alert>}
            {data.visits.map(v => (
                <Paper key={v.id} variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700}>{v.order_no}. {v.ticket?.company}</Typography>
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
                            <Tooltip describeChild title="סיכום הביקור… — «נפתר במקום» (הקריאה נסגרת), הגעה נוספת, מעבדה, הצעת מחיר או «לא בוצע»"><Button size="small" onClick={() => setForm({ id: v.id, outcome: 'solved', note: '' })}>סיכום הביקור…</Button></Tooltip>
                        </Box>
                    )}
                    {form?.id === v.id && (
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                            <TextField select size="small" label="סיכום" value={form.outcome} onChange={e => setForm({ ...form, outcome: e.target.value })} sx={{ minWidth: 170 }}>
                                {Object.entries(data.outcomes).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                            </TextField>
                            <TextField size="small" label="הערה" value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} sx={{ flex: 1, minWidth: 160 }} />
                            <Tooltip describeChild title="שמירת סיכום הביקור — לפי הסיכום הקריאה נסגרת, חוזרת לרשימת היציאות או עוברת למעבדה / להצעת מחיר"><Button size="small" variant="contained" onClick={() => act(async () => { await api.svcVisitOutcome(form.id, form.outcome, form.note); setForm(null); })}>שמירה</Button></Tooltip>
                        </Box>
                    )}
                </Paper>
            ))}
        </Box>
    );
};

const LabBoard: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ steps: Record<string, string>; jobs: SvcLab[] } | null>(null);
    const load = useCallback(() => api.svcLabBoard().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const cols = Object.entries(data.steps).filter(([k]) => k !== 'returned');
    return (
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: `repeat(${cols.length}, minmax(0, 1fr))` } }} data-testid="svc-lab">
            {cols.map(([k, label]) => {
                const jobs = data.jobs.filter(j => j.step === k);
                return (
                    <Paper key={k} variant="outlined" sx={{ p: 1, borderRadius: 2, bgcolor: 'action.hover' }}>
                        <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }} title="שלב במעבדה, וכמה מכשירים בו">{label} · {jobs.length}</Typography>
                        {jobs.map(j => (
                            <Paper key={j.id} sx={{ p: 1, mb: 1, borderRadius: 2 }}>
                                <TicketLine v={j} />
                                <Typography variant="caption" display="block" title="המכשיר: סוג, דגם, מספר סידורי">{j.device ? [j.device.kind, j.device.model, j.device.serial].filter(Boolean).join(' · ') : '—'}</Typography>
                                <Typography variant="caption" color={daysSince(j.received_at) > 7 ? 'error' : 'text.secondary'} display="block" title="כמה ימים המכשיר במעבדה (אדום אחרי שבוע), והחלק שממתינים לו">
                                    {daysSince(j.received_at)} ימים במעבדה{j.part ? ` · חלק: ${j.part}${j.part_eta ? ` (צפי ${d(j.part_eta)})` : ''}` : ''}
                                </Typography>
                                <ReceiptButton jobId={j.id} />
                                <LabSteps j={j} steps={data.steps} onDone={load} />
                            </Paper>
                        ))}
                    </Paper>
                );
            })}
        </Box>
    );
};

const QuotesBoard: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ steps: Record<string, string>; quotes: SvcQuote[] } | null>(null);
    const load = useCallback(() => api.svcQuotes().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const cols: [string, string][] = [['prepare', data.steps.prepare], ['sent', data.steps.sent], ['expired', data.steps.expired]];
    return (
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' } }} data-testid="svc-quotes">
            {cols.map(([k, label]) => {
                const qs = data.quotes.filter(q => q.step === k);
                const sum = qs.reduce((a, q) => a + (q.amount || 0), 0);
                return (
                    <Paper key={k} variant="outlined" sx={{ p: 1, borderRadius: 2, bgcolor: 'action.hover' }}>
                        <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 1 }} title="שלב של הצעות המחיר: כמה הצעות וסכום לפני מע״מ">{label} · {qs.length}{sum ? ` · ₪${sum.toLocaleString('he-IL')}` : ''}</Typography>
                        {qs.map(q => {
                            const late = (q.step === 'prepare' && q.due_date && q.due_date < todayIso()) || (q.step === 'sent' && daysSince(q.sent_at) >= 3);
                            return (
                                <Paper key={q.id} sx={{ p: 1, mb: 1, borderRadius: 2 }}>
                                    <TicketLine v={q} />
                                    <Typography variant="caption" display="block">{q.description}{q.amount != null ? ` · ₪${q.amount.toLocaleString('he-IL')}` : ''}</Typography>
                                    <Typography variant="caption" color={late ? 'error' : 'text.secondary'} display="block" title={q.step === 'prepare' ? 'מי מכין ועד מתי לשלוח; באדום — באיחור' : 'מתי נשלחה ומספר ההצעה ב-Priority; באדום — 3 ימים בלי תשובה'}>
                                        {q.step === 'prepare' ? `מכין: ${q.preparer || '—'}${q.due_date ? ` · עד ${d(q.due_date)}` : ''}` : `נשלחה ${d(q.sent_at)}${q.prio_number ? ` · ${q.prio_number}` : ''}`}{late ? ' · באיחור' : ''}
                                    </Typography>
                                    <QuoteSteps q={q} steps={data.steps} onDone={load} />
                                </Paper>
                            );
                        })}
                    </Paper>
                );
            })}
        </Box>
    );
};

const ServiceCallsBoardsPage: React.FC = () => {
    const [params, setParams] = useSearchParams();
    const tab = params.get('tab') || 'field';
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-boards">
            <SvcModuleNav />
            <Tabs value={tab} onChange={(_, v) => setParams({ tab: v })} variant="scrollable" sx={{ mb: 2 }}>
                <Tab value="field" label={<Tooltip describeChild title="קריאות שמחכות ליציאה ללקוח, ותכנון יציאה ליום"><span>יציאות לשטח</span></Tooltip>} />
                <Tab value="my" label={<Tooltip describeChild title="הביקורים שלך היום לפי הסדר — ניווט, «הגעתי», «יצאתי», «סיכום הביקור…»"><span>היציאה שלי</span></Tooltip>} />
                <Tab value="lab" label={<Tooltip describeChild title="המכשירים במעבדה — עמודה לכל שלב"><span>מעבדה</span></Tooltip>} />
                <Tab value="quotes" label={<Tooltip describeChild title="הצעות המחיר — להכנה, נשלחה, פג תוקף"><span>הצעות מחיר</span></Tooltip>} />
            </Tabs>
            {tab === 'field' && <FieldBoard />}
            {tab === 'my' && <MyDay />}
            {tab === 'lab' && <LabBoard />}
            {tab === 'quotes' && <QuotesBoard />}
        </Box>
    );
};

export default ServiceCallsBoardsPage;
