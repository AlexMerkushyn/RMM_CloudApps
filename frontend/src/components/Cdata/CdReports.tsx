/**
 * «דוחות»: C-Data's own reports (43 — renewals, seat changes, failed provisioning, audit, credit…), run now with their
 * parameters, shown as a table and exported to Excel; and «כל החשבונות של מוצר» (cleaned — no initial passwords).
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, CircularProgress, InputAdornment, List, ListItemButton, ListItemText, Paper, Table, TableBody, TableCell, TableHead, TableRow,
    TextField, Typography,
} from '@mui/material';
import { Download as ExportIcon, PlayArrow as RunIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { CdCustomerRow, CdReportDef, CdReportResult } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { HELP, show } from './cdUtil';
import { Help, TipButton } from './cdParts';

/** Hebrew names of the reports we use most (the rest keep C-Data's name) */
const HE: Record<string, string> = {
    'Renewal Overview': 'חידושים קרובים', 'Scheduled Terminations': 'ביטולים מתוזמנים', 'Prepaid billing end date': 'סוף תקופה ששולמה מראש',
    'Price Protected Services': 'מנויים עם הגנת מחיר', 'Failed provisioning details': 'אספקות שנכשלו — פירוט', 'Failed provisioning statistics': 'אספקות שנכשלו — סטטיסטיקה',
    'Waiting provisioning requests': 'אספקות ממתינות', 'Top products per customer': 'מוצרים מובילים ללקוח', 'Latest customers': 'לקוחות אחרונים',
    'Purchase Order Details': 'פרטי הזמנות (PO)', 'Audit Log Object Company': 'יומן ביקורת — על לקוח', 'Audit Log Subject Company': 'יומן ביקורת — של לקוח',
    LastLogins: 'כניסות אחרונות לחנות', 'MFA Users': 'משתמשים עם MFA', 'Credit Limits': 'מסגרות אשראי', Discounts: 'הנחות', SpecialDealDiscounts: 'הנחות מיוחדות',
    'Sales Price Changes': 'שינויי מחיר מכירה', 'Invoice Aggregation': 'שורות חשבונית', MSCSPSeats: 'מקומות Microsoft לפי יום', MSCSPSeatChanges: 'שינויי מקומות Microsoft',
    MSCSPSeatDelta: 'הפרשי מקומות Microsoft', 'Accounts Modified': 'חשבונות ששונו', 'Microsoft Security Report': 'דוח אבטחה של Microsoft',
};
const PARAM_HE: Record<string, string> = { startDate: 'מתאריך', endDate: 'עד תאריך', targetCompany: 'לקוח', year: 'שנה', month: 'חודש' };

