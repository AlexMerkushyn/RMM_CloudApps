/**
 * The side panel of the boards (owner 2026-11-24, «Service Calls Boards» handoff §12 «Side panel»): one record — a visit, a lab job or a
 * quote (`?r=<kind>:<id>`). Header: the kind, the number, VIP, close; the subject (the device for the lab), the company, «הגיעה מ:».
 * Body: a horizontal stepper of the route's steps, a red line when late, the actions of the current step, the fields, «מסמכים».
 * Footer: «פתיחת הקריאה» (the ticket's own side panel), «עריכה», «עוד» (העברה ל…) and «החזרה לתור». The same API and server checks.
 */
import React, { useState } from 'react';
import { Box, Button, IconButton, Tooltip, Typography } from '@mui/material';
import { Close as CloseIcon, OpenInNew as OpenIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcLab, SvcQuote, SvcTicketBrief, SvcVisit } from '../../types/serviceCalls';
import { BackButton, DeliveryNote, LabQuoteBox, LabSteps, MoveMenu, QuotePdf, QuoteSteps, RouteDetailsDialog, RouteEditDialog } from './SvcRoutes';
import { FileList } from './SvcFiles';
import { ReceiptButton } from './SvcReceipt';
import { TextLink } from './SvcDocLink';
import { Pill } from './SvcBoardUi';
import { BOARD, LAB_OPTIONAL, PATH_LABEL, type FieldData, type LabData, type MyData, type QuotesData, type RouteSel, daysSince, days, dm, todayIso } from './svcBoards';
import { SVC } from './svcStyle';

const KIND_LABEL: Record<RouteSel['kind'], string> = { visit: 'יציאה ללקוח', lab: 'מעבדה', quote: 'הצעת מחיר' };

/** the route's steps — done filled with ✓, the current one outlined and bold; the line between them never leaves the panel */
const Stepper: React.FC<{ steps: string[]; at: number }> = ({ steps, at }) => (
    <Box sx={{ display: 'flex', overflow: 'hidden', py: 0.5 }} data-testid="svc-route-stepper">
        {steps.map((l, i) => {
            const done = i < at, cur = i === at;
            return (
                <Box key={l} sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 0.75, position: 'relative' }}>
                    {i > 0 && <Box sx={{ position: 'absolute', top: 9, insetInlineStart: '-50%', width: '100%', height: 2, bgcolor: i <= at ? BOARD.current : '#CFD8DC' }} />}
                    <Box sx={{ position: 'relative', zIndex: 1, width: 20, height: 20, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, color: '#fff',
                        bgcolor: done ? BOARD.current : '#fff', border: done ? 0 : `2px solid ${cur ? BOARD.current : '#B0BEC5'}` }}>{done ? '✓' : ''}</Box>
                    <Typography noWrap sx={{ fontSize: 12, fontWeight: cur ? 600 : 400, color: cur ? BOARD.ink : BOARD.sub, maxWidth: '100%', px: 0.25 }}>{l}</Typography>
                </Box>
            );
        })}
    </Box>
);

