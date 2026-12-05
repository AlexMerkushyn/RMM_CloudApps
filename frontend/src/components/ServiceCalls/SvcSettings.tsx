/**
 * «קריאות שירות» settings — «ניהול» → «מודולים ואינטגרציות» → «קריאות שירות» (docs/service_calls/CONCEPT.md):
 * from which date tickets are monitored, the sync intervals and the daily call limit, the working calendar, the status map
 * and the technicians' Priority logins. Backend: routers/service_calls.py (service_calls.settings).
 * «משימות» (owner 2026-11-28, 2nd round): every option of the tasks module — `options.tasks` (backend settings.normalize_tasks).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Checkbox, Autocomplete, Box, Button, Chip, CircularProgress, FormControlLabel, IconButton, MenuItem, Paper, Switch, Table, TableBody,
    TableCell, TableHead, TableRow, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, DeleteOutline as DeleteIcon, Sync as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcActionTpl, SvcActionTpls, SvcCalendar, SvcChecklistRow, SvcPeriod, SvcRules, SvcSettings, SvcSettingsIn, SvcTaskFeatures, SvcTaskOptions, SvcTaskStatus, SvcTechnicians, SvcTemplateRow } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SVC } from './svcStyle';
import { TaskTemplatesPanel } from './SvcTaskTemplates';

const DAYS: [keyof SvcCalendar['days'], string][] = [['sun', 'ראשון'], ['mon', 'שני'], ['tue', 'שלישי'], ['wed', 'רביעי'], ['thu', 'חמישי'], ['fri', 'שישי'], ['sat', 'שבת']];
const KIND: Record<string, string> = { full: 'רשימה מלאה', delta: 'שינויים' };
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');

const useSvcSettings = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<SvcSettings | null>(null);
    const load = useCallback(async () => {
        try { const row = await api.svcSettings(); setS(row); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההגדרות'), { variant: 'error' }); }
    }, [enqueueSnackbar]);
    useEffect(() => {
        let alive = true;
        api.svcSettings().then(row => { if (alive) setS(row); })
            .catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההגדרות'), { variant: 'error' }));
        return () => { alive = false; };
    }, [enqueueSnackbar]);
    const save = async (data: SvcSettingsIn) => {
        try { const row = await api.svcSaveSettings(data); setS(row); enqueueSnackbar('נשמר', { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); return false; }
    };
    return { s, load, save };
};

const Panel: React.FC<{ title: string; actions?: React.ReactNode; children: React.ReactNode; testid?: string }> = ({ title, actions, children, testid }) => (
    <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
            <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>
            {actions}
        </Box>
        {children}
    </Paper>
);

type SyncForm = { monitor_from: string; auto_sync: boolean; interval_work_s: number; interval_off_s: number; full_minutes: number; body_minutes: number; daily_call_limit: string };

/** «סנכרון»: the monitoring date, the automatic sync, intervals, the daily limit, «סנכרון עכשיו» and the last read */
export const SvcSyncPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { s, load, save } = useSvcSettings();
    const [edit, setForm] = useState<SyncForm | null>(null);
    const [busy, setBusy] = useState('');
    if (!s) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const form: SyncForm = edit ?? { monitor_from: s.monitor_from || '', auto_sync: s.auto_sync, interval_work_s: s.interval_work_s, interval_off_s: s.interval_off_s,
        full_minutes: s.full_minutes, body_minutes: s.body_minutes, daily_call_limit: s.daily_call_limit ? String(s.daily_call_limit) : '' };
    const dirty = form.monitor_from !== (s.monitor_from || '') || form.auto_sync !== s.auto_sync || form.interval_work_s !== s.interval_work_s
        || form.interval_off_s !== s.interval_off_s || form.full_minutes !== s.full_minutes || form.body_minutes !== s.body_minutes || form.daily_call_limit !== (s.daily_call_limit ? String(s.daily_call_limit) : '');
    const num = (k: 'interval_work_s' | 'interval_off_s' | 'full_minutes' | 'body_minutes') => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: Number(e.target.value) });
    const last = s.last_sync || {};
    return (
        <Box data-testid="svc-sync">
            {!s.connection.configured && <Alert severity="warning" sx={{ mb: 2 }}>החיבור המשותף ל-Priority לא הוגדר («חיבור ל-Priority» במודולים).</Alert>}
            {s.connection.mock && <Alert severity="info" sx={{ mb: 2 }}>החיבור ל-Priority במצב MOCK — הסנכרון לא קורא דבר.</Alert>}
            <Panel title="כתיבה ל-Priority" testid="svc-writes" actions={
                <FormControlLabel disabled={!canWrite} data-testid="svc-writes-switch" title="כתיבה ל-Priority — כשפעילה, מה שעושים בפורטל נשלח ל-Priority («סוג קריאה», הטכנאי, תשובות ללקוח); כשכבויה — הכול נשמר בפורטל והעדכונים ממתינים בתור" control={<Switch checked={s.writes_enabled} color="warning" onChange={async e => {
                    const on = e.target.checked;
                    if (on && !window.confirm('להפעיל כתיבה ל-Priority? מעכשיו «קח אליי» ומעבר בין מצבים ישנו ב-Priority את «סוג קריאה» ואת הטכנאי (את הסטטוס Priority משנה בעצמו לפי הכללים שלה).')) return;
                    await save({ writes_enabled: on });
                }} />} label={s.writes_enabled ? 'פעילה' : 'כבויה'} />}>
                <Typography variant="body2" color="text.secondary">
                    כשהכתיבה פעילה, «קח אליי» ומעבר בין מצבים בכרטיס הקריאה משנים ב-Priority את «סוג קריאה» ואת הטכנאי — אף פעם לא את הסטטוס (קריאה אחת לכל פעולה, דרך תור עם ניסיונות חוזרים).
                    כשהיא כבויה — הכול נשמר בפורטל, והעדכונים ממתינים בתור. לפני כל שליחה הפורטל בודק ש«סוג קריאה» ב-Priority לא השתנה בינתיים; אם השתנה — לא שולח («התנגשות»).
                    אם תהליך העבודה ב-Priority לא מרשה מעבר — העדכון יקבל «נכשל» עם ההודעה של Priority.
                </Typography>
            </Panel>
            <Panel title="מעקב וסנכרון" actions={<>
                <Chip size="small" color={s.work_time_now ? 'success' : 'default'} label={s.work_time_now ? 'עכשיו: שעות עבודה' : 'עכשיו: מחוץ לשעות העבודה'} title="לפי «שעות עבודה» — קובע באיזה מרווח הסנכרון בודק שינויים עכשיו" />
                <FormControlLabel disabled={!canWrite} title="סנכרון אוטומטי — הפורטל קורא את הקריאות מ-Priority לבד, לפי המרווחים שלמטה" control={<Switch checked={form.auto_sync} onChange={e => setForm({ ...form, auto_sync: e.target.checked })} />}
                    label={form.auto_sync ? 'סנכרון אוטומטי פעיל' : 'סנכרון אוטומטי כבוי'} />
            </>}>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <TextField label="מעקב מתאריך" type="date" size="small" value={form.monitor_from} disabled={!canWrite} required
                        onChange={e => setForm({ ...form, monitor_from: e.target.value })} InputLabelProps={{ shrink: true }}
                        inputProps={{ 'data-testid': 'svc-monitor-from' }}
                        helperText="קריאות פתוחות שנפתחו או שהסטטוס שלהן השתנה מהתאריך הזה. קריאות ישנות יותר לא נכנסות לפורטל." />
                    <TextField label="מגבלת קריאות ל-Priority ביום" size="small" value={form.daily_call_limit} disabled={!canWrite}
                        onChange={e => setForm({ ...form, daily_call_limit: e.target.value.replace(/\D/g, '') })} inputProps={{ dir: 'ltr', inputMode: 'numeric' }}
                        helperText={`ריק = ללא מגבלה. היום: ${s.calls_today} קריאות של המודול. כשהמגבלה מתמלאת — רק רשימה מלאה פעם ב«רענון מלא».`} />
                    <TextField label="מרווח בשעות העבודה (שניות)" type="number" size="small" value={form.interval_work_s} onChange={num('interval_work_s')} disabled={!canWrite}
                        helperText="בדיקת קריאות שהשתנו. ברירת מחדל 60" />
                    <TextField label="מרווח מחוץ לשעות העבודה (שניות)" type="number" size="small" value={form.interval_off_s} onChange={num('interval_off_s')} disabled={!canWrite}
                        helperText="ברירת מחדל 900 (רבע שעה)" />
                    <TextField label="רענון מלא (דקות)" type="number" size="small" value={form.full_minutes} onChange={num('full_minutes')} disabled={!canWrite}
                        helperText="כל הקריאות הפתוחות מחדש — כך גם שינויים בלי שינוי סטטוס נקלטים. ברירת מחדל 60" />
                    <TextField label="קריאת הטקסט של קריאה (דקות)" type="number" size="small" value={form.body_minutes} onChange={num('body_minutes')} disabled={!canWrite}
                        helperText="הטקסט של קריאה שאף אחד לא עובד עליה נקרא מחדש פעם בכך. קריאה שבטיפול או פתוחה בכרטיס — בכל בדיקה. ברירת מחדל 60" />
                </Box>
                {canWrite && (
                    <Box sx={{ display: 'flex', gap: 1, mt: 2, flexWrap: 'wrap' }}>
                        <Tooltip describeChild title="שמירת הגדרות המעקב והסנכרון"><span><Button variant="contained" disabled={!dirty || !form.monitor_from || !!busy} data-testid="svc-sync-save" onClick={async () => {
                            setBusy('save');
                            if (await save({ monitor_from: form.monitor_from || null, auto_sync: form.auto_sync, interval_work_s: form.interval_work_s,
                                interval_off_s: form.interval_off_s, full_minutes: form.full_minutes, body_minutes: form.body_minutes, daily_call_limit: form.daily_call_limit ? Number(form.daily_call_limit) : null })) setForm(null);
                            setBusy('');
                        }}>שמירה</Button></span></Tooltip>
                        <Tooltip describeChild title="סנכרון עכשיו — מכניס לתור קריאה אחת של הקריאות מ-Priority, בלי לחכות למרווח הבא (קודם שומרים שינויים)">
                        <span><Button variant="outlined" startIcon={busy === 'sync' || s.running ? <CircularProgress size={14} /> : <SyncIcon />}
                            disabled={!s.monitor_from || dirty || !!busy || s.running} onClick={async () => {
                                setBusy('sync');
                                try { await api.svcSyncNow(); enqueueSnackbar('הסנכרון התחיל — בעוד כמה שניות הקריאות יתעדכנו', { variant: 'info' }); setTimeout(load, 8000); }
                                catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל סנכרון'), { variant: 'error' }); } finally { setBusy(''); }
                            }}>סנכרון עכשיו</Button></span>
                        </Tooltip>
                    </Box>
                )}
            </Panel>
            <Panel title="הקריאה האחרונה מ-Priority" testid="svc-last-sync">
                {!last.at ? <Typography variant="body2" color="text.secondary">עוד לא היה סנכרון.</Typography> : (
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                        <Typography variant="body2">
                            {KIND[last.kind || ''] || last.kind} · {dt(last.at)} · {last.ok ? <Chip size="small" color="success" label="הצליח" title="הקריאה האחרונה מ-Priority עברה" /> : <Chip size="small" color="error" label="נכשל" title="הקריאה האחרונה מ-Priority נכשלה — הסיבה מתחת" />}
                            {typeof last.calls === 'number' && <> · {last.calls} קריאות API</>}
                        </Typography>
                        {last.ok && last.counts && <Typography variant="body2" color="text.secondary">
                            נקראו {last.counts.read} · חדשות {last.counts.new} · השתנו {last.counts.changed} · נסגרו {last.counts.closed}
                        </Typography>}
                        {!last.ok && last.error && <Alert severity="error">{last.error}</Alert>}
                        <Typography variant="caption" color="text.secondary">רשימה מלאה אחרונה: {dt(s.last_full_at)}</Typography>
                    </Box>
                )}
            </Panel>
        </Box>
    );
};

