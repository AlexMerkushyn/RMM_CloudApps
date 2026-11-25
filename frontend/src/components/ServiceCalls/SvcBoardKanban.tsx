/**
 * «מעבדה» and «הצעות מחיר» as kanban boards (owner 2026-11-24, «Service Calls Boards» handoff §12c / §12d). A card opens its record in
 * the side panel (`?r=lab:<id>` / `?r=quote:<id>`), its number — the ticket. Lab: «N ימים» (red after a week, with a red border), the
 * device, the complaint, the company, chips (the part, the approved quote, where it came from) and «← {next step}». Quotes: the amount,
 * the description, the company, the meta line (late / no answer — red), the PDF badge and the column's actions. Several chosen — the
 * strip «N נבחרו · החזרה לתור». The same API.
 */
import React, { useState } from 'react';
import { Box, Checkbox, Typography } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcTicketBrief } from '../../types/serviceCalls';
import { LabSteps, MoveMenu, QuoteSteps, RouteEditDialog } from './SvcRoutes';
import { ReceiptButton } from './SvcReceipt';
import { DocLink } from './SvcDocLink';
import { BoardCard, BulkStrip, Column, NoteLine, Pill } from './SvcBoardUi';
import { BOARD, LAB_COLS, LAB_DOT, QUOTE_COLS, type LabData, type QuotesData, type RouteSel, cameFrom, daysSince, days, dm, matches, todayIso } from './svcBoards';
import { SVC } from './svcStyle';
import type { RouteKind } from './svcTicketUtil';

const Head: React.FC<{ tk?: SvcTicketBrief; checked: boolean; onCheck?: () => void; onTicket: (d: string) => void; end?: React.ReactNode }> = ({ tk, checked, onCheck, onTicket, end }) => (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
        {onCheck && <Checkbox size="small" checked={checked} onClick={e => e.stopPropagation()} onChange={onCheck} sx={{ p: 0.25 }} inputProps={{ 'aria-label': `בחירת ${tk?.docno}` }} />}
        {tk && <DocLink docno={tk.docno} onOpen={onTicket} testid="svc-board-open" />}
        {tk?.vip && <StarIcon sx={{ fontSize: 14, color: '#FFB300' }} aria-label="VIP" />}
        <Box sx={{ flex: 1 }} />
        {end}
    </Box>
);

const useBack = (kind: RouteKind, reload: () => void) => {
    const { enqueueSnackbar } = useSnackbar();
    return async (ids: number[], done: () => void) => {
        try {
            const r = await api.svcRoutesBack(kind, ids);
            if (r.done.length) enqueueSnackbar(`הוחזרו לתור: ${r.done.length}`, { variant: 'success' });
            if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning', autoHideDuration: 10000 });
            done(); reload();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
    };
};

const GRID = (n: number) => ({ flex: 1, minHeight: 0, display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: `repeat(${n}, minmax(200px, 1fr))` }, gridTemplateRows: { md: 'minmax(0, 1fr)' }, overflowX: { md: 'auto' } });

