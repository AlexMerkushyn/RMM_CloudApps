/**
 * «קריאות שירות» — «לוח המנהל» (CONCEPT.md §12–§14, stage 2b): the manager of the day, the tiles, the team's load, the
 * customers' load and «דורש החלטה». Our copy only (routers/service_calls.py /dashboard, /duty).
 * Redesign 2026-11-22 (the owner's «Service Calls v2» handoff): a one-line duty strip («שינוי תורנות» opens the form), «דורש תשומת לב
 * עכשיו» (four tiles, red when not zero), the flow strip, then «דורש החלטה» beside the team with a load bar per technician; the rules
 * journal is folded (open from «בלי תנועה» or #svc-journal).
 * Owner 2026-11-24 («Service Calls v3» §7–§9): every tile opens the queue already filtered («לתור, מסונן ←»); a ticket opens in the side
 * panel here (`?t=`, docked from 1200px — never the ticket page); «נוכחות היום» is one table with «הצוות» (presence dot, timer or
 * status · place, open, load, today; a manager's menu on the row); the customers are a card of their own (a click searches the queue);
 * an open «תקלה כללית» is one red strip.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink, useLocation, useSearchParams } from 'react-router-dom';
import { Box, Button, ButtonBase, Chip, CircularProgress, Collapse, MenuItem, Paper, TextField, Tooltip, Typography } from '@mui/material';
import { ExpandLess as LessIcon, ExpandMore as ExpandIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcDashboard, SvcDuty } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { PresenceFixAny, PresenceFixMenu } from '../components/ServiceCalls/SvcPresence';
import { PeekLayout } from '../components/ServiceCalls/SvcTicketPeek';
import { IncidentsPanel } from '../components/ServiceCalls/SvcIncidents';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { DocLink } from '../components/ServiceCalls/SvcDocLink';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

// owner 2026-11-24 («Service Calls v3» §8): every tile opens what it counts — the queue with the same filter (the queue reads them from the
// link). «עדכונים שלא עברו» and «בלי תנועה» are listed on this page («דורש החלטה» / «יומן כללים»): the queue has no such filter.
const ATTENTION: [string, string, string][] = [
    ['vip_unassigned', 'VIP בלי מטפל', '/service-calls?vip=1&state=unassigned'], ['sla_breached', 'חריגה מ-SLA', '/service-calls?sla=breached'],
    ['writes_failed', 'עדכונים שלא עברו', '#svc-decide'], ['stale', 'בלי תנועה', '#svc-journal'],
];
const FLOW: [string, string, string][] = [
    ['open', 'פתוחות', '/service-calls?state='], ['unassigned', 'בלי מטפל', '/service-calls?state=unassigned'], ['in_progress', 'בטיפול', '/service-calls?state=in_progress'],
    ['replied', 'הלקוח השיב', '/service-calls?replied=1'], ['follow_up_due', 'מועד מעקב הגיע', '/service-calls?state=waiting'], ['sla_risk', 'בסיכון SLA', '/service-calls?sla=risk'],
    ['onsite_pool', 'ממתינות להגעה', '/service-calls/boards?tab=field'], ['lab', 'במעבדה', '/service-calls/boards?tab=lab'],
    ['quotes_open', 'הצעות פתוחות', '/service-calls/boards?tab=quotes'],
];
/** the small caption under a tile that opens the filtered queue */
const ToQueue: React.FC<{ to: string; hot?: boolean }> = ({ to, hot }) => (to.startsWith('/service-calls?')
    ? <Typography sx={{ fontSize: 11.5, color: hot ? '#C62828' : SVC.hint, mt: 0.25 }}>לתור, מסונן ←</Typography> : null);
/** The load bar of a technician: assigned / in progress / waiting (everything else is counted with «waiting»). */
const LOAD: [string, string, string][] = [['assigned', 'משויכות', '#00A8E8'], ['in_progress', 'בטיפול', '#0277BD'], ['waiting', 'ממתינות ואחרות', '#B0BEC5']];
const PRESENCE_DOT: Record<string, string> = { online: '#00C853', idle: '#FFB300', offline: '#B0BEC5' };
const hm = (m: number) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;

