/**
 * «היציאה שלי» — the technician's day, phone first (owner 2026-11-24, «Service Calls Boards» handoff §12b): a 560px column, the day's
 * progress, one card per visit with ONE big action for its state (planned → «הגעתי»; on site → «באתר מ-…» + «סיכום הביקור» + «יצאתי»;
 * left → «סיכום הביקור»; done → a green line). «סיכום הביקור» — a dialog of five outcomes, each saying what happens next. Kept from the
 * portal: «נמסר — סגירת הקריאה…» of a device delivery, the signed delivery note (`DeliveryNote`), «עריכה…». The same API.
 */
import React, { useState } from 'react';
import { Box, Button, ButtonBase, IconButton, TextField, Tooltip, Typography } from '@mui/material';
import { ChevronLeft as NextIcon, ChevronRight as PrevIcon, Navigation as NavIcon, Phone as PhoneIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcVisit } from '../../types/serviceCalls';
import { DeliveryNote, MoveMenu, RouteDetailsDialog, RouteEditDialog } from './SvcRoutes';
import { SvcActionDialog } from './SvcActionDialog';
import { DocLink } from './SvcDocLink';
import { Pill } from './SvcBoardUi';
import { BOARD, type MyData, hhmm, todayIso } from './svcBoards';
import { SVC } from './svcStyle';

const OUTCOME_NEXT: Record<string, string> = { solved: 'הקריאה נסגרת', again: 'חוזרת ליציאות', lab: 'עוברת למעבדה', quote: 'עוברת להצעות', not_done: 'חוזרת ליציאות' };
const NEED_NOTE = ['again', 'not_done'];
const DELIVERED = 'המכשיר נמסר ללקוח.';
const BIG = { height: 44, borderRadius: '10px', fontSize: 15, fontWeight: 600, whiteSpace: 'nowrap' };
/** the contact's mobile from «עובדים» first, then the ticket's own phone (owner 2026-11-25: it showed the office number) */
const phoneOf = (v: SvcVisit): string => v.ticket?.contact_mobile || v.ticket?.contact_phone || '';

/** a day before / after a yyyy-mm-dd date (calendar arithmetic, no time zone) */
const shiftDay = (iso: string, n: number): string => {
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
};
const dayTitle = (iso: string, today: string): string => {
    if (iso === today) return 'היום';
    if (iso === shiftDay(today, -1)) return 'אתמול';
    if (iso === shiftDay(today, 1)) return 'מחר';
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('he-IL', { weekday: 'long', day: 'numeric', month: 'numeric', year: 'numeric', timeZone: 'UTC' });
};