/** «שעות עבודה»: periods per weekday and holidays (owner 2026-11-20: a setting, not code) */
export const SvcCalendarPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save, load } = useSvcSettings();
    const { enqueueSnackbar } = useSnackbar();
    const [edit, setCal] = useState<SvcCalendar | null>(null);
    const [busy, setBusy] = useState(false);
    const [year, setYear] = useState(new Date().getFullYear());
    if (!s) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const cal: SvcCalendar = edit ?? s.calendar;
    const dirty = JSON.stringify(cal) !== JSON.stringify(s.calendar);
    const setPeriod = (d: keyof SvcCalendar['days'], i: number, j: 0 | 1, v: string) => {
        const days = { ...cal.days, [d]: cal.days[d].map((p, k) => (k === i ? (j === 0 ? [v, p[1]] : [p[0], v]) as SvcPeriod : p)) };
        setCal({ ...cal, days });
    };
    return (
        <Box data-testid="svc-calendar">
            {!s.calendar.saved && <Alert severity="warning" sx={{ mb: 2 }}>שעות העבודה עוד לא נקבעו. עד השמירה הראשונה המודול פועל לפי ברירת המחדל: ראשון–חמישי 08:00–17:00.</Alert>}
            <Panel title="ימים ושעות עבודה" actions={<Chip size="small" label="שעון ישראל" title="כל השעות כאן הן לפי שעון ישראל, לא לפי המחשב" />}>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    בשעות העבודה הסנכרון בודק שינויים לפי «מרווח בשעות העבודה»; מחוץ להן — לפי «מרווח מחוץ לשעות העבודה». אותן שעות משמשות גם את חישוב ה-SLA.
                </Typography>
                <Table size="small">
                    <TableBody>
                        {DAYS.map(([d, label]) => (
                            <TableRow key={d} data-testid={`svc-day-${d}`}>
                                <TableCell sx={{ width: 90, fontWeight: 600 }}>{label}</TableCell>
                                <TableCell>
                                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                                        {cal.days[d].length === 0 && <Typography variant="body2" color="text.secondary">לא עובדים</Typography>}
                                        {cal.days[d].map((p, i) => (
                                            <Box key={i} sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>
                                                <TextField type="time" size="small" value={p[0]} disabled={!canWrite} onChange={e => setPeriod(d, i, 0, e.target.value)} inputProps={{ 'aria-label': `${label} — מ` }} />
                                                <span>–</span>
                                                <TextField type="time" size="small" value={p[1]} disabled={!canWrite} onChange={e => setPeriod(d, i, 1, e.target.value)} inputProps={{ 'aria-label': `${label} — עד` }} />
                                                {canWrite && <IconButton size="small" aria-label={`מחיקת טווח ביום ${label}`} onClick={() => setCal({ ...cal, days: { ...cal.days, [d]: cal.days[d].filter((_, k) => k !== i) } })}><DeleteIcon fontSize="small" /></IconButton>}
                                            </Box>
                                        ))}
                                        {canWrite && cal.days[d].length < 4 && (
                                            <Button size="small" startIcon={<AddIcon />} title="הוספת טווח שעות עבודה ליום הזה (עד 4)" onClick={() => setCal({ ...cal, days: { ...cal.days, [d]: [...cal.days[d], ['08:00', '17:00']] } })}>טווח</Button>
                                        )}
                                    </Box>
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Panel>
            <Panel title="חגים וימי סגירה" actions={canWrite ? <>
                <TextField select size="small" value={year} onChange={e => setYear(Number(e.target.value))} sx={{ width: 100 }} inputProps={{ 'aria-label': 'שנה' }}>
                    {[0, 1, 2].map(d => new Date().getFullYear() + d).map(y => <MenuItem key={y} value={y}>{y}</MenuItem>)}
                </TextField>
                <Tooltip title={dirty ? 'קודם שומרים או מבטלים את השינויים' : 'חגי ישראל של השנה לפי הלוח העברי — ימים שכבר ברשימה נשארים'}><span>
                    <Button size="small" variant="outlined" disabled={dirty || busy} data-testid="svc-holidays-add" onClick={async () => {
                        setBusy(true);
                        try { const r = await api.svcHolidays(year); enqueueSnackbar(r.added ? `נוספו ${r.added} חגים` : 'כל החגים של השנה כבר ברשימה', { variant: 'success' }); setCal(null); await load(); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
                    }}>הוספת חגים לשנה</Button>
                </span></Tooltip>
                <Button size="small" startIcon={<AddIcon />} title="הוספת יום סגירה או חג ביד — לא נחשב לשעות עבודה" onClick={() => setCal({ ...cal, holidays: [...cal.holidays, { date: '', name: '' }] })}>יום</Button>
            </> : undefined}>
                {cal.holidays.length === 0 && <Typography variant="body2" color="text.secondary">אין ימים מיוחדים.</Typography>}
                {cal.holidays.map((h, i) => (
                    <Box key={i} sx={{ display: 'flex', gap: 1, mb: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <TextField type="date" size="small" value={h.date} disabled={!canWrite} InputLabelProps={{ shrink: true }} label="תאריך"
                            onChange={e => setCal({ ...cal, holidays: cal.holidays.map((x, k) => (k === i ? { ...x, date: e.target.value } : x)) })} />
                        <TextField size="small" value={h.name} disabled={!canWrite} label="שם (לא חובה)" sx={{ flex: 1, minWidth: 160 }}
                            onChange={e => setCal({ ...cal, holidays: cal.holidays.map((x, k) => (k === i ? { ...x, name: e.target.value } : x)) })} />
                        {canWrite && <IconButton size="small" aria-label="מחיקת היום" onClick={() => setCal({ ...cal, holidays: cal.holidays.filter((_, k) => k !== i) })}><DeleteIcon fontSize="small" /></IconButton>}
                    </Box>
                ))}
            </Panel>
            {canWrite && <Button variant="contained" title="שמירת הימים, השעות והחגים — משמשים את הסנכרון ואת חישוב ה-SLA" disabled={(!dirty && s.calendar.saved) || busy} data-testid="svc-calendar-save"
                onClick={async () => { setBusy(true); if (await save({ calendar: { ...cal, holidays: cal.holidays.filter(h => h.date) } })) setCal(null); setBusy(false); }}>שמירת שעות העבודה</Button>}
        </Box>
    );
};

/** «סטטוסים»: Priority status → the portal's working state */
export const SvcStatusMapPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [edit, setMap] = useState<Record<string, string> | null>(null);
    const [code, setCode] = useState('');
    if (!s) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const map = edit ?? s.status_map;
    const dirty = JSON.stringify(map) !== JSON.stringify(s.status_map);
    const states = Object.entries(s.states).filter(([k]) => !['onsite', 'quote', 'lab'].includes(k));
    return (
        <Panel title="סטטוס ב-Priority ← מצב בפורטל" testid="svc-status-map">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                כשהסטטוס של קריאה משתנה ב-Priority, הפורטל מעביר אותה למצב שנקבע כאן. סטטוס שלא ברשימה — «ממתינה להקצאה» (או «נסגרה» אם הקריאה לא פעילה).
                «הגעה ללקוח», «הצעת מחיר» ו«מעבדה» הם מצבים של הפורטל בלבד — הם לא נקבעים מ-Priority.
            </Typography>
            <Table size="small">
                <TableHead><TableRow><TableCell>סטטוס ב-Priority</TableCell><TableCell>מצב בפורטל</TableCell></TableRow></TableHead>
                <TableBody>
                    {Object.entries(map).map(([c, st]) => (
                        <TableRow key={c}>
                            <TableCell>{c}</TableCell>
                            <TableCell>
                                <TextField select size="small" value={st} disabled={!canWrite} sx={{ minWidth: 180 }} onChange={e => setMap({ ...map, [c]: e.target.value })}
                                    inputProps={{ 'aria-label': `מצב עבור ${c}` }}>
                                    {states.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                                </TextField>
                            </TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
            {canWrite && (
                <Box sx={{ display: 'flex', gap: 1, mt: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField size="small" label="סטטוס נוסף מ-Priority" value={code} onChange={e => setCode(e.target.value)} />
                    <Button startIcon={<AddIcon />} title="הוספת סטטוס של Priority לטבלה, כדי לבחור לו מצב בפורטל" disabled={!code.trim() || code.trim() in map} onClick={() => { setMap({ ...map, [code.trim()]: 'unassigned' }); setCode(''); }}>הוספה</Button>
                    <Box sx={{ flex: 1 }} />
                    <Button variant="contained" title="שמירת המיפוי: איזה מצב בפורטל מקבלת קריאה בכל סטטוס של Priority" disabled={!dirty} onClick={async () => { if (await save({ status_map: map })) setMap(null); }}>שמירה</Button>
                </Box>
            )}
        </Panel>
    );
};

const RULES: [Exclude<keyof SvcRules, 'write_call_type' | 'wait_call_type' | 'close_call_type'>, string, string][] = [
    ['vip_call_types', 'סוגי קריאה שמסמנים VIP', 'ב-Priority של הארגון VIP מסומן בשדה «סוג קריאה» (CALLTYPECODE)'],
    ['vip_statuses', 'סטטוסים שמסמנים VIP', 'למשל «שירות VIP», אם הוא קיים ב-Priority'],
    ['unassigned_logins', 'שמות טכנאי שמשמעותם «עוד לא שובץ»', 'הבוטים פותחים כל קריאה עם הטכנאי «מעבדה» — קריאה כזו עוד לא שובצה לאף אחד'],
    ['unassign_call_types', 'סוגי קריאה שלפניהם מבטלים את השיבוץ ב-Priority', 'Priority לא מבטל קריאה שיש בה טכנאים — לפני כתיבת אחד מהסוגים האלה הפורטל מנקה ב-Priority את הטכנאים (גם אם Priority מסרב בגלל זה בסוג אחר — מנקה ושולח שוב)'],
];

/** VIP markers and the «nobody assigned yet» logins (production survey 2026-11-20) */
export const SvcRulesPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [edit, setRules] = useState<SvcRules | null>(null);
    if (!s) return null;
    const rules = edit ?? s.rules;
    const dirty = JSON.stringify(rules) !== JSON.stringify(s.rules);
    return (
        <Panel title="VIP ו«עוד לא שובץ»" testid="svc-rules">
            {RULES.map(([k, label, help]) => (
                <Autocomplete key={k} multiple freeSolo options={[]} value={rules[k]} disabled={!canWrite} sx={{ mb: 2 }}
                    onChange={(_, v) => setRules({ ...rules, [k]: v.map(x => String(x).trim()).filter(Boolean) })}
                    renderInput={p => <TextField {...p} label={label} helperText={`${help}. Enter מוסיף ערך.`} />} />
            ))}
            <Typography variant="subtitle2" fontWeight={700} sx={{ mt: 1, mb: 1 }}>מה נכתב ל-Priority כשמעבירים קריאה בפורטל</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                הפורטל משנה ב-Priority את השדה «סוג קריאה» (ואת הטכנאי) — אף פעם לא את הסטטוס: את הסטטוס Priority משנה בעצמו לפי הכללים
                שמוגדרים בו. ריק = לא לשנות את «סוג קריאה». הערך חייב להיות קיים ב-Priority — «ממתין ללקוח» ו«אין מענה» קיימים רק ב-Priority של הארגון.
                «הגעה ללקוח», «הצעת מחיר» ו«מעבדה» — ריק: הם מצבים של הפורטל בלבד (החלטת הבעלים).
            </Typography>
            {([
                ['write_call_type', 'לפי המצב בפורטל', s.states],
                ['wait_call_type', '«ממתינה» לפי סיבת ההמתנה (ריק = הערך של «ממתינה» למעלה)', s.wait_reasons],
                ['close_call_type', '«נסגרה» לפי איך הקריאה נסגרה (ריק = הערך של «נסגרה» למעלה)', s.close_codes],
            ] as const).map(([key, title, labels]) => (
                <Box key={key} data-testid={`svc-${key}`} sx={{ mb: 2 }}>
                    <Typography variant="body2" fontWeight={600} sx={{ mb: 1 }}>{title}</Typography>
                    <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                        {Object.entries(rules[key]).map(([k, code]) => (
                            <Autocomplete key={k} freeSolo size="small" options={s.call_types} value={code} disabled={!canWrite}
                                onInputChange={(_, v) => setRules({ ...rules, [key]: { ...rules[key], [k]: v } })}
                                renderInput={p => <TextField {...p} label={labels[k] || k} />} />
                        ))}
                    </Box>
                </Box>
            ))}
            {canWrite && <Button variant="contained" title="שמירת מה שנכתב ל-Priority בכל מעבר" disabled={!dirty} onClick={async () => { if (await save({ rules })) setRules(null); }}>שמירה</Button>}
        </Panel>
    );
};

/** «תבניות»: reply templates with {placeholders}; filled in the card and edited before «שליחה ללקוח» */
export const SvcTemplatesPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { s } = useSvcSettings();
    const waitDefault = s?.options.wait?.template_id ?? null;
    const [data, setData] = useState<{ vars: Record<string, string>; templates: SvcTemplateRow[] } | null>(null);
    const [edit, setEdit] = useState<{ id?: number; title: string; body: string; active: boolean } | null>(null);
    useEffect(() => {
        let alive = true;
        api.svcTemplates().then(d => { if (alive) setData(d); }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }));
        return () => { alive = false; };
    }, [enqueueSnackbar]);
    if (!data) return null;
    return (
        <Panel title="תבניות לתשובה ללקוח" testid="svc-templates" actions={canWrite ? <Button size="small" startIcon={<AddIcon />} title="תבנית חדשה לתשובה ללקוח" onClick={() => setEdit({ title: '', body: '', active: true })}>תבנית</Button> : undefined}>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בכרטיס הקריאה, ב«תשובה ללקוח» וב«שליחת מייל ללקוח» של חלון «המתנה», בוחרים תבנית — והטקסט נכנס לתיבה, עם הפרטים של הקריאה, לפני השליחה.
                ברירת המחדל של המייל מ«המתנה» נבחרת בלשונית «המתנה». משתנים:{' '}
                {Object.entries(data.vars).map(([k, l]) => <Chip key={k} size="small" variant="outlined" label={`{${k}} — ${l}`} title={`כותבים {${k}} בטקסט, ובקריאה הוא מוחלף ב${l}`} sx={{ mr: 0.5, mb: 0.5 }} />)}
            </Typography>
            {edit && (
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mb: 2 }}>
                    <TextField size="small" label="שם" value={edit.title} onChange={e => setEdit({ ...edit, title: e.target.value })} />
                    <TextField size="small" label="טקסט" multiline minRows={3} value={edit.body} onChange={e => setEdit({ ...edit, body: e.target.value })} />
                    <FormControlLabel title="רק תבנית פעילה מופיעה ב«תבנית» בכרטיס הקריאה" control={<Switch checked={edit.active} onChange={e => setEdit({ ...edit, active: e.target.checked })} />} label="פעילה" />
                    <Box sx={{ display: 'flex', gap: 1, justifyContent: 'flex-end' }}>
                        <Button size="small" onClick={() => setEdit(null)}>ביטול</Button>
                        <Button size="small" variant="contained" onClick={async () => {
                            try { setData(await api.svcTemplateSave({ title: edit.title, body: edit.body, active: edit.active }, edit.id)); setEdit(null); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
                        }}>שמירה</Button>
                    </Box>
                </Box>
            )}
            {data.templates.length === 0 && <Typography variant="body2" color="text.secondary">אין תבניות.</Typography>}
            {data.templates.map(t => (
                <Box key={t.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2" fontWeight={600}>{t.title}{!t.active && <Chip size="small" label="לא פעילה" sx={{ ml: 1 }} />}
                            {t.id === waitDefault && <Chip size="small" color="primary" variant="outlined" label="ברירת מחדל למייל מ«המתנה»" title="נבחרה בלשונית «המתנה»" sx={{ ml: 1 }} data-testid="svc-template-wait-default" />}</Typography>
                        <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'pre-wrap' }}>{t.body}</Typography>
                    </Box>
                    {canWrite && <>
                        <Button size="small" title="עריכת התבנית" onClick={() => setEdit({ id: t.id, title: t.title, body: t.body, active: t.active })}>עריכה</Button>
                        <IconButton size="small" aria-label={`מחיקת ${t.title}`} title="מחיקת התבנית (אחרי אישור)" onClick={async () => { if (window.confirm(`למחוק את «${t.title}»?`)) setData(await api.svcTemplateDelete(t.id)); }}><DeleteIcon fontSize="small" /></IconButton>
                    </>}
                </Box>
            ))}
        </Panel>
    );
};

/** «מנהל תורן קבוע» (owner 2026-12-05): the manager of every day nobody else was set for in «לוח המנהל»; his «מחליף» takes over
 *  while the standing one is not on shift today (no «התחלת יום» yet / after «סיום יום»). The server: `manager.duty_info`. */
const StandingDuty: React.FC<{ s: SvcSettings; people: { id: string; name: string }[]; canWrite: boolean; save: (b: SvcSettingsIn) => Promise<boolean> }> = ({ s, people, canWrite, save }) => {
    const d = s.options.duty || { user_id: null, backup_id: null };
    const put = (next: Partial<typeof d>) => {
        const v = { ...d, ...next };
        if (!v.user_id) v.backup_id = null;
        return save({ options: { ...s.options, duty: v } });
    };
    const pick = (label: string, value: string | null, onPick: (v: string | null) => void, testid: string, skip?: string | null, disabled?: boolean) => (
        <TextField select size="small" label={label} value={value || ''} disabled={!canWrite || disabled} onChange={e => onPick(e.target.value || null)}
            sx={{ minWidth: 220 }} inputProps={{ 'data-testid': testid }}>
            <MenuItem value=""><em>ללא</em></MenuItem>
            {people.filter(p => p.id !== skip).map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
            {value && !people.some(p => p.id === value) && <MenuItem value={value}>(משתמש לא פעיל)</MenuItem>}
        </TextField>
    );
    return (
        <Box sx={{ border: 1, borderColor: SVC.border, borderRadius: 2, p: 1.5, mb: 1.5 }} data-testid="svc-duty-standing">
            <Typography sx={{ fontWeight: 600, fontSize: 14, mb: 0.5 }}>מנהל תורן קבוע</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                מי שהוא מנהל התורן בכל יום שלא נקבע לו מישהו אחר ב«לוח המנהל». «מחליף» — מנהל התורן כשהקבוע לא במשמרת היום (עוד לא לחץ «התחלת יום» או כבר «סיום יום»).
                מי שנקבע ליום מסוים ב«לוח המנהל» תמיד קודם.
            </Typography>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                {pick('מנהל תורן קבוע', d.user_id, v => put({ user_id: v, backup_id: v && v === d.backup_id ? null : d.backup_id }), 'svc-duty-standing-main')}
                {pick('מחליף כשהקבוע לא במשמרת', d.backup_id, v => put({ backup_id: v }), 'svc-duty-standing-backup', d.user_id, !d.user_id)}
            </Box>
        </Box>
    );
};

/** «מנהל תורן»: may anyone declare themselves today's manager; when a ticket without an owner reaches the manager */
export const SvcDutyPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    useEffect(() => { api.svcPeople().then(setPeople).catch(() => undefined); }, []);
    const [mins, setMins] = useState<string | null>(null);
    const [onsite, setOnsite] = useState<string | null>(null);
    const [late, setLate] = useState<string | null>(null);
    if (!s) return null;
    const lateValue = late ?? String(s.transfer_accept_min);
    const value = mins ?? String(s.unassigned_alert_min);
    const onsiteValue = onsite ?? String(s.onsite_alert_min);
    return (
        <Panel title="מנהל תורן" testid="svc-duty-settings">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                המנהל יכול להיות כל משתמש בפורטל — קבוע (כאן), או ליום מסוים ב«לוח המנהל». ביום שלו הוא יכול לשבץ קריאות לכל אחד ולתכנן יציאות לאחרים, ומקבל בפעמון את הקריאות שאף אחד לא לקח.
                בלי מנהל תורן — את ההתראות מקבל כל מי שיש לו «שיבוץ וניהול».
            </Typography>
            <StandingDuty s={s} people={people} canWrite={canWrite} save={save} />
            <FormControlLabel disabled={!canWrite} title="כשדולק — כל מי שעובד על קריאות יכול לקבוע את עצמו מנהל תורן להיום ב«לוח המנהל»" control={<Switch checked={s.duty_self} onChange={e => save({ duty_self: e.target.checked })} />}
                label="כל מי שעובד על קריאות יכול ללחוץ «אני מנהל/ת תורן/ית היום»" />
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 1.5, flexWrap: 'wrap' }}>
                <TextField size="small" type="number" label="קריאה בלי מטפל — התראה למנהל אחרי (דקות)" value={value} disabled={!canWrite} onChange={e => setMins(e.target.value)} sx={{ minWidth: 300 }} />
                {canWrite && <Button variant="contained" size="small" disabled={value === String(s.unassigned_alert_min)} onClick={async () => { if (await save({ unassigned_alert_min: Number(value) })) setMins(null); }}>שמירה</Button>}
            </Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 1.5, flexWrap: 'wrap' }}>
                <TextField size="small" type="number" label="«אצל לקוח» שנשכח — תזכורת לטכנאי ולמנהל אחרי (דקות)" value={onsiteValue} disabled={!canWrite}
                    onChange={e => setOnsite(e.target.value)} sx={{ minWidth: 300 }} inputProps={{ 'data-testid': 'svc-onsite-alert' }} />
                {canWrite && <Button variant="contained" size="small" disabled={onsiteValue === String(s.onsite_alert_min)} onClick={async () => { if (await save({ onsite_alert_min: Number(onsiteValue) })) setOnsite(null); }}>שמירה</Button>}
            </Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 1.5, flexWrap: 'wrap' }}>
                <TextField size="small" type="number" label="העברה שלא התקבלה — התראה למנהל אחרי (דקות)" value={lateValue} disabled={!canWrite}
                    onChange={e => setLate(e.target.value)} sx={{ minWidth: 300 }} />
                {canWrite && <Button variant="contained" size="small" disabled={lateValue === String(s.transfer_accept_min)} onClick={async () => { if (await save({ transfer_accept_min: Number(lateValue) })) setLate(null); }}>שמירה</Button>}
            </Box>
        </Panel>
    );
};

