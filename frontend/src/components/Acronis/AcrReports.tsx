/**
 * «דוחות» — custom backup reports over the synced copy (backend services/acronis/reports.py).
 * Level (device / archive / customer), customers, workload types, filters, columns, grouping and sort;
 * preview with totals, export to Excel (RTL, colored by status) / CSV, built-in presets and saved templates.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider,
    FormControlLabel, IconButton, MenuItem, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, ToggleButton,
    ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { Delete as DeleteIcon, Description as XlsIcon, PlayArrow as RunIcon, Save as SaveIcon, Schedule as ScheduleIcon, Send as SendIcon, TableChart as CsvIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { AcrCustomerRow, AcrReport, AcrReportColumn, AcrReportConfig, AcrSchedule } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { bytes, dt } from './acrUtil';

type Catalog = Awaited<ReturnType<typeof api.acrReportCatalog>>;
type Template = Awaited<ReturnType<typeof api.acrTemplates>>[number];

const LEVELS: [AcrReportConfig['level'], string, string][] = [
    ['device', 'לפי מכשיר', 'שורה לכל מכשיר מוגן: מצב, תוכניות, גיבוי אחרון/מוצלח/הבא, נפח ונקודות שחזור'],
    ['archive', 'לפי ארכיון', 'שורה לכל שרשרת גיבוי: תוכנית, יעד וכספת, נפח, נקודות, גיבוי ראשון ואחרון'],
    ['customer', 'לפי לקוח', 'שורה לכל לקוח: מכשירים לפי מצב, ללא גיבוי, נפח, שימוש בענן, התראות'],
    ['usage', 'שימוש ומכסות', 'שורה לכל שירות של כל לקוח/יחידה החודש: שימוש, מכסה ואחוז — לחיוב ולמעקב רישוי'],
];
const PRESETS: { name: string; config: Partial<AcrReportConfig> }[] = [
    { name: 'מכשירים בלי גיבוי מוצלח 2+ ימים', config: { level: 'device', filters: { no_success_days: 2, has_plan: 'yes' }, columns: ['customer', 'device', 'status', 'plans', 'last_backup', 'last_success', 'days_since_success', 'online', 'storage_types'], group_by: 'customer', sort: { by: 'days_since_success', dir: 'desc' } } },
    { name: 'מצב גיבויים מלא לפי לקוח', config: { level: 'device', filters: {}, columns: ['customer', 'unit', 'device', 'type', 'os', 'status', 'plans', 'last_success', 'next_backup', 'archives', 'backups', 'storage_size', 'original_size', 'storage_types'], group_by: 'customer', sort: { by: 'device', dir: 'asc' } } },
    { name: 'נפח גיבוי לפי לקוח', config: { level: 'customer', filters: { no_success_days: 2 }, columns: ['customer', 'devices', 'ok', 'warning', 'error', 'critical', 'stale', 'storage_size', 'cloud_usage', 'archives', 'backups', 'last_backup'], group_by: 'none', sort: { by: 'storage_size', dir: 'desc' } } },
    { name: 'כל הארכיונים לפי נפח', config: { level: 'archive', filters: {}, columns: ['customer', 'device', 'plan', 'storage_type', 'vault', 'size', 'original_size', 'ratio', 'backups', 'first_backup', 'last_backup', 'days_since_backup'], group_by: 'none', sort: { by: 'size', dir: 'desc' } } },
    { name: 'שימוש ומכסות החודש', config: { level: 'usage', filters: {}, columns: ['customer', 'tenant', 'service', 'value', 'unit', 'quota', 'pct'], group_by: 'customer', sort: { by: 'customer', dir: 'asc' } } },
    { name: 'מכשירים ללא תוכנית הגנה', config: { level: 'device', filters: { has_plan: 'no' }, columns: ['customer', 'unit', 'device', 'type', 'os', 'ip', 'online', 'agent_version'], group_by: 'customer', sort: { by: 'customer', dir: 'asc' } } },
];

const empty = (cat?: Catalog): AcrReportConfig => ({
    level: 'device', customers: [], device_types: ['machine', 'vm'], filters: {}, columns: cat?.defaults.device || [], group_by: 'customer', sort: { by: 'customer', dir: 'asc' },
});

const DAYS = ['שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת', 'ראשון'];   // Python weekday 0 = Monday

const ScheduleDialog: React.FC<{ open: boolean; tpl: Template; title: string; onClose: () => void; onSaved: () => void }> = ({ open, tpl, title, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const init: AcrSchedule = { enabled: true, frequency: 'weekly', weekday: 6, monthday: 1, hour: 7, recipients: '', format: 'xlsx', title, ...(tpl.schedule || {}) };
    const [s, setS] = useState<AcrSchedule>(init);
    const [busy, setBusy] = useState(false);
    const set = (patch: Partial<AcrSchedule>) => setS({ ...s, ...patch });
    const save = async () => {
        setBusy(true);
        try { await api.acrTemplateSchedule(tpl.id, s); enqueueSnackbar('התזמון נשמר', { variant: 'success' }); onSaved(); onClose(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const sendNow = async () => {
        setBusy(true);
        try { const r = await api.acrTemplateSend(tpl.id, s.recipients); enqueueSnackbar(`הדוח נשלח אל ${r.to.join(', ')}`, { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); }
    };
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth key={tpl.id}>
            <DialogTitle>שליחה מתוזמנת — {tpl.name}</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 2, gridTemplateColumns: '1fr 1fr', pt: '12px !important' }}>
                <FormControlLabel sx={{ gridColumn: '1 / -1' }} label={s.enabled ? 'פעיל' : 'כבוי'} control={<Switch checked={s.enabled} onChange={e => set({ enabled: e.target.checked })} />} />
                <TextField select size="small" label="תדירות" value={s.frequency} onChange={e => set({ frequency: e.target.value as AcrSchedule['frequency'] })}>
                    <MenuItem value="daily">כל יום</MenuItem><MenuItem value="weekly">כל שבוע</MenuItem><MenuItem value="monthly">כל חודש</MenuItem>
                </TextField>
                {s.frequency === 'weekly' && (
                    <TextField select size="small" label="יום" value={s.weekday} onChange={e => set({ weekday: Number(e.target.value) })}>
                        {[6, 0, 1, 2, 3, 4, 5].map(d => <MenuItem key={d} value={d}>{DAYS[d]}</MenuItem>)}
                    </TextField>
                )}
                {s.frequency === 'monthly' && (
                    <TextField select size="small" label="יום בחודש" value={s.monthday} onChange={e => set({ monthday: Number(e.target.value) })}>
                        {Array.from({ length: 28 }, (_, i) => i + 1).map(d => <MenuItem key={d} value={d}>{d}</MenuItem>)}
                    </TextField>
                )}
                {s.frequency === 'daily' && <Box />}
                <TextField select size="small" label="שעה" value={s.hour} onChange={e => set({ hour: Number(e.target.value) })}>
                    {Array.from({ length: 24 }, (_, i) => i).map(h => <MenuItem key={h} value={h}>{`${h}:00`}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="קובץ" value={s.format} onChange={e => set({ format: e.target.value as AcrSchedule['format'] })}>
                    <MenuItem value="xlsx">Excel</MenuItem><MenuItem value="csv">CSV</MenuItem>
                </TextField>
                <TextField sx={{ gridColumn: '1 / -1' }} size="small" label="נמענים" value={s.recipients} onChange={e => set({ recipients: e.target.value })}
                    inputProps={{ dir: 'ltr' }} helperText="כמה כתובות מופרדות בפסיק. נשלח דרך שרת הדואר של המערכת (ניהול ← דואר יוצא)" />
                <TextField sx={{ gridColumn: '1 / -1' }} size="small" label="כותרת הדוח והמייל" value={s.title || ''} onChange={e => set({ title: e.target.value })} />
            </DialogContent>
            <DialogActions>
                <Button startIcon={<SendIcon />} onClick={sendNow} disabled={busy}>שליחה עכשיו</Button>
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={busy}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

const cell = (v: unknown, c: AcrReportColumn) => {
    if (v === null || v === undefined || v === '') return '—';
    switch (c.kind) {
        case 'bytes': return bytes(v as number);
        case 'dt': return dt(v as string);
        case 'bool': return v ? 'כן' : 'לא';
        case 'pct': return `${v}%`;
        case 'num': return typeof v === 'number' ? v.toLocaleString() : String(v);
        default: return String(v);
    }
};

export const AcrReportsTab: React.FC<{ canSave: boolean }> = ({ canSave }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [cat, setCat] = useState<Catalog | null>(null);
    const [customers, setCustomers] = useState<AcrCustomerRow[]>([]);
    const [templates, setTemplates] = useState<Template[]>([]);
    const [tpl, setTpl] = useState<Template | null>(null);
    const [cfg, setCfg] = useState<AcrReportConfig>(empty());
    const [title, setTitle] = useState('דוח גיבויים — Acronis');
    const [rep, setRep] = useState<AcrReport | null>(null);
    const [busy, setBusy] = useState('');
    const [schedOpen, setSchedOpen] = useState(false);

    useEffect(() => {
        api.acrReportCatalog().then(c => { setCat(c); setCfg(empty(c)); }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
        api.acrCustomers().then(r => setCustomers(r.filter(x => x.kind === 'customer'))).catch(() => undefined);
        api.acrTemplates().then(setTemplates).catch(() => undefined);
    }, [enqueueSnackbar]);
    const cols = useMemo(() => cat?.columns[cfg.level] || [], [cat, cfg.level]);
    if (!cat) return <Box textAlign="center" py={6}><CircularProgress /></Box>;

    const set = (patch: Partial<AcrReportConfig>) => setCfg(c => ({ ...c, ...patch }));
    const setF = (patch: Partial<AcrReportConfig['filters']>) => setCfg(c => ({ ...c, filters: { ...c.filters, ...patch } }));
    const setLevel = (level: AcrReportConfig['level']) => setCfg(c => ({ ...c, level, columns: cat.defaults[level], sort: { by: 'customer', dir: 'asc' }, group_by: level === 'customer' ? 'none' : c.group_by }));
    const apply = (c: Partial<AcrReportConfig>, name?: string) => { setCfg({ ...empty(cat), ...c, filters: { ...(c.filters || {}) } } as AcrReportConfig); if (name) setTitle(name); setRep(null); };
    const run = async () => {
        setBusy('run');
        try { setRep(await api.acrReportRun(cfg)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפקת הדוח נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const exp = async (fmt: 'xlsx' | 'csv') => {
        setBusy(fmt);
        try { await api.acrReportExport(cfg, fmt, title); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const save = async (asNew: boolean) => {
        const name = asNew || !tpl ? window.prompt('שם התבנית', title) : tpl.name;
        if (!name) return;
        try {
            await api.acrTemplateSave(name, cfg, asNew ? undefined : tpl?.id);
            const list = await api.acrTemplates();
            setTemplates(list);
            setTpl(list.find(t => t.name === name) || null);
            enqueueSnackbar('התבנית נשמרה', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const statuses = Object.entries(cat.statuses);
    const groupRows = rep && rep.group_by === 'customer' && rep.level !== 'customer';
    let lastGroup: unknown = null;

    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '400px 1fr' }, alignItems: 'start' }}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, position: { lg: 'sticky' }, top: 80, maxHeight: { lg: 'calc(100vh - 100px)' }, overflow: 'auto' }}>
                <Typography variant="subtitle2" gutterBottom>דוחות מוכנים</Typography>
                <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', mb: 1.5 }}>
                    {PRESETS.map(p => <Chip key={p.name} size="small" label={p.name} onClick={() => { setTpl(null); apply(p.config, p.name); }} clickable />)}
                </Box>
                <Box sx={{ display: 'flex', gap: 1, mb: 2 }}>
                    <Autocomplete size="small" sx={{ flex: 1 }} options={templates} value={tpl} getOptionLabel={t => t.name}
                        onChange={(_, t) => { setTpl(t); if (t) apply(t.config, t.name); }} renderInput={p => <TextField {...p} label="תבניות שמורות" />} />
                    {tpl && canSave && <Tooltip title="מחיקת התבנית"><IconButton onClick={async () => { if (window.confirm(`למחוק את «${tpl.name}»?`)) { await api.acrTemplateDelete(tpl.id); setTemplates(await api.acrTemplates()); setTpl(null); } }}><DeleteIcon /></IconButton></Tooltip>}
                </Box>
                <Divider sx={{ mb: 2 }} />
                <Typography variant="subtitle2" gutterBottom>רמת הדוח</Typography>
                <ToggleButtonGroup exclusive fullWidth size="small" value={cfg.level} onChange={(_, v) => v && setLevel(v)} sx={{ mb: 0.5, '& .MuiToggleButton-root': { px: 0.5, fontSize: 12.5 } }}>
                    {LEVELS.map(([v, l]) => <ToggleButton key={v} value={v}>{l}</ToggleButton>)}
                </ToggleButtonGroup>
                <Typography variant="caption" color="text.secondary">{LEVELS.find(l => l[0] === cfg.level)?.[2]}</Typography>

                <Autocomplete multiple size="small" sx={{ mt: 2 }} options={customers} getOptionLabel={o => o.name} value={customers.filter(c => cfg.customers.includes(c.uuid))}
                    onChange={(_, v) => set({ customers: v.map(x => x.uuid) })} renderInput={p => <TextField {...p} label="לקוחות" placeholder={cfg.customers.length ? '' : 'כל הלקוחות'} />} />
                {cfg.level !== 'archive' && cfg.level !== 'usage' && (
                    <Box sx={{ mt: 1 }}>
                        {([['machine', 'מחשבים/שרתים'], ['vm', 'מכונות וירטואליות'], ['mssql', 'SQL'], ['other', 'אחר']] as const).map(([k, l]) => (
                            <FormControlLabel key={k} label={l} control={<Checkbox size="small" checked={cfg.device_types.includes(k)}
                                onChange={e => set({ device_types: e.target.checked ? [...cfg.device_types, k] : cfg.device_types.filter(x => x !== k) })} />} />
                        ))}
                    </Box>
                )}
                <Typography variant="subtitle2" sx={{ mt: 1.5 }} gutterBottom>סינון</Typography>
                {cfg.level === 'usage' ? (
                    <TextField fullWidth size="small" label="חיפוש (לקוח / שירות)" value={cfg.filters.q || ''} onChange={e => setF({ q: e.target.value })} />
                ) : (
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                    {cfg.level !== 'archive' && (
                        <Autocomplete multiple size="small" sx={{ gridColumn: '1 / -1' }} options={statuses.map(s => s[0])} getOptionLabel={k => cat.statuses[k] || k}
                            value={cfg.filters.status || []} onChange={(_, v) => setF({ status: v })} renderInput={p => <TextField {...p} label="מצב הגנה" placeholder="כל המצבים" />} />
                    )}
                    <TextField size="small" type="number" label={cfg.level === 'customer' ? 'סף «ללא גיבוי» (ימים)' : 'ללא גיבוי מוצלח (ימים)'} value={cfg.filters.no_success_days ?? ''}
                        onChange={e => setF({ no_success_days: e.target.value === '' ? null : Number(e.target.value) })} inputProps={{ min: 0 }} />
                    {cfg.level !== 'archive' && (
                        <TextField select size="small" label="חיבור" value={cfg.filters.online || 'any'} onChange={e => setF({ online: e.target.value })}>
                            <MenuItem value="any">הכול</MenuItem><MenuItem value="online">מחוברים</MenuItem><MenuItem value="offline">מנותקים</MenuItem>
                        </TextField>
                    )}
                    <TextField size="small" label="שם תוכנית מכיל" value={cfg.filters.plan || ''} onChange={e => setF({ plan: e.target.value })} />
                    {cfg.level === 'device' && <TextField size="small" label="מערכת הפעלה מכילה" value={cfg.filters.os || ''} onChange={e => setF({ os: e.target.value })} />}
                    {cfg.level !== 'archive' && (
                        <TextField select size="small" label="תוכנית הגנה" value={cfg.filters.has_plan || 'any'} onChange={e => setF({ has_plan: e.target.value })}>
                            <MenuItem value="any">הכול</MenuItem><MenuItem value="yes">עם תוכנית</MenuItem><MenuItem value="no">ללא תוכנית</MenuItem>
                        </TextField>
                    )}
                    <Autocomplete multiple size="small" sx={{ gridColumn: '1 / -1' }} options={Object.keys(cat.storage_types)} getOptionLabel={k => cat.storage_types[k] || k}
                        value={cfg.filters.storage_types || []} onChange={(_, v) => setF({ storage_types: v })} renderInput={p => <TextField {...p} label="יעד גיבוי" placeholder="כל היעדים" />} />
                    {cfg.level !== 'device' && <>
                        <TextField size="small" type="number" label="נפח מינ׳ (GB)" value={cfg.filters.min_size_gb ?? ''} onChange={e => setF({ min_size_gb: e.target.value === '' ? null : Number(e.target.value) })} />
                        <TextField size="small" type="number" label="נפח מקס׳ (GB)" value={cfg.filters.max_size_gb ?? ''} onChange={e => setF({ max_size_gb: e.target.value === '' ? null : Number(e.target.value) })} />
                        <TextField select size="small" label="הצפנה" value={cfg.filters.encrypted || 'any'} onChange={e => setF({ encrypted: e.target.value })}>
                            <MenuItem value="any">הכול</MenuItem><MenuItem value="yes">מוצפן</MenuItem><MenuItem value="no">לא מוצפן</MenuItem>
                        </TextField>
                    </>}
                    <TextField size="small" label="חיפוש חופשי" value={cfg.filters.q || ''} onChange={e => setF({ q: e.target.value })} />
                </Box>
                )}
                <Typography variant="subtitle2" sx={{ mt: 2 }} gutterBottom>עמודות ({cfg.columns.length})</Typography>
                <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                    {cols.map(c => {
                        const on = cfg.columns.includes(c.key);
                        return <Chip key={c.key} size="small" label={c.label} color={on ? 'primary' : 'default'} variant={on ? 'filled' : 'outlined'}
                            onClick={() => set({ columns: on ? cfg.columns.filter(x => x !== c.key) : [...cfg.columns, c.key] })} />;
                    })}
                </Box>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr', mt: 2 }}>
                    <TextField select size="small" label="מיון לפי" value={cfg.sort.by} onChange={e => set({ sort: { ...cfg.sort, by: e.target.value } })}>
                        {cols.map(c => <MenuItem key={c.key} value={c.key}>{c.label}</MenuItem>)}
                    </TextField>
                    <TextField select size="small" label="סדר" value={cfg.sort.dir} onChange={e => set({ sort: { ...cfg.sort, dir: e.target.value as 'asc' | 'desc' } })}>
                        <MenuItem value="asc">עולה</MenuItem><MenuItem value="desc">יורד</MenuItem>
                    </TextField>
                    {cfg.level !== 'customer' && (
                        <FormControlLabel sx={{ gridColumn: '1 / -1' }} label="קיבוץ לפי לקוח" control={<Checkbox size="small" checked={cfg.group_by === 'customer'} onChange={e => set({ group_by: e.target.checked ? 'customer' : 'none' })} />} />
                    )}
                </Box>
                <Divider sx={{ my: 2 }} />
                <TextField fullWidth size="small" label="כותרת הדוח" value={title} onChange={e => setTitle(e.target.value)} sx={{ mb: 1.5 }} />
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <Button variant="contained" startIcon={busy === 'run' ? <CircularProgress size={14} color="inherit" /> : <RunIcon />} onClick={run} disabled={!!busy || !cfg.columns.length} data-testid="acr-run">הפקה</Button>
                    <Button variant="outlined" startIcon={busy === 'xlsx' ? <CircularProgress size={14} /> : <XlsIcon />} onClick={() => exp('xlsx')} disabled={!!busy}>Excel</Button>
                    <Button variant="outlined" startIcon={busy === 'csv' ? <CircularProgress size={14} /> : <CsvIcon />} onClick={() => exp('csv')} disabled={!!busy}>CSV</Button>
                    {canSave && <Button startIcon={<SaveIcon />} onClick={() => save(!tpl)}>{tpl ? 'עדכון תבנית' : 'שמירה כתבנית'}</Button>}
                    {canSave && tpl && <Button onClick={() => save(true)}>שמירה בשם…</Button>}
                    {canSave && tpl && <Button startIcon={<ScheduleIcon />} onClick={() => setSchedOpen(true)}>תזמון שליחה</Button>}
                </Box>
                {tpl?.schedule?.enabled && (
                    <Alert severity="info" icon={<ScheduleIcon />} sx={{ mt: 1.5 }}>
                        נשלח {({ daily: 'כל יום', weekly: `כל יום ${DAYS[tpl.schedule.weekday]}`, monthly: `ב-${tpl.schedule.monthday} בכל חודש` } as Record<string, string>)[tpl.schedule.frequency]} ב-{tpl.schedule.hour}:00
                        אל {tpl.schedule.recipients}. הבא: {dt(tpl.next_run)}
                        {tpl.schedule.last_sent_at && <> · אחרון: {dt(tpl.schedule.last_sent_at)} ({tpl.schedule.last_status === 'ok' ? 'נשלח' : `שגיאה: ${tpl.schedule.last_error}`})</>}
                    </Alert>
                )}
                {tpl && <ScheduleDialog open={schedOpen} tpl={tpl} title={title} onClose={() => setSchedOpen(false)}
                    onSaved={async () => { const list = await api.acrTemplates(); setTemplates(list); setTpl(list.find(t => t.id === tpl.id) || null); }} />}
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, minHeight: 400, overflow: 'hidden' }}>
                {!rep ? (
                    <Box sx={{ textAlign: 'center', py: 10, color: 'text.secondary' }}>
                        <Typography variant="h6">בחרו דוח מוכן או הגדירו דוח, ולחצו «הפקה»</Typography>
                        <Typography variant="body2">הדוחות נבנים מהנתונים שסונכרנו מ-Acronis (קריאה בלבד) — בלי לפנות ל-Acronis.</Typography>
                    </Box>
                ) : (
                    <Box>
                        <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                            <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>
                            <Typography variant="body2" color="text.secondary">{rep.count} שורות · הופק {dt(rep.generated_at)}</Typography>
                        </Box>
                        {rep.count === 0 ? <Alert severity="info">אין שורות שמתאימות לסינון.</Alert> : (
                            <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 260px)' }} data-testid="acr-report">
                                <Table size="small" stickyHeader>
                                    <TableHead><TableRow>{rep.columns.map(c => <TableCell key={c.key} sx={{ fontWeight: 700, whiteSpace: 'nowrap', bgcolor: '#1f4e79', color: '#fff' }}>{c.label}</TableCell>)}</TableRow></TableHead>
                                    <TableBody>
                                        {rep.rows.slice(0, 3000).map((r, i) => {
                                            const group = groupRows && r.customer !== lastGroup ? r.customer : null;
                                            if (groupRows) lastGroup = r.customer;
                                            const st = r._status as string | undefined;
                                            return (
                                                <React.Fragment key={i}>
                                                    {group !== null && group !== undefined && (
                                                        <TableRow><TableCell colSpan={rep.columns.length} sx={{ bgcolor: '#ddebf7', fontWeight: 700 }}>{String(group)}</TableCell></TableRow>
                                                    )}
                                                    <TableRow hover sx={{ bgcolor: st === 'critical' || st === 'error' ? 'rgba(248,203,173,.45)' : st === 'warning' ? 'rgba(255,230,153,.4)' : undefined }}>
                                                        {rep.columns.map(c => <TableCell key={c.key} sx={{ whiteSpace: c.kind === 'text' ? 'normal' : 'nowrap' }}>{cell(r[c.key], c)}</TableCell>)}
                                                    </TableRow>
                                                </React.Fragment>
                                            );
                                        })}
                                        {Object.keys(rep.totals).length > 0 && (
                                            <TableRow>{rep.columns.map((c, i) => <TableCell key={c.key} sx={{ fontWeight: 700, borderTop: 2 }}>{i === 0 ? 'סה"כ' : c.key in rep.totals ? cell(rep.totals[c.key], c) : ''}</TableCell>)}</TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                                {rep.count > 3000 && <Alert severity="info" sx={{ mt: 1 }}>מוצגות 3000 שורות ראשונות — הייצוא כולל את כולן.</Alert>}
                            </Box>
                        )}
                    </Box>
                )}
            </Paper>
        </Box>
    );
};