export const LabBoard: React.FC<{ data: LabData; q: string; sel: RouteSel | null; onOpen: (s: RouteSel) => void; onTicket: (d: string) => void; reload: () => void }> = ({ data, q, sel, onOpen, onTicket, reload }) => {
    const [pick, setPick] = useState<number[]>([]);
    const [edit, setEdit] = useState<LabData['jobs'][number] | null>(null);
    const [notes, setNotes] = useState<LabData['jobs'][number] | null>(null);
    const back = useBack('lab', reload);
    const jobs = data.jobs.filter(j => matches(q, j.ticket?.docno, j.ticket?.company, j.device?.kind, j.device?.model, j.device?.serial, j.complaint));
    const ids = pick.filter(id => data.jobs.some(j => j.id === id));
    return (
        <Box data-testid="svc-lab" sx={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 1.25 }}>
            <BulkStrip n={ids.length} kind="lab" text="הקריאות יוצאות מהמעבדה וחוזרות לתור — «משויכת» למטפל, או «ממתינה להקצאה»; המכשיר «יצא מהמעבדה»" onBack={() => back(ids, () => setPick([]))} onClear={() => setPick([])} />
            {!data.can_write && <Typography sx={{ fontSize: 13, color: SVC.hint }}>צפייה בלבד — מעבר בין שלבים, עריכה ו«החזרה לתור» בהרשאה «מעבדה» בעריכה.</Typography>}
            <Box sx={GRID(LAB_COLS.length)}>
                {LAB_COLS.map(k => {
                    const col = jobs.filter(j => j.step === k);
                    return (
                        <Column key={k} title={data.steps[k] || k} dot={LAB_DOT[k]} count={col.length} testid={`svc-lab-col-${k}`}>
                            {col.map(j => {
                                const n = daysSince(j.received_at);
                                const late = n > 7;
                                const from = cameFrom(j.ticket?.path);
                                const dev = j.device ? [j.device.kind, j.device.model].filter(Boolean).join(' · ') : '';
                                return (
                                    <BoardCard key={j.id} onOpen={() => onOpen({ kind: 'lab', id: j.id })} open={sel?.kind === 'lab' && sel.id === j.id} late={late} testid="svc-lab-item">
                                        <Head tk={j.ticket} checked={pick.includes(j.id)} onTicket={onTicket} onCheck={data.can_write ? () => setPick(pick.includes(j.id) ? pick.filter(x => x !== j.id) : [...pick, j.id]) : undefined}
                                            end={<Typography sx={{ fontSize: 12, fontWeight: 600, color: late ? SVC.bad : SVC.hint, whiteSpace: 'nowrap' }}>{days(n)}</Typography>} />
                                        <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>{dev || '—'}</Typography>
                                        {j.complaint && <Typography sx={{ fontSize: 12.5, overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>{j.complaint}</Typography>}
                                        {j.ticket?.company && <Typography noWrap sx={{ fontSize: 12, color: SVC.hint }}>{j.ticket.company}</Typography>}
                                        <NoteLine text={j.notes} />
                                        {(j.part || j.quote || from) && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                                            {j.part && <Pill tone="amber">חלק: {j.part}{j.part_eta ? ` · צפי ${dm(j.part_eta)}` : ''}</Pill>}
                                            {j.quote && <Pill tone="green">הצעה{j.quote.prio_number ? ` ${j.quote.prio_number}` : ''} · {j.quote.step_label}</Pill>}
                                            {from && <Pill tone="navy">אחרי: {from}</Pill>}
                                        </Box>}
                                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, mt: 0.25 }} onClick={e => e.stopPropagation()}>
                                            {data.can_write && <LabSteps j={j} steps={data.steps} ticket={j.ticket} onDone={reload} next />}
                                            <Box sx={{ flex: 1 }} />
                                            <ReceiptButton jobId={j.id} icon />
                                            <MoveMenu from="lab" id={j.id} ticket={j.ticket} onDone={reload} canMove={data.can_write} actions={data.can_write ? [{ label: j.notes ? 'הערות…' : 'הוספת הערה…', testid: 'svc-board-notes-open', onClick: () => setNotes(j) }, { label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(j) }] : []} />
                                        </Box>
                                    </BoardCard>
                                );
                            })}
                        </Column>
                    );
                })}
            </Box>
            <RouteEditDialog kind="lab" rec={edit} onClose={() => setEdit(null)} onSaved={reload} />
            <RouteEditDialog kind="lab" rec={notes} notesOnly onClose={() => setNotes(null)} onSaved={reload} />
        </Box>
    );
};