/** «טכנאים»: every portal user can be a technician; their Priority login (TECHNICIANLOGIN) */
export const SvcTechniciansPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcTechnicians | null>(null);
    const [edit, setEdit] = useState<Record<string, string>>({});
    const load = useCallback(() => api.svcTechnicians()
        .then(d => { setData(d); setEdit(Object.fromEntries(d.users.map(u => [u.id, u.priority_login || '']))); })
        .catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const free = data.logins_seen.filter(l => !l.linked);
    const options = data.logins_seen.map(l => l.login);
    return (
        <Box data-testid="svc-technicians">
            <Panel title="משתמשי הפורטל ← שם המשתמש ב-Priority">
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    כל משתמש פעיל בפורטל יכול לטפל בקריאות. כדי שהפורטל יזהה את הטכנאי של קריאה (TECHNICIANLOGIN) ובהמשך ירשום אותו ב-Priority, משייכים לו את שם המשתמש שלו ב-Priority.
                    רשימת המשתמשים של Priority לא זמינה דרך ה-API — ההצעות הן השמות שמופיעים בקריאות.
                </Typography>
                <Table size="small">
                    <TableHead><TableRow><TableCell>משתמש בפורטל</TableCell><TableCell>שם משתמש ב-Priority</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>
                        {data.users.map(u => {
                            const changed = (edit[u.id] || '') !== (u.priority_login || '');
                            return (
                                <TableRow key={u.id}>
                                    <TableCell>{u.full_name ? `${u.full_name} (${u.username})` : u.username}</TableCell>
                                    <TableCell sx={{ minWidth: 200 }}>
                                        <Autocomplete freeSolo size="small" options={options} value={edit[u.id] || ''} disabled={!canWrite}
                                            onInputChange={(_, v) => setEdit({ ...edit, [u.id]: v })}
                                            renderInput={p => <TextField {...p} placeholder="—" inputProps={{ ...p.inputProps, 'aria-label': `שם ב-Priority של ${u.username}` }} />} />
                                    </TableCell>
                                    <TableCell align="left">
                                        {canWrite && changed && <Button size="small" variant="outlined" title="שמירת השם של המשתמש ב-Priority — הוא נכתב כטכנאי כשהמשתמש לוקח קריאה" onClick={async () => {
                                            try { await api.svcSetTechnician(u.id, (edit[u.id] || '').trim() || null); enqueueSnackbar('נשמר', { variant: 'success' }); load(); }
                                            catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
                                        }}>שמירה</Button>}
                                    </TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </Panel>
            <Panel title="שמות ב-Priority בלי משתמש בפורטל">
                {free.length === 0 ? <Typography variant="body2" color="text.secondary">כל השמות שמופיעים בקריאות משויכים.</Typography> : (
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        {free.map(l => <Tooltip key={l.login} title={l.means_unassigned ? `${l.tickets} קריאות — השם הזה מסמן «עוד לא שובץ» (הגדרה בלשונית «סטטוסים»)` : `${l.tickets} קריאות`}>
                            <Chip label={`${l.login} · ${l.tickets}${l.means_unassigned ? ' · לא שובץ' : ''}`} variant="outlined" /></Tooltip>)}
                    </Box>
                )}
            </Panel>
        </Box>
    );
};


/** «צ'ק-ליסטים»: lists of items that become tasks of a ticket (one item per line; «!» at the start = required) */
export const SvcChecklistsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<SvcChecklistRow[] | null>(null);
    const [edit, setEdit] = useState<{ id?: number; title: string; text: string; active: boolean } | null>(null);
    useEffect(() => {
        let alive = true;
        api.svcChecklists().then(d => { if (alive) setRows(d.checklists); }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }));
        return () => { alive = false; };
    }, [enqueueSnackbar]);
    if (!rows) return null;
    const toText = (c: SvcChecklistRow) => c.items.map(i => `${i.required ? '!' : ''}${i.text}`).join('\n');
    const save = async () => {
        if (!edit) return;
        const items = edit.text.split('\n').map(l => l.trim()).filter(Boolean).map(l => ({ text: l.replace(/^!\s*/, ''), required: l.startsWith('!') }));
        try { setRows((await api.svcChecklistSave({ title: edit.title, items, active: edit.active }, edit.id)).checklists); setEdit(null); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Panel title="צ'ק-ליסטים" testid="svc-checklists" actions={canWrite ? <Button size="small" startIcon={<AddIcon />} onClick={() => setEdit({ title: '', text: '', active: true })}>צ'ק-ליסט</Button> : undefined}>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בכרטיס הקריאה, ב«עבודה פנימית» ← «צ'ק-ליסט», בוחרים רשימה — והסעיפים שמסמנים נהיים משימות. שם מופיעים גם «נהלי עבודה» של הלקוח (הסעיפים של הרשימות שבנוהל), למי שמורשה לראות אותם.
            </Typography>
            {edit && (
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mb: 2 }}>
                    <TextField size="small" label="שם" value={edit.title} onChange={e => setEdit({ ...edit, title: e.target.value })} />
                    <TextField size="small" label="סעיפים — סעיף בכל שורה; «!» בתחילת השורה = חובה לפני סגירה" multiline minRows={4} value={edit.text} onChange={e => setEdit({ ...edit, text: e.target.value })} />
                    <FormControlLabel control={<Switch checked={edit.active} onChange={e => setEdit({ ...edit, active: e.target.checked })} />} label="פעיל" />
                    <Box sx={{ display: 'flex', gap: 1, justifyContent: 'flex-end' }}>
                        <Button size="small" onClick={() => setEdit(null)}>ביטול</Button>
                        <Button size="small" variant="contained" onClick={save}>שמירה</Button>
                    </Box>
                </Box>
            )}
            {rows.length === 0 && <Typography variant="body2" color="text.secondary">אין צ'ק-ליסטים.</Typography>}
            {rows.map(c => (
                <Box key={c.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2" fontWeight={600}>{c.title}{!c.active && <Chip size="small" label="לא פעיל" sx={{ ml: 1 }} />}</Typography>
                        <Typography variant="caption" color="text.secondary">{c.items.map(i => i.text + (i.required ? ' (חובה)' : '')).join(' · ')}</Typography>
                    </Box>
                    {canWrite && <>
                        <Button size="small" onClick={() => setEdit({ id: c.id, title: c.title, text: toText(c), active: c.active !== false })}>עריכה</Button>
                        <IconButton size="small" aria-label={`מחיקת ${c.title}`} onClick={async () => { if (window.confirm(`למחוק את «${c.title}»?`)) setRows((await api.svcChecklistDelete(c.id)).checklists); }}><DeleteIcon fontSize="small" /></IconButton>
                    </>}
                </Box>
            ))}
        </Panel>
    );
};

const EMPTY_ACTION: SvcActionTpl = { title: '', reply: '', wait_reason: null, wait_hours: null, task_title: '', task_hours: null, checklist_id: null, active: true };

/** «פעולות מוכנות»: one button in the card fills a reply, a wait, a task and a checklist — the technician edits it before «ביצוע» */
export const SvcActionsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcActionTpls | null>(null);
    const [lists, setLists] = useState<SvcChecklistRow[]>([]);
    const [edit, setEdit] = useState<SvcActionTpl | null>(null);
    useEffect(() => {
        let alive = true;
        api.svcActionTpls().then(d => { if (alive) setData(d); }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }));
        api.svcChecklists().then(d => { if (alive) setLists(d.checklists); }).catch(() => undefined);
        return () => { alive = false; };
    }, [enqueueSnackbar]);
    if (!data) return null;
    const num = (v: string) => (v === '' ? null : Number(v));
    const save = async () => {
        if (!edit) return;
        try { setData(await api.svcActionTplSave(edit, edit.id)); setEdit(null); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const describe = (a: SvcActionTpl) => [
        a.reply && 'תשובה ללקוח', a.wait_reason && `המתנה: ${data.wait_reasons[a.wait_reason] || a.wait_reason} · ${a.wait_hours} שע׳`,
        a.task_title && `משימה: ${a.task_title}${a.task_hours ? ` · ${a.task_hours} שע׳` : ''}`, a.checklist_id && `צ'ק-ליסט: ${lists.find(l => l.id === a.checklist_id)?.title || a.checklist_id}`,
    ].filter(Boolean).join(' · ');
    return (
        <Panel title="פעולות מוכנות" testid="svc-actions-settings" actions={canWrite ? <Button size="small" startIcon={<AddIcon />} onClick={() => setEdit({ ...EMPTY_ACTION })}>פעולה</Button> : undefined}>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בכרטיס קריאה שאצלכם — «פעולה מוכנה…»: התשובה, ההמתנה, המשימה והצ'ק-ליסט ממולאים מראש, ואפשר לשנות כל דבר לפני «ביצוע». בתשובה אפשר את המשתנים של התבניות:{' '}
                {Object.keys(data.vars).map(k => `{${k}}`).join(' ')}
            </Typography>
            {edit && (
                <Box sx={{ display: 'grid', gap: 1, mb: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <TextField size="small" label="שם" value={edit.title} onChange={e => setEdit({ ...edit, title: e.target.value })} sx={{ gridColumn: '1 / -1' }} />
                    <TextField size="small" label="תשובה ללקוח (לא חובה)" multiline minRows={3} value={edit.reply || ''} onChange={e => setEdit({ ...edit, reply: e.target.value })} sx={{ gridColumn: '1 / -1' }} />
                    <TextField select size="small" label="המתנה" value={edit.wait_reason || ''} onChange={e => setEdit({ ...edit, wait_reason: e.target.value || null })}>
                        <MenuItem value="">בלי המתנה</MenuItem>
                        {Object.entries(data.wait_reasons).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    <TextField size="small" type="number" label="חוזרים לטיפול אחרי (שעות)" value={edit.wait_hours ?? ''} disabled={!edit.wait_reason} onChange={e => setEdit({ ...edit, wait_hours: num(e.target.value) })} />
                    <TextField size="small" label="משימה (לא חובה)" value={edit.task_title || ''} onChange={e => setEdit({ ...edit, task_title: e.target.value })} />
                    <TextField size="small" type="number" label="המשימה עד (שעות)" value={edit.task_hours ?? ''} disabled={!edit.task_title} onChange={e => setEdit({ ...edit, task_hours: num(e.target.value) })} />
                    <TextField select size="small" label="צ'ק-ליסט" value={edit.checklist_id ?? ''} onChange={e => setEdit({ ...edit, checklist_id: e.target.value === '' ? null : Number(e.target.value) })}>
                        <MenuItem value="">בלי</MenuItem>
                        {lists.map(l => <MenuItem key={l.id} value={l.id}>{l.title}</MenuItem>)}
                    </TextField>
                    <FormControlLabel control={<Switch checked={edit.active} onChange={e => setEdit({ ...edit, active: e.target.checked })} />} label="פעילה" />
                    <Box sx={{ display: 'flex', gap: 1, justifyContent: 'flex-end', gridColumn: '1 / -1' }}>
                        <Button size="small" onClick={() => setEdit(null)}>ביטול</Button>
                        <Button size="small" variant="contained" onClick={save}>שמירה</Button>
                    </Box>
                </Box>
            )}
            {data.actions.length === 0 && <Typography variant="body2" color="text.secondary">אין פעולות מוכנות.</Typography>}
            {data.actions.map(a => (
                <Box key={a.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2" fontWeight={600}>{a.title}{!a.active && <Chip size="small" label="לא פעילה" sx={{ ml: 1 }} />}</Typography>
                        <Typography variant="caption" color="text.secondary">{describe(a)}</Typography>
                    </Box>
                    {canWrite && <>
                        <Button size="small" onClick={() => setEdit({ ...a })}>עריכה</Button>
                        <IconButton size="small" aria-label={`מחיקת ${a.title}`} onClick={async () => { if (window.confirm(`למחוק את «${a.title}»?`)) setData(await api.svcActionTplDelete(a.id as number)); }}><DeleteIcon fontSize="small" /></IconButton>
                    </>}
                </Box>
            ))}
        </Panel>
    );
};


const AUTO_LIMITS: [string, string, string][] = [['vip_untaken_min', 'vip_untaken', 'דקות'], ['stale_hours', 'stale', 'שעות'], ['pool_days', 'pool_old', 'ימים'], ['vip_factor_pct', '', '%']];

/** «כללים אוטומטיים»: what the rules look for and when — they only record («יומן כללים») and notify; never change a ticket */
export const SvcAutoRulesPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [nums, setNums] = useState<Record<string, string>>({});
    if (!s) return null;
    const ar = s.auto_rules;
    const val = (k: string) => nums[k] ?? String(ar[k]);
    const dirty = AUTO_LIMITS.some(([k]) => val(k) !== String(ar[k]));
    return (
        <Panel title="כללים אוטומטיים" testid="svc-auto-rules">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                הכללים בודקים כל דקה את העותק של הפורטל. כשכלל מוצא קריאה — הוא רושם אותה ב«יומן כללים» (ב«לוח המנהל» ובציר הזמן של הקריאה) ומתריע בפעמון.
                כלל אף פעם לא משנה קריאה, לא משבץ ולא כותב ל-Priority. כלל כבוי — לא נרשם ולא מתריע.
            </Typography>
            {Object.entries(s.auto_rule_labels).map(([k, label]) => {
                const lim = AUTO_LIMITS.find(x => x[1] === k);
                return (
                    <Box key={k} sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', py: 0.5 }}>
                        <FormControlLabel disabled={!canWrite} sx={{ minWidth: 260 }} control={<Switch checked={!!ar[k]} onChange={e => save({ auto_rules: { ...ar, [k]: e.target.checked } })} />} label={label} />
                        {lim && <TextField size="small" type="number" label={lim[2]} value={val(lim[0])} disabled={!canWrite} sx={{ width: 120 }}
                            onChange={e => setNums({ ...nums, [lim[0]]: e.target.value })} inputProps={{ 'data-testid': `svc-auto-${lim[0]}` }} />}
                        {k === 'unassigned_long' && <Typography variant="caption" color="text.secondary">אחרי הזמן שב«מנהל תורן» ({s.unassigned_alert_min} דקות)</Typography>}
                    </Box>
                );
            })}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', py: 0.5 }}>
                <Typography variant="body2" sx={{ minWidth: 260 }}>מקדם VIP</Typography>
                <TextField size="small" type="number" label="%" value={val('vip_factor_pct')} disabled={!canWrite} sx={{ width: 120 }}
                    onChange={e => setNums({ ...nums, vip_factor_pct: e.target.value })} inputProps={{ 'data-testid': 'svc-auto-vip_factor_pct' }} />
                <Typography variant="caption" color="text.secondary">לקריאת VIP «בלי מטפל» ו«בלי תנועה» מתריעים אחרי האחוז הזה מהזמן (ברירת מחדל 50%)</Typography>
            </Box>
            {canWrite && <Box sx={{ mt: 1 }}>
                <Button size="small" variant="contained" title="שמירת הזמנים של הכללים האוטומטיים" disabled={!dirty} onClick={async () => {
                    if (await save({ auto_rules: { ...ar, ...Object.fromEntries(AUTO_LIMITS.map(([k]) => [k, Number(val(k))])) } })) setNums({});
                }}>שמירת הזמנים</Button>
            </Box>}
        </Panel>
    );
};


/** «המתנה» (owner 2026-12-01, `options.wait`): a ticket waiting longer than N hours goes back to «ממתינה להקצאה» by itself (the mark
 *  «הייתה בהמתנה», a pop-up at the manager of the day), and «שליחת מייל ללקוח» in the «המתנה» window — for which reasons, ticked from
 *  the start or not, and the default template («תבניות» — the same reply templates). */
export const SvcWaitPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [hours, setHours] = useState<string | null>(null);
    const [tpls, setTpls] = useState<SvcTemplateRow[] | null>(null);
    useEffect(() => { api.svcTemplates().then(d => setTpls(d.templates)).catch(() => setTpls([])); }, []);
    if (!s) return null;
    const w = s.options.wait || { return: true, hours: 24, mail: true, mail_reasons: ['no_answer'], mail_checked: false, template_id: null };
    const put = (next: Partial<typeof w>) => save({ options: { ...s.options, wait: { ...w, ...next } } });
    const h = hours ?? String(w.hours);
    const active = (tpls || []).filter(x => x.active);
    const lost = w.template_id && tpls && !active.some(x => x.id === w.template_id);
    return (<>
        <Panel title="חזרה מ«ממתינה» לתור" testid="svc-wait-return-settings">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                קריאה שנמצאת ב«ממתינה» יותר מהזמן הזה חוזרת לבד ל«ממתינה להקצאה» — בלי מטפל, עם הסימון «הייתה בהמתנה», והמנהל התורן מקבל חלון קופץ
                (כשאין מנהל תורן — כל מי שיש לו «שיבוץ וניהול»). כשלהמתנה יש תאריך משלה («עד תאריך» / «מועד קבוע מראש») מאוחר יותר — סופרים ממנו.
                ב-Priority נכתבים «לשיבוץ» ו«מעבדה», כמו ב«שחרור» (רק כש«כתיבה ל-Priority» פעילה).
            </Typography>
            <FormControlLabel disabled={!canWrite} control={<Switch checked={w.return} onChange={e => put({ return: e.target.checked })} inputProps={{ 'data-testid': 'svc-wait-return-on' } as object} />}
                label="להחזיר לתור קריאות שממתינות יותר מדי" />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                <TextField size="small" type="number" label="אחרי (שעות)" value={h} disabled={!canWrite || !w.return} sx={{ width: 140 }}
                    onChange={e => setHours(e.target.value)} inputProps={{ min: 1, max: 720, 'data-testid': 'svc-wait-return-hours' }} />
                {canWrite && <Button size="small" variant="contained" disabled={h === String(w.hours)} data-testid="svc-wait-return-save"
                    onClick={async () => { if (await put({ hours: Number(h) })) setHours(null); }}>שמירה</Button>}
                <Typography variant="body2" color="text.secondary">24 = יום</Typography>
            </Box>
        </Panel>
        <Panel title="מייל ללקוח מ«המתנה»" testid="svc-wait-mail-settings">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בחלון «המתנה», בסיבות שמסומנות כאן, מופיעה «שליחת מייל ללקוח». הטקסט של «תיאור» נשלח ללקוח במייל עם החתימה של הטכנאי, ומופיע ב«התכתבות»
                כמו תשובה ללקוח. המייל של איש הקשר ב«עובדים» ממולא מראש; אפשר להחליף אותו או להקליד כתובת — לשליחה הזאת בלבד.
            </Typography>
            <FormControlLabel disabled={!canWrite} control={<Switch checked={w.mail} onChange={e => put({ mail: e.target.checked })} inputProps={{ 'data-testid': 'svc-wait-mail-on' } as object} />}
                label="«שליחת מייל ללקוח» בחלון «המתנה»" />
            <Typography sx={{ fontSize: 13, fontWeight: 600, mt: 1 }}>בסיבות</Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 2 }}>
                {Object.entries(s.wait_reasons).map(([k, l]) => (
                    <FormControlLabel key={k} disabled={!canWrite || !w.mail} label={l} control={<Checkbox size="small" checked={w.mail_reasons.includes(k)}
                        onChange={e => put({ mail_reasons: e.target.checked ? [...w.mail_reasons, k] : w.mail_reasons.filter(x => x !== k) })} inputProps={{ 'data-testid': `svc-wait-mail-reason-${k}` } as object} />} />
                ))}
            </Box>
            <FormControlLabel disabled={!canWrite || !w.mail} control={<Switch checked={w.mail_checked} onChange={e => put({ mail_checked: e.target.checked })} />}
                label="מסומנת מראש (אפשר להוריד את הסימון בחלון)" />
            <Box sx={{ mt: 1.5 }}>
                <TextField select size="small" label="תבנית ברירת מחדל" value={w.template_id && active.some(x => x.id === w.template_id) ? String(w.template_id) : ''}
                    disabled={!canWrite || !w.mail} sx={{ minWidth: 260 }} onChange={e => put({ template_id: e.target.value ? Number(e.target.value) : null })}
                    SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }} inputProps={{ 'data-testid': 'svc-wait-mail-template-default' }}>
                    <MenuItem value="">בלי — «תיאור» נשאר ריק</MenuItem>
                    {active.map(x => <MenuItem key={x.id} value={String(x.id)}>{x.title}</MenuItem>)}
                </TextField>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>
                    ממלאת את «תיאור» כשמסמנים את המייל. אפשר לבחור בחלון כל תבנית אחרת; עורכים את התבניות בלשונית «תבניות».
                    {lost && ' התבנית שנבחרה נמחקה או לא פעילה — בוחרים אחרת.'}
                </Typography>
            </Box>
        </Panel>
    </>);
};

