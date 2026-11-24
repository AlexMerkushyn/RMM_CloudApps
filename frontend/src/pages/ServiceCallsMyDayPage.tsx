/**
 * «קריאות שירות» — «היום שלי» (Т24, stage 2c): my time today (with gaps of 30 minutes and more), my open tickets, my tasks and
 * my visits. Backend: GET /service-calls/my-day.
 * Redesign 2026-11-22 (the owner's «Service Calls v2» handoff): the hand-overs waiting for me on top with «קבלה» / «דחייה» right
 * there (the same POST /transfers/{id}/accept|decline the ticket page uses — the server checks who may), four numbers, the day as a
 * bar 08:00–18:00 (work, a running timer, gaps), then my tickets beside my tasks and visits.
 * Owner 2026-11-23: a ticket opens in the side panel on this page (`?t=`), not on a page of its own.
 * Owner 2026-11-24 («Service Calls v3» §7, §11): the panel is docked beside the page from 1200px (`PeekLayout`); «דחייה…» asks the reason in
 * a dialog; the numbers open what they count; an empty block is one dashed line; the time block is just «הזמן שלי היום».
 */
import React, { useCallback, useContext, useEffect, useState } from 'react';
import { Link as RouterLink, useNavigate, useSearchParams } from 'react-router-dom';
import { Box, Button, ButtonBase, CircularProgress, Link, Paper, TextField, Tooltip, Typography } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcMyDay } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { PresenceChip } from '../components/ServiceCalls/SvcPresence';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { StateChip } from '../components/ServiceCalls/SvcStateChip';
import { PeekLayout } from '../components/ServiceCalls/SvcTicketPeek';
import { SvcActionDialog } from '../components/ServiceCalls/SvcActionDialog';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

const tm = (v?: string | null) => (v ? new Date(v).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '');
const hm = (m: number) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;
/** opens a ticket in the side panel of this page (owner 2026-11-23) */
const PeekCtx = React.createContext<(docno: string) => void>(() => undefined);
const T: React.FC<{ d: string }> = ({ d }) => {
    const open = useContext(PeekCtx);
    return <Link component="button" type="button" onClick={() => open(d)} sx={{ fontFamily: SVC.mono, fontSize: 12.5, verticalAlign: 'baseline' }}><bdi dir="ltr">{d}</bdi></Link>;
};

/** a block of the page; `empty` — nothing to show: the block is one dashed line with that sentence (owner 2026-11-24) */
const Block: React.FC<{ title: string; children?: React.ReactNode; testid?: string; action?: React.ReactNode; empty?: React.ReactNode }> = ({ title, children, testid, action, empty }) => (empty
    ? <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2, py: 1.25, border: '1px dashed #CFD8DC', borderRadius: 3, color: 'text.secondary', fontSize: 13.5 }} data-testid={testid}>
        <Typography component="span" sx={{ fontSize: 14, fontWeight: 600, color: 'text.primary' }}>{title}</Typography>
        <span>· {empty}</span>
    </Box>
    : <Paper variant="outlined" sx={{ ...cardSx, p: 2 }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
            <Typography sx={{ fontSize: 16, fontWeight: 600, flex: 1 }}>{title}</Typography>
            {action}
        </Box>
        {children}
    </Paper>);

/** a number of the day; `to` — a click opens what it counts */
const Stat: React.FC<{ label: string; value: React.ReactNode; sub?: string; subColor?: string; to?: string }> = ({ label, value, sub, subColor, to }) => {
    const navigate = useNavigate();
    const inner = <>
        <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{label}</Typography>
        <Typography sx={{ fontSize: 26, fontWeight: 700, lineHeight: 1.3 }}>{value}</Typography>
        {sub && <Typography sx={{ fontSize: 12.5, color: subColor || SVC.hint }}>{sub}</Typography>}
    </>;
    return to
        ? <Paper variant="outlined" component={ButtonBase} onClick={() => navigate(to)} sx={{ ...cardSx, p: 2, display: 'block', textAlign: 'start', width: '100%', '&:hover': { bgcolor: SVC.elevated } }}>{inner}</Paper>
        : <Paper variant="outlined" sx={{ ...cardSx, p: 2 }}>{inner}</Paper>;
};

