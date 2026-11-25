/**
 * «קריאות שירות» — the special routes in the ticket card (CONCEPT.md §6, stage 2a): entering «הגעה ללקוח» / «הצעת מחיר» /
 * «מעבדה» with their forms, and the current visit / quote / lab job with their next steps. The boards are pages/ServiceCallsBoardsPage.
 * Nothing of this is written to Priority by default (owner: the lab changes nothing there).
 * Owner 2026-11-23: the routes need no owner (`t.can_route`) and a ticket moves between them freely; the required fields are marked
 * (`*`) and checked before sending, the server's refusals are Hebrew; what was typed is editable (`RouteEditDialog`); «החזרה לתור»;
 * the way a ticket went (`PathLine`); an approved quote goes to the lab with its PDF (read from Priority or attached by hand).
 * Owner 2026-11-24: from every stage to every stage (`MoveMenu` / `MoveDialog` on the boards, a lab job to any step, a quote back to
 * «להכנה»); «החזרה ללקוח…» from the lab goes to «יציאות לשטח» — a technician takes the device back and closes the ticket there;
 * the visit's technician uploads the signed delivery note (`DeliveryNote`, «תעודת משלוח חתומה»).
 * The look follows the «Service Calls v3» ticket page (owner 2026-11-24): «עוד» (⋮) holds a record's actions, a step that asks for
 * details opens a dialog (`SvcActionDialog`), not a form under the buttons; the hints are in the dialogs and in «מרכז הידע».
 */