/** «דחיפות» in the queue (owner 2026-11-25, services/service_calls/urgency.py): the waiting time's thresholds and whether SLA / VIP raise it */
export const SvcUrgencyPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [form, setForm] = useState<{ yellow: string; red: string } | null>(null);
    if (!s) return null;
    const u = s.options.urgency || { yellow_hours: 4, red_hours: 24, sla: true, vip: true };
    const f = form || { yellow: String(u.yellow_hours), red: String(u.red_hours) };
    const dirty = f.yellow !== String(u.yellow_hours) || f.red !== String(u.red_hours);
    const put = (next: Partial<typeof u>) => save({ options: { ...s.options, urgency: { ...u, ...next } } });
    const dot = (c: string) => <Box component="span" sx={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', bgcolor: c, mr: 0.75 }} />;
    return (
        <Panel title="דחיפות בתור הקריאות" testid="svc-urgency-settings">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                לכל קריאה פתוחה יש «דחיפות» בשלוש דרגות: «רגילה» (ירוק), «גבוהה» (חום) ו«בהול» (אדום). היא נקבעת לבד — הגבוהה מבין ה-SLA וזמן ההמתנה (משעת הפתיחה),
                ו-VIP מעלה אותה בדרגה אחת. מי שיש לו «קביעת דחיפות» יכול לקבוע אותה ידנית בתור (ולהחזיר ל«אוטומטית»).
            </Typography>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mb: 1.5 }}>
                <Typography variant="body2">{dot(SVC.ok)}«רגילה» — פתוחה פחות מ-{f.yellow || '…'} שעות</Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <Typography variant="body2" sx={{ minWidth: 150 }}>{dot(SVC.brown)}«גבוהה» — מ-</Typography>
                    <TextField size="small" type="number" label="שעות" value={f.yellow} disabled={!canWrite} sx={{ width: 110 }}
                        onChange={e => setForm({ ...f, yellow: e.target.value })} inputProps={{ 'data-testid': 'svc-urgency-yellow', min: 1 }} />
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <Typography variant="body2" sx={{ minWidth: 150 }}>{dot(SVC.bad)}«בהול» — מ-</Typography>
                    <TextField size="small" type="number" label="שעות" value={f.red} disabled={!canWrite} sx={{ width: 110 }}
                        onChange={e => setForm({ ...f, red: e.target.value })} inputProps={{ 'data-testid': 'svc-urgency-red', min: 1 }} />
                </Box>
                {canWrite && <Box><Button size="small" variant="contained" disabled={!dirty} data-testid="svc-urgency-save" title="שמירת השעות של הדרגות"
                    onClick={async () => { if (await put({ yellow_hours: Number(f.yellow), red_hours: Number(f.red) })) setForm(null); }}>שמירת השעות</Button></Box>}
            </Box>
            <FormControlLabel disabled={!canWrite} title="קריאה בסיכון SLA — «גבוהה», בחריגה — «בהול»" control={<Switch checked={u.sla} onChange={e => put({ sla: e.target.checked })} />} label="SLA משפיע (בסיכון — «גבוהה», חריגה — «בהול»)" />
            <FormControlLabel disabled={!canWrite} title="קריאת VIP עולה דרגה אחת: «רגילה» ← «גבוהה», «גבוהה» ← «בהול»" control={<Switch checked={u.vip} onChange={e => put({ vip: e.target.checked })} />} label="VIP מעלה בדרגה אחת" />
        </Panel>
    );
};


