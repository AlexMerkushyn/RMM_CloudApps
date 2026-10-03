/**
 * «דוחות» — Acronis reports over the synced copy (backend services/acronis/reports.py).
 * Gallery of ready reports by topic + the user's saved reports → an editor in numbered steps (what / whom / filters /
 * columns / layout) with an explanation next to every choice → the result: summary cards, sortable and searchable
 * table, totals, Excel / CSV / print, save as a template, e-mail schedule.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Autocomplete, Box, Button, Card, CardActionArea, CardContent, Checkbox, Chip,
    CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, IconButton, InputAdornment, Menu,
    MenuItem, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TableSortLabel, TextField, ToggleButton, ToggleButtonGroup,
    Tooltip, Typography,
} from '@mui/material';
import {
    ArrowBack as BackIcon, ArrowDownward as DownIcon, ArrowUpward as UpIcon, ContentCopy as CopyIcon, Delete as DeleteIcon,
    Description as XlsIcon, ExpandMore, HelpOutline as HelpIcon, MoreVert as MoreIcon, PlayArrow as RunIcon, Print as PrintIcon,
    Save as SaveIcon, Schedule as ScheduleIcon, Search as SearchIcon, Send as SendIcon, TableChart as CsvIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { AcrCustomerRow, AcrReport, AcrReportColumn, AcrReportConfig, AcrSchedule } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { bytes, dt } from './acrUtil';
import { CATEGORIES, PRESETS, type Preset } from './reportPresets';

type Catalog = Awaited<ReturnType<typeof api.acrReportCatalog>>;
type Template = Awaited<ReturnType<typeof api.acrTemplates>>[number];
type Level = AcrReportConfig['level'];

const LEVELS: { key: Level; label: string; hint: string }[] = [
    { key: 'device', label: 'מכשירים', hint: 'שורה לכל מכשיר מוגן: מצב, תוכניות, גיבוי אחרון / מוצלח / הבא, נפח ונקודות שחזור' },
    { key: 'customer', label: 'לקוחות', hint: 'שורה לכל לקוח: מכשירים לפי מצב, ללא גיבוי, נפח, שימוש בענן והתראות' },
    { key: 'plan', label: 'תוכניות הגנה', hint: 'שורה לכל תוכנית אצל כל לקוח: מכשירים, מצב, נפח וגיבוי אחרון' },
    { key: 'archive', label: 'ארכיונים', hint: 'שורה לכל שרשרת גיבוי: יעד, כספת, נפח, יחס דחיסה ונקודות שחזור' },
    { key: 'usage', label: 'שימוש ומכסות', hint: 'שורה לכל שירות של כל לקוח החודש: שימוש, מכסה ואחוז' },
    { key: 'alert', label: 'התראות', hint: 'שורה לכל התראה של Acronis בתקופה שבוחרים' },
];
const DAYS = ['שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת', 'ראשון'];   // Python weekday 0 = Monday
const SEVERITIES: [string, string][] = [['critical', 'קריטי'], ['error', 'שגיאה'], ['warning', 'אזהרה'], ['information', 'מידע']];
const LEVEL_NOTE: Partial<Record<Level, string>> = {
    customer: 'בדוח לפי לקוח הסף «ללא גיבוי» לא מסנן — הוא סופר כמה מכשירים עברו אותו.',
    plan: 'בדוח לפי תוכנית הסף «ללא גיבוי» לא מסנן — הוא סופר כמה מכשירים עברו אותו.',
};

const base = (cat?: Catalog, level: Level = 'device'): AcrReportConfig => ({
    level, customers: [], device_types: ['machine', 'vm'], filters: {}, columns: cat?.defaults[level] || [], group_by: 'none', sort: { by: 'customer', dir: 'asc' },
});
const fromPartial = (cat: Catalog, c: Partial<AcrReportConfig>): AcrReportConfig => {
    const level = c.level || 'device';
    return { ...base(cat, level), ...c, filters: { ...(c.filters || {}) }, columns: c.columns || cat.defaults[level] };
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

const Help: React.FC<{ text: string }> = ({ text }) => (
    <Tooltip title={text}><HelpIcon sx={{ fontSize: 16, color: 'text.secondary', verticalAlign: 'middle', mx: 0.5 }} /></Tooltip>
);

/* ---------------- schedule dialog ---------------- */

