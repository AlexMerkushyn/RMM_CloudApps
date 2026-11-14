/**
 * Acronis finance (backend services/acronis/finance.py, docs/acronis/FINANCE.md; permission acronis.finance):
 *   FinancePrices  — «SKU ועלויות»: Acronis's price list (every commitment tier), our sale price, uploads with a check first, versions
 *   Profitability  — «רווחיות לקוחות»: cost / revenue / profit of every direct customer and partner of a month, the commitment,
 *                    Per workload ↔ Per gigabyte, licensed machines without a backup, top 10; a side panel per customer
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Box, Button, ButtonBase, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer, FormControlLabel, IconButton,
    InputAdornment, LinearProgress, MenuItem, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TableSortLabel, TextField, Tooltip, Typography,
} from '@mui/material';
import { Close as CloseIcon, CloudUpload as UploadIcon, Delete as DeleteIcon, ExpandMore as MoreIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { Link } from 'react-router-dom';
import { api } from '../../api/client';
import type { AcrFinDetail, AcrFinOverview, AcrFinRow, AcrPricePreview, AcrPriceTable } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { dt } from './acrUtil';
import { BillChip, Hint, Ltr, MetricTip, SkuChip } from './acrFinUi';
import { COST_RULE, MODEL, SALE_RULE, pct, price, qty, usd } from './acrFinText';
import { DevicesTable, FinanceDialog, ReconcileView, type FinDialogKind } from './AcrFinanceDialogs';

const KIND: Record<string, string> = { partner: 'שותף', customer: 'לקוח' };
const SOURCE: Record<string, string> = {
    report: 'דוח שימוש מ-Acronis (שימוש בייצור לחודש)', invoice: 'חשבונית Acronis', api: 'נתוני API עד היום — השיא עד עכשיו (לפחות)', none: 'אין נתונים',
};
const SOURCE_HINT: Record<string, string> = {
    report: 'הכמויות הן ה-Production usage של דוח השימוש החודשי שנטען מ-Acronis — השיא היומי של כל לקוח בחודש, מה ש-Acronis מחייב עליו',
    invoice: 'לחודש הזה אין דוח שימוש מ-Acronis — הכמויות והעלות נלקחו מהחשבונית של Acronis',
    api: 'החודש עוד לא נסגר: הכמויות הן השיא היומי של כל לקוח עד היום, מהסנכרון היומי. הסכום הסופי יהיה לפחות כזה',
    none: 'אין דוח שימוש, חשבונית או נתוני API לחודש הזה',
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
            enqueueSnackbar(`${kind === 'cost' ? 'מחירון Acronis' : 'מחירים ללקוחות'} לחודש ${r.month} — ${r.rows} SKU${r.invoice ? ` · נטענה גם החשבונית (${r.invoice.rows} שורות)` : ''}`, { variant: 'success' });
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
                        {pv.invoice && <Alert severity="success" data-testid="acr-fin-preview-invoice">הקובץ כולל גם את החשבונית של Acronis{pv.invoice.date ? ` מ-${pv.invoice.date}` : ''} ({pv.invoice.rows} שורות, <span dir="ltr">{usd(pv.invoice.total)}</span>) —
                            היא תיטען יחד עם המחירון: העלות של החודש תהיה לפי החשבונית, וב«רווחיות לקוחות» תופיע ההתאמה מול דוח השימוש.</Alert>}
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
                <Tooltip title="רק SKU שמופיעים בדוחות השימוש או בחשבוניות שלנו"><FormControlLabel control={<Switch checked={onlyUsed} onChange={e => setOnlyUsed(e.target.checked)} />} label="רק בשימוש" /></Tooltip>
            </Box>
            {!d.rows.some(r => r.in_cost_list) && <Alert severity="info">עוד לא נטען מחירון Acronis — העלות מוצגת לפי החשבונית האחרונה. העלו את קובץ המחירון («טעינת מחירון Acronis»).</Alert>}
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small" data-testid="acr-fin-prices">
                    <TableHead><TableRow>
                        <TableCell><Hint text="קוד המוצר של Acronis. כך מופיע בדוח השימוש, בחשבונית ובדוח ה-Billing">SKU</Hint></TableCell><TableCell>שם</TableCell>
                        <TableCell><Hint text="לאיזה מודל שייך ה-SKU: Per workload, Per gigabyte, Solution-based או חבילה">מודל</Hint></TableCell>
                        <TableCell><Hint text="קבוצת מרכזי הנתונים של המחיר (DC group): G1, G2 או All">G</Hint></TableCell>
                        {tiers.map(t => <TableCell key={t.key} sx={{ fontWeight: t.key === d.tier ? 700 : undefined }}>
                            <Hint text={`המחיר ליחידה בדרגה ${t.label}${t.threshold ? ` (התחייבות של ${usd(t.threshold)} לחודש)` : ''}${t.key === d.tier ? ' — הדרגה שלנו' : ''}`}>{t.label}</Hint></TableCell>)}
                        <TableCell><Hint text="מה שאנחנו משלמים ל-Acronis ליחידה: המחיר בדרגה שלנו; בלי מחירון — המחיר בחשבונית האחרונה">עלות שלנו</Hint></TableCell>
                        <TableCell><Hint text="המחיר ללקוחות ולשותפים ליחידה, בדולר בלי מע״מ. מגיע מדוח ה-Billing של Acronis («Unit cost») או מהקלדה כאן">מחיר ללקוח</Hint></TableCell>
                        <TableCell><Hint text="(מחיר ללקוח − עלות שלנו) חלקי המחיר ללקוח">מרווח</Hint></TableCell>
                        <TableCell><Hint text="המחיר והתאריך של החשבונית האחרונה של Acronis שבה הופיע ה-SKU">חשבונית אחרונה</Hint></TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {rows.map(r => (
                            <TableRow key={r.sku} hover sx={{ opacity: r.in_cost_list || r.in_use ? 1 : 0.6 }}>
                                <TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{r.sku}</TableCell>
                                <TableCell sx={{ fontSize: 13, maxWidth: 420 }}>{r.name}
                                    {r.in_use && r.cost == null && <Tooltip title="ה-SKU מופיע בדוחות השימוש, אבל הוא לא במחירון ולא בחשבוניות — Acronis לא גובה עליו"><Chip size="small" variant="outlined" label="ללא חיוב" sx={{ ms: 1 }} /></Tooltip>}
                                    {!r.in_cost_list && r.prices && Object.keys(r.prices).length > 0 && <Chip size="small" label="לא במחירון האחרון" sx={{ ms: 1 }} />}</TableCell>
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

/** A figure of the page: hovering explains it, clicking opens what stands behind it */
const Tile: React.FC<{ label: string; value: React.ReactNode; tip: React.ReactNode; hint?: React.ReactNode; color?: string; testid?: string; onClick?: () => void }> =
    ({ label, value, tip, hint, color, testid, onClick }) => (
        <Paper variant="outlined" component={onClick ? ButtonBase : 'div'} onClick={onClick} data-testid={testid}
            sx={{ p: 1.5, borderRadius: 3, minWidth: 170, flex: '1 1 170px', display: 'block', textAlign: 'start', '&:hover': onClick ? { borderColor: 'primary.main', bgcolor: 'action.hover' } : undefined }}>
            <Typography variant="caption" color="text.secondary" component="div"><Hint text={<>{tip}{onClick ? ' לחיצה — פירוט.' : ''}</>} icon>{label}</Hint></Typography>
            <Typography variant="h6" fontWeight={700} sx={{ color }}>{value}</Typography>
            {hint && <Typography variant="caption" color="text.secondary" component="div">{hint}</Typography>}
        </Paper>
    );