/** «אפשרויות» (stage 5, owner 2026-11-21: options, each OFF until turned on here). Claude for a ticket — suggestions a technician edits. */
export const SvcOptionsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    if (!s) return null;
    const ai = s.options.ai;
    return (<>
        <SvcNoticeOptions canWrite={canWrite} s={s} save={save} />
        <Panel title="Claude בקריאות" testid="svc-options-ai">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בדף הקריאה: «סיכום», «פתרונות דומים» (קריאות סגורות שהפורטל מצא) ו«טיוטה עם Claude» לתשובה ללקוח. הכול הצעה בלבד —
                שום דבר לא נשמר ולא נשלח בלי שהטכנאי עורך ולוחץ «שליחה ללקוח». לפני השליחה ל-Anthropic הפורטל מסיר מהטקסט שמות של הלקוח,
                אנשי הקשר והעובדים, מספר הקריאה, טלפונים, מיילים, כתובות IP, קישורים, סיסמאות ומחרוזות ארוכות. המפתח והחשבון — של «עוזר קולי»;
                העלות נספרת שם. כל בקשה נרשמת ביומן הפעולות.
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
                <FormControlLabel disabled={!canWrite} title="מציג בדף הקריאה «סיכום», «פתרונות דומים» ו«טיוטה עם Claude» — הצעות בלבד" control={<Switch checked={ai.enabled} onChange={e => save({ options: { ...s.options, ai: { ...ai, enabled: e.target.checked } } })} />}
                    label="Claude בקריאות" data-testid="svc-ai-enabled" />
                <TextField select size="small" label="מודל" value={ai.model} disabled={!canWrite} sx={{ minWidth: 200 }}
                    onChange={e => save({ options: { ...s.options, ai: { ...ai, model: e.target.value } } })}>
                    {Object.entries(s.ai_models).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                </TextField>
            </Box>
        </Panel>
    </>);
};