import React, { useState } from 'react';
import { Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, IconButton, ListSubheader, Menu, MenuItem, TextField, Tooltip, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { AttachFile as AttachFileIcon, Build as LabIcon, Close as CloseIcon, DirectionsCar as CarIcon, MoreVert as MoreIcon, PictureAsPdf as PdfIcon, RequestQuote as QuoteIcon } from '@mui/icons-material';
import { SVC, V3 } from './svcStyle';
import { FileList, UploadButton } from './SvcFiles';
import { DELIVERY_ACCEPT, QUOTE_OK_ACCEPT } from './svcFileTypes';
import { SvcActionDialog } from './SvcActionDialog';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { ReceiptButton } from './SvcReceipt';
import type { SvcFile, SvcLab, SvcQuote, SvcTicketBrief, SvcTicketCard, SvcVisit } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import type { RouteKind } from './svcTicketUtil';
export type { RouteKind };

const d = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');

/** one field of a route form; `required` — marked with * and checked before sending (owner 2026-11-23) */
export interface RouteField { k: string; label: string; required?: boolean; full?: boolean; multiline?: boolean; type?: 'number' | 'date'; ltr?: boolean; placeholder?: string; hint?: string }
/** «הערות» (owner 2026-11-25): free notes of the record — at the move or any time after, also after the technician is chosen */
const NOTES_FIELD: RouteField = { k: 'notes', label: 'הערות', full: true, multiline: true, hint: 'לא חובה — אפשר להוסיף ולשנות גם אחר כך' };
const ROUTE_FIELDS: Record<RouteKind, RouteField[]> = {
    onsite: [
        { k: 'address', label: 'כתובת', required: true, full: true, hint: 'לאן נוסעים — נלקחת מ«דף הבית» של הלקוח, אפשר לשנות' },
        { k: 'what', label: 'מה לעשות במקום', required: true, full: true, multiline: true },
        { k: 'bring', label: 'מה לקחת' },
        { k: 'duration_min', label: 'משך משוער (דקות)', type: 'number' },
        { k: 'window', label: 'מתי הלקוח במקום', placeholder: 'א׳–ה׳ 9:00–13:00' },
        { k: 'due_date', label: 'עד תאריך', type: 'date' },
        NOTES_FIELD,
    ],
    // owner 2026-11-25: the move is only a hand-over to who prepares quotes — the amount and «לשלוח עד» are filled on the quotes board
    quote: [
        { k: 'description', label: 'מה מציעים', required: true, full: true, multiline: true, hint: 'מה ההצעה כוללת — כך גם המעבדה יודעת מה להכין' },
        NOTES_FIELD,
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
        NOTES_FIELD,
    ],
};
/** «עריכה» of a quote (the quotes board, «להכנה» on): also the amount and «לשלוח עד» */
const QUOTE_EDIT_FIELDS: RouteField[] = [
    ROUTE_FIELDS.quote[0],
    { k: 'amount', label: 'סכום לפני מע״מ (לדוחות)', ltr: true },
    { k: 'due_date', label: 'לשלוח עד', type: 'date' },
    NOTES_FIELD,
];
const QUOTE_SENT_FIELDS: RouteField[] = [
    { k: 'prio_number', label: 'מספר ההצעה ב-Priority', required: true, ltr: true },
    { k: 'valid_until', label: 'בתוקף עד', type: 'date' },
];

const missingOf = (defs: RouteField[], f: Record<string, string>) => defs.filter(x => x.required && !(f[x.k] || '').trim()).map(x => x.label);

/** the fields of a route form, the required ones marked * and red while empty after a try; a field's hint is its helper line */
export const RouteFields: React.FC<{ defs: RouteField[]; f: Record<string, string>; setF: (f: Record<string, string>) => void; tried: boolean }> = ({ defs, f, setF, tried }) => (
    <Box sx={{ display: 'grid', gap: 1.25, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        {defs.map(x => {
            const empty = tried && x.required && !(f[x.k] || '').trim();
            return (
                <TextField key={x.k} size="small" label={x.label} required={x.required} value={f[x.k] || ''} onChange={e => setF({ ...f, [x.k]: e.target.value })}
                    type={x.type} multiline={x.multiline} minRows={x.multiline ? 2 : undefined} placeholder={x.placeholder} error={!!empty} helperText={empty ? 'שדה חובה' : x.hint}
                    InputLabelProps={x.type === 'date' ? { shrink: true } : undefined}
                    inputProps={{ ...(x.ltr ? { dir: 'ltr' } : {}), 'data-testid': `svc-f-${x.k}` }} sx={x.full ? { gridColumn: '1 / -1' } : undefined} />
            );
        })}
        {defs.some(x => x.required) && <Typography variant="caption" color="text.secondary" sx={{ gridColumn: '1 / -1' }}>* שדה חובה</Typography>}
    </Box>
);

const values = (r: object, defs: RouteField[]) => Object.fromEntries(defs.map(x => [x.k, (r as Record<string, unknown>)[x.k] == null ? '' : String((r as Record<string, unknown>)[x.k])]));

/** the dialog frame of the routes — the look of `SvcActionDialog`, a little wider for the forms */
const FormDialog: React.FC<{ title: string; docno?: string; testid: string; busy: boolean; onClose: () => void; onSave: () => void; saveLabel?: string; saveTestid: string; children: React.ReactNode }> = ({ title, docno, testid, busy, onClose, onSave, saveLabel = 'שמירה', saveTestid, children }) => (
    <Dialog open onClose={busy ? undefined : onClose} fullWidth maxWidth={false} slotProps={{ paper: { sx: { maxWidth: 560, borderRadius: '12px' } } }} data-testid={testid}>
        <DialogTitle sx={{ display: 'flex', alignItems: 'baseline', gap: 1, pb: 0.5 }}>
            <Typography component="span" sx={{ fontSize: 17, fontWeight: 600, flex: 1 }}>{title}</Typography>
            {docno && <Typography component="span" sx={{ fontFamily: SVC.mono, fontSize: 12.5, color: 'text.secondary' }}><bdi dir="ltr">{docno}</bdi></Typography>}
        </DialogTitle>
        <DialogContent sx={{ pt: '8px !important' }}>{children}</DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
            <Button color="inherit" onClick={onClose} disabled={busy}>ביטול</Button>
            <Button variant="contained" disabled={busy} onClick={onSave} data-testid={saveTestid}>{saveLabel}</Button>
        </DialogActions>
    </Dialog>
);

/** «עריכה» of a visit / a quote / a lab job (owner 2026-11-23: what was typed, also the address) */
export const RouteEditDialog: React.FC<{ kind: RouteKind; rec: SvcVisit | SvcQuote | SvcLab | null; docno?: string; onClose: () => void; onSaved: () => void; notesOnly?: boolean }> = ({ kind, rec, docno, onClose, onSaved, notesOnly }) => {
    const { enqueueSnackbar } = useSnackbar();
    // «הערות…» (owner 2026-11-25): only the notes — the server changes only the fields sent
    const defs = notesOnly ? [{ ...NOTES_FIELD, hint: undefined, label: 'הערות', placeholder: 'מה חשוב לדעת — לטכנאי, למעבדה, למי שמכין את ההצעה' }]
        : kind === 'quote' ? (rec && (rec as SvcQuote).step !== 'prepare' ? [...QUOTE_EDIT_FIELDS, ...QUOTE_SENT_FIELDS] : QUOTE_EDIT_FIELDS) : ROUTE_FIELDS[kind];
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
        <FormDialog title={notesOnly ? 'הערות' : kind === 'onsite' ? 'עריכת היציאה' : kind === 'quote' ? 'עריכת הצעת המחיר' : 'עריכת פרטי המעבדה'} docno={docno || (rec as { ticket?: SvcTicketBrief }).ticket?.docno}
            testid={notesOnly ? 'svc-notes-dialog' : 'svc-route-edit'} busy={busy} onClose={onClose} onSave={save} saveTestid={notesOnly ? 'svc-notes-save' : 'svc-route-edit-save'}>
            <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>{notesOnly ? 'ההערות נשמרות ברשומה ונראות בלוח ובקריאה; ' : 'השינוי נרשם ב«ציר זמן» של הקריאה; '}ב-Priority לא משתנה דבר.</Typography>
            <RouteFields defs={defs} f={f} setF={setF} tried={tried} />
        </FormDialog>
    );
};

const PATH_LABEL: Record<string, string> = { quote: 'הצעת מחיר', lab: 'מעבדה', onsite: 'יציאה' };
/** the way the ticket went — shown only when it went through more than one route (owner 2026-11-23: marked, not cluttered) */
export const PathLine: React.FC<{ path?: string[] }> = ({ path }) => (path && path.length > 1 ? (
    <Typography component="span" data-testid="svc-path" sx={{ display: 'inline-flex', gap: 0.5, alignItems: 'center', fontSize: 12, color: V3.urlChip.fg, bgcolor: V3.urlChip.bg, borderRadius: '6px', px: 0.75, py: 0.1, whiteSpace: 'nowrap' }}>
        {path.map(p => PATH_LABEL[p] || p).join(' ← ')}
    </Typography>
) : null);

/** «החזרה לתור» of one record (the boards do it for several) */
export const BackButton: React.FC<{ kind: RouteKind; id: number; onDone: () => void }> = ({ kind, id, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <Button size="small" color="inherit" data-testid={`svc-back-${kind}`} onClick={async () => {
            try {
                const r = await api.svcRoutesBack(kind, [id]);
                if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning' });
                else enqueueSnackbar('הקריאה הוחזרה לתור', { variant: 'success' });
                onDone();
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
        }}>החזרה לתור</Button>
    );
};

const MOVE_LABEL: Record<RouteKind, string> = { onsite: 'יציאות לשטח', quote: 'הצעת מחיר', lab: 'מעבדה' };
const MOVE_HINT: Record<RouteKind, string> = {
    onsite: 'הקריאה עוברת ל«הגעה ללקוח» ומחכה לתכנון ב«יציאות לשטח». ממעבדה — המכשיר חוזר ללקוח עם היציאה.',
    quote: 'הקריאה עוברת ל«הצעות מחיר» — «להכנה». שם מכינים את ההצעה ב-Priority, רושמים סכום ושולחים ללקוח; מכשיר שבמעבדה נשאר שם עד התשובה.',
    lab: 'הקריאה עוברת ל«מעבדה» — רושמים את המכשיר שהתקבל. סיסמת המכשיר לא נשמרת בפורטל.',
};
const DELIVERY_WHAT = 'להחזיר ללקוח את המכשיר מהמעבדה';
/** on a board the customer's address is not loaded — an empty one is taken from «דף הבית» by the server */
const MOVE_FIELDS: Record<RouteKind, RouteField[]> = {
    ...ROUTE_FIELDS,
    onsite: ROUTE_FIELDS.onsite.map(x => (x.k === 'address' ? { ...x, required: false, hint: undefined, placeholder: 'ריק — הכתובת מ«דף הבית» של הלקוח' } : x)),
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
        <FormDialog title={title || `העברה ל«${MOVE_LABEL[to]}»`} docno={docno} testid="svc-move-dialog" busy={busy} onClose={onClose} onSave={save} saveLabel="העברה" saveTestid="svc-move-save">
            <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>{MOVE_HINT[to]}</Typography>
            <RouteFields defs={defs} f={f} setF={setF} tried={tried} />
        </FormDialog>
    );
};

/** one more action of a record's «עוד» menu (עריכה, ביטול תכנון, …) */
export interface RowAction { label: string; testid?: string; onClick: () => void }

/** «עוד» (⋮) of one record on a board: its own actions, then «העברה ל…» the other routes or back to the queue */
export const MoveMenu: React.FC<{ from: RouteKind; id: number; ticket?: SvcTicketBrief; onDone: () => void; actions?: RowAction[]; canMove?: boolean }> = ({ from, id, ticket, onDone, actions = [], canMove = true }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [to, setTo] = useState<RouteKind | null>(null);
    if (!ticket || (!canMove && !actions.length)) return null;
    const back = async () => {
        try {
            const r = await api.svcRoutesBack(from, [id]);
            if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning' });
            else enqueueSnackbar('הקריאה הוחזרה לתור', { variant: 'success' });
            onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
    };
    const pick = (fn: () => void) => () => { setAnchor(null); fn(); };
    return (
        <>
            <Tooltip title="עוד"><IconButton size="small" aria-label="עוד" onClick={e => { e.stopPropagation(); setAnchor(e.currentTarget); }} data-testid={`svc-move-${from}`} sx={{ width: 32, height: 32 }}><MoreIcon fontSize="small" /></IconButton></Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} onClick={e => e.stopPropagation()}
                slotProps={{ paper: { sx: { width: V3.menu.width, borderRadius: V3.menu.radius, boxShadow: V3.menu.shadow } } }}>
                {actions.map(a => <MenuItem key={a.label} onClick={pick(a.onClick)} data-testid={a.testid}>{a.label}</MenuItem>)}
                {canMove && actions.length > 0 && <Divider />}
                {canMove && <ListSubheader sx={{ lineHeight: '32px', fontSize: 12, color: SVC.hint }}>העברה ל…</ListSubheader>}
                {canMove && (['onsite', 'quote', 'lab'] as RouteKind[]).filter(k => k !== from).map(k => (
                    <MenuItem key={k} onClick={pick(() => setTo(k))} data-testid={`svc-move-to-${k}`}>{from === 'lab' && k === 'onsite' ? 'החזרה ללקוח — יציאה לשטח' : MOVE_LABEL[k]}</MenuItem>
                ))}
                {canMove && <MenuItem onClick={pick(back)} data-testid="svc-move-to-queue">תור הקריאות</MenuItem>}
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
    const state = q.pdf_state && q.pdf_state !== 'ready' ? (q.pdf_error || q.pdf_label) : '';
    const read = canWork && q.prio_number && !hasPdf && q.pdf_state !== 'pending' && !q.pdf_blocked;
    if (!state && !read && !(canWork && !hasPdf)) return null;
    return (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
            {state && <Typography sx={{ fontSize: 12.5, color: q.pdf_state === 'pending' ? 'text.secondary' : SVC.warn, width: '100%' }} data-testid="svc-quote-pdf-state">{state}</Typography>}
            {read && <Button size="small" variant="outlined" data-testid="svc-quote-prio-pdf" onClick={async () => {
                try { await api.svcQuotePrioPdf(q.id); enqueueSnackbar('ה-PDF נקרא מ-Priority — עוד רגע', { variant: 'info' }); onDone(); setTimeout(onDone, 6000); }
                catch (e) { enqueueSnackbar(apiErrorText(e, 'הבקשה נכשלה'), { variant: 'error' }); }
            }}>PDF מ-Priority</Button>}
            {canWork && !hasPdf && <UploadButton label="PDF ההצעה" accept=".pdf" testId="svc-quote-pdf" upload={async f => { await api.svcQuoteFileUpload(q.id, 'quote', f); onDone(); }} />}
        </Box>
    );
};

/** «לפי הצעת מחיר» in the lab: what to prepare, and the quote's PDF to download (owner 2026-11-23) */
export const LabQuoteBox: React.FC<{ j: SvcLab; canWork: boolean; onDone: () => void }> = ({ j, canWork, onDone }) => (j.quote ? (
    <Box sx={{ p: 1, borderRadius: '8px', bgcolor: V3.transferIn.bg, border: 1, borderColor: V3.transferIn.border, display: 'flex', flexDirection: 'column', gap: 0.5 }} data-testid="svc-lab-quote">
        <Typography sx={{ fontSize: 12.5, fontWeight: 600, color: V3.note.text }}>לפי הצעת מחיר{j.quote.prio_number ? ` ${j.quote.prio_number}` : ''}</Typography>
        {j.quote.description && <Typography sx={{ fontSize: 12.5, whiteSpace: 'pre-wrap' }}>{j.quote.description}</Typography>}
        <FileList files={j.quote.files} onChanged={onDone} />
        <QuotePdf q={j.quote} canWork={canWork} onDone={onDone} />
    </Box>
) : null);

/** «תעודת משלוח חתומה» of a visit (owner 2026-11-24): the files, and the upload for its technician / the owner / «יציאות לשטח» */
export const DeliveryNote: React.FC<{ v: SvcVisit; onDone: () => void }> = ({ v, onDone }) => {
    const files = (v.files || []).filter(f => f.kind === 'delivery');
    if (!files.length && !v.can_upload) return null;
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, alignItems: 'flex-start' }} data-testid="svc-delivery-note">
            <FileList files={files} onChanged={onDone} />
            {v.can_upload && <UploadButton label={files.length ? 'עוד תעודת משלוח' : 'תעודת משלוח חתומה'} accept={DELIVERY_ACCEPT} testId="svc-delivery-upload"
                upload={async f => { await api.svcVisitFileUpload(v.id, f); onDone(); }} />}
        </Box>
    );
};

