/**
 * Mail2Priority panel: agent status, last run log, the weekly e-mail journal.
 * Ported from the original static/js/dashboard.js: the status is polled continuously
 * (5 s idle, 1.5 s while a pass runs, paused while the tab is hidden); when a pass finishes
 * (manual or scheduled) the journal and the schedule refresh.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
    InputAdornment, Paper, Radio, RadioGroup, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField,
    Tooltip, Typography,
} from '@mui/material';
import {
    Close as CloseIcon, History as ResetIcon, PauseCircle as PauseIcon, PlayCircle as ResumeIcon, ListAlt as LogIcon, PlayArrow as RunIcon, Refresh as RefreshIcon,
    Search as SearchIcon, SmartToy as AgentIcon, Inventory2 as JournalIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M2pEmail, M2pWorkerStatus } from '../../types/mail2priority';
import { BadgeTone, formatDateTime, m2pError, TONE_COLOR } from './common';

const STATUS_POLL_IDLE_MS = 5000;
const STATUS_POLL_RUNNING_MS = 1500;
const JOURNAL_POLL_MS = 30000;

const ACTION_LABELS: Record<string, [string, BadgeTone]> = {
    ticket_created: ['קריאה נפתחה', 'ok'],
    reply_added: ['נוסף לקריאה', 'ok'],
    ignored: ['התעלמות (שולח ברשימה)', 'muted'],
    no_client: ['No client', 'warn'],
    many_companies: ['Many Companies', 'warn'],
    error: ['Error', 'err'],
    not_found: ['לא נמצא בתיקייה', 'muted'],
};
const ATTENTION = new Set(['no_client', 'many_companies', 'error']);
const RETRYABLE = new Set(['no_client', 'error', 'not_found']);

const AUTOREPLY_LABELS: Record<string, [string, BadgeTone]> = {
    sent: ['✉️ נשלח מענה אוטומטי', 'ok'],
    mock: ['✉️ מענה (MOCK) — לא נשלח', 'muted'],
    skipped: ['✉️ מענה לא נשלח', 'muted'],
    error: ['✉️ שגיאה בשליחת מענה', 'err'],
};

const LOG_COLORS: [string, string][] = [
    ['✅', '#22c55e'], ['❌', '#ef4444'], ['⚠️', '#f59e0b'], ['🚫', '#f97316'],
    ['🚀', '#5b7fff'], ['📧', '#38bdf8'], ['📬', '#22c55e'], ['📭', '#9da4c9'],
    ['💥', '#ef4444'], ['🔁', '#f59e0b'], ['📝', '#a78bfa'], ['🔍', '#9da4c9'], ['🔎', '#38bdf8'],
    ['📎', '#38bdf8'], ['👆', '#a78bfa'], ['🔗', '#38bdf8'], ['📊', '#5b7fff'], ['⏹️', '#f59e0b'],
];
const LOG_ICON_RE = new RegExp(`(${LOG_COLORS.map(([i]) => i).join('|')})`, 'u');

type Filter = 'all' | 'ticket_created' | 'reply_added' | 'attention' | 'pending';
const FILTERS: [Filter, string, BadgeTone | 'all'][] = [
    ['all', 'הכל', 'all'], ['ticket_created', 'קריאה נפתחה', 'ok'], ['reply_added', 'נוסף לקריאה', 'ok'],
    ['attention', 'דורש טיפול', 'warn'], ['pending', 'בתהליך', 'muted'],
];

function rowCategory(r: M2pEmail): string {
    if (r.status !== 'done') return 'pending';
    if (r.action && ATTENTION.has(r.action)) return 'attention';
    return r.action || '';
}

/** The last run log: the original colored the emoji markers of every line. */
const LogText: React.FC<{ text: string }> = ({ text }) => (
    <>
        {text.split(LOG_ICON_RE).map((part, i) => {
            const color = LOG_COLORS.find(([icon]) => icon === part)?.[1];
            return color ? <span key={i} style={{ color }}>{part}</span> : <React.Fragment key={i}>{part}</React.Fragment>;
        })}
    </>
);

interface Props {
    canWrite: boolean;
    onModeChange: (isMock: boolean) => void;
}