/** «משימות» (owner 2026-11-28, backend tasks.py): which reasons the portal turns into a task by itself — each a switch; off closes
 *  its open tasks (the archive keeps them). Tasks made by people are not here. */
const TASK_AUTO: [string, string, string][] = [
    ['wait', 'ממתינה', 'כל קריאה ב«ממתינה» — עם התיאור שנכתב ב«המתנה» ומועד «חוזרים לטיפול עד»; למי שהקריאה אצלו'],
    ['replied', 'הלקוח השיב', 'הלקוח השיב ואף אחד לא ענה חצי שעה; למי שהקריאה אצלו'],
    ['due', 'עבר מועד היעד', '«מועד יעד» הפנימי של הקריאה עבר'],
    ['sla', 'חריגה מ-SLA', 'יעד SLA של הקריאה עבר'],
    ['vip', 'קריאת VIP בלי מטפל', 'למנהל התורן — לשבץ'],
    ['visit_late', 'יציאה באיחור', 'עבר «עד תאריך» של יציאה במאגר (למנהל התורן), או יציאה מתוכננת מיום שעבר לא סוכמה (לטכנאי)'],
    ['quote_late', 'הצעת מחיר לא נשלחה', 'עבר «לשלוח עד»; למי שמכין'],
    ['quote_noanswer', 'אין תשובה להצעת מחיר', 'נשלחה לפני 3 ימים ויותר בלי תשובה'],
    ['lab_part', 'הגיע מועד החלק', 'במעבדה, «ממתין לחלקים» — הגיע מועד ההגעה של החלק'],
    ['lab_stuck', 'מכשיר במעבדה בלי התקדמות', '3 ימים ויותר באותו שלב'],
    ['outbox', 'עדכון ל-Priority לא עבר', 'נכשל או «התנגשות» — למי ששינה'],
    ['mention', 'נדרשת תשובה', 'אזכור «נדרשת תשובה עד» בהערה פנימית — למי שנשאל'],
    ['transfer', 'העברה ממתינה לקבלה', 'למי שהועברה אליו'],
    ['survey', 'דירוג נמוך בסקר', 'דירוג 1–3 — לחזור ללקוח; נסגרת רק בידי אדם'],
];

type TaskPerson = { id: string; name: string; access: boolean };
type TaskPut = (part: Partial<SvcTaskOptions>) => Promise<boolean>;
type TaskPartProps = { tk: SvcTaskOptions; put: TaskPut; people: TaskPerson[] | null; canWrite: boolean };

/** the other modules' problems as tasks (backend task_sources.py), by source: its switches (`auto`), then `sources.<key>` */
const TASK_SOURCES: { key: keyof SvcTaskOptions['sources']; title: string; kinds: [string, string][]; note?: string }[] = [
    { key: 'acronis', title: 'Acronis', kinds: [['acronis_fail', 'גיבוי נכשל'], ['acronis_stale', 'אין גיבוי N ימים']] },
    { key: 'firewall', title: 'FortiGate', kinds: [['fw_offline', 'לא מדווח'], ['fw_firmware', 'עדכון FortiOS מומלץ'], ['fw_vuln', 'FortiOS פגיע']],
        note: 'מתי FortiGate «לא מדווח» ואיזו גרסה פגיעה — לפי הגדרות ההתראות של «פיירוולים (FortiGate)».' },
    { key: 'domains', title: 'דומיינים ותעודות SSL', kinds: [['domain_expiry', 'רישום דומיין עומד לפוג'], ['ssl_expiry', 'תעודת SSL עומדת לפוג']] },
    { key: 'm365', title: 'Microsoft 365', kinds: [['m365_alert', 'התראות אבטחה']] },
    { key: 'calls', title: 'טלפוניה', kinds: [['missed', 'שיחה שלא נענתה בלי קריאה']],
        note: 'המשימה לא מציגה את המספר — הוא ב«שיחות», למי שמורשה לראות אותו.' },
];
const TASK_FEATURES: [keyof SvcTaskFeatures, string][] = [
    ['kanban', 'לוח (חדשה / בעבודה / ממתינה)'], ['bulk', 'פעולה על כמה משימות'], ['comments', 'תגובות'], ['files', 'קבצים'], ['checklists', 'רשימות תיוג'],
    ['subtasks', 'תת-משימות'], ['templates', 'תבניות משימה'], ['recurring', 'משימות קבועות'], ['reports', 'דוחות'], ['company_tab', 'משימות בתיק לקוח'],
    ['card_assign', 'משימה למישהו מכרטיס הקריאה'], ['reminders', 'תזכורת בתאריך ובשעה (חלון קופץ)'],
];
const TASK_COLUMNS: [SvcTaskStatus, string][] = [['new', 'העמודה הראשונה («חדשה»)'], ['doing', 'העמודה השנייה («בעבודה»)'], ['waiting', 'העמודה השלישית («ממתינה»)']];
const TASK_DAYS = [['א׳', 'ראשון'], ['ב׳', 'שני'], ['ג׳', 'שלישי'], ['ד׳', 'רביעי'], ['ה׳', 'חמישי'], ['ו׳', 'שישי'], ['ש׳', 'שבת']];
const TASK_DIGEST_PARTS: ['late' | 'today' | 'new', string][] = [['late', 'באיחור'], ['today', 'להיום'], ['new', 'חדשות בשבילי']];

/** a user of «משימות» (api.svcTaskPeople); '' = nobody chosen — the caller says what that means in `label` */
const TaskPersonPick: React.FC<{ people: TaskPerson[] | null; value: string; onChange: (id: string) => void; label: string; disabled: boolean; testid?: string }> = (
    { people, value, onChange, label, disabled, testid }) => {
    const list = people || [];
    const found = list.find(p => p.id === value);
    const cur = value ? found || { id: value, name: people ? 'משתמש לא פעיל' : '…', access: false } : null;
    const options = cur && !found ? [...list, cur] : list;
    return (
        <Autocomplete size="small" options={options} value={cur} disabled={disabled} sx={{ minWidth: 240, flex: '1 1 240px' }}
            getOptionLabel={p => p.name} isOptionEqualToValue={(a, b) => a.id === b.id} onChange={(_, v) => onChange(v?.id || '')}
            renderOption={(props, p) => <li {...props} key={p.id}>{p.name}</li>}
            renderInput={p => <TextField {...p} label={label} inputProps={{ ...p.inputProps, 'data-testid': testid }} />} />
    );
};

