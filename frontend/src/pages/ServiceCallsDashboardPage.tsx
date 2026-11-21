/**
 * «קריאות שירות» — «לוח המנהל» (CONCEPT.md §12–§14, stage 2b): the manager of the day, the tiles, the team's load, the
 * customers' load and «דורש החלטה». Our copy only (routers/service_calls.py /dashboard, /duty).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Box, Button, Chip, CircularProgress, Link, MenuItem, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcDashboard, SvcDuty } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { PresencePanel } from '../components/ServiceCalls/SvcPresence';
import { IncidentsPanel } from '../components/ServiceCalls/SvcIncidents';

const TILES: [string, string, string][] = [
    ['open', 'פתוחות', '/service-calls'], ['unassigned', 'בלי מטפל', '/service-calls'], ['vip_unassigned', 'VIP בלי מטפל', '/service-calls'],
    ['in_progress', 'בטיפול', '/service-calls'], ['replied', 'הלקוח השיב', '/service-calls'], ['follow_up_due', 'מועד מעקב הגיע', '/service-calls'],
    ['onsite_pool', 'ממתינות להגעה', '/service-calls/boards?tab=field'], ['lab', 'במעבדה', '/service-calls/boards?tab=lab'],
    ['quotes_open', 'הצעות פתוחות', '/service-calls/boards?tab=quotes'], ['writes_failed', 'עדכונים שלא עברו', '/service-calls'],
    ['sla_breached', 'חריגה מ-SLA', '/service-calls?sla=breached'], ['sla_risk', 'בסיכון SLA', '/service-calls?sla=risk'],
    ['stale', 'בלי תנועה', '#svc-journal'],
];
const STATE: Record<string, string> = { assigned: 'משויכות', in_progress: 'בטיפול', waiting: 'ממתינות', onsite: 'הגעה', quote: 'הצעה', lab: 'מעבדה' };
const hm = (m: number) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;

const DutyBox: React.FC<{ onChange: () => void }> = ({ onChange }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<SvcDuty | null>(null);
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [who, setWho] = useState('');
    const [day, setDay] = useState('');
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
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }} data-testid="svc-duty">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>
                    מנהל תורן היום: {today ? today.name : <Box component="span" sx={{ color: 'warning.main' }}>לא הוגדר</Box>}
                </Typography>
                {d.duty_self && user && today?.user_id !== user.id && (
                    <Button variant="contained" size="small" data-testid="svc-duty-me" onClick={() => act(() => api.svcSetDuty(user.id))}>אני מנהל/ת תורן/ית היום</Button>
                )}
                {today && (d.can_set || today.user_id === user?.id) && <Button size="small" color="inherit" onClick={() => act(() => api.svcClearDuty())}>ביטול</Button>}
            </Box>
            {d.can_set && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 1.5 }}>
                    <TextField select size="small" label="מנהל תורן" value={who} onChange={e => setWho(e.target.value)} sx={{ minWidth: 170 }}>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField type="date" size="small" label="ליום" value={day || d.today} onChange={e => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />
                    <Button size="small" variant="outlined" disabled={!who} onClick={() => act(() => api.svcSetDuty(who, day || d.today))}>קביעה</Button>
                </Box>
            )}
            {d.days.filter(x => x.day !== d.today).length > 0 && (
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                    הבאים: {d.days.filter(x => x.day !== d.today).map(x => `${new Date(x.day).toLocaleDateString('he-IL')} — ${x.name}`).join(' · ')}
                </Typography>
            )}
        </Paper>
    );
};

const ServiceCallsDashboardPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcDashboard | null>(null);
    const load = useCallback(() => api.svcDashboard().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); const h = setInterval(load, 60000); return () => clearInterval(h); }, [load]);
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-dashboard">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>קריאות שירות — לוח המנהל</Typography>
                <Button component={RouterLink} to="/service-calls/tv" target="_blank" size="small" color="inherit">מסך טלוויזיה</Button>
                <Button component={RouterLink} to="/service-calls" size="small" variant="outlined">לתור הקריאות</Button>
            </Box>
            <DutyBox onChange={load} />
            {!data ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(5, 1fr)' }, mb: 2 }} data-testid="svc-tiles">
                    {TILES.map(([k, label, to]) => (
                        <Paper key={k} component={RouterLink} to={to} variant="outlined" sx={{ p: 1.5, borderRadius: 3, textDecoration: 'none', color: 'inherit' }} title={k === 'stale' ? `משויכות / בטיפול בלי תנועה ${data.stale_hours}+ שעות` : undefined}>
                            <Typography variant="h4" fontWeight={700} color={(k === 'vip_unassigned' || k === 'writes_failed') && data.tiles[k] ? 'error' : 'text.primary'}>{data.tiles[k] ?? 0}</Typography>
                            <Typography variant="body2" color="text.secondary">{label}</Typography>
                        </Paper>
                    ))}
                </Box>
                <IncidentsPanel />
                <PresencePanel rows={data.presence} isManager={data.is_manager} onChange={load} />
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="svc-decide">
                        <Typography variant="h6" fontWeight={700} gutterBottom>דורש החלטה</Typography>
                        {data.decide.length === 0 && <Typography variant="body2" color="text.secondary">אין.</Typography>}
                        {data.decide.map((x, i) => (
                            <Box key={`${x.docno}-${i}`} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'center' }}>
                                {x.vip && <StarIcon fontSize="small" color="warning" />}
                                <Box sx={{ flex: 1 }}>
                                    <Link component={RouterLink} to={`/service-calls?t=${x.docno}`}><bdi dir="ltr">{x.docno}</bdi></Link> · {x.company || ''} · {x.details || ''}
                                    {x.owner && <Typography variant="caption" color="text.secondary"> · אצל {x.owner}</Typography>}
                                </Box>
                                <Chip size="small" label={x.why} color={x.why.includes('VIP') || x.why.includes('Priority') ? 'error' : 'warning'} />
                            </Box>
                        ))}
                    </Paper>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="svc-team">
                        <Typography variant="h6" fontWeight={700} gutterBottom>הצוות</Typography>
                        <Table size="small">
                            <TableHead><TableRow><TableCell>טכנאי</TableCell><TableCell>פתוחות</TableCell><TableCell>לפי מצב</TableCell><TableCell>היום</TableCell></TableRow></TableHead>
                            <TableBody>
                                {data.technicians.map(t => (
                                    <TableRow key={t.user_id}>
                                        <TableCell>{t.name}{t.running && <Chip size="small" color="warning" label={`טיימר · ${t.running}`} sx={{ ml: 1 }} />}</TableCell>
                                        <TableCell>{t.open}</TableCell>
                                        <TableCell sx={{ fontSize: 12 }}>{Object.entries(t.states).map(([k, n]) => `${STATE[k] || k} ${n}`).join(' · ')}</TableCell>
                                        <TableCell>{hm(t.today_min)}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                        <Typography variant="h6" fontWeight={700} sx={{ mt: 2 }} gutterBottom>לקוחות עם הכי הרבה קריאות פתוחות</Typography>
                        {data.companies.map((c, i) => (
                            <Typography key={i} variant="body2">{c.name || '—'} · {c.open}</Typography>
                        ))}
                    </Paper>
                </Box>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mt: 2 }} id="svc-journal" data-testid="svc-journal">
                    <Typography variant="h6" fontWeight={700} gutterBottom>יומן כללים</Typography>
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>מה הכללים האוטומטיים מצאו (הם רק רושמים ומתריעים). ההגדרות — «כללים אוטומטיים» בהגדרות המודול.</Typography>
                    {data.journal.length === 0 && <Typography variant="body2" color="text.secondary">עוד אין רשומות.</Typography>}
                    {data.journal.map(x => (
                        <Box key={x.id} sx={{ py: 0.5, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Typography variant="caption" color="text.secondary" sx={{ minWidth: 110 }}>{new Date(x.at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}</Typography>
                            <Chip size="small" label={x.label} color={x.rule === 'vip_untaken' ? 'error' : 'warning'} variant="outlined" />
                            {x.vip && <StarIcon fontSize="small" color="warning" />}
                            <Link component={RouterLink} to={`/service-calls?t=${x.docno}`}><bdi dir="ltr">{x.docno}</bdi></Link>
                            <Typography variant="body2" sx={{ flex: 1 }}>{x.company || ''} · {x.details}</Typography>
                        </Box>
                    ))}
                </Paper>
            </>}
        </Box>
    );
};

export default ServiceCallsDashboardPage;
