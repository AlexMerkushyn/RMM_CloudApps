/**
 * «דוח שימוש לתקופה» (backend services/acronis/billing.py `report`, docs/acronis/BILLING.md): like Acronis's usage report, for any
 * period / level / metrics, with the SKU, our cost and (acronis.finance) our price of every charged metric.
 * Every metric says whether Acronis charges for it (a SKU with a price), a SKU that is not charged, or information only; hovering
 * explains it, clicking a value opens what stands behind it (editions, production / trial, a partner's end customers).
 * The amounts are computed like Acronis's invoice — to the cent (docs/acronis/FINANCE.md).
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, ButtonBase, Checkbox, CircularProgress, FormControlLabel, IconButton, InputAdornment, MenuItem, Paper, Switch,
    Table, TableBody, TableCell, TableHead, TableRow, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    ArrowDownward as DownIcon, ArrowUpward as UpIcon, Delete as DeleteIcon, Description as XlsIcon, PlayArrow as RunIcon, Save as SaveIcon,
    Search as SearchIcon, SubdirectoryArrowLeft as NestedIcon, TableChart as CsvIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { AcrMetricSku, AcrUsageAvailable, AcrUsageConfig, AcrUsageExtra, AcrUsageMetric, AcrUsageReport } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { BillChip, Hint, InfoDialog, Ltr, MetricTip, SkuChip } from './acrFinUi';
import { COST_RULE, SALE_RULE, billState, metricText, price, qty, usd, type BillState } from './acrFinText';

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const monthRange = (y: number, m: number) => [iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))];
const now = new Date();
const PRESETS: { key: string; label: string; range: () => string[] }[] = [
    { key: 'this', label: 'החודש', range: () => monthRange(now.getFullYear(), now.getMonth()) },
    { key: 'last', label: 'החודש הקודם', range: () => monthRange(now.getFullYear(), now.getMonth() - 1) },
    { key: 'month', label: 'חודש לבחירה', range: () => monthRange(now.getFullYear(), now.getMonth() - 1) },
    { key: 'custom', label: 'טווח תאריכים', range: () => monthRange(now.getFullYear(), now.getMonth()) },
];
const CALC = {
    last: { label: 'יום אחרון', hint: 'הדוח האחרון בתקופה. כל דוח חודשי שנטען מ-Acronis מחזיק את השימוש לחיוב של החודש שלו (השיא היומי בחודש) — בתקופה של חודש אחד שלושת הכללים נותנים אותו מספר' },
    max: { label: 'מקסימום', hint: 'הערך הגבוה ביותר בין הדוחות שבתקופה (לתקופה של כמה חודשים)' },
    avg: { label: 'ממוצע', hint: 'ממוצע הדוחות שבתקופה (לתקופה של כמה חודשים)' },
};
const KIND: Record<string, string> = { partner: 'שותף', customer: 'לקוח', unit: 'יחידה', folder: 'תיקייה', root: 'החשבון שלנו' };
const LEVEL = { partner: 'שותפים', customer: 'לקוחות', all: 'הכול' };
const LEVEL_HINT = {
    partner: 'שורה לכל שותף (reseller) — הסכום הכולל של הלקוחות שלו',
    customer: 'שורה לכל לקוח קצה — גם לקוחות ישירים שלנו וגם לקוחות של שותפים. סכום Acronis ברמה הזו שווה לחשבונית של Acronis',
    all: 'שותפים, הלקוחות שלהם, הלקוחות הישירים והחשבון שלנו. בסה"כ כל אחד נספר פעם אחת: שותפים ולקוחות ישירים',
};

/** the other columns of Acronis's «Current usage» report (backend billing.EXTRA_COLUMNS); «Total usage» is the value itself */
const EXTRA: { key: string; label: string; hint: string; finance?: boolean }[] = [
    { key: 'storage_type', label: 'Location', hint: 'סוג האחסון: Acronis Cloud / Microsoft Azure (ריק = מקומי)' },
    { key: 'unit', label: 'Metric unit', hint: 'יחידת המדד (GB לאחסון)' },
    { key: 'period_begin', label: 'Beginning of the billing period', hint: 'תחילת תקופת החיוב ב-Acronis' },
    { key: 'quota', label: 'Quota', hint: 'המכסה שהוגדרה ב-Acronis (Unlimited = ללא הגבלה)' },
    { key: 'production', label: 'Production usage', hint: 'השימוש בייצור — הכמות ש-Acronis מחייב עליה (השיא היומי בחודש)' },
    { key: 'trial', label: 'Trial usage', hint: 'שימוש במצב ניסיון (Trial) — לא מחויב' },
    { key: 'sku', label: 'SKU', hint: 'קוד המוצר של Acronis למדד. מדד עם SKU ומחיר נכלל בחשבונית; למדדי Total ו-Local אין SKU' },
    { key: 'price', label: 'מחיר Acronis ($)', hint: 'המחיר שאנחנו משלמים ל-Acronis ליחידה — לפי דרגת ה-Commitment שלנו (המחירון ב«SKU ועלויות»)' },
    { key: 'amount', label: 'סכום Acronis ($)', hint: `Production usage × מחיר Acronis. ${COST_RULE}` },
    { key: 'sale_price', label: 'מחיר ללקוח ($)', hint: 'המחיר ללקוחות ולשותפים (בלי מע"מ) — רק בהרשאת «כספים ורווחיות»', finance: true },
    { key: 'sale_amount', label: 'סכום ללקוח ($)', hint: `Production usage × המחיר ללקוח. ${SALE_RULE}`, finance: true },
    { key: 'total', label: 'Total usage', hint: 'הערך עצמו (ייצור + ניסיון) — מוצג תמיד' },
];
const PIVOT_EXTRA = ['storage_type', 'period_begin', 'quota', 'production', 'trial', 'sku', 'price', 'amount', 'sale_price', 'sale_amount'];
const ACRONIS_COLUMNS = ['storage_type', 'unit', 'period_begin', 'quota', 'production', 'trial', 'sku', 'total'];
const MONEY = ['amount', 'sale_amount'];
const num = (v?: number | null) => (v == null ? '—' : v.toLocaleString('he-IL', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const xval = (k: string, v: unknown, unit?: string | null) => (k === 'unit' ? (unit || '—') : k === 'quota' && v == null ? 'Unlimited'
    : (k === 'price' || k === 'sale_price') ? price(v as number | null) : MONEY.includes(k) ? usd(v as number | null)
    : typeof v === 'number' ? num(v) : (v as string) || '—');
const combinedName = (m: string) => m.replace(/^Cloud Storage \(.+\) used - /, 'Cloud Storage used - ');
const GROUPS: { state: BillState; title: string }[] = [
    { state: 'billed', title: 'מחויבים ב-Acronis (נכללים בחשבונית)' },
    { state: 'free', title: 'עם SKU — Acronis לא גובה' },
    { state: 'info', title: 'מידע בלבד (בלי SKU)' },
];

const defaults = (): AcrUsageConfig => {
    const [from, to] = PRESETS[0].range();
    // SKU and price on by default (owner 2026-11-14)
    return { from, to, calc: 'last', level: 'partner', layout: 'pivot', combine_locations: false, hide_zero: true, total_column: true, metrics: [], tenants: [],
        extra_columns: ['sku', 'price', 'amount'] };
};

/** a metric's name with its SKUs and the «charged / information» mark; hovering explains */
const MetricLabel: React.FC<{ metric: string; skus?: AcrMetricSku[]; tier?: string | null; small?: boolean }> = ({ metric, skus, tier, small }) => {
    const codes = [...new Set((skus || []).map(s => s.sku))];
    return (
        <MetricTip metric={metric} skus={skus} tier={tier}>
            <Box sx={{ flex: 1, minWidth: 0, cursor: 'help' }}>
                <Typography variant="caption" component="div" sx={{ lineHeight: 1.25, fontSize: small ? 11.5 : 12 }}><bdi dir="ltr">{metric}</bdi></Typography>
                <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.25 }}>
                    <BillChip state={billState(skus)} />
                    {codes.map(s => <SkuChip key={s} sku={s} muted={!(skus || []).some(x => x.sku === s && x.price != null)} />)}
                </Box>
            </Box>
        </MetricTip>
    );
};

