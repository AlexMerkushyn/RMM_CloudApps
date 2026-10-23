/**
 * «רכישה»: a new subscription for a customer, in four steps — the customer (and its Microsoft tenant), the product
 * (what C-Data says this customer can buy), C-Data's own form for it (fields, values from Microsoft, C-Data's check),
 * and the confirmation (CdOpDialog → CreateSubscription). Nothing is bought before the last step.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Chip, CircularProgress, InputAdornment, List, ListItemButton, ListItemText, MenuItem, Paper, Step, StepLabel, Stepper,
    TextField, Typography,
} from '@mui/material';
import { Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { CdCatalogRow, CdCustomerRow, CdForm, CdProduct } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { HELP, type CdPerms, formErrors, money, sendValues, startValues } from './cdUtil';
import { Tip, TipButton } from './cdParts';
import { CdFormFields } from './CdFormFields';
import { CdOpDialog, type CdOpRequest } from './CdOpDialog';
import { ProductTip } from './CdProductTip';

const STEPS = ['לקוח', 'מוצר', 'פרטים ובדיקה', 'אישור'];

export const CdPurchase: React.FC<{ perms: CdPerms; customerId?: number | null; onDone: () => void }> = ({ perms, customerId, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [customers, setCustomers] = useState<CdCustomerRow[]>([]);
    const [cust, setCust] = useState<CdCustomerRow | null>(null);
    const [products, setProducts] = useState<CdProduct[] | null>(null);
    const [pBusy, setPBusy] = useState(false);
    const [q, setQ] = useState('');
    const [product, setProduct] = useState<CdProduct | null>(null);
    const [tenant, setTenant] = useState<number | ''>('');
    const [form, setForm] = useState<CdForm | null>(null);
    const [values, setValues] = useState<Record<string, unknown>>({});
    const [extra, setExtra] = useState({ purchase_order: '', contract_id: '', po_commitment: false });
    const [check, setCheck] = useState<{ ok: boolean; items: { FieldName?: string; ErrorDetails?: string; Result?: string }[] } | null>(null);
    const [busy, setBusy] = useState('');
    const [prices, setPrices] = useState<CdCatalogRow[]>([]);
    const [op, setOp] = useState<CdOpRequest | null>(null);
    useEffect(() => { api.cdCustomers().then(cs => { setCustomers(cs); if (customerId) setCust(cs.find(c => c.account_id === customerId) || null); }).catch(() => undefined); }, [customerId]);
    const loadProducts = async (c: CdCustomerRow, refresh = false) => {
        setPBusy(true); setProducts(null);
        try { setProducts(await api.cdProducts(c.account_id, refresh)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'C-Data לא החזירה מוצרים'), { variant: 'error' }); setProducts([]); }
        finally { setPBusy(false); }
    };
    useEffect(() => { setProduct(null); setForm(null); setCheck(null); if (cust) loadProducts(cust); }, [cust]); // eslint-disable-line react-hooks/exhaustive-deps
    const tenants = useMemo(() => {
        const seen = new Map<number, string>();
        for (const p of products || []) for (const d of p.dependencies as { IndirectDependencyInfoAccount?: { AccountId: number; DisplayName?: string }[] }[])
            for (const a of d.IndirectDependencyInfoAccount || []) seen.set(a.AccountId, a.DisplayName || String(a.AccountId));
        return [...seen.entries()].map(([id, name]) => ({ id, name }));
    }, [products]);
    useEffect(() => { if (tenants.length === 1) setTenant(tenants[0].id); else if (!tenants.some(t => t.id === tenant)) setTenant(''); }, [tenants]); // eslint-disable-line react-hooks/exhaustive-deps
    const shown = useMemo(() => (products || []).filter(p => { const t = q.trim().toLowerCase(); return !t || `${p.display_name} ${p.product_name}`.toLowerCase().includes(t); }).slice(0, 200),
        [products, q]);
    const pick = async (p: CdProduct) => {
        if (!cust) return;
        setProduct(p); setForm(null); setCheck(null); setBusy('form');
        try {
            const needsTenant = p.dependencies.length > 0;
            const f = await api.cdPurchaseForm(cust.account_id, p.product_name, needsTenant && tenant ? Number(tenant) : undefined);
            setForm(f);
            setValues(startValues(f.Fields || []));
            api.cdCatalog({ q: p.display_name || p.product_name, limit: 5 }).then(rows => setPrices(rows.filter(r => r.product_name === p.product_name))).catch(() => setPrices([]));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'C-Data לא החזירה את טופס המוצר'), { variant: 'error' }); setProduct(null); } finally { setBusy(''); }
    };
    const fields = form?.Fields || [];
    const errors = formErrors(fields, values);
    const sub = () => ({ ParentAccountId: cust?.account_id, ServiceName: product?.product_name, Fields: sendValues(fields, values),
        ...(tenant ? { DependencyAccountId: Number(tenant) } : {}), ...(extra.purchase_order ? { PurchaseOrderNumber: extra.purchase_order } : {}) });
    const validate = async () => {
        setBusy('check'); setCheck(null);
        try {
            const r = await api.cdValidate(sub());
            const items = (Array.isArray(r) ? r : [r]).filter(Boolean);
            setCheck({ ok: !items.some(i => (i.Result || '').toUpperCase() === 'FAILED'), items });
        } catch (e) { setCheck({ ok: false, items: [{ ErrorDetails: apiErrorText(e, 'הבדיקה נכשלה') }] }); } finally { setBusy(''); }
    };
    const price = prices[0]?.charges?.[0];
    const qty = Number(values.Quantity || 0);
    const unit = price ? (price.CustomPrice ?? price.SuggestedRetailPrice) : null;
    const step = !cust ? 0 : !product ? 1 : !check?.ok ? 2 : 3;
    if (!perms.orders) return <Alert severity="info">לרכישה צריך הרשאת «שינויים במנויים» (C-Data ← cdata.orders).</Alert>;
    return (
        <Box data-testid="cd-purchase">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{HELP.purchase}</Typography>
            <Stepper activeStep={step} sx={{ mb: 2 }}>{STEPS.map(s => <Step key={s}><StepLabel>{s}</StepLabel></Step>)}</Stepper>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mb: 2 }}>
                <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                    <Autocomplete sx={{ minWidth: 320, flex: 1 }} size="small" options={customers} value={cust} onChange={(_e, v) => setCust(v)}
                        getOptionLabel={c => `${c.name}${c.company ? ` (${c.company})` : ''}`} isOptionEqualToValue={(a, b) => a.account_id === b.account_id}
                        renderInput={p => <TextField {...p} label="לקוח ב-C-Data" inputProps={{ ...p.inputProps, 'data-testid': 'cd-buy-customer' }} />} />
                    {tenants.length > 0 && <Tip title="ה-tenant של Microsoft שהמנוי ייפתח בו (רוב המוצרים של Microsoft תלויים בו)">
                        <TextField select size="small" label="Tenant" value={tenant} onChange={e => setTenant(e.target.value === '' ? '' : Number(e.target.value))} sx={{ minWidth: 260 }}>
                            {tenants.map(t => <MenuItem key={t.id} value={t.id}><bdi dir="ltr">{t.name}</bdi></MenuItem>)}
                        </TextField></Tip>}
                    {cust && <TipButton help="קריאה מחדש של רשימת המוצרים מ-C-Data (נשמרת יום)" size="small" startIcon={<RefreshIcon />} onClick={() => loadProducts(cust, true)} disabled={pBusy}>רענון</TipButton>}
                </Box>
            </Paper>
            {cust && <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '360px 1fr' } }}>
                <Paper variant="outlined" sx={{ borderRadius: 3, p: 1.5 }}>
                    <TextField size="small" fullWidth placeholder="חיפוש מוצר…" value={q} onChange={e => setQ(e.target.value)} sx={{ mb: 1 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'cd-buy-search' }} />
                    {pBusy && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><CircularProgress size={16} /> קורא מ-C-Data מה הלקוח יכול לקנות…</Box>}
                    {products && <Typography variant="caption" color="text.secondary">{products.length} מוצרים זמינים ללקוח{products.length > shown.length ? ` · מוצגים ${shown.length} — חפשו` : ''}</Typography>}
                    <List dense sx={{ maxHeight: 'calc(100vh - 470px)', minHeight: 300, overflow: 'auto' }}>
                        {shown.map(p => <ListItemButton key={p.product_name} selected={product?.product_name === p.product_name} onClick={() => pick(p)} data-testid="cd-buy-product">
                            <ListItemText primary={<ProductTip name={p.display_name || p.product_name} />}
                                secondary={<>{p.dependencies.length > 0 && 'דורש tenant · '}{!p.tc_accepted && 'תנאי שימוש לא אושרו · '}<bdi dir="ltr">{p.product_name}</bdi></>} />
                        </ListItemButton>)}
                    </List>
                </Paper>
                <Paper variant="outlined" sx={{ borderRadius: 3, p: 2 }}>
                    {!product && <Typography color="text.secondary">בחרו מוצר מהרשימה.</Typography>}
                    {busy === 'form' && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><CircularProgress size={16} /> קורא את טופס המוצר מ-C-Data…</Box>}
                    {product && form && <>
                        <Typography variant="h6" fontWeight={700} dir="auto"><ProductTip name={product.display_name} /></Typography>
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', my: 1 }}>
                            {price && <Chip size="small" label={`מחיר ללקוח: ${money(unit, String(price.Currency || ''))} · קנייה: ${money(price.PurchasePrice, String(price.Currency || ''))}`} />}
                            {!product.tc_accepted && <Chip size="small" color="warning" label="תנאי השימוש של המוצר לא אושרו במחירון" />}
                            {product.dependencies.length > 0 && !tenant && <Chip size="small" color="error" label="בחרו tenant" />}
                        </Box>
                        {product.description && <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5, whiteSpace: 'pre-wrap', maxHeight: 120, overflow: 'auto' }} dir="auto">
                            {product.description.replace(/<[^>]+>/g, ' ').replace(/\s{2,}/g, ' ').trim()}</Typography>}
                        <CdFormFields fields={fields} values={values} onChange={(k, v) => { setValues(s => ({ ...s, [k]: v })); setCheck(null); }}
                            loadRemote={f => api.cdPurchaseEnum({ FieldName: f.Name, AccountViewName: `Product_${product.product_name}`, ParentAccountId: cust.account_id,
                                ...(tenant ? { DependencyAccountId: Number(tenant) } : {}),
                                ContextValues: { ...(values.BillingType ? { BillingType: values.BillingType } : {}), ...(cust.tenant_id ? { MicrosoftTenantId: cust.tenant_id } : {}) } })} />
                        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mt: 1.5 }}>
                            <TextField size="small" label="מספר הזמנה (PO)" value={extra.purchase_order} onChange={e => setExtra({ ...extra, purchase_order: e.target.value })} inputProps={{ maxLength: 100 }} />
                            <TextField size="small" label="מספר חוזה" value={extra.contract_id} onChange={e => setExtra({ ...extra, contract_id: e.target.value })} inputProps={{ maxLength: 100 }} />
                        </Box>
                        <Box sx={{ display: 'flex', gap: 1, mt: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                            <TipButton help={HELP.validate} variant="outlined" onClick={validate} disabled={!!busy || errors > 0 || (product.dependencies.length > 0 && !tenant)}
                                startIcon={busy === 'check' ? <CircularProgress size={14} /> : undefined} data-testid="cd-buy-validate">בדיקה ב-C-Data</TipButton>
                            <TipButton help={check?.ok ? HELP.purchase : 'קודם «בדיקה ב-C-Data»'} variant="contained" color="error" disabled={!check?.ok}
                                data-testid="cd-buy-submit" onClick={() => setOp({ kind: 'purchase', title: `רכישה: ${product.display_name}`, payload: {
                                    customer_id: cust.account_id, service_name: product.product_name, service_display: product.display_name, fields: sendValues(fields, values),
                                    dependency_id: tenant || undefined, purchase_order: extra.purchase_order || undefined, contract_id: extra.contract_id || undefined,
                                    ...(form.RequiresPurchaseOrderCommitment ? { po_commitment: true } : {}),
                                    cost_hint: unit !== null && unit !== undefined && qty ? `${qty} × ${money(unit, String(price?.Currency || ''))} = ${money(unit * qty, String(price?.Currency || ''))} (לפי המחירון)` : undefined,
                                } })}>רכישה…</TipButton>
                            {errors > 0 && <Typography variant="caption" color="warning.main">{errors} שדות דורשים תיקון</Typography>}
                        </Box>
                        {check && <Alert severity={check.ok ? 'success' : 'error'} sx={{ mt: 1.5 }} data-testid="cd-buy-check">
                            {check.ok ? 'C-Data בדקה את הטופס — אפשר לרכוש.' : 'C-Data לא קיבלה את הטופס:'}
                            {check.items.filter(i => i.ErrorDetails).map((i, n) => <Typography key={n} variant="body2" dir="auto">{i.FieldName ? `${i.FieldName}: ` : ''}{i.ErrorDetails}</Typography>)}
                        </Alert>}
                    </>}
                </Paper>
            </Box>}
            <CdOpDialog op={op} onClose={() => setOp(null)} onDone={r => { if (r.status === 'done') { setProduct(null); setForm(null); setCheck(null); onDone(); } }} />
        </Box>
    );
};