/** «היציאה שלי» (owner 2026-11-25: a calendar like «יציאות לשטח» — the date shows every visit I had on that day, kept forever). */
export const MyBoard: React.FC<{ data: MyData; day: string; setDay: (d: string) => void; reload: () => void; onTicket: (docno: string) => void }> = ({ data, day, setDay, reload, onTicket }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [form, setForm] = useState<{ id: number; outcome: string; note: string } | null>(null);
    const [busy, setBusy] = useState(false);
    const [edit, setEdit] = useState<SvcVisit | null>(null);
    const [notes, setNotes] = useState<SvcVisit | null>(null);
    const [details, setDetails] = useState<string | null>(null);
    const act = async (fn: () => Promise<unknown>) => {
        try { await fn(); reload(); window.dispatchEvent(new Event('svc-timer')); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
    };
    const all = data.visits;
    const visits = all.filter(v => v.status !== 'cancelled');
    const done = visits.filter(v => v.status === 'done').length;
    const current = visits.find(v => v.status !== 'done');
    const today = data.today || todayIso();
    const shown = day || data.day;
    const title = dayTitle(shown, today);
    const fv = form ? visits.find(v => v.id === form.id) : undefined;
    const need = !!form && NEED_NOTE.includes(form.outcome) && !form.note.trim();
    const save = async () => {
        if (!form) return;
        if (need) { enqueueSnackbar('חסר שדה חובה: «הערה» — למה', { variant: 'warning' }); return; }
        setBusy(true);
        const label = data.outcomes[form.outcome];
        if (await act(() => api.svcVisitOutcome(form.id, form.outcome, form.note))) { enqueueSnackbar(`${label} · ${OUTCOME_NEXT[form.outcome]}`, { variant: 'success' }); setForm(null); }
        setBusy(false);
    };
    return (
        <Box data-testid="svc-my-day" sx={{ height: '100%', overflowY: 'auto' }}>
            <Box sx={{ maxWidth: 560, mx: 'auto', display: 'flex', flexDirection: 'column', gap: 1.5, pb: 1.5 }}>
                <Box sx={{ bgcolor: '#fff', border: 1, borderColor: SVC.border, borderRadius: '12px', px: 2, py: 1.75, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1.25, flex: 1, minWidth: 0 }}>
                            <Typography sx={{ fontSize: 16, fontWeight: 600 }} data-testid="svc-my-title">היציאה שלי · {title}</Typography>
                            <Typography sx={{ fontSize: 13, color: BOARD.sub }}>{visits.length} ביקורים · {done} הושלמו</Typography>
                        </Box>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25 }}>
                            <Tooltip title="יום קודם"><IconButton size="small" aria-label="יום קודם" data-testid="svc-my-prev" onClick={() => setDay(shiftDay(shown, -1))}><PrevIcon /></IconButton></Tooltip>
                            <TextField type="date" size="small" value={shown} onChange={e => e.target.value && setDay(e.target.value)} inputProps={{ 'aria-label': 'תאריך', 'data-testid': 'svc-my-day-pick' }}
                                sx={{ width: 150, '& input': { py: 0.75, fontSize: 13 } }} />
                            <Tooltip title="יום הבא"><IconButton size="small" aria-label="יום הבא" data-testid="svc-my-next" onClick={() => setDay(shiftDay(shown, 1))}><NextIcon /></IconButton></Tooltip>
                            {shown !== today && <Button size="small" onClick={() => setDay('')} data-testid="svc-my-today">היום</Button>}
                        </Box>
                    </Box>
                    {visits.length > 0 && <Box sx={{ display: 'flex', gap: 0.5 }}>
                        {visits.map(v => <Box key={v.id} sx={{ flex: 1, height: 6, borderRadius: '3px', bgcolor: v.status === 'done' ? '#00C853' : v.arrived_at && !v.left_at ? '#FFB300' : SVC.border }} />)}
                    </Box>}
                    {visits.length === 0 && <Typography sx={{ fontSize: 13.5, color: SVC.hint }}>{shown === today ? 'אין לך יציאות מתוכננות להיום.' : shown < today ? 'לא היו לך יציאות ביום הזה.' : 'אין לך יציאות מתוכננות ליום הזה.'}</Typography>}
                </Box>
                {all.map(v => {
                    if (v.status === 'cancelled') return (
                        <Box key={v.id} data-testid="svc-my-visit-cancelled" sx={{ bgcolor: '#fff', borderRadius: '12px', px: 2, py: 1.25, border: `1px dashed ${SVC.border}`, display: 'flex', alignItems: 'center', gap: 1.25, opacity: 0.75 }}>
                            <Box sx={{ flex: 1, minWidth: 0, lineHeight: 1.3 }}>
                                <Typography sx={{ fontSize: 14, fontWeight: 600 }}>{v.ticket?.company || '—'}</Typography>
                                {v.ticket && <Typography noWrap sx={{ fontSize: 12, color: '#0277BD' }}><DocLink docno={v.ticket.docno} onOpen={onTicket} testid="svc-board-open" />{v.ticket.details ? ` · ${v.ticket.details}` : ''}</Typography>}
                            </Box>
                            <Tooltip describeChild title="היציאה בוטלה — הקריאה עברה למקום אחר"><Box component="span" sx={{ height: 24, px: 1.125, borderRadius: '12px', fontSize: 12, fontWeight: 500, display: 'flex', alignItems: 'center', bgcolor: '#ECEFF1', color: '#455A64' }}>בוטלה</Box></Tooltip>
                            {v.ticket && <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={reload} canMove={false} actions={[{ label: 'פרטים…', testid: 'svc-board-details', onClick: () => setDetails(v.ticket!.docno) }]} />}
                        </Box>
                    );
                    const isDone = v.status === 'done';
                    const there = !!v.arrived_at && !v.left_at && !isDone;
                    const left = !!v.left_at && !isDone;
                    const cur = current?.id === v.id;
                    const [stLabel, stBg, stFg] = isDone ? ['הושלם', '#E3F8EC', SVC.ok] : there ? ['באתר', '#FFF8E1', '#8A5A00'] : left ? ['יצא', '#ECEFF1', '#455A64'] : ['מתוכנן', SVC.sky, '#0277BD'];
                    const summary = (
                        <Button variant="contained" onClick={() => setForm({ id: v.id, outcome: v.delivery ? 'not_done' : 'solved', note: '' })} sx={{ ...BIG, flex: 1 }}>סיכום הביקור</Button>
                    );
                    return (
                        <Box key={v.id} data-testid="svc-my-visit" sx={{ bgcolor: '#fff', borderRadius: '12px', px: 2, py: 1.75, display: 'flex', flexDirection: 'column', gap: 1.25,
                            border: cur ? `1.5px solid ${BOARD.current}` : `1px solid ${SVC.border}`, boxShadow: cur ? '0 4px 16px rgba(0,168,232,.16)' : 'none', opacity: isDone ? 0.72 : 1 }}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25 }}>
                                <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: isDone ? '#00C853' : cur ? BOARD.current : '#90A4AE', color: '#fff', fontSize: 13, fontWeight: 700, flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{isDone ? '✓' : v.order_no}</Box>
                                <Box sx={{ flex: 1, minWidth: 0, lineHeight: 1.3 }}>
                                    <Typography sx={{ fontSize: 15, fontWeight: 600 }}>{v.ticket?.company || '—'}</Typography>
                                    {v.ticket && <Typography noWrap sx={{ fontSize: 12, color: '#0277BD' }}><DocLink docno={v.ticket.docno} onOpen={onTicket} testid="svc-board-open" />{v.ticket.details ? ` · ${v.ticket.details}` : ''}</Typography>}
                                </Box>
                                {v.delivery && <Pill tone="amber" testid="svc-delivery">החזרת מכשיר</Pill>}
                                <Box component="span" sx={{ height: 24, px: 1.125, borderRadius: '12px', fontSize: 12, fontWeight: 500, display: 'flex', alignItems: 'center', bgcolor: stBg, color: stFg, whiteSpace: 'nowrap' }}>{stLabel}</Box>
                                {v.ticket && <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={reload} canMove={false} actions={[
                                    { label: 'פרטים…', testid: 'svc-board-details', onClick: () => setDetails(v.ticket!.docno) },
                                    ...(v.can_edit ? [{ label: v.notes ? 'הערות…' : 'הוספת הערה…', testid: 'svc-board-notes-open', onClick: () => setNotes(v) }, { label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(v) }] : [])]} />}
                            </Box>
                            <Box sx={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '8px 12px', alignItems: 'center', fontSize: 13.5 }}>
                                <Typography sx={{ fontSize: 13.5 }}>{v.address || '—'}{v.window ? <Box component="span" sx={{ color: SVC.hint }}> · {v.window}</Box> : null}</Typography>
                                {v.address ? <Button size="small" startIcon={<NavIcon sx={{ fontSize: 16 }} />} href={`https://waze.com/ul?q=${encodeURIComponent(v.address)}`} target="_blank" rel="noopener noreferrer"
                                    sx={{ height: 32, borderRadius: '8px', bgcolor: SVC.sky, color: '#0277BD', '&:hover': { bgcolor: '#B3E5FC' } }}>ניווט</Button> : <span />}
                                {(v.ticket?.contact_name || phoneOf(v)) && <>
                                    <Typography sx={{ fontSize: 13.5 }}>{v.ticket?.contact_name || 'איש קשר'}{phoneOf(v) ? <> · <bdi dir="ltr">{phoneOf(v)}</bdi></> : null}</Typography>
                                    {phoneOf(v) ? <Button size="small" startIcon={<PhoneIcon sx={{ fontSize: 15 }} />} href={`tel:${phoneOf(v).replace(/[^\d+]/g, '')}`}
                                        sx={{ height: 32, borderRadius: '8px', bgcolor: '#E3F8EC', color: SVC.ok, '&:hover': { bgcolor: '#C8EED9' } }}>חיוג</Button> : <span />}
                                </>}
                            </Box>
                            {(v.what || v.bring || v.notes) && <Box sx={{ px: 1.5, py: 1.25, borderRadius: '8px', bgcolor: SVC.elevated, fontSize: 13.5, lineHeight: 1.5, display: 'flex', flexDirection: 'column', gap: 0.25 }}>
                                {v.what && <span>{v.what}</span>}
                                {v.bring && <Box component="span" sx={{ fontSize: 12.5, color: BOARD.sub }}>לקחת: {v.bring}</Box>}
                                {v.notes && <Box component="span" data-testid="svc-board-notes" sx={{ fontSize: 12.5, color: '#8A5A00', whiteSpace: 'pre-wrap' }}>הערות: {v.notes}</Box>}
                            </Box>}
                            <DeliveryNote v={v} onDone={reload} />
                            {!isDone && !v.arrived_at && <Box sx={{ display: 'flex', gap: 1 }}>
                                <Button variant="contained" onClick={() => act(() => api.svcVisit(v.id, 'arrive'))} sx={{ ...BIG, flex: 1 }}>הגעתי</Button>
                                {v.delivery && <Button variant="outlined" color="success" data-testid="svc-delivered" onClick={() => setForm({ id: v.id, outcome: 'solved', note: DELIVERED })} sx={BIG}>נמסר…</Button>}
                            </Box>}
                            {there && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, height: 44, px: 1.5, borderRadius: '10px', bgcolor: '#FFF8E1', color: '#8A5A00', fontWeight: 600, fontSize: 13.5, flexBasis: { xs: '100%', sm: 'auto' } }}>
                                    <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: '#FFB300' }} />באתר מ-{hhmm(v.arrived_at)}
                                </Box>
                                {v.delivery ? <Button variant="contained" color="success" data-testid="svc-delivered" onClick={() => setForm({ id: v.id, outcome: 'solved', note: DELIVERED })} sx={{ ...BIG, flex: 1 }}>נמסר — סגירת הקריאה…</Button> : summary}
                                <Button variant="outlined" onClick={() => act(() => api.svcVisit(v.id, 'leave'))} sx={{ ...BIG, borderWidth: 2, '&:hover': { borderWidth: 2 } }}>יצאתי</Button>
                                {v.delivery && <ButtonBase onClick={() => setForm({ id: v.id, outcome: 'not_done', note: '' })} sx={{ fontSize: 13, color: BOARD.sub, width: '100%', justifyContent: 'flex-start' }}>סיכום הביקור — לא נמסר</ButtonBase>}
                            </Box>}
                            {left && <Box sx={{ display: 'flex', gap: 1 }}>
                                {summary}
                                {v.delivery && <Button variant="outlined" color="success" data-testid="svc-delivered" onClick={() => setForm({ id: v.id, outcome: 'solved', note: DELIVERED })} sx={BIG}>נמסר…</Button>}
                            </Box>}
                            {isDone && <Typography sx={{ fontSize: 13.5, color: SVC.ok, fontWeight: 500 }}>✓ {v.outcome_label || 'בוצע'}{v.left_at ? <Box component="span" sx={{ color: SVC.hint, fontWeight: 400 }}> · {hhmm(v.left_at)}</Box> : null}{v.outcome_note ? <Box component="span" sx={{ color: BOARD.sub, fontWeight: 400 }}> · {v.outcome_note}</Box> : null}</Typography>}
                        </Box>
                    );
                })}
            </Box>
            <SvcActionDialog open={!!form} title={fv?.delivery && form?.outcome === 'solved' ? 'נמסר ללקוח — סגירת הקריאה' : 'סיכום הביקור'} docno={fv?.ticket?.docno}
                description="לפי הסיכום הקריאה נסגרת, חוזרת ל«יציאות לשטח» או עוברת למעבדה / להצעת מחיר." confirm={form?.outcome === 'solved' ? 'סגירת הקריאה' : 'שמירה'}
                tone={form?.outcome === 'solved' ? 'success' : 'primary'} disabled={need} busy={busy} onConfirm={save} onClose={() => setForm(null)} testid="svc-outcome-dialog">
                {form && <>
                    <Box role="radiogroup" aria-label="סיכום" sx={{ display: 'flex', flexDirection: 'column', gap: 0.75 }} data-testid="svc-outcome">
                        {Object.entries(data.outcomes).map(([k, l]) => {
                            const on = form.outcome === k;
                            return (
                                <ButtonBase key={k} role="radio" aria-checked={on} onClick={() => setForm({ ...form, outcome: k })} data-testid={`svc-outcome-${k}`}
                                    sx={{ display: 'flex', alignItems: 'center', gap: 1.25, px: 1.5, py: 1, borderRadius: '8px', border: 1, borderColor: on ? BOARD.current : SVC.border, bgcolor: on ? '#F5FBFE' : '#fff', justifyContent: 'flex-start' }}>
                                    <Box sx={{ width: 16, height: 16, borderRadius: '50%', border: 2, borderColor: on ? BOARD.current : '#B0BEC5', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                                        {on && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: BOARD.current }} />}
                                    </Box>
                                    <Typography sx={{ fontSize: 14, fontWeight: on ? 600 : 500, flex: 1, textAlign: 'start' }}>{fv?.delivery && k === 'solved' ? 'נמסר ללקוח' : l}</Typography>
                                    <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>{OUTCOME_NEXT[k]}</Typography>
                                </ButtonBase>
                            );
                        })}
                    </Box>
                    <TextField multiline minRows={2} size="small" value={form.note} onChange={e => setForm({ ...form, note: e.target.value })}
                        placeholder={NEED_NOTE.includes(form.outcome) ? 'הערה — חובה: למה' : form.outcome === 'solved' ? 'סיכום (אפשר לשנות ולהוסיף)' : 'הערה (לא חובה)'}
                        inputProps={{ 'data-testid': 'svc-outcome-note', 'aria-label': 'הערה' }}
                        sx={need ? { '& .MuiOutlinedInput-notchedOutline': { borderColor: '#FFB300', borderWidth: 2 } } : undefined} />
                    {form.outcome === 'solved' && fv && <DeliveryNote v={fv} onDone={reload} />}
                </>}
            </SvcActionDialog>
            <RouteEditDialog kind="onsite" rec={edit} onClose={() => setEdit(null)} onSaved={reload} />
            <RouteEditDialog kind="onsite" rec={notes} notesOnly onClose={() => setNotes(null)} onSaved={reload} />
            <RouteDetailsDialog docno={details} onClose={() => setDetails(null)} onChanged={reload} />
        </Box>
    );
};
