/**
 * «קריאות שירות» — «לוח המנהל» (CONCEPT.md §12–§14, stage 2b): the manager of the day, the tiles, the team's load, the
 * customers' load and «דורש החלטה». Our copy only (routers/service_calls.py /dashboard, /duty).
 * Redesign 2026-11-22 (the owner's «Service Calls v2» handoff): a one-line duty strip («שינוי תורנות» opens the form), «דורש תשומת לב
 * עכשיו» (four tiles, red when not zero), the flow strip, then «דורש החלטה» beside the team with a load bar per technician; the rules
 * journal is folded (open from «בלי תנועה» or #svc-journal).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink, useLocation } from 'react-router-dom';
import { Box, Button, Chip, CircularProgress, Collapse, Link, MenuItem, Paper, TextField, Tooltip, Typography } from '@mui/material';
import { ExpandLess as LessIcon, ExpandMore as ExpandIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcDashboard, SvcDuty } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { PresencePanel } from '../components/ServiceCalls/SvcPresence';
import { IncidentsPanel } from '../components/ServiceCalls/SvcIncidents';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

const ATTENTION: [string, string, string][] = [
    ['vip_unassigned', 'VIP בלי מטפל', '/service-calls'], ['sla_breached', 'חריגה מ-SLA', '/service-calls?sla=breached'],
    ['writes_failed', 'עדכונים שלא עברו', '/service-calls'], ['stale', 'בלי תנועה', '#svc-journal'],
];
/** what each tile counts — on hover (owner 2026-11-23) */
const TILE_HINT: Record<string, string> = {
    vip_unassigned: 'קריאות VIP פתוחות שאף אחד לא לקח',
    sla_breached: 'קריאות שעברו את יעד ה-SLA — לחיצה פותחת אותן בתור',
    writes_failed: 'עדכונים ל-Priority שנכשלו או בהתנגשות — בכרטיס של הקריאה: «שוב» או «ביטול»',
    open: 'כל הקריאות הפתוחות', unassigned: 'קריאות פתוחות בלי מטפל', in_progress: 'קריאות במצב «בטיפול»',
    replied: 'קריאות שהלקוח השיב בהן אחרי הפעולה האחרונה של טכנאי', follow_up_due: 'קריאות «ממתינה» שהגיע «עד מתי» שלהן',
    sla_risk: 'קריאות מעל סף ההתראה האחרון של ה-SLA — לחיצה פותחת אותן בתור', onsite_pool: 'קריאות שמחכות ליציאה ללקוח — לחיצה פותחת את «יציאות לשטח»',
    lab: 'מכשירים במעבדה — לחיצה פותחת את לוח המעבדה', quotes_open: 'הצעות מחיר שעוד לא נענו — לחיצה פותחת את לוח ההצעות',
};
const FLOW: [string, string, string][] = [
    ['open', 'פתוחות', '/service-calls'], ['unassigned', 'בלי מטפל', '/service-calls'], ['in_progress', 'בטיפול', '/service-calls'],
    ['replied', 'הלקוח השיב', '/service-calls'], ['follow_up_due', 'מועד מעקב הגיע', '/service-calls'], ['sla_risk', 'בסיכון SLA', '/service-calls?sla=risk'],
    ['onsite_pool', 'ממתינות להגעה', '/service-calls/boards?tab=field'], ['lab', 'במעבדה', '/service-calls/boards?tab=lab'],
    ['quotes_open', 'הצעות פתוחות', '/service-calls/boards?tab=quotes'],
];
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
    const today = d.days.find(x => x.day === d.today);
    const act = async (fn: () => Promise<SvcDuty>) => {
        try { setD(await fn()); onChange(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Paper variant="outlined" sx={{ ...cardSx, px: 2, py: 1.5, mb: 2 }} data-testid="svc-duty">
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                <Box sx={{ width: 36, height: 36, borderRadius: '50%', bgcolor: today ? SVC.sky : '#FFF4D6', color: today ? 'primary.dark' : '#8A5A00', fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                    {today ? today.name.trim().charAt(0) : '?'}
                </Box>
                <Box sx={{ flex: 1, minWidth: 200 }}>
                    <Typography sx={{ fontSize: 15, fontWeight: 600 }} title="המנהל התורן משבץ קריאות לכל אחד («שיבוץ ל…»), מתכנן יציאות לאחרים ומקבל את ההתראות של המנהל">
                        מנהל תורן היום: {today ? today.name : <Box component="span" sx={{ color: 'warning.dark' }}>לא הוגדר</Box>}
                    </Typography>
                    {d.days.filter(x => x.day !== d.today).length > 0 && (
                        <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                            הבאים: {d.days.filter(x => x.day !== d.today).map(x => `${new Date(x.day).toLocaleDateString('he-IL')} — ${x.name}`).join(' · ')}
                        </Typography>
                    )}
                </Box>
                {d.duty_self && user && today?.user_id !== user.id && (
<Tooltip describeChild title="קובע אותך כמנהל/ת התורן/ית של היום — רק לעצמך ורק להיום"><Button variant="contained" size="small" data-testid="svc-duty-me" onClick={() => act(() => api.svcSetDuty(user.id))}>אני מנהל/ת תורן/ית היום</Button></Tooltip>
                )}
                {today && (d.can_set || today.user_id === user?.id) && <Tooltip describeChild title="ביטול התורנות של היום — אין מנהל תורן עד שמישהו נקבע"><Button size="small" color="inherit" onClick={() => act(() => api.svcClearDuty())}>ביטול</Button></Tooltip>}
                {d.can_set && <Tooltip describeChild title="שינוי תורנות — קובעים מנהל תורן לכל יום"><Button size="small" variant="outlined" onClick={() => setEdit(!edit)} data-testid="svc-duty-edit">שינוי תורנות</Button></Tooltip>}
            </Box>
            <Collapse in={edit && d.can_set} unmountOnExit>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 1.5 }}>
                    <TextField select size="small" label="מנהל תורן" value={who} onChange={e => setWho(e.target.value)} sx={{ minWidth: 170 }}>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField type="date" size="small" label="ליום" value={day || d.today} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <Tooltip describeChild title="קובע את מי שנבחר כמנהל התורן ליום שנבחר"><span><Button size="small" variant="outlined" disabled={!who} onClick={() => act(() => api.svcSetDuty(who, day || d.today))}>קביעה</Button></span></Tooltip>
                </Box>
            </Collapse>
        </Paper>
    );
};

const ServiceCallsDashboardPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcDashboard | null>(null);
    const { hash } = useLocation();
    const [journal, setJournal] = useState(hash === '#svc-journal');
    const todayHits = data ? data.journal.filter(x => new Date(x.at).toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' }) === data.day).length : 0;
    const load = useCallback(() => api.svcDashboard().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); const h = setInterval(load, 60000); return () => clearInterval(h); }, [load]);
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-dashboard">
            <SvcModuleNav />
            <DutyBox onChange={load} />
            {!data ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <Typography sx={{ fontSize: 13, fontWeight: 600, color: 'text.secondary', mb: 1 }} title="מה צריך טיפול עכשיו; אריח שאינו אפס — אדום">דורש תשומת לב עכשיו</Typography>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' }, mb: 2 }} data-testid="svc-attention">
                    {ATTENTION.map(([k, label, to]) => {
                        const n = data.tiles[k] ?? 0;
                        const hot = n > 0;
                        const inner = <>
                            <Typography sx={{ fontSize: 30, fontWeight: 700, lineHeight: 1.2, color: hot ? '#D32F2F' : 'text.primary' }}>{n}</Typography>
                            <Typography sx={{ fontSize: 13, color: hot ? '#C62828' : 'text.secondary' }}>{label}</Typography>
                        </>;
                        const sx = { ...cardSx, p: 2, textDecoration: 'none', color: 'inherit', display: 'block', bgcolor: hot ? '#FFF5F5' : 'background.paper', borderColor: hot ? '#FFCDD2' : SVC.border };
                        return k === 'stale'
                            ? <Paper key={k} variant="outlined" component="a" href="#svc-journal" onClick={() => setJournal(true)} sx={sx} title={`משויכות / בטיפול בלי תנועה ${data.stale_hours}+ שעות`}>{inner}</Paper>
                            : <Paper key={k} variant="outlined" component={RouterLink} to={to} sx={sx} title={TILE_HINT[k]}>{inner}</Paper>;
                    })}
                </Box>
                <Paper variant="outlined" sx={{ ...cardSx, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', mb: 2, overflow: 'hidden' }} data-testid="svc-tiles">
                    {FLOW.map(([k, label, to]) => (
                        <Box key={k} component={RouterLink} to={to} title={TILE_HINT[k]} sx={{ px: 2, py: 1.5, textDecoration: 'none', color: 'inherit', borderInlineStart: 1, borderColor: SVC.rowLine, '&:hover': { bgcolor: SVC.elevated } }}>
                            <Typography sx={{ fontSize: 20, fontWeight: 600 }}>{data.tiles[k] ?? 0}</Typography>
                            <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{label}</Typography>
                        </Box>
                    ))}
                </Paper>
                <IncidentsPanel />
                <PresencePanel rows={data.presence} isManager={data.is_manager} onChange={load} />
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, alignItems: 'start' }}>
                    <Paper variant="outlined" sx={{ ...cardSx, p: 2 }} data-testid="svc-decide">
                        <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1 }} title="קריאות בלי מטפל מהחודש האחרון (VIP ראשונות), קריאות שמועד המעקב שלהן הגיע, ועדכונים ל-Priority שלא עברו">דורש החלטה</Typography>
                        {data.decide.length === 0 && <Typography variant="body2" color="text.secondary">אין.</Typography>}
                        {data.decide.map((x, i) => (
                            <Box key={`${x.docno}-${i}`} sx={{ py: 1, borderTop: i ? 1 : 0, borderColor: SVC.rowLine, display: 'flex', gap: 1, alignItems: 'center' }}>
                                {x.vip ? <Tooltip title="קריאת VIP"><StarIcon sx={{ fontSize: 16, color: '#FFB300' }} /></Tooltip> : <Box sx={{ width: 16 }} />}
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography noWrap sx={{ fontSize: 14, fontWeight: 500 }}>{x.details || '—'}</Typography>
                                    <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                                        <Box component="span" sx={{ fontFamily: SVC.mono }}><bdi dir="ltr">{x.docno}</bdi></Box> · {x.company || ''}{x.owner ? ` · אצל ${x.owner}` : ''}
                                    </Typography>
                                </Box>
                                <Chip size="small" label={x.why} title="למה הקריאה דורשת החלטה" sx={{ height: 22, borderRadius: '6px', ...(x.why.includes('VIP') || x.why.includes('SLA') || x.why.includes('Priority') ? { bgcolor: '#FFEBEE', color: '#C62828' } : { bgcolor: '#FFF4D6', color: '#8A5A00' }) }} />
                                <Tooltip describeChild title="פתיחת דף הקריאה — שם «שיבוץ ל…»"><Button size="small" variant="outlined" component={RouterLink} to={`/service-calls/ticket/${encodeURIComponent(x.docno)}`} sx={{ minWidth: 0 }}>פתיחה</Button></Tooltip>
                            </Box>
                        ))}
                    </Paper>
                    <Paper variant="outlined" sx={{ ...cardSx, p: 2 }} data-testid="svc-team">
                        <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1 }} title="לכל טכנאי: חיבור לפורטל, מצב או טיימר, קריאות פתוחות, פס עומס וזמן רשום היום">הצוות</Typography>
                        {data.technicians.length === 0 && <Typography variant="body2" color="text.secondary">אין.</Typography>}
                        {(() => {
                            const max = Math.max(1, ...data.technicians.map(t => t.open));
                            return data.technicians.map((t, i) => {
                                const pr = data.presence.find(p => p.user_id === t.user_id);
                                const parts = LOAD.map(([k, , c]) => ({ k, c, n: k === 'waiting' ? Object.entries(t.states).filter(([s]) => s !== 'assigned' && s !== 'in_progress').reduce((a, [, n]) => a + n, 0) : t.states[k] || 0 }));
                                return (
                                    <Box key={t.user_id} sx={{ display: 'grid', gridTemplateColumns: 'minmax(120px, 1.2fr) 32px minmax(80px, 1.5fr) 44px', gap: 1.25, alignItems: 'center', py: 1, borderTop: i ? 1 : 0, borderColor: SVC.rowLine }}>
                                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', minWidth: 0 }}>
                                            <Tooltip title={pr ? `${pr.connection === 'online' ? 'מחובר/ת לפורטל' : pr.connection === 'idle' ? 'לא פעיל/ה בפורטל כרגע' : 'לא מחובר/ת לפורטל'} — רק סימן טכני` : 'לא התחיל/ה יום'}>
                                                <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: PRESENCE_DOT[pr?.connection || 'offline'], flexShrink: 0 }} />
                                            </Tooltip>
                                            <Box sx={{ minWidth: 0 }}>
                                                <Typography noWrap sx={{ fontSize: 14, fontWeight: 500 }}>{t.name}</Typography>
                                                <Typography noWrap title={t.running ? 'הטיימר רץ עכשיו על הקריאה הזו' : 'הזמינות מ«הנוכחות שלי»'} sx={{ fontSize: 12, color: t.running ? '#B26A00' : SVC.hint }}>{t.running ? `טיימר · ${t.running}` : pr ? pr.status_label : ''}</Typography>
                                            </Box>
                                        </Box>
                                        <Typography title="קריאות פתוחות אצל הטכנאי" sx={{ fontSize: 14, fontWeight: 600, textAlign: 'center' }}>{t.open}</Typography>
                                        <Tooltip title={parts.filter(p => p.n).map(p => `${LOAD.find(l => l[0] === p.k)![1]} ${p.n}`).join(' · ') || 'אין פתוחות'}>
                                            <Box sx={{ display: 'flex', height: 8, borderRadius: 4, overflow: 'hidden', bgcolor: SVC.elevated, width: `${Math.max(8, (t.open * 100) / max)}%` }}>
                                                {parts.map(p => p.n ? <Box key={p.k} sx={{ flex: p.n, bgcolor: p.c }} /> : null)}
                                            </Box>
                                        </Tooltip>
                                        <Typography title="זמן שנרשם היום (שעות:דקות)" sx={{ fontSize: 13, color: 'text.secondary', textAlign: 'left' }}>{hm(t.today_min)}</Typography>
                                    </Box>
                                );
                            });
                        })()}
                        <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mt: 1 }}>
                            {LOAD.map(([k, l, c]) => <Box key={k} sx={{ display: 'flex', alignItems: 'center', gap: 0.75, fontSize: 12, color: 'text.secondary' }}><Box sx={{ width: 10, height: 10, borderRadius: 0.5, bgcolor: c }} />{l}</Box>)}
                            <Typography sx={{ fontSize: 12, color: SVC.hint }}>· פתוחות · היום (שעות)</Typography>
                        </Box>
                        {data.companies.length > 0 && <>
                            <Typography sx={{ fontSize: 13, fontWeight: 600, color: 'text.secondary', mt: 2, mb: 0.5 }}>לקוחות עם הכי הרבה קריאות פתוחות</Typography>
                            <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
                                {data.companies.map((c, i) => <Chip key={i} size="small" variant="outlined" label={`${c.name || '—'} · ${c.open}`} title="הלקוח וכמה קריאות פתוחות יש לו" />)}
                            </Box>
                        </>}
                    </Paper>
                </Box>
                <Paper variant="outlined" sx={{ ...cardSx, p: 2, mt: 2 }} id="svc-journal" data-testid="svc-journal">
                    <Box role="button" tabIndex={0} onClick={() => setJournal(!journal)} onKeyDown={e => { if (e.key === 'Enter') setJournal(!journal); }}
                        title={journal ? 'קיפול היומן' : 'פתיחת יומן הכללים — מה הכללים האוטומטיים מצאו'}
                        sx={{ display: 'flex', alignItems: 'center', gap: 1, cursor: 'pointer' }} data-testid="svc-journal-toggle">
                        <Typography sx={{ fontSize: 16, fontWeight: 600 }}>יומן כללים</Typography>
                        <Typography sx={{ fontSize: 13, color: 'text.secondary', flex: 1 }}>{todayHits ? `${todayHits} היום` : 'אין היום'}</Typography>
                        {journal ? <LessIcon /> : <ExpandIcon />}
                    </Box>
                    <Collapse in={journal}>
                        <Typography variant="caption" color="text.secondary" display="block" sx={{ my: 1 }}>מה הכללים האוטומטיים מצאו (הם רק רושמים ומתריעים). ההגדרות — «כללים אוטומטיים» בהגדרות המודול.</Typography>
                        {data.journal.length === 0 && <Typography variant="body2" color="text.secondary">עוד אין רשומות.</Typography>}
                        {data.journal.map(x => (
                            <Box key={x.id} sx={{ py: 0.5, borderBottom: 1, borderColor: SVC.rowLine, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Typography variant="caption" color="text.secondary" sx={{ minWidth: 110 }}>{new Date(x.at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}</Typography>
                                <Chip size="small" label={x.label} color={x.rule === 'vip_untaken' ? 'error' : 'warning'} variant="outlined" title="איזה כלל אוטומטי מצא את הקריאה" />
                                {x.vip && <Tooltip title="קריאת VIP"><StarIcon fontSize="small" color="warning" /></Tooltip>}
                                <Link component={RouterLink} to={`/service-calls/ticket/${encodeURIComponent(x.docno)}`}><bdi dir="ltr">{x.docno}</bdi></Link>
                                <Typography variant="body2" sx={{ flex: 1 }}>{x.company || ''} · {x.details}</Typography>
                            </Box>
                        ))}
                    </Collapse>
                </Paper>
            </>}
        </Box>
    );
};

export default ServiceCallsDashboardPage;