const ScheduleDialog: React.FC<{ open: boolean; tpl: Template; title: string; onClose: () => void; onSaved: () => void }> = ({ open, tpl, title, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<AcrSchedule>({ enabled: true, frequency: 'weekly', weekday: 6, monthday: 1, hour: 7, recipients: '', format: 'xlsx', title, ...(tpl.schedule || {}) });
    const [busy, setBusy] = useState(false);
    const set = (patch: Partial<AcrSchedule>) => setS({ ...s, ...patch });
    const run = async (fn: () => Promise<void>) => { setBusy(true); try { await fn(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); } };
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>שליחה אוטומטית במייל — {tpl.name}</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 2, gridTemplateColumns: '1fr 1fr', pt: '12px !important' }}>
                <Alert severity="info" sx={{ gridColumn: '1 / -1' }}>הדוח מופק מחדש בכל שליחה מהנתונים העדכניים ונשלח כקובץ מצורף דרך שרת הדואר של המערכת (ניהול ← דואר יוצא).</Alert>
                <FormControlLabel sx={{ gridColumn: '1 / -1' }} label={s.enabled ? 'שליחה אוטומטית פעילה' : 'כבויה'} control={<Switch checked={s.enabled} onChange={e => set({ enabled: e.target.checked })} />} />
                <TextField select size="small" label="תדירות" value={s.frequency} onChange={e => set({ frequency: e.target.value as AcrSchedule['frequency'] })}>
                    <MenuItem value="daily">כל יום</MenuItem><MenuItem value="weekly">כל שבוע</MenuItem><MenuItem value="monthly">כל חודש</MenuItem>
                </TextField>
                {s.frequency === 'weekly' ? (
                    <TextField select size="small" label="ביום" value={s.weekday} onChange={e => set({ weekday: Number(e.target.value) })}>
                        {[6, 0, 1, 2, 3, 4, 5].map(d => <MenuItem key={d} value={d}>{DAYS[d]}</MenuItem>)}
                    </TextField>
                ) : s.frequency === 'monthly' ? (
                    <TextField select size="small" label="ביום בחודש" value={s.monthday} onChange={e => set({ monthday: Number(e.target.value) })}>
                        {Array.from({ length: 28 }, (_, i) => i + 1).map(d => <MenuItem key={d} value={d}>{d}</MenuItem>)}
                    </TextField>
                ) : <Box />}
                <TextField select size="small" label="בשעה" value={s.hour} onChange={e => set({ hour: Number(e.target.value) })}>
                    {Array.from({ length: 24 }, (_, i) => i).map(h => <MenuItem key={h} value={h}>{`${h}:00`}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="קובץ מצורף" value={s.format} onChange={e => set({ format: e.target.value as AcrSchedule['format'] })}>
                    <MenuItem value="xlsx">Excel</MenuItem><MenuItem value="csv">CSV</MenuItem>
                </TextField>
                <TextField sx={{ gridColumn: '1 / -1' }} size="small" label="נמענים" value={s.recipients} onChange={e => set({ recipients: e.target.value })}
                    inputProps={{ dir: 'ltr' }} helperText="כמה כתובות מופרדות בפסיק" />
                <TextField sx={{ gridColumn: '1 / -1' }} size="small" label="כותרת המייל והדוח" value={s.title || ''} onChange={e => set({ title: e.target.value })} />
                {tpl.schedule?.last_sent_at && (
                    <Typography variant="caption" sx={{ gridColumn: '1 / -1' }} color={tpl.schedule.last_status === 'ok' ? 'text.secondary' : 'error'}>
                        שליחה אחרונה: {dt(tpl.schedule.last_sent_at)} — {tpl.schedule.last_status === 'ok' ? 'נשלח' : `נכשל: ${tpl.schedule.last_error}`}
                    </Typography>
                )}
            </DialogContent>
            <DialogActions>
                <Button startIcon={<SendIcon />} disabled={busy} onClick={() => run(async () => { const r = await api.acrTemplateSend(tpl.id, s.recipients); enqueueSnackbar(`הדוח נשלח אל ${r.to.join(', ')}`, { variant: 'success' }); })}>שליחה עכשיו</Button>
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                <Button variant="contained" disabled={busy} onClick={() => run(async () => { await api.acrTemplateSchedule(tpl.id, s); enqueueSnackbar('התזמון נשמר', { variant: 'success' }); onSaved(); onClose(); })}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/* ---------------- gallery ---------------- */

const scheduleText = (s?: AcrSchedule | null) => (!s?.enabled ? null
    : `${({ daily: 'כל יום', weekly: `כל יום ${DAYS[s.weekday]}`, monthly: `ב-${s.monthday} בחודש` } as Record<string, string>)[s.frequency]} ב-${s.hour}:00`);

const Gallery: React.FC<{ templates: Template[]; canSave: boolean; onOpen: (c: Partial<AcrReportConfig>, title: string, tpl?: Template) => void;
    onBlank: () => void; onChanged: () => void }> = ({ templates, canSave, onOpen, onBlank, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [q, setQ] = useState('');
    const [menu, setMenu] = useState<{ el: HTMLElement; tpl: Template } | null>(null);
    const [sched, setSched] = useState<Template | null>(null);
    const t = q.trim().toLowerCase();
    const match = (p: { name: string; description?: string }) => !t || `${p.name} ${p.description || ''}`.toLowerCase().includes(t);
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', mb: 2, flexWrap: 'wrap' }}>
                <TextField size="small" placeholder="חיפוש דוח…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 320 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <Box sx={{ flex: 1 }} />
                <Button variant="contained" onClick={onBlank} data-testid="acr-blank">דוח חדש מאפס</Button>
            </Box>
            {templates.filter(match).length > 0 && (
                <Box sx={{ mb: 3 }}>
                    <Typography variant="h6" fontWeight={700}>הדוחות השמורים</Typography>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>דוחות שנשמרו בפורטל — אפשר לפתוח, לשכפל ולתזמן שליחה במייל</Typography>
                    <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', xl: 'repeat(4, 1fr)' } }}>
                        {templates.filter(match).map(tp => (
                            <Card key={tp.id} variant="outlined" sx={{ borderRadius: 3, position: 'relative' }}>
                                <CardActionArea onClick={() => onOpen(tp.config, tp.name, tp)} sx={{ height: '100%' }}>
                                    <CardContent sx={{ pb: 1.5 }}>
                                        <Typography fontWeight={700} sx={{ pl: 4 }}>{tp.name}</Typography>
                                        <Typography variant="caption" color="text.secondary" display="block">{LEVELS.find(l => l.key === tp.config.level)?.label} · {tp.created_by}</Typography>
                                        {scheduleText(tp.schedule) && <Chip size="small" icon={<ScheduleIcon />} label={`נשלח ${scheduleText(tp.schedule)}`} color={tp.schedule?.last_status === 'error' ? 'error' : 'info'} variant="outlined" sx={{ mt: 1 }} />}
                                    </CardContent>
                                </CardActionArea>
                                {canSave && <IconButton size="small" sx={{ position: 'absolute', top: 6, left: 6 }} aria-label="פעולות" onClick={e => setMenu({ el: e.currentTarget, tpl: tp })}><MoreIcon fontSize="small" /></IconButton>}
                            </Card>
                        ))}
                    </Box>
                </Box>
            )}
            {CATEGORIES.map(c => {
                const list = PRESETS.filter(p => p.category === c.key && match(p));
                if (!list.length) return null;
                return (
                    <Box key={c.key} sx={{ mb: 3 }}>
                        <Typography variant="h6" fontWeight={700}>{c.label}</Typography>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{c.hint}</Typography>
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', xl: 'repeat(4, 1fr)' } }}>
                            {list.map((p: Preset) => (
                                <Card key={p.key} variant="outlined" sx={{ borderRadius: 3 }}>
                                    <CardActionArea onClick={() => onOpen(p.config, p.name)} sx={{ height: '100%', alignItems: 'flex-start', display: 'flex', flexDirection: 'column' }} data-testid={`acr-preset-${p.key}`}>
                                        <CardContent>
                                            <Typography fontWeight={700} gutterBottom>{p.name}</Typography>
                                            <Typography variant="body2" color="text.secondary">{p.description}</Typography>
                                            <Chip size="small" label={LEVELS.find(l => l.key === p.config.level)?.label} sx={{ mt: 1 }} variant="outlined" />
                                        </CardContent>
                                    </CardActionArea>
                                </Card>
                            ))}
                        </Box>
                    </Box>
                );
            })}
            <Menu open={!!menu} anchorEl={menu?.el} onClose={() => setMenu(null)}>
                <MenuItem onClick={() => { if (menu) setSched(menu.tpl); setMenu(null); }}><ScheduleIcon fontSize="small" sx={{ ml: 1 }} />שליחה אוטומטית במייל</MenuItem>
                <MenuItem onClick={async () => { const tp = menu!.tpl; setMenu(null); await api.acrTemplateSave(`${tp.name} (עותק)`, tp.config); onChanged(); enqueueSnackbar('נוצר עותק', { variant: 'success' }); }}><CopyIcon fontSize="small" sx={{ ml: 1 }} />שכפול</MenuItem>
                <MenuItem sx={{ color: 'error.main' }} onClick={async () => { const tp = menu!.tpl; setMenu(null); if (window.confirm(`למחוק את «${tp.name}»?`)) { await api.acrTemplateDelete(tp.id); onChanged(); } }}><DeleteIcon fontSize="small" sx={{ ml: 1 }} />מחיקה</MenuItem>
            </Menu>
            {sched && <ScheduleDialog open tpl={sched} title={sched.name} onClose={() => setSched(null)} onSaved={onChanged} />}
        </Box>
    );
};

/* ---------------- editor ---------------- */

const Step: React.FC<{ n: number; title: string; summary?: string; expanded: boolean; onToggle: () => void; children: React.ReactNode }> = ({ n, title, summary, expanded, onToggle, children }) => (
    <Accordion expanded={expanded} onChange={onToggle} disableGutters elevation={0} sx={{ border: 1, borderColor: 'divider', borderRadius: '12px !important', mb: 1, '&:before': { display: 'none' } }}>
        <AccordionSummary expandIcon={<ExpandMore />}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
                <Box sx={{ width: 24, height: 24, borderRadius: '50%', bgcolor: 'primary.main', color: '#fff', display: 'grid', placeItems: 'center', fontSize: 13, fontWeight: 700, flexShrink: 0 }}>{n}</Box>
                <Typography fontWeight={700}>{title}</Typography>
                {!expanded && summary && <Typography variant="body2" color="text.secondary" noWrap sx={{ minWidth: 0 }}>· {summary}</Typography>}
            </Box>
        </AccordionSummary>
        <AccordionDetails>{children}</AccordionDetails>
    </Accordion>
);

const Editor: React.FC<{ cat: Catalog; initial: AcrReportConfig; initialTitle: string; tpl?: Template; canSave: boolean; customers: AcrCustomerRow[];
    categories: string[]; onBack: () => void; onSaved: (t?: Template) => void }> = ({ cat, initial, initialTitle, tpl, canSave, customers, categories, onBack, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [cfg, setCfg] = useState<AcrReportConfig>(initial);
    const [title, setTitle] = useState(initialTitle);
    const [rep, setRep] = useState<AcrReport | null>(null);
    const [busy, setBusy] = useState('');
    const [step, setStep] = useState<number | null>(null);
    const [q, setQ] = useState('');
    const [sort, setSort] = useState<{ key: string; dir: 'asc' | 'desc' } | null>(null);
    const [sched, setSched] = useState(false);
    const cols = cat.columns[cfg.level] || [];
    const set = (patch: Partial<AcrReportConfig>) => setCfg(c => ({ ...c, ...patch }));
    const setF = (patch: Partial<AcrReportConfig['filters']>) => setCfg(c => ({ ...c, filters: { ...c.filters, ...patch } }));
    const run = async (c = cfg) => {
        setBusy('run');
        try { setRep(await api.acrReportRun(c)); setSort(null); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפקת הדוח נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    useEffect(() => { run(initial); /* a preset / template opens with its result */ // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    const exp = async (fmt: 'xlsx' | 'csv') => { setBusy(fmt); try { await api.acrReportExport(cfg, fmt, title); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); } finally { setBusy(''); } };
    const save = async (asNew: boolean) => {
        const name = asNew || !tpl ? window.prompt('שם הדוח השמור', title) : tpl.name;
        if (!name) return;
        try {
            await api.acrTemplateSave(name, cfg, asNew ? undefined : tpl?.id);
            const list = await api.acrTemplates();
            onSaved(list.find(x => x.name === name));
            enqueueSnackbar('הדוח נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const setLevel = (level: Level) => setCfg(c => ({ ...c, level, columns: cat.defaults[level], sort: { by: 'customer', dir: 'asc' }, group_by: level === 'customer' ? 'none' : c.group_by }));
    const moveCol = (k: string, d: -1 | 1) => {
        const i = cfg.columns.indexOf(k), j = i + d;
        if (i < 0 || j < 0 || j >= cfg.columns.length) return;
        const next = [...cfg.columns];
        [next[i], next[j]] = [next[j], next[i]];
        set({ columns: next });
    };
    const f = cfg.filters;
    const devLike = ['device', 'customer', 'plan'].includes(cfg.level);
    const filterCount = Object.entries(f).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== 'any' && v !== false && !(Array.isArray(v) && !v.length)).length;

    const rows = useMemo(() => {
        if (!rep) return [];
        const t = q.trim().toLowerCase();
        let r = t ? rep.rows.filter(x => rep.columns.some(c => String(x[c.key] ?? '').toLowerCase().includes(t))) : rep.rows;
        if (sort) {
            r = [...r].sort((a, b) => {
                const va = a[sort.key], vb = b[sort.key];
                if (va === vb) return 0;
                if (va === null || va === undefined || va === '') return 1;
                if (vb === null || vb === undefined || vb === '') return -1;
                const res = typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va).localeCompare(String(vb), 'he');
                return sort.dir === 'asc' ? res : -res;
            });
        }
        return r;
    }, [rep, q, sort]);
    const grouped = rep && rep.group_by === 'customer' && !['customer'].includes(rep.level) && !sort;
    let lastGroup: unknown = null;

    return (
        <Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }} className="acr-no-print">
                <Button startIcon={<BackIcon />} onClick={onBack}>כל הדוחות</Button>
                <TextField size="small" value={title} onChange={e => setTitle(e.target.value)} sx={{ flex: 1, minWidth: 240 }} inputProps={{ style: { fontWeight: 700, fontSize: 18 } }} />
                <Button variant="contained" startIcon={busy === 'run' ? <CircularProgress size={14} color="inherit" /> : <RunIcon />} onClick={() => run()} disabled={!!busy || !cfg.columns.length} data-testid="acr-run">הפקה</Button>
                <Button variant="outlined" startIcon={busy === 'xlsx' ? <CircularProgress size={14} /> : <XlsIcon />} onClick={() => exp('xlsx')} disabled={!!busy}>Excel</Button>
                <Button variant="outlined" startIcon={<CsvIcon />} onClick={() => exp('csv')} disabled={!!busy}>CSV</Button>
                <Button variant="outlined" startIcon={<PrintIcon />} onClick={() => window.print()} disabled={!rep}>הדפסה / PDF</Button>
                {canSave && <Button startIcon={<SaveIcon />} onClick={() => save(!tpl)}>{tpl ? 'עדכון' : 'שמירה'}</Button>}
                {canSave && tpl && <Button onClick={() => save(true)}>שמירה בשם…</Button>}
                {canSave && tpl && <Button startIcon={<ScheduleIcon />} onClick={() => setSched(true)}>שליחה במייל</Button>}
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '380px 1fr' }, alignItems: 'start' }}>
                <Box className="acr-no-print" sx={{ position: { lg: 'sticky' }, top: 80, maxHeight: { lg: 'calc(100vh - 100px)' }, overflow: 'auto' }}>
                    <Step n={1} title="מה מדווחים" summary={LEVELS.find(l => l.key === cfg.level)?.label} expanded={step === 1} onToggle={() => setStep(step === 1 ? null : 1)}>
                        <Box sx={{ display: 'grid', gap: 1 }}>
                            {LEVELS.map(l => (
                                <Paper key={l.key} variant="outlined" onClick={() => setLevel(l.key)} sx={{ p: 1.25, borderRadius: 2, cursor: 'pointer', borderColor: cfg.level === l.key ? 'primary.main' : undefined, borderWidth: cfg.level === l.key ? 2 : 1, bgcolor: cfg.level === l.key ? 'rgba(25,118,210,.05)' : undefined }}>
                                    <Typography fontWeight={700} variant="body2">{l.label}</Typography>
                                    <Typography variant="caption" color="text.secondary">{l.hint}</Typography>
                                </Paper>
                            ))}
                        </Box>
                    </Step>
                    <Step n={2} title="על אילו לקוחות" summary={cfg.customers.length ? `${cfg.customers.length} לקוחות` : 'כל הלקוחות'} expanded={step === 2} onToggle={() => setStep(step === 2 ? null : 2)}>
                        <Autocomplete multiple size="small" options={customers} getOptionLabel={o => o.name} value={customers.filter(c => cfg.customers.includes(c.uuid))}
                            onChange={(_, v) => set({ customers: v.map(x => x.uuid) })} renderInput={p => <TextField {...p} label="לקוחות" placeholder={cfg.customers.length ? '' : 'ריק = כל הלקוחות'} />} />
                        {devLike && (
                            <Box sx={{ mt: 1 }}>
                                <Typography variant="caption" color="text.secondary">סוגי עומסים<Help text="מחשבים ושרתים, מכונות וירטואליות (VMware / Hyper-V), מסדי SQL ועוד" /></Typography>
                                <Box>{([['machine', 'מחשבים/שרתים'], ['vm', 'מכונות וירטואליות'], ['mssql', 'SQL'], ['other', 'אחר']] as const).map(([k, l]) => (
                                    <FormControlLabel key={k} label={l} control={<Checkbox size="small" checked={cfg.device_types.includes(k)}
                                        onChange={e => set({ device_types: e.target.checked ? [...cfg.device_types, k] : cfg.device_types.filter(x => x !== k) })} />} />
                                ))}</Box>
                            </Box>
                        )}
                    </Step>
                    <Step n={3} title="סינון" summary={filterCount ? `${filterCount} מסננים` : 'ללא'} expanded={step === 3} onToggle={() => setStep(step === 3 ? null : 3)}>
                        {LEVEL_NOTE[cfg.level] && <Alert severity="info" sx={{ mb: 1.5, py: 0 }}>{LEVEL_NOTE[cfg.level]}</Alert>}
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                            {cfg.level === 'alert' && <>
                                <TextField select size="small" label="תקופה" value={f.period_days || 7} onChange={e => setF({ period_days: Number(e.target.value) })}>
                                    {[1, 3, 7, 14, 30, 60, 90].map(d => <MenuItem key={d} value={d}>{d === 1 ? '24 שעות' : `${d} ימים`}</MenuItem>)}
                                </TextField>
                                <Autocomplete size="small" freeSolo options={categories} value={f.category || ''} onInputChange={(_, v) => setF({ category: v })} renderInput={p => <TextField {...p} label="קטגוריה" />} />
                                <Autocomplete multiple size="small" sx={{ gridColumn: '1 / -1' }} options={SEVERITIES.map(s => s[0])} getOptionLabel={k => SEVERITIES.find(s => s[0] === k)?.[1] || k}
                                    value={f.severity || []} onChange={(_, v) => setF({ severity: v })} renderInput={p => <TextField {...p} label="חומרה" placeholder="כל החומרות" />} />
                            </>}
                            {devLike && <>
                                <Autocomplete multiple size="small" sx={{ gridColumn: '1 / -1' }} options={Object.keys(cat.statuses)} getOptionLabel={k => cat.statuses[k] || k}
                                    value={f.status || []} onChange={(_, v) => setF({ status: v })} renderInput={p => <TextField {...p} label="מצב הגנה" placeholder="כל המצבים" />} />
                                <TextField select size="small" label="חיבור" value={f.online || 'any'} onChange={e => setF({ online: e.target.value })}>
                                    <MenuItem value="any">הכול</MenuItem><MenuItem value="online">מחוברים</MenuItem><MenuItem value="offline">מנותקים</MenuItem>
                                </TextField>
                                <TextField select size="small" label="תוכנית הגנה" value={f.has_plan || 'any'} onChange={e => setF({ has_plan: e.target.value })}>
                                    <MenuItem value="any">הכול</MenuItem><MenuItem value="yes">עם תוכנית</MenuItem><MenuItem value="no">ללא תוכנית</MenuItem>
                                </TextField>
                                <TextField size="small" label="שם תוכנית מכיל" value={f.plan || ''} onChange={e => setF({ plan: e.target.value })} />
                                <TextField size="small" label="מערכת הפעלה מכילה" value={f.os || ''} onChange={e => setF({ os: e.target.value })} />
                                <TextField size="small" type="number" label="CyberFit עד" value={f.min_cyberfit ?? ''} onChange={e => setF({ min_cyberfit: e.target.value === '' ? null : Number(e.target.value) })} />
                                <FormControlLabel label={<>אין גיבוי מתוזמן<Help text="מכשירים עם תוכנית שאין להם «גיבוי הבא»" /></>} control={<Checkbox size="small" checked={!!f.no_next} onChange={e => setF({ no_next: e.target.checked })} />} />
                            </>}
                            {cfg.level !== 'usage' && cfg.level !== 'alert' && (
                                <TextField size="small" type="number" sx={{ gridColumn: '1 / -1' }} value={f.no_success_days ?? ''} onChange={e => setF({ no_success_days: e.target.value === '' ? null : Number(e.target.value) })}
                                    label={cfg.level === 'archive' ? 'ארכיון לא התעדכן (ימים)' : 'ללא גיבוי מוצלח (ימים)'}
                                    helperText={cfg.level === 'device' ? 'מציג רק מכשירים שהגיבוי המוצלח שלהם ישן מהמספר' : cfg.level === 'archive' ? 'רק ארכיונים שהגיבוי האחרון בהם ישן מהמספר' : 'הסף לעמודה «ללא גיבוי»'} />
                            )}
                            {(cfg.level === 'customer' || cfg.level === 'plan') && (
                                <FormControlLabel sx={{ gridColumn: '1 / -1' }} label="רק עם מכשירים קריטיים / בשגיאה" control={<Checkbox size="small" checked={!!f.only_problems} onChange={e => setF({ only_problems: e.target.checked })} />} />
                            )}
                            {cfg.level !== 'usage' && cfg.level !== 'alert' && (
                                <Autocomplete multiple size="small" sx={{ gridColumn: '1 / -1' }} options={Object.keys(cat.storage_types)} getOptionLabel={k => cat.storage_types[k] || k}
                                    value={f.storage_types || []} onChange={(_, v) => setF({ storage_types: v })} renderInput={p => <TextField {...p} label="יעד גיבוי" placeholder="כל היעדים" />} />
                            )}
                            {cfg.level === 'archive' && <>
                                <TextField size="small" type="number" label="נפח מינ׳ (GB)" value={f.min_size_gb ?? ''} onChange={e => setF({ min_size_gb: e.target.value === '' ? null : Number(e.target.value) })} />
                                <TextField size="small" type="number" label="נפח מקס׳ (GB)" value={f.max_size_gb ?? ''} onChange={e => setF({ max_size_gb: e.target.value === '' ? null : Number(e.target.value) })} />
                                <TextField select size="small" label="הצפנה" value={f.encrypted || 'any'} onChange={e => setF({ encrypted: e.target.value })}>
                                    <MenuItem value="any">הכול</MenuItem><MenuItem value="yes">מוצפן</MenuItem><MenuItem value="no">לא מוצפן</MenuItem>
                                </TextField>
                                <TextField size="small" label="שם תוכנית מכיל" value={f.plan || ''} onChange={e => setF({ plan: e.target.value })} />
                            </>}
                            <TextField size="small" sx={{ gridColumn: '1 / -1' }} label="חיפוש חופשי" value={f.q || ''} onChange={e => setF({ q: e.target.value })} helperText="בשם המכשיר / הלקוח / השירות / ההתראה" />
                        </Box>
                        {filterCount > 0 && <Button size="small" sx={{ mt: 1 }} onClick={() => set({ filters: {} })}>ניקוי כל המסננים</Button>}
                    </Step>
                    <Step n={4} title="עמודות" summary={`${cfg.columns.length} מתוך ${cols.length}`} expanded={step === 4} onToggle={() => setStep(step === 4 ? null : 4)}>
                        <Box sx={{ display: 'flex', gap: 1, mb: 1 }}>
                            <Button size="small" onClick={() => set({ columns: cols.map(c => c.key) })}>הכול</Button>
                            <Button size="small" onClick={() => set({ columns: cat.defaults[cfg.level] })}>ברירת מחדל</Button>
                        </Box>
                        <Typography variant="caption" color="text.secondary">העמודות בדוח, לפי הסדר:</Typography>
                        {cfg.columns.map((k, i) => (
                            <Box key={k} sx={{ display: 'flex', alignItems: 'center', gap: 0.5, py: 0.25 }}>
                                <Checkbox size="small" checked onChange={() => set({ columns: cfg.columns.filter(x => x !== k) })} sx={{ p: 0.5 }} />
                                <Typography variant="body2" sx={{ flex: 1 }}>{cols.find(c => c.key === k)?.label || k}</Typography>
                                <IconButton size="small" disabled={i === 0} onClick={() => moveCol(k, -1)} aria-label="למעלה"><UpIcon fontSize="inherit" /></IconButton>
                                <IconButton size="small" disabled={i === cfg.columns.length - 1} onClick={() => moveCol(k, 1)} aria-label="למטה"><DownIcon fontSize="inherit" /></IconButton>
                            </Box>
                        ))}
                        <Divider sx={{ my: 1 }} />
                        <Typography variant="caption" color="text.secondary">להוספה:</Typography>
                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }}>
                            {cols.filter(c => !cfg.columns.includes(c.key)).map(c => <Chip key={c.key} size="small" variant="outlined" label={`+ ${c.label}`} onClick={() => set({ columns: [...cfg.columns, c.key] })} />)}
                        </Box>
                    </Step>
                    <Step n={5} title="תצוגה" summary={`${cols.find(c => c.key === cfg.sort.by)?.label || ''} ${cfg.sort.dir === 'asc' ? '↑' : '↓'}${cfg.group_by === 'customer' ? ' · לפי לקוח' : ''}`} expanded={step === 5} onToggle={() => setStep(step === 5 ? null : 5)}>
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                            <TextField select size="small" label="מיון לפי" value={cfg.sort.by} onChange={e => set({ sort: { ...cfg.sort, by: e.target.value } })}>
                                {cols.map(c => <MenuItem key={c.key} value={c.key}>{c.label}</MenuItem>)}
                            </TextField>
                            <ToggleButtonGroup exclusive size="small" value={cfg.sort.dir} onChange={(_, v) => v && set({ sort: { ...cfg.sort, dir: v } })}>
                                <ToggleButton value="asc">עולה</ToggleButton><ToggleButton value="desc">יורד</ToggleButton>
                            </ToggleButtonGroup>
                            {cfg.level !== 'customer' && (
                                <FormControlLabel sx={{ gridColumn: '1 / -1' }} label="קיבוץ לפי לקוח (כותרת לכל לקוח)" control={<Checkbox size="small" checked={cfg.group_by === 'customer'} onChange={e => set({ group_by: e.target.checked ? 'customer' : 'none' })} />} />
                            )}
                        </Box>
                    </Step>
                    <Button fullWidth variant="contained" sx={{ mt: 1 }} startIcon={<RunIcon />} onClick={() => run()} disabled={!!busy}>הפקת הדוח</Button>
                </Box>

                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, minHeight: 400, overflow: 'hidden' }} className="acr-print-area">
                    <Typography variant="h6" fontWeight={700} className="acr-print-only" sx={{ display: 'none' }}>{title}</Typography>
                    {!rep ? (
                        <Box textAlign="center" py={10}>{busy === 'run' ? <CircularProgress /> : <Typography color="text.secondary">לחצו «הפקה»</Typography>}</Box>
                    ) : (
                        <Box>
                            <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: `repeat(${Math.min(5, rep.summary.length)}, 1fr)`, mb: 2 }}>
                                {rep.summary.map(s => (
                                    <Paper key={s.label} variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                                        <Typography variant="caption" color="text.secondary">{s.label}</Typography>
                                        <Typography variant="h6" fontWeight={700} color={s.tone === 'error' && s.value ? 'error.main' : s.tone === 'warning' && s.value ? 'warning.dark' : undefined}>
                                            <bdi dir="ltr">{s.kind === 'bytes' ? bytes(s.value) : s.value.toLocaleString()}</bdi>
                                        </Typography>
                                    </Paper>
                                ))}
                            </Box>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }} className="acr-no-print">
                                <TextField size="small" placeholder="חיפוש בתוצאות…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 260 }}
                                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{rows.length === rep.count ? rep.count : `${rows.length} מתוך ${rep.count}`} שורות · הופק {dt(rep.generated_at)}</Typography>
                                {sort && <Button size="small" onClick={() => setSort(null)}>חזרה לסדר הדוח</Button>}
                            </Box>
                            {rep.count === 0 ? <Alert severity="success">אין שורות שמתאימות — {cfg.level === 'device' && (f.no_success_days || f.status?.length) ? 'אין מכשירים בעייתיים לפי ההגדרות 👍' : 'נסו להרחיב את הסינון.'}</Alert> : (
                                <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 330px)' }} data-testid="acr-report" className="acr-print-scroll">
                                    <Table size="small" stickyHeader>
                                        <TableHead><TableRow>{rep.columns.map(c => (
                                            <TableCell key={c.key} sx={{ fontWeight: 700, whiteSpace: 'nowrap', bgcolor: '#1f4e79', color: '#fff !important', '& .MuiTableSortLabel-root, & .MuiTableSortLabel-icon': { color: '#fff !important' } }}>
                                                <TableSortLabel active={sort?.key === c.key} direction={sort?.key === c.key ? sort.dir : 'asc'}
                                                    onClick={() => setSort(s => (s?.key === c.key ? { key: c.key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key: c.key, dir: 'asc' }))}>
                                                    {c.label}
                                                </TableSortLabel>
                                            </TableCell>))}</TableRow></TableHead>
                                        <TableBody>
                                            {rows.slice(0, 3000).map((r, i) => {
                                                const group = grouped && r.customer !== lastGroup ? r.customer : null;
                                                if (grouped) lastGroup = r.customer;
                                                const st = r._status as string | undefined;
                                                return (
                                                    <React.Fragment key={i}>
                                                        {group !== null && group !== undefined && <TableRow><TableCell colSpan={rep.columns.length} sx={{ bgcolor: '#ddebf7', fontWeight: 700 }}>{String(group)}</TableCell></TableRow>}
                                                        <TableRow hover sx={{ bgcolor: st === 'critical' || st === 'error' ? 'rgba(248,203,173,.45)' : st === 'warning' ? 'rgba(255,230,153,.4)' : undefined }}>
                                                            {rep.columns.map(c => {
                                                                const v = cell(r[c.key], c);
                                                                return <TableCell key={c.key} title={c.kind === 'text' && v.length > 40 ? v : undefined}
                                                                    sx={{ whiteSpace: 'nowrap', maxWidth: c.kind === 'text' ? 260 : undefined, overflow: 'hidden', textOverflow: 'ellipsis' }}>{v}</TableCell>;
                                                            })}
                                                        </TableRow>
                                                    </React.Fragment>
                                                );
                                            })}
                                            {Object.keys(rep.totals).length > 0 && !q && (
                                                <TableRow>{rep.columns.map((c, i) => <TableCell key={c.key} sx={{ fontWeight: 700, borderTop: 2 }}>{i === 0 ? 'סה"כ' : c.key in rep.totals ? cell(rep.totals[c.key], c) : ''}</TableCell>)}</TableRow>
                                            )}
                                        </TableBody>
                                    </Table>
                                    {rows.length > 3000 && <Alert severity="info" sx={{ mt: 1 }}>מוצגות 3000 שורות ראשונות — הייצוא כולל את כולן.</Alert>}
                                </Box>
                            )}
                        </Box>
                    )}
                </Paper>
            </Box>
            {sched && tpl && <ScheduleDialog open tpl={tpl} title={title} onClose={() => setSched(false)} onSaved={() => onSaved(tpl)} />}
            <style>{`@media print {
                body * { visibility: hidden; } .acr-print-area, .acr-print-area * { visibility: visible; }
                .acr-print-area { position: absolute; inset: 0; border: 0 !important; } .acr-no-print { display: none !important; }
                .acr-print-only { display: block !important; } .acr-print-area td { white-space: normal !important; max-width: none !important; } .acr-print-scroll { max-height: none !important; overflow: visible !important; }
            }`}</style>
        </Box>
    );
};