const ROUTE_TITLE: Record<RouteKind, string> = { onsite: 'נדרשת הגעה ללקוח', lab: 'קבלה למעבדה', quote: 'הצעת מחיר' };
const ROUTE_WHAT: Record<RouteKind, string> = {
    onsite: 'כשאי אפשר לפתור מרחוק: הקריאה עוברת ל«הגעה ללקוח» ומחכה ב«יציאות לשטח» (גם בלי מטפל).',
    quote: 'הקריאה עוברת ל«הצעות מחיר» — «להכנה». מה שצריך כאן: מה מציעים; הסכום, ההכנה והשליחה — בלוח ההצעות.',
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
        <FormDialog title={t.state === 'lab' && kind === 'onsite' ? 'החזרה ללקוח — יציאה לשטח' : ROUTE_TITLE[kind]} docno={t.docno} testid="svc-route-dialog"
            busy={busy} onClose={onClose} onSave={save} saveTestid="svc-route-save">
            <Box data-testid="svc-routes">
                <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>{ROUTE_WHAT[kind]}</Typography>
                <RouteFields defs={ROUTE_FIELDS[kind]} f={f} setF={setF} tried={tried} />
            </Box>
        </FormDialog>
    );
};

/** the route the ticket is on now as one compact card of the work zone (owner 2026-11-24, «Service Calls v3» §3.3); «פרטים…» opens
 *  the full records (`RoutePanels`) in a dialog — the same editor as before; the delivery note is uploaded right here */