/** a number that is saved when the field is left (or Enter) — never on every keystroke */
const TaskNumField: React.FC<{ label: string; value: number; min: number; max: number; disabled: boolean; onSave: (n: number) => Promise<boolean>; testid?: string;
    width?: number; helper?: string }> = ({ label, value, min, max, disabled, onSave, testid, width = 220, helper }) => {
    const [draft, setDraft] = useState<string | null>(null);
    const text = draft ?? String(value);
    const n = Number(text);
    const bad = text.trim() === '' || !Number.isInteger(n) || n < min || n > max;
    const commit = async () => {
        if (draft === null || bad) return;
        if (n === value || await onSave(n)) setDraft(null);
    };
    return (
        <TextField size="small" type="number" label={label} value={text} disabled={disabled} error={bad} sx={{ width }} helperText={bad ? `בין ${min} ל-${max}` : helper}
            onChange={e => setDraft(e.target.value)} onBlur={commit} onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); }}
            inputProps={{ min, max, 'data-testid': testid }} />
    );
};

/** «משימות ממודולים אחרים»: per source — its switches, its limit, who gets the tasks and their priority */
const TaskSourcesPanel: React.FC<TaskPartProps> = ({ tk, put, people, canWrite }) => {
    const setSrc = <K extends keyof SvcTaskOptions['sources']>(key: K, part: Partial<SvcTaskOptions['sources'][K]>) =>
        put({ sources: { ...tk.sources, [key]: { ...tk.sources[key], ...part } } });
    return (
        <Panel title="משימות ממודולים אחרים" testid="svc-task-sources">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בעיות שהפורטל רואה בעותקים המקומיים של המודולים האחרים (בלי לפנות למערכות עצמן) נהיות משימה של החברה. הכול כבוי עד שמדליקים — בהדלקה כל בעיה
                שקיימת עכשיו נהיית משימה. המשימה הולכת למי שנבחר כאן (ריק — המנהל התורן) ונסגרת לבד כשהבעיה נעלמת.
            </Typography>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                {TASK_SOURCES.map(({ key, title, kinds, note }) => {
                    const src = tk.sources[key];
                    return (
                        <Box key={key} data-testid={`svc-task-src-${key}`} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1.5 }}>
                            <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 0.5 }}>{title}</Typography>
                            <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 2 }}>
                                {kinds.map(([k, label]) => (
                                    <FormControlLabel key={k} disabled={!canWrite} data-testid={`svc-task-auto-${k}`} label={label}
                                        control={<Switch size="small" checked={!!tk.auto[k]} onChange={e => put({ auto: { ...tk.auto, [k]: e.target.checked } })} />} />
                                ))}
                            </Box>
                            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'flex-start', mt: 1 }}>
                                {key === 'acronis' && <TaskNumField label="ימים בלי גיבוי (0 — לפי הגדרת Acronis)" value={tk.sources.acronis.stale_days} min={0} max={60} width={280}
                                    disabled={!canWrite} testid="svc-task-src-acronis-days" onSave={n => setSrc('acronis', { stale_days: n })} />}
                                {key === 'domains' && <TaskNumField label="כמה ימים לפני" value={tk.sources.domains.days} min={1} max={120} width={160}
                                    disabled={!canWrite} testid="svc-task-src-domains-days" onSave={n => setSrc('domains', { days: n })} />}
                                {key === 'm365' && <TextField select size="small" label="מאיזו חומרה" value={tk.sources.m365.min_severity} disabled={!canWrite} sx={{ width: 160 }}
                                    onChange={e => setSrc('m365', { min_severity: e.target.value })} inputProps={{ 'data-testid': 'svc-task-src-m365-severity' }}>
                                    <MenuItem value="high">גבוהה</MenuItem><MenuItem value="medium">בינונית</MenuItem><MenuItem value="low">נמוכה</MenuItem>
                                </TextField>}
                                <TaskPersonPick people={people} value={src.assignee} label="מי מקבל (ריק — המנהל התורן)" disabled={!canWrite}
                                    testid={`svc-task-src-${key}-who`} onChange={id => setSrc(key, { assignee: id })} />
                                <TextField select size="small" label="עדיפות" value={src.priority} disabled={!canWrite} sx={{ width: 130 }}
                                    onChange={e => setSrc(key, { priority: e.target.value })} inputProps={{ 'data-testid': `svc-task-src-${key}-priority` }}>
                                    <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem>
                                </TextField>
                            </Box>
                            {note && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.75 }}>{note}</Typography>}
                        </Box>
                    );
                })}
            </Box>
        </Panel>
    );
};

/** «חלקי המודול»: each part a switch; the board's three column names */
const TaskFeaturesPanel: React.FC<TaskPartProps> = ({ tk, put, canWrite }) => {
    const [cols, setCols] = useState<Record<SvcTaskStatus, string> | null>(null);
    const names = cols ?? tk.statuses;
    const dirty = TASK_COLUMNS.some(([k]) => names[k] !== tk.statuses[k]);
    const empty = TASK_COLUMNS.some(([k]) => !names[k].trim());
    return (
        <Panel title="חלקי המודול" testid="svc-task-features">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                חלק כבוי נעלם מדף «משימות» ומהכרטיסים — מה שכבר נשמר בו (תגובות, קבצים, תבניות) נשאר ויחזור כשמדליקים.
            </Typography>
            <Box sx={{ display: 'grid', gap: 0.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                {TASK_FEATURES.map(([k, label]) => (
                    <FormControlLabel key={k} disabled={!canWrite} data-testid={`svc-task-feature-${k}`} label={label}
                        control={<Switch size="small" checked={tk.features[k] !== false} onChange={e => put({ features: { ...tk.features, [k]: e.target.checked } })} />} />
                ))}
            </Box>
            <Typography variant="subtitle2" fontWeight={700} sx={{ mt: 2, mb: 1 }}>השמות של עמודות הלוח</Typography>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                {TASK_COLUMNS.map(([k, label]) => (
                    <TextField key={k} size="small" label={label} value={names[k]} disabled={!canWrite} sx={{ flex: '1 1 180px' }} error={!names[k].trim()}
                        onChange={e => setCols({ ...names, [k]: e.target.value })} inputProps={{ maxLength: 30, 'data-testid': `svc-task-status-${k}` }} />
                ))}
                {canWrite && <Button variant="contained" size="small" disabled={!dirty || empty} data-testid="svc-task-statuses-save" title="שמירת השמות של עמודות הלוח"
                    onClick={async () => {
                        const statuses = Object.fromEntries(TASK_COLUMNS.map(([k]) => [k, names[k].trim()])) as Record<SvcTaskStatus, string>;
                        if (await put({ statuses })) setCols(null);
                    }}>שמירה</Button>}
            </Box>
        </Panel>
    );
};

/** «המייל היומי «המשימות שלך»» (backend task_digest.py) */
const TaskDigestPanel: React.FC<TaskPartProps> = ({ tk, put, canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const dg = tk.digest;
    const setDg = (part: Partial<SvcTaskOptions['digest']>) => put({ digest: { ...dg, ...part } });
    const test = async () => {
        setBusy(true);
        try { await api.svcTaskDigestTest(); enqueueSnackbar('נשלח מייל לדוגמה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'המייל לא נשלח'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Panel title="המייל היומי «המשימות שלך»" testid="svc-task-digest" actions={
            <FormControlLabel disabled={!canWrite} data-testid="svc-task-digest-enabled" label={dg.enabled ? 'פעיל' : 'כבוי'}
                control={<Switch checked={dg.enabled} onChange={e => setDg({ enabled: e.target.checked })} />} />}>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                בבוקר כל אחד מקבל מייל עם המשימות שלו, מהדואר היוצא של המערכת. כל משתמש יכול לכבות אותו לעצמו בדף «משימות» («המייל היומי שלי»).
            </Typography>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 1 }}>
                <TextField select size="small" label="שעה" value={dg.hour} disabled={!canWrite} sx={{ width: 110 }}
                    onChange={e => setDg({ hour: Number(e.target.value) })} inputProps={{ 'data-testid': 'svc-task-digest-hour' }}>
                    {Array.from({ length: 24 }, (_, h) => <MenuItem key={h} value={h}>{`${String(h).padStart(2, '0')}:00`}</MenuItem>)}
                </TextField>
                <ToggleButtonGroup size="small" value={dg.days} disabled={!canWrite} data-testid="svc-task-digest-days" aria-label="ימים"
                    onChange={(_, v: number[]) => { if (v.length) setDg({ days: [...v].sort((a, b) => a - b) }); }}>
                    {TASK_DAYS.map(([short, full], i) => <ToggleButton key={i} value={i} aria-label={full} title={`יום ${full}`} sx={{ px: 1.25 }}>{short}</ToggleButton>)}
                </ToggleButtonGroup>
            </Box>
            <Typography variant="body2" sx={{ mb: 0.5 }}>מה במייל:</Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 2 }}>
                {TASK_DIGEST_PARTS.map(([k, label]) => (
                    <FormControlLabel key={k} disabled={!canWrite} data-testid={`svc-task-digest-${k}`} label={label}
                        control={<Switch size="small" checked={dg[k]} onChange={e => setDg({ [k]: e.target.checked })} />} />
                ))}
                <FormControlLabel disabled={!canWrite} data-testid="svc-task-digest-skip_empty" label="לא לשלוח כשאין מה לספר"
                    control={<Switch size="small" checked={dg.skip_empty} onChange={e => setDg({ skip_empty: e.target.checked })} />} />
            </Box>
            {canWrite && <Box sx={{ mt: 1 }}>
                <Button size="small" variant="outlined" disabled={busy} onClick={test} data-testid="svc-task-digest-test"
                    title="שולח אליך עכשיו את המייל של היום — גם כשהמייל היומי כבוי" startIcon={busy ? <CircularProgress size={14} /> : undefined}>שליחה לדוגמה אליי</Button>
            </Box>}
        </Panel>
    );
};

