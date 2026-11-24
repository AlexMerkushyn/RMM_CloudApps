/**
 * «קריאות שירות» — the special routes in the ticket card (CONCEPT.md §6, stage 2a): entering «הגעה ללקוח» / «הצעת מחיר» /
 * «מעבדה» with their forms, and the current visit / quote / lab job with their next steps. The boards are pages/ServiceCallsBoardsPage.
 * Nothing of this is written to Priority by default (owner: the lab changes nothing there).
 * Owner 2026-11-23: the routes need no owner (`t.can_route`) and a ticket moves between them freely; the required fields are marked
 * (`*`) and checked before sending, the server's refusals are Hebrew; what was typed is editable (`RouteEditDialog`); «החזרה לתור»;
 * the way a ticket went (`PathLine`); an approved quote goes to the lab with its PDF (read from Priority or attached by hand).
 * Owner 2026-11-24: from every stage to every stage (`MoveMenu` / `MoveDialog` on the boards, a lab job to any step, a quote back to
 * «להכנה»); «החזרה ללקוח…» from the lab goes to «יציאות לשטח» — a technician takes the device back and closes the ticket there.
 */
import React, { useState } from 'react';
import { Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Menu, MenuItem, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { Build as LabIcon, DirectionsCar as CarIcon, RequestQuote as QuoteIcon } from '@mui/icons-material';
import { V3 } from './svcStyle';
import { FileList, UploadButton } from './SvcFiles';
import { QUOTE_OK_ACCEPT } from './svcFileTypes';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { ReceiptButton } from './SvcReceipt';
import type { SvcFile, SvcLab, SvcQuote, SvcTicketBrief, SvcTicketCard, SvcVisit } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';

const d = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
import type { RouteKind } from './svcTicketUtil';
export type { RouteKind };

/** one field of a route form; `required` — marked with * and checked before sending (owner 2026-11-23) */
export interface RouteField { k: string; label: string; required?: boolean; full?: boolean; multiline?: boolean; type?: 'number' | 'date'; ltr?: boolean; placeholder?: string; hint?: string }
const ROUTE_FIELDS: Record<RouteKind, RouteField[]> = {
    onsite: [
        { k: 'address', label: 'כתובת', required: true, full: true, hint: 'לאן נוסעים — נלקחת מ«דף הבית» של הלקוח, אפשר לשנות' },
        { k: 'what', label: 'מה לעשות במקום', required: true, full: true, multiline: true, hint: 'מה הטכנאי צריך לעשות אצל הלקוח' },
        { k: 'bring', label: 'מה לקחת', hint: 'ציוד או חלקים שצריך לקחת' },
        { k: 'duration_min', label: 'משך משוער (דקות)', type: 'number', hint: 'כמה זמן הביקור אמור לקחת — לתכנון היום' },
        { k: 'window', label: 'מתי הלקוח במקום', hint: 'למשל: א׳–ה׳ 9:00–13:00' },
        { k: 'due_date', label: 'עד תאריך', type: 'date', hint: 'עד מתי צריך להגיע' },
    ],
    quote: [
        { k: 'description', label: 'מה מציעים', required: true, full: true, multiline: true, hint: 'מה ההצעה כוללת — כך גם המעבדה יודעת מה להכין' },
        { k: 'amount', label: 'סכום לפני מע״מ (לדוחות)', ltr: true, hint: 'לדוחות בלבד' },
        { k: 'due_date', label: 'לשלוח עד', type: 'date', hint: 'עד מתי לשלוח את ההצעה ללקוח' },
    ],
    lab: [
        { k: 'kind', label: 'סוג המכשיר', placeholder: 'מחשב נייד' },
        { k: 'model', label: 'יצרן / דגם' },
        { k: 'serial', label: 'מספר סידורי', ltr: true },
        { k: 'name', label: 'שם המחשב', ltr: true },
        { k: 'received_items', label: 'מה התקבל איתו', placeholder: 'מטען, תיק' },
        { k: 'how_arrived', label: 'איך הגיע', placeholder: 'הלקוח הביא' },
        { k: 'condition', label: 'מצב חיצוני', full: true },
        { k: 'complaint', label: 'התקלה', full: true },
    ],
};
const QUOTE_SENT_FIELDS: RouteField[] = [
    { k: 'prio_number', label: 'מספר ההצעה ב-Priority', required: true, ltr: true },
    { k: 'valid_until', label: 'בתוקף עד', type: 'date' },
];

const missingOf = (defs: RouteField[], f: Record<string, string>) => defs.filter(x => x.required && !(f[x.k] || '').trim()).map(x => x.label);

/** the fields of a route form, the required ones marked * and red while empty after a try */
export const RouteFields: React.FC<{ defs: RouteField[]; f: Record<string, string>; setF: (f: Record<string, string>) => void; tried: boolean }> = ({ defs, f, setF, tried }) => (
    <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        {defs.map(x => {
            const empty = tried && x.required && !(f[x.k] || '').trim();
            return (
                <TextField key={x.k} size="small" label={x.label} required={x.required} value={f[x.k] || ''} onChange={e => setF({ ...f, [x.k]: e.target.value })}
                    type={x.type} multiline={x.multiline} placeholder={x.placeholder} error={!!empty} helperText={empty ? 'שדה חובה' : undefined} title={x.hint}
                    InputLabelProps={x.type === 'date' ? { shrink: true } : undefined}
                    inputProps={{ ...(x.ltr ? { dir: 'ltr' } : {}), 'data-testid': `svc-f-${x.k}` }} sx={x.full ? { gridColumn: '1 / -1' } : undefined} />
            );
        })}
        {defs.some(x => x.required) && <Typography variant="caption" color="text.secondary" sx={{ gridColumn: '1 / -1' }}>* שדה חובה</Typography>}
    </Box>
);

const values = (r: object, defs: RouteField[]) => Object.fromEntries(defs.map(x => [x.k, (r as Record<string, unknown>)[x.k] == null ? '' : String((r as Record<string, unknown>)[x.k])]));

/** «עריכה» of a visit / a quote / a lab job (owner 2026-11-23: what was typed, also the address) */
export const RouteEditDialog: React.FC<{ kind: RouteKind; rec: SvcVisit | SvcQuote | SvcLab | null; onClose: () => void; onSaved: () => void }> = ({ kind, rec, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const defs = kind === 'quote' && rec && (rec as SvcQuote).step !== 'prepare' ? [...ROUTE_FIELDS.quote, ...QUOTE_SENT_FIELDS] : ROUTE_FIELDS[kind];
    const start = () => {
        if (!rec) return {};
        if (kind !== 'lab') return values(rec, defs);
        const j = rec as SvcLab;
        return { ...values(j, defs), kind: j.device?.kind || '', model: j.device?.model || '', serial: j.device?.serial || '', name: j.device?.name || '' };
    };
    const [f, setF] = useState<Record<string, string>>(start);
    const [tried, setTried] = useState(false);
    const [busy, setBusy] = useState(false);
    React.useEffect(() => { setF(start()); setTried(false); }, [rec]);     // eslint-disable-line react-hooks/exhaustive-deps
    if (!rec) return null;
    const save = async () => {
        setTried(true);
        const miss = missingOf(defs, f);
        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
        setBusy(true);
        const body = Object.fromEntries(defs.map(x => [x.k, (f[x.k] || '').trim() || null]));
        try {
            if (kind === 'onsite') await api.svcVisitEdit(rec.id, body);
            else if (kind === 'quote') await api.svcQuoteEdit(rec.id, body);
            else await api.svcLabEdit(rec.id, body);
            enqueueSnackbar('נשמר', { variant: 'success' }); onSaved(); onClose();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Dialog open onClose={onClose} fullWidth maxWidth="sm" data-testid="svc-route-edit">
            <DialogTitle>{kind === 'onsite' ? 'עריכת היציאה' : kind === 'quote' ? 'עריכת הצעת המחיר' : 'עריכת פרטי המעבדה'}</DialogTitle>
            <DialogContent sx={{ pt: '8px !important' }}><RouteFields defs={defs} f={f} setF={setF} tried={tried} /></DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Tooltip describeChild title="שמירת השינויים — נרשם ב«ציר זמן» של הקריאה; ב-Priority לא משתנה דבר">
                    <span><Button variant="contained" disabled={busy} onClick={save} data-testid="svc-route-edit-save">שמירה</Button></span>
                </Tooltip>
            </DialogActions>
        </Dialog>
    );
};

const PATH_LABEL: Record<string, string> = { quote: 'הצעת מחיר', lab: 'מעבדה', onsite: 'יציאה' };
/** the way the ticket went — shown only when it went through more than one route (owner 2026-11-23: marked, not cluttered) */
export const PathLine: React.FC<{ path?: string[] }> = ({ path }) => (path && path.length > 1 ? (
    <Tooltip describeChild title={`הדרך שהקריאה עברה: ${path.map(p => PATH_LABEL[p] || p).join(' ← ')}`}>
        <Typography component="span" data-testid="svc-path" sx={{ display: 'inline-flex', gap: 0.5, alignItems: 'center', fontSize: 12, color: 'secondary.dark', bgcolor: 'action.hover', borderRadius: 1, px: 0.75, py: 0.1 }}>
            {path.map(p => PATH_LABEL[p] || p).join(' ← ')}
        </Typography>
    </Tooltip>
) : null);

/** «החזרה לתור» of one record (the boards do it for several) */
export const BackButton: React.FC<{ kind: RouteKind; id: number; onDone: () => void; size?: 'small' | 'medium' }> = ({ kind, id, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <Tooltip describeChild title="החזרה לתור — הקריאה יוצאת מהלוח הזה וחוזרת לתור הקריאות: «משויכת» למטפל שלה, או «ממתינה להקצאה» כשאין">
            <Button size="small" color="inherit" data-testid={`svc-back-${kind}`} onClick={async () => {
                try {
                    const r = await api.svcRoutesBack(kind, [id]);
                    if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning' });
                    else enqueueSnackbar('הקריאה הוחזרה לתור', { variant: 'success' });
                    onDone();
                } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
            }}>החזרה לתור</Button>
        </Tooltip>
    );
};

const MOVE_LABEL: Record<RouteKind, string> = { onsite: 'יציאות לשטח', quote: 'הצעת מחיר', lab: 'מעבדה' };
const MOVE_HINT: Record<RouteKind, string> = {
    onsite: 'הקריאה עוברת ל«הגעה ללקוח» ומחכה לתכנון ב«יציאות לשטח»; ממעבדה — המכשיר חוזר ללקוח עם היציאה',
    quote: 'הקריאה עוברת ל«הצעת מחיר» ונכנסת ללוח ההצעות; מכשיר שבמעבדה נשאר שם עד התשובה',
    lab: 'הקריאה עוברת ל«מעבדה» — רושמים את המכשיר שהתקבל',
};
const DELIVERY_WHAT = 'להחזיר ללקוח את המכשיר מהמעבדה';
/** on a board the customer's address is not loaded — an empty one is taken from «דף הבית» by the server */
const MOVE_FIELDS: Record<RouteKind, RouteField[]> = {
    ...ROUTE_FIELDS,
    onsite: ROUTE_FIELDS.onsite.map(x => (x.k === 'address' ? { ...x, required: false, placeholder: 'ריק — הכתובת מ«דף הבית» של הלקוח' } : x)),
};

/** moving a ticket from a board to another route (owner 2026-11-24: from every stage to every stage) — the route's own form */
export const MoveDialog: React.FC<{ to: RouteKind | null; docno?: string; version?: number; prefill?: Record<string, string>; title?: string; onClose: () => void; onDone: () => void }> = ({ to, docno, version, prefill, title, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState<Record<string, string>>({});
    const [tried, setTried] = useState(false);
    const [busy, setBusy] = useState(false);
    React.useEffect(() => { setF(prefill || {}); setTried(false); }, [to]);     // eslint-disable-line react-hooks/exhaustive-deps
    if (!to || !docno) return null;
    const defs = MOVE_FIELDS[to];
    const save = async () => {
        setTried(true);
        const miss = missingOf(defs, f);
        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
        setBusy(true);
        const body: Record<string, unknown> = { version };
        for (const [k, v] of Object.entries(f)) if (v.trim() !== '') body[k] = v.trim();
        try {
            const fn = to === 'onsite' ? api.svcToOnsite : to === 'quote' ? api.svcToQuote : api.svcToLab;
            await fn(docno, body);
            enqueueSnackbar(`הקריאה עברה ל«${MOVE_LABEL[to]}»`, { variant: 'success' }); onDone(); onClose();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההעברה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Dialog open onClose={onClose} fullWidth maxWidth="sm" data-testid="svc-move-dialog">
            <DialogTitle>{title || `העברה ל«${MOVE_LABEL[to]}»`} · <bdi dir="ltr">{docno}</bdi></DialogTitle>
            <DialogContent sx={{ pt: '8px !important' }}>
                <RouteFields defs={defs} f={f} setF={setF} tried={tried} />
                {to === 'quote' && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>ההצעה עצמה מוכנה ב-Priority ונשלחת ללקוח כ-PDF, כמו היום.</Typography>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Tooltip describeChild title={MOVE_HINT[to]}>
                    <span><Button variant="contained" disabled={busy} onClick={save} data-testid="svc-move-save">העברה</Button></span>
                </Tooltip>
            </DialogActions>
        </Dialog>
    );
};

/** «העברה ל…» of one record on a board: the other routes, or back to the queue */
export const MoveMenu: React.FC<{ from: RouteKind; id: number; ticket?: SvcTicketBrief; onDone: () => void }> = ({ from, id, ticket, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [to, setTo] = useState<RouteKind | null>(null);
    if (!ticket) return null;
    const back = async () => {
        try {
            const r = await api.svcRoutesBack(from, [id]);
            if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning' });
            else enqueueSnackbar('הקריאה הוחזרה לתור', { variant: 'success' });
            onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
    };
    return (
        <>
            <Tooltip describeChild title="העברה ל… — לכל שלב אחר: יציאות לשטח, הצעת מחיר, מעבדה, או חזרה לתור הקריאות">
                <Button size="small" color="inherit" onClick={e => setAnchor(e.currentTarget)} data-testid={`svc-move-${from}`}>העברה ל…</Button>
            </Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
                {(['onsite', 'quote', 'lab'] as RouteKind[]).filter(k => k !== from).map(k => (
                    <Tooltip key={k} title={MOVE_HINT[k]} placement="left"><MenuItem onClick={() => { setAnchor(null); setTo(k); }} data-testid={`svc-move-to-${k}`}>{MOVE_LABEL[k]}</MenuItem></Tooltip>
                ))}
                <Tooltip title="החזרה לתור — «משויכת» למטפל, או «ממתינה להקצאה» כשאין" placement="left"><MenuItem onClick={() => { setAnchor(null); back(); }} data-testid="svc-move-to-queue">תור הקריאות</MenuItem></Tooltip>
            </Menu>
            <MoveDialog to={to} docno={ticket.docno} version={ticket.version} prefill={to === 'onsite' && from === 'lab' ? { what: DELIVERY_WHAT } : undefined}
                title={to === 'onsite' && from === 'lab' ? 'החזרה ללקוח — יציאה לשטח' : undefined} onClose={() => setTo(null)} onDone={onDone} />
        </>
    );
};

/** the quote's PDF: read from Priority by its number (owner 2026-11-23), or attached by hand */
export const QuotePdf: React.FC<{ q: { id: number; prio_number: string | null; pdf_state?: string | null; pdf_label?: string; pdf_error?: string | null; pdf_blocked?: boolean; files?: SvcFile[] }; canWork: boolean; onDone: () => void }> = ({ q, canWork, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const hasPdf = (q.files || []).some(f => f.kind === 'quote');
    return (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', my: 0.5 }}>
            {q.pdf_state && q.pdf_state !== 'ready' && <Typography variant="caption" color={q.pdf_state === 'pending' ? 'text.secondary' : 'warning.dark'} title="קריאת ה-PDF של ההצעה מ-Priority" data-testid="svc-quote-pdf-state">
                {q.pdf_error || q.pdf_label}
            </Typography>}
            {canWork && q.prio_number && !hasPdf && q.pdf_state !== 'pending' && !q.pdf_blocked && <Tooltip describeChild title={`PDF מ-Priority — קורא את הקובץ המצורף להצעה ${q.prio_number} ב-Priority (קריאה אחת ל-Priority); אם אין שם PDF — מצרפים אותו ידנית`}>
                <Button size="small" variant="outlined" data-testid="svc-quote-prio-pdf" onClick={async () => {
                    try { await api.svcQuotePrioPdf(q.id); enqueueSnackbar('ה-PDF נקרא מ-Priority — עוד רגע', { variant: 'info' }); onDone(); setTimeout(onDone, 6000); }
                    catch (e) { enqueueSnackbar(apiErrorText(e, 'הבקשה נכשלה'), { variant: 'error' }); }
                }}>PDF מ-Priority</Button>
            </Tooltip>}
            {canWork && <Tooltip describeChild title="PDF ההצעה — מצרפים את ה-PDF שנשלח ללקוח (ב-Priority: «הדפסה» ← «שמירה כ-PDF»); נשמר בפורטל בלבד"><span><UploadButton label="PDF ההצעה" accept=".pdf" testId="svc-quote-pdf" upload={async f => { await api.svcQuoteFileUpload(q.id, 'quote', f); onDone(); }} /></span></Tooltip>}
        </Box>
    );
};

/** «לפי הצעת מחיר» in the lab: what to prepare, and the quote's PDF to download (owner 2026-11-23) */
export const LabQuoteBox: React.FC<{ j: SvcLab; canWork: boolean; onDone: () => void }> = ({ j, canWork, onDone }) => (j.quote ? (
    <Box sx={{ mt: 0.75, p: 0.75, borderRadius: 1, bgcolor: 'rgba(255,152,0,0.06)', border: 1, borderColor: 'warning.light' }} data-testid="svc-lab-quote">
        <Typography variant="caption" fontWeight={700} display="block" title="המכשיר מוכן לפי הצעת המחיר שהלקוח אישר">לפי הצעת מחיר{j.quote.prio_number ? ` ${j.quote.prio_number}` : ''}</Typography>
        {j.quote.description && <Typography variant="caption" display="block" sx={{ whiteSpace: 'pre-wrap' }}>{j.quote.description}</Typography>}
        <FileList files={j.quote.files} onChanged={onDone} />
        <QuotePdf q={j.quote} canWork={canWork} onDone={onDone} />
    </Box>
) : null);

const ROUTE_TITLE: Record<RouteKind, string> = { onsite: 'נדרשת הגעה ללקוח', lab: 'קבלה למעבדה', quote: 'הצעת מחיר' };
const ROUTE_WHAT: Record<RouteKind, string> = {
    onsite: 'כשאי אפשר לפתור מרחוק: הקריאה עוברת ל«הגעה ללקוח» ומחכה ב«יציאות לשטח» (גם בלי מטפל).',
    quote: 'הקריאה עוברת ל«הצעת מחיר» ונכנסת ללוח ההצעות. ההצעה עצמה מוכנה ב-Priority ונשלחת ללקוח כ-PDF, כמו היום.',
    lab: 'רושמים את המכשיר שהתקבל; הקריאה עוברת ל«מעבדה». סיסמת המכשיר לא נשמרת בפורטל, וב-Priority לא משתנה דבר.',
};

/** a route's form from the ticket card (the dialog of «הגעה ללקוח…» / «מעבדה…» / «הצעת מחיר…») — the same POST as before */
export const RouteDialog: React.FC<{ t: SvcTicketCard; kind: RouteKind | null; onClose: () => void; onCard: (c: SvcTicketCard) => void }> = ({ t, kind, onClose, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState<Record<string, string>>({});
    const [tried, setTried] = useState(false);
    const [busy, setBusy] = useState(false);
    React.useEffect(() => {
        if (!kind) return;
        setTried(false);
        const fromLab = t.state === 'lab' && t.lab ? `${DELIVERY_WHAT}${t.lab.quote?.prio_number ? ` (לפי הצעת מחיר ${t.lab.quote.prio_number})` : ''}` : '';
        setF(kind === 'onsite' ? { address: t.default_address || '', what: fromLab } : kind === 'lab' ? { complaint: t.details || '' } : {});
    }, [kind]);     // eslint-disable-line react-hooks/exhaustive-deps
    if (!kind) return null;
    const save = async () => {
        setTried(true);
        const miss = missingOf(ROUTE_FIELDS[kind], f);
        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
        setBusy(true);
        const body: Record<string, unknown> = { version: t.version };
        for (const [k, v] of Object.entries(f)) if (v.trim() !== '') body[k] = v.trim();
        try {
            const fn = kind === 'onsite' ? api.svcToOnsite : kind === 'quote' ? api.svcToQuote : api.svcToLab;
            onCard(await fn(t.docno, body)); onClose();
            enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Dialog open onClose={busy ? undefined : onClose} fullWidth maxWidth={false} slotProps={{ paper: { sx: { maxWidth: 560, borderRadius: '12px' } } }}>
            <DialogTitle sx={{ display: 'flex', alignItems: 'baseline', gap: 1, pb: 0.5 }}>
                <Typography component="span" sx={{ fontSize: 17, fontWeight: 600, flex: 1 }}>{t.state === 'lab' && kind === 'onsite' ? 'החזרה ללקוח — יציאה לשטח' : ROUTE_TITLE[kind]}</Typography>
                <Typography component="span" sx={{ fontFamily: '"JetBrains Mono", ui-monospace, monospace', fontSize: 12.5, color: 'text.secondary' }}><bdi dir="ltr">{t.docno}</bdi></Typography>
            </DialogTitle>
            <DialogContent sx={{ pt: '4px !important' }} data-testid="svc-routes">
                <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>{ROUTE_WHAT[kind]}</Typography>
                <RouteFields defs={ROUTE_FIELDS[kind]} f={f} setF={setF} tried={tried} />
            </DialogContent>
            <DialogActions sx={{ px: 3, pb: 2 }}>
                <Button color="inherit" onClick={onClose} disabled={busy}>ביטול</Button>
                <Button variant="contained" disabled={busy} onClick={save} data-testid="svc-route-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/** the route the ticket is on now as one compact card of the work zone (owner 2026-11-24, «Service Calls v3» §3.3); «פרטים…» opens
 *  the full records (`RoutePanels`) in a dialog — the same editor as before */
export const RouteCard: React.FC<{ t: SvcTicketCard; onDetails: () => void }> = ({ t, onDetails }) => {
    const v = t.state === 'onsite' ? t.visit : null, q = t.state === 'quote' ? t.quote : null, j = t.state === 'lab' ? t.lab : null;
    if (!v && !q && !j) return null;
    const when = v?.trip_date ? (v.trip_date === new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' }) ? 'היום' : d(v.trip_date)) : '';
    const [icon, title, sub] = v
        ? [<CarIcon key="i" sx={{ fontSize: 18 }} />, `יציאה ללקוח · ${v.status === 'pool' ? 'ממתינה ליציאה' : v.status === 'planned' ? `מתוכננת ${when}` : v.outcome_label || 'בוצעה'}${v.delivery ? ' · החזרת מכשיר' : ''}`,
            [v.address, v.technician, v.what].filter(Boolean).join(' · ')]
        : q ? [<QuoteIcon key="i" sx={{ fontSize: 18 }} />, `הצעת מחיר · ${q.step_label}`, [q.description, q.prio_number && `מספר ב-Priority ${q.prio_number}`].filter(Boolean).join(' · ')]
            : [<LabIcon key="i" sx={{ fontSize: 18 }} />, `מעבדה · ${j!.step_label}`, [j!.device && [j!.device.kind, j!.device.model].filter(Boolean).join(' '), j!.complaint].filter(Boolean).join(' · ')];
    return (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, p: 1.25, mb: 1.5, borderRadius: '10px', border: 1, borderColor: V3.route.border, bgcolor: V3.route.bg }} data-testid="svc-route-card">
            <Box sx={{ width: 32, height: 32, borderRadius: '8px', bgcolor: V3.route.tile, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{icon}</Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600 }}>{title}</Typography>
                {sub && <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>{sub}</Typography>}
            </Box>
            {v?.address && <Button size="small" variant="outlined" href={`https://waze.com/ul?q=${encodeURIComponent(v.address)}`} target="_blank" rel="noopener noreferrer" sx={{ flexShrink: 0 }}>ניווט</Button>}
            <Button size="small" color="inherit" onClick={onDetails} data-testid="svc-route-details" sx={{ flexShrink: 0 }}>פרטים…</Button>
        </Box>
    );
};

/** what the next step of a quote / a lab job does (the step keys of the API) */
const STEP_HINT: Record<string, string> = {
    sent: 'ההצעה נשלחה ללקוח מ-Priority — רושמים את מספר ההצעה ב-Priority ועד מתי היא בתוקף',
    approved: 'הלקוח אישר — רושמים מי ענה ואיך; הקריאה עוברת למעבדה לבד, להכנה לפי ההצעה, וה-PDF נקרא מ-Priority',
    declined: 'הלקוח דחה — רושמים מי ענה, איך ולמה; הקריאה חוזרת לתור (או למעבדה, אם המכשיר שם)',
    expired: 'ההצעה פגה — אפשר לשלוח אותה שוב',
    diagnosis: 'המכשיר באבחון',
    waiting_parts: 'ממתינים לחלק — רושמים איזה חלק וצפי הגעה; ביום הצפי מגיעה תזכורת בפעמון',
    repair: 'המכשיר בתיקון',
    ready: 'המכשיר מוכן — «החזרה ללקוח…» כדי שטכנאי ייקח אותו ללקוח',
    returned: 'הלקוח אסף את המכשיר או שנשלח אליו — רושמים למי ואיך; אחרי זה סוגרים את הקריאה',
    prepare: 'חזרה ל«להכנה» — ההצעה צריכה תיקון לפני שליחה (נשארת בלוח ההצעות)',
};
const STEP_REQUIRED: Record<string, string[]> = { sent: ['prio_number'], declined: ['decline_reason'], waiting_parts: ['part'], returned: ['returned_to'] };
const STEP_LABEL: Record<string, string> = { prio_number: 'מספר ההצעה ב-Priority', decline_reason: 'למה נדחתה', part: 'איזה חלק', returned_to: 'למי הוחזר' };
const stepMissing = (step: string, f: Record<string, string>) => (STEP_REQUIRED[step] || []).filter(k => !(f[k] || '').trim()).map(k => STEP_LABEL[k]);

export const QuoteSteps: React.FC<{ q: SvcQuote; steps: Record<string, string>; onDone: () => void }> = ({ q, steps, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState('');
    const [f, setF] = useState<Record<string, string>>({});
    const [tried, setTried] = useState(false);
    const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
    const err = (k: string) => tried && (STEP_REQUIRED[step] || []).includes(k) && !(f[k] || '').trim();
    if (!q.next.length) return null;
    return (
        <Box sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                {q.next.map(s => <Tooltip describeChild key={s} title={STEP_HINT[s] || ''}><Button size="small" variant={step === s ? 'contained' : 'outlined'} onClick={() => { setStep(step === s ? '' : s); setF({}); setTried(false); }}>{steps[s]}</Button></Tooltip>)}
            </Box>
            {step && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                    {step === 'sent' && <>
                        <TextField size="small" required label="מספר ההצעה ב-Priority" value={f.prio_number || ''} onChange={set('prio_number')} inputProps={{ dir: 'ltr' }} error={err('prio_number')} helperText={err('prio_number') ? 'שדה חובה' : undefined} />
                        <TextField size="small" label="בתוקף עד" type="date" value={f.valid_until || ''} onChange={set('valid_until')} InputLabelProps={{ shrink: true }} />
                    </>}
                    {(step === 'approved' || step === 'declined') && <>
                        <TextField size="small" label="מי ענה" value={f.answer_by || ''} onChange={set('answer_by')} />
                        <TextField size="small" label="איך" value={f.answer_how || ''} onChange={set('answer_how')} placeholder="מייל / טלפון / חתימה" />
                    </>}
                    {step === 'declined' && <TextField size="small" required label="למה נדחתה" value={f.decline_reason || ''} onChange={set('decline_reason')} error={err('decline_reason')} helperText={err('decline_reason') ? 'שדה חובה' : undefined} />}
                    <Button size="small" variant="contained" onClick={async () => {
                        setTried(true);
                        const miss = stepMissing(step, f);
                        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
                        try { await api.svcQuoteStep(q.id, { step, ...f }); setStep(''); onDone(); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
                    }}>שמירה</Button>
                </Box>
            )}
        </Box>
    );
};

const LAB_OPEN = ['received', 'diagnosis', 'waiting_parts', 'repair', 'ready'];

/** the lab job's step — any step, also back (owner 2026-11-24); «החזרה ללקוח…» → «יציאות לשטח»; «נאסף / נשלח…» — no technician */
export const LabSteps: React.FC<{ j: SvcLab; steps: Record<string, string>; ticket?: { docno: string; version?: number }; onDone: () => void }> = ({ j, steps, ticket, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState('');
    const [f, setF] = useState<Record<string, string>>({});
    const [tried, setTried] = useState(false);
    const [deliver, setDeliver] = useState(false);
    const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
    const err = (k: string) => tried && (STEP_REQUIRED[step] || []).includes(k) && !(f[k] || '').trim();
    if (!j.open) return null;
    const go = async (s: string, data: Record<string, string> = {}) => {
        setTried(true);
        const miss = stepMissing(s, data);
        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
        try { await api.svcLabStep(j.id, { step: s, ...data }); setStep(''); onDone(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const open = (s: string) => { setStep(step === s ? '' : s); setTried(false); setF({}); };
    return (
        <Box sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <Tooltip describeChild title="השלב במעבדה — אפשר לעבור לכל שלב, גם אחורה; «ממתין לחלקים» שואל איזה חלק" placement="top">
                    <TextField select size="small" label="שלב" value={LAB_OPEN.includes(j.step) ? j.step : ''} sx={{ minWidth: 140 }} SelectProps={{ SelectDisplayProps: { 'data-testid': 'svc-lab-step' } as React.HTMLAttributes<HTMLDivElement> }}
                        onChange={e => { const s = e.target.value; if (s === j.step) return; if (s === 'waiting_parts') open(s); else go(s); }}>
                        {LAB_OPEN.map(s => <MenuItem key={s} value={s}>{steps[s] || s}</MenuItem>)}
                    </TextField>
                </Tooltip>
                {ticket && <Tooltip describeChild title="החזרה ללקוח… — טכנאי מחזיר את המכשיר: הקריאה עוברת ל«יציאות לשטח», מחכה לתכנון, והטכנאי סוגר אותה כשמסר">
                    <Button size="small" variant={j.step === 'ready' ? 'contained' : 'outlined'} onClick={() => setDeliver(true)} data-testid="svc-lab-deliver">החזרה ללקוח…</Button>
                </Tooltip>}
                <Tooltip describeChild title={STEP_HINT.returned}>
                    <Button size="small" color="inherit" onClick={() => open('returned')} data-testid="svc-lab-returned">נאסף / נשלח…</Button>
                </Tooltip>
            </Box>
            {step && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                    {step === 'waiting_parts' && <>
                        <TextField size="small" required label="איזה חלק" value={f.part || ''} onChange={set('part')} error={err('part')} helperText={err('part') ? 'שדה חובה' : undefined} />
                        <TextField size="small" label="צפי הגעה" type="date" value={f.part_eta || ''} onChange={set('part_eta')} InputLabelProps={{ shrink: true }} />
                    </>}
                    {step === 'returned' && <>
                        <TextField size="small" required label="למי הוחזר" value={f.returned_to || ''} onChange={set('returned_to')} error={err('returned_to')} helperText={err('returned_to') ? 'שדה חובה' : undefined} />
                        <TextField select size="small" label="איך" value={f.return_how || ''} onChange={set('return_how')} sx={{ minWidth: 120 }}>
                            {['איסוף ע״י הלקוח', 'משלוח'].map(x => <MenuItem key={x} value={x}>{x}</MenuItem>)}
                        </TextField>
                    </>}
                    <Button size="small" variant="contained" onClick={() => go(step, f)}>שמירה</Button>
                    <Button size="small" onClick={() => setStep('')}>ביטול</Button>
                </Box>
            )}
            {ticket && <MoveDialog to={deliver ? 'onsite' : null} docno={ticket.docno} version={ticket.version} title="החזרה ללקוח — יציאה לשטח"
                prefill={{ what: `${DELIVERY_WHAT}${j.quote?.prio_number ? ` (לפי הצעת מחיר ${j.quote.prio_number})` : ''}` }}
                onClose={() => setDeliver(false)} onDone={onDone} />}
        </Box>
    );
};

const Row: React.FC<{ label: string; value?: React.ReactNode; hint?: string }> = ({ label, value, hint }) => (value ? (
    <Typography variant="body2" title={hint}><Box component="span" sx={{ color: 'text.secondary' }}>{label}: </Box>{value}</Typography>
) : null);

/** The current route records in the card */
export const RoutePanels: React.FC<{ t: SvcTicketCard; reload: () => void }> = ({ t, reload }) => {
    const { user } = useAuth();
    const [edit, setEdit] = useState<{ kind: RouteKind; rec: SvcVisit | SvcQuote | SvcLab } | null>(null);
    const v = t.visit, q = t.quote, j = t.lab;
    if (!v && !q && !j) return null;
    const canField = checkPermission(user, 'service_calls.field', 'write');
    const editBtn = (kind: RouteKind, rec: SvcVisit | SvcQuote | SvcLab) => (
        <Tooltip describeChild title="עריכה — תיקון מה שנכתב (נרשם ב«ציר זמן»)"><Button size="small" color="inherit" onClick={() => setEdit({ kind, rec })} data-testid={`svc-edit-${kind}`}>עריכה</Button></Tooltip>
    );
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mb: 1.5 }} data-testid="svc-route-panels">
            <PathLine path={t.route_path} />
            {v && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                <Typography variant="subtitle2" fontWeight={700}>הגעה ללקוח <Tooltip describeChild title="מה קורה עם היציאה ללקוח — ממתינה ב«יציאות לשטח», מתוכננת לתאריך, או מה היה בביקור"><Chip size="small" label={v.status === 'pool' ? 'ממתינה ליציאה' : v.status === 'planned' ? `מתוכננת ${d(v.trip_date)}` : v.outcome_label || 'בוצעה'} /></Tooltip>
                    {v.delivery && <Tooltip describeChild title="החזרת מכשיר — הטכנאי לוקח ללקוח את המכשיר מהמעבדה, וסוגר את הקריאה כשמסר"><Chip size="small" color="warning" variant="outlined" label="החזרת מכשיר" sx={{ ml: 0.5 }} /></Tooltip>}</Typography>
                <Row label="כתובת" value={v.address} /><Row label="מה לעשות" value={v.what} /><Row label="מה לקחת" value={v.bring} />
                <Row label="טכנאי" value={v.technician} hint="מי יוצא ללקוח" /><Row label="סיכום" value={v.outcome_note} hint="סיכום הביקור" />
                <Box sx={{ display: 'flex', gap: 0.5 }}>
                    {v.can_edit && editBtn('onsite', v)}
                    {t.state === 'onsite' && (canField || t.can_assign) && v.status !== 'done' && <BackButton kind="onsite" id={v.id} onDone={reload} />}
                </Box>
            </Paper>}
            {q && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                <Typography variant="subtitle2" fontWeight={700}>הצעת מחיר <Tooltip describeChild title="השלב של הצעת המחיר"><Chip size="small" label={q.step_label} /></Tooltip></Typography>
                <Row label="מה מציעים" value={q.description} /><Row label="סכום" value={q.amount != null ? `₪${q.amount.toLocaleString('he-IL')}` : null} hint="סכום לפני מע״מ — לדוחות" />
                <Row label="מספר ב-Priority" value={q.prio_number} hint="מספר הצעת המחיר ב-Priority" /><Row label="בתוקף עד" value={q.valid_until && d(q.valid_until)} />
                <Row label="תשובה" value={q.answer_by && `${q.answer_by}${q.answer_how ? ` (${q.answer_how})` : ''}`} /><Row label="סיבת דחייה" value={q.decline_reason} />
                <FileList files={q.files || []} onChanged={reload} showKind />
                {q.can_edit && q.step !== 'prepare' && q.step !== 'cancelled' && <>
                    <QuotePdf q={q} canWork={!!q.can_edit} onDone={reload} />
                    {q.step === 'approved' && <Tooltip describeChild title="אישור הלקוח — המייל, הצילום או המסמך החתום; נשמר בפורטל בלבד"><span><UploadButton label="אישור הלקוח" accept={QUOTE_OK_ACCEPT} upload={async f => { await api.svcQuoteFileUpload(q.id, 'quote_ok', f); reload(); }} /></span></Tooltip>}
                </>}
                {q.can_edit && <QuoteSteps q={q} steps={t.quote_steps} onDone={reload} />}
                <Box sx={{ display: 'flex', gap: 0.5 }}>
                    {q.can_edit && q.open && editBtn('quote', q)}
                    {q.can_edit && t.state === 'quote' && q.open && <BackButton kind="quote" id={q.id} onDone={reload} />}
                </Box>
            </Paper>}
            {j && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                <Typography variant="subtitle2" fontWeight={700}>מעבדה <Tooltip describeChild title="השלב של המכשיר במעבדה"><Chip size="small" label={j.step_label} /></Tooltip></Typography>
                <Row label="מכשיר" value={j.device && [j.device.kind, j.device.model, j.device.serial].filter(Boolean).join(' · ')} />
                <Row label="התקבל" value={`${d(j.received_at)}${j.received_items ? ` · ${j.received_items}` : ''}`} />
                <Row label="התקלה" value={j.complaint} />
                <Row label="חלק" value={j.part && `${j.part}${j.part_eta ? ` · צפי ${d(j.part_eta)}` : ''}`} />
                <Row label="הוחזר" value={j.returned_at && `${d(j.returned_at)} · ${j.returned_to || ''}`} />
                <LabQuoteBox j={j} canWork={!!j.can_edit} onDone={reload} />
                <ReceiptButton jobId={j.id} />
                {j.can_edit && <LabSteps j={j} steps={t.lab_steps} ticket={t.state === 'lab' ? { docno: t.docno, version: t.version } : undefined} onDone={reload} />}
                <Box sx={{ display: 'flex', gap: 0.5 }}>
                    {j.can_edit && j.open && editBtn('lab', j)}
                    {j.can_edit && t.state === 'lab' && j.open && <BackButton kind="lab" id={j.id} onDone={reload} />}
                </Box>
            </Paper>}
            <RouteEditDialog kind={edit?.kind || 'onsite'} rec={edit?.rec || null} onClose={() => setEdit(null)} onSaved={reload} />
        </Box>
    );
};
