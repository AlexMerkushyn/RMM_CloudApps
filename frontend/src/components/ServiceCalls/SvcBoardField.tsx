/**
 * «יציאות לשטח» — the dispatcher (owner 2026-11-24, «Service Calls Boards» handoff §12a). Two columns:
 *   «ממתינות להגעה» — the waiting visits; a pick box becomes the visit's number in the trip (the order it was picked in); a click on the row
 *   opens the record in the side panel (`?r=visit:<id>`), the number — the ticket;
 *   «תכנון יציאה» — the date, the technicians as chips (presence dot), one lane per technician with the day's visits and, for the chosen
 *   one, the picked visits as dashed drafts («טיוטה»); the footer «תכנון (N)». The same API: `POST /field/plan` (who goes out gets the
 *   ticket — the server), «החזרה לתור» — `POST /routes/back`.
 */
import React, { useMemo, useState } from 'react';
import { Box, Button, ButtonBase, Menu, MenuItem, TextField, Typography } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcVisit } from '../../types/serviceCalls';
import { MoveMenu, RouteEditDialog } from './SvcRoutes';
import { DocLink } from './SvcDocLink';
import { Avatar, NoteLine, PickBox, Pill } from './SvcBoardUi';
import { BOARD, type FieldData, type RouteSel, cameFrom, dm, hours, matches, todayIso } from './svcBoards';
import { SVC } from './svcStyle';

type Person = { id: string; name: string };