const Fields: React.FC<{ rows: [string, React.ReactNode, boolean?][] }> = ({ rows }) => (
    <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px 16px' }} data-testid="svc-route-fields">
        {rows.filter(([, v]) => v !== null && v !== undefined && v !== '' && v !== false).map(([l, v, full]) => (
            <Box key={l} sx={{ minWidth: 0, gridColumn: full ? '1 / -1' : undefined }}>
                <Typography sx={{ fontSize: 12, color: SVC.hint }}>{l}</Typography>
                <Typography component="div" sx={{ fontSize: 13.5, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{v}</Typography>
            </Box>
        ))}
    </Box>
);

const Block: React.FC<{ title?: string; children: React.ReactNode; last?: boolean }> = ({ title, children, last }) => (
    <Box sx={{ px: 2, py: 1.75, borderBottom: last ? 0 : 1, borderColor: SVC.border, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        {title && <Typography sx={{ fontSize: 14, fontWeight: 600 }}>{title}</Typography>}
        {children}
    </Box>
);

export const RouteSidePanel: React.FC<{
    sel: RouteSel; field: FieldData | null; my: MyData | null; lab: LabData | null; quotes: QuotesData | null;
    pick: number[]; setPick: (p: number[]) => void; techName: string; onClose: () => void; onTicket: (docno: string) => void; reload: () => void;
}> = ({ sel, field, my, lab, quotes, pick, setPick, techName, onClose, onTicket, reload }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [edit, setEdit] = useState(false);
    const [notesOpen, setNotesOpen] = useState(false);
    const [details, setDetails] = useState(false);
    const today = todayIso();
    const v = sel.kind === 'visit' ? [...(field?.pool || []), ...(field?.planned || []), ...(my?.visits || [])].find(x => x.id === sel.id) as SvcVisit | undefined : undefined;
    const j = sel.kind === 'lab' ? lab?.jobs.find(x => x.id === sel.id) as SvcLab | undefined : undefined;
    const q = sel.kind === 'quote' ? quotes?.quotes.find(x => x.id === sel.id) as SvcQuote | undefined : undefined;
    const rec = v || j || q;
    const tk: SvcTicketBrief | undefined = rec?.ticket;
    const close = <Tooltip title="סגירה (Esc)"><IconButton aria-label="סגירה" onClick={onClose} sx={{ width: 32, height: 32 }}><CloseIcon sx={{ fontSize: 20 }} /></IconButton></Tooltip>;
    if (!rec) {
        return (
            <Box sx={{ p: 2, display: 'flex', alignItems: 'flex-start', gap: 1 }} data-testid="svc-route-panel">
                <Typography sx={{ flex: 1, fontSize: 14, color: BOARD.sub }}>הרשומה כבר לא בלוח הזה — הקריאה עברה למקום אחר.</Typography>{close}
            </Box>
        );
    }
    const fieldW = !!field?.can_write;
    let title = tk?.details || '—', steps: string[] = [], at = 0, alert = '', actions: React.ReactNode = null, rows: [string, React.ReactNode, boolean?][] = [], docs: React.ReactNode = null;
    let canEdit = false, canBack = false, from: 'onsite' | 'lab' | 'quote' = 'onsite';
    if (v) {
        const late = v.status === 'pool' && !!v.due_date && v.due_date < today;
        steps = ['ממתינה', 'מתוכננת', 'באתר', 'סוכם'];
        at = v.status === 'done' ? 3 : v.arrived_at ? 2 : v.status === 'planned' ? 1 : 0;
        if (late) alert = `עבר «עד תאריך» (${dm(v.due_date)}) — הלקוח מחכה`;
        const picked = pick.includes(v.id);
        const unplan = async () => {
            try { await api.svcVisit(v.id, 'unplan'); enqueueSnackbar('הביקור חזר לממתינות', { variant: 'success' }); reload(); }
            catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        };
        actions = <>
            {v.status === 'pool' && fieldW && <Button variant={picked ? 'outlined' : 'contained'} onClick={() => setPick(picked ? pick.filter(x => x !== v.id) : [...pick, v.id])} data-testid="svc-route-pick">{picked ? 'הסרה מהתכנון' : `הוספה לתכנון של ${techName}`}</Button>}
            {v.status === 'planned' && fieldW && <Button variant="outlined" color="inherit" onClick={unplan} data-testid="svc-unplan">ביטול תכנון</Button>}
        </>;
        rows = [['כתובת', v.address, true], ['מה לעשות', v.what, true], ['משך משוער', v.duration_min ? `${v.duration_min} דק׳` : null], ['הלקוח במקום', v.window],
            ['לקחת', v.bring], ['עד תאריך', v.due_date ? <Box component="span" sx={{ color: late ? SVC.bad : 'inherit' }}>{dm(v.due_date)}</Box> : null],
            ['טכנאי', v.technician], ['יוצא ב-', v.trip_date ? dm(v.trip_date) : null], ['סיכום', v.outcome_label ? `${v.outcome_label}${v.outcome_note ? ` — ${v.outcome_note}` : ''}` : v.outcome_note, true]];
        docs = <DeliveryNote v={v} onDone={reload} />;
        canEdit = !!v.can_edit; canBack = fieldW && v.status !== 'done'; from = 'onsite';
    } else if (j) {
        const n = daysSince(j.received_at);
        title = j.device ? [j.device.kind, j.device.model].filter(Boolean).join(' · ') || title : title;
        // the main way; an optional step («ממתין לחלקים / ספק», «מעבדה חיצונית») shows only while the device is in it
        const way = ['received', 'diagnosis', ...(LAB_OPTIONAL.includes(j.step) ? [j.step] : []), 'ready'];
        steps = way.map(k => lab?.steps[k] || k);
        at = Math.max(0, way.indexOf(j.step));
        if (n > 7) alert = `${days(n)} במעבדה — מעל שבוע`;
        actions = lab?.can_write ? <>
            <LabSteps j={j} steps={lab.steps} ticket={j.ticket} onDone={reload} />
            <Box><ReceiptButton jobId={j.id} /></Box>
        </> : <Box><ReceiptButton jobId={j.id} /></Box>;
        rows = [['מכשיר', title], ['מספר סידורי', j.device?.serial && <bdi dir="ltr">{j.device.serial}</bdi>], ['התקלה', j.complaint, true],
            ['במעבדה', <Box component="span" sx={{ color: n > 7 ? SVC.bad : 'inherit' }}>{days(n)}</Box>], ['קיבל', j.received_by],
            ['חלק', j.part && `${j.part}${j.part_eta ? ` · צפי ${dm(j.part_eta)}` : ''}`], ['מה התקבל איתו', j.received_items], ['איך הגיע', j.how_arrived], ['מצב חיצוני', j.condition]];
        docs = j.quote ? <LabQuoteBox j={j} canWork={!!lab?.can_write} onDone={reload} /> : null;
        canEdit = !!lab?.can_write; canBack = canEdit; from = 'lab';
    } else if (q) {
        const wait = daysSince(q.sent_at);
        title = q.description || title;
        steps = ['להכנה', 'נשלחה', q.step === 'expired' ? 'פג תוקף' : 'תשובת הלקוח'];
        at = q.step === 'prepare' ? 0 : q.step === 'sent' ? 1 : 2;
        if (q.step === 'sent' && wait >= 3) alert = `${days(wait)} בלי תשובה — כדאי להתקשר ללקוח`;
        if (q.step === 'prepare' && q.due_date && q.due_date < today) alert = `עבר «לשלוח עד» (${dm(q.due_date)})`;
        actions = quotes?.can_write ? <QuoteSteps q={q} steps={quotes.steps} onDone={reload} /> : null;
        rows = [['סכום לפני מע״מ', q.amount != null ? `₪${q.amount.toLocaleString('he-IL')}` : null], ['מספר ב-Priority', q.prio_number && <bdi dir="ltr">{q.prio_number}</bdi>],
            ['נשלחה', q.sent_at ? dm(q.sent_at) : null], ['ממתינה', q.step === 'sent' ? <Box component="span" sx={{ color: wait >= 3 ? SVC.bad : 'inherit' }}>{days(wait)}</Box> : null],
            ['מכין', q.preparer], ['לשלוח עד', q.due_date && q.step === 'prepare' ? dm(q.due_date) : null], ['בתוקף עד', q.valid_until ? dm(q.valid_until) : null]];
        docs = <>
            <FileList files={q.files || []} onChanged={reload} showKind />
            {q.step !== 'prepare' && <QuotePdf q={q} canWork={!!quotes?.can_write} onDone={reload} />}
        </>;
        canEdit = !!quotes?.can_write; canBack = canEdit; from = 'quote';
    }
    const came = (tk?.path || []).slice(0, -1).map(p => PATH_LABEL[p] || p);
    const hasDocs = (v && ((v.files || []).length > 0 || v.can_upload)) || (j && j.quote) || (q && ((q.files || []).length > 0 || q.step !== 'prepare'));
    return (
        <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', minHeight: 0 }} data-testid="svc-route-panel">
            <Box sx={{ px: 2, py: 1.5, borderBottom: 1, borderColor: SVC.border, flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 0.75 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Pill tone="navy">{KIND_LABEL[sel.kind]}</Pill>
                    {tk && <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}><bdi dir="ltr">{tk.docno}</bdi></Typography>}
                    {tk?.vip && <Pill tone="amber">★ VIP</Pill>}
                    {v?.delivery && <Pill tone="amber">החזרת מכשיר</Pill>}
                    <Box sx={{ flex: 1 }} />
                    {close}
                </Box>
                <Typography sx={{ fontSize: 18, fontWeight: 600, lineHeight: 1.35 }}>{title}</Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap', fontSize: 13 }}>
                    {tk?.company && <TextLink onClick={() => onTicket(tk.docno)} sx={{ fontSize: 13, fontWeight: 500 }}>{tk.company}</TextLink>}
                    {came.length > 0 && <><Typography component="span" sx={{ fontSize: 12, color: SVC.hint }}>הגיעה מ:</Typography>{came.map((c, i) => <Pill key={`${c}${i}`}>{c}</Pill>)}</>}
                </Box>
            </Box>
            <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
                <Block>
                    <Stepper steps={steps} at={at} />
                    {alert && <Box sx={{ px: 1.5, py: 1, borderRadius: '8px', bgcolor: '#FFF5F5', border: 1, borderColor: '#FFCDD2', color: '#C62828', fontSize: 13.5 }} data-testid="svc-route-alert">{alert}</Box>}
                    {actions && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>{actions}</Box>}
                </Block>
                <Block last={!hasDocs}><Fields rows={rows} /></Block>
                {(rec.notes || canEdit) && <Block title="הערות">
                    {rec.notes ? <Typography sx={{ fontSize: 13.5, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }} data-testid="svc-route-notes">{rec.notes}</Typography>
                        : <Typography sx={{ fontSize: 13, color: SVC.hint }}>אין הערות — אפשר להוסיף לפני היציאה / ההכנה או אחריה.</Typography>}
                    {canEdit && <Box><TextLink onClick={() => setNotesOpen(true)} testid="svc-route-notes-open" sx={{ fontSize: 13.5, fontWeight: 500 }}>{rec.notes ? 'עריכת ההערות' : 'הוספת הערה'}</TextLink></Box>}
                </Block>}
                {hasDocs && <Block title="מסמכים" last>{docs}</Block>}
            </Box>
            <Box sx={{ flexShrink: 0, borderTop: 1, borderColor: SVC.border, px: 2, py: 1, display: 'flex', alignItems: 'center', gap: 1.5 }}>
                {tk && <TextLink onClick={() => onTicket(tk.docno)} testid="svc-route-open-ticket" sx={{ fontSize: 13.5, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 0.5 }}><OpenIcon sx={{ fontSize: 16 }} />פתיחת הקריאה</TextLink>}
                {tk && <TextLink onClick={() => setDetails(true)} testid="svc-route-details-open" sx={{ fontSize: 13.5, color: BOARD.sub }}>פרטים…</TextLink>}
                {canEdit && <TextLink onClick={() => setEdit(true)} testid="svc-route-edit-open" sx={{ fontSize: 13.5, color: BOARD.sub }}>עריכה</TextLink>}
                <Box sx={{ flex: 1 }} />
                <MoveMenu from={from} id={rec.id} ticket={tk} onDone={reload} canMove={canBack} />
                {canBack && <BackButton kind={from} id={rec.id} onDone={() => { reload(); onClose(); }} />}
            </Box>
            <RouteEditDialog kind={from} rec={edit ? rec : null} docno={tk?.docno} onClose={() => setEdit(false)} onSaved={reload} />
            <RouteEditDialog kind={from} rec={notesOpen ? rec : null} docno={tk?.docno} notesOnly onClose={() => setNotesOpen(false)} onSaved={reload} />
            <RouteDetailsDialog docno={details && tk ? tk.docno : null} onClose={() => setDetails(false)} onChanged={reload} />
        </Box>
    );
};