type SortKey = 'name' | 'cost' | 'revenue' | 'profit' | 'margin' | 'profit_per_workload' | 'cost_per_gb' | 'no_backup' | 'model_gain';
const TIPS = {
    cost: `מה Acronis גובה מאיתנו. כשהועלתה חשבונית של החודש — הסכום שבחשבונית; אחרת — מדוח השימוש והמחירון. ${COST_RULE}`,
    revenue: `מה שאנחנו גובים מהלקוחות ומהשותפים. ${SALE_RULE}`,
    profit: 'הכנסה פחות עלות Acronis. המרווח = הרווח חלקי ההכנסה.',
    margin: 'הרווח חלקי ההכנסה',
    ppw: 'הרווח חלקי מספר השרתים, המכונות הווירטואליות והתחנות המוגנים',
    cpg: 'עלות האחסון בענן (Class 2) חלקי מספר ה-GB — כמה עולה לנו GB אצל הלקוח הזה',
    model: 'כמה היינו חוסכים בעלות Acronis בחודש, אם לקוחות שהמודל השני (Per workload ↔ Per gigabyte) זול להם יותר היו עוברים אליו. על שירות הגיבוי בלבד.',
    nobackup: 'מכונות שיש להן רישיון גיבוי (ולכן מחויבות) אבל אין להן גיבוי מוצלח מספר ימים. המצב נכון להיום, לא לחודש שנבחר.',
    reconcile: 'השוואה של החישוב שלנו (דוח השימוש × המחירון) לחשבונית של Acronis, שורה מול שורה.',
};