export const CdReports: React.FC<{ reload: number }> = ({ reload }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [reports, setReports] = useState<CdReportDef[] | null>(null);
    const [customers, setCustomers] = useState<CdCustomerRow[]>([]);
    const [q, setQ] = useState('');
    const [sel, setSel] = useState<CdReportDef | null>(null);
    const [params, setParams] = useState<Record<string, unknown>>({});
    const [res, setRes] = useState<CdReportResult | null>(null);
    const [busy, setBusy] = useState('');
    const [filter, setFilter] = useState('');
    const [product, setProduct] = useState('');
    const [accounts, setAccounts] = useState<Record<string, unknown>[] | null>(null);
    useEffect(() => { api.cdReports().then(setReports).catch(() => setReports([])); api.cdCustomers().then(setCustomers).catch(() => undefined); }, [reload]);
    const list = useMemo(() => (reports || []).filter(r => !q.trim() || `${r.Name} ${HE[r.Name] || ''}`.toLowerCase().includes(q.trim().toLowerCase()))
        .sort((a, b) => Number(!HE[a.Name]) - Number(!HE[b.Name]) || a.Name.localeCompare(b.Name)), [reports, q]);
    const choose = (r: CdReportDef) => {
        setSel(r); setRes(null); setFilter('');
        const today = new Date();
        const monthAgo = new Date(today.getFullYear(), today.getMonth() - 1, today.getDate());
        setParams(Object.fromEntries((r.Parameters || []).map(p => [p.Name, p.Type === 'datetime' ? (p.Name.toLowerCase().includes('end') ? today : monthAgo).toISOString().slice(0, 10) : ''])));
    };
    const body = () => Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== null).map(([k, v]) => {
        const p = sel?.Parameters?.find(x => x.Name === k);
        return [k, p?.Type === 'int' ? Number(v) : p?.Type === 'datetime' ? `${v}T00:00:00` : v];
    }));
    const run = async () => {
        if (!sel) return;
        setBusy('run'); setRes(null);
        try { setRes(await api.cdRunReport(sel.Name, body())); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הדוח נכשל'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const exportX = async () => {
        if (!sel) return;
        setBusy('export');
        try { await api.cdExportReport(sel.Name, body()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const loadAccounts = async () => {
        setBusy('accounts'); setAccounts(null);
        try { setAccounts(await api.cdProductAccounts(product.trim())); } catch (e) { enqueueSnackbar(apiErrorText(e, 'C-Data לא החזירה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const rows = (res?.rows || []).filter(r => !filter.trim() || JSON.stringify(r).toLowerCase().includes(filter.trim().toLowerCase()));
    const accCols = accounts?.length ? Object.keys(accounts[0]).slice(0, 14) : [];
    if (!reports) return null;
    return (
        <Box data-testid="cd-reports">
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '320px 1fr' } }}>
                <Paper variant="outlined" sx={{ borderRadius: 3, p: 1.5 }}>
                    <TextField size="small" fullWidth placeholder="חיפוש דוח…" value={q} onChange={e => setQ(e.target.value)}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    {!reports.length && <Alert severity="info" sx={{ mt: 1 }}>רשימת הדוחות נקראת בסנכרון «מחירון».</Alert>}
                    <List dense sx={{ maxHeight: 'calc(100vh - 380px)', overflow: 'auto' }}>
                        {list.map(r => <ListItemButton key={r.Name} selected={sel?.Name === r.Name} onClick={() => choose(r)} data-testid="cd-report-item">
                            <ListItemText primary={HE[r.Name] || r.Name} secondary={HE[r.Name] ? r.Name : undefined} />
                        </ListItemButton>)}
                    </List>
                </Paper>
                <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, minWidth: 0 }}>
                    {!sel && <Typography color="text.secondary">בחרו דוח. {HELP.report}.</Typography>}
                    {sel && <>
                        <Typography variant="h6" fontWeight={700}>{HE[sel.Name] || sel.Name}</Typography>
                        <Typography variant="caption" color="text.secondary" dir="ltr" display="block" sx={{ mb: 1.5 }}>{sel.Name}</Typography>
                        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                            {(sel.Parameters || []).map(p => p.Name === 'targetCompany'
                                ? <Autocomplete key={p.Name} size="small" sx={{ minWidth: 280 }} options={customers} getOptionLabel={c => c.name}
                                    value={customers.find(c => c.account_id === Number(params[p.Name])) || null} onChange={(_e, v) => setParams({ ...params, [p.Name]: v ? v.account_id : '' })}
                                    renderInput={i => <TextField {...i} label={PARAM_HE[p.Name] || p.Name} />} />
                                : <TextField key={p.Name} size="small" label={PARAM_HE[p.Name] || p.Name} value={params[p.Name] ?? ''}
                                    type={p.Type === 'datetime' ? 'date' : p.Type === 'int' ? 'number' : 'text'} InputLabelProps={{ shrink: true }}
                                    onChange={e => setParams({ ...params, [p.Name]: e.target.value })} sx={{ width: 180 }} />)}
                            <TipButton help={HELP.report} variant="contained" startIcon={busy === 'run' ? <CircularProgress size={14} color="inherit" /> : <RunIcon />} onClick={run}
                                disabled={!!busy} data-testid="cd-report-run">הרצה</TipButton>
                            <TipButton help={HELP.reportExport} startIcon={busy === 'export' ? <CircularProgress size={14} /> : <ExportIcon />} onClick={exportX} disabled={!!busy}>Excel</TipButton>
                        </Box>
                        {res && <>
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
                                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{res.rows.length} שורות</Typography>
                                <TextField size="small" placeholder="סינון בתוצאות…" value={filter} onChange={e => setFilter(e.target.value)} sx={{ width: 220 }} />
                            </Box>
                            <Box sx={{ maxHeight: 'calc(100vh - 470px)', minHeight: 200, overflow: 'auto' }} data-testid="cd-report-table">
                                <Table size="small" stickyHeader><TableHead><TableRow>{res.columns.map(c => <TableCell key={c} dir="ltr">{c}</TableCell>)}</TableRow></TableHead>
                                    <TableBody>{rows.slice(0, 2000).map((r, i) => <TableRow key={i}>{res.columns.map((c, j) => <TableCell key={c} dir="auto">{show(Array.isArray(r) ? r[j] : (r as Record<string, unknown>)[c])}</TableCell>)}</TableRow>)}</TableBody>
                                </Table>
                            </Box>
                        </>}
                    </>}
                </Paper>
            </Box>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mt: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                    <Typography variant="h6" fontWeight={700}>כל החשבונות של מוצר</Typography><Help text={HELP.productAccounts} />
                    <Box sx={{ flex: 1 }} />
                    <TextField size="small" label="שם המוצר ב-C-Data (ServiceName)" value={product} onChange={e => setProduct(e.target.value)} sx={{ width: 380 }}
                        inputProps={{ dir: 'ltr' }} placeholder="1459885_MicrosoftOrganizationtenant_55701" />
                    <TipButton help={HELP.productAccounts} variant="outlined" onClick={loadAccounts} disabled={!product.trim() || !!busy}
                        startIcon={busy === 'accounts' ? <CircularProgress size={14} /> : undefined}>הצגה</TipButton>
                </Box>
                {accounts && !accounts.length && <Typography color="text.secondary">אין חשבונות.</Typography>}
                {accounts && accounts.length > 0 && <Box sx={{ maxHeight: 420, overflow: 'auto' }}>
                    <Table size="small" stickyHeader><TableHead><TableRow>{accCols.map(c => <TableCell key={c} dir="ltr">{c}</TableCell>)}</TableRow></TableHead>
                        <TableBody>{accounts.slice(0, 1000).map((r, i) => <TableRow key={i}>{accCols.map(c => <TableCell key={c} dir="auto">{show(r[c])}</TableCell>)}</TableRow>)}</TableBody></Table>
                </Box>}
            </Paper>
        </Box>
    );
};