const M2pDashboard: React.FC<Props> = ({ canWrite, onModeChange }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [status, setStatus] = useState<M2pWorkerStatus | null>(null);
    const [offline, setOffline] = useState(false);
    const [nextRunAt, setNextRunAt] = useState<Date | null>(null);
    const [interval, setIntervalSec] = useState<number | null>(null);
    const [now, setNow] = useState(Date.now());
    const [schedPaused, setSchedPaused] = useState(false);
    const alive = useRef(true);
    const [rows, setRows] = useState<M2pEmail[] | null>(null);
    const [rowsError, setRowsError] = useState('');
    const [filter, setFilter] = useState<Filter>('all');
    const [search, setSearch] = useState('');
    const [running, setRunning] = useState(false);
    const [logOpen, setLogOpen] = useState(() => window.location.hash === '#log');
    const [choose, setChoose] = useState<M2pEmail | null>(null);
    const [picked, setPicked] = useState('');
    const [choosing, setChoosing] = useState(false);
    const [busyRow, setBusyRow] = useState<number | null>(null);

    const wasRunning = useRef(false);
    const lastRunAt = useRef<string | null>(null);
    const statusTimer = useRef<number | undefined>(undefined);
    const onModeRef = useRef(onModeChange);
    onModeRef.current = onModeChange;

    const loadEmails = useCallback(async () => {
        try {
            setRows(await api.m2pEmails(7));
            setRowsError('');
        } catch (err) {
            setRowsError(m2pError(err));
        }
    }, []);

    const refreshSchedule = useCallback(async () => {
        try {
            const s = await api.m2pWorkerSchedule();
            setNextRunAt(s.next_run_at ? new Date(s.next_run_at) : null);
            setIntervalSec(s.interval_seconds);
            setSchedPaused(!!s.paused);
        } catch {
            setNextRunAt(null);
        }
    }, []);

    const refreshStatus = useCallback(async () => {
        window.clearTimeout(statusTimer.current);
        let data: M2pWorkerStatus;
        try {
            data = await api.m2pWorkerStatus();
        } catch {
            setOffline(true);
            schedule(STATUS_POLL_IDLE_MS);
            return;
        }
        setOffline(false);
        setStatus(data);
        onModeRef.current(data.is_mock_mode);
        // A pass (manual or scheduled) finished → refresh the journal and the schedule
        const finished = (wasRunning.current && !data.is_running)
            || (!!data.last_run_at && !!lastRunAt.current && data.last_run_at !== lastRunAt.current && !data.is_running);
        wasRunning.current = data.is_running;
        lastRunAt.current = data.last_run_at;
        if (finished) {
            loadEmails();
            refreshSchedule();
        }
        schedule(data.is_running ? STATUS_POLL_RUNNING_MS : STATUS_POLL_IDLE_MS);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [loadEmails, refreshSchedule]);

    function schedule(ms: number) {
        window.clearTimeout(statusTimer.current);
        if (!alive.current) return;         // a status answer that arrives after leaving the page starts no new loop
        statusTimer.current = window.setTimeout(function tick() {
            if (document.hidden) statusTimer.current = window.setTimeout(tick, ms);
            else refreshStatus();
        }, ms);
    }

    useEffect(() => {
        alive.current = true;
        refreshStatus();
        refreshSchedule();
        loadEmails();
        const clock = window.setInterval(() => setNow(Date.now()), 1000);
        const journal = window.setInterval(() => { if (!document.hidden) loadEmails(); }, JOURNAL_POLL_MS);
        const sched = window.setInterval(() => { if (!document.hidden) refreshSchedule(); }, 60000);
        const onVisible = () => { if (!document.hidden) { refreshStatus(); loadEmails(); refreshSchedule(); } };
        document.addEventListener('visibilitychange', onVisible);
        return () => {
            alive.current = false;
            window.clearTimeout(statusTimer.current);
            window.clearInterval(clock);
            window.clearInterval(journal);
            window.clearInterval(sched);
            document.removeEventListener('visibilitychange', onVisible);
        };
    }, [refreshStatus, refreshSchedule, loadEmails]);

    // Next run countdown; a job that should already have started → fetch the new time
    const nextRunText = (() => {
        if (!nextRunAt) return schedPaused ? 'מושהה' : '—';
        const sec = Math.round((nextRunAt.getTime() - Date.now()) / 1000);
        if (sec <= 0) return 'עכשיו';
        return `בעוד ${sec} שנ׳`;
    })();
    // at most once per 30 s: a time that stays in the past (paused scanning, beat down) must not turn this into a
    // request loop — it sent ~45 requests a second and froze the portal (2026-10-07)
    const lastStaleAsk = useRef(0);
    useEffect(() => {
        if (nextRunAt && (nextRunAt.getTime() - now) / 1000 < -3 && now - lastStaleAsk.current > 30000) {
            lastStaleAsk.current = now;
            refreshSchedule();
        }
    }, [nextRunAt, now, refreshSchedule]);

    const closeLog = () => {
        setLogOpen(false);
        if (window.location.hash === '#log') window.history.replaceState(null, '', window.location.pathname);
    };

    const runWorker = async () => {
        setRunning(true);
        try {
            const data = await api.m2pRunWorker();
            enqueueSnackbar(data.status === 'already_running' ? 'הסוכן כבר פעיל' : 'הסוכן הופעל',
                { variant: data.status === 'already_running' ? 'info' : 'success' });
            wasRunning.current = true;
        } catch (err) {
            enqueueSnackbar('שגיאה בהפעלת הסוכן: ' + m2pError(err), { variant: 'error' });
        } finally {
            setRunning(false);
            refreshStatus();
        }
    };

    const [toggling, setToggling] = useState(false);
    const paused = status ? !status.scanning_enabled : false;

    const toggleScanning = async () => {
        if (!paused && !window.confirm('לעצור את סריקת תיבת הדואר?\n'
            + 'סריקות אוטומטיות וידניות לא יופעלו עד לחידוש. סריקה שמתבצעת כעת תיעצר אחרי המייל הנוכחי.')) return;
        setToggling(true);
        try {
            const data = paused ? await api.m2pResumeScanning() : await api.m2pPauseScanning();
            setStatus(data);
            enqueueSnackbar(paused ? 'הסריקה חודשה' : 'הסריקה נעצרה', { variant: paused ? 'success' : 'info' });
            refreshSchedule();
        } catch (err) {
            enqueueSnackbar('שגיאה: ' + m2pError(err), { variant: 'error' });
        } finally {
            setToggling(false);
            refreshStatus();
        }
    };

    const resetStats = async () => {
        try {
            await api.m2pResetStats();
            enqueueSnackbar('הסטטיסטיקה אופסה', { variant: 'info' });
            refreshStatus();
        } catch (err) {
            enqueueSnackbar('שגיאה באיפוס: ' + m2pError(err), { variant: 'error' });
        }
    };

    const retryEmail = async (id: number) => {
        setBusyRow(id);
        try {
            await api.m2pRetryEmail(id);
            enqueueSnackbar('המייל נשלח לעיבוד חוזר', { variant: 'success' });
            wasRunning.current = true;        // refresh the journal when the pass finishes
            await loadEmails();
            refreshStatus();
        } catch (err) {
            enqueueSnackbar('שגיאה: ' + m2pError(err), { variant: 'error' });
        } finally {
            setBusyRow(null);
        }
    };

    const submitChoose = async () => {
        if (!choose || !picked) return;
        setChoosing(true);
        try {
            await api.m2pChooseCustomer(choose.id, picked);
            setChoose(null);
            enqueueSnackbar('הלקוח נבחר — הקריאה נפתחת כעת', { variant: 'success' });
            wasRunning.current = true;
            await loadEmails();
            refreshStatus();
        } catch (err) {
            enqueueSnackbar('שגיאה: ' + m2pError(err), { variant: 'error' });
        } finally {
            setChoosing(false);
        }
    };

    const counts = useMemo(() => {
        const c: Record<string, number> = { all: rows?.length || 0, ticket_created: 0, reply_added: 0, attention: 0, pending: 0 };
        for (const r of rows || []) {
            const k = rowCategory(r);
            if (k in c) c[k] += 1;
        }
        return c;
    }, [rows]);

    const visible = useMemo(() => {
        const q = search.trim().toLowerCase();
        return (rows || []).filter(r =>
            (filter === 'all' || rowCategory(r) === filter)
            && (!q || [r.sender, r.subject, r.ticket_no, r.custname, r.error].some(v => (v || '').toLowerCase().includes(q))));
    }, [rows, filter, search]);

    let statusTone: 'default' | 'info' | 'success' | 'warning' | 'error' = 'default';
    let statusText = 'ממתין לסריקה הבאה';
    if (offline) {
        statusTone = 'error'; statusText = 'אין חיבור לשרת';
    } else if (paused && status?.is_running) {
        statusTone = 'warning'; statusText = 'עוצר — מסיים את המייל הנוכחי…';
    } else if (paused) {
        statusTone = 'warning'; statusText = 'הסריקה מושהית';
    } else if (status?.is_running) {
        statusTone = 'info'; statusText = 'פעיל — מעבד דואר…';
    } else if (status?.last_run_status === 'success') {
        statusTone = 'success'; statusText = 'הסריקה האחרונה הסתיימה בהצלחה';
    } else if (status?.last_run_status === 'partial') {
        statusTone = 'warning'; statusText = 'הסריקה האחרונה הסתיימה עם שגיאות';
    } else if (status?.last_run_status === 'error') {
        statusTone = 'error'; statusText = 'שגיאה בסריקה האחרונה';
    }

    const rowAction = (r: M2pEmail) => {
        if (!canWrite || r.status !== 'done') return null;
        if (r.action === 'many_companies' && r.candidates?.length) {
            return <Button size="small" variant="contained" onClick={() => { setChoose(r); setPicked(''); }}>בחר לקוח</Button>;
        }
        // many_companies without a list — records made before the company choice existed
        if ((r.action && RETRYABLE.has(r.action)) || r.action === 'many_companies') {
            return (
                <Button size="small" variant="outlined" disabled={busyRow === r.id} onClick={() => retryEmail(r.id)}>נסה שוב</Button>
            );
        }
        return null;
    };

    return (
        <Box>
            {/* ─── Agent ─── */}
            <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
                    <AgentIcon color="success" />
                    <Box>
                        <Typography variant="subtitle1" fontWeight={700}>סוכן עיבוד דואר</Typography>
                        <Typography variant="body2" color="text.secondary">
                            {interval ? `סריקה אוטומטית כל ${interval} שניות` : 'סריקה אוטומטית'}
                        </Typography>
                    </Box>
                </Box>
                {paused && (
                    <Alert severity="warning" sx={{ mb: 2 }}>
                        סריקת תיבת הדואר מושהית
                        {status?.scanning_paused_by ? ` על ידי ${status.scanning_paused_by}` : ''}
                        {status?.scanning_paused_at ? ` מ-${formatDateTime(status.scanning_paused_at)}` : ''}.
                        מיילים חדשים ו«נסה שוב» יעובדו לאחר חידוש הסריקה.
                    </Alert>
                )}
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1.3fr 1fr auto' }, gap: 2, alignItems: 'center' }}>
                    <Box>
                        <Chip role="status" aria-live="polite" color={statusTone}
                            icon={status?.is_running ? <CircularProgress size={14} color="inherit" /> : undefined}
                            label={statusText} sx={{ mb: 1, fontWeight: 600 }} />
                        <Typography variant="body2">
                            <Box component="span" color="text.secondary">הרצה אחרונה: </Box>
                            {status?.last_run_at ? formatDateTime(status.last_run_at) : 'לא הופעל'}
                        </Typography>
                        <Typography variant="body2">
                            <Box component="span" color="text.secondary">סריקה הבאה: </Box>{paused ? 'מושהה' : nextRunText}
                        </Typography>
                    </Box>
                    <Box sx={{ display: 'flex', gap: 2 }}>
                        <Paper variant="outlined" sx={{ p: 1.5, flex: 1, textAlign: 'center' }}>
                            <Typography variant="h5" fontWeight={700} color="success.main">{status?.processed_count ?? 0}</Typography>
                            <Typography variant="caption" color="text.secondary">עובדו מאז איפוס המונים</Typography>
                        </Paper>
                        <Paper variant="outlined" sx={{ p: 1.5, flex: 1, textAlign: 'center' }}>
                            <Typography variant="h5" fontWeight={700} color="error.main">{status?.error_count ?? 0}</Typography>
                            <Typography variant="caption" color="text.secondary">שגיאות מאז איפוס המונים</Typography>
                        </Paper>
                    </Box>
                    <Box sx={{ display: 'flex', flexDirection: { xs: 'row', md: 'column' }, gap: 1, flexWrap: 'wrap' }}>
                        {canWrite && (
                            <Button variant="contained" color="success" onClick={runWorker} disabled={running || paused || !!status?.is_running}
                                startIcon={running ? <CircularProgress size={16} color="inherit" /> : <RunIcon />}>הפעל כעת</Button>
                        )}
                        {canWrite && status && (
                            <Button variant={paused ? 'contained' : 'outlined'} color={paused ? 'primary' : 'warning'} onClick={toggleScanning}
                                disabled={toggling}
                                startIcon={toggling ? <CircularProgress size={16} color="inherit" /> : paused ? <ResumeIcon /> : <PauseIcon />}>
                                {paused ? 'חדש סריקה' : 'עצור סריקה'}
                            </Button>
                        )}
                        <Button variant="outlined" startIcon={<LogIcon />} onClick={() => setLogOpen(true)}>לוג הרצה אחרון</Button>
                        {canWrite && <Button size="small" startIcon={<ResetIcon />} onClick={resetStats}>אפס סטטיסטיקה</Button>}
                    </Box>
                </Box>
            </Paper>

            {/* ─── Journal ─── */}
            <Paper variant="outlined">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 2, flexWrap: 'wrap' }}>
                    <JournalIcon color="primary" />
                    <Box sx={{ flexGrow: 1 }}>
                        <Typography variant="subtitle1" fontWeight={700}>יומן מיילים שעובדו</Typography>
                        <Typography variant="body2" color="text.secondary">7 הימים האחרונים · מתעדכן אוטומטית</Typography>
                    </Box>
                    <TextField size="small" type="search" placeholder="חיפוש: שולח, נושא, קריאה, לקוח…" value={search}
                        onChange={e => setSearch(e.target.value)} sx={{ minWidth: 260 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    <Button size="small" startIcon={<RefreshIcon />} onClick={loadEmails}>רענון</Button>
                </Box>
                <Box sx={{ display: 'flex', gap: 1, px: 2, pb: 1.5, flexWrap: 'wrap' }} role="tablist" aria-label="סינון לפי תוצאה">
                    {FILTERS.map(([key, label, tone]) => (
                        <Chip key={key} label={<>{label} <b>{counts[key] ?? 0}</b></>} onClick={() => setFilter(key)}
                            color={filter === key ? 'primary' : tone === 'all' ? 'default' : TONE_COLOR[tone]}
                            variant={filter === key ? 'filled' : 'outlined'} />
                    ))}
                </Box>
                <TableContainer sx={{ maxHeight: '65vh' }}>
                    <Table size="small" stickyHeader>
                        <TableHead>
                            <TableRow>
                                <TableCell>זמן</TableCell><TableCell>שולח</TableCell><TableCell>נושא</TableCell><TableCell>תוצאה</TableCell>
                                <TableCell>קריאה</TableCell><TableCell>לקוח</TableCell><TableCell>הערה</TableCell><TableCell />
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {rows === null && !rowsError ? (
                                <TableRow><TableCell colSpan={8} align="center">טוען…</TableCell></TableRow>
                            ) : rowsError ? (
                                <TableRow><TableCell colSpan={8} align="center">שגיאה בטעינת היומן: {rowsError}</TableCell></TableRow>
                            ) : !visible.length ? (
                                <TableRow><TableCell colSpan={8} align="center" sx={{ color: 'text.secondary', py: 3 }}>
                                    {rows?.length ? 'אין רשומות מתאימות' : 'אין מיילים ב-7 הימים האחרונים'}
                                </TableCell></TableRow>
                            ) : visible.map(r => {
                                let [label, tone] = (r.action && ACTION_LABELS[r.action]) || ['בתהליך', 'muted' as BadgeTone];
                                if (r.status !== 'done') {
                                    [label, tone] = r.status === 'pending'
                                        ? [r.attempts ? `ניסיון ${r.attempts}/5` : 'ממתין לעיבוד', 'muted']
                                        : ['בהעברה לתיקייה', 'muted'];
                                }
                                const reply = r.autoreply_status ? AUTOREPLY_LABELS[r.autoreply_status] : null;
                                return (
                                    <TableRow key={r.id} hover>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }} dir="ltr">{formatDateTime(r.updated_at)}</TableCell>
                                        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>
                                            {r.sender}
                                            {r.is_form && <Chip size="small" color="info" variant="outlined" sx={{ mx: 0.5 }}
                                                label={r.form_source === 'shidurit' ? 'שידורית' : 'טופס'} />}
                                        </TableCell>
                                        <TableCell sx={{ maxWidth: 320, wordBreak: 'break-word' }}>{r.subject}</TableCell>
                                        <TableCell><Chip size="small" label={label} color={TONE_COLOR[tone]} /></TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }} dir="ltr">{r.ticket_no}</TableCell>
                                        <TableCell dir="ltr">{r.custname}</TableCell>
                                        <TableCell sx={{ maxWidth: 360, fontSize: 13, color: 'text.secondary', wordBreak: 'break-word' }}>
                                            {r.error}
                                            {reply && (
                                                <Box sx={{ mt: r.error ? 0.5 : 0 }}>
                                                    <Tooltip title={[r.autoreply_to, r.autoreply_note].filter(Boolean).join(' — ')}>
                                                        <Chip size="small" variant="outlined" label={reply[0]} color={TONE_COLOR[reply[1]]} />
                                                    </Tooltip>
                                                    {r.autoreply_note && <Typography component="span" variant="caption"> {r.autoreply_note}</Typography>}
                                                </Box>
                                            )}
                                        </TableCell>
                                        <TableCell>{rowAction(r)}</TableCell>
                                    </TableRow>
                                );
                            })}
                        </TableBody>
                    </Table>
                </TableContainer>
            </Paper>

            {/* ─── Last run log ─── */}
            <Dialog open={logOpen} onClose={closeLog} fullWidth maxWidth="md">
                <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Box sx={{ flexGrow: 1 }}>לוג הרצה אחרון</Box>
                    <Typography variant="body2" color="text.secondary">{status?.last_run_at ? formatDateTime(status.last_run_at) : ''}</Typography>
                    <IconButton onClick={closeLog} aria-label="סגור"><CloseIcon /></IconButton>
                </DialogTitle>
                <DialogContent>
                    <Box role="log" aria-live="polite" dir="rtl" sx={{
                        bgcolor: '#0f1424', color: '#d6dcf5', borderRadius: 1, p: 2, fontFamily: 'Consolas, "Courier New", monospace',
                        fontSize: 13, whiteSpace: 'pre-wrap', maxHeight: '65vh', overflow: 'auto', lineHeight: 1.6,
                    }}>
                        {status?.last_run_log
                            ? <LogText text={status.last_run_log} />
                            : <Box component="span" sx={{ color: '#7d86ad' }}>// אין לוג זמין — הסוכן עוד לא רץ מאז איפוס המונים</Box>}
                    </Box>
                </DialogContent>
            </Dialog>

            {/* ─── Company choice for Many Companies ─── */}
            <Dialog open={!!choose} onClose={() => setChoose(null)} fullWidth maxWidth="sm">
                <DialogTitle>בחירת לקוח לפתיחת קריאה</DialogTitle>
                <DialogContent>
                    <Typography variant="body2"><Box component="span" color="text.secondary">שולח: </Box><span dir="ltr">{choose?.sender}</span></Typography>
                    <Typography variant="body2" sx={{ mb: 1 }}><Box component="span" color="text.secondary">נושא: </Box>{choose?.subject}</Typography>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                        הכתובת/הטלפון משויכים לכמה לקוחות. בחר את הלקוח שבו תיפתח הקריאה — הבחירה חלה רק על מייל זה.
                    </Typography>
                    <RadioGroup value={picked} onChange={e => setPicked(e.target.value)}>
                        {(choose?.candidates || []).map(c => (
                            <Paper key={c.custname} variant="outlined" sx={{ px: 1, mb: 1 }}>
                                <FormControlLabel value={c.custname} control={<Radio />} sx={{ width: '100%', m: 0 }} label={
                                    <Box sx={{ py: 0.5 }}>
                                        <Typography fontWeight={600}>{c.custdes || c.custname}</Typography>
                                        <Typography variant="body2" color="text.secondary">
                                            <span dir="ltr">{c.custname}</span>{c.contact ? ` · איש קשר: ${c.contact}` : ''}
                                        </Typography>
                                    </Box>
                                } />
                            </Paper>
                        ))}
                    </RadioGroup>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setChoose(null)}>ביטול</Button>
                    <Button variant="contained" disabled={!picked || choosing} onClick={submitChoose}
                        startIcon={choosing ? <CircularProgress size={16} color="inherit" /> : undefined}>פתח קריאה בלקוח שנבחר</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};

export default M2pDashboard;