/** «Cloud Storage (UK, London - abgw…) used - Total» → «Cloud Storage · Total» and the location; the SKU and the mark under it */
const ColHead: React.FC<{ metric: string; unit: string; skus: AcrMetricSku[]; tier?: string | null }> = ({ metric, unit, skus, tier }) => {
    const m = metric.match(/^Cloud Storage \((.+)\) used - (.+)$/);
    const codes = [...new Set(skus.map(s => s.sku))];
    return (
        <MetricTip metric={metric} skus={skus} tier={tier}>
            <Box sx={{ lineHeight: 1.2, cursor: 'help' }}>
                <div>{m ? `Cloud Storage · ${m[2]}` : metric.replace(/^Cloud Storage used - /, 'Cloud Storage · ')}{unit ? ` (${unit})` : ''}</div>
                {m && <Typography variant="caption" sx={{ opacity: 0.8 }} component="div">{m[1]}</Typography>}
                <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }}>
                    <BillChip state={billState(skus)} />{codes.map(s => <SkuChip key={s} sku={s} muted={!skus.some(x => x.sku === s && x.price != null)} />)}
                </Box>
            </Box>
        </MetricTip>
    );
};

const Stat: React.FC<{ label: string; value: React.ReactNode; hint: React.ReactNode; sub?: React.ReactNode; onClick?: () => void; color?: string; testid?: string }> =
    ({ label, value, hint, sub, onClick, color, testid }) => (
        <Paper variant="outlined" component={onClick ? ButtonBase : 'div'} onClick={onClick} data-testid={testid}
            sx={{ p: 1.25, borderRadius: 2, minWidth: 150, flex: '1 1 150px', display: 'block', textAlign: 'start', '&:hover': onClick ? { borderColor: 'primary.main', bgcolor: 'action.hover' } : undefined }}>
            <Typography variant="caption" color="text.secondary" component="div"><Hint text={hint} icon>{label}</Hint></Typography>
            <Typography variant="h6" fontWeight={700} sx={{ color, lineHeight: 1.3 }}>{value}</Typography>
            {sub && <Typography variant="caption" color="text.secondary" component="div">{sub}</Typography>}
        </Paper>
    );