export const Profitability: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [months, setMonths] = useState<string[]>([]);
    const [month, setMonth] = useState('');
    const [o, setO] = useState<AcrFinOverview | null>(null);
    const [tick, setTick] = useState(0);
    const [q, setQ] = useState('');
    const [sort, setSort] = useState<{ key: SortKey; dir: 'asc' | 'desc' }>({ key: 'revenue', dir: 'desc' });
    const [open, setOpen] = useState<string | null>(null);
    const [dlg, setDlg] = useState<{ kind: FinDialogKind; customer?: string | null }>({ kind: null });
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
    const closeDlg = useCallback(() => setDlg({ kind: null }), []);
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
    const head = (key: SortKey, label: string, hint: string) => (
        <TableCell sortDirection={sort.key === key ? sort.dir : false}>
            <Hint text={hint}><TableSortLabel active={sort.key === key} direction={sort.key === key ? sort.dir : 'desc'}
                onClick={() => setSort(s => ({ key, dir: s.key === key && s.dir === 'desc' ? 'asc' : 'desc' }))}>{label}</TableSortLabel></Hint>
        </TableCell>
    );
    const t = o?.totals;
    const c = o?.commitment;
    const rec = o?.reconcile;
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <TextField select size="small" label="חודש" value={month} onChange={e => setMonth(e.target.value)} sx={{ minWidth: 160 }} data-testid="acr-fin-month">
                    {months.map(m => <MenuItem key={m} value={m}>{m}{m === thisMonth() ? ' (עד היום)' : ''}</MenuItem>)}
                </TextField>
                {o && <Tooltip title={SOURCE_HINT[o.source]}><Chip variant="outlined" label={`מקור הכמויות: ${SOURCE[o.source]}`} /></Tooltip>}
                {o?.invoiced && <Tooltip title="לחודש הזה הועלתה חשבונית של Acronis — העלות של כל לקוח היא הסכום שבחשבונית"><Chip color="success" variant="outlined" label="העלות לפי חשבונית Acronis" /></Tooltip>}
                {o?.pricing.tier && <Tooltip title="דרגת ה-Commitment שלנו והמחירון שבתוקף בחודש הזה (לשונית «SKU ועלויות»)">
                    <Chip variant="outlined" label={`מחירי ${o.pricing.tier}${o.pricing.cost_list ? ` · מחירון ${o.pricing.cost_list.month}` : ''}`} /></Tooltip>}
                {busy && <CircularProgress size={22} />}
                <Box sx={{ flex: 1 }} />
                {canWrite && o && <Tooltip title="אחרי כמה ימים בלי גיבוי מוצלח מכונה עם רישיון נספרת ב«רישיונות ללא גיבוי»">
                    <TextField size="small" type="number" label="ללא גיבוי — ימים" defaultValue={o.settings.no_backup_days} sx={{ width: 150 }} key={o.settings.no_backup_days}
                        onBlur={async e => { const v = Number(e.target.value); if (v && v !== o.settings.no_backup_days) { await api.acrFinSettings({ no_backup_days: v }); load(); } }} /></Tooltip>}
            </Box>
            {o && !o.pricing.cost_list && <Alert severity="warning">לא נטען מחירון Acronis — העלות מחושבת לפי המחיר בחשבונית האחרונה. טענו אותו בלשונית «SKU ועלויות».</Alert>}
            {o && !o.pricing.sale_list && <Alert severity="warning">לא נטענו מחירים ללקוחות — ההכנסה לא מחושבת. טענו את דוח ה-Billing של Acronis בלשונית «SKU ועלויות».</Alert>}
            {o && o.missing_prices.length > 0 && (
                <Alert severity="warning" data-testid="acr-fin-missing" action={<Button color="inherit" size="small" onClick={() => setDlg({ kind: 'missing' })}>פירוט</Button>}>
                    חסר מחיר ל-SKU בשימוש: <Box component="span" dir="ltr" sx={{ wordBreak: 'break-word' }}>{o.missing_prices.join(', ')}</Box> — השורות שלהם לא נספרו בעלות / בהכנסה. הוסיפו מחיר ב«SKU ועלויות».</Alert>
            )}
            {t && o && (
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                    <Tile testid="acr-fin-cost" label="עלות Acronis" value={<Ltr>{usd(t.cost)}</Ltr>} tip={TIPS.cost} onClick={() => setDlg({ kind: 'cost' })}
                        hint={o.invoiced ? <>לפי החשבונית{t.cost !== t.cost_estimate ? <> · לפי המחירון <Ltr>{usd(t.cost_estimate)}</Ltr></> : ''}</> : 'לפי דוח השימוש והמחירון'} />
                    <Tile testid="acr-fin-revenue" label="הכנסה מלקוחות ושותפים" value={<Ltr>{usd(t.revenue)}</Ltr>} tip={TIPS.revenue} onClick={() => setDlg({ kind: 'revenue' })}
                        hint={o.pricing.sale_list ? `מחירים ללקוחות ${o.pricing.sale_list.month}` : 'לא נטענו מחירים ללקוחות'} />
                    <Tile testid="acr-fin-profit" label="רווח" value={<Ltr>{usd(t.profit)}</Ltr>} hint={`מרווח ${pct(t.margin)}`} color={t.profit < 0 ? 'error.main' : 'success.main'}
                        tip={TIPS.profit} onClick={() => setDlg({ kind: 'profit' })} />
                    {o.source === 'report' && <Tile testid="acr-fin-reconcile-tile" label="התאמה לחשבונית" tip={TIPS.reconcile} onClick={() => setDlg({ kind: 'reconcile' })}
                        value={rec ? (rec.lines.length ? <Ltr>{usd(rec.diff)}</Ltr> : 'תואם לסנט') : 'אין חשבונית'} color={rec ? (rec.lines.length ? 'warning.main' : 'success.main') : 'text.disabled'}
                        hint={rec ? (rec.lines.length ? `${rec.lines.length} שורות שונות מהחשבונית` : 'כל השורות שוות לחשבונית') : 'לחודש הזה לא הועלתה חשבונית'} />}
                    {o.forecast && o.month === thisMonth() && o.source !== 'api' && <Tile label="החודש הנוכחי עד היום" value={<Ltr>{usd(o.forecast.cost)}</Ltr>} hint="החודש יעלה לפחות כך"
                        tip="העלות לפי השיא היומי של כל לקוח עד היום (נתוני ה-API). Acronis גובה לפי השיא, ולכן החודש לא יעלה פחות מזה." />}
                    {o.source === 'api' && <Tile label="צפי לחודש (לפחות)" value={<Ltr>{usd(t.cost)}</Ltr>} hint="לפי השיא היומי עד היום"
                        tip="Acronis גובה לפי השיא היומי בחודש — ירידה בהמשך החודש לא מוחקת שיא. הסכום הסופי יהיה בדוח של החודש אחרי שייסגר." />}
                    <Tile testid="acr-fin-nobackup" label="רישיונות ללא גיבוי" value={`${t.no_backup}`} color={t.no_backup ? 'warning.main' : undefined} tip={TIPS.nobackup}
                        onClick={() => setDlg({ kind: 'nobackup' })} hint={<>עולים <Ltr>{usd(t.no_backup_cost)}</Ltr> בחודש · {o.settings.no_backup_days} ימים ומעלה, נכון להיום</>} />
                    <Tile testid="acr-fin-model" label="חיסכון אפשרי בהחלפת מודל" value={<Ltr>{usd(t.model_gain)}</Ltr>} hint="Per workload ↔ Per gigabyte, בעלות שלנו" tip={TIPS.model}
                        onClick={() => setDlg({ kind: 'model' })} />
                </Box>
            )}
            {c && (
                <Paper variant="outlined" component={ButtonBase} onClick={() => setDlg({ kind: 'commitment' })} data-testid="acr-fin-commitment"
                    sx={{ p: 2, borderRadius: 3, display: 'block', textAlign: 'start', '&:hover': { borderColor: 'primary.main', bgcolor: 'action.hover' } }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'baseline', flexWrap: 'wrap' }}>
                        <Typography fontWeight={700} component="span"><Hint icon text="דרגת ההתחייבות החודשית מול Acronis קובעת את המחיר ליחידה. לחיצה — העלות של החודש בכל דרגה.">Commitment</Hint></Typography>
                        <Typography variant="body2" component="span">אנחנו ב-{c.label}{c.threshold ? <> (סף <Ltr>{usd(c.threshold)}</Ltr>)</> : ''} · הוצאה החודש <Ltr bold>{usd(c.spend)}</Ltr></Typography>
                        {c.below_threshold && <Chip size="small" color="info" variant="outlined" label="מתחת לסף — Acronis לא גובה את ההפרש" />}
                    </Box>
                    {c.next && <>
                        <LinearProgress variant="determinate" value={Math.min(100, c.next.progress || 0)} sx={{ my: 1, height: 8, borderRadius: 4 }} />
                        <Typography variant="body2" color="text.secondary" component="div">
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
                        <Typography fontWeight={700} sx={{ flex: 1 }}><Hint text="הלקוחות הישירים שלנו והשותפים. שותף הוא שורה אחת — הסכום של הלקוחות שלו; הלקוחות עצמם בחלון של השותף. לחיצה על שורה פותחת את הפירוט.">לקוחות ושותפים ({rows.length})</Hint></Typography>
                        <TextField size="small" placeholder="חיפוש…" value={q} onChange={e => setQ(e.target.value)}
                            InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    </Box>
                    <Table size="small" data-testid="acr-fin-table">
                        <TableHead><TableRow>
                            {head('name', 'לקוח / שותף', 'השם ב-Acronis; מתחתיו — הסוג, החברה המקושרת בפורטל ומספר לקוחות הקצה של שותף')}
                            <TableCell><Hint text="המודל של שירות הגיבוי אצל הלקוח: Per workload (משלמים על מכונות + אחסון בענן) או Per gigabyte (משלמים על אחסון בלבד, כולל מקומי)">מודל</Hint></TableCell>
                            {head('cost', 'עלות', TIPS.cost)}{head('revenue', 'הכנסה', TIPS.revenue)}{head('profit', 'רווח', TIPS.profit)}{head('margin', 'מרווח', TIPS.margin)}
                            {head('profit_per_workload', 'רווח לעומס', TIPS.ppw)}{head('cost_per_gb', 'עלות ל-GB', TIPS.cpg)}
                            {head('model_gain', 'חיסכון במודל', TIPS.model)}{head('no_backup', 'ללא גיבוי', TIPS.nobackup)}
                        </TableRow></TableHead>
                        <TableBody>
                            {rows.map(r => <FinRow key={r.name} r={r} sales={!!o.pricing.sale_list} onOpen={() => setOpen(r.name)} onDevices={() => setDlg({ kind: 'nobackup', customer: r.name })} />)}
                            {!rows.length && <TableRow><TableCell colSpan={10}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>
                                אין נתונים לחודש הזה — טענו דוח שימוש מ-Acronis («קבצים מ-Acronis» ← «טעינה מ-Acronis») או חשבונית.</Typography></TableCell></TableRow>}
                            {rows.length > 0 && t && !q && <TableRow sx={{ '& td': { fontWeight: 700, borderTop: 2 } }} data-testid="acr-fin-total">
                                <TableCell colSpan={2}><Hint text="סכום ההכנסה מחושב כמו בדוח ה-Billing של Acronis (שורה לכל SKU), ולכן יכול להיות שונה בסנט מסכום השורות">סה"כ</Hint></TableCell>
                                <TableCell><Ltr>{usd(t.cost)}</Ltr></TableCell><TableCell><Ltr>{usd(t.revenue)}</Ltr></TableCell><TableCell><Ltr>{usd(t.profit)}</Ltr></TableCell>
                                <TableCell><Ltr>{pct(t.margin)}</Ltr></TableCell><TableCell colSpan={2} /><TableCell><Ltr>{usd(t.model_gain)}</Ltr></TableCell><TableCell>{t.no_backup || '—'}</TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Paper>
            )}
            {o && <FinanceDialog kind={dlg.kind} customer={dlg.customer} o={o} onClose={closeDlg} onOpenCustomer={setOpen} />}
            <FinanceDrawer month={month} name={open} onClose={closeDrawer} />
        </Box>
    );
};