const Panel: React.FC<{ children: React.ReactNode; testid?: string }> = ({ children, testid }) => (
    <Box component="section" data-testid={testid} sx={{ minHeight: 0, bgcolor: '#fff', border: 1, borderColor: SVC.border, borderRadius: '12px', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>{children}</Box>
);

export const FieldBoard: React.FC<{
    data: FieldData; q: string; day: string; setDay: (d: string) => void; pick: number[]; setPick: (p: number[]) => void; tech: string; setTech: (id: string) => void;
    people: Person[]; here: Record<string, boolean>; sel: RouteSel | null; onOpen: (s: RouteSel) => void; onTicket: (docno: string) => void; reload: () => void;
}> = ({ data, q, day, setDay, pick, setPick, tech, setTech, people, here, sel, onOpen, onTicket, reload }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [more, setMore] = useState<HTMLElement | null>(null);
    const [busy, setBusy] = useState(false);
    const [notes, setNotes] = useState<SvcVisit | null>(null);
    const pool = data.pool.filter(v => matches(q, v.address, v.what, v.ticket?.company, v.ticket?.docno, v.ticket?.details));
    const byTech = useMemo(() => {
        const m: Record<string, SvcVisit[]> = {};
        for (const v of data.planned) if (v.technician_id) (m[v.technician_id] ||= []).push(v);
        Object.values(m).forEach(l => l.sort((a, b) => (a.order_no || 0) - (b.order_no || 0)));
        return m;
    }, [data.planned]);
    // the chips: who is at work, who already goes out that day, and the chosen one; the rest under «אחר…»
    const shown = people.filter(p => here[p.id] || byTech[p.id] || p.id === tech);
    const others = people.filter(p => !shown.includes(p));
    const nameOf = (id: string) => people.find(p => p.id === id)?.name || data.planned.find(v => v.technician_id === id)?.technician || '—';
    const laneIds = [...new Set([...shown.map(p => p.id), ...(data.can_write && tech ? [tech] : []), ...Object.keys(byTech)])];
    const picked = pick.map(id => data.pool.find(v => v.id === id)).filter(Boolean) as SvcVisit[];
    const pickMin = picked.reduce((a, v) => a + (v.duration_min || 0), 0);
    const toggle = (id: number) => setPick(pick.includes(id) ? pick.filter(x => x !== id) : [...pick, id]);
    const plan = async () => {
        setBusy(true);
        try { const r = await api.svcPlan({ day: day || data.day, user_id: tech, visit_ids: pick }); enqueueSnackbar(`תוכננו ${r.planned} ביקורים ל${nameOf(tech)}`, { variant: 'success' }); setPick([]); reload(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'התכנון נכשל'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const back = async () => {
        try {
            const r = await api.svcRoutesBack('onsite', pick);
            if (r.done.length) enqueueSnackbar(`הוחזרו לתור: ${r.done.length}`, { variant: 'success' });
            if (r.skipped.length) enqueueSnackbar(r.skipped.map(x => `${x.docno}: ${x.why}`).join(' · '), { variant: 'warning', autoHideDuration: 10000 });
            setPick([]); reload();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחזרה נכשלה'), { variant: 'error' }); }
    };
    const today = todayIso();
    return (
        <Box data-testid="svc-field" sx={{ height: '100%', minHeight: 0, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1.5fr minmax(300px, 1fr)' }, gridTemplateRows: { xs: 'auto auto', md: 'minmax(0, 1fr)' } }}>
            <Panel testid="svc-field-pool">
                <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, px: 2, py: 1.5, borderBottom: 1, borderColor: SVC.border, flexShrink: 0 }}>
                    <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600 }}>ממתינות להגעה</Typography>
                    <Typography sx={{ fontSize: 13, color: SVC.hint }}>{data.pool.length}</Typography>
                    <Box sx={{ flex: 1 }} />
                    <Typography sx={{ fontSize: 12, color: SVC.hint }}>VIP ראשונות, אחר כך לפי «עד תאריך»</Typography>
                </Box>
                <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
                    {pool.length === 0 && <Box sx={{ m: 2, border: '1px dashed #CFD8DC', borderRadius: '10px', p: 1.5, color: SVC.hint, fontSize: 13.5 }}>{q ? 'לא נמצאו ביקורים לחיפוש הזה' : 'אין קריאות שמחכות ליציאה'}</Box>}
                    {pool.map((v, i) => {
                        const at = pick.indexOf(v.id);
                        const open = sel?.kind === 'visit' && sel.id === v.id;
                        const late = !!v.due_date && v.due_date < today;
                        const from = cameFrom(v.ticket?.path);
                        return (
                            <Box key={v.id} onClick={() => onOpen({ kind: 'visit', id: v.id })} data-testid="svc-pool-item"
                                sx={{ display: 'flex', gap: 1.25, alignItems: 'flex-start', px: 2, py: 1.5, cursor: 'pointer', borderTop: i ? 1 : 0, borderColor: SVC.rowLine,
                                    bgcolor: open ? BOARD.selBg : at >= 0 ? '#F5FBFE' : 'transparent', boxShadow: open ? `inset -3px 0 0 ${BOARD.current}` : 'none', '&:hover': { bgcolor: open ? BOARD.selBg : SVC.elevated } }}>
                                {data.can_write && <PickBox n={at + 1} onToggle={() => toggle(v.id)} label={`בחירת ${v.ticket?.docno}`} />}
                                <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                                    <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, minWidth: 0 }}>
                                        {v.ticket?.vip && <StarIcon sx={{ fontSize: 15, color: '#FFB300', alignSelf: 'center' }} aria-label="VIP" />}
                                        <Typography noWrap sx={{ fontWeight: 600, fontSize: 14.5, minWidth: 0 }}>{v.address || '—'}</Typography>
                                        <Box sx={{ flex: 1 }} />
                                        {v.due_date && <Typography sx={{ fontSize: 12.5, fontWeight: 500, whiteSpace: 'nowrap', color: late ? SVC.bad : BOARD.sub }}>{late ? `באיחור · עד ${dm(v.due_date)}` : `עד ${dm(v.due_date)}`}</Typography>}
                                    </Box>
                                    {v.what && <Typography noWrap sx={{ fontSize: 13.5 }}>{v.what}</Typography>}
                                    <NoteLine text={v.notes} />
                                    <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center', fontSize: 12, color: BOARD.sub }}>
                                        {v.ticket && <DocLink docno={v.ticket.docno} onOpen={onTicket} testid="svc-board-open" />}
                                        {v.ticket?.company && <span>· {v.ticket.company}</span>}
                                        {v.duration_min ? <Pill>{v.duration_min} דק׳</Pill> : null}
                                        {v.window && <Pill>{v.window}</Pill>}
                                        {v.bring && <Pill>לקחת: {v.bring}</Pill>}
                                        {from && <Pill tone="navy">מ{from}</Pill>}
                                        {v.delivery && <Pill tone="amber" testid="svc-delivery">החזרת מכשיר</Pill>}
                                        {v.outcome_note && <Pill tone="amber">{v.outcome_note}</Pill>}
                                    </Box>
                                </Box>
                                <Box onClick={e => e.stopPropagation()} sx={{ flexShrink: 0, mt: -0.5 }}>
                                    <MoveMenu from="onsite" id={v.id} ticket={v.ticket} onDone={reload} canMove={data.can_write}
                                        actions={v.can_edit ? [{ label: v.notes ? 'הערות…' : 'הוספת הערה…', testid: 'svc-board-notes-open', onClick: () => setNotes(v) }] : []} />
                                </Box>
                            </Box>
                        );
                    })}
                </Box>
            </Panel>
            <Panel testid="svc-field-plan">
                <Box sx={{ px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25, borderBottom: 1, borderColor: SVC.border, flexShrink: 0 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                        <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600, flex: 1 }}>{data.can_write ? 'תכנון יציאה' : 'יציאות מתוכננות'}</Typography>
                        <TextField type="date" size="small" value={day || data.day} onChange={e => setDay(e.target.value)} inputProps={{ 'aria-label': 'תאריך', 'data-testid': 'svc-plan-day' }}
                            sx={{ width: 150, '& input': { py: 0.75, fontSize: 13 } }} />
                    </Box>
                    {data.can_write && (
                        <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }} data-testid="svc-plan-techs">
                            {shown.map(p => {
                                const on = p.id === tech;
                                return (
                                    <ButtonBase key={p.id} onClick={() => setTech(p.id)} aria-pressed={on}
                                        sx={{ height: 32, pl: 1.25, pr: 0.75, gap: 0.75, borderRadius: '16px', fontSize: 13, border: 1, borderColor: on ? BOARD.selBorder : '#CFD8DC',
                                            bgcolor: on ? BOARD.selBg : '#fff', color: on ? '#0277BD' : BOARD.ink, fontWeight: on ? 600 : 400 }}>
                                        <Avatar name={p.name} />{p.name}
                                        <Box component="span" sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: here[p.id] ? '#00C853' : '#B0BEC5' }} />
                                    </ButtonBase>
                                );
                            })}
                            {others.length > 0 && <ButtonBase onClick={e => setMore(e.currentTarget)} sx={{ height: 32, px: 1.25, borderRadius: '16px', fontSize: 13, border: '1px dashed #CFD8DC', color: BOARD.sub }}>אחר…</ButtonBase>}
                            <Menu anchorEl={more} open={!!more} onClose={() => setMore(null)}>
                                {others.map(p => <MenuItem key={p.id} onClick={() => { setTech(p.id); setMore(null); }}>{p.name}</MenuItem>)}
                            </Menu>
                        </Box>
                    )}
                </Box>
                <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1.75 }} data-testid="svc-field-planned">
                    {laneIds.length === 0 && <Typography sx={{ fontSize: 13, color: SVC.hint }}>אין ביקורים מתוכננים לתאריך הזה</Typography>}
                    {laneIds.map(id => {
                        const list = byTech[id] || [];
                        const active = data.can_write && id === tech;
                        const drafts = active ? picked : [];
                        const min = [...list, ...drafts].reduce((a, v) => a + (v.duration_min || 0), 0);
                        const name = nameOf(id);
                        return (
                            <Box key={id} sx={{ display: 'flex', flexDirection: 'column', gap: 0.75 }} data-testid="svc-plan-lane">
                                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                                    <Avatar name={name} />
                                    <Typography sx={{ fontWeight: 600, fontSize: 13.5 }}>{name}</Typography>
                                    <Typography sx={{ fontSize: 12, color: SVC.hint }}>{list.length + drafts.length} ביקורים{min ? ` · ${hours(min)}` : ''}</Typography>
                                    {active && <Typography sx={{ marginInlineStart: 'auto', fontSize: 11.5, color: '#0277BD', fontWeight: 500 }}>מתכננים עכשיו</Typography>}
                                </Box>
                                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, borderInlineStart: '2px solid', borderColor: active ? BOARD.selBorder : SVC.border, marginInlineStart: '10px', paddingInlineStart: '12px' }}>
                                    {list.map(v => {
                                        const done = v.status === 'done';
                                        const there = !!v.arrived_at && !v.left_at && !done;
                                        return (
                                            <ButtonBase key={v.id} onClick={() => onOpen({ kind: 'visit', id: v.id })} data-testid="svc-planned-item"
                                                sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.25, py: 0.875, borderRadius: '8px', border: 1, borderColor: sel?.kind === 'visit' && sel.id === v.id ? BOARD.current : SVC.border, bgcolor: '#fff', fontSize: 13, textAlign: 'start', justifyContent: 'flex-start' }}>
                                                <Box component="span" sx={{ width: 20, height: 20, borderRadius: '50%', bgcolor: done ? '#00C853' : BOARD.navy, color: '#fff', fontSize: 11, fontWeight: 600, flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{done ? '✓' : v.order_no}</Box>
                                                <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', lineHeight: 1.3 }}>
                                                    <Typography noWrap component="span" sx={{ fontSize: 13 }}>{v.address || '—'}</Typography>
                                                    <Typography component="span" sx={{ fontSize: 11.5, color: SVC.hint }}><Box component="span" sx={{ fontFamily: SVC.mono }}>{v.ticket?.docno}</Box>{v.duration_min ? ` · ${v.duration_min} דק׳` : ''}</Typography>
                                                </Box>
                                                <Typography component="span" sx={{ fontSize: 11.5, whiteSpace: 'nowrap', color: done ? SVC.ok : there ? '#8A5A00' : BOARD.sub }}>{done ? v.outcome_label : there ? 'באתר' : v.window || ''}</Typography>
                                            </ButtonBase>
                                        );
                                    })}
                                    {drafts.map((v, k) => (
                                        <Box key={`d${v.id}`} data-testid="svc-plan-draft" sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.25, py: 0.875, borderRadius: '8px', border: `1px dashed ${BOARD.selBorder}`, bgcolor: '#F5FBFE', fontSize: 13 }}>
                                            <Box component="span" sx={{ width: 20, height: 20, borderRadius: '50%', bgcolor: BOARD.current, color: '#fff', fontSize: 11, fontWeight: 600, flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{(list.reduce((a, x) => Math.max(a, x.order_no || 0), 0)) + k + 1}</Box>
                                            <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', lineHeight: 1.3 }}>
                                                <Typography noWrap component="span" sx={{ fontSize: 13 }}>{v.address || '—'}</Typography>
                                                <Typography component="span" sx={{ fontSize: 11.5, color: SVC.hint }}><Box component="span" sx={{ fontFamily: SVC.mono }}>{v.ticket?.docno}</Box>{v.duration_min ? ` · ${v.duration_min} דק׳` : ''}</Typography>
                                            </Box>
                                            <Typography component="span" sx={{ fontSize: 11.5, color: '#0277BD' }}>טיוטה</Typography>
                                        </Box>
                                    ))}
                                    {list.length === 0 && drafts.length === 0 && <Typography sx={{ fontSize: 12.5, color: '#90A4AE', py: 0.5 }}>אין ביקורים ביום הזה</Typography>}
                                </Box>
                            </Box>
                        );
                    })}
                </Box>
                {data.can_write && (
                    <Box sx={{ flexShrink: 0, borderTop: 1, borderColor: SVC.border, px: 2, py: 1.5, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <Typography sx={{ flex: 1, minWidth: 160, fontSize: 13, color: BOARD.sub }} data-testid="svc-plan-count">
                            {pick.length ? `${pick.length} ביקורים ל${nameOf(tech)}${pickMin ? ` · ${hours(pickMin)}` : ''} · ${dm(day || data.day)}` : 'מסמנים ביקורים ברשימה — לפי סדר הסימון'}
                        </Typography>
                        {pick.length > 0 && <Button size="small" color="inherit" onClick={back} data-testid="svc-back-selected-onsite">החזרה לתור ({pick.length})</Button>}
                        <Button variant="contained" disabled={!pick.length || !tech || busy} onClick={plan} data-testid="svc-plan">תכנון{pick.length ? ` (${pick.length})` : ''}</Button>
                    </Box>
                )}
            </Panel>
            <RouteEditDialog kind="onsite" rec={notes} notesOnly onClose={() => setNotes(null)} onSaved={reload} />
        </Box>
    );
};