export const QuotesBoard: React.FC<{ data: QuotesData; q: string; sel: RouteSel | null; onOpen: (s: RouteSel) => void; onTicket: (d: string) => void; reload: () => void }> = ({ data, q, sel, onOpen, onTicket, reload }) => {
    const [pick, setPick] = useState<number[]>([]);
    const [edit, setEdit] = useState<QuotesData['quotes'][number] | null>(null);
    const [notes, setNotes] = useState<QuotesData['quotes'][number] | null>(null);
    const back = useBack('quote', reload);
    const today = todayIso();
    const quotes = data.quotes.filter(x => matches(q, x.ticket?.docno, x.ticket?.company, x.description, x.prio_number));
    const ids = pick.filter(id => data.quotes.some(x => x.id === id));
    return (
        <Box data-testid="svc-quotes" sx={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 1.25 }}>
            <BulkStrip n={ids.length} kind="quote" text="ההצעות מתבטלות והקריאות חוזרות לתור — «משויכת» למטפל, או «ממתינה להקצאה»" onBack={() => back(ids, () => setPick([]))} onClear={() => setPick([])} />
            {!data.can_write && <Typography sx={{ fontSize: 13, color: SVC.hint }}>צפייה בלבד — שלבי ההצעה, עריכה, ה-PDF ו«החזרה לתור» בהרשאה «הצעות מחיר» בעריכה.</Typography>}
            <Box sx={GRID(QUOTE_COLS.length)}>
                {QUOTE_COLS.map(k => {
                    const col = quotes.filter(x => x.step === k);
                    const sum = col.reduce((a, x) => a + (x.amount || 0), 0);
                    return (
                        <Column key={k} title={data.steps[k]} count={col.length} extra={sum ? `₪${sum.toLocaleString('he-IL')}` : undefined} testid={`svc-quote-col-${k}`}>
                            {col.map(x => {
                                const wait = daysSince(x.sent_at);
                                const late = (x.step === 'prepare' && !!x.due_date && x.due_date < today) || (x.step === 'sent' && wait >= 3);
                                const pdf = (x.files || []).some(f => f.kind === 'quote');
                                const meta = x.step === 'prepare'
                                    ? `מכין: ${x.preparer || '—'}${x.due_date ? ` · עד ${dm(x.due_date)}` : ''}${late ? ' · באיחור' : ''}`
                                    : x.step === 'sent' ? `נשלחה ${dm(x.sent_at)}${wait ? ` · ${days(wait)} בלי תשובה` : ' · היום'}` : `נשלחה ${dm(x.sent_at)} · פג תוקף`;
                                return (
                                    <BoardCard key={x.id} onOpen={() => onOpen({ kind: 'quote', id: x.id })} open={sel?.kind === 'quote' && sel.id === x.id} late={late} testid="svc-quote-item">
                                        <Head tk={x.ticket} checked={pick.includes(x.id)} onTicket={onTicket} onCheck={data.can_write ? () => setPick(pick.includes(x.id) ? pick.filter(y => y !== x.id) : [...pick, x.id]) : undefined}
                                            end={x.amount != null ? <Typography sx={{ fontSize: 16, fontWeight: 700 }}>₪{x.amount.toLocaleString('he-IL')}</Typography> : undefined} />
                                        <Typography sx={{ fontSize: 14, fontWeight: 600, overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>{x.description || '—'}</Typography>
                                        {x.ticket?.company && <Typography noWrap sx={{ fontSize: 12, color: SVC.hint }}>{x.ticket.company}</Typography>}
                                        <NoteLine text={x.notes} />
                                        <Typography sx={{ fontSize: 12, color: late ? SVC.bad : BOARD.sub, fontWeight: late ? 600 : 400 }}>{meta}{x.prio_number && x.step !== 'prepare' ? ` · ${x.prio_number}` : ''}</Typography>
                                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mt: 0.25 }} onClick={e => e.stopPropagation()}>
                                            {pdf && <Box component="span" sx={{ px: 0.75, py: 0.125, borderRadius: '4px', bgcolor: '#D32F2F', color: '#fff', fontSize: 11, fontWeight: 700 }}>PDF</Box>}
                                            {data.can_write && <QuoteSteps q={x} steps={data.steps} onDone={reload} inline />}
                                            <Box sx={{ flex: 1 }} />
                                            <MoveMenu from="quote" id={x.id} ticket={x.ticket} onDone={reload} canMove={data.can_write} actions={data.can_write ? [{ label: x.notes ? 'הערות…' : 'הוספת הערה…', testid: 'svc-board-notes-open', onClick: () => setNotes(x) }, { label: 'עריכה…', testid: 'svc-board-edit', onClick: () => setEdit(x) }] : []} />
                                        </Box>
                                    </BoardCard>
                                );
                            })}
                        </Column>
                    );
                })}
            </Box>
            <RouteEditDialog kind="quote" rec={edit} onClose={() => setEdit(null)} onSaved={reload} />
            <RouteEditDialog kind="quote" rec={notes} notesOnly onClose={() => setNotes(null)} onSaved={reload} />
        </Box>
    );
};
