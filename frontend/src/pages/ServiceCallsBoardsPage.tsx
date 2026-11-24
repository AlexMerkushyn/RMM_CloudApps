/**
 * «קריאות שירות» — the boards of the special routes (CONCEPT.md §6, stage 2a): «יציאות לשטח» (the pool and planning a trip),
 * «היציאה שלי» (the technician's day, phone-friendly), «מעבדה» and «הצעות מחיר». Backend: routers/service_calls.py.
 * Owner 2026-11-23:
 * - «יציאות לשטח» only with its permission `service_calls.field` (read: the board; write: planning, editing, «החזרה לתור»);
 *   2026-11-24: «מעבדה» (`service_calls.lab`) and «הצעות מחיר» (`service_calls.quotes`) the same way;
 * - a ticket opens in the side panel on the same page (`?t=`), not in the queue;
 * - several are chosen and go back to the queue («החזרה לתור»), on every board; what was typed is editable;
 * - a ticket is on one board at a time (the server shows a record only while its ticket is in that state);
 * - the way a ticket went («הצעת מחיר ← מעבדה ← יציאה») is one small line; the lab shows the quote it prepares by, with its PDF.
 * Owner 2026-11-24: every record «העברה ל…» any other stage (`MoveMenu`); a planned visit «ביטול תכנון»; «החזרה ללקוח…» from the lab
 * is a visit «החזרת מכשיר», and in «היציאה שלי» the technician closes the ticket with a summary he edits («נמסר ללקוח»); choosing who
 * goes out gives him the ticket («משויכת», the server) and he uploads the signed delivery note («תעודת משלוח חתומה»).
 * The look of the «Service Calls v3» ticket page (owner 2026-11-24): cards in the module's frame, the ticket panel docked beside the
 * board from 1200px (`PeekLayout`), a row opens the ticket, a record's actions in «עוד» (⋮), a step's details in a dialog, few hover hints.
 */