const FinRow: React.FC<{ r: AcrFinRow; sales: boolean; onOpen: () => void; onDevices: () => void }> = ({ r, sales, onOpen, onDevices }) => (
    <TableRow hover sx={{ cursor: 'pointer' }} onClick={onOpen} data-testid="acr-fin-row">
        <TableCell>
            <Typography variant="body2" fontWeight={600}>{r.name}</Typography>
            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                {r.kind && <Chip size="small" variant="outlined" label={`${KIND[r.kind] || r.kind}${r.kind === 'partner' && r.end_customers ? ` · ${r.end_customers} לקוחות` : ''}`} />}
                {r.company?.name && <Tooltip title="החברה בפורטל שהלקוח מקושר אליה"><Chip size="small" label={r.company.name} /></Tooltip>}
                {(r.missing_cost.length > 0 || (sales && r.missing_sale.length > 0)) && <Tooltip title={`אין מחיר ל-${[...r.missing_cost, ...(sales ? r.missing_sale : [])].join(', ')} — השורות שלהם לא נספרו`}>
                    <Chip size="small" color="warning" variant="outlined" label="חסר מחיר" /></Tooltip>}
                {!!r.invoice_diff && <Tooltip title="החישוב מדוח השימוש שונה מהחשבונית של Acronis בסכום הזה — הפירוט בחלון של הלקוח">
                    <Chip size="small" color="info" variant="outlined" label={<>הפרש מהחשבונית <span dir="ltr">{usd(r.invoice_diff)}</span></>} /></Tooltip>}
            </Box>
        </TableCell>
        <TableCell sx={{ fontSize: 13 }}>{r.model ? MODEL[r.model] : '—'}{r.model_gain > 0 && r.best_model ? <Typography variant="caption" color="warning.main" display="block">משתלם: {MODEL[r.best_model]}</Typography> : null}</TableCell>
        <TableCell><Ltr>{usd(r.cost)}</Ltr>{r.cost_invoice != null && <Typography variant="caption" color="text.secondary" display="block">חשבונית</Typography>}</TableCell>
        <TableCell><Ltr>{usd(r.revenue)}</Ltr></TableCell>
        <TableCell><Ltr bold color={r.profit < 0 ? 'error.main' : undefined}>{usd(r.profit)}</Ltr></TableCell>
        <TableCell><Ltr>{pct(r.margin)}</Ltr></TableCell>
        <TableCell><Tooltip title={r.usage.workloads ? `${qty(r.usage.workloads)} שרתים / מכונות / תחנות` : ''}><span><Ltr>{usd(r.profit_per_workload)}</Ltr></span></Tooltip></TableCell>
        <TableCell><Tooltip title={r.usage.class2_gb ? `${qty(r.usage.class2_gb)} GB בענן (Class 2)` : ''}><span><Ltr>{price(r.cost_per_gb)}</Ltr></span></Tooltip></TableCell>
        <TableCell>{r.model_gain > 0 ? <Ltr color="warning.main">{usd(r.model_gain)}</Ltr> : '—'}</TableCell>
        <TableCell>{r.no_backup ? <Tooltip title={`עולים ${usd(r.no_backup_cost)} בחודש — לחיצה לרשימת המכשירים`}>
            <Chip size="small" color="warning" label={r.no_backup} onClick={e => { e.stopPropagation(); onDevices(); }} data-testid="acr-fin-row-nobackup" /></Tooltip> : '—'}</TableCell>
    </TableRow>
);