/* ---------------- tab ---------------- */

export const AcrReportsTab: React.FC<{ canSave: boolean }> = ({ canSave }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [cat, setCat] = useState<Catalog | null>(null);
    const [customers, setCustomers] = useState<AcrCustomerRow[]>([]);
    const [templates, setTemplates] = useState<Template[]>([]);
    const [categories, setCategories] = useState<string[]>([]);
    const [open, setOpen] = useState<{ cfg: AcrReportConfig; title: string; tpl?: Template; n: number } | null>(null);
    const loadTemplates = () => api.acrTemplates().then(setTemplates).catch(() => undefined);
    useEffect(() => {
        // a deep link from a customer page opens a preset for that customer: /acronis/reports?preset=full_status&customer=<uuid>
        const presetKey = params.get('preset'), cust = params.get('customer');
        Promise.all([api.acrReportCatalog(), api.acrCustomers().catch(() => [] as AcrCustomerRow[])]).then(([c, all]) => {
            const list = all.filter(x => x.kind === 'customer');
            setCat(c);
            setCustomers(list);
            const p = PRESETS.find(x => x.key === presetKey);
            if (p) {
                const name = list.find(x => x.uuid === cust)?.name;
                setOpen({ cfg: { ...fromPartial(c, p.config), customers: cust ? [cust] : [] }, title: name ? `${p.name} — ${name}` : p.name, n: Date.now() });
                setParams({}, { replace: true });
            }
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
        api.acrAlerts({ days: 30, limit: 1 }).then(a => setCategories(Object.keys(a.category).filter(Boolean))).catch(() => undefined);
        loadTemplates();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    if (!cat) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (open) return (
        <Editor key={open.n} cat={cat} initial={open.cfg} initialTitle={open.title} tpl={open.tpl} canSave={canSave} customers={customers} categories={categories}
            onBack={() => setOpen(null)} onSaved={t => { loadTemplates(); if (t) setOpen(o => (o ? { ...o, tpl: t, title: t.name } : o)); }} />
    );
    return (
        <Gallery templates={templates} canSave={canSave} onChanged={loadTemplates}
            onOpen={(c, title, tpl) => setOpen({ cfg: fromPartial(cat, c), title, tpl, n: Date.now() })}
            onBlank={() => setOpen({ cfg: base(cat), title: 'דוח חדש', n: Date.now() })} />
    );
};
