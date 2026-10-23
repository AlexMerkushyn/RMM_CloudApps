/**
 * «מחירון»: our marketplaces (the stores our customers see in C-Data) and their prices from our copy (the catalog sync,
 * once a week by default): purchase price, MSRP and our price (CustomPrice) per billing type. With cdata.admin: our
 * prices, products of a marketplace, terms, new / deleted marketplaces — every change through CdOpDialog.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, InputAdornment, MenuItem, Paper, Table,
    TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Add as AddIcon, ExpandLess, ExpandMore, Info as InfoIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { CdCatalogRow, CdMarketplace } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { apiErrorText } from '../../utils/passwords';
import { HELP, type CdPerms, money, show } from './cdUtil';
import { Help, Tip, TipButton } from './cdParts';
import { CdOpDialog, type CdOpRequest } from './CdOpDialog';
import { ProductTip } from './CdProductTip';

const InfoDialog: React.FC<{ product: CdCatalogRow | null; onClose: () => void }> = ({ product, onClose }) => {
    const [info, setInfo] = useState<{ info: unknown; terms: unknown } | null>(null);
    const [err, setErr] = useState('');
    useEffect(() => { if (product) api.cdCatalogInfo(product.product_name).then(setInfo).catch(e => setErr(apiErrorText(e, 'לא ניתן לקרוא'))); }, [product]);
    const text = (v: unknown) => (typeof v === 'string' ? v : JSON.stringify(v ?? '', null, 2)).replace(/<[^>]+>/g, ' ').replace(/[ \t]{2,}/g, ' ');
    return (
        <Dialog open={!!product} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle dir="auto"><ProductTip name={product?.display_name} /></DialogTitle>
            <DialogContent dividers>
                {!info && !err && <CircularProgress size={18} />}
                {err && <Alert severity="error">{err}</Alert>}
                {info && <>
                    <Typography variant="subtitle2">תיאור (מ-C-Data)</Typography>
                    <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mb: 2 }} dir="auto">{text(info.info) || '—'}</Typography>
                    <Typography variant="subtitle2">תנאי שימוש מיוחדים</Typography>
                    <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }} dir="auto">{text(info.terms) || '—'}</Typography>
                </>}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};

/** the products of a marketplace, and what can be added to it (both read now from C-Data) */
const MarketplaceServices: React.FC<{ mp: CdMarketplace; perms: CdPerms; setOp: (o: CdOpRequest) => void }> = ({ mp, perms, setOp }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [which, setWhich] = useState<'' | 'in' | 'available'>('');
    const [rows, setRows] = useState<Record<string, unknown>[] | null>(null);
    const [sel, setSel] = useState<Set<string>>(new Set());
    const [q, setQ] = useState('');
    const load = async (w: 'in' | 'available') => {
        setWhich(w); setRows(null); setSel(new Set());
        try { setRows(w === 'in' ? await api.cdMarketplaceServices(mp.Id) : await api.cdMarketplaceAvailable(mp.Id)); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'C-Data לא החזירה את הרשימה'), { variant: 'error' }); setRows([]); }
    };
    const name = (r: Record<string, unknown>) => String(r.ProductName || r.ServiceId || r.ServiceName || '');
    const shown = (rows || []).filter(r => !q.trim() || `${r.DisplayName} ${name(r)}`.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 300);
    const toggle = (n: string) => setSel(s => { const x = new Set(s); if (x.has(n)) x.delete(n); else x.add(n); return x; });
    return (
        <Box sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <TipButton help="המוצרים שבמחירון עכשיו (קריאה מ-C-Data)" size="small" variant={which === 'in' ? 'contained' : 'outlined'} onClick={() => load('in')}>מוצרים במחירון</TipButton>
                <TipButton help="מוצרים מהקטלוג של C-Data שאפשר להוסיף למחירון" size="small" variant={which === 'available' ? 'contained' : 'outlined'} onClick={() => load('available')}>אפשר להוסיף</TipButton>
                {which && <TextField size="small" placeholder="חיפוש…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 220 }} />}
                <Box sx={{ flex: 1 }} />
                {perms.admin && which === 'available' && <TipButton help={HELP.marketplaceAdd} size="small" disabled={!sel.size}
                    onClick={() => setOp({ kind: 'marketplace_add', payload: { marketplace_id: mp.Id, services: [...sel] } })}>הוספת {sel.size} למחירון…</TipButton>}
                {perms.admin && which === 'in' && <TipButton help={HELP.marketplaceRemove} size="small" color="error" disabled={!sel.size}
                    onClick={() => setOp({ kind: 'marketplace_remove', payload: { marketplace_id: mp.Id, services: [...sel] } })}>הסרת {sel.size} מהמחירון…</TipButton>}
            </Box>
            {which && !rows && <CircularProgress size={18} sx={{ mt: 1 }} />}
            {rows && <Box sx={{ maxHeight: 360, overflow: 'auto', mt: 1 }}>
                <Table size="small" stickyHeader><TableHead><TableRow>{perms.admin && <TableCell padding="checkbox" />}<TableCell>מוצר</TableCell><TableCell>תנאי שימוש</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{shown.map(r => <TableRow key={name(r)} hover>
                        {perms.admin && <TableCell padding="checkbox"><Checkbox size="small" checked={sel.has(name(r))} onChange={() => toggle(name(r))} inputProps={{ 'aria-label': 'בחירה' }} /></TableCell>}
                        <TableCell dir="auto"><ProductTip name={String(r.DisplayName || '')} /><Typography variant="caption" color="text.secondary" display="block" dir="ltr">{name(r)}</Typography></TableCell>
                        <TableCell>{r.IsTCAccepted === false ? <Chip size="small" color="warning" label="לא אושרו" /> : r.IsTCAccepted ? 'אושרו' : '—'}</TableCell>
                        <TableCell>{perms.admin && r.IsTCAccepted === false && <TipButton help={HELP.marketplaceTerms} size="small"
                            onClick={() => setOp({ kind: 'marketplace_terms', payload: { marketplace_id: mp.Id, product_name: name(r) } })}>אישור תנאים…</TipButton>}</TableCell>
                    </TableRow>)}</TableBody></Table>
                {rows.length > shown.length && <Typography variant="caption">מוצגים {shown.length} מתוך {rows.length} — חפשו</Typography>}
            </Box>}
        </Box>
    );
};