const mins = (v: string) => { const d = new Date(v); return d.getHours() * 60 + d.getMinutes(); };

/** The day as a bar: right is earlier (RTL — written as `left`, the RTL plugin flips it). Work blue, the running timer amber, gaps light amber. */
const DayBar: React.FC<{ d: SvcMyDay }> = ({ d }) => {
    const segs = d.time.map(x => { const from = mins(x.started_at); return { from, to: x.ended_at ? mins(x.ended_at) : from + x.minutes, x }; });
    const gaps = d.gaps.map(g => ({ from: mins(g.from), to: mins(g.to), g }));
    const all = [...segs, ...gaps];
    const start = Math.min(8 * 60, ...all.map(s => Math.floor(s.from / 60) * 60));
    const end = Math.max(18 * 60, ...all.map(s => Math.ceil(s.to / 60) * 60));
    const pos = (m: number) => `${((m - start) * 100) / (end - start)}%`;
    const width = (a: number, b: number) => `${(Math.max(b - a, 2) * 100) / (end - start)}%`;
    const hours = Array.from({ length: (end - start) / 60 + 1 }, (_, i) => start / 60 + i);
    return (
        <Box>
            <Box sx={{ position: 'relative', height: 30, borderRadius: 2, bgcolor: SVC.elevated, overflow: 'hidden', border: 1, borderColor: SVC.border }}>
                {gaps.map((s, i) => <Tooltip key={`g${i}`} title={`פער ${tm(s.g.from)}–${tm(s.g.to)} (${hm(s.g.minutes)})`}>
                    <Box sx={{ position: 'absolute', top: 0, bottom: 0, left: pos(s.from), width: width(s.from, s.to), bgcolor: '#FFD54F' }} /></Tooltip>)}
                {segs.map(s => <Tooltip key={s.x.id} title={`${tm(s.x.started_at)}–${s.x.running ? 'עכשיו' : tm(s.x.ended_at)} · ${s.x.docno} · ${s.x.kind_label}`}>
                    <Box sx={{ position: 'absolute', top: 4, bottom: 4, left: pos(s.from), width: width(s.from, s.to), borderRadius: 1, bgcolor: s.x.running ? '#FFB300' : 'primary.main' }} /></Tooltip>)}
            </Box>
            <Box sx={{ position: 'relative', height: 18, mt: 0.5 }}>
                {hours.map(h => <Typography key={h} sx={{ position: 'absolute', left: pos(h * 60), transform: 'translateX(-50%)', fontSize: 11, color: SVC.hint }}>{String(h).padStart(2, '0')}</Typography>)}
            </Box>
            <Box sx={{ display: 'flex', gap: 2, mt: 1, flexWrap: 'wrap' }}>
                {[['primary.main', 'עבודה', 'זמן שנרשם על קריאות'], ['#FFB300', 'טיימר רץ', 'הטיימר שרץ עכשיו'], ['#FFD54F', 'פער', 'חצי שעה ויותר בלי זמן רשום']].map(([c, l, h]) => (
                    <Box key={l} title={h} sx={{ display: 'flex', alignItems: 'center', gap: 0.75, fontSize: 12, color: 'text.secondary' }}><Box sx={{ width: 10, height: 10, borderRadius: 0.5, bgcolor: c }} />{l}</Box>
                ))}
            </Box>
        </Box>
    );
};

const ServiceCallsMyDayPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<SvcMyDay | null>(null);
    const [busy, setBusy] = useState(false);
    const [params, setParams] = useSearchParams();
    const peek = params.get('t');
    const load = useCallback(() => api.svcMyDay().then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const [decline, setDecline] = useState<{ id: number; docno: string; from: string | null } | null>(null);
    const [answer, setAnswer] = useState('');
    const transfer = async (id: number, act: 'accept' | 'decline', why?: string) => {
        setBusy(true);
        try {
            await api.svcTransferAct(id, act, why);
            enqueueSnackbar(act === 'accept' ? 'הקריאה אצלך' : 'ההעברה נדחתה', { variant: 'success' }); window.dispatchEvent(new Event('svc-timer'));
            setDecline(null); setAnswer(''); await load();
        }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); }
        finally { setBusy(false); }
    };
    return (
        <PeekCtx.Provider value={docno => setParams({ t: docno })}>
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-myday">
            <SvcModuleNav actions={<PresenceChip onPage />} />
            <PeekLayout docno={peek} onClose={() => setParams({})} onChanged={load}>
            {d && d.transfers.length > 0 && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2, bgcolor: '#FFF8E1', borderColor: '#FFD54F' }} data-testid="svc-myday-transfers">
                    {d.transfers.map((x, i) => (
                        <Box key={x.id} sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', py: 0.75, borderTop: i ? 1 : 0, borderColor: '#FFE082' }}>
                            <Box sx={{ flex: 1, minWidth: 240 }}>
                                <Typography sx={{ fontSize: 14, fontWeight: 600 }}>{x.from || 'עמית'} העביר/ה אליך — ממתינה לקבלה</Typography>
                                <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>
                                    <T d={x.docno} /> · {x.company || ''}{x.details ? ` · ${x.details}` : ''} · מ{x.from || '?'}: «{x.reason}»
                                </Typography>
                            </Box>
                            <Button size="small" variant="contained" disabled={busy} onClick={() => transfer(x.id, 'accept')} data-testid="svc-myday-accept">קבלה</Button>
                            <Button size="small" color="inherit" disabled={busy} onClick={() => { setAnswer(''); setDecline({ id: x.id, docno: x.docno, from: x.from }); }} data-testid="svc-myday-decline">דחייה…</Button>
                        </Box>
                    ))}
                </Paper>
            )}
            {!d ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', mb: 2 }} data-testid="svc-myday-stats">
                    <Stat label="זמן רשום היום" value={hm(d.total_min)} sub={d.gaps.length ? `${d.gaps.length} פערים` : 'בלי פערים'} subColor={d.gaps.length ? SVC.warn : undefined} />
                    <Stat label="קריאות פתוחות אצלי" to="/service-calls?mine=1" value={d.tickets.length} sub={d.tickets.some(x => x.replied) ? `${d.tickets.filter(x => x.replied).length} — הלקוח השיב` : undefined} subColor={SVC.bad} />
                    <Stat label="משימות פתוחות" value={d.tasks.length} sub={d.tasks.some(k => k.late) ? `${d.tasks.filter(k => k.late).length} באיחור` : undefined} subColor={SVC.bad} />
                    <Stat label="יציאות היום" to="/service-calls/boards?tab=my" value={d.visits.length} sub={d.visits.length ? `${d.visits.filter(v => v.outcome_label).length} עם סיכום` : undefined} />
                </Box>
                <Box sx={{ mb: 2 }}>
                    <Block title="הזמן שלי היום" testid="svc-myday-time" empty={d.time.length === 0 ? 'עוד לא נרשם זמן היום' : undefined}>
                        <DayBar d={d} />
                    </Block>
                </Box>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(auto-fit, minmax(420px, 1fr))' }, alignItems: 'start' }}>
                    <Block title="הקריאות שלי" testid="svc-myday-tickets" empty={d.tickets.length === 0 ? <>אין קריאות פתוחות אצלך · <Link component={RouterLink} to="/service-calls">לתור</Link></> : undefined}>
                        {d.tickets.map((x, i) => (
                            <Box key={x.docno} role="button" tabIndex={0} onClick={() => setParams({ t: x.docno })} onKeyDown={e => { if (e.key === 'Enter') setParams({ t: x.docno }); }} data-testid="svc-myday-ticket" sx={{ cursor: 'pointer', bgcolor: peek === x.docno ? SVC.sky : 'transparent', display: 'flex', gap: 1, alignItems: 'center', py: 1, borderTop: i ? 1 : 0, borderColor: SVC.rowLine, textDecoration: 'none', color: 'inherit', '&:hover': { bgcolor: SVC.elevated } }}>
                                <Box sx={{ width: 16, flexShrink: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 0.5 }}>
                                    {x.vip && <Tooltip title="קריאת VIP"><StarIcon sx={{ fontSize: 16, color: '#FFB300' }} /></Tooltip>}
                                    {x.replied && <Tooltip title="הלקוח השיב — הגיעה הודעה חדשה אחרי הפעולה האחרונה של טכנאי"><Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'error.main' }} /></Tooltip>}
                                </Box>
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography noWrap sx={{ fontSize: 14, fontWeight: 500 }}>{x.details || '—'}</Typography>
                                    <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}><Box component="span" sx={{ fontFamily: SVC.mono }}><bdi dir="ltr">{x.docno}</bdi></Box> · {x.company || ''}</Typography>
                                </Box>
                                <StateChip state={x.state} label={x.state_label} />
                            </Box>
                        ))}
                    </Block>
                    <Box sx={{ display: 'grid', gap: 2 }}>
                        <Block title="המשימות שלי" testid="svc-myday-tasks" empty={d.tasks.length === 0 ? 'אין משימות פתוחות' : undefined}>
                            {d.tasks.map((k, i) => (
                                <Box key={k.id} sx={{ py: 0.75, borderTop: i ? 1 : 0, borderColor: SVC.rowLine }}>
                                    <Typography sx={{ fontSize: 14, color: k.late ? 'error.dark' : 'text.primary' }}>{k.title}{k.required ? ' · חובה' : ''}</Typography>
                                    <Typography sx={{ fontSize: 12.5, color: k.late ? 'error.main' : 'text.secondary' }}>
                                        <T d={k.docno} />{k.due_at ? ` · עד ${new Date(k.due_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}` : ''}{k.late ? ' · באיחור' : ''}
                                    </Typography>
                                </Box>
                            ))}
                        </Block>
                        <Block title="היציאות שלי היום" testid="svc-myday-visits"
                            empty={d.visits.length === 0 ? <>אין יציאות מתוכננות היום · <Link component={RouterLink} to="/service-calls/boards?tab=my">ל«היציאה שלי»</Link></> : undefined}
                            action={<Button component={RouterLink} to="/service-calls/boards?tab=my" size="small">ל«היציאה שלי»</Button>}>
                            {d.visits.map((v, i) => (
                                <Box key={v.id} sx={{ display: 'flex', gap: 1.25, alignItems: 'center', py: 0.75, borderTop: i ? 1 : 0, borderColor: SVC.rowLine }}>
                                    <Box sx={{ width: 24, height: 24, borderRadius: '50%', bgcolor: 'secondary.main', color: '#fff', fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{v.order_no ?? '·'}</Box>
                                    <Box sx={{ flex: 1, minWidth: 0 }}>
                                        <Typography noWrap sx={{ fontSize: 14 }}>{v.address || '—'}</Typography>
                                        <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}><T d={v.docno} />{v.outcome_label ? ` · ${v.outcome_label}` : ''}</Typography>
                                    </Box>
                                </Box>
                            ))}
                        </Block>
                    </Box>
                </Box>
            </>}
            </PeekLayout>
            <SvcActionDialog open={!!decline} title="דחיית ההעברה" docno={decline?.docno} confirm="דחייה" busy={busy} testid="svc-decline-dialog"
                description={`הקריאה נשארת אצל ${decline?.from || 'מי שהעביר'}, והוא מקבל את התשובה בפעמון.`}
                disabled={!answer.trim()} onClose={() => setDecline(null)} onConfirm={() => decline && transfer(decline.id, 'decline', answer)}>
                <TextField size="small" label="למה לא מקבלים" required value={answer} onChange={e => setAnswer(e.target.value)} autoFocus />
            </SvcActionDialog>
        </Box>
        </PeekCtx.Provider>
    );
};

export default ServiceCallsMyDayPage;