export const RouteCard: React.FC<{ t: SvcTicketCard; onDetails: () => void; reload?: () => void }> = ({ t, onDetails, reload }) => {
    const v = t.state === 'onsite' ? t.visit : null, q = t.state === 'quote' ? t.quote : null, j = t.state === 'lab' ? t.lab : null;
    if (!v && !q && !j) return null;
    const when = v?.trip_date ? (v.trip_date === new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' }) ? 'היום' : d(v.trip_date)) : '';
    const notes = (v?.files || []).filter(f => f.kind === 'delivery').length;
    const [icon, title, sub] = v
        ? [<CarIcon key="i" sx={{ fontSize: 18 }} />, `יציאה ללקוח · ${v.status === 'pool' ? 'ממתינה ליציאה' : v.status === 'planned' ? `מתוכננת ${when}` : v.outcome_label || 'בוצעה'}${v.delivery ? ' · החזרת מכשיר' : ''}`,
            [v.address, v.technician, notes ? 'תעודת משלוח צורפה' : v.what].filter(Boolean).join(' · ')]
        : q ? [<QuoteIcon key="i" sx={{ fontSize: 18 }} />, `הצעת מחיר · ${q.step_label}`, [q.description, q.prio_number && `מספר ב-Priority ${q.prio_number}`].filter(Boolean).join(' · ')]
            : [<LabIcon key="i" sx={{ fontSize: 18 }} />, `מעבדה · ${j!.step_label}`, [j!.device && [j!.device.kind, j!.device.model].filter(Boolean).join(' '), j!.complaint].filter(Boolean).join(' · ')];
    return (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, p: 1.25, mb: 1.5, borderRadius: '10px', border: 1, borderColor: V3.route.border, bgcolor: V3.route.bg }} data-testid="svc-route-card">
            <Box sx={{ width: 32, height: 32, borderRadius: '8px', bgcolor: V3.route.tile, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{icon}</Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600 }}>{title}</Typography>
                {sub && <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>{sub}</Typography>}
            </Box>
            {v?.can_upload && reload && <UploadButton icon label="תעודת משלוח חתומה" accept={DELIVERY_ACCEPT} testId="svc-route-delivery-upload" upload={async f => { await api.svcVisitFileUpload(v.id, f); reload(); }} />}
            {v?.address && <Button size="small" variant="outlined" href={`https://waze.com/ul?q=${encodeURIComponent(v.address)}`} target="_blank" rel="noopener noreferrer" sx={{ flexShrink: 0 }}>ניווט</Button>}
            <Button size="small" color="inherit" onClick={onDetails} data-testid="svc-route-details" sx={{ flexShrink: 0 }}>פרטים…</Button>
        </Box>
    );
};

/** what the next step of a quote / a lab job does (the step keys of the API) — the description of its dialog */
const STEP_HINT: Record<string, string> = {
    sent: 'ההצעה נשלחה ללקוח מ-Priority — רושמים את מספר ההצעה ב-Priority, הסכום ועד מתי היא בתוקף (שבוע, אם לא בוחרים אחרת), ואפשר לצרף כאן את ה-PDF שלה.',
    approved: 'הקריאה עוברת למעבדה לבד, להכנה לפי ההצעה, וה-PDF נקרא מ-Priority.',
    declined: 'ההצעה נשמרת כ«נדחתה», ונפתחת הצעה חדשה ב«להכנה» עם הסיבה בהערות — למשל משהו זול יותר. מכשיר שבמעבדה נשאר שם.',
    expired: 'ההצעה עוברת ל«פג תוקף»; אפשר לשלוח אותה שוב.',
    waiting_parts: 'מחכים לחלק או לספק. ביום הצפי מגיעה תזכורת בפעמון.',
    returned: 'הלקוח אסף את המכשיר או שנשלח אליו — בלי טכנאי. אחרי זה סוגרים את הקריאה.',
    prepare: 'ההצעה חוזרת ל«להכנה» לתיקון לפני שליחה (נשארת בלוח ההצעות).',
};
const STEP_TITLE: Record<string, string> = {
    sent: 'ההצעה נשלחה ללקוח', approved: 'הלקוח אישר את ההצעה', declined: 'הלקוח דחה את ההצעה', expired: 'ההצעה פגה',
    prepare: 'חזרה ל«להכנה»', waiting_parts: 'ממתין לחלקים / ספק', returned: 'המכשיר נאסף / נשלח ללקוח',
};
const STEP_REQUIRED: Record<string, string[]> = { sent: ['prio_number'], declined: ['decline_reason'], waiting_parts: ['part'], returned: ['returned_to'] };
const STEP_LABEL: Record<string, string> = { prio_number: 'מספר ההצעה ב-Priority', decline_reason: 'למה נדחתה', part: 'למה מחכים (חלק / ספק)', returned_to: 'למי הוחזר' };
const stepMissing = (step: string, f: Record<string, string>) => (STEP_REQUIRED[step] || []).filter(k => !(f[k] || '').trim()).map(k => STEP_LABEL[k]);
const QUOTE_MAIN: Record<string, string> = { prepare: 'sent', sent: 'approved', expired: 'sent' };