export const UsageReport: React.FC<{ canWrite: boolean; finance?: boolean }> = ({ canWrite, finance = false }) => {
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
    const [cell, setCell] = useState<{ path: string; metric: string } | null>(null);
    const [moneyOpen, setMoneyOpen] = useState(false);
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
    const byName = useMemo(() => new Map((avail?.metrics || []).map(m => [m.metric, m])), [avail]);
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
    const rest = useMemo(() => (avail?.metrics || []).filter(m => !chosen.includes(m.metric) && (!mq.trim() || `${m.metric} ${(m.skus || []).map(s => s.sku).join(' ')}`.toLowerCase().includes(mq.trim().toLowerCase()))),
        [avail, mq, chosen]);
    const billedMetrics = (avail?.metrics || []).filter(m => m.billed).map(m => m.metric);
    const tenants = (avail?.tenants || []).filter(t => cfg.level === 'all' || t.kind === cfg.level);
    const saveView = async () => {
        const cur = views.find(v => v.id === view);
        const name = window.prompt('שם התצוגה', cur?.name || title);
        if (!name) return;
        try { await api.acrBillViewSave(name, cfg, cur && cur.name === name ? cur.id : undefined); enqueueSnackbar('נשמר', { variant: 'success' }); loadViews(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const exp = async (fmt: 'xlsx' | 'csv') => { try { await api.acrBillExport(cfg, fmt, title); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); } };

    // ---- the report on screen ----
    const ex = rep?.config.extra_columns || [];
    const px = ex.filter(k => PIVOT_EXTRA.includes(k));
    const dx = EXTRA.map(x => x.key).filter(k => k !== 'total' && ex.includes(k));
    const repMetrics: AcrUsageMetric[] = rep?.available.metrics || [];
    /** the SKUs of a column (a combined «Cloud Storage used - …» column takes those of every location) */
    const skusOf = (col: string): AcrMetricSku[] => {
        const seen = new Set<string>();
        return repMetrics.filter(m => m.metric === col || combinedName(m.metric) === col).flatMap(m => m.skus || [])
            .filter(s => { const k = `${s.edition}:${s.sku}`; if (seen.has(k)) return false; seen.add(k); return true; });
    };
    const tier = rep?.price_tier;
    const months = rep ? new Set(rep.detail.map(d => d.last_day.slice(0, 7))).size : 0;
    const severalMonths = !!rep && rep.config.from.slice(0, 7) !== rep.config.to.slice(0, 7);
    const profit = rep?.money?.amount != null && rep.money.sale_amount != null ? rep.money.sale_amount - rep.money.amount : null;
    const who = (n: number) => `${n} ${rep?.config.level === 'customer' ? 'לקוחות' : rep?.config.level === 'all' ? 'שורות' : 'שותפים'}`;

    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: '400px minmax(0, 1fr)' }, alignItems: 'start' }}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }} data-testid="acr-bill-config">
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
                            <Hint text="הדוח נבנה רק מדוחות שימוש חודשיים שנטענו מ-Acronis («קבצים מ-Acronis»). כל דוח הוא החודש שלו.">דוחות מ-Acronis בתקופה: {c.days}</Hint> ({c.first} – {c.last})
                        </Typography>
                    )) : <Alert severity="warning" sx={{ mt: 1, py: 0 }}>אין נתונים לתקופה — טענו דוח שימוש בלשונית «קבצים מ-Acronis»</Alert>)}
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
                        {(Object.keys(LEVEL) as (keyof typeof LEVEL)[]).map(k => <ToggleButton key={k} value={k}><Tooltip title={LEVEL_HINT[k]}><span>{LEVEL[k]}</span></Tooltip></ToggleButton>)}
                    </ToggleButtonGroup>
                    <Autocomplete multiple size="small" sx={{ mt: 1 }} options={tenants.map(t => t.path)} value={cfg.tenants}
                        getOptionLabel={p => tenants.find(t => t.path === p)?.name || p} onChange={(_, v) => set({ tenants: v })}
                        renderInput={p => <TextField {...p} placeholder={cfg.tenants.length ? '' : 'ריק = כולם'} />} />
                </Box>
                <Box>
                    <Typography variant="subtitle2" gutterBottom>4. מדדים ({chosen.length}){auto ? ' — ברירת מחדל' : ''}</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                        <Tooltip describeChild title="המדדים ש-Acronis מחייב עליהם בתקופה — יש להם SKU ומחיר: Class 2, שרתים, מכונות, תיבות דואר… עם המדדים האלה סכום הדוח שווה לחשבונית">
                            <span><Button size="small" variant={billedMetrics.length && billedMetrics.every(m => chosen.includes(m)) && chosen.length === billedMetrics.length ? 'contained' : 'outlined'}
                                disabled={!billedMetrics.length} data-testid="acr-bill-billed" onClick={() => set({ metrics: billedMetrics })}>מדדים לחיוב (עם SKU ומחיר)</Button></span></Tooltip>
                        <Tooltip describeChild title="Local Storage used total + Cloud Storage … used - Total של כל מיקום — נפחי האחסון. המדדים האלה לא מחויבים ישירות (אין להם SKU)">
                            <span><Button size="small" variant={auto ? 'contained' : 'outlined'} onClick={() => set({ metrics: [] })}>נפחי אחסון (ברירת מחדל)</Button></span></Tooltip>
                    </Box>
                    {chosen.map((m, i) => (
                        <Box key={m} sx={{ display: 'flex', alignItems: 'flex-start', gap: 0.5, py: 0.25 }}>
                            <Checkbox size="small" checked onChange={() => toggleMetric(m)} sx={{ p: 0.5 }} inputProps={{ 'aria-label': m }} />
                            <MetricLabel metric={m} skus={byName.get(m)?.skus} tier={avail?.price_tier} />
                            <IconButton size="small" disabled={!i} onClick={() => move(i, -1)} aria-label="למעלה"><UpIcon sx={{ fontSize: 14 }} /></IconButton>
                            <IconButton size="small" disabled={i === chosen.length - 1} onClick={() => move(i, 1)} aria-label="למטה"><DownIcon sx={{ fontSize: 14 }} /></IconButton>
                        </Box>
                    ))}
                    <TextField size="small" fullWidth placeholder="חיפוש מדד או SKU להוספה…" value={mq} onChange={e => setMq(e.target.value)} sx={{ mt: 1 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    <Box sx={{ maxHeight: 260, overflow: 'auto', mt: 0.5 }} data-testid="acr-bill-metrics">
                        {GROUPS.map(g => {
                            const list = rest.filter(m => billState(m.skus) === g.state);
                            return list.length ? (
                                <Box key={g.state}>
                                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, display: 'block', mt: 0.75 }}>{g.title} ({list.length})</Typography>
                                    {list.map(m => (
                                        <Box key={m.metric} sx={{ display: 'flex', alignItems: 'flex-start', gap: 0.5, py: 0.25 }}>
                                            <Checkbox size="small" checked={false} onChange={() => toggleMetric(m.metric)} sx={{ p: 0.5 }} inputProps={{ 'aria-label': m.metric }} />
                                            <MetricLabel metric={m.metric} skus={m.skus} tier={avail?.price_tier} small />
                                            <Tooltip title={`${m.tenants} ${LEVEL[cfg.level]} עם נתונים${m.unit === 'bytes' ? ' · ב-GB' : ''}`}>
                                                <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{m.unit === 'bytes' ? 'GB · ' : ''}{m.tenants}</Typography></Tooltip>
                                        </Box>
                                    ))}
                                </Box>
                            ) : null;
                        })}
                    </Box>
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
                        <Tooltip describeChild title="שורה לכל מדד עם כל העמודות של הדוח המקורי של Acronis"><Button size="small" onClick={() => set({ layout: 'rows', extra_columns: ACRONIS_COLUMNS })}>כמו הדוח של Acronis</Button></Tooltip>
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
                <Box sx={{ display: 'grid', gap: 1, position: 'sticky', bottom: 0, bgcolor: 'background.paper', pt: 1, zIndex: 1 }}>
                    <Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <RunIcon />} onClick={() => run()} disabled={busy || !chosen.length}
                        data-testid="acr-bill-run">הפקה</Button>
                    {canWrite && <Button startIcon={<SaveIcon />} onClick={saveView}>שמירה כתצוגה</Button>}
                    {canWrite && view !== '' && <Button color="error" size="small" startIcon={<DeleteIcon />}
                        onClick={async () => { if (window.confirm('למחוק את התצוגה?')) { await api.acrBillViewDelete(Number(view)); setView(''); loadViews(); } }}>מחיקת התצוגה</Button>}
                </Box>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, minHeight: 300, overflow: 'hidden' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                    <TextField size="small" value={title} onChange={e => setTitle(e.target.value)} sx={{ flex: 1, minWidth: 220 }} inputProps={{ style: { fontWeight: 700 }, 'aria-label': 'כותרת הדוח' }} />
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
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }} data-testid="acr-bill-summary">
                            <Stat label="הדוח" value={who(rep.rows.filter(r => !r.nested).length)} hint={LEVEL_HINT[rep.config.level]}
                                sub={<>{rep.config.from} – {rep.config.to} · {CALC[rep.config.calc].label}{months > 1 ? ` · ${months} חודשים` : ''}</>} />
                            {ex.includes('amount') && <Stat testid="acr-bill-amount" label="סכום Acronis" color={rep.money?.amount == null ? 'text.disabled' : undefined}
                                value={<Ltr>{usd(rep.money?.amount)}</Ltr>} onClick={rep.money?.amount != null ? () => setMoneyOpen(true) : undefined}
                                hint={<>מה ש-Acronis גובה מאיתנו על המדדים שבדוח. {COST_RULE} לחיצה — פירוט לפי מדד.</>}
                                sub={rep.money?.amount == null ? 'למדדים שנבחרו אין SKU — לחצו «מדדים לחיוב»'
                                    : <>מחירי {tier || '—'}{rep.price_list ? ` · מחירון ${rep.price_list.month}` : ' · לפי החשבונית האחרונה (לא נטען מחירון)'}</>} />}
                            {ex.includes('sale_amount') && <Stat testid="acr-bill-sale" label="סכום ללקוחות" value={<Ltr>{usd(rep.money?.sale_amount)}</Ltr>}
                                onClick={rep.money?.sale_amount != null ? () => setMoneyOpen(true) : undefined}
                                hint={<>מה שאנחנו גובים על המדדים שבדוח. {SALE_RULE}</>} sub={rep.sale_list ? `מחירים ללקוחות ${rep.sale_list.month}` : 'לא נטענו מחירים ללקוחות'} />}
                            {ex.includes('sale_amount') && profit != null && <Stat label="רווח גולמי" value={<Ltr>{usd(profit)}</Ltr>} color={profit < 0 ? 'error.main' : 'success.main'}
                                hint="סכום ללקוחות פחות סכום Acronis, על המדדים והשורות שבדוח. הרווחיות המלאה לכל לקוח — בלשונית «רווחיות לקוחות»"
                                sub={rep.money?.sale_amount ? `מרווח ${(profit / rep.money.sale_amount * 100).toFixed(1)}%` : undefined} />}
                        </Box>
                        {severalMonths && ex.some(k => MONEY.includes(k)) && <Alert severity="info" sx={{ mb: 1, py: 0 }}>
                            התקופה כוללת כמה חודשים: הסכום מחושב על הכמות המוצגת (לפי «{CALC[rep.config.calc].label}») — לא סכום החיובים של כל החודשים. לחיוב של חודש בחרו חודש אחד.</Alert>}
                        <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 1, display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                            נפחים ב-GB · ליד כל מדד: <BillChip state="billed" /> נכלל בחשבונית של Acronis <BillChip state="free" /> יש SKU ואין חיוב <BillChip state="info" /> בלי SKU — לא מחויב
                            · ריחוף על מדד — הסבר · לחיצה על ערך — מה שמאחוריו
                        </Typography>
                        {rep.config.layout === 'pivot' ? (
                            <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 330px)' }}>
                                <Table size="small" stickyHeader data-testid="acr-bill-report">
                                    <TableHead><TableRow>
                                        <TableCell sx={{ fontWeight: 700, position: 'sticky', insetInlineStart: 0, zIndex: 3, bgcolor: 'background.paper' }}>שם</TableCell>
                                        {rep.columns.map(c => <React.Fragment key={c.metric}>
                                            <TableCell align="left" sx={{ fontWeight: 700, minWidth: 170, verticalAlign: 'top' }}><ColHead metric={c.metric} unit={c.unit} skus={skusOf(c.metric)} tier={tier} /></TableCell>
                                            {px.map(k => <TableCell key={k} align="left" sx={{ fontWeight: 600, fontSize: 12, color: 'text.secondary', verticalAlign: 'top' }} dir="ltr">
                                                <Tooltip title={EXTRA.find(x => x.key === k)?.hint || ''}><span>{EXTRA.find(x => x.key === k)?.label}</span></Tooltip></TableCell>)}
                                        </React.Fragment>)}
                                        {rep.config.total_column && <TableCell align="left" sx={{ fontWeight: 700 }}><Hint text="סכום כל המדדים ב-GB של השורה (מדדי אחסון בלבד)">סה"כ GB</Hint></TableCell>}
                                    </TableRow></TableHead>
                                    <TableBody>
                                        {rep.rows.map(r => (
                                            <TableRow key={r.path} hover sx={{ opacity: r.nested ? 0.75 : 1 }}>
                                                <TableCell sx={{ position: 'sticky', insetInlineStart: 0, zIndex: 1, bgcolor: 'background.paper', minWidth: 200 }}>
                                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                                                        {r.nested && <Tooltip title={r.kind === 'root' ? 'החשבון שלנו — סכום של כל השאר; לא נספר בסה"כ' : `לקוח של השותף ${r.partner || ''} — כבר נספר בשורת השותף; לא נספר שוב בסה"כ`}>
                                                            <NestedIcon sx={{ fontSize: 14, color: 'text.disabled' }} /></Tooltip>}
                                                        <Typography variant="body2" fontWeight={600}>{r.tenant}</Typography>
                                                    </Box>
                                                    <Typography variant="caption" color="text.secondary">{KIND[r.kind || ''] || r.kind}{r.kind !== 'partner' && r.partner ? ` · ${r.partner}` : ''}</Typography></TableCell>
                                                {rep.columns.map(c => {
                                                    const e = r.extra?.[c.metric];
                                                    return <React.Fragment key={c.metric}>
                                                        <TableCell align="left" sx={{ fontVariantNumeric: 'tabular-nums', cursor: e ? 'pointer' : undefined, '&:hover': e ? { bgcolor: 'action.selected' } : undefined }}
                                                            onClick={e ? () => setCell({ path: r.path, metric: c.metric }) : undefined} data-testid={e ? 'acr-bill-cell' : undefined}>{num(r.values[c.metric])}</TableCell>
                                                        {px.map(k => <TableCell key={k} align="left" sx={{ fontSize: 12, color: 'text.secondary', cursor: e ? 'pointer' : undefined }}
                                                            onClick={e ? () => setCell({ path: r.path, metric: c.metric }) : undefined}><span dir="ltr">{xval(k, (e as unknown as Record<string, unknown> | undefined)?.[k])}</span></TableCell>)}
                                                    </React.Fragment>;
                                                })}
                                                {rep.config.total_column && <TableCell align="left" sx={{ fontWeight: 700 }}>{num(r.total_gb)}</TableCell>}
                                            </TableRow>
                                        ))}
                                        <TableRow sx={{ '& td': { fontWeight: 700, borderTop: 2, position: 'sticky', bottom: 0, bgcolor: 'background.paper' } }}>
                                            <TableCell sx={{ insetInlineStart: 0, zIndex: 2 }}><Hint text="כל לקוח נספר פעם אחת: שותפים ולקוחות ישירים. שורות עם חץ (לקוח של שותף שבדוח, החשבון שלנו) לא נספרות שוב">סה"כ</Hint></TableCell>
                                            {rep.columns.map(c => <React.Fragment key={c.metric}>
                                                <TableCell align="left">{num(rep.totals[c.metric])}</TableCell>
                                                {px.map(k => <TableCell key={k} align="left"><span dir="ltr">{MONEY.includes(k) ? usd(rep.money_totals?.[c.metric]?.[k as 'amount' | 'sale_amount']) : null}</span></TableCell>)}
                                            </React.Fragment>)}
                                            {rep.config.total_column && <TableCell align="left">{num(rep.grand_total_gb)}</TableCell>}
                                        </TableRow>
                                    </TableBody>
                                </Table>
                            </Box>
                        ) : (
                            <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 330px)' }}>
                                <Table size="small" stickyHeader data-testid="acr-bill-report">
                                    <TableHead><TableRow>
                                        {['שם', 'מדד', 'Edition', 'מיקום אחסון'].map(h => <TableCell key={h} sx={{ fontWeight: 700 }}>{h}</TableCell>)}
                                        {dx.map(k => <TableCell key={k} sx={{ fontWeight: 700 }} dir="ltr"><Tooltip title={EXTRA.find(x => x.key === k)?.hint || ''}><span>{EXTRA.find(x => x.key === k)?.label}</span></Tooltip></TableCell>)}
                                        <TableCell sx={{ fontWeight: 700 }}>{dx.length || ex.length ? 'Total usage' : 'ערך'}</TableCell>
                                        {!ex.includes('unit') && <TableCell sx={{ fontWeight: 700 }}>יחידה</TableCell>}
                                        <TableCell sx={{ fontWeight: 700 }}><Hint text="כמה דוחות חודשיים מ-Acronis נכנסו לערך">דוחות</Hint></TableCell>
                                    </TableRow></TableHead>
                                    <TableBody>{rep.detail.map((d, i) => (
                                        <TableRow key={i} hover sx={{ cursor: 'pointer', opacity: d.nested ? 0.75 : 1 }} onClick={() => setCell({ path: d.path, metric: d.metric })}>
                                            <TableCell>{d.tenant}</TableCell>
                                            <TableCell sx={{ minWidth: 240 }}><MetricLabel metric={d.metric} skus={skusOf(d.metric).filter(s => s.edition === d.edition)} tier={tier} small /></TableCell>
                                            <TableCell>{d.edition || '—'}</TableCell>
                                            <TableCell sx={{ fontSize: 12 }}>{d.location || '—'}</TableCell>
                                            {dx.map(k => <TableCell key={k} sx={{ fontSize: 12 }}><span dir="ltr">{xval(k, (d as unknown as Record<string, unknown>)[k], d.unit)}</span></TableCell>)}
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
            {rep && <CellDialog rep={rep} cell={cell} finance={finance} onClose={() => setCell(null)} skus={cell ? skusOf(cell.metric) : []} />}
            {rep && <MoneyDialog rep={rep} open={moneyOpen} onClose={() => setMoneyOpen(false)} skusOf={skusOf} />}
        </Box>
    );
};

/** What stands behind one value: every edition of the metric with Acronis's columns and prices, and a partner's end customers */
const CellDialog: React.FC<{ rep: AcrUsageReport; cell: { path: string; metric: string } | null; finance: boolean; skus: AcrMetricSku[]; onClose: () => void }> = ({ rep, cell, finance, skus, onClose }) => {
    const lines = cell ? rep.detail.filter(d => d.path === cell.path && d.metric === cell.metric) : [];
    const row = cell ? rep.rows.find(r => r.path === cell.path) : undefined;
    const e: AcrUsageExtra | undefined = cell ? row?.extra?.[cell.metric] : undefined;
    const sale = finance && lines.some(d => d.sale_amount != null || d.sale_price != null);
    const parts = e?.parts || [];
    const unit = lines[0]?.unit || '';
    return (
        <InfoDialog open={!!cell} onClose={onClose} wide testid="acr-bill-cell-dialog" title={<>{row?.tenant || lines[0]?.tenant} · <bdi dir="ltr">{cell?.metric}</bdi></>}
            subtitle={<>{KIND[row?.kind || ''] || ''} · {rep.config.from} – {rep.config.to} · {CALC[rep.config.calc].label}</>}>
            <Typography variant="body2">{cell ? metricText(cell.metric) : ''}</Typography>
            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }}>
                <BillChip state={billState(skus)} />{[...new Set(skus.map(s => s.sku))].map(s => <SkuChip key={s} sku={s} />)}
            </Box>
            <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow>
                        <TableCell>Edition</TableCell><TableCell>SKU</TableCell>
                        <TableCell><Hint text="ייצור + ניסיון">Total usage</Hint></TableCell>
                        <TableCell><Hint text="הכמות ש-Acronis מחייב עליה — השיא היומי בחודש">Production</Hint></TableCell>
                        <TableCell><Hint text="שימוש במצב ניסיון — לא מחויב">Trial</Hint></TableCell><TableCell>Quota</TableCell>
                        <TableCell>מחיר Acronis</TableCell><TableCell><Hint text={COST_RULE}>סכום Acronis</Hint></TableCell>
                        {sale && <><TableCell>מחיר ללקוח</TableCell><TableCell><Hint text={SALE_RULE}>סכום ללקוח</Hint></TableCell></>}
                        <TableCell>דוחות</TableCell>
                    </TableRow></TableHead>
                    <TableBody>{lines.map((d, i) => (
                        <TableRow key={i}>
                            <TableCell>{d.edition || '—'}</TableCell><TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{d.sku || '—'}</TableCell>
                            <TableCell><Ltr>{num(d.value)} {unit}</Ltr></TableCell><TableCell><Ltr bold>{num(d.production)}</Ltr></TableCell><TableCell><Ltr>{num(d.trial)}</Ltr></TableCell>
                            <TableCell><Ltr>{d.quota == null ? 'Unlimited' : num(d.quota)}</Ltr></TableCell>
                            <TableCell><Ltr>{price(d.price)}</Ltr></TableCell><TableCell><Ltr bold>{usd(d.amount)}</Ltr></TableCell>
                            {sale && <><TableCell><Ltr>{price(d.sale_price)}</Ltr></TableCell><TableCell><Ltr bold>{usd(d.sale_amount)}</Ltr></TableCell></>}
                            <TableCell><Tooltip title={`${d.first_day} – ${d.last_day}`}><span>{d.days}</span></Tooltip></TableCell>
                        </TableRow>
                    ))}</TableBody>
                </Table>
            </Paper>
            {!lines.some(d => d.sku) && <Alert severity="info" sx={{ py: 0 }}>למדד הזה אין SKU — Acronis לא מחייב עליו, ולכן אין לו מחיר וסכום.</Alert>}
            {parts.length > 0 && <>
                <Typography fontWeight={700}>לקוחות הקצה של השותף ({parts.length}) — כך Acronis מחייב</Typography>
                <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 360 }}>
                    <Table size="small" stickyHeader data-testid="acr-bill-parts">
                        <TableHead><TableRow><TableCell>לקוח</TableCell><TableCell>Edition</TableCell><TableCell>SKU</TableCell><TableCell>כמות (Production)</TableCell><TableCell>סכום Acronis</TableCell></TableRow></TableHead>
                        <TableBody>
                            {parts.map((p, i) => <TableRow key={i}><TableCell>{p.name}</TableCell><TableCell>{p.edition || '—'}</TableCell><TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{p.sku}</TableCell>
                                <TableCell><Ltr>{num(p.qty)}</Ltr></TableCell><TableCell><Ltr>{usd(p.amount)}</Ltr></TableCell></TableRow>)}
                            <TableRow sx={{ '& td': { fontWeight: 700 } }}><TableCell colSpan={3}>סה"כ</TableCell><TableCell><Ltr>{num(parts.reduce((s, p) => s + p.qty, 0))}</Ltr></TableCell>
                                <TableCell><Ltr>{usd(e?.amount)}</Ltr></TableCell></TableRow>
                        </TableBody>
                    </Table>
                </Paper>
                <Typography variant="caption" color="text.secondary">{COST_RULE} לכן הסכום של שותף יכול להיות שונה בסנטים מהכמות הכוללת שלו × המחיר.</Typography>
            </>}
        </InfoDialog>
    );
};