const ModelSide: React.FC<{ title: string; side: NonNullable<AcrFinDetail['comparison']>['WL']; current: boolean; cheaper: boolean }> = ({ title, side, current, cheaper }) => (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, borderColor: cheaper ? 'success.main' : undefined }}>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
            <Typography fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>
            {current && <Chip size="small" label="המודל הנוכחי" />}
            {cheaper && <Chip size="small" color="success" label="זול יותר לנו" />}
        </Box>
        <Table size="small">
            <TableHead><TableRow><TableCell /><TableCell>כמות</TableCell><TableCell>עלות</TableCell><TableCell>הכנסה</TableCell></TableRow></TableHead>
            <TableBody>
                {side.lines.map((l, i) => (
                    <TableRow key={i}>
                        <TableCell sx={{ fontSize: 13 }}>{l.label}{l.sku && <Typography variant="caption" color="text.secondary" display="block" dir="ltr">{l.sku} · {price(l.cost_price)}</Typography>}</TableCell>
                        <TableCell><Ltr>{qty(l.qty)}</Ltr></TableCell>
                        <TableCell>{l.free ? <Tooltip title="במודל הזה לא משלמים על השורה הזו"><Typography variant="caption" color="text.secondary">כלול</Typography></Tooltip> : <Ltr>{usd(l.cost)}</Ltr>}</TableCell>
                        <TableCell>{l.free ? '' : <Ltr>{usd(l.revenue)}</Ltr>}</TableCell>
                    </TableRow>
                ))}
                <TableRow><TableCell sx={{ fontWeight: 700 }}>סה"כ</TableCell><TableCell /><TableCell><Ltr bold>{usd(side.cost)}</Ltr></TableCell><TableCell><Ltr bold>{usd(side.revenue)}</Ltr></TableCell></TableRow>
            </TableBody>
        </Table>
        <Typography variant="body2" sx={{ mt: 1 }}>רווח: <Ltr bold color={side.profit < 0 ? 'error.main' : undefined}>{usd(side.profit)}</Ltr></Typography>
        {side.missing.length > 0 && <Typography variant="caption" color="warning.main" sx={{ wordBreak: 'break-word' }}>חסר מחיר: <span dir="ltr">{side.missing.join(', ')}</span></Typography>}
    </Paper>
);

