/**
 * «ניהול» → «אבחון מערכת» (owner 2026-10-17; backend services/diagnostics.py): the portal server at a glance — CPU,
 * memory, disks, the services, the database, Redis, backups, the certificate — refreshed every 30 s while the page is
 * open (the backend caches 15 s, reads only Linux / systemd / our DB and Redis). «בדיקה מלאה» runs the real round trips
 * (system.diagnostics write).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, FormControlLabel, LinearProgress, Paper, Switch, Table, TableBody, TableCell, TableHead,
    TableRow, Tooltip, Typography,
} from '@mui/material';
import {
    CheckCircle as OkIcon, Error as ErrorIcon, ExpandLess, ExpandMore, Refresh as RefreshIcon, Speed as FullIcon, WarningAmber as WarnIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';
import type { DiagApp, DiagDatabase, DiagError, DiagFull, DiagRedis, DiagServer, DiagSummary } from '../../types/diagnostics';

const EVERY = 30000;
const isErr = (x: unknown): x is DiagError => !!x && typeof x === 'object' && 'error' in (x as object);
const dur = (s?: number | null) => {
    if (s == null) return '—';
    const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    return d ? `${d} ימים ${h} שע׳` : h ? `${h} שע׳ ${m} דק׳` : `${m} דק׳`;
};
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const tone = (pct: number | null | undefined, warn = 80, bad = 90) => (pct == null ? 'primary' : pct >= bad ? 'error' : pct >= warn ? 'warning' : 'success');

const Card: React.FC<{ title: string; children: React.ReactNode; testid?: string; action?: React.ReactNode }> = ({ title, children, testid, action }) => (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, height: '100%' }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
            <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>{action}
        </Box>
        {children}
    </Paper>
);

const Gauge: React.FC<{ label: string; pct: number | null | undefined; sub: string; warn?: number; bad?: number; hint?: string }> = ({ label, pct, sub, warn, bad, hint }) => (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="diag-gauge">
        <Tooltip title={hint || ''}><Typography variant="body2" color="text.secondary">{label}</Typography></Tooltip>
        <Typography variant="h5" fontWeight={700} sx={{ my: 0.5 }} color={`${tone(pct, warn, bad)}.main`}>{pct == null ? '—' : `${pct}%`}</Typography>
        <LinearProgress variant="determinate" value={Math.min(100, pct || 0)} color={tone(pct, warn, bad)} sx={{ height: 6, borderRadius: 3 }} />
        <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>{sub}</Typography>
    </Paper>
);

const KV: React.FC<{ rows: [string, React.ReactNode][] }> = ({ rows }) => (
    <Table size="small"><TableBody>{rows.map(([k, v]) => (
        <TableRow key={k}><TableCell sx={{ color: 'text.secondary', width: '45%', py: 0.5, borderBottomStyle: 'dashed' }}>{k}</TableCell>
            <TableCell sx={{ py: 0.5, borderBottomStyle: 'dashed' }}>{v ?? '—'}</TableCell></TableRow>
    ))}</TableBody></Table>
);

const StatusIcon: React.FC<{ s: string }> = ({ s }) => (s === 'ok' ? <OkIcon color="success" fontSize="small" /> : s === 'warn' ? <WarnIcon color="warning" fontSize="small" /> : <ErrorIcon color="error" fontSize="small" />);
const Bad: React.FC<{ x: DiagError }> = ({ x }) => <Alert severity="error" sx={{ py: 0 }}>{x.error}</Alert>;

export const DiagnosticsSection: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canFull = checkPermission(user, 'system.diagnostics', 'write');
    const [d, setD] = useState<DiagSummary | null>(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [auto, setAuto] = useState(true);
    const [full, setFull] = useState<DiagFull | null>(null);
    const [running, setRunning] = useState(false);
    const [tables, setTables] = useState(false);
    // the state is set only in the promise callbacks (never synchronously inside an effect)
    const fetchData = useCallback((refresh = false) => api.diagnostics(refresh)
        .then(r => { setD(r); setError(''); }).catch(e => setError(apiErrorText(e, 'הטעינה נכשלה'))), []);
    const load = (refresh = false) => { setLoading(true); fetchData(refresh).finally(() => setLoading(false)); };
    useEffect(() => { fetchData(); }, [fetchData]);
    useEffect(() => {
        if (!auto) return;
        const t = window.setInterval(() => { if (!document.hidden) fetchData(); }, EVERY);
        return () => window.clearInterval(t);
    }, [auto, fetchData]);
    const runFull = async () => {
        setRunning(true);
        try {
            const r = await api.diagnosticsFull();
            setFull(r);
            enqueueSnackbar(`בדיקה מלאה הסתיימה: ${r.counts.ok} תקין, ${r.counts.warn} אזהרות, ${r.counts.error} שגיאות`, { variant: r.counts.error ? 'error' : r.counts.warn ? 'warning' : 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' }); }
        setRunning(false);
    };
    if (error && !d) return <Alert severity="error" action={<Button onClick={() => load(true)}>שוב</Button>}>{error}</Alert>;
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const srv = isErr(d.server) ? null : d.server as DiagServer;
    const db = isErr(d.database) ? null : d.database as DiagDatabase;
    const rd = isErr(d.redis) ? null : d.redis as DiagRedis;
    const app = isErr(d.app) ? null : d.app as DiagApp;
    const procs = isErr(d.processes) ? null : d.processes;
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="diagnostics">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                <Box sx={{ flex: 1, minWidth: 220 }}>
                    <Typography variant="h6" fontWeight={700}>אבחון מערכת</Typography>
                    <Typography variant="caption" color="text.secondary">
                        {srv ? `${srv.hostname} · גרסה ${srv.version} · ` : ''}עודכן {dt(d.at)} · נתונים קלים בלבד; «בדיקה מלאה» בודקת חיבורים בפועל (כ-30 שניות)
                    </Typography>
                </Box>
                <FormControlLabel control={<Switch size="small" checked={auto} onChange={e => setAuto(e.target.checked)} />} label="רענון כל 30 שניות" />
                <Button startIcon={loading ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={() => load(true)} disabled={loading}>רענון</Button>
                {canFull && <Button variant="contained" startIcon={running ? <CircularProgress size={14} color="inherit" /> : <FullIcon />} onClick={runFull} disabled={running}
                    data-testid="diag-full">{running ? 'בודק…' : 'בדיקה מלאה'}</Button>}
            </Paper>

            {d.warnings.length ? (
                <Box sx={{ display: 'grid', gap: 0.75 }} data-testid="diag-warnings">
                    {d.warnings.map(w => <Alert key={w.key} severity={w.level === 'error' ? 'error' : 'warning'} sx={{ py: 0.25 }}><b>{w.title}</b>{w.detail ? ` — ${w.detail}` : ''}</Alert>)}
                </Box>
            ) : <Alert severity="success" data-testid="diag-ok">הכול תקין — אין התראות על השרת, השירותים, מסד הנתונים או הגיבויים.</Alert>}

            {full && (
                <Card title={`תוצאות הבדיקה המלאה · ${dt(full.at)} · ${Math.round(full.duration_ms / 1000)} שניות`} testid="diag-full-results"
                    action={<Box sx={{ display: 'flex', gap: 0.5 }}>
                        <Chip size="small" color="success" label={`תקין ${full.counts.ok}`} /><Chip size="small" color="warning" label={`אזהרות ${full.counts.warn}`} />
                        <Chip size="small" color="error" label={`שגיאות ${full.counts.error}`} /></Box>}>
                    <Table size="small"><TableBody>{full.checks.map(c => (
                        <TableRow key={c.key}>
                            <TableCell sx={{ width: 32 }}><StatusIcon s={c.status} /></TableCell>
                            <TableCell sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{c.label}</TableCell>
                            <TableCell sx={{ color: c.status === 'ok' ? 'text.secondary' : undefined, wordBreak: 'break-word' }}>{c.detail || '—'}</TableCell>
                            <TableCell sx={{ color: 'text.secondary', whiteSpace: 'nowrap' }} dir="ltr">{c.ms != null ? `${c.ms} ms` : ''}</TableCell>
                        </TableRow>
                    ))}</TableBody></Table>
                </Card>
            )}

            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                <Gauge label="מעבד (CPU)" pct={srv?.cpu.usage ?? null} sub={srv ? `עומס ${srv.cpu.load.map(x => x.toFixed(2)).join(' / ')} · ${srv.cpu.count} ליבות` : '—'}
                    hint="שימוש ברגע זה; העומס — ממוצע 1 / 5 / 15 דקות (מעל מספר הליבות = השרת עמוס)" />
                <Gauge label="זיכרון (RAM)" pct={srv?.memory.used_pct ?? null} sub={srv ? `פנוי ${srv.memory.available_h} מתוך ${srv.memory.total_h}` : '—'} warn={85} />
                {d.disks.map(x => <Gauge key={x.path} label={`דיסק — ${x.label}`} pct={x.used_pct} sub={`פנוי ${x.free_h} מתוך ${x.total_h}`} warn={80} bad={92}
                    hint={x.inodes_pct != null ? `${x.path} · inodes בשימוש ${x.inodes_pct}%` : x.path} />)}
                <Gauge label="Swap" pct={srv?.memory.swap_used_pct ?? null} sub={srv ? `מתוך ${srv.memory.swap_total_h}` : '—'} warn={30} bad={60}
                    hint="שימוש גבוה ב-Swap = השרת חסר זיכרון ונהיה איטי" />
            </Box>

            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                <Card title="שירותים" testid="diag-services">
                    <Table size="small">
                        <TableHead><TableRow><TableCell /><TableCell>שירות</TableCell><TableCell>פועל מאז</TableCell><TableCell>זיכרון</TableCell><TableCell>הפעלות מחדש</TableCell></TableRow></TableHead>
                        <TableBody>{d.services.map(u => (
                            <TableRow key={u.unit}>
                                <TableCell sx={{ width: 32 }}><StatusIcon s={u.state === 'active' ? 'ok' : u.state === 'missing' ? 'warn' : 'error'} /></TableCell>
                                <TableCell><Typography variant="body2" fontWeight={600}>{u.label}</Typography>
                                    <Typography variant="caption" color="text.secondary" dir="ltr">{u.unit}{u.state !== 'active' ? ` · ${u.state === 'missing' ? 'לא מותקן' : `${u.state}/${u.sub}`}` : ''}</Typography></TableCell>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(u.since)}</TableCell>
                                <TableCell dir="ltr">{u.memory_h || '—'}</TableCell>
                                <TableCell>{u.restarts ?? '—'}</TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                    {procs && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                        תהליכי הפורטל: API {procs.api?.rss_h} ({procs.api?.count}) · worker {procs.worker?.rss_h} ({procs.worker?.count}) · beat {procs.beat?.rss_h} ({procs.beat?.count})</Typography>}
                </Card>

                <Card title="השרת">
                    {srv ? <KV rows={[
                        ['שם השרת', <bdi dir="ltr">{srv.hostname}</bdi>], ['מערכת הפעלה', srv.os], ['ליבה (kernel)', <bdi dir="ltr">{srv.kernel}</bdi>],
                        ['Python', srv.python], ['גרסת הפורטל', srv.version], ['השרת פועל', dur(srv.uptime_s)], ['שעון השרת', dt(srv.time_utc)],
                    ]} /> : <Bad x={d.server as DiagError} />}
                </Card>

                <Card title="מסד הנתונים (PostgreSQL)" testid="diag-db" action={db && <Button size="small" endIcon={tables ? <ExpandLess /> : <ExpandMore />} onClick={() => setTables(!tables)}>טבלאות</Button>}>
                    {db ? <>
                        <KV rows={[
                            ['גרסה', db.version], ['גודל', db.size_h], ['זמן תגובה', `${db.latency_ms} ms`],
                            ['חיבורים', `${db.connections_total} מתוך ${db.max_connections}${db.connections.active ? ` · פעילים ${db.connections.active}` : ''}`],
                            ['פגיעות במטמון', db.cache_hit_pct != null ? `${db.cache_hit_pct}%` : '—'],
                            ['מיגרציות', db.migration.ok ? <Chip size="small" color="success" label="מעודכן" /> : db.migration.ok === false ? <Chip size="small" color="error" label={`לא מעודכן (${db.migration.current.join(',')} ← ${db.migration.heads.join(',')})`} /> : '—'],
                            ['השאילתה הארוכה כרגע', db.longest_query_s ? `${Math.round(db.longest_query_s)} שניות` : 'אין'],
                            ['Deadlocks (מאז ההפעלה)', db.deadlocks], ['פועל מאז', dt(db.started_at)],
                            ['תוספים', <span dir="ltr" data-testid="diag-db-extensions">{(db.extensions || []).map(e => `${e.name} ${e.version}`).join(', ') || '—'}</span>],
                        ]} />
                        <Collapse in={tables}>
                            <Table size="small" sx={{ mt: 1 }}><TableHead><TableRow><TableCell>טבלה</TableCell><TableCell>גודל</TableCell><TableCell>שורות</TableCell><TableCell>מתות</TableCell></TableRow></TableHead>
                                <TableBody>{db.tables.map(t => <TableRow key={t.name}><TableCell dir="ltr">{t.name}</TableCell><TableCell dir="ltr">{t.size_h}</TableCell>
                                    <TableCell>{t.rows.toLocaleString()}</TableCell><TableCell>{t.dead.toLocaleString()}</TableCell></TableRow>)}</TableBody></Table>
                        </Collapse>
                    </> : <Bad x={d.database as DiagError} />}
                </Card>

                <Card title="Redis ו-Celery">
                    {rd ? <KV rows={[
                        ['גרסה', rd.version], ['זמן תגובה', `${rd.latency_ms} ms`], ['זיכרון', rd.used_memory_h], ['מפתחות', rd.keys.toLocaleString()],
                        ['חיבורים', rd.clients], ['משימות ממתינות בתור', <b style={{ color: rd.celery_queue >= 100 ? '#d32f2f' : undefined }}>{rd.celery_queue}</b>],
                        ['Celery beat — לוח הזמנים עודכן', app?.beat_file_age_s != null ? `לפני ${dur(app.beat_file_age_s)}` : '—'], ['פועל', dur(rd.uptime_s)],
                    ]} /> : <Bad x={d.redis as DiagError} />}
                </Card>

                <Card title="גיבויים, תעודה וכניסות">
                    {app ? <KV rows={[
                        ['הגיבוי האחרון', app.backup.last_at ? `${dt(app.backup.last_at)} · ${app.backup.last_size_h}` : <Chip size="small" color="warning" label="אין גיבוי" />],
                        ['גיבויים בתיקייה', `${app.backup.count} · ${app.backup.size_h}`], ['גיבוי אוטומטי', app.backup.auto ? 'פעיל' : 'כבוי'],
                        ['תעודת SSL של הפורטל', app.tls ? `עד ${new Date(app.tls.not_after).toLocaleDateString('he-IL')} (עוד ${app.tls.days} ימים)` : 'לא מנוהלת בפורטל'],
                        ['כניסות ב-24 שעות', `${app.logins_24h.ok} מוצלחות · ${app.logins_24h.failed} כושלות${app.logins_24h.locked ? ` · ${app.logins_24h.locked} נעילות` : ''}`],
                        ['משתמשים פעילים', app.users],
                    ]} /> : <Bad x={d.app as DiagError} />}
                </Card>
            </Box>
        </Box>
    );
};
