/**
 * «חיוב ושימוש» of Acronis (backend services/acronis/billing.py, docs/acronis/BILLING.md):
 *   דוח שימוש לתקופה — AcrUsageReport.tsx
 *   קבצים מ-Acronis  — upload a «Current usage» CSV (past months, other data centers) or a distributor invoice (xlsx)
 *   SKU ועלויות       — the SKU catalog from the invoices, and each invoice per customer; with acronis.finance — the price lists
 *                      (Acronis's tiers, our sale price) instead of the catalog (AcrFinance.tsx)
 *   רווחיות לקוחות    — acronis.finance: cost / revenue / profit per customer and partner (AcrFinance.tsx)
 *   תעריפים / חשבונות ללקוחות — AcrInvoicing.tsx
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Collapse, FormControlLabel, IconButton, MenuItem,
    Paper, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    CloudUpload as UploadIcon, Delete as DeleteIcon, ExpandMore as MoreIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type AcrConnection } from '../../api/client';
import type { AcrAutoFetch, AcrBillingImport, AcrBillingStatus, AcrRemoteReportRow, AcrInvoiceView, AcrSkuRow } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { dt } from './acrUtil';
import { Invoices, Tariffs } from './AcrInvoicing';
import { FinancePrices, Profitability } from './AcrFinance';
import { UsageReport } from './AcrUsageReport';

const now = new Date();
const num = (v?: number | null) => (v == null ? '—' : v.toLocaleString('he-IL', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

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
                <b>מה משמש למה:</b> «דוח שימוש לתקופה» ו«רווחיות לקוחות» נבנים רק מהדוחות החודשיים שנטענו מ-Acronis («טעינה מ-Acronis» למעלה) — הם מחזיקים את השימוש לחיוב של כל חודש, עם ה-SKU.
                חשבונית Acronis (Excel) נותנת את העלות בפועל של החודש ואת ההתאמה מול הדוח.
                נתוני ה-API נשמרים אוטומטית כל יום{d?.api.days ? ` (${d.api.days} ימים, ${d.api.first} – ${d.api.last})` : ''} ומשמשים לחודש הנוכחי עד היום ולחשבונות ללקוחות.
                לחשבון שאין אליו חיבור אפשר להעלות דוח שהורד מ-Acronis (Management portal ← Reports ← Usage ← Download CSV) — הוא משמש רק לחשבונות ללקוחות.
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

/** What the whole section stands on — one strip above the tabs; a chip leads to the tab that fixes it */
const StatusStrip: React.FC<{ st: AcrBillingStatus; go: (tab: string) => void; billing: boolean }> = ({ st, go, billing }) => {
    const chip = (ok: boolean, label: React.ReactNode, tip: string, tab: string | null, testid: string) => (
        <Tooltip key={testid} title={tip} arrow>
            <Chip size="small" variant="outlined" color={ok ? 'success' : 'warning'} label={label} onClick={tab ? () => go(tab) : undefined} data-testid={testid} />
        </Tooltip>
    );
    const files = billing ? 'files' : null;
    return (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }} data-testid="acr-bill-status">
            <Typography variant="caption" color="text.secondary">הנתונים:</Typography>
            {st.reports.map(r => chip(r.has_month, <>דוח שימוש {r.connection}: {r.last || 'אין'}</>,
                r.has_month ? `דוח השימוש של ${st.month} (החודש האחרון שנסגר) נטען מ-Acronis. ממנו מחושבים הדוח והרווחיות.`
                    : `דוח השימוש של ${st.month} עוד לא נטען מ-Acronis לחיבור הזה — בלשונית «קבצים מ-Acronis» ← «טעינה מ-Acronis».`, files, `acr-st-report-${r.connection_id}`))}
            {chip(!!st.cost_list, <>מחירון Acronis: {st.cost_list ? `${st.cost_list.month} · ${st.tier || '—'}` : 'לא נטען'}</>,
                st.cost_list ? `המחירון שבתוקף ודרגת ה-Commitment שלנו (${st.tier || '—'}) — מהם מחושבת העלות.` : 'לא נטען מחירון של Acronis: העלות מחושבת לפי המחיר בחשבונית האחרונה. טוענים ב«SKU ועלויות».', 'skus', 'acr-st-cost')}
            {st.finance && chip(!!st.sale_list, <>מחירים ללקוחות: {st.sale_list ? st.sale_list.month : 'לא נטענו'}</>,
                st.sale_list ? 'המחירים ללקוחות ולשותפים שבתוקף — מהם מחושבת ההכנסה.' : 'לא נטענו מחירים ללקוחות — ההכנסה והרווח לא מחושבים. טוענים את דוח ה-Billing של Acronis ב«SKU ועלויות».', 'skus', 'acr-st-sale')}
            {chip(!!st.invoice?.for_month, <>חשבונית Acronis: {st.invoice?.date || 'אין'}</>,
                st.invoice?.for_month ? `החשבונית של ${st.month} הועלתה — העלות של החודש לפי החשבונית, עם התאמה מול דוח השימוש.`
                    : `החשבונית של ${st.month} עוד לא הועלתה — העלות מחושבת מדוח השימוש והמחירון (מדויק לסנט, חוץ ממה ש-Acronis בוחר לא לחייב). החשבונית נטענת יחד עם קובץ המחירון של Acronis, או ב«קבצים מ-Acronis».`,
                st.finance ? 'skus' : files, 'acr-st-invoice')}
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
    const [st, setSt] = useState<AcrBillingStatus | null>(null);
    useEffect(() => { api.acrBillStatus().then(setSt).catch(() => undefined); }, [tab]);
    return (
        <Box>
            {st && <StatusStrip st={st} billing={billing} go={k => tabs.some(t => t.key === k) && setTab(k)} />}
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