const Section: React.FC<{ title: React.ReactNode; tip?: React.ReactNode; children: React.ReactNode }> = ({ title, tip, children }) => (
    <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: 'minmax(0, 1fr)' }}>
        <Typography fontWeight={700}>{tip ? <Hint text={tip} icon>{title}</Hint> : title}</Typography>
        {children}
    </Box>
);

const FinanceDrawer: React.FC<{ month: string; name: string | null; onClose: () => void }> = props => <FinanceDrawerInner key={`${props.month}:${props.name || ''}`} {...props} />;

const FinanceDrawerInner: React.FC<{ month: string; name: string | null; onClose: () => void }> = ({ month, name, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<AcrFinDetail | null>(null);
    const [cust, setCust] = useState<string | null>(null);
    useEffect(() => {
        if (name) api.acrFinCustomer(month, name).then(setD).catch(e => { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); onClose(); });
    }, [month, name, enqueueSnackbar, onClose]);
    const cmp = d?.comparison;
    const invoiced = d?.cost_invoice != null;
    return (
        <Drawer anchor="left" open={!!name} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 980 } } }}>
            <Box sx={{ p: 2, display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0, 1fr)' }} data-testid="acr-fin-drawer">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="h6" fontWeight={700}>{name}</Typography>
                        <Typography variant="body2" color="text.secondary">{month}{d?.kind ? ` · ${KIND[d.kind] || d.kind}` : ''}{d?.end_customers ? ` · ${d.end_customers} לקוחות קצה` : ''}{d ? ` · ${SOURCE[d.source] || d.source}` : ''}</Typography>
                    </Box>
                    {d?.company?.id && <Button size="small" component={Link} to={`/portfolio/${d.company.id}/home`}>תיק לקוח: {d.company.name}</Button>}
                    <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                </Box>
                {!d ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <>
                    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                        <Tile label="עלות" value={<Ltr>{usd(d.cost)}</Ltr>} tip={TIPS.cost} hint={invoiced ? <>חשבונית · לפי המחירון <Ltr>{usd(d.cost_estimate)}</Ltr></> : 'לפי דוח השימוש והמחירון'} />
                        <Tile label="הכנסה" value={<Ltr>{usd(d.revenue)}</Ltr>} tip={TIPS.revenue} />
                        <Tile label="רווח" value={<Ltr>{usd(d.profit)}</Ltr>} hint={`מרווח ${pct(d.margin)}`} color={d.profit < 0 ? 'error.main' : 'success.main'} tip={TIPS.profit} />
                        <Tile label="רווח לעומס" value={<Ltr>{usd(d.profit_per_workload)}</Ltr>} hint={`${qty(d.usage.workloads)} שרתים / מכונות / תחנות`} tip={TIPS.ppw} />
                        <Tile label="עלות ל-GB בענן" value={<Ltr>{price(d.cost_per_gb)}</Ltr>} hint={<>Class 2: <Ltr>{qty(d.usage.class2_gb)}</Ltr> GB</>} tip={TIPS.cpg} />
                    </Box>

                    {d.reconcile && <Section title="התאמה לחשבונית של Acronis" tip={TIPS.reconcile}><ReconcileView rec={d.reconcile} /></Section>}

                    <Section title="פירוט לפי SKU" tip="כל SKU ש-Acronis מדווח ללקוח בחודש: הכמות לחיוב, מה אנחנו משלמים ומה אנחנו גובים. שורה אפורה — SKU ש-Acronis לא גובה עליו.">
                        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                            <Table size="small" data-testid="acr-fin-lines">
                                <TableHead><TableRow>
                                    <TableCell>SKU</TableCell><TableCell>שם</TableCell><TableCell><Hint text="Production usage של החודש — השיא היומי, כפי ש-Acronis מחייב">כמות</Hint></TableCell>
                                    <TableCell><Hint text="המחיר שלנו ב-Acronis ליחידה, לפי דרגת ה-Commitment">מחיר Acronis</Hint></TableCell>
                                    <TableCell><Hint text={invoiced ? 'הסכום בחשבונית של Acronis ל-SKU הזה' : COST_RULE}>עלות</Hint></TableCell>
                                    <TableCell><Hint text="המחיר ליחידה ללקוחות ולשותפים, בלי מע״מ">מחיר ללקוח</Hint></TableCell>
                                    <TableCell><Hint text={SALE_RULE}>הכנסה</Hint></TableCell><TableCell><Hint text="הכנסה פחות עלות">רווח</Hint></TableCell>
                                </TableRow></TableHead>
                                <TableBody>
                                    {d.lines.map(l => (
                                        <TableRow key={l.sku} sx={{ opacity: l.billed ? 1 : 0.6 }}>
                                            <TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{l.sku}</TableCell>
                                            <TableCell sx={{ fontSize: 13 }}>{l.name}{!l.billed && <Typography variant="caption" color="text.secondary" display="block">Acronis לא גובה עליו</Typography>}
                                                {l.only_invoice && <Typography variant="caption" color="warning.main" display="block">רק בחשבונית — אין שורה בדוח השימוש</Typography>}</TableCell>
                                            <TableCell><Ltr>{qty(l.qty)}</Ltr></TableCell><TableCell><Ltr>{price(l.cost_price)}</Ltr></TableCell>
                                            <TableCell><Ltr>{usd(l.cost)}</Ltr>{invoiced && l.cost_estimate != null && l.cost !== l.cost_estimate &&
                                                <Tooltip title="לפי דוח השימוש והמחירון — שונה מהחשבונית"><Typography variant="caption" color="warning.main" display="block" dir="ltr">{usd(l.cost_estimate)}</Typography></Tooltip>}</TableCell>
                                            <TableCell><Ltr>{price(l.sale_price)}</Ltr></TableCell><TableCell><Ltr>{usd(l.revenue)}</Ltr></TableCell>
                                            <TableCell><Ltr color={(l.profit ?? 0) < 0 ? 'error.main' : undefined}>{usd(l.profit)}</Ltr></TableCell>
                                        </TableRow>
                                    ))}
                                    <TableRow sx={{ '& td': { fontWeight: 700, borderTop: 2 } }}><TableCell colSpan={4}>סה"כ</TableCell><TableCell><Ltr>{usd(d.cost)}</Ltr></TableCell><TableCell />
                                        <TableCell><Ltr>{usd(d.revenue)}</Ltr></TableCell><TableCell><Ltr color={d.profit < 0 ? 'error.main' : undefined}>{usd(d.profit)}</Ltr></TableCell></TableRow>
                                </TableBody>
                            </Table>
                        </Paper>
                    </Section>

                    {d.customers.length > 0 && (
                        <Section title={`לקוחות הקצה של השותף (${d.customers.length})`} tip={`Acronis מחייב כל לקוח קצה בנפרד, ולכן העלות של השותף היא סכום השורות האלה. ${COST_RULE} השותף עצמו משלם לנו כשורה אחת.`}>
                            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto', maxHeight: 420 }}>
                                <Table size="small" stickyHeader data-testid="acr-fin-end-customers">
                                    <TableHead><TableRow><TableCell>לקוח קצה</TableCell><TableCell>SKU</TableCell><TableCell><Hint text="לפי המחירון">עלות Acronis</Hint></TableCell><TableCell>חלק מהשותף</TableCell><TableCell /></TableRow></TableHead>
                                    <TableBody>{d.customers.map(c => (
                                        <React.Fragment key={c.name}>
                                            <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => setCust(cust === c.name ? null : c.name)}>
                                                <TableCell sx={{ fontWeight: 600 }}>{c.name}</TableCell><TableCell>{c.lines.length}</TableCell><TableCell><Ltr>{usd(c.cost)}</Ltr></TableCell>
                                                <TableCell><Ltr>{pct(d.cost_estimate ? c.cost / d.cost_estimate * 100 : null)}</Ltr></TableCell>
                                                <TableCell><MoreIcon fontSize="small" sx={{ transform: cust === c.name ? 'rotate(180deg)' : 'none' }} /></TableCell>
                                            </TableRow>
                                            <TableRow><TableCell colSpan={5} sx={{ p: 0, border: 0 }}><Collapse in={cust === c.name} unmountOnExit>
                                                <Table size="small" sx={{ bgcolor: 'action.hover' }}><TableBody>{c.lines.map(l => (
                                                    <TableRow key={l.sku}><TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{l.sku}</TableCell><TableCell sx={{ fontSize: 13 }}>{l.name}</TableCell>
                                                        <TableCell><Ltr>{qty(l.qty)} × {price(l.price)}</Ltr></TableCell><TableCell><Ltr>{usd(l.cost)}</Ltr></TableCell></TableRow>
                                                ))}</TableBody></Table>
                                            </Collapse></TableCell></TableRow>
                                        </React.Fragment>
                                    ))}</TableBody>
                                </Table>
                            </Paper>
                        </Section>
                    )}

                    <Divider />
                    <Section title="Per workload מול Per gigabyte — שירות הגיבוי" tip="אותו שימוש של הלקוח בשני המודלים: Per workload — משלמים על כל מכונה ועל האחסון בענן במחיר נמוך, אחסון מקומי בחינם; Per gigabyte — המכונות בחינם, משלמים על האחסון בענן במחיר גבוה יותר וגם על האחסון המקומי.">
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
                    </Section>

                    <Divider />
                    <Section title="שימוש בחודש — כל המדדים" tip="כל המדדים שדוח השימוש של Acronis מציג ללקוח בחודש. ליד כל מדד — האם Acronis מחייב עליו. ריחוף על מדד מסביר אותו.">
                        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto', maxHeight: 380 }}>
                            <Table size="small" stickyHeader data-testid="acr-fin-usage">
                                <TableHead><TableRow><TableCell>מדד</TableCell><TableCell>Edition</TableCell><TableCell>כמות</TableCell><TableCell>חיוב</TableCell></TableRow></TableHead>
                                <TableBody>{d.usage_lines.map((u, i) => {
                                    const state = u.billed ? 'billed' : u.sku ? 'free' : 'info';
                                    return (
                                        <TableRow key={i} sx={{ opacity: u.billed ? 1 : 0.75 }}>
                                            <TableCell sx={{ fontSize: 13 }}><MetricTip metric={u.metric} skus={u.sku ? [{ sku: u.sku, edition: u.edition, name: null, price: d.lines.find(l => l.sku === u.sku)?.cost_price ?? null }] : []}>
                                                <span style={{ cursor: 'help' }}><bdi dir="ltr">{u.metric}</bdi></span></MetricTip></TableCell>
                                            <TableCell sx={{ fontSize: 13 }}>{u.edition || '—'}</TableCell><TableCell><Ltr>{qty(u.qty)}</Ltr></TableCell>
                                            <TableCell><Box sx={{ display: 'flex', gap: 0.5 }}><BillChip state={state} />{u.sku && <SkuChip sku={u.sku} muted={!u.billed} />}</Box></TableCell>
                                        </TableRow>
                                    );
                                })}</TableBody>
                            </Table>
                        </Paper>
                    </Section>

                    {d.devices_no_backup.length > 0 && (
                        <Section title={<>רישיונות ללא גיבוי ({d.devices_no_backup.length}) — עולים <Ltr>{usd(d.no_backup_cost)}</Ltr> בחודש</>} tip={TIPS.nobackup}>
                            <DevicesTable devices={d.devices_no_backup} />
                        </Section>
                    )}

                    {d.history.length > 0 && <>
                        <Divider />
                        <Section title="היסטוריה" tip="החודשים שיש להם דוח שימוש מ-Acronis או חשבונית. המחירים של כל חודש — לפי המחירון שהיה בתוקף בו; החודשים לפני המחירון הראשון — לפי המחירון הראשון.">
                            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                                <Table size="small" data-testid="acr-fin-history">
                                    <TableHead><TableRow><TableCell>חודש</TableCell><TableCell>עלות</TableCell><TableCell>הכנסה</TableCell><TableCell>רווח</TableCell><TableCell>עומסים</TableCell><TableCell>ענן Class 2 (GB)</TableCell><TableCell>מקומי (GB)</TableCell></TableRow></TableHead>
                                    <TableBody>{d.history.map(h => (
                                        <TableRow key={h.month}><TableCell><Tooltip title={SOURCE[h.source] || h.source}><span>{h.month}</span></Tooltip></TableCell><TableCell><Ltr>{usd(h.cost)}</Ltr></TableCell><TableCell><Ltr>{usd(h.revenue)}</Ltr></TableCell>
                                            <TableCell><Ltr color={h.profit < 0 ? 'error.main' : undefined}>{usd(h.profit)}</Ltr></TableCell><TableCell>{qty(h.workloads)}</TableCell>
                                            <TableCell><Ltr>{qty(h.class2_gb)}</Ltr></TableCell><TableCell><Ltr>{qty(h.local_gb)}</Ltr></TableCell></TableRow>
                                    ))}</TableBody>
                                </Table>
                            </Paper>
                        </Section>
                    </>}
                    {d.forecast && (
                        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3 }} data-testid="acr-fin-forecast">
                            <Typography fontWeight={700}><Hint icon text="קו מגמה (ריבועים פחותים) על האחסון בענן (Class 2) בחודשים שיש להם דוח. העלות הנוספת = הגידול ב-GB × העלות ל-GB של הלקוח.">צפי אחסון בענן</Hint></Typography>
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
