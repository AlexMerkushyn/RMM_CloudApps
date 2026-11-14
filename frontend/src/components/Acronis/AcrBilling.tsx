/**
 * «חיוב ושימוש» of Acronis (backend services/acronis/billing.py, docs/acronis/BILLING.md):
 *   דוח שימוש לתקופה — like Acronis's «Current usage» report, but any period (last day / maximum / average), partners or
 *                      customers, any metrics, locations apart or together, GB, saved views, Excel / CSV
 *   קבצים מ-Acronis  — upload a «Current usage» CSV (past months, other data centers) or a distributor invoice (xlsx)
 *   SKU ועלויות       — the SKU catalog from the invoices, and each invoice per customer; with acronis.finance — the price lists
 *                      (Acronis's tiers, our sale price) instead of the catalog (AcrFinance.tsx)
 *   רווחיות לקוחות    — acronis.finance: cost / revenue / profit per customer and partner (AcrFinance.tsx)
 *   תעריפים / חשבונות ללקוחות — AcrInvoicing.tsx
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Collapse, FormControlLabel, IconButton, InputAdornment, MenuItem,
    Paper, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    ArrowDownward as DownIcon, ArrowUpward as UpIcon, CloudUpload as UploadIcon, Delete as DeleteIcon, Description as XlsIcon,
    ExpandMore as MoreIcon, PlayArrow as RunIcon, Save as SaveIcon, Search as SearchIcon, TableChart as CsvIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type AcrConnection } from '../../api/client';
import type { AcrAutoFetch, AcrBillingImport, AcrRemoteReportRow, AcrInvoiceView, AcrSkuRow, AcrUsageAvailable, AcrUsageConfig, AcrUsageReport } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { dt } from './acrUtil';
import { Invoices, Tariffs } from './AcrInvoicing';
import { FinancePrices, Profitability } from './AcrFinance';

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const monthRange = (y: number, m: number) => [iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))];
const now = new Date();
const PRESETS: { key: string; label: string; range: () => string[] }[] = [
    { key: 'this', label: 'החודש', range: () => monthRange(now.getFullYear(), now.getMonth()) },
    { key: 'last', label: 'החודש הקודם', range: () => monthRange(now.getFullYear(), now.getMonth() - 1) },
    { key: 'month', label: 'חודש לבחירה', range: () => monthRange(now.getFullYear(), now.getMonth() - 1) },
    { key: 'custom', label: 'טווח תאריכים', range: () => monthRange(now.getFullYear(), now.getMonth()) },
];
const CALC = { last: { label: 'יום אחרון', hint: 'הערך ביום האחרון בתקופה שיש לו נתונים — כמו «Last day» בדוח של Acronis' },
    max: { label: 'מקסימום', hint: 'הערך הגבוה ביותר בתקופה' }, avg: { label: 'ממוצע', hint: 'ממוצע הימים שיש להם נתונים בתקופה' } };
const KIND: Record<string, string> = { partner: 'שותף', customer: 'לקוח', unit: 'יחידה', folder: 'תיקייה', root: 'החשבון' };

/** «Cloud Storage (UK, London - abgw…) used - Total» → two lines: «Cloud · Total» and the location */
const ColHead: React.FC<{ metric: string; unit: string }> = ({ metric, unit }) => {
    const m = metric.match(/^Cloud Storage \((.+)\) used - (.+)$/);
    return (
        <Tooltip title={metric}>
            <Box sx={{ lineHeight: 1.2 }}>
                <div>{m ? `Cloud Storage · ${m[2]}` : metric.replace(/^Cloud Storage used - /, 'Cloud Storage · ')}{unit ? ` (${unit})` : ''}</div>
                {m && <Typography variant="caption" sx={{ opacity: 0.8 }}>{m[1]}</Typography>}
            </Box>
        </Tooltip>
    );
};
/** the other columns of Acronis's «Current usage» report (backend billing.EXTRA_COLUMNS); «Total usage» is the value itself */
const EXTRA: { key: string; label: string; hint: string; finance?: boolean }[] = [
    { key: 'storage_type', label: 'Location', hint: 'סוג האחסון: Acronis Cloud / Microsoft Azure (ריק = מקומי)' },
    { key: 'unit', label: 'Metric unit', hint: 'יחידת המדד (GB לאחסון)' },
    { key: 'period_begin', label: 'Beginning of the billing period', hint: 'תחילת תקופת החיוב ב-Acronis' },
    { key: 'quota', label: 'Quota', hint: 'המכסה (Unlimited = ללא הגבלה)' },
    { key: 'production', label: 'Production usage', hint: 'שימוש בייצור' },
    { key: 'trial', label: 'Trial usage', hint: 'שימוש בניסיון (Trial)' },
    { key: 'sku', label: 'SKU', hint: 'קוד המוצר של Acronis למדד (מדדים ש-Acronis מחייב עליהם — Class 2, שרתים, מכונות…; ל-Total ול-Local אין SKU)' },
    { key: 'price', label: 'מחיר Acronis ($)', hint: 'המחיר שאנחנו משלמים ל-Acronis ליחידה — לפי דרגת ה-Commitment שלנו (המחירון ב«SKU ועלויות»)' },
    { key: 'amount', label: 'סכום Acronis ($)', hint: 'הכמות בדוח × מחיר Acronis' },
    { key: 'sale_price', label: 'מחיר ללקוח ($)', hint: 'המחיר ללקוחות ולשותפים (בלי מע"מ) — רק בהרשאת «כספים ורווחיות»', finance: true },
    { key: 'sale_amount', label: 'סכום ללקוח ($)', hint: 'הכמות בדוח × המחיר ללקוח', finance: true },
    { key: 'total', label: 'Total usage', hint: 'הערך עצמו — מוצג תמיד' },
];
const PIVOT_EXTRA = ['storage_type', 'period_begin', 'quota', 'production', 'trial', 'sku', 'price', 'amount', 'sale_price', 'sale_amount'];
const ACRONIS_COLUMNS = ['storage_type', 'unit', 'period_begin', 'quota', 'production', 'trial', 'sku', 'total'];
const MONEY = ['amount', 'sale_amount'];
const usd = (v?: number | null, digits = 2) => (v == null ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: digits === 2 ? 2 : 0, maximumFractionDigits: digits })}`);
const xval = (k: string, v: unknown, unit?: string | null) => (k === 'unit' ? (unit || '—') : k === 'quota' && v == null ? 'Unlimited'
    : (k === 'price' || k === 'sale_price') ? usd(v as number | null, 4) : MONEY.includes(k) ? usd(v as number | null)
    : typeof v === 'number' ? num(v) : (v as string) || '—');
const num = (v?: number | null) => (v == null ? '—' : v.toLocaleString('he-IL', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

const defaults = (): AcrUsageConfig => {
    const [from, to] = PRESETS[0].range();
    // SKU and price on by default (owner 2026-11-14)
    return { from, to, calc: 'last', level: 'partner', layout: 'pivot', combine_locations: false, hide_zero: true, total_column: true, metrics: [], tenants: [],
        extra_columns: ['sku', 'price', 'amount'] };
};

const UsageReport: React.FC<{ canWrite: boolean; finance?: boolean }> = ({ canWrite, finance = false }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [cfg, setCfg] = useState<AcrUsageConfig>(defaults);
    const [preset, setPreset] = useState('this');
    const [avail, setAvail] = useState<AcrUsageAvailable | null>(null);
    const [rep, setRep] = useState<AcrUsageReport | null>(null);
    const [busy, setBusy] = useState(false);
    const [views, setViews] = useState<{ id: number; name: string; config: AcrUsageConfig }[]>([]);
    const [view, setView] = useState<number | ''>('');
    const [mq, setMq] = useState('');
    const [title, setTitle] = useState('דוח שימוש Acronis');
    const set = (p: Partial<AcrUsageConfig>) => setCfg(c => ({ ...c, ...p }));
    const first = useRef(true);
    const loadViews = useCallback(() => api.acrBillViews().then(setViews).catch(() => undefined), []);
    useEffect(() => { loadViews(); }, [loadViews]);
    useEffect(() => {
        api.acrBillAvailable(cfg.from, cfg.to, cfg.level).then(a => {
            setAvail(a);
            if (first.current) {            // the report of this month right away (default metrics) — also when empty: it says what is missing
                first.current = false;
                api.acrBillReport({ ...cfg, metrics: [] }).then(setRep).catch(() => undefined);
            }
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
    }, [cfg.from, cfg.to, cfg.level, enqueueSnackbar]);  // eslint-disable-line react-hooks/exhaustive-deps
    // no own choice = the defaults of the period (Local Storage used total + Cloud Storage … used - Total of every location)
    const auto = !cfg.metrics.length;
    const chosen = auto ? (avail?.metrics || []).filter(m => m.default).map(m => m.metric) : cfg.metrics;
    const run = async (c = cfg) => {
        setBusy(true);
        try { setRep(await api.acrBillReport(c)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפקת הדוח נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    const [syncing, setSyncing] = useState(false);
    const syncNow = async () => {
        if (!rep) return;
        setSyncing(true);
        try {
            const r = await api.acrBillFetch([...new Set(rep.missing.map(m => m.month))], [...new Set(rep.missing.map(m => m.connection_id))], false);
            enqueueSnackbar(r.queued ? `${r.queued} דוחות התבקשו מ-Acronis — ההתקדמות בלשונית «קבצים מ-Acronis»` : 'הדוחות כבר בדרך או נטענו', { variant: r.queued ? 'success' : 'info' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הבקשה נכשלה'), { variant: 'error' }); }
        setSyncing(false);
    };
    const choosePreset = (k: string) => {
        setPreset(k);
        const p = PRESETS.find(x => x.key === k);
        if (p && k !== 'custom') { const [from, to] = p.range(); set({ from, to }); }
    };
    const toggleMetric = (m: string) => set({ metrics: chosen.includes(m) ? chosen.filter(x => x !== m) : [...chosen, m] });
    const move = (i: number, d: -1 | 1) => {
        const l = [...chosen], j = i + d;
        if (j < 0 || j >= l.length) return;
        [l[i], l[j]] = [l[j], l[i]];
        set({ metrics: l });
    };
    const metrics = useMemo(() => (avail?.metrics || []).filter(m => !mq.trim() || m.metric.toLowerCase().includes(mq.trim().toLowerCase())), [avail, mq]);
    const tenants = (avail?.tenants || []).filter(t => cfg.level === 'all' || t.kind === cfg.level);
    const saveView = async () => {
        const cur = views.find(v => v.id === view);
        const name = window.prompt('שם התצוגה', cur?.name || title);
        if (!name) return;
        try { await api.acrBillViewSave(name, cfg, cur && cur.name === name ? cur.id : undefined); enqueueSnackbar('נשמר', { variant: 'success' }); loadViews(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const ex = rep?.config.extra_columns || [];
    /** the sum of a money column of one metric in the pivot — «—» when no row of it has a price (Total / Local have no SKU) */
    const colMoney = (metric: string, k: string) => {
        const vals = (rep?.rows || []).map(r => (r.extra?.[metric] as unknown as Record<string, unknown> | undefined)?.[k]).filter(v => typeof v === 'number') as number[];
        return vals.length ? usd(vals.reduce((s, v) => s + v, 0)) : '—';
    };
    const px = ex.filter(k => PIVOT_EXTRA.includes(k));
    const dx = EXTRA.map(x => x.key).filter(k => k !== 'total' && ex.includes(k));
    const exp = async (fmt: 'xlsx' | 'csv') => { try { await api.acrBillExport(cfg, fmt, title); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); } };

    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '380px 1fr' }, alignItems: 'start' }}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 2, position: { lg: 'sticky' }, top: 80 }} data-testid="acr-bill-config">
                {views.length > 0 && (
                    <TextField select size="small" label="תצוגה שמורה" value={view} onChange={e => {
                        const v = views.find(x => x.id === Number(e.target.value));
                        setView(v ? v.id : '');
                        if (v) { const c = { ...defaults(), ...v.config, from: cfg.from, to: cfg.to }; setCfg(c); run(c); }
                    }}>
                        <MenuItem value="">—</MenuItem>
                        {views.map(v => <MenuItem key={v.id} value={v.id}>{v.name}</MenuItem>)}
                    </TextField>
                )}
                <Box>
                    <Typography variant="subtitle2" gutterBottom>1. תקופה</Typography>
                    <TextField select size="small" fullWidth value={preset} onChange={e => choosePreset(e.target.value)} data-testid="acr-bill-period">
                        {PRESETS.map(p => <MenuItem key={p.key} value={p.key}>{p.label}</MenuItem>)}
                    </TextField>
                    {preset === 'month' && <TextField size="small" type="month" fullWidth sx={{ mt: 1 }} value={cfg.from.slice(0, 7)}
                        onChange={e => { const [y, m] = e.target.value.split('-').map(Number); if (y && m) { const [from, to] = monthRange(y, m - 1); set({ from, to }); } }} />}
                    {preset === 'custom' && <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
                        <TextField size="small" type="date" label="מתאריך" InputLabelProps={{ shrink: true }} value={cfg.from} onChange={e => set({ from: e.target.value })} />
                        <TextField size="small" type="date" label="עד תאריך" InputLabelProps={{ shrink: true }} value={cfg.to} onChange={e => set({ to: e.target.value })} />
                    </Box>}
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>{cfg.from} – {cfg.to}</Typography>
                    {avail && (avail.coverage.length ? avail.coverage.map(c => (
                        <Typography key={c.source} variant="caption" color="text.secondary" display="block">
                            {c.source === 'api' ? 'מה-API' : 'מקבצים'}: {c.days} ימים ({c.first} – {c.last})
                        </Typography>
                    )) : <Alert severity="warning" sx={{ mt: 1, py: 0 }}>אין נתונים לתקופה — העלו דוח שימוש של Acronis בלשונית «קבצים מ-Acronis»</Alert>)}
                </Box>
                <Box>
                    <Typography variant="subtitle2" gutterBottom>2. חישוב בתקופה</Typography>
                    <ToggleButtonGroup size="small" exclusive fullWidth value={cfg.calc} onChange={(_, v) => v && set({ calc: v })}>
                        {(Object.keys(CALC) as (keyof typeof CALC)[]).map(k => <ToggleButton key={k} value={k}><Tooltip title={CALC[k].hint}><span>{CALC[k].label}</span></Tooltip></ToggleButton>)}
                    </ToggleButtonGroup>
                </Box>
                <Box>
                    <Typography variant="subtitle2" gutterBottom>3. על מי</Typography>
                    <ToggleButtonGroup size="small" exclusive fullWidth value={cfg.level} onChange={(_, v) => v && set({ level: v, tenants: [], metrics: [] })}>
                        <ToggleButton value="partner">שותפים</ToggleButton><ToggleButton value="customer">לקוחות</ToggleButton><ToggleButton value="all">הכול</ToggleButton>
                    </ToggleButtonGroup>
                    <Autocomplete multiple size="small" sx={{ mt: 1 }} options={tenants.map(t => t.path)} value={cfg.tenants}
                        getOptionLabel={p => tenants.find(t => t.path === p)?.name || p} onChange={(_, v) => set({ tenants: v })}
                        renderInput={p => <TextField {...p} placeholder={cfg.tenants.length ? '' : 'ריק = כולם'} />} />
                </Box>
                <Box>
                    <Typography variant="subtitle2" gutterBottom>4. מדדים ({chosen.length}){auto ? ' — ברירת מחדל' : ''}</Typography>
                    {chosen.map((m, i) => (
                        <Box key={m} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                            <Checkbox size="small" checked onChange={() => toggleMetric(m)} sx={{ p: 0.5 }} />
                            <Typography variant="caption" sx={{ flex: 1 }}><bdi dir="ltr">{m}</bdi></Typography>
                            <IconButton size="small" disabled={!i} onClick={() => move(i, -1)} aria-label="למעלה"><UpIcon sx={{ fontSize: 14 }} /></IconButton>
                            <IconButton size="small" disabled={i === chosen.length - 1} onClick={() => move(i, 1)} aria-label="למטה"><DownIcon sx={{ fontSize: 14 }} /></IconButton>
                        </Box>
                    ))}
                    <TextField size="small" fullWidth placeholder="חיפוש מדד להוספה…" value={mq} onChange={e => setMq(e.target.value)} sx={{ mt: 1 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    <Box sx={{ maxHeight: 220, overflow: 'auto', mt: 0.5 }}>
                        {metrics.filter(m => !chosen.includes(m.metric)).map(m => (
                            <Box key={m.metric} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                                <Checkbox size="small" checked={false} onChange={() => toggleMetric(m.metric)} sx={{ p: 0.5 }} />
                                <Typography variant="caption" sx={{ flex: 1 }}><bdi dir="ltr">{m.metric}</bdi></Typography>
                                <Typography variant="caption" color="text.secondary">{m.unit === 'bytes' ? 'GB' : ''} · {m.tenants}</Typography>
                            </Box>
                        ))}
                    </Box>
                    {!auto && <Button size="small" onClick={() => set({ metrics: [] })}>חזרה לברירת המחדל (Local + Cloud Total של כל מיקום)</Button>}
                    {metrics.some(m => m.billed) && <Tooltip title="המדדים ש-Acronis מחייב עליהם בתקופה (יש להם SKU): Class 2, שרתים, מכונות, תיבות דואר… — ל-Total ול-Local אין SKU ומחיר">
                        <Button size="small" data-testid="acr-bill-billed" onClick={() => set({ metrics: metrics.filter(m => m.billed).map(m => m.metric) })}>מדדים לחיוב (עם SKU ומחיר)</Button></Tooltip>}
                </Box>
                <Box>
                    <Typography variant="subtitle2" gutterBottom>5. תצוגה</Typography>
                    <ToggleButtonGroup size="small" exclusive fullWidth value={cfg.layout} onChange={(_, v) => v && set({ layout: v })}>
                        <ToggleButton value="pivot">שורה לכל {cfg.level === 'customer' ? 'לקוח' : 'שותף'}</ToggleButton><ToggleButton value="rows">שורה לכל מדד</ToggleButton>
                    </ToggleButtonGroup>
                    <FormControlLabel control={<Switch size="small" checked={cfg.combine_locations} onChange={e => set({ combine_locations: e.target.checked })} />}
                        label={<Typography variant="body2">לאחד מיקומי אחסון (Cloud לכל המיקומים יחד)</Typography>} />
                    <FormControlLabel control={<Switch size="small" checked={cfg.total_column} onChange={e => set({ total_column: e.target.checked })} />}
                        label={<Typography variant="body2">עמודת סה"כ GB</Typography>} />
                    <FormControlLabel control={<Switch size="small" checked={cfg.hide_zero} onChange={e => set({ hide_zero: e.target.checked })} />}
                        label={<Typography variant="body2">להסתיר אפסים</Typography>} />
                </Box>
                <Box data-testid="acr-bill-extra">
                    <Box sx={{ display: 'flex', alignItems: 'center' }}>
                        <Typography variant="subtitle2" sx={{ flex: 1 }}>6. עמודות מדוח Acronis</Typography>
                        <Button size="small" onClick={() => set({ layout: 'rows', extra_columns: ACRONIS_COLUMNS })}>כמו הדוח של Acronis</Button>
                    </Box>
                    <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr' }}>
                        {EXTRA.filter(x => finance || !x.finance).map(x => (
                            <Tooltip key={x.key} title={x.hint} placement="top">
                                <FormControlLabel sx={{ m: 0 }} control={<Checkbox size="small" sx={{ p: 0.5 }} disabled={x.key === 'total'}
                                    checked={x.key === 'total' || (cfg.extra_columns || []).includes(x.key)}
                                    onChange={e => set({ extra_columns: e.target.checked ? [...(cfg.extra_columns || []), x.key] : (cfg.extra_columns || []).filter(k => k !== x.key) })} />}
                                    label={<Typography variant="caption" dir="ltr">{x.label}</Typography>} />
                            </Tooltip>
                        ))}
                    </Box>
                    {cfg.layout === 'pivot' && (cfg.extra_columns || []).length > 0 && <Typography variant="caption" color="text.secondary">
                        בתצוגת «שורה לכל {cfg.level === 'customer' ? 'לקוח' : 'שותף'}» העמודות מופיעות ליד כל מדד{(cfg.extra_columns || []).includes('unit') ? ' (היחידה — בכותרת)' : ''}</Typography>}
                </Box>
                <Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <RunIcon />} onClick={() => run()} disabled={busy || !chosen.length}
                    data-testid="acr-bill-run">הפקה</Button>
                {canWrite && <Button startIcon={<SaveIcon />} onClick={saveView}>שמירה כתצוגה</Button>}
                {canWrite && view !== '' && <Button color="error" size="small" startIcon={<DeleteIcon />}
                    onClick={async () => { if (window.confirm('למחוק את התצוגה?')) { await api.acrBillViewDelete(Number(view)); setView(''); loadViews(); } }}>מחיקת התצוגה</Button>}
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, minHeight: 300, overflow: 'hidden' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                    <TextField size="small" value={title} onChange={e => setTitle(e.target.value)} sx={{ flex: 1, minWidth: 220 }} inputProps={{ style: { fontWeight: 700 } }} />
                    <Button variant="outlined" startIcon={<XlsIcon />} onClick={() => exp('xlsx')} disabled={!rep}>Excel</Button>
                    <Button variant="outlined" startIcon={<CsvIcon />} onClick={() => exp('csv')} disabled={!rep}>CSV</Button>
                </Box>
                {rep && (rep.no_data || rep.missing.length > 0) && (
                    <Alert severity={rep.no_data ? 'warning' : 'info'} sx={{ mb: 1.5 }} data-testid="acr-bill-missing"
                        action={canWrite ? <Button color="inherit" size="small" disabled={syncing} onClick={syncNow} data-testid="acr-bill-sync-now">סנכרון עכשיו</Button> : undefined}>
                        {rep.no_data ? 'אין נתונים לתקופה הזו. הדוח נבנה רק מדוחות שנטענו מ-Acronis.' : 'לחלק מהחודשים בתקופה עוד לא נטען דוח מ-Acronis.'}
                        {' '}חסר: {rep.missing.map(m => `${m.month} (${m.connection})`).join(', ') || '—'}.
                        {canWrite ? ' אפשר לסנכרן עכשיו; הדוח ב-Acronis מוכן בדקות ובחיבור EU עד שעה, ואז לוחצים «הפקה».' : ' לסנכרון פנו למי שיש לו הרשאת עריכה.'}
                    </Alert>
                )}
                {!rep ? <Box textAlign="center" py={8}>{busy ? <CircularProgress /> : <Typography color="text.secondary">בוחרים תקופה ומדדים ולוחצים «הפקה»</Typography>}</Box> : (
                    <>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                            {rep.config.from} – {rep.config.to} · {CALC[rep.config.calc].label} · {rep.rows.length} {rep.config.level === 'customer' ? 'לקוחות' : 'שותפים'} · נפחים ב-GB
                            {ex.includes('amount') && rep.money && <> · <b>סכום Acronis: <span dir="ltr">{usd(rep.money.amount)}</span></b>{rep.price_tier ? ` (מחירי ${rep.price_tier})` : ''}
                                {rep.money.amount == null && ' — למדדים שנבחרו אין SKU; לחצו «מדדים לחיוב»'}</>}
                            {ex.includes('sale_amount') && rep.money?.sale_amount != null && <> · <b>סכום ללקוח: <span dir="ltr">{usd(rep.money.sale_amount)}</span></b></>}
                        </Typography>
                        {rep.config.layout === 'pivot' ? (
                            <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 300px)' }}>
                                <Table size="small" stickyHeader data-testid="acr-bill-report">
                                    <TableHead><TableRow>
                                        <TableCell sx={{ fontWeight: 700 }}>שם</TableCell>
                                        {rep.columns.map(c => <React.Fragment key={c.metric}>
                                            <TableCell align="left" sx={{ fontWeight: 700, minWidth: 150 }}><ColHead metric={c.metric} unit={c.unit} /></TableCell>
                                            {px.map(k => <TableCell key={k} align="left" sx={{ fontWeight: 600, fontSize: 12, color: 'text.secondary' }} dir="ltr">{EXTRA.find(x => x.key === k)?.label}</TableCell>)}
                                        </React.Fragment>)}
                                        {rep.config.total_column && <TableCell align="left" sx={{ fontWeight: 700 }}>סה"כ GB</TableCell>}
                                    </TableRow></TableHead>
                                    <TableBody>
                                        {rep.rows.map(r => (
                                            <TableRow key={r.path} hover>
                                                <TableCell><Typography variant="body2" fontWeight={600}>{r.tenant}</Typography>
                                                    <Typography variant="caption" color="text.secondary">{KIND[r.kind || ''] || r.kind}{r.kind !== 'partner' && r.partner ? ` · ${r.partner}` : ''}</Typography></TableCell>
                                                {rep.columns.map(c => <React.Fragment key={c.metric}>
                                                    <TableCell align="left" sx={{ fontVariantNumeric: 'tabular-nums' }}>{num(r.values[c.metric])}</TableCell>
                                                    {px.map(k => <TableCell key={k} align="left" sx={{ fontSize: 12, color: 'text.secondary' }}>{xval(k, (r.extra?.[c.metric] as unknown as Record<string, unknown> | undefined)?.[k])}</TableCell>)}
                                                </React.Fragment>)}
                                                {rep.config.total_column && <TableCell align="left" sx={{ fontWeight: 700 }}>{num(r.total_gb)}</TableCell>}
                                            </TableRow>
                                        ))}
                                        <TableRow sx={{ '& td': { fontWeight: 700, borderTop: 2 } }}>
                                            <TableCell>סה"כ</TableCell>
                                            {rep.columns.map(c => <React.Fragment key={c.metric}>
                                                <TableCell align="left">{num(rep.totals[c.metric])}</TableCell>
                                                {px.map(k => <TableCell key={k} align="left">{MONEY.includes(k) ? colMoney(c.metric, k) : null}</TableCell>)}
                                            </React.Fragment>)}
                                            {rep.config.total_column && <TableCell align="left">{num(rep.grand_total_gb)}</TableCell>}
                                        </TableRow>
                                    </TableBody>
                                </Table>
                            </Box>
                        ) : (
                            <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 300px)' }}>
                                <Table size="small" stickyHeader data-testid="acr-bill-report">
                                    <TableHead><TableRow>
                                        {['שם', 'מדד', 'Edition', 'מיקום אחסון'].map(h => <TableCell key={h} sx={{ fontWeight: 700 }}>{h}</TableCell>)}
                                        {dx.map(k => <TableCell key={k} sx={{ fontWeight: 700 }} dir="ltr">{EXTRA.find(x => x.key === k)?.label}</TableCell>)}
                                        <TableCell sx={{ fontWeight: 700 }}>{dx.length || ex.length ? 'Total usage' : 'ערך'}</TableCell>
                                        {!ex.includes('unit') && <TableCell sx={{ fontWeight: 700 }}>יחידה</TableCell>}
                                        <TableCell sx={{ fontWeight: 700 }}>ימים</TableCell>
                                    </TableRow></TableHead>
                                    <TableBody>{rep.detail.map((d, i) => (
                                        <TableRow key={i} hover>
                                            <TableCell>{d.tenant}</TableCell><TableCell sx={{ fontSize: 12 }}>{d.metric}</TableCell><TableCell>{d.edition || '—'}</TableCell>
                                            <TableCell sx={{ fontSize: 12 }}>{d.location || '—'}</TableCell>
                                            {dx.map(k => <TableCell key={k} sx={{ fontSize: 12 }}>{xval(k, (d as unknown as Record<string, unknown>)[k], d.unit)}</TableCell>)}
                                            <TableCell align="left">{num(d.value)}</TableCell>{!ex.includes('unit') && <TableCell>{d.unit}</TableCell>}
                                            <TableCell><Tooltip title={`${d.first_day} – ${d.last_day}`}><span>{d.days}</span></Tooltip></TableCell>
                                        </TableRow>
                                    ))}</TableBody>
                                </Table>
                            </Box>
                        )}
                    </>
                )}
            </Paper>
        </Box>
    );
};

const FETCH_STATUS: Record<string, { label: string; color: 'default' | 'info' | 'success' | 'error' }> = {
    queued: { label: 'בתור', color: 'default' }, creating: { label: 'נוצר ב-Acronis', color: 'info' }, waiting: { label: 'ממתין לדוח', color: 'info' },
    imported: { label: 'נטען', color: 'success' }, error: { label: 'שגיאה', color: 'error' },
};
const ym = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;

/** Usage of past months straight from Acronis (one-time «Summary for period» reports, owner's permission 2026-10-07). */
const AutoFetch: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<AcrAutoFetch[]>([]);
    const load = useCallback(() => api.acrBillAutoList().then(setRows).catch(() => undefined), []);
    useEffect(() => { load(); }, [load]);
    const save = async (r: AcrAutoFetch, enabled: boolean, shift: boolean, mode: AcrAutoFetch['mode']) => {
        try { await api.acrBillAutoSet(r.connection_id, enabled, shift, mode); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    if (!rows.length) return null;
    return (
        <Box sx={{ mt: 2, p: 1.5, borderRadius: 2, bgcolor: 'action.hover' }} data-testid="acr-bill-auto">
            <Typography variant="subtitle2" fontWeight={700}>סנכרון אוטומטי</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                בשעה 05:00 (שעון ישראל), לפי «מועד» שנבחר לחיבור. «1 לחודש»: הפורטל מבקש מ-Acronis את הדוח של החודש הקודם, ואם הדוח לא נטען ינסה שוב ב-2 וב-3 לחודש.
                «הקדמה לפני שבת» (ל«1 לחודש»): כש-1 בחודש חל בשבת — גם ביום שישי ב-05:00 (החודש עד יום חמישי), ושוב ב-1 לחודש לחודש המלא.
                «סוף החודש»: ב-05:00 ביום האחרון של החודש הפורטל מבקש את החודש עד אתמול (היום האחרון שנסגר); אם היום האחרון חל בשבת — גם ביום שישי (עד יום חמישי) וגם בשבת (עד יום שישי). ברירת המחדל כבויה, כדי שרק שרת אחד (בדרך כלל production) ייצור דוחות ב-Acronis.
            </Typography>
            {rows.map(r => (
                <Box key={r.connection_id} sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                    <FormControlLabel disabled={!canWrite || !r.usable} label={r.connection}
                        control={<Switch size="small" checked={r.enabled} onChange={e => save(r, e.target.checked, r.shift_saturday, r.mode)} inputProps={{ 'aria-label': `סנכרון אוטומטי ${r.connection}` }} />} />
                    <TextField select size="small" label="מועד" sx={{ minWidth: 190 }} value={r.mode} disabled={!canWrite || !r.usable || !r.enabled}
                        onChange={e => save(r, r.enabled, r.shift_saturday, e.target.value as AcrAutoFetch['mode'])} inputProps={{ 'aria-label': `מועד סנכרון ${r.connection}` }}>
                        <MenuItem value="prev_month">1 לחודש (החודש הקודם)</MenuItem>
                        <MenuItem value="month_end">סוף החודש</MenuItem>
                    </TextField>
                    {r.mode === 'prev_month' && (
                        <FormControlLabel disabled={!canWrite || !r.usable || !r.enabled} label={<Typography variant="body2">הקדמה לפני שבת</Typography>}
                            control={<Checkbox size="small" checked={r.shift_saturday} onChange={e => save(r, r.enabled, e.target.checked, r.mode)} />} />
                    )}
                </Box>
            ))}
        </Box>
    );
};

const FetchFromAcronis: React.FC<{ canWrite: boolean; onDone: () => void }> = ({ canWrite, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1);
    const [from, setFrom] = useState(ym(prev));
    const [to, setTo] = useState(ym(prev));
    const [conns, setConns] = useState<AcrConnection[]>([]);
    const [chosen, setChosen] = useState<number[]>([]);
    const [refresh, setRefresh] = useState(false);
    const [jobs, setJobs] = useState<AcrRemoteReportRow[]>([]);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.acrBillFetches().then(setJobs).catch(() => undefined), []);
    useEffect(() => { load(); api.acrConnections().then(c => setConns(c.filter(x => x.enabled && x.tenant_id))).catch(() => undefined); }, [load]);
    const running = jobs.some(j => ['queued', 'creating', 'waiting'].includes(j.status));
    const wasRunning = useRef(false);
    useEffect(() => {
        if (wasRunning.current && !running) onDone();
        wasRunning.current = running;
        if (!running) return;
        const t = setInterval(load, 8000);
        return () => clearInterval(t);
    }, [running, load, onDone]);
    const months = useMemo(() => {
        const out: string[] = [];
        const [fy, fm] = from.split('-').map(Number), [ty, tm] = to.split('-').map(Number);
        if (!fy || !ty) return out;
        for (let d = new Date(fy, fm - 1, 1); d <= new Date(ty, tm - 1, 1) && out.length < 36; d = new Date(d.getFullYear(), d.getMonth() + 1, 1)) out.push(ym(d));
        return out;
    }, [from, to]);
    const go = async () => {
        setBusy(true);
        try {
            const r = await api.acrBillFetch(months, chosen, refresh);
            enqueueSnackbar(r.queued ? `${r.queued} דוחות בדרך מ-Acronis — זה לוקח כדקה לכל דוח` : 'החודשים האלה כבר נטענו (סמנו «לטעון מחדש» כדי לבקש שוב)', { variant: r.queued ? 'success' : 'info' });
            load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הבקשה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="acr-bill-fetch">
            <Typography variant="subtitle1" fontWeight={700}>טעינה מ-Acronis לחודשים קודמים</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                לכל חודש וחיבור הפורטל יוצר ב-Acronis דוח שימוש חד-פעמי («Summary for period», כולל SKU), שנשמר שם בלבד — בלי מיילים — מוריד אותו ומכניס לנתונים.
                דוח שכבר נוצר לא נוצר שוב. החודש הנוכחי — עד אתמול.
            </Typography>
            {canWrite && (
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField size="small" type="month" label="מחודש" InputLabelProps={{ shrink: true }} value={from} onChange={e => setFrom(e.target.value)} inputProps={{ max: ym(now) }} />
                    <TextField size="small" type="month" label="עד חודש" InputLabelProps={{ shrink: true }} value={to} onChange={e => setTo(e.target.value)} inputProps={{ max: ym(now) }} />
                    {conns.length > 1 && (
                        <Autocomplete multiple size="small" sx={{ minWidth: 260 }} options={conns.map(c => c.id)} value={chosen} getOptionLabel={id => conns.find(c => c.id === id)?.name || String(id)}
                            onChange={(_, v) => setChosen(v)} renderInput={p => <TextField {...p} label="חיבורים" placeholder={chosen.length ? '' : 'כולם'} />} />
                    )}
                    <FormControlLabel control={<Checkbox size="small" checked={refresh} onChange={e => setRefresh(e.target.checked)} />} label={<Typography variant="body2">לטעון מחדש חודשים שכבר נטענו</Typography>} />
                    <Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <UploadIcon />} disabled={busy || !months.length} onClick={go} data-testid="acr-bill-fetch-go">
                        טעינה ({months.length} {months.length === 1 ? 'חודש' : 'חודשים'})
                    </Button>
                </Box>
            )}
            <AutoFetch canWrite={canWrite} />
            {jobs.length > 0 && (
                <Table size="small" sx={{ mt: 1.5 }}>
                    <TableHead><TableRow><TableCell>תקופה</TableCell><TableCell>חיבור</TableCell><TableCell>מצב</TableCell><TableCell>שורות</TableCell><TableCell>עודכן</TableCell></TableRow></TableHead>
                    <TableBody>{jobs.slice(0, 40).map(j => (
                        <TableRow key={j.id}>
                            <TableCell>{j.period_start.slice(0, 7)}{j.period_end.slice(8) !== String(new Date(Number(j.period_start.slice(0, 4)), Number(j.period_start.slice(5, 7)), 0).getDate()) ? ` (עד ${j.period_end})` : ''}</TableCell>
                            <TableCell>{j.connection}</TableCell>
                            <TableCell><Tooltip title={j.error || ''}><Chip size="small" label={FETCH_STATUS[j.status]?.label || j.status} color={FETCH_STATUS[j.status]?.color} /></Tooltip>
                                {['creating', 'waiting'].includes(j.status) && <CircularProgress size={12} sx={{ mr: 1 }} />}
                                {j.status === 'imported' && j.error && <Typography variant="caption" color="warning.main" display="block" data-testid="acr-fetch-note">{j.error}</Typography>}</TableCell>
                            <TableCell>{j.rows ?? '—'}</TableCell><TableCell>{dt(j.updated_at)}</TableCell>
                        </TableRow>
                    ))}</TableBody>
                </Table>
            )}
        </Paper>
    );
};

const Files: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<{ api: { first: string | null; last: string | null; days: number }; imports: AcrBillingImport[] } | null>(null);
    const [busy, setBusy] = useState(false);
    const [over, setOver] = useState(false);
    const ref = useRef<HTMLInputElement>(null);
    const load = useCallback(() => api.acrBillImports().then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const upload = async (files: FileList | File[] | null) => {
        if (!files?.length) return;
        setBusy(true);
        for (const f of Array.from(files)) {
            try {
                const r = await api.acrBillImport(f);
                enqueueSnackbar(r.kind === 'usage' ? `דוח שימוש של ${r.account} ליום ${r.period_day} — ${r.rows} שורות` : `חשבונית ${r.period_day} — ${r.rows} שורות`, { variant: 'success' });
            } catch (e) { enqueueSnackbar(`${f.name}: ${apiErrorText(e, 'הקובץ לא נקלט')}`, { variant: 'error', autoHideDuration: 9000 }); }
        }
        setBusy(false);
        load();
    };
    return (
        <Box sx={{ display: 'grid', gap: 2 }}>
            <FetchFromAcronis canWrite={canWrite} onDone={load} />
            {canWrite && (
                <Box role="button" tabIndex={0} onClick={() => ref.current?.click()} data-testid="acr-bill-drop"
                    onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={e => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
                    sx={{ border: '2px dashed', borderColor: over ? 'primary.main' : 'divider', borderRadius: 3, py: 4, textAlign: 'center', cursor: 'pointer', bgcolor: over ? 'rgba(37,99,235,.06)' : undefined }}>
                    {busy ? <CircularProgress /> : <UploadIcon sx={{ fontSize: 40, color: 'text.disabled' }} />}
                    <Typography fontWeight={600}>גררו לכאן קבצים מ-Acronis או לחצו לבחירה</Typography>
                    <Typography variant="caption" color="text.secondary">CSV — דוח שימוש («Current usage»); Excel — חשבונית Acronis (SKU ועלויות). אותו חשבון ותאריך שוב — מחליף את הקודם</Typography>
                    <input ref={ref} type="file" hidden multiple accept=".csv,.xlsx" onChange={e => { upload(e.target.files); e.target.value = ''; }} />
                </Box>
            )}
            <Alert severity="info">
                נתוני השימוש של החיבורים נשמרים אוטומטית כל יום מה-API{d?.api.days ? ` — יש ${d.api.days} ימים (${d.api.first} – ${d.api.last})` : ''}.
                לחודשים קודמים — «טעינה מ-Acronis» למעלה. לחשבון שאין אליו חיבור אפשר גם להעלות את הדוח מ-Acronis: Management portal ← Reports ← Usage ← Download CSV.
            </Alert>
            {d && (
                <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                    <Table size="small" data-testid="acr-bill-imports">
                        <TableHead><TableRow><TableCell>סוג</TableCell><TableCell>קובץ</TableCell><TableCell>חשבון</TableCell><TableCell>תאריך</TableCell><TableCell>שורות</TableCell><TableCell>הועלה</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>
                            {d.imports.map(i => (
                                <TableRow key={i.id}>
                                    <TableCell><Chip size="small" label={i.kind === 'usage' ? 'דוח שימוש' : 'חשבונית'} color={i.kind === 'usage' ? 'primary' : 'secondary'} variant="outlined" /></TableCell>
                                    <TableCell sx={{ fontSize: 13 }}>{i.filename}</TableCell><TableCell>{i.account}</TableCell><TableCell>{i.period_day}</TableCell><TableCell>{i.rows}</TableCell>
                                    <TableCell>{dt(i.uploaded_at)} · {i.uploaded_by}</TableCell>
                                    <TableCell>{canWrite && <IconButton size="small" color="error" aria-label="מחיקה"
                                        onClick={async () => { if (window.confirm(`למחוק את «${i.filename}» ואת הנתונים שלו?`)) { await api.acrBillImportDelete(i.id); load(); } }}><DeleteIcon fontSize="small" /></IconButton>}</TableCell>
                                </TableRow>
                            ))}
                            {!d.imports.length && <TableRow><TableCell colSpan={7}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>לא הועלו קבצים</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Paper>
            )}
        </Box>
    );
};

const Skus: React.FC<{ canWrite: boolean; billing: boolean; finance: boolean; financeWrite: boolean }> = ({ canWrite, billing, finance, financeWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [skus, setSkus] = useState<AcrSkuRow[] | null>(billing ? null : []);
    const [invoices, setInvoices] = useState<AcrBillingImport[]>([]);
    const [inv, setInv] = useState<AcrInvoiceView | null>(null);
    const [open, setOpen] = useState<string | null>(null);
    useEffect(() => {
        if (!billing) return;
        api.acrBillSkus().then(setSkus).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
        api.acrBillImports().then(d => { const l = d.imports.filter(i => i.kind === 'invoice'); setInvoices(l); if (l[0]) api.acrBillInvoice(l[0].id).then(setInv); }).catch(() => undefined);
    }, [enqueueSnackbar, billing]);
    if (!skus) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    return (
        <Box sx={{ display: 'grid', gap: 2 }}>
            {finance ? <FinancePrices canWrite={financeWrite} /> : <>
            <Alert severity="info">
                הקטלוג נבנה מחשבוניות Acronis שמעלים (קוד, תיאור, יחידה, מחיר עלות, מרכז נתונים) ומדוחות השימוש שנטענים מ-Acronis — שם לכל מדד מופיע ה-SKU שלו.
                SKU בלי מחיר הגיע מדוח שימוש ועוד לא הופיע בחשבונית.
            </Alert>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small" data-testid="acr-skus">
                    <TableHead><TableRow><TableCell>SKU</TableCell><TableCell>תיאור</TableCell><TableCell>יחידה</TableCell><TableCell>מחיר עלות</TableCell><TableCell>DC</TableCell><TableCell>חשבונית אחרונה</TableCell><TableCell>הערה</TableCell></TableRow></TableHead>
                    <TableBody>
                        {skus.map(s => (
                            <TableRow key={s.sku} hover>
                                <TableCell sx={{ fontFamily: 'monospace' }} dir="ltr">{s.sku}</TableCell><TableCell sx={{ fontSize: 13 }}>{s.description}</TableCell>
                                <TableCell sx={{ fontSize: 13 }}>{s.unit_type}</TableCell><TableCell dir="ltr">{s.price ?? '—'}</TableCell><TableCell>{s.dc}</TableCell><TableCell>{s.last_invoice}</TableCell>
                                <TableCell>{canWrite ? <TextField size="small" variant="standard" defaultValue={s.note || ''} placeholder="הערה…"
                                    onBlur={e => e.target.value !== (s.note || '') && api.acrBillSkuNote(s.sku, e.target.value).catch(() => undefined)} /> : s.note}</TableCell>
                            </TableRow>
                        ))}
                        {!skus.length && <TableRow><TableCell colSpan={7}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>העלו חשבונית של Acronis בלשונית «קבצים מ-Acronis»</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
            </>}
            {invoices.length > 0 && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
                        <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>מה Acronis גובה לפי לקוח</Typography>
                        <TextField select size="small" value={inv?.id || ''} onChange={e => api.acrBillInvoice(Number(e.target.value)).then(setInv)} sx={{ minWidth: 220 }}>
                            {invoices.map(i => <MenuItem key={i.id} value={i.id}>{i.period_day} · {i.filename}</MenuItem>)}
                        </TextField>
                    </Box>
                    {inv && <>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{inv.customers.length} לקוחות · סה"כ {num(inv.total)}</Typography>
                        <Table size="small"><TableBody>
                            {inv.customers.map(c => (
                                <React.Fragment key={c.customer}>
                                    <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => setOpen(open === c.customer ? null : c.customer)}>
                                        <TableCell sx={{ fontWeight: 600 }}>{c.customer}</TableCell><TableCell>{c.lines.length} שורות</TableCell>
                                        <TableCell align="left" sx={{ fontWeight: 700 }}>{num(c.total)}</TableCell><TableCell><MoreIcon fontSize="small" sx={{ transform: open === c.customer ? 'rotate(180deg)' : 'none' }} /></TableCell>
                                    </TableRow>
                                    <TableRow><TableCell colSpan={4} sx={{ p: 0, border: 0 }}><Collapse in={open === c.customer} unmountOnExit>
                                        <Table size="small" sx={{ bgcolor: 'action.hover' }}><TableBody>{c.lines.map((l, i) => (
                                            <TableRow key={i}><TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{l.sku}</TableCell><TableCell sx={{ fontSize: 13 }}>{l.description}</TableCell>
                                                <TableCell>{l.quantity} × {l.price}</TableCell><TableCell align="left">{num(l.total)}</TableCell><TableCell>{l.dc}</TableCell></TableRow>
                                        ))}</TableBody></Table>
                                    </Collapse></TableCell></TableRow>
                                </React.Fragment>
                            ))}
                        </TableBody></Table>
                    </>}
                </Paper>
            )}
        </Box>
    );
};

export const AcrBillingTab: React.FC<{ canWrite: boolean; billing?: boolean; finance?: boolean; financeWrite?: boolean }> = ({ canWrite, billing = true, finance = false, financeWrite = false }) => {
    const tabs = [
        { key: 'usage', label: 'דוח שימוש לתקופה', show: billing },
        { key: 'files', label: 'קבצים מ-Acronis', show: billing },
        { key: 'skus', label: 'SKU ועלויות', show: billing || finance },
        { key: 'profit', label: 'רווחיות לקוחות', show: finance },
        { key: 'tariffs', label: 'תעריפים', show: billing },
        { key: 'invoices', label: 'חשבונות ללקוחות', show: billing },
    ].filter(t => t.show);
    const [tab, setTab] = useState(tabs[0]?.key || 'skus');
    return (
        <Box>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }} variant="scrollable">
                {tabs.map(t => <Tab key={t.key} value={t.key} label={t.label} data-testid={`acr-bill-tab-${t.key}`} />)}
            </Tabs>
            {tab === 'usage' && <UsageReport canWrite={canWrite} finance={finance} />}
            {tab === 'files' && <Files canWrite={canWrite} />}
            {tab === 'skus' && <Skus canWrite={canWrite} billing={billing} finance={finance} financeWrite={financeWrite} />}
            {tab === 'profit' && <Profitability canWrite={financeWrite} />}
            {tab === 'tariffs' && <Tariffs canWrite={canWrite} />}
            {tab === 'invoices' && <Invoices canWrite={canWrite} />}
        </Box>
    );
};
