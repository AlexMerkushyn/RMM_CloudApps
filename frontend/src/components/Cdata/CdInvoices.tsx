/**
 * «חשבוניות»: the invoices of each month from our copy (closed months are kept as they were; the current month is a
 * preview C-Data updates on Fridays) — per customer, with every line, the Excel export, and C-Data's aggregation report.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Chip, CircularProgress, Collapse, IconButton, InputAdornment, MenuItem, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField,
    ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material';
import { Download as ExportIcon, ExpandLess, ExpandMore, Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { CdInvoicePeriod, CdInvoiceRow } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { apiErrorText } from '../../utils/passwords';
import { HELP, money, periodLabel, show } from './cdUtil';
import { Help, Stat, Tip, TipButton } from './cdParts';

const LINE_COLS: [string, string][] = [['ServiceName', 'מוצר'], ['UDRCValue', 'כמות'], ['ActualChargeInterval', 'תקופה'], ['CostsOfUnit', 'עלות ליחידה'], ['Costs', 'עלות'],
    ['SalesPriceOfUnit', 'מחיר ליחידה'], ['SalesPrice', 'מחיר'], ['ProductNumber', 'SKU']];

const Lines: React.FC<{ lines: Record<string, unknown>[] }> = ({ lines }) => (
    <Table size="small"><TableHead><TableRow>{LINE_COLS.map(([, l]) => <TableCell key={l}>{l}</TableCell>)}</TableRow></TableHead>
        <TableBody>{lines.map((ln, i) => <TableRow key={i}>{LINE_COLS.map(([k]) => <TableCell key={k} dir="auto">
            {typeof ln[k] === 'number' && k !== 'UDRCValue' ? money(ln[k] as number, String(ln.Currency || '')) : show(ln[k])}</TableCell>)}</TableRow>)}</TableBody></Table>
);

const Aggregation: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const now = new Date();
    const [ym, setYm] = useState('');
    const [rows, setRows] = useState<Record<string, unknown>[] | null>(null);
    const [busy, setBusy] = useState(false);
    const months = useMemo(() => Array.from({ length: 13 }, (_, i) => { const d = new Date(now.getFullYear(), now.getMonth() - i, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; }),
        []); // eslint-disable-line react-hooks/exhaustive-deps
    const load = async (refresh = false) => {
        setBusy(true);
        try { setRows(await api.cdAggregation(ym ? { year: Number(ym.slice(0, 4)), month: Number(ym.slice(5)), refresh } : { refresh })); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'C-Data לא החזירה את הדוח'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const cols = rows?.length ? Object.keys(rows[0]).slice(0, 18) : [];
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mt: 2 }}>
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="h6" fontWeight={700}>שורות חשבונית מפורטות (Aggregation)</Typography><Help text={HELP.aggregation} />
                <Box sx={{ flex: 1 }} />
                <TextField select size="small" value={ym} onChange={e => setYm(e.target.value)} sx={{ width: 160 }}>
                    <MenuItem value="">החודש הנוכחי</MenuItem>{months.slice(1).map(m => <MenuItem key={m} value={m}>{periodLabel(m)}</MenuItem>)}
                </TextField>
                <TipButton help={HELP.aggregation} size="small" variant="outlined" onClick={() => load(false)} disabled={busy}
                    startIcon={busy ? <CircularProgress size={12} /> : undefined} data-testid="cd-agg-load">הצגה</TipButton>
                {rows && <Tip title="קריאה מחדש מ-C-Data עכשיו"><IconButton size="small" onClick={() => load(true)} disabled={busy}><RefreshIcon fontSize="small" /></IconButton></Tip>}
            </Box>
            {rows && !rows.length && <Typography color="text.secondary">אין שורות לחודש הזה.</Typography>}
            {rows && rows.length > 0 && <Box sx={{ maxHeight: 420, overflow: 'auto' }}>
                <Table size="small" stickyHeader><TableHead><TableRow>{cols.map(c => <TableCell key={c} dir="ltr">{c}</TableCell>)}</TableRow></TableHead>
                    <TableBody>{rows.slice(0, 1000).map((r, i) => <TableRow key={i}>{cols.map(c => <TableCell key={c} dir="auto">{show(r[c])}</TableCell>)}</TableRow>)}</TableBody></Table>
                {rows.length > 1000 && <Typography variant="caption">מוצגות 1000 מתוך {rows.length} שורות</Typography>}
            </Box>}
        </Paper>
    );
};

export const CdInvoices: React.FC<{ reload: number; onOpenCustomer: (id: number) => void }> = ({ reload, onOpenCustomer }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [periods, setPeriods] = useState<CdInvoicePeriod[] | null>(null);
    const [kind, setKind] = useState<'closed' | 'preview'>('closed');
    const [period, setPeriod] = useState('');
    const [rows, setRows] = useState<CdInvoiceRow[] | null>(null);
    const [open, setOpen] = useState<number | null>(null);
    const [q, setQ] = useState('');
    useEffect(() => { api.cdInvoicePeriods().then(setPeriods).catch(() => setPeriods([])); }, [reload]);
    const list = useMemo(() => (periods || []).filter(p => p.kind === kind), [periods, kind]);
    const shownPeriod = list.some(p => p.period === period) ? period : list[0]?.period || '';      // the newest until one is chosen
    useEffect(() => { if (shownPeriod) api.cdInvoices({ period: shownPeriod, kind }).then(setRows).catch(() => setRows([])); }, [shownPeriod, kind, reload]);
    const shown = useMemo(() => (rows || []).filter(r => !q.trim() || `${r.customer} ${r.invoice_number}`.toLowerCase().includes(q.trim().toLowerCase())), [rows, q]);
    if (!periods) return null;
    const cur = rows?.find(r => r.currency)?.currency || 'USD';
    const sum = (k: 'cost' | 'sales') => shown.reduce((n, r) => n + (r[k] || 0), 0);
    return (
        <Box data-testid="cd-invoices">
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                <ToggleButtonGroup size="small" exclusive value={kind} onChange={(_e, v) => v && setKind(v)}>
                    <ToggleButton value="closed"><Tip title="חשבוניות של חודשים שנסגרו — לא משתנות"><span>חודשים סגורים</span></Tip></ToggleButton>
                    <ToggleButton value="preview"><Tip title={HELP.preview}><span>טיוטת החודש</span></Tip></ToggleButton>
                </ToggleButtonGroup>
                <TextField select size="small" value={shownPeriod} onChange={e => setPeriod(e.target.value)} sx={{ width: 150 }} disabled={!list.length}>
                    {list.map(p => <MenuItem key={p.period} value={p.period}>{periodLabel(p.period)}</MenuItem>)}
                </TextField>
                <TextField size="small" placeholder="חיפוש לקוח / חשבונית…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 240 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <Box sx={{ flex: 1 }} />
                <TipButton help={HELP.invoicesExport} size="small" startIcon={<ExportIcon />} disabled={!shownPeriod}
                    onClick={() => api.cdExportInvoices(shownPeriod, kind).catch(e => enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }))}
                    data-testid="cd-invoices-export">ייצוא ל-Excel</TipButton>
            </Box>
            {!list.length && <Alert severity="info">אין חשבוניות בעותק — הן נקראות בסנכרון «חשבוניות».</Alert>}
            {rows && rows.length > 0 && <>
                <Box sx={{ display: 'grid', gap: 1.5, mb: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                    <Stat label="לקוחות" value={shown.length} help="לקוחות עם חשבונית בתקופה" />
                    <Stat label="מכירות" value={money(sum('sales'), cur, 0)} help="סכום החשבוניות ללקוחות" />
                    <Stat label="עלות" value={money(sum('cost'), cur, 0)} help="מה ש-C-Data גובה מאיתנו" />
                    <Stat label="רווח" value={money(sum('sales') - sum('cost'), cur, 0)} tone="success.main" help="מכירות פחות עלות" />
                </Box>
                <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 460px)' }}>
                    <Table size="small" stickyHeader>
                        <TableHead><TableRow><TableCell /><TableCell>לקוח</TableCell><TableCell>חשבונית</TableCell><TableCell align="right">מכירה</TableCell>
                            <TableCell align="right">עלות</TableCell><TableCell align="right">רווח</TableCell><TableCell align="right">שורות</TableCell></TableRow></TableHead>
                        <TableBody>{shown.map(r => <React.Fragment key={r.id}>
                            <TableRow hover data-testid="cd-invoice-row">
                                <TableCell padding="checkbox"><IconButton size="small" onClick={() => setOpen(open === r.id ? null : r.id)} aria-label="שורות">{open === r.id ? <ExpandLess /> : <ExpandMore />}</IconButton></TableCell>
                                <TableCell><Box component="span" sx={{ cursor: 'pointer', '&:hover': { textDecoration: 'underline' } }} onClick={() => onOpenCustomer(r.customer_id)} dir="auto">{r.customer || r.customer_id}</Box></TableCell>
                                <TableCell dir="ltr">{r.invoice_number || '—'}</TableCell>
                                <TableCell align="right">{money(r.sales, r.currency)}</TableCell><TableCell align="right">{money(r.cost, r.currency)}</TableCell>
                                <TableCell align="right"><Chip size="small" variant="outlined" label={money((r.sales || 0) - (r.cost || 0), r.currency)} color={(r.sales || 0) < (r.cost || 0) ? 'error' : 'default'} /></TableCell>
                                <TableCell align="right">{r.lines.length}</TableCell>
                            </TableRow>
                            <TableRow><TableCell colSpan={7} sx={{ p: 0, border: open === r.id ? undefined : 0 }}><Collapse in={open === r.id} unmountOnExit><Box sx={{ p: 1 }}><Lines lines={r.lines} /></Box></Collapse></TableCell></TableRow>
                        </React.Fragment>)}</TableBody>
                    </Table>
                </Paper>
            </>}
            <Aggregation />
        </Box>
    );
};
