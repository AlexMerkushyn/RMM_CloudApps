/**
 * «קריאות שירות» — the special routes in the ticket card (CONCEPT.md §6, stage 2a): entering «הגעה ללקוח» / «הצעת מחיר» /
 * «מעבדה» with their forms, and the current visit / quote / lab job with their next steps. The boards are pages/ServiceCallsBoardsPage.
 * Nothing of this is written to Priority by default (owner: the lab changes nothing there).
 */
import React, { useState } from 'react';
import { Box, Button, Chip, MenuItem, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { FileList, UploadButton } from './SvcFiles';
import { QUOTE_OK_ACCEPT } from './svcFileTypes';
import { api } from '../../api/client';
import { ReceiptButton } from './SvcReceipt';
import type { SvcLab, SvcQuote, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';

const d = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
const ROUTES_FROM = ['assigned', 'in_progress', 'waiting', 'onsite', 'quote', 'lab'];

const Row: React.FC<{ label: string; value?: React.ReactNode; hint?: string }> = ({ label, value, hint }) => (value ? (
    <Typography variant="body2" title={hint}><Box component="span" sx={{ color: 'text.secondary' }}>{label}: </Box>{value}</Typography>
) : null);
/** what the next step of a quote / a lab job does (the step keys of the API) */
const STEP_HINT: Record<string, string> = {
    sent: 'ההצעה נשלחה ללקוח מ-Priority — רושמים את מספר ההצעה ב-Priority ועד מתי היא בתוקף',
    approved: 'הלקוח אישר — רושמים מי ענה ואיך; הקריאה חוזרת למי שהיא אצלו',
    declined: 'הלקוח דחה — רושמים מי ענה, איך ולמה; הקריאה חוזרת למי שהיא אצלו',
    expired: 'ההצעה פגה — אפשר לשלוח אותה שוב',
    diagnosis: 'המכשיר באבחון',
    waiting_parts: 'ממתינים לחלק — רושמים איזה חלק וצפי הגעה; ביום הצפי מגיעה תזכורת בפעמון',
    repair: 'המכשיר בתיקון',
    ready: 'המכשיר מוכן להחזרה ללקוח',
    returned: 'המכשיר הוחזר ללקוח — רושמים למי ואיך; רק אחרי זה אפשר לסגור את הקריאה',
};

export const RouteButtons: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [form, setForm] = useState<'' | 'onsite' | 'quote' | 'lab'>('');
    const [f, setF] = useState<Record<string, string>>({});
    const [busy, setBusy] = useState(false);
    if (!t.mine || !t.prio_active || !ROUTES_FROM.includes(t.state)) return null;
    const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
    const open = (k: 'onsite' | 'quote' | 'lab') => { setForm(form === k ? '' : k); setF(k === 'onsite' ? { address: t.default_address || '' } : k === 'lab' ? { complaint: t.details || '' } : {}); };
    const save = async () => {
        setBusy(true);
        const body: Record<string, unknown> = { version: t.version };
        for (const [k, v] of Object.entries(f)) if (v !== '') body[k] = k === 'duration_min' ? Number(v) : v;
        try {
            const fn = form === 'onsite' ? api.svcToOnsite : form === 'quote' ? api.svcToQuote : api.svcToLab;
            onCard(await fn(t.docno, body)); setForm('');
            enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Box sx={{ mb: 1.5 }} data-testid="svc-routes">
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                {t.state !== 'onsite' && <Tooltip describeChild title="נדרשת הגעה… — כשאי אפשר לפתור מרחוק: הקריאה עוברת ל«הגעה ללקוח» ומחכה ברשימת היציאות; ב-Priority לא משתנה דבר">
                    <Button size="small" variant={form === 'onsite' ? 'contained' : 'outlined'} onClick={() => open('onsite')} data-testid="svc-to-onsite">נדרשת הגעה…</Button>
                </Tooltip>}
                {t.state !== 'quote' && <Tooltip describeChild title="הצעת מחיר… — הקריאה עוברת ל«הצעת מחיר» ונכנסת ללוח ההצעות; ההצעה עצמה מוכנה ב-Priority, כאן עוקבים אחרי השלבים">
                    <Button size="small" variant={form === 'quote' ? 'contained' : 'outlined'} onClick={() => open('quote')} data-testid="svc-to-quote">הצעת מחיר…</Button>
                </Tooltip>}
                {t.state !== 'lab' && <Tooltip describeChild title="קבלה למעבדה… — רושמים את המכשיר שהתקבל; הקריאה עוברת ל«מעבדה» והמכשיר נשמר ב«ציוד לקוח»; ב-Priority לא משתנה דבר">
                    <Button size="small" variant={form === 'lab' ? 'contained' : 'outlined'} onClick={() => open('lab')} data-testid="svc-to-lab">קבלה למעבדה…</Button>
                </Tooltip>}
            </Box>
            {form && (
                <Paper variant="outlined" sx={{ p: 1.5, mt: 1, borderRadius: 2, display: 'grid', gap: 1, gridTemplateColumns: '1fr 1fr' }}>
                    {form === 'onsite' && <>
                        <TextField size="small" label="כתובת" value={f.address || ''} onChange={set('address')} sx={{ gridColumn: '1 / -1' }} />
                        <TextField size="small" label="מה לעשות במקום" value={f.what || ''} onChange={set('what')} sx={{ gridColumn: '1 / -1' }} multiline inputProps={{ 'data-testid': 'svc-onsite-what' }} />
                        <TextField size="small" label="מה לקחת" value={f.bring || ''} onChange={set('bring')} />
                        <TextField size="small" label="משך משוער (דקות)" type="number" value={f.duration_min || ''} onChange={set('duration_min')} />
                        <TextField size="small" label="מתי הלקוח במקום" value={f.window || ''} onChange={set('window')} />
                        <TextField size="small" label="עד תאריך" type="date" value={f.due_date || ''} onChange={set('due_date')} InputLabelProps={{ shrink: true }} />
                    </>}
                    {form === 'quote' && <>
                        <TextField size="small" label="מה מציעים" value={f.description || ''} onChange={set('description')} sx={{ gridColumn: '1 / -1' }} multiline inputProps={{ 'data-testid': 'svc-quote-desc' }} />
                        <TextField size="small" label="סכום לפני מע״מ (לדוחות)" value={f.amount || ''} onChange={set('amount')} inputProps={{ dir: 'ltr' }} />
                        <TextField size="small" label="לשלוח עד" type="date" value={f.due_date || ''} onChange={set('due_date')} InputLabelProps={{ shrink: true }} />
                        <Typography variant="caption" color="text.secondary" sx={{ gridColumn: '1 / -1' }}>ההצעה עצמה מוכנה ב-Priority ונשלחת ללקוח כ-PDF, כמו היום. כאן עוקבים אחרי השלבים.</Typography>
                    </>}
                    {form === 'lab' && <>
                        <TextField size="small" label="סוג המכשיר" value={f.kind || ''} onChange={set('kind')} placeholder="מחשב נייד" inputProps={{ 'data-testid': 'svc-lab-kind' }} />
                        <TextField size="small" label="יצרן / דגם" value={f.model || ''} onChange={set('model')} />
                        <TextField size="small" label="מספר סידורי" value={f.serial || ''} onChange={set('serial')} inputProps={{ dir: 'ltr' }} />
                        <TextField size="small" label="שם המחשב" value={f.name || ''} onChange={set('name')} inputProps={{ dir: 'ltr' }} />
                        <TextField size="small" label="מה התקבל איתו" value={f.received_items || ''} onChange={set('received_items')} placeholder="מטען, תיק" />
                        <TextField size="small" label="איך הגיע" value={f.how_arrived || ''} onChange={set('how_arrived')} placeholder="הלקוח הביא" />
                        <TextField size="small" label="מצב חיצוני" value={f.condition || ''} onChange={set('condition')} sx={{ gridColumn: '1 / -1' }} />
                        <TextField size="small" label="התקלה" value={f.complaint || ''} onChange={set('complaint')} sx={{ gridColumn: '1 / -1' }} />
                        <Typography variant="caption" color="text.secondary" sx={{ gridColumn: '1 / -1' }}>סיסמת המכשיר לא נשמרת בפורטל. ב-Priority לא משתנה דבר.</Typography>
                    </>}
                    <Box sx={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end', gap: 1 }}>
                        <Button size="small" onClick={() => setForm('')}>ביטול</Button>
                        <Tooltip describeChild title={form === 'onsite' ? 'הקריאה עוברת ל«הגעה ללקוח» ונכנסת לרשימת היציאות' : form === 'quote' ? 'הקריאה עוברת ל«הצעת מחיר» ונכנסת ללוח ההצעות' : 'הקריאה עוברת ל«מעבדה» והמכשיר נכנס ללוח המעבדה'}>
                            <span><Button size="small" variant="contained" disabled={busy} onClick={save} data-testid="svc-route-save">שמירה</Button></span>
                        </Tooltip>
                    </Box>
                </Paper>
            )}
        </Box>
    );
};

export const QuoteSteps: React.FC<{ q: SvcQuote; steps: Record<string, string>; onDone: () => void }> = ({ q, steps, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState('');
    const [f, setF] = useState<Record<string, string>>({});
    const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
    if (!q.next.length) return null;
    return (
        <Box sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                {q.next.map(s => <Tooltip describeChild key={s} title={STEP_HINT[s] || ''}><Button size="small" variant={step === s ? 'contained' : 'outlined'} onClick={() => { setStep(step === s ? '' : s); setF({}); }}>{steps[s]}</Button></Tooltip>)}
            </Box>
            {step && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                    {step === 'sent' && <>
                        <TextField size="small" label="מספר ההצעה ב-Priority" value={f.prio_number || ''} onChange={set('prio_number')} inputProps={{ dir: 'ltr' }} />
                        <TextField size="small" label="בתוקף עד" type="date" value={f.valid_until || ''} onChange={set('valid_until')} InputLabelProps={{ shrink: true }} />
                    </>}
                    {(step === 'approved' || step === 'declined') && <>
                        <TextField size="small" label="מי ענה" value={f.answer_by || ''} onChange={set('answer_by')} />
                        <TextField size="small" label="איך" value={f.answer_how || ''} onChange={set('answer_how')} placeholder="מייל / טלפון / חתימה" />
                    </>}
                    {step === 'declined' && <TextField size="small" label="למה נדחתה" value={f.decline_reason || ''} onChange={set('decline_reason')} />}
                    <Button size="small" variant="contained" onClick={async () => {
                        try { await api.svcQuoteStep(q.id, { step, ...f }); setStep(''); onDone(); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
                    }}>שמירה</Button>
                </Box>
            )}
        </Box>
    );
};

const LAB_NEXT: Record<string, string[]> = {
    received: ['diagnosis', 'waiting_parts', 'repair', 'ready'], diagnosis: ['waiting_parts', 'repair', 'ready'], waiting_parts: ['repair', 'ready'],
    repair: ['waiting_parts', 'ready'], ready: ['returned'],
};

export const LabSteps: React.FC<{ j: SvcLab; steps: Record<string, string>; onDone: () => void }> = ({ j, steps, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState('');
    const [f, setF] = useState<Record<string, string>>({});
    const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
    const next = LAB_NEXT[j.step] || [];
    if (!next.length) return null;
    const go = async (s: string, data: Record<string, string> = {}) => {
        try { await api.svcLabStep(j.id, { step: s, ...data }); setStep(''); onDone(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Box sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                {next.map(s => <Tooltip describeChild key={s} title={STEP_HINT[s] || ''}><Button size="small" variant="outlined" onClick={() => (s === 'waiting_parts' || s === 'returned' ? setStep(s) : go(s))}>{steps[s]}</Button></Tooltip>)}
            </Box>
            {step && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                    {step === 'waiting_parts' && <>
                        <TextField size="small" label="איזה חלק" value={f.part || ''} onChange={set('part')} />
                        <TextField size="small" label="צפי הגעה" type="date" value={f.part_eta || ''} onChange={set('part_eta')} InputLabelProps={{ shrink: true }} />
                    </>}
                    {step === 'returned' && <>
                        <TextField size="small" label="למי הוחזר" value={f.returned_to || ''} onChange={set('returned_to')} />
                        <TextField select size="small" label="איך" value={f.return_how || ''} onChange={set('return_how')} sx={{ minWidth: 120 }}>
                            {['איסוף ע״י הלקוח', 'משלוח', 'בביקור'].map(x => <MenuItem key={x} value={x}>{x}</MenuItem>)}
                        </TextField>
                    </>}
                    <Button size="small" variant="contained" onClick={() => go(step, f)}>שמירה</Button>
                </Box>
            )}
        </Box>
    );
};

/** The current route records in the card */
export const RoutePanels: React.FC<{ t: SvcTicketCard; reload: () => void }> = ({ t, reload }) => {
    const v = t.visit, q = t.quote, j = t.lab;
    if (!v && !q && !j) return null;
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mb: 1.5 }} data-testid="svc-route-panels">
            {v && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                <Typography variant="subtitle2" fontWeight={700}>הגעה ללקוח <Tooltip describeChild title="מה קורה עם היציאה ללקוח — ממתינה ברשימת היציאות, מתוכננת לתאריך, או מה היה בביקור"><Chip size="small" label={v.status === 'pool' ? 'ממתינה ליציאה' : v.status === 'planned' ? `מתוכננת ${d(v.trip_date)}` : v.outcome_label || 'בוצעה'} /></Tooltip></Typography>
                <Row label="כתובת" value={v.address} /><Row label="מה לעשות" value={v.what} /><Row label="מה לקחת" value={v.bring} />
                <Row label="טכנאי" value={v.technician} hint="מי יוצא ללקוח" /><Row label="סיכום" value={v.outcome_note} hint="סיכום הביקור" />
            </Paper>}
            {q && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                <Typography variant="subtitle2" fontWeight={700}>הצעת מחיר <Tooltip describeChild title="השלב של הצעת המחיר"><Chip size="small" label={q.step_label} /></Tooltip></Typography>
                <Row label="מה מציעים" value={q.description} /><Row label="סכום" value={q.amount != null ? `₪${q.amount.toLocaleString('he-IL')}` : null} hint="סכום לפני מע״מ — לדוחות" />
                <Row label="מספר ב-Priority" value={q.prio_number} hint="מספר הצעת המחיר ב-Priority" /><Row label="בתוקף עד" value={q.valid_until && d(q.valid_until)} />
                <Row label="תשובה" value={q.answer_by && `${q.answer_by}${q.answer_how ? ` (${q.answer_how})` : ''}`} /><Row label="סיבת דחייה" value={q.decline_reason} />
                <FileList files={q.files || []} onChanged={reload} showKind />
                {t.can_work && q.step !== 'prepare' && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', my: 0.5 }}>
                    <Tooltip describeChild title="PDF ההצעה — מצרפים את ה-PDF שנשלח ללקוח; נשמר בפורטל בלבד"><span><UploadButton label="PDF ההצעה" accept=".pdf" testId="svc-quote-pdf" upload={async f => { await api.svcQuoteFileUpload(q.id, 'quote', f); reload(); }} /></span></Tooltip>
                    {q.step === 'approved' && <Tooltip describeChild title="אישור הלקוח — המייל, הצילום או המסמך החתום; נשמר בפורטל בלבד"><span><UploadButton label="אישור הלקוח" accept={QUOTE_OK_ACCEPT} upload={async f => { await api.svcQuoteFileUpload(q.id, 'quote_ok', f); reload(); }} /></span></Tooltip>}
                </Box>}
                {t.can_work && <QuoteSteps q={q} steps={t.quote_steps} onDone={reload} />}
            </Paper>}
            {j && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                <Typography variant="subtitle2" fontWeight={700}>מעבדה <Tooltip describeChild title="השלב של המכשיר במעבדה"><Chip size="small" label={j.step_label} /></Tooltip></Typography>
                <Row label="מכשיר" value={j.device && [j.device.kind, j.device.model, j.device.serial].filter(Boolean).join(' · ')} />
                <Row label="התקבל" value={`${d(j.received_at)}${j.received_items ? ` · ${j.received_items}` : ''}`} />
                <Row label="חלק" value={j.part && `${j.part}${j.part_eta ? ` · צפי ${d(j.part_eta)}` : ''}`} />
                <Row label="הוחזר" value={j.returned_at && `${d(j.returned_at)} · ${j.returned_to || ''}`} />
                <ReceiptButton jobId={j.id} />
                {t.can_work && <LabSteps j={j} steps={t.lab_steps} onDone={reload} />}
            </Paper>}
        </Box>
    );
};