/** The report's money per metric */
const MoneyDialog: React.FC<{ rep: AcrUsageReport; open: boolean; onClose: () => void; skusOf: (col: string) => AcrMetricSku[] }> = ({ rep, open, onClose, skusOf }) => {
    const sale = rep.money?.sale_amount != null;
    return (
        <InfoDialog open={open} onClose={onClose} testid="acr-bill-money-dialog" title="סכום הדוח לפי מדד" subtitle={<>{rep.config.from} – {rep.config.to} · מחירי {rep.price_tier || '—'}</>}>
            <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>מדד</TableCell><TableCell>כמות</TableCell><TableCell>סכום Acronis</TableCell>{sale && <><TableCell>סכום ללקוחות</TableCell><TableCell>רווח</TableCell></>}</TableRow></TableHead>
                    <TableBody>
                        {rep.columns.map(c => {
                            const m = rep.money_totals?.[c.metric];
                            const p = m?.amount != null && m.sale_amount != null ? m.sale_amount - m.amount : null;
                            return (
                                <TableRow key={c.metric} sx={{ opacity: m?.amount == null ? 0.6 : 1 }}>
                                    <TableCell><MetricLabel metric={c.metric} skus={skusOf(c.metric)} tier={rep.price_tier} small /></TableCell>
                                    <TableCell><Ltr>{qty(rep.totals[c.metric])} {c.unit}</Ltr></TableCell><TableCell><Ltr>{usd(m?.amount)}</Ltr></TableCell>
                                    {sale && <><TableCell><Ltr>{usd(m?.sale_amount)}</Ltr></TableCell><TableCell><Ltr color={p != null && p < 0 ? 'error.main' : undefined}>{usd(p)}</Ltr></TableCell></>}
                                </TableRow>
                            );
                        })}
                        <TableRow sx={{ '& td': { fontWeight: 700, borderTop: 2 } }}><TableCell>סה"כ</TableCell><TableCell /><TableCell><Ltr>{usd(rep.money?.amount)}</Ltr></TableCell>
                            {sale && <><TableCell><Ltr>{usd(rep.money?.sale_amount)}</Ltr></TableCell>
                                <TableCell><Ltr>{usd(rep.money?.amount != null && rep.money.sale_amount != null ? rep.money.sale_amount - rep.money.amount : null)}</Ltr></TableCell></>}</TableRow>
                    </TableBody>
                </Table>
            </Paper>
            <Typography variant="caption" color="text.secondary">סכום Acronis: {COST_RULE}</Typography>
            {sale && <Typography variant="caption" color="text.secondary">סכום ללקוחות: {SALE_RULE}</Typography>}
            <Typography variant="caption" color="text.secondary">מדד בלי SKU לא מחויב, ולכן אין לו סכום. לסכום שווה לחשבונית של Acronis: חודש אחד, «מדדים לחיוב», רמת «לקוחות» או «הכול».</Typography>
        </InfoDialog>
    );
};