const DutyBox: React.FC<{ onChange: () => void }> = ({ onChange }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<SvcDuty | null>(null);
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [who, setWho] = useState('');
    const [day, setDay] = useState('');
    const [edit, setEdit] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcDuty().then(x => { if (alive) setD(x); }).catch(() => undefined);
        api.svcPeople().then(x => { if (alive) setPeople(x); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    if (!d) return null;
    const today = d.days.find(x => x.day === d.today);      // set for today in «לוח המנהל»
    const cur = d.now;                                       // or the standing one / his «מחליף» (owner 2026-12-05)
    const act = async (fn: () => Promise<SvcDuty>) => {
        try { setD(await fn()); onChange(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Paper variant="outlined" sx={{ ...cardSx, px: 2, py: 1.5, mb: 2 }} data-testid="svc-duty">
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                <Box sx={{ width: 36, height: 36, borderRadius: '50%', bgcolor: cur ? SVC.sky : '#FFF4D6', color: cur ? 'primary.dark' : '#8A5A00', fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                    {cur ? cur.name.trim().charAt(0) : '?'}
                </Box>
                <Box sx={{ flex: 1, minWidth: 200 }}>
                    <Typography sx={{ fontSize: 15, fontWeight: 600 }}>
                        מנהל תורן היום: {cur ? cur.name : <Box component="span" sx={{ color: 'warning.dark' }}>לא הוגדר</Box>}
                        {cur && cur.source !== 'day' && <Chip size="small" label={cur.source === 'backup' ? `מחליף — ${d.standing.main?.name || 'הקבוע'} לא במשמרת` : 'קבוע'}
                            data-testid="svc-duty-source" sx={{ ml: 1, height: 20, fontSize: 11.5, bgcolor: cur.source === 'backup' ? '#FFF4D6' : SVC.sky }} />}
                    </Typography>
                    {d.days.filter(x => x.day !== d.today).length > 0 && (
                        <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                            הבאים: {d.days.filter(x => x.day !== d.today).map(x => `${new Date(x.day).toLocaleDateString('he-IL')} — ${x.name}`).join(' · ')}
                        </Typography>
                    )}
                </Box>
                {d.duty_self && user && cur?.user_id !== user.id && (
<Button variant="contained" size="small" data-testid="svc-duty-me" onClick={() => act(() => api.svcSetDuty(user.id))}>אני מנהל/ת תורן/ית היום</Button>
                )}
                {today && (d.can_set || today.user_id === user?.id) && <Button size="small" color="inherit" onClick={() => act(() => api.svcClearDuty())}>ביטול</Button>}
                {d.can_set && <Button size="small" variant="outlined" onClick={() => setEdit(!edit)} data-testid="svc-duty-edit">שינוי תורנות</Button>}
            </Box>
            <Collapse in={edit && d.can_set} unmountOnExit>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 1.5 }}>
                    <TextField select size="small" label="מנהל תורן" value={who} onChange={e => setWho(e.target.value)} sx={{ minWidth: 170 }}>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField type="date" size="small" label="ליום" value={day || d.today} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <Button size="small" variant="outlined" disabled={!who} onClick={() => act(() => api.svcSetDuty(who, day || d.today))}>קביעה</Button>
                </Box>
            </Collapse>
        </Paper>
    );
};

const ServiceCallsDashboardPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcDashboard | null>(null);
    const { hash } = useLocation();
    const [params, setParams] = useSearchParams();
    const peek = params.get('t');
    const openT = (docno: string) => setParams({ t: docno });
    const [journal, setJournal] = useState(hash === '#svc-journal');
    const todayHits = data ? data.journal.filter(x => new Date(x.at).toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' }) === data.day).length : 0;
    const load = useCallback(() => api.svcDashboard().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); const h = setInterval(load, 60000); return () => clearInterval(h); }, [load]);
    useEffect(() => {        // a presence change in the header reloads the team
        window.addEventListener('svc-presence-changed', load);
        return () => window.removeEventListener('svc-presence-changed', load);
    }, [load]);
    // «הצוות» (owner 2026-11-24): everyone who started the day or has open tickets / time today — one row each
    const team = data ? (() => {
        const ids = [...data.presence.map(p => p.user_id), ...data.technicians.map(x => x.user_id).filter(id => !data.presence.some(p => p.user_id === id))];
        return ids.map(id => {
            const pr = data.presence.find(p => p.user_id === id) || null;
            const tc = data.technicians.find(x => x.user_id === id) || null;
            return { id, name: tc?.name || pr?.name || '', pr, open: tc?.open || 0, states: tc?.states || {}, today: tc?.today_min || 0, running: tc?.running || null };
        }).sort((a, b) => Number(!a.pr?.on_shift) - Number(!b.pr?.on_shift) || b.open - a.open || a.name.localeCompare(b.name, 'he'));
    })() : [];
    const maxOpen = Math.max(1, ...team.map(x => x.open));
    const maxCo = data ? Math.max(1, ...data.companies.map(c => c.open)) : 1;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-dashboard">
            <SvcModuleNav />
            <PeekLayout docno={peek} onClose={() => setParams({})} onChanged={load}>
            <DutyBox onChange={load} />
            {!data ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <IncidentsPanel />
                <Typography sx={{ fontSize: 13, fontWeight: 600, color: 'text.secondary', mb: 1 }}>דורש תשומת לב עכשיו</Typography>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' }, mb: 2 }} data-testid="svc-attention">
                    {ATTENTION.map(([k, label, to]) => {
                        const n = data.tiles[k] ?? 0;
                        const hot = n > 0;
                        const inner = <>
                            <Typography sx={{ fontSize: 30, fontWeight: 700, lineHeight: 1.2, color: hot ? '#D32F2F' : 'text.primary' }}>{n}</Typography>
                            <Typography sx={{ fontSize: 13, color: hot ? '#C62828' : 'text.secondary' }}>{label}</Typography>
                            <ToQueue to={to} hot={hot} />
                        </>;
                        const sx = { ...cardSx, p: 2, textDecoration: 'none', color: 'inherit', display: 'block', bgcolor: hot ? '#FFF5F5' : 'background.paper', borderColor: hot ? '#FFCDD2' : SVC.border };
                        return k === 'stale'
                            ? <Tooltip key={k} describeChild title={`משויכות / בטיפול בלי תנועה ${data.stale_hours}+ שעות — ב«יומן כללים» למטה`}><Paper variant="outlined" component="a" href="#svc-journal" onClick={() => setJournal(true)} sx={sx}>{inner}</Paper></Tooltip>
                            : to.startsWith('#') ? <Paper key={k} variant="outlined" component="a" href={to} sx={sx}>{inner}</Paper>
                                : <Paper key={k} variant="outlined" component={RouterLink} to={to} sx={sx}>{inner}</Paper>;
                    })}
                </Box>
                <Paper variant="outlined" sx={{ ...cardSx, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', mb: 2, overflow: 'hidden' }} data-testid="svc-tiles">
                    {FLOW.map(([k, label, to]) => (
                        <Box key={k} component={RouterLink} to={to} sx={{ px: 2, py: 1.5, textDecoration: 'none', color: 'inherit', borderInlineStart: 1, borderColor: SVC.rowLine, '&:hover': { bgcolor: SVC.elevated } }}>
                            <Typography sx={{ fontSize: 20, fontWeight: 600 }}>{data.tiles[k] ?? 0}</Typography>
                            <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{label}</Typography>
                            <ToQueue to={to} />
                        </Box>
                    ))}
                </Paper>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: peek ? '1fr' : '1fr 1fr' }, alignItems: 'start' }}>
                    <Paper variant="outlined" sx={{ ...cardSx, p: 2 }} id="svc-decide" data-testid="svc-decide">
                        <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>דורש החלטה</Typography>
                        {data.decide.length === 0 && <Typography variant="body2" color="text.secondary">אין עכשיו קריאות שמחכות להחלטה.</Typography>}
                        {data.decide.map((x, i) => (
                            <ButtonBase key={`${x.docno}-${i}`} onClick={() => openT(x.docno)} data-testid="svc-decide-row"
                                sx={{ width: '100%', textAlign: 'start', py: 1, px: 0.5, borderTop: i ? 1 : 0, borderColor: SVC.rowLine, display: 'flex', gap: 1, alignItems: 'center', borderRadius: 1,
                                    bgcolor: peek === x.docno ? SVC.sky : 'transparent', '&:hover': { bgcolor: SVC.elevated } }}>
                                {x.vip ? <Tooltip title="קריאת VIP"><StarIcon sx={{ fontSize: 16, color: '#FFB300' }} /></Tooltip> : <Box sx={{ width: 16 }} />}
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography noWrap sx={{ fontSize: 14, fontWeight: 500 }}>{x.details || '—'}</Typography>
                                    <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                                        <Box component="span" sx={{ fontFamily: SVC.mono }}><bdi dir="ltr">{x.docno}</bdi></Box> · {x.company || ''}{x.owner ? ` · אצל ${x.owner}` : ''}
                                    </Typography>
                                </Box>
                                <Chip size="small" label={x.why} sx={{ height: 22, borderRadius: '6px', ...(x.why.includes('VIP') || x.why.includes('SLA') || x.why.includes('Priority') ? { bgcolor: '#FFEBEE', color: '#C62828' } : { bgcolor: '#FFF4D6', color: '#8A5A00' }) }} />
                            </ButtonBase>
                        ))}
                    </Paper>
                    <Box sx={{ display: 'grid', gap: 2 }}>
                        <Paper variant="outlined" sx={{ ...cardSx, p: 2 }} data-testid="svc-team">
                            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1, mb: 1 }}>
                                <Typography sx={{ fontSize: 16, fontWeight: 600 }}>הצוות</Typography>
                                {data.can_fix_presence && <PresenceFixAny onChange={load} />}
                            </Box>
                            <Box data-testid="svc-presence-panel">
                                {team.length === 0 && <Typography variant="body2" color="text.secondary">אף אחד עוד לא התחיל יום, ואין קריאות פתוחות אצל טכנאים.</Typography>}
                                {team.map((m, i) => {
                                    const parts = LOAD.map(([k, , c]) => ({ k, c, n: k === 'waiting' ? Object.entries(m.states).filter(([st]) => st !== 'assigned' && st !== 'in_progress').reduce((a, [, n]) => a + n, 0) : m.states[k] || 0 }));
                                    const sub = m.running ? `טיימר · ${m.running}` : m.pr?.on_shift ? [m.pr.status_label, m.pr.place_label].filter(Boolean).join(' · ') : m.pr ? m.pr.status_label : 'לא התחיל/ה יום';
                                    return (
                                        <Box key={m.id} sx={{ display: 'grid', gridTemplateColumns: `minmax(120px, 1.3fr) 28px minmax(70px, 1.5fr) 40px${data.can_fix_presence ? ' 30px' : ''}`, gap: 1.25, alignItems: 'center', py: 1, borderTop: i ? 1 : 0, borderColor: SVC.rowLine }}>
                                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', minWidth: 0 }}>
                                                <Tooltip title={m.pr ? (m.pr.connection === 'online' ? 'הפורטל פתוח עכשיו' : m.pr.connection === 'idle' ? 'הפורטל לא פעיל כרגע' : 'הפורטל סגור') : 'לא התחיל/ה יום'}>
                                                    <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: PRESENCE_DOT[m.pr?.connection || 'offline'], flexShrink: 0 }} />
                                                </Tooltip>
                                                <Box sx={{ minWidth: 0 }}>
                                                    <Typography noWrap sx={{ fontSize: 14, fontWeight: 500 }}>{m.name}</Typography>
                                                    <Typography noWrap sx={{ fontSize: 12, color: m.running ? SVC.warn : SVC.hint }}>
                                                        {sub}{m.pr?.onsite_long ? ' · זמן רב אצל לקוח' : ''}
                                                    </Typography>
                                                </Box>
                                            </Box>
                                            <Typography sx={{ fontSize: 14, fontWeight: 600, textAlign: 'center' }}>{m.open}</Typography>
                                            <Tooltip title={parts.filter(p => p.n).map(p => `${LOAD.find(l => l[0] === p.k)![1]} ${p.n}`).join(' · ') || 'אין פתוחות'}>
                                                <Box sx={{ display: 'flex', height: 8, borderRadius: 4, overflow: 'hidden', bgcolor: SVC.elevated, width: `${Math.max(8, (m.open * 100) / maxOpen)}%` }}>
                                                    {parts.map(p => p.n ? <Box key={p.k} sx={{ flex: p.n, bgcolor: p.c }} /> : null)}
                                                </Box>
                                            </Tooltip>
                                            <Typography sx={{ fontSize: 13, color: 'text.secondary', textAlign: 'left' }}>{hm(m.today)}</Typography>
                                            {data.can_fix_presence && <PresenceFixMenu who={{ user_id: m.id, name: m.name, on_shift: !!m.pr?.on_shift }} onChange={load} />}
                                        </Box>
                                    );
                                })}
                            </Box>
                            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mt: 1 }}>
                                {LOAD.map(([k, l, c]) => <Box key={k} sx={{ display: 'flex', alignItems: 'center', gap: 0.75, fontSize: 12, color: 'text.secondary' }}><Box sx={{ width: 10, height: 10, borderRadius: 0.5, bgcolor: c }} />{l}</Box>)}
                                <Typography sx={{ fontSize: 12, color: SVC.hint }}>· פתוחות · היום (שעות)</Typography>
                            </Box>
                        </Paper>
                        {data.companies.length > 0 && <Paper variant="outlined" sx={{ ...cardSx, p: 2 }} data-testid="svc-companies">
                            <Typography sx={{ fontSize: 14, fontWeight: 600, mb: 0.75 }}>לקוחות עם הכי הרבה קריאות פתוחות</Typography>
                            {data.companies.map((c, i) => (
                                <Box key={i} component={RouterLink} to={`/service-calls?q=${encodeURIComponent(c.name || '')}`}
                                    sx={{ display: 'grid', gridTemplateColumns: 'minmax(100px, 1.4fr) 1fr 28px', gap: 1.25, alignItems: 'center', py: 0.5, textDecoration: 'none', color: 'inherit', borderRadius: 1, '&:hover': { bgcolor: SVC.elevated } }}>
                                    <Typography noWrap sx={{ fontSize: 13.5 }}>{c.name || '—'}</Typography>
                                    <Box sx={{ height: 4, borderRadius: 2, bgcolor: '#1E3A5F', width: `${Math.max(6, (c.open * 100) / maxCo)}%` }} />
                                    <Typography sx={{ fontSize: 13, fontWeight: 600, textAlign: 'left' }}>{c.open}</Typography>
                                </Box>
                            ))}
                        </Paper>}
                    </Box>
                </Box>
                <Paper variant="outlined" sx={{ ...cardSx, p: 2, mt: 2 }} id="svc-journal" data-testid="svc-journal">
                    <Box role="button" tabIndex={0} onClick={() => setJournal(!journal)} onKeyDown={e => { if (e.key === 'Enter') setJournal(!journal); }}
                        sx={{ display: 'flex', alignItems: 'center', gap: 1, cursor: 'pointer' }} data-testid="svc-journal-toggle">
                        <Typography sx={{ fontSize: 16, fontWeight: 600 }}>יומן כללים</Typography>
                        <Typography sx={{ fontSize: 13, color: 'text.secondary', flex: 1 }}>{todayHits ? `${todayHits} היום` : 'אין היום'}</Typography>
                        {journal ? <LessIcon /> : <ExpandIcon />}
                    </Box>
                    <Collapse in={journal}>
                        <Typography variant="caption" color="text.secondary" display="block" sx={{ my: 1 }}>מה הכללים האוטומטיים מצאו (הם רק רושמים ומתריעים). ההגדרות — «כללים אוטומטיים» בהגדרות המודול.</Typography>
                        {data.journal.length === 0 && <Typography variant="body2" color="text.secondary">הכללים עוד לא מצאו דבר.</Typography>}
                        {data.journal.map(x => (
                            <Box key={x.id} sx={{ py: 0.5, borderBottom: 1, borderColor: SVC.rowLine, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Typography variant="caption" color="text.secondary" sx={{ minWidth: 110 }}>{new Date(x.at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}</Typography>
                                <Chip size="small" label={x.label} color={x.rule === 'vip_untaken' ? 'error' : 'warning'} variant="outlined" />
                                {x.vip && <Tooltip title="קריאת VIP"><StarIcon fontSize="small" color="warning" /></Tooltip>}
                                <DocLink docno={x.docno} onOpen={openT} />
                                <Typography variant="body2" sx={{ flex: 1 }}>{x.company || ''} · {x.details}</Typography>
                            </Box>
                        ))}
                    </Collapse>
                </Paper>
            </>}
            </PeekLayout>
        </Box>
    );
};

export default ServiceCallsDashboardPage;
