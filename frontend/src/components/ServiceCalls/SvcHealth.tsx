/**
 * «קריאות שירות» → «בריאות הסנכרון» (CONCEPT.md §14, stage 3d): is the copy of Priority fresh, are the writes getting through,
 * how many API calls a day — from our own state only (services/service_calls/health.py) — and the one-time history import
 * (services/service_calls/history.py; a person only queues it, Celery reads a few pages a minute within the daily limit).
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, LinearProgress, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { CheckCircleOutline as OkIcon, ErrorOutline as ErrorIcon, InfoOutlined as InfoIcon, WarningAmber as WarnIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcHealth } from '../../types/serviceCalls';

const ICON = { ok: <OkIcon color="success" fontSize="small" />, info: <InfoIcon color="info" fontSize="small" />, warn: <WarnIcon color="warning" fontSize="small" />, error: <ErrorIcon color="error" fontSize="small" /> };
const SUMMARY = { ok: 'הכול תקין', info: 'תקין, עם הערות', warn: 'יש מה לבדוק', error: 'יש תקלה' };
const SEV = { ok: 'success', info: 'info', warn: 'warning', error: 'error' } as const;
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');

export const SvcHealthPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [h, setH] = useState<SvcHealth | null>(null);
    const [months, setMonths] = useState(12);
    const [tick, setTick] = useState(0);
    useEffect(() => {
        let alive = true;
        api.svcHealth().then(x => { if (alive) setH(x); }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את מצב הסנכרון'), { variant: 'error' }));
        const t = setTimeout(() => setTick(x => x + 1), 30000);
        return () => { alive = false; clearTimeout(t); };
    }, [tick, enqueueSnackbar]);
    if (!h) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const max = Math.max(1, ...h.calls.map(c => c.calls));
    const hs = h.history;
    const busy = hs.state === 'queued' || hs.state === 'running';
    const act = async (fn: () => Promise<SvcHealth>) => { try { setH(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    return (
        <Box data-testid="svc-health">
            <Alert severity={SEV[h.level]} sx={{ mb: 2 }}>{SUMMARY[h.level]} · נבדק {dt(h.at)}{h.running ? ' · סנכרון רץ עכשיו' : ''}</Alert>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }}>
                <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }} title="האם העותק מ-Priority טרי והאם העדכונים ל-Priority עוברים — לכל בדיקה: תקין / הערה / לבדוק / תקלה">בדיקות</Typography>
                {h.checks.map(c => (
                    <Box key={c.key} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', py: 0.75, borderBottom: 1, borderColor: 'divider' }} data-testid={`svc-health-${c.key}`}>
                        {ICON[c.level]}
                        <Typography variant="body2" fontWeight={600} sx={{ minWidth: 170 }}>{c.label}</Typography>
                        <Typography variant="body2" color="text.secondary">{c.text}</Typography>
                    </Box>
                ))}
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>הבדיקות נעשות על העותק של הפורטל — בלי קריאה ל-Priority.</Typography>
            </Paper>
            {h.calls.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }}>
                <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }} title="כמה קריאות API (בתשלום) המודול שלח ל-Priority בכל יום">קריאות API ל-Priority — 7 ימים</Typography>
                {h.calls.map(c => (
                    <Box key={c.day} sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 0.5 }}>
                        <Typography variant="body2" sx={{ width: 90 }}><bdi>{c.day.slice(5).split('-').reverse().join('/')}</bdi></Typography>
                        <LinearProgress variant="determinate" value={(c.calls * 100) / max} sx={{ flex: 1, height: 8, borderRadius: 4 }} aria-label={`${c.day}: ${c.calls}`} />
                        <Typography variant="body2" sx={{ width: 60, textAlign: 'end' }}>{c.calls}</Typography>
                    </Box>
                ))}
            </Paper>}
            <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 } }} data-testid="svc-history">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                    <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>ייבוא היסטוריה</Typography>
                    <Chip size="small" label={hs.state_label} title="מצב ייבוא ההיסטוריה" color={hs.state === 'done' ? 'success' : hs.state === 'failed' ? 'error' : busy ? 'info' : 'default'} />
                </Box>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    פעם אחת: הקריאות הסגורות של Priority מהחודשים שלפני «מעקב מתאריך», כדי שלדוחות יהיה בסיס. לקריאות האלה יש רק תאריכים וסטטוס — בלי זמן עבודה, בלי טקסט ובלי SLA.
                    הקריאה מ-Priority רצה ברקע, כמה עמודים בדקה, בתוך מגבלת הקריאות היומית ורק כשהסנכרון האוטומטי פעיל. קריאה שכבר בפורטל לא משתנה.
                </Typography>
                {hs.state !== 'idle' && <Typography variant="body2" sx={{ mb: 1 }}>
                    {hs.from && `מ-${hs.from} עד ${hs.to}`} · נקלטו {hs.imported ?? 0} · דולגו {hs.skipped ?? 0} · קריאות API {hs.calls ?? 0}
                    {hs.finished_at ? ` · הסתיים ${dt(hs.finished_at)}` : hs.started_at ? ` · התחיל ${dt(hs.started_at)}` : ''}{hs.by ? ` · ${hs.by}` : ''}
                </Typography>}
                {hs.error && <Alert severity="error" sx={{ mb: 1 }}>{hs.error}</Alert>}
                {busy && <LinearProgress sx={{ mb: 1 }} />}
                {canWrite && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField size="small" type="number" label="חודשים אחורה" title="כמה חודשים לפני «מעקב מתאריך» לייבא (1–36)" value={months} onChange={e => setMonths(Math.max(1, Math.min(36, Number(e.target.value) || 1)))} sx={{ width: 130 }} disabled={busy} />
                    {!busy ? <Tooltip describeChild title="ייבוא היסטוריה — מייבא פעם אחת את הקריאות הסגורות מהחודשים שלפני «מעקב מתאריך» (ברקע; כל 1000 קריאות — קריאת API אחת)">
                        <Button variant="outlined" data-testid="svc-history-start" onClick={() => {
                            if (window.confirm(`לייבא את הקריאות הסגורות של ${months} החודשים שלפני «מעקב מתאריך»? כל עמוד של 1000 קריאות הוא קריאת API אחת ל-Priority.`)) act(() => api.svcHistoryStart(months));
                        }}>ייבוא היסטוריה</Button>
                    </Tooltip>
                        : <Tooltip describeChild title="עוצר את הייבוא; מה שכבר נקלט נשאר"><Button color="inherit" onClick={() => act(api.svcHistoryCancel)}>עצירת הייבוא</Button></Tooltip>}
                </Box>}
            </Paper>
        </Box>
    );
};