/** the fields a step asks for, inside its dialog */
const StepFields: React.FC<{ step: string; f: Record<string, string>; setF: (f: Record<string, string>) => void; tried: boolean }> = ({ step, f, setF, tried }) => {
    const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
    const req = (k: string, label: string, extra: object = {}) => {
        const err = tried && !(f[k] || '').trim();
        return <TextField size="small" required label={label} value={f[k] || ''} onChange={set(k)} error={err} helperText={err ? 'שדה חובה' : undefined} fullWidth {...extra} />;
    };
    if (step === 'sent') return <>
        {req('prio_number', 'מספר ההצעה ב-Priority', { inputProps: { dir: 'ltr', 'data-testid': 'svc-step-prio_number' } })}
        <Box sx={{ display: 'flex', gap: 1 }}>
            <TextField size="small" label="סכום לפני מע״מ (לדוחות)" value={f.amount || ''} onChange={set('amount')} inputProps={{ dir: 'ltr', 'data-testid': 'svc-step-amount' }} sx={{ flex: 1 }} />
            <TextField size="small" label="בתוקף עד" type="date" value={f.valid_until || ''} onChange={set('valid_until')} InputLabelProps={{ shrink: true }}
                inputProps={{ 'data-testid': 'svc-step-valid_until' }} helperText="שבוע מהיום, אם לא בוחרים אחרת" sx={{ flex: 1 }} />
        </Box>
    </>;
    if (step === 'approved' || step === 'declined') return <>
        <Box sx={{ display: 'flex', gap: 1 }}>
            <TextField size="small" label="מי ענה" value={f.answer_by || ''} onChange={set('answer_by')} sx={{ flex: 1 }} />
            <TextField size="small" label="איך" value={f.answer_how || ''} onChange={set('answer_how')} placeholder="מייל / טלפון / חתימה" sx={{ flex: 1 }} />
        </Box>
        {step === 'declined' && req('decline_reason', 'למה נדחתה', { multiline: true, minRows: 2 })}
    </>;
    if (step === 'waiting_parts') return <>{req('part', 'למה מחכים (חלק / ספק)')}<TextField size="small" label="צפי הגעה" type="date" value={f.part_eta || ''} onChange={set('part_eta')} InputLabelProps={{ shrink: true }} /></>;
    if (step === 'returned') return <>
        {req('returned_to', 'למי הוחזר')}
        <TextField select size="small" label="איך" value={f.return_how || ''} onChange={set('return_how')}>
            {['איסוף ע״י הלקוח', 'משלוח'].map(x => <MenuItem key={x} value={x}>{x}</MenuItem>)}
        </TextField>
    </>;
    return null;
};

/** «PDF ההצעה» inside «ההצעה נשלחה ללקוח» (owner 2026-11-25): the file is chosen here and attached after the step is saved */
const QuotePdfPick: React.FC<{ q: SvcQuote; file: File | null; setFile: (f: File | null) => void }> = ({ q, file, setFile }) => {
    const { enqueueSnackbar } = useSnackbar();
    const ref = React.useRef<HTMLInputElement>(null);
    const has = (q.files || []).filter(f => f.kind === 'quote');
    const pick = (e: React.ChangeEvent<HTMLInputElement>) => {
        const f = e.target.files?.[0];
        e.target.value = '';
        if (!f) return;
        if (!/\.pdf$/i.test(f.name)) { enqueueSnackbar('רק קובץ PDF', { variant: 'warning' }); return; }
        if (f.size > 25 * 1024 * 1024) { enqueueSnackbar('הקובץ גדול מדי (עד 25MB)', { variant: 'error' }); return; }
        setFile(f);
    };
    return (
        <Box sx={{ border: '1px dashed #CFD8DC', borderRadius: '8px', p: 1.25, display: 'flex', flexDirection: 'column', gap: 0.75 }} data-testid="svc-step-pdf">
            <Typography sx={{ fontSize: 13, fontWeight: 600 }}>PDF ההצעה</Typography>
            {has.length > 0 && <Typography sx={{ fontSize: 12.5, color: SVC.ok }}>כבר מצורף: {has.map(f => f.name).join(', ')}</Typography>}
            <input ref={ref} type="file" hidden accept=".pdf,application/pdf" onChange={pick} data-testid="svc-step-pdf-input" />
            {file ? (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}>
                    <PdfIcon sx={{ fontSize: 18, color: '#D32F2F' }} />
                    <Typography noWrap sx={{ fontSize: 13.5, flex: 1, minWidth: 0 }} data-testid="svc-step-pdf-name"><bdi>{file.name}</bdi></Typography>
                    <Typography sx={{ fontSize: 12, color: SVC.hint, whiteSpace: 'nowrap' }}>{Math.max(1, Math.round(file.size / 1024))} KB</Typography>
                    <Tooltip title="הסרה"><IconButton size="small" aria-label="הסרת הקובץ" onClick={() => setFile(null)}><CloseIcon fontSize="small" /></IconButton></Tooltip>
                </Box>
            ) : (
                <Box><Button size="small" variant="outlined" color="inherit" startIcon={<AttachFileIcon />} onClick={() => ref.current?.click()} data-testid="svc-step-pdf-pick">
                    {has.length ? 'צירוף PDF נוסף' : 'צירוף PDF'}</Button></Box>
            )}
            <Typography sx={{ fontSize: 12, color: SVC.hint }}>לא חובה — הקובץ נשמר בפורטל עם ההצעה (ל-Priority וללקוח לא נשלח דבר); אפשר לצרף גם אחר כך.</Typography>
        </Box>
    );
};

/** the next steps of a quote — a button each; one that asks for details opens its dialog.
 *  `inline` (a board card, «Service Calls Boards» §12d): only the column's main steps — «סימון כנשלחה» / «אושרה» + «נדחתה» / «שליחה מחדש» */