export const CdCatalog: React.FC<{ reload: number; perms: CdPerms }> = ({ reload, perms }) => {
    const [mps, setMps] = useState<CdMarketplace[]>([]);
    const [mp, setMp] = useState<number | ''>('');
    const [q, setQ] = useState('');
    const [rows, setRows] = useState<CdCatalogRow[] | null>(null);
    const [edit, setEdit] = useState<Record<string, string>>({});
    const [info, setInfo] = useState<CdCatalogRow | null>(null);
    const [op, setOp] = useState<CdOpRequest | null>(null);
    const [manage, setManage] = useState<number | null>(null);
    const [newName, setNewName] = useState('');
    const [tick, setTick] = useState(0);
    useEffect(() => { api.cdMarketplaces().then(m => { setMps(m); if (m.length && mp === '') setMp(m[0].Id); }).catch(() => undefined); }, [reload, tick]); // eslint-disable-line react-hooks/exhaustive-deps
    useEffect(() => {
        const t = window.setTimeout(() => api.cdCatalog({ q, marketplace_id: mp || undefined, limit: 400 }).then(setRows).catch(() => setRows([])), 250);
        return () => window.clearTimeout(t);
    }, [q, mp, reload, tick]);
    const key = (r: CdCatalogRow, id?: number) => `${r.product_name}|${id}`;
    const changes = useMemo(() => Object.entries(edit).filter(([, v]) => v !== ''), [edit]);
    const savePrices = () => {
        const by = new Map<string, { ServiceId: string; Charges: { PriceableItemId: number; CustomPrice: number }[] }>();
        for (const [k, v] of changes) {
            const [sid, pid] = k.split('|');
            const s = by.get(sid) || { ServiceId: sid, Charges: [] };
            s.Charges.push({ PriceableItemId: Number(pid), CustomPrice: Number(v) });
            by.set(sid, s);
        }
        setOp({ kind: 'marketplace_prices', payload: { marketplace_id: mp, services: [...by.values()] } });
    };
    return (
        <Box data-testid="cd-catalog">
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Tip title={HELP.marketplace}><TextField select size="small" value={mp} onChange={e => { setMp(e.target.value === '' ? '' : Number(e.target.value)); setEdit({}); }} sx={{ width: 220 }}>
                    {mps.map(m => <MenuItem key={m.Id} value={m.Id}>{m.Name}</MenuItem>)}
                </TextField></Tip>
                <TextField size="small" placeholder="חיפוש מוצר / SKU…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 280 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'cd-catalog-search' }} />
                <Box sx={{ flex: 1 }} />
                {perms.admin && changes.length > 0 && <TipButton help={HELP.marketplacePrices} size="small" variant="contained" onClick={savePrices} data-testid="cd-prices-save">
                    שמירת {changes.length} מחירים…</TipButton>}
                {perms.admin && changes.length > 0 && <Button size="small" onClick={() => setEdit({})}>ביטול השינויים</Button>}
            </Box>
            {rows && !rows.length && <Alert severity="info">אין מוצרים בעותק — הם נקראים בסנכרון «מחירון».</Alert>}
            {rows && rows.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 420px)' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow>
                        <TableCell>מוצר</TableCell><TableCell>סוג חיוב</TableCell>
                        <TableCell align="right"><Tip title="מה ש-C-Data גובה מאיתנו (PurchasePrice)"><span>קנייה</span></Tip></TableCell>
                        <TableCell align="right"><Tip title="המחיר המומלץ של Microsoft (SuggestedRetailPrice)"><span>MSRP</span></Tip></TableCell>
                        <TableCell align="right"><Tip title={HELP.marketplacePrices}><span>המחיר שלנו</span></Tip></TableCell>
                        <TableCell align="right"><Tip title="המחיר שלנו פחות הקנייה, ליחידה"><span>רווח</span></Tip></TableCell><TableCell />
                    </TableRow></TableHead>
                    <TableBody>{rows.flatMap(r => (r.charges.length ? r.charges : [{}]).map((c, i) => {
                        const ours = c.CustomPrice ?? c.SuggestedRetailPrice;
                        const k = key(r, c.PriceableItemId);
                        return <TableRow key={k} hover>
                            {i === 0 && <TableCell rowSpan={Math.max(1, r.charges.length)} sx={{ verticalAlign: 'top' }}>
                                <Typography variant="body2" fontWeight={600} dir="auto"><ProductTip name={r.display_name} /></Typography>
                                <Typography variant="caption" color="text.secondary" dir="ltr" display="block">{r.product_name}{r.status && r.status !== 'Active' ? ` · ${r.status}` : ''}</Typography>
                            </TableCell>}
                            <TableCell sx={{ maxWidth: 360 }}><Typography variant="caption" dir="ltr" display="block">{show(c.PriceableItem || c.ChargeType)}</Typography></TableCell>
                            <TableCell align="right">{money(c.PurchasePrice, c.Currency)}</TableCell>
                            <TableCell align="right">{money(c.SuggestedRetailPrice, c.Currency)}</TableCell>
                            <TableCell align="right">{perms.admin && c.PriceableItemId
                                ? <TextField size="small" type="number" value={edit[k] ?? ''} placeholder={ours !== undefined && ours !== null ? String(ours) : ''} sx={{ width: 110 }}
                                    onChange={e => setEdit({ ...edit, [k]: e.target.value })} inputProps={{ step: 0.01, min: 0 }} />
                                : money(ours, c.Currency)}</TableCell>
                            <TableCell align="right">{ours !== undefined && ours !== null && c.PurchasePrice !== undefined ? money(ours - c.PurchasePrice, c.Currency) : '—'}</TableCell>
                            {i === 0 && <TableCell rowSpan={Math.max(1, r.charges.length)} sx={{ verticalAlign: 'top' }}>
                                <Tip title="תיאור המוצר ותנאי השימוש (קריאה מ-C-Data)"><IconButton size="small" onClick={() => setInfo(r)}><InfoIcon fontSize="small" /></IconButton></Tip></TableCell>}
                        </TableRow>;
                    }))}</TableBody>
                </Table>
            </Paper>}
            {rows && rows.length >= 400 && <Typography variant="caption" color="text.secondary">מוצגים 400 הראשונים — חפשו כדי לצמצם.</Typography>}

            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mt: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                    <Typography variant="h6" fontWeight={700}>מחירונים (marketplaces)</Typography><Help text={HELP.marketplace} />
                    <Box sx={{ flex: 1 }} />
                    {perms.admin && <><TextField size="small" placeholder="שם למחירון חדש" value={newName} onChange={e => setNewName(e.target.value)} sx={{ width: 200 }} />
                        <TipButton help={HELP.marketplaceCreate} size="small" startIcon={<AddIcon />} disabled={!newName.trim()}
                            onClick={() => setOp({ kind: 'marketplace_create', payload: { name: newName.trim() } })}>מחירון חדש…</TipButton></>}
                </Box>
                <Table size="small"><TableHead><TableRow><TableCell /><TableCell>שם</TableCell><TableCell>מוצרים</TableCell><TableCell>מוסתרים</TableCell><TableCell>לקוחות</TableCell><TableCell>תמחור</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{mps.map(m => <React.Fragment key={m.Id}>
                        <TableRow hover>
                            <TableCell padding="checkbox"><IconButton size="small" onClick={() => setManage(manage === m.Id ? null : m.Id)}>{manage === m.Id ? <ExpandLess /> : <ExpandMore />}</IconButton></TableCell>
                            <TableCell><b>{m.Name}</b> <Typography component="span" variant="caption" color="text.secondary">#{m.Id}</Typography></TableCell>
                            <TableCell>{show(m.ServiceCount)}</TableCell><TableCell>{show(m.HiddenServiceCount)}</TableCell><TableCell>{show(m.AssigneeCount)}</TableCell>
                            <TableCell>{show(m.PricingMode)}</TableCell>
                            <TableCell>{perms.admin && <TipButton help={HELP.marketplaceDelete} size="small" color="error"
                                onClick={() => setOp({ kind: 'marketplace_delete', payload: { marketplace_id: m.Id, name: m.Name } })}>מחיקה…</TipButton>}</TableCell>
                        </TableRow>
                        <TableRow><TableCell colSpan={7} sx={{ p: 0, border: manage === m.Id ? undefined : 0 }}>
                            <Collapse in={manage === m.Id} unmountOnExit><Box sx={{ p: 1.5 }}><MarketplaceServices mp={m} perms={perms} setOp={setOp} /></Box></Collapse>
                        </TableCell></TableRow>
                    </React.Fragment>)}</TableBody></Table>
            </Paper>
            <InfoDialog key={info?.id ?? 'none'} product={info} onClose={() => setInfo(null)} />
            <CdOpDialog op={op} onClose={() => setOp(null)} onDone={r => { if (r.status === 'done') { setEdit({}); setNewName(''); setTick(t => t + 1); } }} />
        </Box>
    );
};