import React, { useCallback, useContext, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Box, Button, Checkbox, Chip, CircularProgress, InputAdornment, MenuItem, Paper, Tab, Tabs, TextField, Typography, Tooltip } from '@mui/material';
import { Navigation as NavIcon, Phone as PhoneIcon, Place as PlaceIcon, Search as SearchIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { ReceiptButton } from '../components/ServiceCalls/SvcReceipt';
import type { SvcLab, SvcQuote, SvcTicketBrief, SvcVisit } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { DeliveryNote, Facts, LabQuoteBox, LabSteps, MoveMenu, PathLine, QuotePdf, QuoteSteps, RouteEditDialog, type RouteKind, type RowAction } from '../components/ServiceCalls/SvcRoutes';
import { FileList } from '../components/ServiceCalls/SvcFiles';
import { SvcActionDialog } from '../components/ServiceCalls/SvcActionDialog';
import { PeekLayout } from '../components/ServiceCalls/SvcTicketPeek';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { DocLink } from '../components/ServiceCalls/SvcDocLink';
import { SVC, V3, cardSx } from '../components/ServiceCalls/svcStyle';

const d = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const daysSince = (v?: string | null) => (v ? Math.floor((Date.now() - new Date(v).getTime()) / 86400000) : 0);
const hours = (min: number) => (min ? `~${Math.round(min / 6) / 10} ש׳` : '');
const stop = (e: React.SyntheticEvent) => e.stopPropagation();

/** opens a ticket in the side panel of this page (owner 2026-11-23) */
const PeekCtx = React.createContext<(docno: string) => void>(() => undefined);

/** the ticket of a record: VIP, the number (opens the side panel), the customer, the way it went; the subject under it */
const TicketHead: React.FC<{ tk?: SvcTicketBrief; subject?: boolean }> = ({ tk, subject = true }) => {
    const open = useContext(PeekCtx);
    if (!tk) return null;
    return (
        <Box sx={{ minWidth: 0 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', columnGap: 0.75, rowGap: 0.25, minWidth: 0 }}>
                {tk.vip && <Tooltip title="קריאת VIP"><StarIcon sx={{ fontSize: 16, color: '#FFB300', flexShrink: 0 }} /></Tooltip>}
                <DocLink docno={tk.docno} onOpen={open} testid="svc-board-open" />
                <Typography noWrap sx={{ fontSize: 14, fontWeight: 600, minWidth: 0, maxWidth: '100%' }}>{tk.company || '—'}</Typography>
                <PathLine path={tk.path} />
            </Box>
            {subject && tk.details && <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>{tk.details}</Typography>}
        </Box>
    );
};

type MetaItem = string | null | undefined | false | { text: string; bad: boolean };
/** small grey facts separated by « · »; a late one in red */
const MetaLine: React.FC<{ items: MetaItem[] }> = ({ items }) => {
    const shown = items.filter(Boolean) as (string | { text: string; bad: boolean })[];
    if (!shown.length) return null;
    return (
        <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>
            {shown.map((x, i) => <React.Fragment key={i}>{i ? ' · ' : ''}{typeof x === 'string' ? x : <Box component="span" sx={{ color: x.bad ? SVC.bad : SVC.hint, fontWeight: x.bad ? 600 : 400 }}>{x.text}</Box>}</React.Fragment>)}
        </Typography>
    );
};

/** a block of a board in the module's card: title, count, what sits on its left */
const Section: React.FC<{ title: string; count?: number; right?: React.ReactNode; children: React.ReactNode; testid?: string }> = ({ title, count, right, children, testid }) => (
    <Paper variant="outlined" sx={{ ...cardSx, overflow: 'hidden' }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', px: 2, py: 1.25, borderBottom: 1, borderColor: SVC.border }}>
            <Typography sx={{ fontSize: 15, fontWeight: 600 }}>{title}</Typography>
            {count !== undefined && <Count n={count} />}
            <Box sx={{ flex: 1 }} />
            {right}
        </Box>
        {children}
    </Paper>
);
const Count: React.FC<{ n: number }> = ({ n }) => (
    <Box component="span" sx={{ minWidth: 22, height: 20, px: 0.75, borderRadius: '10px', bgcolor: SVC.sky, color: '#0277BD', fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}>{n}</Box>
);
/** an empty block — one dashed line */
const Empty: React.FC<{ text: string }> = ({ text }) => (
    <Box sx={{ m: 1.5, px: 1.5, py: 1.25, border: '1px dashed', borderColor: '#CFD8DC', borderRadius: '10px', color: SVC.hint, fontSize: 13.5 }}>{text}</Box>
);
/** «צפייה בלבד» — a quiet line, not an alert */
const ReadOnly: React.FC<{ text: string }> = ({ text }) => (
    <Box sx={{ px: 1.5, py: 1, borderRadius: '10px', bgcolor: SVC.elevated, color: 'text.secondary', fontSize: 13.5 }}>{text}</Box>
);
/** the place of a visit in the trip */
const Order: React.FC<{ n: number; on?: boolean; done?: boolean }> = ({ n, on, done }) => (
    <Box sx={{ width: 26, height: 26, borderRadius: '50%', flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 700,
        bgcolor: done ? '#E3F8EC' : on ? 'primary.main' : V3.route.tile, color: done ? SVC.ok : '#fff' }}>{n}</Box>
);

/** «החזרה לתור» for the chosen records of a board */
const BackSelected: React.FC<{ kind: RouteKind; ids: number[]; onDone: () => void }> = ({ kind, ids, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <Button size="small" variant="outlined" color="inherit" disabled={!ids.length} data-testid={`svc-back-selected-${kind}`} onClick={async () => {
            try {
                const r = await api.svcRoutesBack(kind, ids);
                if (r.done.length) enqueueSnackbar(`הוחזרו לתור: ${r.done.length}`, { variant: 'success' });
                if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning', autoHideDuration: 10000 });
                onDone();
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
        }}>החזרה לתור{ids.length ? ` (${ids.length})` : ''}</Button>
    );
};

const DeliveryChip: React.FC<{ v: SvcVisit }> = ({ v }) => (v.delivery ? <Chip size="small" variant="outlined" color="warning" label="החזרת מכשיר" data-testid="svc-delivery" /> : null);
const DELIVERED = 'המכשיר נמסר ללקוח.';

/** a row of a board that opens its ticket beside the board */
const Row: React.FC<{ docno?: string; first: boolean; testid: string; children: React.ReactNode; selected?: boolean }> = ({ docno, first, testid, children, selected }) => {
    const open = useContext(PeekCtx);
    return (
        <Box onClick={() => docno && open(docno)} data-testid={testid}
            sx={{ display: 'flex', gap: 1.25, alignItems: 'flex-start', px: 2, py: 1.25, borderTop: first ? 0 : 1, borderColor: SVC.rowLine, cursor: 'pointer',
                bgcolor: selected ? SVC.sky : 'transparent', '&:hover': { bgcolor: selected ? SVC.sky : SVC.elevated } }}>
            {children}
        </Box>
    );
};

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
    const unplan = async (v: SvcVisit) => {
        try { await api.svcVisit(v.id, 'unplan'); enqueueSnackbar('הביקור חזר לממתינות', { variant: 'success' }); load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const actions = (v: SvcVisit): RowAction[] => [
        ...(v.can_edit ? [{ label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(v) }] : []),
        ...(data.can_write && v.status === 'planned' ? [{ label: 'ביטול תכנון', testid: 'svc-unplan', onClick: () => unplan(v) }] : []),
    ];
    const groups: { name: string; rows: SvcVisit[] }[] = [];
    for (const v of data.planned) {
        const g = groups.find(x => x.name === (v.technician || '—'));
        if (g) g.rows.push(v); else groups.push({ name: v.technician || '—', rows: [v] });
    }
    const dayField = <TextField size="small" type="date" label="תאריך" value={day || data.day} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ width: 160 }} />;
    const visitBody = (v: SvcVisit) => (
        <Box sx={{ flex: 1, minWidth: 0 }}>
            <TicketHead tk={v.ticket} />
            <Typography sx={{ fontSize: 13.5, mt: 0.5, display: 'flex', alignItems: 'center', gap: 0.5 }}><PlaceIcon sx={{ fontSize: 15, color: SVC.hint }} />{v.address || '—'}</Typography>
            {v.what && <Typography sx={{ fontSize: 13, color: 'text.secondary', overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>{v.what}</Typography>}
            <MetaLine items={[v.duration_min ? `${v.duration_min} דק׳` : null, v.window, v.due_date ? { text: `עד ${d(v.due_date)}`, bad: v.due_date < todayIso() } : null,
                v.bring ? `לקחת: ${v.bring}` : null, v.status === 'pool' ? v.outcome_note : null]} />
            {(v.files || []).length > 0 && <Box onClick={stop}><FileList files={(v.files || []).filter(f => f.kind === 'delivery')} onChanged={load} /></Box>}
        </Box>
    );
    return (
        <Box data-testid="svc-field" sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            {data.can_write ? (
                <Paper variant="outlined" sx={{ ...cardSx, p: 1.5, display: 'flex', gap: 1.25, flexWrap: 'wrap', alignItems: 'center', position: 'sticky', top: 8, zIndex: 2 }}>
                    <Box sx={{ flex: '1 1 200px', minWidth: 0 }}>
                        <Typography sx={{ fontSize: 15, fontWeight: 600 }}>תכנון יציאה</Typography>
                        <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>מסמנים ביקורים בסדר היציאה — הקריאות משובצות לטכנאי שיוצא</Typography>
                    </Box>
                    {dayField}
                    <TextField select size="small" label="מי יוצא" value={target} onChange={e => setTech(e.target.value)} sx={{ minWidth: 170 }}>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <Typography sx={{ fontSize: 13, color: pick.length ? 'text.primary' : SVC.hint, minWidth: 90 }} data-testid="svc-plan-count">נבחרו {pick.length}{minutes ? ` · ${hours(minutes)}` : ''}</Typography>
                    <Button variant="contained" disabled={!pick.length} data-testid="svc-plan" onClick={async () => {
                        try { const r = await api.svcPlan({ day: day || data.day, user_id: target, visit_ids: pick }); enqueueSnackbar(`תוכננו ${r.planned} ביקורים`, { variant: 'success' }); setPick([]); load(); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'התכנון נכשל'), { variant: 'error' }); }
                    }}>תכנון</Button>
                    <BackSelected kind="onsite" ids={pick} onDone={() => { setPick([]); load(); }} />
                </Paper>
            ) : <ReadOnly text="צפייה בלבד — תכנון יציאות, עריכה ו«החזרה לתור» בהרשאה «יציאות לשטח» בעריכה." />}
            <Section title="ממתינות להגעה" count={data.pool.length} testid="svc-field-pool"
                right={<TextField size="small" placeholder="כתובת, עיר, לקוח, מספר" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 280 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />}>
                {pool.length === 0 && <Empty text={q ? 'לא נמצאו ביקורים לחיפוש הזה' : 'אין קריאות שמחכות ליציאה'} />}
                {pool.map((v, i) => {
                    const at = pick.indexOf(v.id);
                    return (
                        <Row key={v.id} docno={v.ticket?.docno} first={i === 0} testid="svc-pool-item" selected={at >= 0}>
                            {data.can_write && <Checkbox size="small" sx={{ p: 0.25, mt: 0.25 }} checked={at >= 0} onClick={stop}
                                onChange={e => setPick(e.target.checked ? [...pick, v.id] : pick.filter(x => x !== v.id))} inputProps={{ 'aria-label': `בחירת ${v.ticket?.docno}` }} />}
                            {at >= 0 && <Order n={at + 1} on />}
                            {visitBody(v)}
                            <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center', flexShrink: 0 }}>
                                <DeliveryChip v={v} />
                                <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={load} actions={actions(v)} canMove={data.can_write} />
                            </Box>
                        </Row>
                    );
                })}
            </Section>
            <Section title={`מתוכננות ל-${d(data.day)}`} count={data.planned.length} right={!data.can_write ? dayField : undefined} testid="svc-field-planned">
                {data.planned.length === 0 && <Empty text="אין ביקורים מתוכננים לתאריך הזה" />}
                {groups.map(g => (
                    <Box key={g.name}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', px: 2, py: 0.75, bgcolor: SVC.elevated, borderTop: 1, borderBottom: 1, borderColor: SVC.rowLine }}>
                            <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>{g.name}</Typography>
                            <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>{g.rows.length} ביקורים{hours(g.rows.reduce((a, v) => a + (v.duration_min || 0), 0)) ? ` · ${hours(g.rows.reduce((a, v) => a + (v.duration_min || 0), 0))}` : ''}</Typography>
                        </Box>
                        {g.rows.map((v, i) => (
                            <Row key={v.id} docno={v.ticket?.docno} first={i === 0} testid="svc-planned-item">
                                <Order n={v.order_no || i + 1} done={v.status === 'done'} />
                                {visitBody(v)}
                                <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center', flexShrink: 0 }}>
                                    {v.outcome_label && <Chip size="small" label={v.outcome_label} sx={{ bgcolor: '#E3F8EC', color: SVC.ok, fontWeight: 600 }} />}
                                    {!v.outcome_label && v.arrived_at && !v.left_at && <Chip size="small" label="באתר" sx={{ bgcolor: V3.transferIn.bg, color: V3.note.text, fontWeight: 600 }} />}
                                    <DeliveryChip v={v} />
                                    {v.status === 'planned' && <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={load} actions={actions(v)} canMove={data.can_write} />}
                                </Box>
                            </Row>
                        ))}
                    </Box>
                ))}
            </Section>
            <RouteEditDialog kind="onsite" rec={edit} onClose={() => setEdit(null)} onSaved={load} />
        </Box>
    );
};

const OUTCOME_HINT: Record<string, string> = {
    solved: 'הקריאה נסגרת. אפשר לצרף כאן את תעודת המשלוח החתומה.',
    again: 'הביקור נרשם, ויציאה חדשה מחכה ב«ממתינות להגעה».',
    lab: 'הקריאה עוברת ל«מעבדה» — המכשיר נלקח.',
    quote: 'הקריאה עוברת ל«הצעת מחיר»; ההערה היא מה מציעים.',
    not_done: 'הביקור חוזר ל«ממתינות להגעה» ומתוכנן מחדש.',
};

const MyDay: React.FC<{ tick: number }> = ({ tick }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ day: string; visits: SvcVisit[]; outcomes: Record<string, string> } | null>(null);
    const [form, setForm] = useState<{ id: number; outcome: string; note: string } | null>(null);
    const [busy, setBusy] = useState(false);
    const [edit, setEdit] = useState<SvcVisit | null>(null);
    const load = useCallback(() => api.svcMyField().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load, tick]);
    const act = async (fn: () => Promise<unknown>) => { try { await fn(); load(); window.dispatchEvent(new Event('svc-timer')); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const fv = form ? data.visits.find(v => v.id === form.id) : undefined;
    const need = !!form && (form.outcome === 'not_done' || form.outcome === 'again');
    const save = async () => {
        if (!form) return;
        if (need && !form.note.trim()) { enqueueSnackbar('חסר שדה חובה: «הערה» — למה', { variant: 'warning' }); return; }
        setBusy(true);
        await act(async () => { await api.svcVisitOutcome(form.id, form.outcome, form.note); setForm(null); });
        setBusy(false);
    };
    const total = data.visits.reduce((a, v) => a + (v.duration_min || 0), 0);
    return (
        <Box data-testid="svc-my-day" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, maxWidth: 820 }}>
            <Typography sx={{ fontSize: 15, fontWeight: 600 }}>היום · {data.visits.length} ביקורים{total ? ` · ${hours(total)}` : ''}</Typography>
            {data.visits.length === 0 && <Box sx={{ px: 1.5, py: 1.25, border: '1px dashed', borderColor: '#CFD8DC', borderRadius: '10px', color: SVC.hint, fontSize: 13.5 }}>אין לך יציאות מתוכננות להיום.</Box>}
            {data.visits.map(v => {
                const here = !!v.arrived_at && !v.left_at;
                const done = v.status === 'done';
                return (
                    <Paper key={v.id} variant="outlined" sx={{ ...cardSx, overflow: 'hidden' }} data-testid="svc-my-visit">
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, px: 2, py: 1.25, borderBottom: 1, borderColor: SVC.border }}>
                            <Order n={v.order_no || 0} done={done} />
                            <Box sx={{ flex: 1, minWidth: 0 }}><TicketHead tk={v.ticket} /></Box>
                            <DeliveryChip v={v} />
                            {done ? <Chip size="small" label={v.outcome_label || 'בוצע'} sx={{ bgcolor: '#E3F8EC', color: SVC.ok, fontWeight: 600 }} />
                                : here ? <Chip size="small" label="באתר" sx={{ bgcolor: V3.transferIn.bg, color: V3.note.text, fontWeight: 600 }} /> : null}
                            {v.can_edit && <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={load} canMove={false} actions={[{ label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(v) }]} />}
                        </Box>
                        <Box sx={{ px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                <PlaceIcon sx={{ fontSize: 18, color: SVC.hint }} />
                                <Typography sx={{ fontSize: 14.5, fontWeight: 500, flex: 1, minWidth: 160 }}>{v.address || '—'}</Typography>
                                {v.address && <Button size="small" variant="outlined" startIcon={<NavIcon />} href={`https://waze.com/ul?q=${encodeURIComponent(v.address)}`} target="_blank" rel="noopener noreferrer">ניווט</Button>}
                            </Box>
                            {(v.ticket?.contact_name || v.ticket?.contact_phone) && (
                                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                    <Typography sx={{ fontSize: 13.5, flex: 1 }}>{v.ticket?.contact_name || 'איש קשר'}</Typography>
                                    {v.ticket?.contact_phone && <Button size="small" variant="outlined" color="success" startIcon={<PhoneIcon />} href={`tel:${v.ticket.contact_phone}`}><bdi dir="ltr">{v.ticket.contact_phone}</bdi></Button>}
                                </Box>
                            )}
                            <Facts rows={[['מה לעשות', v.what], ['מה לקחת', v.bring], ['הלקוח במקום', v.window], ['משך משוער', v.duration_min ? `${v.duration_min} דק׳` : null], ['סיכום', done ? v.outcome_note : null]]} />
                            <DeliveryNote v={v} onDone={load} />
                        </Box>
                        {!done && (
                            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', px: 2, py: 1.25, bgcolor: SVC.elevated, borderTop: 1, borderColor: SVC.border }}>
                                {!v.arrived_at && <Button variant="contained" onClick={() => act(() => api.svcVisit(v.id, 'arrive'))}>הגעתי</Button>}
                                {here && <Button variant="outlined" onClick={() => act(() => api.svcVisit(v.id, 'leave'))}>יצאתי</Button>}
                                {v.delivery && <Button variant="contained" color="success" data-testid="svc-delivered" onClick={() => setForm({ id: v.id, outcome: 'solved', note: DELIVERED })}>נמסר — סגירת הקריאה…</Button>}
                                <Box sx={{ flex: 1 }} />
                                <Button color="inherit" onClick={() => setForm({ id: v.id, outcome: v.delivery ? 'not_done' : 'solved', note: '' })}>סיכום הביקור…</Button>
                            </Box>
                        )}
                    </Paper>
                );
            })}
            <SvcActionDialog open={!!form} title={fv?.delivery && form?.outcome === 'solved' ? 'נמסר ללקוח — סגירת הקריאה' : 'סיכום הביקור'} docno={fv?.ticket?.docno}
                description={form ? OUTCOME_HINT[form.outcome] : undefined} confirm={form?.outcome === 'solved' ? 'סגירת הקריאה' : 'שמירה'} tone={form?.outcome === 'solved' ? 'success' : 'primary'}
                busy={busy} onConfirm={save} onClose={() => setForm(null)} testid="svc-outcome-dialog">
                {form && <>
                    <TextField select size="small" label="סיכום" value={form.outcome} onChange={e => setForm({ ...form, outcome: e.target.value })} inputProps={{ 'data-testid': 'svc-outcome' }}>
                        {Object.entries(data.outcomes).map(([k, l]) => <MenuItem key={k} value={k}>{fv?.delivery && k === 'solved' ? 'נמסר ללקוח — הקריאה נסגרת' : l}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label={form.outcome === 'solved' ? 'סיכום (אפשר לשנות ולהוסיף)' : 'הערה'} multiline minRows={2} required={need} value={form.note}
                        onChange={e => setForm({ ...form, note: e.target.value })} inputProps={{ 'data-testid': 'svc-outcome-note' }} helperText={need ? 'שדה חובה — למה' : undefined} />
                    {form.outcome === 'solved' && fv && <DeliveryNote v={fv} onDone={load} />}
                </>}
            </SvcActionDialog>
            <RouteEditDialog kind="onsite" rec={edit} onClose={() => setEdit(null)} onSaved={load} />
        </Box>
    );
};

const LAB_COLS = ['received', 'diagnosis', 'waiting_parts', 'repair', 'ready'];

/** a column of a board: its title, the count (and the sum), the cards */
const Column: React.FC<{ title: string; count: number; extra?: string; children: React.ReactNode }> = ({ title, count, extra, children }) => (
    <Box sx={{ bgcolor: SVC.elevated, borderRadius: '12px', border: 1, borderColor: SVC.border, p: 1, display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, px: 0.5, pt: 0.25 }}>
            <Typography sx={{ fontSize: 14, fontWeight: 600 }}>{title}</Typography>
            <Count n={count} />
            {extra && <Typography sx={{ fontSize: 12.5, color: SVC.hint, flex: 1, textAlign: 'end' }}>{extra}</Typography>}
        </Box>
        {count === 0 && <Typography sx={{ fontSize: 12.5, color: SVC.hint, px: 0.5, pb: 0.5 }}>אין</Typography>}
        {children}
    </Box>
);

/** a card of a column — a click opens its ticket */
const BoardCard: React.FC<{ docno?: string; testid: string; selected?: boolean; children: React.ReactNode }> = ({ docno, testid, selected, children }) => {
    const open = useContext(PeekCtx);
    return (
        <Box onClick={() => docno && open(docno)} data-testid={testid}
            sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, p: 1.25, borderRadius: '10px', cursor: 'pointer', bgcolor: selected ? SVC.sky : 'background.paper',
                border: 1, borderColor: selected ? '#B3E5FC' : SVC.border, boxShadow: SVC.shadow, '&:hover': { borderColor: '#B3E5FC' } }}>
            {children}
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
    return (
        <Box data-testid="svc-lab" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
            {data.can_write
                ? <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Typography sx={{ fontSize: 13, color: SVC.hint, flex: 1 }}>{data.jobs.length} מכשירים במעבדה · «לפי הצעת מחיר» — מכינים לפי ההצעה שאושרה</Typography>
                    <BackSelected kind="lab" ids={pick} onDone={() => { setPick([]); load(); }} />
                </Box>
                : <ReadOnly text="צפייה בלבד — מעבר בין שלבים, עריכה ו«החזרה לתור» בהרשאה «מעבדה» בעריכה." />}
            <Box sx={{ display: 'grid', gap: 1.5, alignItems: 'start', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))' }}>
                {LAB_COLS.map(k => {
                    const jobs = data.jobs.filter(j => j.step === k);
                    return (
                        <Column key={k} title={data.steps[k] || k} count={jobs.length}>
                            {jobs.map(j => {
                                const days = daysSince(j.received_at);
                                return (
                                    <BoardCard key={j.id} docno={j.ticket?.docno} testid="svc-lab-item" selected={pick.includes(j.id)}>
                                        <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 0.5 }}>
                                            {data.can_write && <Checkbox size="small" sx={{ p: 0.25 }} checked={pick.includes(j.id)} onClick={stop} onChange={e => setPick(e.target.checked ? [...pick, j.id] : pick.filter(x => x !== j.id))} inputProps={{ 'aria-label': `בחירת ${j.ticket?.docno}` }} />}
                                            <Box sx={{ flex: 1, minWidth: 0 }}><TicketHead tk={j.ticket} subject={false} /></Box>
                                            <Box onClick={stop} sx={{ display: 'flex', flexShrink: 0 }}>
                                                <ReceiptButton jobId={j.id} icon />
                                                <MoveMenu from="lab" id={j.id} ticket={j.ticket} onDone={load} canMove={data.can_write} actions={data.can_write ? [{ label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(j) }] : []} />
                                            </Box>
                                        </Box>
                                        <Typography sx={{ fontSize: 13.5, fontWeight: 500 }}>{j.device ? [j.device.kind, j.device.model].filter(Boolean).join(' · ') || '—' : '—'}
                                            {j.device?.serial && <Box component="span" sx={{ fontFamily: SVC.mono, fontSize: 12, color: SVC.hint }}> <bdi dir="ltr">{j.device.serial}</bdi></Box>}</Typography>
                                        {j.complaint && <Typography sx={{ fontSize: 12.5, color: 'text.secondary', overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>{j.complaint}</Typography>}
                                        <MetaLine items={[{ text: days === 1 ? 'יום במעבדה' : `${days} ימים במעבדה`, bad: days > 7 }, j.part ? `חלק: ${j.part}${j.part_eta ? ` (צפי ${d(j.part_eta)})` : ''}` : null]} />
                                        <Box onClick={stop}><LabQuoteBox j={j} canWork={data.can_write} onDone={load} /></Box>
                                        {data.can_write && <Box onClick={stop} sx={{ pt: 0.25 }}><LabSteps j={j} steps={data.steps} ticket={j.ticket} onDone={load} compact /></Box>}
                                    </BoardCard>
                                );
                            })}
                        </Column>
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
    return (
        <Box data-testid="svc-quotes" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
            {data.can_write
                ? <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Typography sx={{ fontSize: 13, color: SVC.hint, flex: 1 }}>כשהלקוח מאשר — הקריאה עוברת למעבדה לבד. «החזרה לתור» מבטלת את ההצעה.</Typography>
                    <BackSelected kind="quote" ids={pick} onDone={() => { setPick([]); load(); }} />
                </Box>
                : <ReadOnly text="צפייה בלבד — שלבי ההצעה, עריכה, ה-PDF ו«החזרה לתור» בהרשאה «הצעות מחיר» בעריכה." />}
            <Box sx={{ display: 'grid', gap: 1.5, alignItems: 'start', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))' }}>
                {(['prepare', 'sent', 'expired'] as const).map(k => {
                    const qs = data.quotes.filter(q => q.step === k);
                    const sum = qs.reduce((a, q) => a + (q.amount || 0), 0);
                    return (
                        <Column key={k} title={data.steps[k]} count={qs.length} extra={sum ? `₪${sum.toLocaleString('he-IL')}` : undefined}>
                            {qs.map(q => {
                                const late = (q.step === 'prepare' && !!q.due_date && q.due_date < todayIso()) || (q.step === 'sent' && daysSince(q.sent_at) >= 3);
                                return (
                                    <BoardCard key={q.id} docno={q.ticket?.docno} testid="svc-quote-item" selected={pick.includes(q.id)}>
                                        <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 0.5 }}>
                                            {data.can_write && <Checkbox size="small" sx={{ p: 0.25 }} checked={pick.includes(q.id)} onClick={stop} onChange={e => setPick(e.target.checked ? [...pick, q.id] : pick.filter(x => x !== q.id))} inputProps={{ 'aria-label': `בחירת ${q.ticket?.docno}` }} />}
                                            <Box sx={{ flex: 1, minWidth: 0 }}><TicketHead tk={q.ticket} subject={false} /></Box>
                                            <Box onClick={stop} sx={{ flexShrink: 0 }}>
                                                <MoveMenu from="quote" id={q.id} ticket={q.ticket} onDone={load} canMove={data.can_write} actions={data.can_write ? [{ label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(q) }] : []} />
                                            </Box>
                                        </Box>
                                        <Typography sx={{ fontSize: 13.5, overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical' }}>{q.description || '—'}</Typography>
                                        {q.amount != null && <Typography sx={{ fontSize: 14, fontWeight: 600 }}>₪{q.amount.toLocaleString('he-IL')}</Typography>}
                                        <MetaLine items={q.step === 'prepare'
                                            ? [`מכין: ${q.preparer || '—'}`, q.due_date ? { text: `לשלוח עד ${d(q.due_date)}`, bad: late } : null, late ? { text: 'באיחור', bad: true } : null]
                                            : [`נשלחה ${d(q.sent_at)}`, q.prio_number, late ? { text: 'אין תשובה 3 ימים', bad: true } : null]} />
                                        <Box onClick={stop} sx={{ display: 'flex', flexDirection: 'column', gap: 0.75 }}>
                                            <FileList files={q.files || []} onChanged={load} />
                                            {q.step !== 'prepare' && <QuotePdf q={q} canWork={data.can_write} onDone={load} />}
                                            {data.can_write && <QuoteSteps q={q} steps={data.steps} onDone={load} />}
                                        </Box>
                                    </BoardCard>
                                );
                            })}
                        </Column>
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
    const peek = params.get('t');
    const [tick, setTick] = useState(0);
    const go = useCallback((next: Record<string, string | null>) => {
        setParams(prev => {
            const p = new URLSearchParams(prev);
            Object.entries(next).forEach(([k, v]) => (v ? p.set(k, v) : p.delete(k)));
            return p;
        });
    }, [setParams]);
    const close = useCallback(() => go({ t: null }), [go]);
    const changed = useCallback(() => setTick(x => x + 1), []);
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-boards">
            <SvcModuleNav />
            <Tabs value={tab} onChange={(_, v) => go({ tab: v, t: null })} variant="scrollable" sx={{ mb: 2, borderBottom: 1, borderColor: SVC.border, minHeight: 40, '& .MuiTab-root': { minHeight: 40, fontSize: 14 } }}>
                {may.field && <Tab value="field" label="יציאות לשטח" />}
                <Tab value="my" label="היציאה שלי" />
                {may.lab && <Tab value="lab" label="מעבדה" />}
                {may.quotes && <Tab value="quotes" label="הצעות מחיר" />}
            </Tabs>
            <PeekCtx.Provider value={docno => go({ t: docno })}>
                <PeekLayout docno={peek} onClose={close} onChanged={changed}>
                    {tab === 'field' && <FieldBoard tick={tick} />}
                    {tab === 'my' && <MyDay tick={tick} />}
                    {tab === 'lab' && <LabBoard tick={tick} />}
                    {tab === 'quotes' && <QuotesBoard tick={tick} />}
                </PeekLayout>
            </PeekCtx.Provider>
        </Box>
    );
};

export default ServiceCallsBoardsPage;