const INLINE_STEPS: Record<string, string[]> = { prepare: ['sent'], sent: ['approved', 'declined'], expired: ['sent'] };
const INLINE_LABEL: Record<string, Record<string, string>> = { prepare: { sent: 'סימון כנשלחה' }, expired: { sent: 'שליחה מחדש' } };
const STEP_DONE: Record<string, string> = { sent: 'סומנה כנשלחה', approved: 'אושרה · הקריאה עברה למעבדה', declined: 'נדחתה · נפתחה הצעה חדשה ב«להכנה»', expired: 'פג תוקף', prepare: 'חזרה ל«להכנה»' };
const weekAhead = () => { const x = new Date(); x.setDate(x.getDate() + 7); return x.toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' }); };
export const QuoteSteps: React.FC<{ q: SvcQuote; steps: Record<string, string>; onDone: () => void; inline?: boolean }> = ({ q, steps, onDone, inline }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState('');
    const [f, setF] = useState<Record<string, string>>({});
    const [tried, setTried] = useState(false);
    const [busy, setBusy] = useState(false);
    const [pdf, setPdf] = useState<File | null>(null);
    if (!q.next.length) return null;
    const open = (s: string) => {
        setStep(s); setTried(false); setPdf(null);
        // «נשלחה»: «בתוקף עד» a week from today unless changed (owner 2026-11-25); the number and the amount typed before
        setF(s === 'sent' ? { prio_number: q.prio_number || '', amount: q.amount != null ? String(q.amount) : '', valid_until: weekAhead() } : {});
    };
    const save = async () => {
        setTried(true);
        const miss = stepMissing(step, f);
        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
        setBusy(true);
        const body = Object.fromEntries(Object.entries(f).filter(([, v]) => v.trim() !== ''));
        try { await api.svcQuoteStep(q.id, { step, ...body }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); setBusy(false); return; }
        let attached = false;
        if (step === 'sent' && pdf) {      // the step is saved first; a failed upload says so and leaves the quote «נשלחה»
            try { await api.svcQuoteFileUpload(q.id, 'quote', pdf); attached = true; }
            catch (e) { enqueueSnackbar(`ההצעה סומנה כנשלחה, אבל ה-PDF לא צורף: ${apiErrorText(e, 'ההעלאה נכשלה')}`, { variant: 'warning', autoHideDuration: 10000 }); }
        }
        enqueueSnackbar(`${STEP_DONE[step] || 'נשמר'}${attached ? ' · ה-PDF צורף' : ''}`, { variant: 'success' });
        setStep(''); setPdf(null); setBusy(false); onDone();
    };
    const order = inline ? q.next.filter(s => (INLINE_STEPS[q.step] || []).includes(s))
        : [...q.next].sort((a, b) => Number(b === QUOTE_MAIN[q.step]) - Number(a === QUOTE_MAIN[q.step]));
    const look = (s: string) => (s === 'approved' ? { variant: 'contained' as const, color: 'success' as const }
        : s === 'declined' ? { variant: 'outlined' as const, color: 'error' as const }
            : s === QUOTE_MAIN[q.step] ? { variant: inline ? 'outlined' as const : 'contained' as const, color: 'primary' as const } : { variant: 'outlined' as const, color: 'inherit' as const });
    return (
        <>
            <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }} onClick={e => e.stopPropagation()}>
                {order.map(s => (
                    <Button key={s} size="small" {...look(s)} onClick={() => open(s)} data-testid={`svc-quote-step-${s}`}
                        sx={inline ? { borderRadius: '14px', minHeight: 28, py: 0, px: 1.5, fontSize: 12.5 } : undefined}>{(INLINE_LABEL[q.step] || {})[s] || steps[s]}</Button>
                ))}
            </Box>
            <SvcActionDialog open={!!step} title={STEP_TITLE[step] || steps[step] || ''} docno={q.ticket?.docno} description={STEP_HINT[step]} confirm="שמירה"
                tone={step === 'approved' ? 'success' : 'primary'} busy={busy} onConfirm={save} onClose={() => setStep('')} testid="svc-quote-step-dialog">
                <StepFields step={step} f={f} setF={setF} tried={tried} />
                {step === 'sent' && <QuotePdfPick q={q} file={pdf} setFile={setPdf} />}
            </SvcActionDialog>
        </>
    );
};

const LAB_OPEN = ['received', 'diagnosis', 'waiting_parts', 'external', 'ready'];
/** «← השלב הבא» of a board card: the optional steps go back to the work («הכנה / תיקון»), the work — to «מוכן להחזרה» */
const LAB_NEXT: Record<string, string> = { received: 'diagnosis', diagnosis: 'ready', waiting_parts: 'diagnosis', external: 'diagnosis' };

/** the lab job's step — any step, also back (owner 2026-11-24); «החזרה ללקוח…» → «יציאות לשטח»; «נאסף / נשלח…» — no technician.
 *  `compact`: «החזרה ללקוח…» only when the device is ready — before that it is in «עוד».
 *  `next` (a board card, «Service Calls Boards» §12c): only the small pill «← {the next step}» (on «מוכן להחזרה» — «החזרה ללקוח…») */
