/**
 * Acronis finance (backend services/acronis/finance.py, docs/acronis/FINANCE.md; permission acronis.finance):
 *   FinancePrices  — «SKU ועלויות»: Acronis's price list (every commitment tier), our sale price, uploads with a check first, versions
 *   Profitability  — «רווחיות לקוחות»: cost / revenue / profit of every direct customer and partner of a month, the commitment,
 *                    Per workload ↔ Per gigabyte, licensed machines without a backup, top 10; a side panel per customer
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer, FormControlLabel, IconButton,
    InputAdornment, LinearProgress, MenuItem, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TableSortLabel, TextField, Tooltip, Typography,
} from '@mui/material';
import { Close as CloseIcon, CloudUpload as UploadIcon, Delete as DeleteIcon, ExpandMore as MoreIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { Link } from 'react-router-dom';
import { api } from '../../api/client';
import type { AcrFinDetail, AcrFinOverview, AcrFinRow, AcrPricePreview, AcrPriceTable } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { dt } from './acrUtil';

const usd = (v?: number | null) => (v == null ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const price = (v?: number | null) => (v == null ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString('en-US', { maximumFractionDigits: 4 })}`);
const qty = (v?: number | null) => (v == null ? '—' : v.toLocaleString('en-US', { maximumFractionDigits: 2 }));
const pct = (v?: number | null) => (v == null ? '—' : `${v.toLocaleString('en-US', { maximumFractionDigits: 1 })}%`);
const Ltr: React.FC<{ children: React.ReactNode; bold?: boolean; color?: string }> = ({ children, bold, color }) =>
    <Box component="span" dir="ltr" sx={{ fontWeight: bold ? 700 : undefined, color, whiteSpace: 'nowrap' }}>{children}</Box>;
const MODEL: Record<string, string> = { WL: 'Per workload', GB: 'Per gigabyte', mixed: 'מעורב', solution: 'Solution-based', bundle: 'חבילה', other: '—' };
const KIND: Record<string, string> = { partner: 'שותף', customer: 'לקוח' };
const SOURCE: Record<string, string> = {
    report: 'דוח שימוש מ-Acronis (שימוש בייצור לחודש)', invoice: 'חשבונית Acronis', api: 'נתוני API עד היום — השיא עד עכשיו (לפחות)', none: 'אין נתונים',
};
const thisMonth = () => new Date().toISOString().slice(0, 7);

// ---------- «SKU ועלויות» ----------

const UploadDialog: React.FC<{ kind: 'cost' | 'sale' | null; onClose: (done: boolean) => void }> = ({ kind, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const ref = useRef<HTMLInputElement>(null);
    const [file, setFile] = useState<File | null>(null);
    const [month, setMonth] = useState<string>('');
    const [pv, setPv] = useState<AcrPricePreview | null>(null);
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState('');
    const check = async (f: File, m: string | null) => {
        setBusy(true); setErr('');
        try { const r = await api.acrFinPriceUpload(kind!, f, m, true); setPv(r); setMonth(r.month); } catch (e) { setPv(null); setErr(apiErrorText(e, 'הקובץ לא נקרא')); }
        setBusy(false);
    };
    const save = async () => {
        if (!file || !kind) return;
        setBusy(true);
        try {
            const r = await api.acrFinPriceUpload(kind, file, month || null, false);
            enqueueSnackbar(`${kind === 'cost' ? 'מחירון Acronis' : 'מחירים ללקוחות'} לחודש ${r.month} — ${r.rows} SKU`, { variant: 'success' });
            onClose(true);
        } catch (e) { setErr(apiErrorText(e, 'הטעינה נכשלה')); }
        setBusy(false);
    };
    const title = kind === 'cost' ? 'טעינת מחירון Acronis' : 'טעינת מחירים ללקוחות';
    return (
        <Dialog open={!!kind} onClose={() => onClose(false)} maxWidth="md" fullWidth>
            <DialogTitle>{title}</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }}>
                <Typography variant="body2" color="text.secondary">
                    {kind === 'cost'
                        ? 'קובץ Excel של Acronis עם העמודות SKU ו-Commitment (למשל 1292662_Acronis_10-2026.xlsx). שורה ריקה מתחת לכותרת עם הסכומים = הסף החודשי של כל דרגה.'
                        : 'דוח Billing של Acronis (expenses-report…xlsx): המחיר בעמודה «Unit cost» הוא המחיר ללקוחות ולשותפים. SKU שאין בקובץ שומר על המחיר הקודם.'}
                </Typography>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Button variant="outlined" startIcon={<UploadIcon />} onClick={() => ref.current?.click()} data-testid="acr-fin-pick">בחירת קובץ</Button>
                    <Typography variant="body2" dir={file ? 'ltr' : undefined}>{file?.name || 'לא נבחר קובץ'}</Typography>
                    <input ref={ref} type="file" hidden accept=".xlsx,.xlsm" data-testid="acr-fin-file"
                        onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) { setFile(f); check(f, null); } }} />
                    {pv && <TextField size="small" type="month" label="בתוקף מחודש" value={month} sx={{ width: 180 }}
                        onChange={e => { setMonth(e.target.value); if (file && e.target.value) check(file, e.target.value); }} InputLabelProps={{ shrink: true }} />}
                    {busy && <CircularProgress size={22} />}
                </Box>
                {err && <Alert severity="error">{err}</Alert>}
                {pv && (
                    <Box sx={{ display: 'grid', gap: 1 }} data-testid="acr-fin-preview">
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                            <Chip label={`${pv.rows} SKU בקובץ`} />
                            <Chip color="success" variant="outlined" label={`${pv.new.length} חדשים`} />
                            <Chip color="warning" variant="outlined" label={`${pv.changed.length} מחירים השתנו`} />
                            <Chip variant="outlined" label={`${pv.unchanged} ללא שינוי`} />
                            {pv.missing.length > 0 && <Chip color="default" variant="outlined" label={`${pv.missing.length} לא בקובץ (יסומנו, לא יימחקו)`} />}
                            {pv.tiers.map(t => <Chip key={t.key} variant="outlined" label={`${t.label}${t.threshold ? ` — סף ${usd(t.threshold)}` : ''}`} />)}
                        </Box>
                        {pv.replaces && <Alert severity="info">כבר יש מחירון לחודש {pv.month} — הוא יוחלף.</Alert>}
                        {!pv.current && <Alert severity="info">יש מחירון לחודש מאוחר יותר: הקובץ יתמחר רק את החודשים מ-{pv.month} עד אליו, המחירים הנוכחיים לא ישתנו.</Alert>}
                        {pv.conflicts > 0 && <Alert severity="warning">{pv.conflicts} SKU מופיעים בכמה גיליונות במחיר שונה — נלקח המחיר מהגיליון הראשון.</Alert>}
                        {pv.changed.length > 0 && (
                            <Paper variant="outlined" sx={{ maxHeight: 240, overflow: 'auto' }}>
                                <Table size="small"><TableBody>
                                    {pv.changed.slice(0, 60).map(c => (
                                        <TableRow key={c.sku}><TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{c.sku}</TableCell><TableCell sx={{ fontSize: 13 }}>{c.name}</TableCell>
                                            <TableCell dir="ltr">{typeof c.old === 'number' ? price(c.old) : Object.entries(c.old).map(([k, v]) => `${k} ${price(v)}`).join(' · ')}
                                                {' → '}{typeof c.new === 'number' ? price(c.new) : Object.entries(c.new).map(([k, v]) => `${k} ${price(v)}`).join(' · ')}</TableCell></TableRow>
                                    ))}
                                </TableBody></Table>
                            </Paper>
                        )}
                    </Box>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={() => onClose(false)}>ביטול</Button>
                <Button variant="contained" disabled={!pv || busy} onClick={save} data-testid="acr-fin-save">אישור וטעינה</Button>
            </DialogActions>
        </Dialog>
    );
};

export const FinancePrices: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<AcrPriceTable | null>(null);
    const [q, setQ] = useState('');
    const [onlyUsed, setOnlyUsed] = useState(false);
    const [up, setUp] = useState<'cost' | 'sale' | null>(null);
    const [showVersions, setShowVersions] = useState(false);
    const load = useCallback(() => api.acrFinPrices().then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const rows = useMemo(() => (d?.rows || []).filter(r => (!onlyUsed || r.in_use) && (!q || `${r.sku} ${r.name} ${r.category}`.toLowerCase().includes(q.toLowerCase()))), [d, q, onlyUsed]);
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const tiers = d.tiers.length ? d.tiers : (d.tier ? [{ key: d.tier, label: d.tier, threshold: null }] : []);
    const setSale = async (sku: string, text: string, old: number | null) => {
        const v = text.trim() === '' ? null : Number(text.replace(/[$,]/g, ''));
        if (v != null && (Number.isNaN(v) || v < 0)) { enqueueSnackbar('מחיר לא תקין', { variant: 'warning' }); return; }
        if (v === old) return;
        try { await api.acrFinSalePrice(sku, v); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא נשמר'), { variant: 'error' }); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                {canWrite && <Button variant="contained" startIcon={<UploadIcon />} onClick={() => setUp('cost')} data-testid="acr-fin-up-cost">טעינת מחירון Acronis</Button>}
                {canWrite && <Button variant="outlined" startIcon={<UploadIcon />} onClick={() => setUp('sale')} data-testid="acr-fin-up-sale">טעינת מחירים ללקוחות</Button>}
                <TextField select size="small" label="דרגת Commitment שלנו" value={d.tier || ''} disabled={!canWrite || !tiers.length} sx={{ minWidth: 200 }} data-testid="acr-fin-tier"
                    onChange={async e => { try { await api.acrFinSettings({ tier: e.target.value }); load(); } catch (er) { enqueueSnackbar(apiErrorText(er, 'לא נשמר'), { variant: 'error' }); } }}>
                    {tiers.map(t => <MenuItem key={t.key} value={t.key}>{t.label}{t.threshold ? ` (סף ${usd(t.threshold)} לחודש)` : ''}</MenuItem>)}
                </TextField>
                <Box sx={{ flex: 1 }} />
                <TextField size="small" placeholder="חיפוש SKU / שם…" value={q} onChange={e => setQ(e.target.value)}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <FormControlLabel control={<Switch checked={onlyUsed} onChange={e => setOnlyUsed(e.target.checked)} />} label="רק בשימוש" />
            </Box>
            {!d.rows.some(r => r.in_cost_list) && <Alert severity="info">עוד לא נטען מחירון Acronis — העלות מוצגת לפי החשבונית האחרונה. העלו את קובץ המחירון («טעינת מחירון Acronis»).</Alert>}
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small" data-testid="acr-fin-prices">
                    <TableHead><TableRow>
                        <TableCell>SKU</TableCell><TableCell>שם</TableCell><TableCell>מודל</TableCell><TableCell>G</TableCell>
                        {tiers.map(t => <TableCell key={t.key} sx={{ fontWeight: t.key === d.tier ? 700 : undefined }}>{t.label}</TableCell>)}
                        <TableCell>עלות שלנו</TableCell><TableCell>מחיר ללקוח</TableCell><TableCell>מרווח</TableCell><TableCell>חשבונית אחרונה</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {rows.map(r => (
                            <TableRow key={r.sku} hover sx={{ opacity: r.in_cost_list || r.in_use ? 1 : 0.6 }}>
                                <TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{r.sku}</TableCell>
                                <TableCell sx={{ fontSize: 13, maxWidth: 420 }}>{r.name}{!r.in_cost_list && r.prices && Object.keys(r.prices).length > 0 && <Chip size="small" label="לא במחירון האחרון" sx={{ ms: 1 }} />}</TableCell>
                                <TableCell sx={{ fontSize: 13 }}>{MODEL[r.model || ''] || '—'}</TableCell><TableCell>{r.dc_group || '—'}</TableCell>
                                {tiers.map(t => <TableCell key={t.key}><Ltr bold={t.key === d.tier}>{price(r.prices[t.key])}</Ltr></TableCell>)}
                                <TableCell><Ltr bold>{price(r.cost)}</Ltr></TableCell>
                                <TableCell sx={{ minWidth: 120 }}>{canWrite
                                    ? <TextField size="small" variant="standard" defaultValue={r.sale_price ?? ''} key={`${r.sku}:${r.sale_price}`} placeholder="—" inputProps={{ dir: 'ltr', 'aria-label': `מחיר ללקוח ${r.sku}` }}
                                        InputProps={{ startAdornment: <InputAdornment position="start">$</InputAdornment> }}
                                        onBlur={e => setSale(r.sku, e.target.value, r.sale_price)} onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); }} />
                                    : <Ltr>{price(r.sale_price)}</Ltr>}
                                    {r.sale_source === 'manual' && <Typography variant="caption" color="text.secondary" display="block">ידני</Typography>}</TableCell>
                                <TableCell><Ltr color={r.margin != null && r.margin < 0 ? 'error.main' : undefined}>{pct(r.margin)}</Ltr></TableCell>
                                <TableCell sx={{ fontSize: 13 }}>{r.last_invoice ? <><Ltr>{price(r.invoice_price)}</Ltr> · {r.last_invoice}</> : '—'}</TableCell>
                            </TableRow>
                        ))}
                        {!rows.length && <TableRow><TableCell colSpan={9 + tiers.length}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>אין SKU להצגה</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
            <Box>
                <Button size="small" onClick={() => setShowVersions(!showVersions)} endIcon={<MoreIcon sx={{ transform: showVersions ? 'rotate(180deg)' : 'none' }} />}>
                    גרסאות מחירון ({d.versions.length})
                </Button>
                <Collapse in={showVersions}>
                    <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto', mt: 1 }}>
                        <Table size="small" data-testid="acr-fin-versions"><TableHead><TableRow><TableCell>סוג</TableCell><TableCell>בתוקף מחודש</TableCell><TableCell>קובץ</TableCell><TableCell>SKU</TableCell><TableCell>הועלה</TableCell><TableCell /></TableRow></TableHead>
                            <TableBody>{d.versions.map(v => (
                                <TableRow key={v.id}>
                                    <TableCell><Chip size="small" variant="outlined" color={v.kind === 'cost' ? 'secondary' : 'primary'} label={v.kind === 'cost' ? 'מחירון Acronis' : 'מחירים ללקוחות'} /></TableCell>
                                    <TableCell>{v.month}</TableCell><TableCell sx={{ fontSize: 13 }}>{v.filename || 'עריכה ידנית'}</TableCell><TableCell>{v.rows}</TableCell>
                                    <TableCell>{dt(v.uploaded_at)} · {v.uploaded_by}</TableCell>
                                    <TableCell>{canWrite && <IconButton size="small" color="error" aria-label="מחיקה" onClick={async () => {
                                        if (window.confirm(`למחוק את ${v.kind === 'cost' ? 'מחירון Acronis' : 'המחירים ללקוחות'} לחודש ${v.month}?`)) { await api.acrFinVersionDelete(v.id); load(); }
                                    }}><DeleteIcon fontSize="small" /></IconButton>}</TableCell>
                                </TableRow>
                            ))}</TableBody></Table>
                    </Paper>
                </Collapse>
            </Box>
            <UploadDialog key={up || 'closed'} kind={up} onClose={done => { setUp(null); if (done) load(); }} />
        </Box>
    );
};

// ---------- «רווחיות לקוחות» ----------

const Tile: React.FC<{ label: string; value: React.ReactNode; hint?: React.ReactNode; color?: string; testid?: string }> = ({ label, value, hint, color, testid }) => (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, minWidth: 170, flex: '1 1 170px' }} data-testid={testid}>
        <Typography variant="caption" color="text.secondary">{label}</Typography>
        <Typography variant="h6" fontWeight={700} sx={{ color }}>{value}</Typography>
        {hint && <Typography variant="caption" color="text.secondary" component="div">{hint}</Typography>}
    </Paper>
);

type SortKey = 'name' | 'cost' | 'revenue' | 'profit' | 'margin' | 'profit_per_workload' | 'cost_per_gb' | 'no_backup' | 'model_gain';

export const Profitability: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [months, setMonths] = useState<string[]>([]);
    const [month, setMonth] = useState('');
    const [o, setO] = useState<AcrFinOverview | null>(null);
    const [tick, setTick] = useState(0);
    const [q, setQ] = useState('');
    const [sort, setSort] = useState<{ key: SortKey; dir: 'asc' | 'desc' }>({ key: 'revenue', dir: 'desc' });
    const [open, setOpen] = useState<string | null>(null);
    useEffect(() => {
        api.acrFinMonths().then(m => {
            setMonths(m);
            // the last closed month with data first (the current month is only «so far»)
            setMonth(m.find(x => x < thisMonth()) || m[0] || thisMonth());
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
    }, [enqueueSnackbar]);
    useEffect(() => {
        if (month) api.acrFinOverview(month).then(setO).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
    }, [month, tick, enqueueSnackbar]);
    const load = () => setTick(x => x + 1);
    const closeDrawer = useCallback(() => setOpen(null), []);
    const busy = !!month && o?.month !== month;
    const rows = useMemo(() => {
        const list = (o?.rows || []).filter(r => !q || `${r.name} ${r.company?.name || ''}`.toLowerCase().includes(q.toLowerCase()));
        // without our sale prices every revenue is 0 — sort by the cost instead
        const k: SortKey = sort.key === 'revenue' && !o?.pricing.sale_list ? 'cost' : sort.key;
        return [...list].sort((a, b) => {
            const va = a[k], vb = b[k];
            const c = typeof va === 'string' || typeof vb === 'string' ? String(va ?? '').localeCompare(String(vb ?? '')) : (Number(va ?? -Infinity) - Number(vb ?? -Infinity));
            return sort.dir === 'asc' ? c : -c;
        });
    }, [o, q, sort]);
    const top = useMemo(() => [...(o?.rows || [])].sort((a, b) => b.profit - a.profit).slice(0, 10), [o]);
    const losing = useMemo(() => (o?.rows || []).filter(r => r.profit < 0).sort((a, b) => a.profit - b.profit).slice(0, 10), [o]);
    const head = (key: SortKey, label: string, hint?: string) => (
        <TableCell sortDirection={sort.key === key ? sort.dir : false}>
            <Tooltip title={hint || ''}><TableSortLabel active={sort.key === key} direction={sort.key === key ? sort.dir : 'desc'}
                onClick={() => setSort(s => ({ key, dir: s.key === key && s.dir === 'desc' ? 'asc' : 'desc' }))}>{label}</TableSortLabel></Tooltip>
        </TableCell>
    );
    const t = o?.totals;
    const c = o?.commitment;
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <TextField select size="small" label="חודש" value={month} onChange={e => setMonth(e.target.value)} sx={{ minWidth: 160 }} data-testid="acr-fin-month">
                    {months.map(m => <MenuItem key={m} value={m}>{m}{m === thisMonth() ? ' (עד היום)' : ''}</MenuItem>)}
                </TextField>
                {o && <Chip variant="outlined" label={`מקור הכמויות: ${SOURCE[o.source]}`} />}
                {o?.invoiced && <Chip color="success" variant="outlined" label="העלות לפי חשבונית Acronis" />}
                {o?.pricing.tier && <Chip variant="outlined" label={`מחירי ${o.pricing.tier}${o.pricing.cost_list ? ` · מחירון ${o.pricing.cost_list.month}` : ''}`} />}
                {busy && <CircularProgress size={22} />}
                <Box sx={{ flex: 1 }} />
                {canWrite && o && <TextField size="small" type="number" label="ללא גיבוי — ימים" defaultValue={o.settings.no_backup_days} sx={{ width: 150 }} key={o.settings.no_backup_days}
                    onBlur={async e => { const v = Number(e.target.value); if (v && v !== o.settings.no_backup_days) { await api.acrFinSettings({ no_backup_days: v }); load(); } }} />}
            </Box>
            {o && !o.pricing.cost_list && <Alert severity="warning">לא נטען מחירון Acronis — העלות מחושבת לפי המחיר בחשבונית האחרונה. טענו אותו בלשונית «SKU ועלויות».</Alert>}
            {o && !o.pricing.sale_list && <Alert severity="warning">לא נטענו מחירים ללקוחות — ההכנסה לא מחושבת. טענו את דוח ה-Billing של Acronis בלשונית «SKU ועלויות».</Alert>}
            {o && o.missing_prices.length > 0 && (
                <Alert severity="warning" data-testid="acr-fin-missing">חסר מחיר ל-SKU בשימוש: <Box component="span" dir="ltr" sx={{ wordBreak: 'break-word' }}>{o.missing_prices.join(', ')}</Box> — השורות שלהם לא נספרו בעלות / בהכנסה. הוסיפו מחיר ב«SKU ועלויות».</Alert>
            )}
            {t && (
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                    <Tile testid="acr-fin-cost" label="עלות Acronis" value={<Ltr>{usd(t.cost)}</Ltr>} hint={o?.invoiced && t.cost !== t.cost_estimate ? <>לפי המחירון: <Ltr>{usd(t.cost_estimate)}</Ltr></> : undefined} />
                    <Tile testid="acr-fin-revenue" label="הכנסה מלקוחות ושותפים" value={<Ltr>{usd(t.revenue)}</Ltr>} />
                    <Tile testid="acr-fin-profit" label="רווח" value={<Ltr>{usd(t.profit)}</Ltr>} hint={`מרווח ${pct(t.margin)}`} color={t.profit < 0 ? 'error.main' : 'success.main'} />
                    {o?.forecast && o.month === thisMonth() && o.source !== 'api' && <Tile label="החודש הנוכחי עד היום" value={<Ltr>{usd(o.forecast.cost)}</Ltr>} hint="עלות לפי השיא עד עכשיו — החודש יעלה לפחות כך" />}
                    {o?.source === 'api' && <Tile label="צפי לחודש (לפחות)" value={<Ltr>{usd(t.cost)}</Ltr>} hint="Acronis גובה לפי השיא היומי — ירידה בהמשך החודש לא מוחקת שיא" />}
                    <Tile testid="acr-fin-nobackup" label="רישיונות ללא גיבוי" value={`${t.no_backup}`} hint={<>עולים <Ltr>{usd(t.no_backup_cost)}</Ltr> בחודש · {o?.settings.no_backup_days} ימים ומעלה, נכון להיום</>} color={t.no_backup ? 'warning.main' : undefined} />
                    <Tile label="חיסכון אפשרי בהחלפת מודל" value={<Ltr>{usd(t.model_gain)}</Ltr>} hint="Per workload ↔ Per gigabyte, בעלות שלנו" />
                </Box>
            )}
            {c && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="acr-fin-commitment">
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'baseline', flexWrap: 'wrap' }}>
                        <Typography fontWeight={700}>Commitment</Typography>
                        <Typography variant="body2">אנחנו ב-{c.label}{c.threshold ? <> (סף <Ltr>{usd(c.threshold)}</Ltr>)</> : ''} · הוצאה החודש <Ltr bold>{usd(c.spend)}</Ltr></Typography>
                        {c.below_threshold && <Chip size="small" color="info" variant="outlined" label="מתחת לסף — Acronis לא גובה את ההפרש" />}
                    </Box>
                    {c.next && <>
                        <LinearProgress variant="determinate" value={Math.min(100, c.next.progress || 0)} sx={{ my: 1, height: 8, borderRadius: 4 }} />
                        <Typography variant="body2" color="text.secondary">
                            עד {c.next.label} (<Ltr>{usd(c.next.threshold)}</Ltr>) חסרים <Ltr bold>{usd(c.next.gap)}</Ltr> · {pct(c.next.progress)} ·
                            באותה כמות, מחירי {c.next.tier} היו חוסכים <Ltr bold>{usd(c.next.saving)}</Ltr> בחודש
                        </Typography>
                    </>}
                </Paper>
            )}
            {o && o.rows.length > 0 && o.pricing.sale_list && (
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    {[{ title: '10 הרווחיים ביותר', list: top, id: 'top' }, { title: 'בהפסד', list: losing, id: 'loss' }].map(b => (
                        <Paper key={b.id} variant="outlined" sx={{ p: 1.5, borderRadius: 3 }} data-testid={`acr-fin-${b.id}`}>
                            <Typography fontWeight={700} sx={{ mb: 0.5 }}>{b.title}</Typography>
                            {b.list.length ? b.list.map((r, i) => (
                                <Box key={r.name} sx={{ display: 'flex', gap: 1, py: 0.25, cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }} onClick={() => setOpen(r.name)}>
                                    <Typography variant="body2" color="text.secondary" sx={{ width: 22 }}>{i + 1}.</Typography>
                                    <Typography variant="body2" sx={{ flex: 1 }}>{r.name}</Typography>
                                    <Typography variant="body2"><Ltr color={r.profit < 0 ? 'error.main' : undefined}>{usd(r.profit)}</Ltr></Typography>
                                    <Typography variant="body2" color="text.secondary" sx={{ width: 60, textAlign: 'end' }}><Ltr>{pct(r.margin)}</Ltr></Typography>
                                </Box>
                            )) : <Typography variant="body2" color="text.secondary">{b.id === 'loss' ? 'אין לקוחות או שותפים בהפסד' : '—'}</Typography>}
                        </Paper>
                    ))}
                </Box>
            )}
            {o && (
                <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                    <Box sx={{ p: 1.5, display: 'flex', gap: 1, alignItems: 'center' }}>
                        <Typography fontWeight={700} sx={{ flex: 1 }}>לקוחות ושותפים ({rows.length})</Typography>
                        <TextField size="small" placeholder="חיפוש…" value={q} onChange={e => setQ(e.target.value)}
                            InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    </Box>
                    <Table size="small" data-testid="acr-fin-table">
                        <TableHead><TableRow>
                            {head('name', 'לקוח / שותף')}<TableCell>מודל</TableCell>
                            {head('cost', 'עלות', 'מה Acronis גובה מאיתנו עליו')}{head('revenue', 'הכנסה', 'כמות × המחיר ללקוח')}{head('profit', 'רווח')}{head('margin', 'מרווח')}
                            {head('profit_per_workload', 'רווח לעומס', 'רווח לשרת / מכונה / תחנה מוגנים')}{head('cost_per_gb', 'עלות ל-GB', 'עלות האחסון בענן ל-GB (Class 2)')}
                            {head('model_gain', 'חיסכון במודל', 'כמה נחסוך בעלות אם נעבור למודל השני')}{head('no_backup', 'ללא גיבוי')}
                        </TableRow></TableHead>
                        <TableBody>
                            {rows.map(r => <FinRow key={r.name} r={r} sales={!!o.pricing.sale_list} onOpen={() => setOpen(r.name)} />)}
                            {!rows.length && <TableRow><TableCell colSpan={10}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>
                                אין נתונים לחודש הזה — טענו דוח שימוש מ-Acronis («קבצים מ-Acronis» ← «טעינה מ-Acronis») או חשבונית.</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Paper>
            )}
            <FinanceDrawer month={month} name={open} onClose={closeDrawer} />
        </Box>
    );
};

const FinRow: React.FC<{ r: AcrFinRow; sales: boolean; onOpen: () => void }> = ({ r, sales, onOpen }) => (
    <TableRow hover sx={{ cursor: 'pointer' }} onClick={onOpen} data-testid="acr-fin-row">
        <TableCell>
            <Typography variant="body2" fontWeight={600}>{r.name}</Typography>
            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                {r.kind && <Chip size="small" variant="outlined" label={KIND[r.kind] || r.kind} />}
                {r.company?.name && <Chip size="small" label={r.company.name} />}
                {(r.missing_cost.length > 0 || (sales && r.missing_sale.length > 0)) && <Chip size="small" color="warning" variant="outlined" label="חסר מחיר" />}
            </Box>
        </TableCell>
        <TableCell sx={{ fontSize: 13 }}>{r.model ? MODEL[r.model] : '—'}{r.model_gain > 0 && r.best_model ? <Typography variant="caption" color="warning.main" display="block">משתלם: {MODEL[r.best_model]}</Typography> : null}</TableCell>
        <TableCell><Ltr>{usd(r.cost)}</Ltr>{r.cost_invoice != null && <Typography variant="caption" color="text.secondary" display="block">חשבונית</Typography>}</TableCell>
        <TableCell><Ltr>{usd(r.revenue)}</Ltr></TableCell>
        <TableCell><Ltr bold color={r.profit < 0 ? 'error.main' : undefined}>{usd(r.profit)}</Ltr></TableCell>
        <TableCell><Ltr>{pct(r.margin)}</Ltr></TableCell>
        <TableCell><Ltr>{usd(r.profit_per_workload)}</Ltr></TableCell>
        <TableCell><Ltr>{price(r.cost_per_gb)}</Ltr></TableCell>
        <TableCell>{r.model_gain > 0 ? <Ltr color="warning.main">{usd(r.model_gain)}</Ltr> : '—'}</TableCell>
        <TableCell>{r.no_backup ? <Tooltip title={`עולים ${usd(r.no_backup_cost)} בחודש`}><Chip size="small" color="warning" label={r.no_backup} /></Tooltip> : '—'}</TableCell>
    </TableRow>
);

const ModelSide: React.FC<{ title: string; side: NonNullable<AcrFinDetail['comparison']>['WL']; current: boolean; cheaper: boolean }> = ({ title, side, current, cheaper }) => (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, borderColor: cheaper ? 'success.main' : undefined }}>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
            <Typography fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>
            {current && <Chip size="small" label="המודל הנוכחי" />}
            {cheaper && <Chip size="small" color="success" label="זול יותר לנו" />}
        </Box>
        <Table size="small"><TableBody>
            {side.lines.map((l, i) => (
                <TableRow key={i}>
                    <TableCell sx={{ fontSize: 13 }}>{l.label}{l.sku && <Typography variant="caption" color="text.secondary" display="block" dir="ltr">{l.sku}</Typography>}</TableCell>
                    <TableCell><Ltr>{qty(l.qty)}</Ltr></TableCell>
                    <TableCell>{l.free ? <Typography variant="caption" color="text.secondary">כלול</Typography> : <Ltr>{usd(l.cost)}</Ltr>}</TableCell>
                    <TableCell>{l.free ? '' : <Ltr>{usd(l.revenue)}</Ltr>}</TableCell>
                </TableRow>
            ))}
            <TableRow><TableCell sx={{ fontWeight: 700 }}>סה"כ</TableCell><TableCell /><TableCell><Ltr bold>{usd(side.cost)}</Ltr></TableCell><TableCell><Ltr bold>{usd(side.revenue)}</Ltr></TableCell></TableRow>
        </TableBody></Table>
        <Typography variant="body2" sx={{ mt: 1 }}>רווח: <Ltr bold color={side.profit < 0 ? 'error.main' : undefined}>{usd(side.profit)}</Ltr></Typography>
        {side.missing.length > 0 && <Typography variant="caption" color="warning.main" sx={{ wordBreak: 'break-word' }}>חסר מחיר: <span dir="ltr">{side.missing.join(', ')}</span></Typography>}
    </Paper>
);

const FinanceDrawer: React.FC<{ month: string; name: string | null; onClose: () => void }> = props => <FinanceDrawerInner key={`${props.month}:${props.name || ''}`} {...props} />;

const FinanceDrawerInner: React.FC<{ month: string; name: string | null; onClose: () => void }> = ({ month, name, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<AcrFinDetail | null>(null);
    useEffect(() => {
        if (name) api.acrFinCustomer(month, name).then(setD).catch(e => { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); onClose(); });
    }, [month, name, enqueueSnackbar, onClose]);
    const cmp = d?.comparison;
    return (
        <Drawer anchor="left" open={!!name} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 900 } } }}>
            <Box sx={{ p: 2, display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }} data-testid="acr-fin-drawer">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="h6" fontWeight={700}>{name}</Typography>
                        <Typography variant="body2" color="text.secondary">{month}{d?.kind ? ` · ${KIND[d.kind] || d.kind}` : ''}{d ? ` · ${SOURCE[d.source] || d.source}` : ''}</Typography>
                    </Box>
                    {d?.company?.id && <Button size="small" component={Link} to={`/portfolio/${d.company.id}/home`}>תיק לקוח: {d.company.name}</Button>}
                    <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                </Box>
                {!d ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <>
                    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                        <Tile label="עלות" value={<Ltr>{usd(d.cost)}</Ltr>} hint={d.cost_invoice != null ? <>חשבונית · לפי המחירון <Ltr>{usd(d.cost_estimate)}</Ltr></> : 'לפי המחירון'} />
                        <Tile label="הכנסה" value={<Ltr>{usd(d.revenue)}</Ltr>} />
                        <Tile label="רווח" value={<Ltr>{usd(d.profit)}</Ltr>} hint={`מרווח ${pct(d.margin)}`} color={d.profit < 0 ? 'error.main' : 'success.main'} />
                        <Tile label="רווח לעומס" value={<Ltr>{usd(d.profit_per_workload)}</Ltr>} hint={`${qty(d.usage.workloads)} שרתים / מכונות / תחנות`} />
                        <Tile label="עלות ל-GB בענן" value={<Ltr>{price(d.cost_per_gb)}</Ltr>} hint={<>Class 2: <Ltr>{qty(d.usage.class2_gb)}</Ltr> GB</>} />
                    </Box>

                    <Typography fontWeight={700}>פירוט לפי SKU</Typography>
                    <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                        <Table size="small" data-testid="acr-fin-lines">
                            <TableHead><TableRow><TableCell>SKU</TableCell><TableCell>שם</TableCell><TableCell>כמות</TableCell><TableCell>מחיר Acronis</TableCell><TableCell>עלות</TableCell><TableCell>מחיר ללקוח</TableCell><TableCell>הכנסה</TableCell><TableCell>רווח</TableCell></TableRow></TableHead>
                            <TableBody>{d.lines.map(l => (
                                <TableRow key={l.sku} sx={{ opacity: l.billed ? 1 : 0.6 }}>
                                    <TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{l.sku}</TableCell>
                                    <TableCell sx={{ fontSize: 13 }}>{l.name}{!l.billed && <Typography variant="caption" color="text.secondary" display="block">Acronis לא גובה עליו</Typography>}</TableCell>
                                    <TableCell><Ltr>{qty(l.qty)}</Ltr></TableCell><TableCell><Ltr>{price(l.cost_price)}</Ltr></TableCell><TableCell><Ltr>{usd(l.cost)}</Ltr></TableCell>
                                    <TableCell><Ltr>{price(l.sale_price)}</Ltr></TableCell><TableCell><Ltr>{usd(l.revenue)}</Ltr></TableCell>
                                    <TableCell><Ltr color={(l.profit ?? 0) < 0 ? 'error.main' : undefined}>{usd(l.profit)}</Ltr></TableCell>
                                </TableRow>
                            ))}</TableBody>
                        </Table>
                    </Paper>

                    <Divider />
                    <Typography fontWeight={700}>Per workload מול Per gigabyte — שירות הגיבוי</Typography>
                    {cmp ? <>
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }} data-testid="acr-fin-models">
                            <ModelSide title="Per workload" side={cmp.WL} current={cmp.current === 'WL'} cheaper={cmp.cheaper === 'WL'} />
                            <ModelSide title="Per gigabyte" side={cmp.GB} current={cmp.current === 'GB'} cheaper={cmp.cheaper === 'GB'} />
                        </Box>
                        <Alert severity={cmp.current && cmp.current !== 'mixed' && cmp.current !== cmp.cheaper ? 'warning' : 'info'}>
                            {cmp.current && cmp.current !== 'mixed' && cmp.current !== cmp.cheaper
                                ? <>מעבר ל-{MODEL[cmp.cheaper]} יחסוך לנו <Ltr bold>{usd(cmp.saving)}</Ltr> בחודש. </>
                                : <>ההפרש בעלות בין המודלים: <Ltr bold>{usd(cmp.saving)}</Ltr>. </>}
                            ללקוח זול יותר: {MODEL[cmp.customer_cheaper]} · רווח גבוה יותר לנו: {MODEL[cmp.more_profit]}.
                            {' '}ההשוואה כוללת רק את שירות הגיבוי (עומסים, אחסון בענן Class 2, אחסון מקומי); שאר השירותים (Email Security, Microsoft 365, DR…) עולים אותו דבר בשני המודלים.
                            {cmp.solution_based && ' חלק מהשימוש הוא Solution-based — הוא לא נכלל בהשוואה.'}
                            {' '}החלפת המודל נעשית ב-Acronis בלבד — הפורטל לא משנה דבר.
                        </Alert>
                    </> : <Typography variant="body2" color="text.secondary">אין לו שירות גיבוי במודל Per workload / Per gigabyte.</Typography>}

                    <Divider />
                    <Typography fontWeight={700}>שימוש</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        {Object.entries(d.usage.counts).map(([k, v]) => <Chip key={k} variant="outlined" label={`${k}: ${qty(v)}`} />)}
                        <Chip variant="outlined" label={`Cloud: ${qty(d.usage.cloud_gb)} GB`} />
                        <Chip variant="outlined" label={`Local: ${qty(d.usage.local_gb)} GB`} />
                    </Box>

                    {d.devices_no_backup.length > 0 && <>
                        <Typography fontWeight={700}>רישיונות ללא גיבוי ({d.devices_no_backup.length}) — עולים <Ltr>{usd(d.no_backup_cost)}</Ltr> בחודש</Typography>
                        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                            <Table size="small" data-testid="acr-fin-nobackup-list"><TableBody>{d.devices_no_backup.map(x => (
                                <TableRow key={x.resource_id}><TableCell>{x.name}</TableCell><TableCell sx={{ fontSize: 13 }}>{x.kind}</TableCell>
                                    <TableCell>{x.last_success ? `גיבוי מוצלח אחרון: ${dt(x.last_success)}` : 'אין גיבוי מוצלח'}</TableCell></TableRow>
                            ))}</TableBody></Table>
                        </Paper>
                    </>}

                    {d.history.length > 0 && <>
                        <Divider />
                        <Typography fontWeight={700}>היסטוריה</Typography>
                        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                            <Table size="small" data-testid="acr-fin-history">
                                <TableHead><TableRow><TableCell>חודש</TableCell><TableCell>עלות</TableCell><TableCell>הכנסה</TableCell><TableCell>רווח</TableCell><TableCell>עומסים</TableCell><TableCell>ענן Class 2 (GB)</TableCell><TableCell>מקומי (GB)</TableCell></TableRow></TableHead>
                                <TableBody>{d.history.map(h => (
                                    <TableRow key={h.month}><TableCell>{h.month}</TableCell><TableCell><Ltr>{usd(h.cost)}</Ltr></TableCell><TableCell><Ltr>{usd(h.revenue)}</Ltr></TableCell>
                                        <TableCell><Ltr color={h.profit < 0 ? 'error.main' : undefined}>{usd(h.profit)}</Ltr></TableCell><TableCell>{qty(h.workloads)}</TableCell>
                                        <TableCell><Ltr>{qty(h.class2_gb)}</Ltr></TableCell><TableCell><Ltr>{qty(h.local_gb)}</Ltr></TableCell></TableRow>
                                ))}</TableBody>
                            </Table>
                        </Paper>
                        <Typography variant="caption" color="text.secondary">המחירים של כל חודש — לפי המחירון שהיה בתוקף בו; החודשים לפני המחירון הראשון — לפי המחירון הראשון.</Typography>
                    </>}
                    {d.forecast && (
                        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3 }} data-testid="acr-fin-forecast">
                            <Typography fontWeight={700}>צפי אחסון בענן</Typography>
                            <Typography variant="body2" color="text.secondary">
                                לפי {d.forecast.points} חודשים ({d.forecast.from_month} – {d.forecast.to_month}): <Ltr>{d.forecast.slope_gb_per_month >= 0 ? '+' : ''}{qty(d.forecast.slope_gb_per_month)}</Ltr> GB בחודש
                            </Typography>
                            <Table size="small"><TableBody>
                                {['3', '6', '12'].map(k => (
                                    <TableRow key={k}><TableCell>בעוד {k} חודשים</TableCell><TableCell><Ltr>{qty(d.forecast!.class2_gb[k])} GB</Ltr></TableCell>
                                        <TableCell>עלות נוספת בחודש: <Ltr>{usd(d.forecast!.extra_cost[k])}</Ltr></TableCell></TableRow>
                                ))}
                            </TableBody></Table>
                        </Paper>
                    )}
                </>}
            </Box>
        </Drawer>
    );
};