/** «הסלמה של משימות באיחור» (backend task_digest.escalate) — once per task */
const TaskEscalationPanel: React.FC<TaskPartProps> = ({ tk, put, people, canWrite }) => {
    const [pick, setPick] = useState(false);
    const es = tk.escalation;
    const setEs = (part: Partial<SvcTaskOptions['escalation']>) => put({ escalation: { ...es, ...part } });
    const toUser = es.to !== 'manager' || pick;
    return (
        <Panel title="הסלמה של משימות באיחור" testid="svc-task-escalation" actions={
            <FormControlLabel disabled={!canWrite} data-testid="svc-task-esc-enabled" label={es.enabled ? 'פעילה' : 'כבויה'}
                control={<Switch checked={es.enabled} onChange={e => setEs({ enabled: e.target.checked })} />} />}>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                משימה פתוחה שעבר המועד שלה — אחרי מספר השעות שכאן הפורטל מודיע עליה (בפעמון) למנהל התורן או למי שנבחר. פעם אחת לכל משימה.
            </Typography>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                <TaskNumField label="שעות אחרי המועד" value={es.hours} min={1} max={336} width={170} disabled={!canWrite} testid="svc-task-esc-hours"
                    onSave={n => setEs({ hours: n })} />
                <TextField select size="small" label="למי" value={toUser ? 'user' : 'manager'} disabled={!canWrite} sx={{ width: 170 }}
                    inputProps={{ 'data-testid': 'svc-task-esc-to' }} onChange={e => {
                        if (e.target.value === 'manager') { setPick(false); if (es.to !== 'manager') setEs({ to: 'manager' }); } else setPick(true);
                    }}>
                    <MenuItem value="manager">המנהל התורן</MenuItem><MenuItem value="user">משתמש מסוים</MenuItem>
                </TextField>
                {toUser && <TaskPersonPick people={people} value={es.to === 'manager' ? '' : es.to} label="המשתמש" disabled={!canWrite} testid="svc-task-esc-who"
                    onChange={id => { if (id) setEs({ to: id }); else { setPick(false); setEs({ to: 'manager' }); } }} />}
            </Box>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 2, mt: 1 }}>
                <FormControlLabel disabled={!canWrite} data-testid="svc-task-esc-reassign" label="להעביר אליו את המשימה"
                    title="כבוי — רק מודיעים לו; המשימה נשארת אצל מי שהיא אצלו"
                    control={<Switch size="small" checked={es.reassign} onChange={e => setEs({ reassign: e.target.checked })} />} />
                <FormControlLabel disabled={!canWrite} data-testid="svc-task-esc-email" label="גם במייל"
                    control={<Switch size="small" checked={es.email} onChange={e => setEs({ email: e.target.checked })} />} />
            </Box>
        </Panel>
    );
};

/** «מייל למי שקיבל משימה» (owner 2026-12-04; backend task_mail.py) — off by default */
const TaskMailPanel: React.FC<TaskPartProps> = ({ tk, put, canWrite }) => {
    const ml = tk.mail || { enabled: false, recurring: false };
    const setMl = (part: Partial<NonNullable<SvcTaskOptions['mail']>>) => put({ mail: { ...ml, ...part } });
    return (
        <Panel title="מייל למי שקיבל משימה" testid="svc-task-mail" actions={
            <FormControlLabel disabled={!canWrite} data-testid="svc-task-mail-enabled" label={ml.enabled ? 'פעיל' : 'כבוי'}
                control={<Switch checked={ml.enabled} onChange={e => setMl({ enabled: e.target.checked })} />} />}>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                כשמישהו מוסר משימה לעובד — משימה חדשה, שינוי «למי», «עוד אחראים» או תת-משימה — העובד מקבל מייל עם המשימה, הקריאה / הלקוח, המועד וקישור.
                לא נשלח למי שמסר את המשימה לעצמו. דרך שרת הדואר היוצא של המערכת.
            </Typography>
            <FormControlLabel disabled={!canWrite || !ml.enabled} data-testid="svc-task-mail-recurring" label="גם משימות שנוצרות ממשימה חוזרת"
                control={<Switch size="small" checked={ml.recurring} onChange={e => setMl({ recurring: e.target.checked })} />} />
        </Panel>
    );
};

/** «תזכורת בתאריך ובשעה» (owner 2026-11-28, 3rd round; backend task_reminders.py): who gets the pop-up of a task / ticket with nobody,
 *  how many days an unconfirmed one keeps popping up. The switch itself is in «חלקי המודול». */
const TaskRemindersPanel: React.FC<TaskPartProps> = ({ tk, put, canWrite }) => {
    const rm = tk.reminders || { nobody: 'all', days: 3 };
    const on = tk.features.reminders !== false;
    const setRm = (part: Partial<NonNullable<SvcTaskOptions['reminders']>>) => put({ reminders: { ...rm, ...part } });
    return (
        <Panel title="תזכורת בתאריך ובשעה" testid="svc-task-reminders">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                במשימה (ובקריאה שעוברת ל«ממתינה») קובעים תאריך ושעה מדויקים. כשהזמן מגיע קופץ חלון בכל הלשוניות הפתוחות של הפורטל — אצל מי שהמשימה או הקריאה אצלו —
                והוא נסגר רק ב«אישור». {on ? '' : 'החלק כבוי עכשיו ב«חלקי המודול».'}
            </Typography>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                <TextField select size="small" label="כשאין אחראי — למי החלון" value={rm.nobody} disabled={!canWrite || !on} sx={{ width: 300 }}
                    onChange={e => setRm({ nobody: e.target.value as 'all' | 'manager' })} inputProps={{ 'data-testid': 'svc-task-rem-nobody' }}>
                    <MenuItem value="all">לכל מי שעובד על קריאות</MenuItem>
                    <MenuItem value="manager">למנהל התורן (בלי מנהל תורן — לכולם)</MenuItem>
                </TextField>
                <TaskNumField label="כמה ימים החלון חוזר עד «אישור»" value={rm.days} min={1} max={30} width={250} disabled={!canWrite || !on}
                    testid="svc-task-rem-days" onSave={n => setRm({ days: n })} />
            </Box>
        </Panel>
    );
};

/** «משימות» (owner 2026-11-28, 2nd round: «всё должно быть полностью настраиваемо»; backend settings.normalize_tasks): the automatic
 *  tasks of tickets and of the other modules, the module's parts, the daily e-mail, escalation, templates. `options` is replaced
 *  whole on save — every change sends the whole `tasks` with its part changed. */
export const SvcTasksPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { s, save } = useSvcSettings();
    const [people, setPeople] = useState<TaskPerson[] | null>(null);
    useEffect(() => {
        let alive = true;
        api.svcTaskPeople().then(p => { if (alive) setPeople(p); }).catch(() => { if (alive) setPeople([]); });
        return () => { alive = false; };
    }, []);
    if (!s) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const tk = s.options.tasks;
    if (!tk) return <Alert severity="warning">הגדרות המשימות לא נטענו — רעננו את הדף.</Alert>;
    const put: TaskPut = part => save({ options: { ...s.options, tasks: { ...tk, ...part } } });
    const part = { tk, put, people, canWrite };
    return (
        <Box data-testid="svc-tasks-settings">
            <Panel title="משימות אוטומטיות מקריאות">
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    מה הפורטל הופך למשימה לבד, כדי ששום דבר לא יישכח. כל משימה כזו נוצרת פעם אחת, ונסגרת לבד («נסגרה אוטומטית») כשהסיבה כבר לא קיימת —
                    וגם אז נשארת בארכיון. משימה של קריאה שייכת למי שהקריאה אצלו עכשיו; בלי מטפל — למנהל התורן. כיבוי סוגר את המשימות הפתוחות מהסוג הזה.
                </Typography>
                <Box sx={{ display: 'grid', gap: 0.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    {TASK_AUTO.map(([k, label, hint]) => (
                        <FormControlLabel key={k} disabled={!canWrite} sx={{ alignItems: 'flex-start', m: 0 }} data-testid={`svc-task-auto-${k}`}
                            control={<Switch size="small" checked={tk.auto[k] !== false} onChange={e => put({ auto: { ...tk.auto, [k]: e.target.checked } })} />}
                            label={<Box sx={{ pt: 0.5 }}><Typography sx={{ fontSize: 14 }}>{label}</Typography><Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{hint}</Typography></Box>} />
                    ))}
                </Box>
            </Panel>
            <TaskSourcesPanel {...part} />
            <TaskFeaturesPanel {...part} />
            <TaskRemindersPanel {...part} />
            <TaskDigestPanel {...part} />
            <TaskEscalationPanel {...part} />
            <TaskMailPanel {...part} />
            <TaskTemplatesPanel key={String(tk.features.templates)} canWrite={canWrite} />
        </Box>
    );
};

/** «עדכון ללקוח» (by hand, e-mail) and the satisfaction survey (a link for a closed ticket) */
const SvcNoticeOptions: React.FC<{ canWrite: boolean; s: SvcSettings; save: (d: SvcSettingsIn) => Promise<boolean> }> = ({ canWrite, s, save }) => {
    const nt = s.options.notify, sv = s.options.survey;
    const [url, setUrl] = useState(sv.public_url);
    const [days, setDays] = useState(String(sv.days));
    return (
        <Panel title="עדכון ללקוח וסקר שביעות רצון" testid="svc-options-notify">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                «עדכון ללקוח» — בדף הקריאה, מי שהקריאה אצלו (או המנהל התורן) פותח טקסט מוכן, עורך ושולח מייל לאיש הקשר — רק לכתובת שלו ב«עובדים»,
                מהדואר היוצא של המערכת. שום דבר לא נשלח לבד. לקריאה סגורה אפשר לצרף קישור לסקר: דירוג 1–5 והערה, פעם אחת, בדף ציבורי בלי כניסה.
            </Typography>
            <FormControlLabel disabled={!canWrite} title="מציג בדף הקריאה את «עדכון ללקוח…» — מייל ידני לאיש הקשר" control={<Switch checked={nt.enabled} onChange={e => save({ options: { ...s.options, notify: { enabled: e.target.checked }, survey: e.target.checked ? sv : { ...sv, enabled: false } } })} />}
                label="עדכון ללקוח" data-testid="svc-notify-enabled" />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap', mt: 1 }}>
                <FormControlLabel disabled={!canWrite || !nt.enabled || !sv.public_url} title="מאפשר לצרף לעדכון של קריאה סגורה קישור לסקר (צריך «עדכון ללקוח» וכתובת ציבורית)" control={<Switch checked={sv.enabled} onChange={e => save({ options: { ...s.options, survey: { ...sv, enabled: e.target.checked } } })} />}
                    label="סקר שביעות רצון" />
                <TextField size="small" label="הכתובת הציבורית (https)" placeholder="https://portal.example.co.il" value={url} disabled={!canWrite} sx={{ minWidth: 280, flex: 1 }}
                    onChange={e => setUrl(e.target.value)} inputProps={{ dir: 'ltr' }} />
                <TextField size="small" type="number" label="תוקף (ימים)" value={days} disabled={!canWrite} sx={{ width: 120 }} onChange={e => setDays(e.target.value)} />
                {canWrite && <Button size="small" variant="outlined" disabled={url === sv.public_url && days === String(sv.days)}
                    onClick={() => save({ options: { ...s.options, survey: { ...sv, public_url: url.trim(), days: Number(days) } } })}>שמירה</Button>}
            </Box>
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                הכתובת שהלקוחות פותחים: הקישור הוא «הכתובת/survey/…». אם הפורטל מאחורי Cloudflare Access — צריך לפתוח בלי כניסה את /survey/ ואת /api/public/survey/ (Bypass) בהגדרות הגישה מרחוק וב-Cloudflare.
            </Typography>
        </Panel>
    );
};