export const LabSteps: React.FC<{ j: SvcLab; steps: Record<string, string>; ticket?: { docno: string; version?: number }; onDone: () => void; compact?: boolean; next?: boolean }> = ({ j, steps, ticket, onDone, compact, next }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState('');
    const [f, setF] = useState<Record<string, string>>({});
    const [tried, setTried] = useState(false);
    const [busy, setBusy] = useState(false);
    const [deliver, setDeliver] = useState(false);
    if (!j.open) return null;
    const go = async (s: string, data: Record<string, string> = {}) => {
        setTried(true);
        const miss = stepMissing(s, data);
        if (miss.length) { enqueueSnackbar(`חסר שדה חובה: «${miss.join('», «')}»`, { variant: 'warning' }); return; }
        setBusy(true);
        try {
            await api.svcLabStep(j.id, { step: s, ...data }); setStep(''); onDone();
            // owner 2026-11-25: who starts «הכנה / תיקון» takes the ticket — «בטיפול»
            if (s === 'diagnosis' && j.step !== 'diagnosis') enqueueSnackbar(`«${steps.diagnosis || 'הכנה / תיקון'}» · הקריאה עברה אליך (בטיפול)`, { variant: 'success' });
        }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const open = (s: string) => { setStep(s); setTried(false); setF({}); };
    const dialogs = <>
        <SvcActionDialog open={!!step} title={STEP_TITLE[step] || ''} docno={ticket?.docno || j.ticket?.docno} description={STEP_HINT[step]} confirm="שמירה"
            busy={busy} onConfirm={() => go(step, f)} onClose={() => setStep('')} testid="svc-lab-step-dialog">
            <StepFields step={step} f={f} setF={setF} tried={tried} />
        </SvcActionDialog>
        {ticket && <MoveDialog to={deliver ? 'onsite' : null} docno={ticket.docno} version={ticket.version} title="החזרה ללקוח — יציאה לשטח"
            prefill={{ what: `${DELIVERY_WHAT}${j.quote?.prio_number ? ` (לפי הצעת מחיר ${j.quote.prio_number})` : ''}` }}
            onClose={() => setDeliver(false)} onDone={onDone} />}
    </>;
    if (next) {
        const nx = LAB_NEXT[j.step] || '';
        const pill = { borderRadius: '14px', minHeight: 26, py: 0, px: 1.25, fontSize: 12.5, fontWeight: 500, whiteSpace: 'nowrap' };
        return (
            <Box onClick={e => e.stopPropagation()} sx={{ display: 'flex' }}>
                {nx ? <Button size="small" variant="outlined" sx={pill} data-testid="svc-lab-next" onClick={() => (nx === 'waiting_parts' ? open(nx) : go(nx))}>← {steps[nx] || nx}</Button>
                    : ticket ? <Button size="small" variant="contained" sx={pill} data-testid="svc-lab-deliver" onClick={() => setDeliver(true)}>החזרה ללקוח…</Button> : null}
                {dialogs}
            </Box>
        );
    }
    return (
        <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
            <TextField select size="small" label="שלב" value={LAB_OPEN.includes(j.step) ? j.step : ''} sx={{ minWidth: 130, '& .MuiSelect-select': { py: 0.75, fontSize: 13.5 } }}
                SelectProps={{ SelectDisplayProps: { 'data-testid': 'svc-lab-step' } as React.HTMLAttributes<HTMLDivElement> }}
                onChange={e => { const s = e.target.value; if (s === j.step) return; if (s === 'waiting_parts') open(s); else go(s); }}>
                {LAB_OPEN.map(s => <MenuItem key={s} value={s}>{steps[s] || s}</MenuItem>)}
            </TextField>
            {ticket && (!compact || j.step === 'ready') && <Button size="small" variant={j.step === 'ready' ? 'contained' : 'outlined'} onClick={() => setDeliver(true)} data-testid="svc-lab-deliver">החזרה ללקוח…</Button>}
            <Button size="small" color="inherit" onClick={() => open('returned')} data-testid="svc-lab-returned">נאסף / נשלח…</Button>
            {dialogs}
        </Box>
    );
};

/** label: value rows of a record (the look of «פרטי הקריאה»); empty values are left out */
export const Facts: React.FC<{ rows: [string, React.ReactNode][] }> = ({ rows }) => {
    const shown = rows.filter(([, v]) => v !== null && v !== undefined && v !== '' && v !== false);
    if (!shown.length) return null;
    return (
        <Box sx={{ display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.5 }}>
            {shown.map(([l, v]) => (
                <React.Fragment key={l}>
                    <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{l}</Typography>
                    <Typography component="div" sx={{ fontSize: 13.5, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{v}</Typography>
                </React.Fragment>
            ))}
        </Box>
    );
};

/** one record of «פרטים…»: the icon tile, the title and its step, the facts, the actions */
const RecordBox: React.FC<{ icon: React.ReactNode; title: string; chip: string; extra?: React.ReactNode; children: React.ReactNode; actions?: React.ReactNode }> = ({ icon, title, chip, extra, children, actions }) => (
    <Box sx={{ border: 1, borderColor: V3.route.border, borderRadius: '10px', overflow: 'hidden' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.5, py: 1, bgcolor: V3.route.bg, borderBottom: 1, borderColor: V3.route.border }}>
            <Box sx={{ width: 28, height: 28, borderRadius: '8px', bgcolor: V3.route.tile, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{icon}</Box>
            <Typography sx={{ fontSize: 14.5, fontWeight: 600 }}>{title}</Typography>
            <Chip size="small" label={chip} sx={{ bgcolor: V3.urlChip.bg, color: V3.urlChip.fg, fontWeight: 600 }} />
            {extra}
        </Box>
        <Box sx={{ p: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>{children}</Box>
        {actions && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', px: 1.5, py: 0.75, borderTop: 1, borderColor: SVC.rowLine }}>{actions}</Box>}
    </Box>
);

/** The current route records in the card («פרטים…» of the route card) */
export const RoutePanels: React.FC<{ t: SvcTicketCard; reload: () => void }> = ({ t, reload }) => {
    const { user } = useAuth();
    const [edit, setEdit] = useState<{ kind: RouteKind; rec: SvcVisit | SvcQuote | SvcLab } | null>(null);
    const v = t.visit, q = t.quote, j = t.lab;
    if (!v && !q && !j) return null;
    const canField = checkPermission(user, 'service_calls.field', 'write');
    const editBtn = (kind: RouteKind, rec: SvcVisit | SvcQuote | SvcLab) => <Button size="small" color="inherit" onClick={() => setEdit({ kind, rec })} data-testid={`svc-edit-${kind}`}>עריכה</Button>;
    const visitBack = t.state === 'onsite' && (canField || t.can_assign) && v && v.status !== 'done';
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }} data-testid="svc-route-panels">
            <Box><PathLine path={t.route_path} /></Box>
            {v && <RecordBox icon={<CarIcon sx={{ fontSize: 16 }} />} title="הגעה ללקוח" chip={v.status === 'pool' ? 'ממתינה ליציאה' : v.status === 'planned' ? `מתוכננת ${d(v.trip_date)}` : v.outcome_label || 'בוצעה'}
                extra={v.delivery ? <Chip size="small" variant="outlined" color="warning" label="החזרת מכשיר" /> : undefined}
                actions={(v.can_edit || visitBack) ? <>{v.can_edit && editBtn('onsite', v)}{visitBack && <BackButton kind="onsite" id={v.id} onDone={reload} />}</> : undefined}>
                <Facts rows={[['כתובת', v.address], ['מה לעשות', v.what], ['מה לקחת', v.bring], ['טכנאי', v.technician], ['סיכום', v.outcome_note], ['הערות', v.notes]]} />
                <DeliveryNote v={v} onDone={reload} />
            </RecordBox>}
            {q && <RecordBox icon={<QuoteIcon sx={{ fontSize: 16 }} />} title="הצעת מחיר" chip={q.step_label}
                actions={q.can_edit && q.open ? <>{editBtn('quote', q)}{t.state === 'quote' && <BackButton kind="quote" id={q.id} onDone={reload} />}</> : undefined}>
                <Facts rows={[['מה מציעים', q.description], ['סכום', q.amount != null ? `₪${q.amount.toLocaleString('he-IL')}` : null], ['מספר ב-Priority', q.prio_number],
                    ['בתוקף עד', q.valid_until && d(q.valid_until)], ['תשובה', q.answer_by && `${q.answer_by}${q.answer_how ? ` (${q.answer_how})` : ''}`], ['סיבת דחייה', q.decline_reason], ['הערות', q.notes]]} />
                <FileList files={q.files || []} onChanged={reload} showKind />
                {q.can_edit && q.step !== 'prepare' && q.step !== 'cancelled' && <QuotePdf q={q} canWork={!!q.can_edit} onDone={reload} />}
                {q.can_edit && q.step === 'approved' && <Box><UploadButton label="אישור הלקוח" accept={QUOTE_OK_ACCEPT} upload={async f => { await api.svcQuoteFileUpload(q.id, 'quote_ok', f); reload(); }} /></Box>}
                {q.can_edit && <QuoteSteps q={{ ...q, ticket: q.ticket || { docno: t.docno } as SvcTicketBrief }} steps={t.quote_steps} onDone={reload} />}
            </RecordBox>}
            {j && <RecordBox icon={<LabIcon sx={{ fontSize: 16 }} />} title="מעבדה" chip={j.step_label} extra={<Box sx={{ flex: 1, display: 'flex', justifyContent: 'flex-end' }}><ReceiptButton jobId={j.id} icon /></Box>}
                actions={j.can_edit && j.open ? <>{editBtn('lab', j)}{t.state === 'lab' && <BackButton kind="lab" id={j.id} onDone={reload} />}</> : undefined}>
                <Facts rows={[['מכשיר', j.device && [j.device.kind, j.device.model, j.device.serial].filter(Boolean).join(' · ')],
                    ['התקבל', `${d(j.received_at)}${j.received_items ? ` · ${j.received_items}` : ''}`], ['התקלה', j.complaint],
                    ['חלק', j.part && `${j.part}${j.part_eta ? ` · צפי ${d(j.part_eta)}` : ''}`], ['הוחזר', j.returned_at && `${d(j.returned_at)} · ${j.returned_to || ''}`], ['הערות', j.notes]]} />
                <LabQuoteBox j={j} canWork={!!j.can_edit} onDone={reload} />
                {j.can_edit && <LabSteps j={j} steps={t.lab_steps} ticket={t.state === 'lab' ? { docno: t.docno, version: t.version } : undefined} onDone={reload} />}
            </RecordBox>}
            <RouteHistory t={t} />
            <RouteEditDialog kind={edit?.kind || 'onsite'} rec={edit?.rec || null} docno={t.docno} onClose={() => setEdit(null)} onSaved={reload} />
        </Box>
    );
};

const HISTORY_KIND: Record<string, string> = { onsite: 'יציאה', quote: 'הצעת מחיר', lab: 'מעבדה' };
/** the earlier route records of the ticket (owner 2026-11-25: «פרטים» shows its history) — a declined quote, an earlier visit, … */
const RouteHistory: React.FC<{ t: SvcTicketCard }> = ({ t }) => (t.route_history?.length ? (
    <Box data-testid="svc-route-history">
        <Typography sx={{ fontSize: 13, fontWeight: 600, color: 'text.secondary', mb: 0.5 }}>קודם בקריאה הזאת</Typography>
        {t.route_history.map(r => (
            <Box key={`${r.kind}${r.id}`} sx={{ display: 'flex', gap: 1, alignItems: 'baseline', py: 0.5, borderTop: 1, borderColor: SVC.rowLine, fontSize: 13 }}>
                <Typography component="span" sx={{ fontSize: 12.5, color: SVC.hint, whiteSpace: 'nowrap' }}>{d(r.at)}</Typography>
                <Typography component="span" sx={{ fontSize: 13, fontWeight: 600, whiteSpace: 'nowrap' }}>{HISTORY_KIND[r.kind]}</Typography>
                <Chip size="small" label={r.step} sx={{ height: 20, fontSize: 11.5 }} />
                <Typography component="span" sx={{ fontSize: 13, color: 'text.secondary', minWidth: 0, overflowWrap: 'anywhere' }}>{r.text}</Typography>
            </Box>
        ))}
        <Typography sx={{ fontSize: 12, color: SVC.hint, mt: 0.5 }}>כל השינויים — בלשונית «ציר זמן» של הקריאה.</Typography>
    </Box>
) : null);

/** «פרטים…» from the boards (owner 2026-11-25: on every stage) — the ticket's route records and their history, as in the ticket */
export const RouteDetailsDialog: React.FC<{ docno: string | null; onClose: () => void; onChanged?: () => void }> = ({ docno, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [tick, setTick] = useState(0);
    React.useEffect(() => { setT(null); }, [docno]);
    React.useEffect(() => {
        if (!docno) return;
        api.svcTicket(docno).then(setT).catch(e => { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }); onClose(); });
    }, [docno, tick]);     // eslint-disable-line react-hooks/exhaustive-deps
    const load = () => setTick(x => x + 1);
    if (!docno) return null;
    return (
        <Dialog open onClose={onClose} fullWidth maxWidth="sm" slotProps={{ paper: { sx: { borderRadius: '12px' } } }} data-testid="svc-route-details-dialog">
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Typography component="span" sx={{ fontSize: 17, fontWeight: 600, flex: 1 }}>הגעה ללקוח / מעבדה / הצעת מחיר</Typography>
                <Typography component="span" sx={{ fontFamily: SVC.mono, fontSize: 12.5, color: 'text.secondary' }}><bdi dir="ltr">{docno}</bdi></Typography>
                <IconButton size="small" aria-label="סגירה" onClick={onClose}><CloseIcon fontSize="small" /></IconButton>
            </DialogTitle>
            <DialogContent>
                {t ? <RoutePanels t={t} reload={() => { load(); onChanged?.(); }} /> : <Typography sx={{ fontSize: 13.5, color: 'text.secondary', py: 2 }}>טוען…</Typography>}
            </DialogContent>
        </Dialog>
    );
};
