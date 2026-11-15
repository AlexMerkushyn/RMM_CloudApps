/**
 * Invoices to partners for Acronis usage (backend services/acronis/invoicing.py, docs/acronis/BILLING.md «Тарифы и счета»):
 *   תעריפים         — price lists: every option (currency, VAT, rounding, free volume, minimum, lines, fixed charges) is a choice;
 *                     how each partner is billed (a tariff or its own settings)
 *   חשבונות ללקוחות — the drafts of a period: calculate, edit by hand, approve, Excel / CSV / print (PDF)
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider,
    FormControlLabel, IconButton, InputAdornment, MenuItem, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField,
    Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, Delete as DeleteIcon, Description as XlsIcon, Edit as EditIcon, PlayArrow as RunIcon, Print as PrintIcon,
    Save as SaveIcon, Star as StarIcon, TableChart as CsvIcon, Tune as TuneIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { AcrInvLine, AcrInvoiceRow, AcrPlanRow, AcrTariff, AcrTariffSettings } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';

const CUR: Record<string, string> = { ILS: '₪', USD: '$', EUR: '€' };
const CUR_LABEL: Record<string, string> = { ILS: '₪ שקל', USD: '$ דולר', EUR: '€ אירו' };
const VAT_LABEL: Record<string, string> = { add: 'המחירים לפני מע"מ — מוסיפים מע"מ', included: 'המחירים כוללים מע"מ', none: 'בלי מע"מ' };
const CALC_LABEL: Record<string, string> = { last: 'יום אחרון בתקופה', max: 'מקסימום בתקופה', avg: 'ממוצע בתקופה' };
const QTY_LABEL: Record<string, string> = {
    none: 'בלי עיגול (2 ספרות)', up_1: 'עיגול למעלה ליחידה שלמה', nearest_1: 'עיגול ליחידה הקרובה', down_1: 'עיגול למטה ליחידה שלמה',
    up_10: 'עיגול למעלה ל-10', up_100: 'עיגול למעלה ל-100',
};
const MONEY_LABEL: Record<string, string> = { cents: 'שתי ספרות (אגורות / סנטים)', whole: 'סכום שלם (לקרוב)', whole_up: 'סכום שלם (למעלה)' };
const STATUS: Record<string, { label: string; color: 'default' | 'info' | 'success' | 'warning' }> = {
    draft: { label: 'טיוטה', color: 'default' }, approved: { label: 'מאושר', color: 'info' }, sent: { label: 'נשלח', color: 'success' }, cancelled: { label: 'בוטל', color: 'warning' },
};
const money = (v: number | null | undefined, c = 'ILS') => (v == null ? '—' : `${CUR[c] || c}${v.toLocaleString('he-IL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const n2 = (v?: number | null) => (v == null ? '—' : v.toLocaleString('he-IL', { maximumFractionDigits: 2 }));
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const monthOf = (ym: string) => { const [y, m] = ym.split('-').map(Number); return [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))]; };
const prevMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; };
const LINE_PRESETS = [
    { metric: 'Local Storage used total', label: 'אחסון מקומי (GB)' },
    { metric: 'Cloud Storage used - Total', label: 'אחסון בענן — כל המיקומים (GB)' },
    { metric: 'Cloud Storage used - Class 2', label: 'אחסון בענן Class 2 (GB)' },
    { metric: 'Workstations protected', label: 'תחנות עבודה מוגנות' },
    { metric: 'Servers protected', label: 'שרתים מוגנים' },
    { metric: 'VMs protected', label: 'מכונות וירטואליות מוגנות' },
    { metric: 'Microsoft 365 Seats protected', label: 'משתמשי Microsoft 365 מוגנים' },
];

/** Metric names a tariff line can use: every metric seen in the last months + «Cloud Storage used - …» of all locations. */
const useMetricOptions = () => {
    const [opts, setOpts] = useState<string[]>(LINE_PRESETS.map(p => p.metric));
    useEffect(() => {
        const to = new Date(), from = new Date(to.getFullYear(), to.getMonth() - 3, 1);
        api.acrBillAvailable(iso(from), iso(to), 'all').then(a => {
            const set = new Set(LINE_PRESETS.map(p => p.metric));
            for (const m of a.metrics) {
                set.add(m.metric);
                const c = m.metric.match(/^Cloud Storage \(.+\) used - (.+)$/);
                if (c) set.add(`Cloud Storage used - ${c[1]}`);
            }
            setOpts([...set]);
        }).catch(() => undefined);
    }, []);
    return opts;
};

/** Every option of a tariff — used for tariffs and for a partner's own settings. */
export const TariffEditor: React.FC<{ value: AcrTariffSettings; onChange: (s: AcrTariffSettings) => void }> = ({ value: s, onChange }) => {
    const metrics = useMetricOptions();
    const set = (p: Partial<AcrTariffSettings>) => onChange({ ...s, ...p });
    const setLine = (i: number, p: Partial<AcrTariffSettings['lines'][number]>) => set({ lines: s.lines.map((l, j) => (j === i ? { ...l, ...p } : l)) });
    const setFixed = (i: number, p: Partial<AcrTariffSettings['fixed'][number]>) => set({ fixed: s.fixed.map((l, j) => (j === i ? { ...l, ...p } : l)) });
    const sym = CUR[s.currency];
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="acr-tariff-editor">
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                <TextField select size="small" label="מטבע" value={s.currency} onChange={e => set({ currency: e.target.value as AcrTariffSettings['currency'] })}>
                    {Object.keys(CUR_LABEL).map(k => <MenuItem key={k} value={k}>{CUR_LABEL[k]}</MenuItem>)}
                </TextField>
                <TextField select size="small" label='מע"מ' value={s.vat_mode} onChange={e => set({ vat_mode: e.target.value as AcrTariffSettings['vat_mode'] })}>
                    {Object.keys(VAT_LABEL).map(k => <MenuItem key={k} value={k}>{VAT_LABEL[k]}</MenuItem>)}
                </TextField>
                <TextField size="small" type="number" label='אחוז מע"מ' value={s.vat_percent} disabled={s.vat_mode === 'none'}
                    onChange={e => set({ vat_percent: Number(e.target.value) })} InputProps={{ endAdornment: <InputAdornment position="end">%</InputAdornment> }} />
                <TextField select size="small" label="כמות בתקופה" value={s.calc} onChange={e => set({ calc: e.target.value as AcrTariffSettings['calc'] })}
                    helperText="איך נלקחת הכמות מהערכים היומיים">
                    {Object.keys(CALC_LABEL).map(k => <MenuItem key={k} value={k}>{CALC_LABEL[k]}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="עיגול כמות (GB / יחידות)" value={s.qty_rounding} onChange={e => set({ qty_rounding: e.target.value as AcrTariffSettings['qty_rounding'] })}>
                    {Object.keys(QTY_LABEL).map(k => <MenuItem key={k} value={k}>{QTY_LABEL[k]}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="עיגול סכומים" value={s.money_rounding} onChange={e => set({ money_rounding: e.target.value as AcrTariffSettings['money_rounding'] })}>
                    {Object.keys(MONEY_LABEL).map(k => <MenuItem key={k} value={k}>{MONEY_LABEL[k]}</MenuItem>)}
                </TextField>
                <TextField size="small" type="number" label="הנחה" value={s.discount_percent} onChange={e => set({ discount_percent: Number(e.target.value) })}
                    InputProps={{ endAdornment: <InputAdornment position="end">%</InputAdornment> }} />
                <TextField size="small" type="number" label="מינימום לחשבון" value={s.minimum_total} onChange={e => set({ minimum_total: Number(e.target.value) })}
                    helperText="0 = בלי מינימום" InputProps={{ startAdornment: <InputAdornment position="start">{sym}</InputAdornment> }} />
            </Box>

            <Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 0.5 }}>
                    <Typography variant="subtitle2" sx={{ flex: 1 }}>מה מחייבים — שורות לפי מדד</Typography>
                    <TextField select size="small" value="" label="הוספת שורה מוכנה" sx={{ minWidth: 220 }}
                        onChange={e => { const p = LINE_PRESETS.find(x => x.metric === e.target.value); if (p) set({ lines: [...s.lines, { ...p, unit_price: 0, free_units: 0, min_charge: 0, enabled: true }] }); }}>
                        {LINE_PRESETS.map(p => <MenuItem key={p.metric} value={p.metric}>{p.label}</MenuItem>)}
                    </TextField>
                    <Button size="small" startIcon={<AddIcon />} onClick={() => set({ lines: [...s.lines, { metric: '', label: '', unit_price: 0, free_units: 0, min_charge: 0, enabled: true }] })}>שורה</Button>
                </Box>
                <Box sx={{ overflow: 'auto' }}>
                    <Table size="small" sx={{ '& td': { px: 0.5 } }}>
                        <TableHead><TableRow>
                            <TableCell>פעיל</TableCell><TableCell sx={{ minWidth: 260 }}>מדד (מ-Acronis)</TableCell><TableCell sx={{ minWidth: 180 }}>שם בחשבון</TableCell>
                            <TableCell>מחיר ליחידה / GB</TableCell><TableCell>כמות חינם</TableCell><TableCell>חיוב מינימום</TableCell><TableCell />
                        </TableRow></TableHead>
                        <TableBody>
                            {s.lines.map((l, i) => (
                                <TableRow key={i}>
                                    <TableCell><Checkbox size="small" checked={l.enabled} onChange={e => setLine(i, { enabled: e.target.checked })} /></TableCell>
                                    <TableCell><Autocomplete freeSolo size="small" options={metrics} value={l.metric} onInputChange={(_, v) => setLine(i, { metric: v })}
                                        renderInput={p => <TextField {...p} placeholder="Local Storage used total" inputProps={{ ...p.inputProps, dir: 'ltr' }} />} /></TableCell>
                                    <TableCell><TextField size="small" fullWidth value={l.label} onChange={e => setLine(i, { label: e.target.value })} /></TableCell>
                                    <TableCell><TextField size="small" type="number" value={l.unit_price} onChange={e => setLine(i, { unit_price: Number(e.target.value) })} sx={{ width: 120 }}
                                        InputProps={{ startAdornment: <InputAdornment position="start">{sym}</InputAdornment> }} inputProps={{ step: 0.001, min: 0 }} /></TableCell>
                                    <TableCell><TextField size="small" type="number" value={l.free_units} onChange={e => setLine(i, { free_units: Number(e.target.value) })} sx={{ width: 100 }} inputProps={{ min: 0 }} /></TableCell>
                                    <TableCell><TextField size="small" type="number" value={l.min_charge} onChange={e => setLine(i, { min_charge: Number(e.target.value) })} sx={{ width: 110 }}
                                        InputProps={{ startAdornment: <InputAdornment position="start">{sym}</InputAdornment> }} inputProps={{ min: 0 }} /></TableCell>
                                    <TableCell><IconButton size="small" color="error" aria-label="הסרה" onClick={() => set({ lines: s.lines.filter((_, j) => j !== i) })}><DeleteIcon fontSize="small" /></IconButton></TableCell>
                                </TableRow>
                            ))}
                            {!s.lines.length && <TableRow><TableCell colSpan={7}><Typography variant="body2" color="text.secondary">אין שורות — הוסיפו מדד לחיוב</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Box>
                <Typography variant="caption" color="text.secondary">
                    «Cloud Storage used - …» = כל מיקומי האחסון יחד; אפשר גם מיקום מסוים. לחיוב: (כמות − חינם) מעוגלת × מחיר; חיוב מינימום — אם יש שימוש והסכום נמוך ממנו.
                </Typography>
            </Box>

            <Box>
                <Box sx={{ display: 'flex', alignItems: 'center', mb: 0.5 }}>
                    <Typography variant="subtitle2" sx={{ flex: 1 }}>חיובים קבועים (לכל חשבון)</Typography>
                    <Button size="small" startIcon={<AddIcon />} onClick={() => set({ fixed: [...s.fixed, { label: '', amount: 0, enabled: true }] })}>חיוב קבוע</Button>
                </Box>
                {s.fixed.map((f, i) => (
                    <Box key={i} sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 0.5 }}>
                        <Checkbox size="small" checked={f.enabled} onChange={e => setFixed(i, { enabled: e.target.checked })} />
                        <TextField size="small" placeholder="למשל: דמי ניהול חודשיים" value={f.label} onChange={e => setFixed(i, { label: e.target.value })} sx={{ flex: 1 }} />
                        <TextField size="small" type="number" value={f.amount} onChange={e => setFixed(i, { amount: Number(e.target.value) })} sx={{ width: 140 }}
                            InputProps={{ startAdornment: <InputAdornment position="start">{sym}</InputAdornment> }} />
                        <IconButton size="small" color="error" aria-label="הסרה" onClick={() => set({ fixed: s.fixed.filter((_, j) => j !== i) })}><DeleteIcon fontSize="small" /></IconButton>
                    </Box>
                ))}
            </Box>

            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr' } }}>
                <TextField size="small" multiline minRows={2} label="הערות שיודפסו בחשבון" value={s.notes} onChange={e => set({ notes: e.target.value })} />
                <Box>
                    <TextField size="small" type="number" fullWidth label={`שער 1$ ב-${s.currency} (לרווח מול Acronis)`} value={s.cost_rate ?? ''}
                        onChange={e => set({ cost_rate: e.target.value === '' ? null : Number(e.target.value) })} disabled={s.currency === 'USD'}
                        helperText={s.currency === 'USD' ? 'בדולרים — אין צורך בשער' : 'ריק = בלי חישוב רווח'} />
                    <FormControlLabel control={<Switch size="small" checked={s.show_zero_lines} onChange={e => set({ show_zero_lines: e.target.checked })} />}
                        label={<Typography variant="body2">להציג שורות בלי שימוש</Typography>} />
                </Box>
            </Box>
        </Box>
    );
};

const TariffDialog: React.FC<{ tariff: Partial<AcrTariff> | null; defaults: AcrTariffSettings; onClose: (saved: boolean) => void }> = ({ tariff, defaults, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [name, setName] = useState(tariff?.name || '');
    const [isDefault, setIsDefault] = useState(!!tariff?.is_default);
    const [s, setS] = useState<AcrTariffSettings>(tariff?.settings || defaults);
    const save = async () => {
        try { await api.acrTariffSave({ name, settings: s, is_default: isDefault }, tariff?.id); enqueueSnackbar('התעריף נשמר', { variant: 'success' }); onClose(true); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Dialog open onClose={() => onClose(false)} maxWidth="lg" fullWidth>
            <DialogTitle>{tariff?.id ? `תעריף «${tariff.name}»` : 'תעריף חדש'}</DialogTitle>
            <DialogContent dividers>
                <Box sx={{ display: 'flex', gap: 2, mb: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField size="small" label="שם התעריף" value={name} onChange={e => setName(e.target.value)} sx={{ minWidth: 280 }} autoFocus data-testid="acr-tariff-name" />
                    <FormControlLabel control={<Switch checked={isDefault} onChange={e => setIsDefault(e.target.checked)} />} label="ברירת מחדל לשותפים בלי תעריף" />
                </Box>
                <TariffEditor value={s} onChange={setS} />
            </DialogContent>
            <DialogActions>
                <Button onClick={() => onClose(false)}>ביטול</Button>
                <Button variant="contained" startIcon={<SaveIcon />} onClick={save} disabled={!name.trim()} data-testid="acr-tariff-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

const PlanDialog: React.FC<{ row: AcrPlanRow; tariffs: AcrTariff[]; defaults: AcrTariffSettings; onClose: (saved: boolean) => void }> = ({ row, tariffs, defaults, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const base = tariffs.find(t => t.id === row.plan?.tariff_id) || tariffs.find(t => t.is_default);
    const [tariffId, setTariffId] = useState<number | ''>(row.plan?.tariff_id ?? '');
    const [own, setOwn] = useState(!!row.plan?.custom);
    const [custom, setCustom] = useState<AcrTariffSettings>(row.plan?.custom || base?.settings || defaults);
    const [billTo, setBillTo] = useState(row.plan?.bill_to || '');
    const [notes, setNotes] = useState(row.plan?.notes || '');
    const [enabled, setEnabled] = useState(row.plan?.enabled ?? true);
    const save = async () => {
        try {
            await api.acrPlanSave({ tenant_path: row.path, tenant_name: row.name, tariff_id: tariffId === '' ? null : tariffId, custom: own ? custom : null, enabled, bill_to: billTo || null, notes: notes || null });
            enqueueSnackbar('נשמר', { variant: 'success' });
            onClose(true);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Dialog open onClose={() => onClose(false)} maxWidth="lg" fullWidth>
            <DialogTitle>חיוב של {row.name}</DialogTitle>
            <DialogContent dividers>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr 1fr' }, mb: 2 }}>
                    <TextField select size="small" label="תעריף" value={tariffId} disabled={own} onChange={e => setTariffId(e.target.value === '' ? '' : Number(e.target.value))}>
                        <MenuItem value="">ברירת המחדל{tariffs.find(t => t.is_default) ? ` (${tariffs.find(t => t.is_default)?.name})` : ''}</MenuItem>
                        {tariffs.map(t => <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="שם בחשבון" placeholder={row.name} value={billTo} onChange={e => setBillTo(e.target.value)} />
                    <FormControlLabel control={<Switch checked={enabled} onChange={e => setEnabled(e.target.checked)} />} label="לכלול ביצירת חשבונות" />
                </Box>
                <TextField size="small" fullWidth multiline label="הערה ללקוח הזה (מודפסת בחשבון)" value={notes} onChange={e => setNotes(e.target.value)} sx={{ mb: 2 }} />
                <FormControlLabel control={<Switch checked={own} onChange={e => { setOwn(e.target.checked); if (e.target.checked) setCustom((tariffs.find(t => t.id === tariffId) || base)?.settings || defaults); }} />}
                    label="הגדרות אישיות ללקוח הזה (במקום התעריף)" data-testid="acr-plan-own" />
                {own && <Box sx={{ mt: 1 }}><TariffEditor value={custom} onChange={setCustom} /></Box>}
            </DialogContent>
            <DialogActions>
                {row.plan && <Button color="error" sx={{ mr: 'auto' }} onClick={async () => { await api.acrPlanDelete(row.plan!.id); onClose(true); }}>איפוס לברירת המחדל</Button>}
                <Button onClick={() => onClose(false)}>ביטול</Button>
                <Button variant="contained" startIcon={<SaveIcon />} onClick={save} data-testid="acr-plan-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

export const Tariffs: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ tariffs: AcrTariff[]; defaults: AcrTariffSettings } | null>(null);
    const [edit, setEdit] = useState<Partial<AcrTariff> | null>(null);
    const [month, setMonth] = useState(prevMonth());
    const [plans, setPlans] = useState<AcrPlanRow[]>([]);
    const [plan, setPlan] = useState<AcrPlanRow | null>(null);
    const load = useCallback(() => {
        api.acrTariffs().then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
        const [from, to] = monthOf(month);
        api.acrPlans(from, to).then(setPlans).catch(() => undefined);
    }, [month, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    if (!data) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const tname = (r: AcrPlanRow) => (r.plan?.custom ? 'הגדרות אישיות' : r.source || '—');
    return (
        <Box sx={{ display: 'grid', gap: 2 }}>
            <Alert severity="info" data-testid="acr-tariffs-about">
                תעריף קובע איך מפיקים <b>חשבון ללקוח או לשותף</b> בלשונית «חשבונות ללקוחות»: מטבע, מע"מ, עיגול, נפח חינם, מינימום ושורות קבועות — לכל שותף אפשר תעריף משלו.
                זה נפרד מ«מחיר ללקוח» שב«SKU ועלויות»: שם זה המחיר לפי SKU בדולר, שממנו מחושבות ההכנסה והרווח ב«רווחיות לקוחות» וב«דוח שימוש לתקופה».
            </Alert>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>תעריפים</Typography>
                    {canWrite && <Button variant="contained" startIcon={<AddIcon />} onClick={() => setEdit({})} data-testid="acr-tariff-new">תעריף חדש</Button>}
                </Box>
                {!data.tariffs.length && <Alert severity="info">עוד אין תעריפים. צרו תעריף — מטבע, מע"מ, מחיר ל-GB לכל מדד, כמות חינם, מינימום, עיגול, הנחה וחיובים קבועים. כל אפשרות היא בחירה.</Alert>}
                <Table size="small" data-testid="acr-tariffs">
                    <TableBody>{data.tariffs.map(t => (
                        <TableRow key={t.id} hover>
                            <TableCell sx={{ fontWeight: 600 }}>{t.is_default && <Tooltip title="ברירת מחדל"><StarIcon sx={{ fontSize: 16, color: 'warning.main', verticalAlign: 'middle', ml: 0.5 }} /></Tooltip>}{t.name}</TableCell>
                            <TableCell>{CUR_LABEL[t.settings.currency]}</TableCell>
                            <TableCell sx={{ fontSize: 13 }}>{t.settings.lines.filter(l => l.enabled).map(l => `${l.label || l.metric}: ${CUR[t.settings.currency]}${l.unit_price}`).join(' · ') || '—'}</TableCell>
                            <TableCell sx={{ fontSize: 13 }}>{VAT_LABEL[t.settings.vat_mode]}{t.settings.vat_mode !== 'none' ? ` ${t.settings.vat_percent}%` : ''}</TableCell>
                            <TableCell>{canWrite && <>
                                <IconButton size="small" aria-label="עריכה" onClick={() => setEdit(t)}><EditIcon fontSize="small" /></IconButton>
                                <IconButton size="small" color="error" aria-label="מחיקה" onClick={async () => { if (window.confirm(`למחוק את «${t.name}»?`)) { await api.acrTariffDelete(t.id); load(); } }}><DeleteIcon fontSize="small" /></IconButton>
                            </>}</TableCell>
                        </TableRow>
                    ))}</TableBody>
                </Table>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>איך מחייבים כל שותף</Typography>
                    <TextField size="small" type="month" label="שותפים עם שימוש בחודש" InputLabelProps={{ shrink: true }} value={month} onChange={e => e.target.value && setMonth(e.target.value)} />
                </Box>
                <Table size="small" data-testid="acr-plans">
                    <TableHead><TableRow><TableCell>שותף</TableCell><TableCell>מחויב לפי</TableCell><TableCell>שם בחשבון</TableCell><TableCell>מטבע</TableCell><TableCell>כלול</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>
                        {plans.map(r => (
                            <TableRow key={r.path} hover>
                                <TableCell sx={{ fontWeight: 600 }}>{r.name}<Typography variant="caption" color="text.secondary" display="block" dir="ltr">{r.path}</Typography></TableCell>
                                <TableCell><Chip size="small" label={tname(r)} color={r.plan?.custom ? 'secondary' : r.plan?.tariff_id ? 'primary' : 'default'} variant="outlined" /></TableCell>
                                <TableCell>{r.plan?.bill_to || '—'}</TableCell><TableCell>{r.currency}</TableCell>
                                <TableCell>{r.plan && !r.plan.enabled ? 'לא' : 'כן'}</TableCell>
                                <TableCell>{canWrite && <Button size="small" startIcon={<TuneIcon />} onClick={() => setPlan(r)}>הגדרה</Button>}</TableCell>
                            </TableRow>
                        ))}
                        {!plans.length && <TableRow><TableCell colSpan={6}><Typography variant="body2" color="text.secondary">אין שותפים עם שימוש בחודש הזה</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
            {edit && <TariffDialog tariff={edit} defaults={data.defaults} onClose={saved => { setEdit(null); if (saved) load(); }} />}
            {plan && <PlanDialog row={plan} tariffs={data.tariffs} defaults={data.defaults} onClose={saved => { setPlan(null); if (saved) load(); }} />}
        </Box>
    );
};

// ---------- invoices ----------

const esc = (t: unknown) => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string));

/** A printable RTL page of invoices (the browser's print → PDF). */
const printInvoices = (rows: AcrInvoiceRow[]) => {
    const pages = rows.map(r => {
        const d = r.data, s = d.settings, c = r.currency;
        const lines = d.lines.filter(l => l.enabled).map(l => `<tr><td>${esc(l.label)}</td><td class="n">${n2(l.qty)} ${esc(l.unit)}</td><td class="n">${l.free_units ? n2(l.free_units) : ''}</td>
            <td class="n">${n2(l.billable ?? l.qty)}</td><td class="n">${l.manual_amount == null ? money(l.unit_price, c) : ''}</td><td class="n">${money(l.amount, c)}</td></tr>`).join('');
        const fixed = d.fixed.filter(f => f.enabled).map(f => `<tr><td>${esc(f.label)}</td><td></td><td></td><td></td><td></td><td class="n">${money(f.amount, c)}</td></tr>`).join('');
        const sum: [string, number][] = [['סכום ביניים', d.subtotal]];
        if (d.discount) sum.push([`הנחה ${s.discount_percent}%`, -d.discount]);
        if (d.minimum_topup) sum.push(['השלמה למינימום', d.minimum_topup]);
        sum.push(['לפני מע"מ', d.net]);
        if (s.vat_mode !== 'none') sum.push([`מע"מ ${s.vat_percent}%${s.vat_mode === 'included' ? ' (כלול)' : ''}`, d.vat]);
        sum.push(['סה"כ לתשלום', d.total]);
        const notes = [s.notes, d.plan_notes, r.notes].filter(Boolean).map(x => `<p class="notes">${esc(x).replace(/\n/g, '<br>')}</p>`).join('');
        return `<section><h1>חשבון שימוש Acronis</h1><div class="meta"><b>${esc(d.bill_to || r.tenant_name)}</b><span>תקופה: ${r.period_from} – ${r.period_to}</span>
            <span>${STATUS[r.status || 'draft']?.label || ''}</span></div>
            <table><thead><tr><th>פריט</th><th>כמות</th><th>חינם</th><th>לחיוב</th><th>מחיר ליחידה</th><th>סכום</th></tr></thead><tbody>${lines}${fixed}</tbody></table>
            <table class="sum">${sum.map(([k, v], i) => `<tr class="${i === sum.length - 1 ? 'total' : ''}"><td>${esc(k)}</td><td class="n">${money(v, c)}</td></tr>`).join('')}</table>${notes}</section>`;
    }).join('');
    const html = `<!doctype html><html dir="rtl" lang="he"><head><meta charset="utf-8"><title>Acronis</title><style>
        body{font-family:Arial,Helvetica,sans-serif;color:#111;margin:0}section{padding:28px 36px;page-break-after:always}h1{font-size:22px;margin:0 0 8px;color:#1f4e79}
        .meta{display:flex;gap:24px;margin-bottom:16px;font-size:14px}table{width:100%;border-collapse:collapse;font-size:13px}th{background:#1f4e79;color:#fff;padding:6px;text-align:right}
        td{border-bottom:1px solid #ddd;padding:6px}.n{text-align:left;direction:ltr;font-variant-numeric:tabular-nums}.sum{width:340px;margin:16px 0 0 0;margin-right:auto}
        .sum .total td{font-weight:700;font-size:15px;border-top:2px solid #111}.notes{font-size:12px;color:#444;margin-top:18px}</style></head><body>${pages}</body></html>`;
    const f = document.createElement('iframe');
    f.style.cssText = 'position:fixed;width:0;height:0;border:0';
    document.body.appendChild(f);
    f.contentDocument!.open();
    f.contentDocument!.write(html);
    f.contentDocument!.close();
    setTimeout(() => { f.contentWindow!.focus(); f.contentWindow!.print(); setTimeout(() => f.remove(), 1000); }, 200);
};

const InvoiceDialog: React.FC<{ inv: AcrInvoiceRow; canWrite: boolean; onClose: (changed: boolean) => void }> = ({ inv: start, canWrite, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [inv, setInv] = useState(start);
    const [lines, setLines] = useState<AcrInvLine[]>(start.data.lines);
    const [fixed, setFixed] = useState(start.data.fixed);
    const [st, setSt] = useState(start.data.settings);
    const [notes, setNotes] = useState(start.notes || '');
    const [billTo, setBillTo] = useState(start.data.bill_to || start.tenant_name);
    const [changed, setChanged] = useState(false);
    const draft = inv.status === 'draft' && canWrite;
    const c = inv.currency;
    const save = async (status?: string) => {
        try {
            const body = draft ? { lines, fixed, notes, bill_to: billTo, settings: { vat_mode: st.vat_mode, vat_percent: st.vat_percent, discount_percent: st.discount_percent, minimum_total: st.minimum_total, currency: st.currency, money_rounding: st.money_rounding, qty_rounding: st.qty_rounding } } : { notes };
            const r = await api.acrInvSave(inv.id!, { ...body, ...(status ? { status } : {}) });
            setInv(r); setLines(r.data.lines); setFixed(r.data.fixed); setSt(r.data.settings); setChanged(true);
            enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const setLine = (i: number, p: Partial<AcrInvLine>) => setLines(l => l.map((x, j) => (j === i ? { ...x, ...p } : x)));
    const d = inv.data;
    return (
        <Dialog open onClose={() => onClose(changed)} maxWidth="lg" fullWidth>
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Box sx={{ flex: 1 }}>{inv.tenant_name} · {inv.period_from} – {inv.period_to}</Box>
                <Chip label={STATUS[inv.status || 'draft'].label} color={STATUS[inv.status || 'draft'].color} />
            </DialogTitle>
            <DialogContent dividers>
                {!draft && inv.status !== 'draft' && <Alert severity="info" sx={{ mb: 1.5 }}>החשבון {STATUS[inv.status || 'draft'].label} — כדי לערוך, החזירו אותו ל«טיוטה».</Alert>}
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(5, 1fr)' }, mb: 2 }}>
                    <TextField size="small" label="שם בחשבון" value={billTo} disabled={!draft} onChange={e => setBillTo(e.target.value)} />
                    <TextField select size="small" label='מע"מ' value={st.vat_mode} disabled={!draft} onChange={e => setSt({ ...st, vat_mode: e.target.value as AcrTariffSettings['vat_mode'] })}>
                        {Object.keys(VAT_LABEL).map(k => <MenuItem key={k} value={k}>{VAT_LABEL[k]}</MenuItem>)}
                    </TextField>
                    <TextField size="small" type="number" label='אחוז מע"מ' value={st.vat_percent} disabled={!draft || st.vat_mode === 'none'} onChange={e => setSt({ ...st, vat_percent: Number(e.target.value) })} />
                    <TextField size="small" type="number" label="הנחה %" value={st.discount_percent} disabled={!draft} onChange={e => setSt({ ...st, discount_percent: Number(e.target.value) })} />
                    <TextField size="small" type="number" label="מינימום לחשבון" value={st.minimum_total} disabled={!draft} onChange={e => setSt({ ...st, minimum_total: Number(e.target.value) })} />
                </Box>
                <Box sx={{ overflow: 'auto' }}>
                    <Table size="small" data-testid="acr-inv-lines" sx={{ '& td': { px: 0.5 } }}>
                        <TableHead><TableRow><TableCell /><TableCell>פריט</TableCell><TableCell>כמות</TableCell><TableCell>חינם</TableCell><TableCell>לחיוב</TableCell><TableCell>מחיר ליחידה</TableCell><TableCell>סכום ידני</TableCell><TableCell>סכום</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>
                            {lines.map((l, i) => (
                                <TableRow key={l.id || i} sx={{ opacity: l.enabled ? 1 : 0.5 }}>
                                    <TableCell><Checkbox size="small" checked={l.enabled} disabled={!draft} onChange={e => setLine(i, { enabled: e.target.checked })} /></TableCell>
                                    <TableCell><TextField size="small" fullWidth value={l.label} disabled={!draft} onChange={e => setLine(i, { label: e.target.value })} />
                                        {l.metric && <Typography variant="caption" color="text.secondary" dir="ltr" display="block">{l.metric}{l.found === false ? ' — אין נתונים בתקופה' : ''}</Typography>}</TableCell>
                                    <TableCell><TextField size="small" type="number" value={l.qty} disabled={!draft} onChange={e => setLine(i, { qty: Number(e.target.value) })} sx={{ width: 110 }}
                                        InputProps={{ endAdornment: <InputAdornment position="end">{l.unit}</InputAdornment> }} /></TableCell>
                                    <TableCell><TextField size="small" type="number" value={l.free_units} disabled={!draft} onChange={e => setLine(i, { free_units: Number(e.target.value) })} sx={{ width: 85 }} /></TableCell>
                                    <TableCell>{n2(l.billable)}</TableCell>
                                    <TableCell><TextField size="small" type="number" value={l.unit_price} disabled={!draft} onChange={e => setLine(i, { unit_price: Number(e.target.value) })} sx={{ width: 100 }} inputProps={{ step: 0.001 }} /></TableCell>
                                    <TableCell><Tooltip title="סכום קבוע לשורה במקום כמות × מחיר"><TextField size="small" type="number" value={l.manual_amount ?? ''} disabled={!draft} placeholder="—"
                                        onChange={e => setLine(i, { manual_amount: e.target.value === '' ? null : Number(e.target.value) })} sx={{ width: 100 }} /></Tooltip></TableCell>
                                    <TableCell sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{money(l.amount, c)}{l.note && <Typography variant="caption" color="text.secondary" display="block">{l.note}</Typography>}</TableCell>
                                    <TableCell>{draft && <IconButton size="small" color="error" aria-label="הסרה" onClick={() => setLines(x => x.filter((_, j) => j !== i))}><DeleteIcon fontSize="small" /></IconButton>}</TableCell>
                                </TableRow>
                            ))}
                            {fixed.map((f, i) => (
                                <TableRow key={`f${f.id || i}`}>
                                    <TableCell><Checkbox size="small" checked={f.enabled} disabled={!draft} onChange={e => setFixed(x => x.map((y, j) => (j === i ? { ...y, enabled: e.target.checked } : y)))} /></TableCell>
                                    <TableCell colSpan={6}><TextField size="small" fullWidth value={f.label} disabled={!draft} onChange={e => setFixed(x => x.map((y, j) => (j === i ? { ...y, label: e.target.value } : y)))} /></TableCell>
                                    <TableCell><TextField size="small" type="number" value={f.amount} disabled={!draft} onChange={e => setFixed(x => x.map((y, j) => (j === i ? { ...y, amount: Number(e.target.value) } : y)))} sx={{ width: 110 }} /></TableCell>
                                    <TableCell>{draft && <IconButton size="small" color="error" aria-label="הסרה" onClick={() => setFixed(x => x.filter((_, j) => j !== i))}><DeleteIcon fontSize="small" /></IconButton>}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Box>
                {draft && <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
                    <Button size="small" startIcon={<AddIcon />} onClick={() => setLines(l => [...l, { id: Math.random().toString(16).slice(2, 10), metric: '', label: 'פריט', qty: 1, unit: '', free_units: 0, unit_price: 0, min_charge: 0, manual_amount: null, enabled: true, amount: 0 }])}>שורה</Button>
                    <Button size="small" startIcon={<AddIcon />} onClick={() => setFixed(f => [...f, { id: Math.random().toString(16).slice(2, 10), label: 'חיוב קבוע', amount: 0, enabled: true }])}>חיוב קבוע</Button>
                    <Typography variant="caption" color="text.secondary" sx={{ alignSelf: 'center' }}>הסכומים מחושבים מחדש בשמירה</Typography>
                </Box>}
                <Divider sx={{ my: 2 }} />
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 320px' } }}>
                    <Box>
                        <TextField size="small" fullWidth multiline minRows={2} label="הערות לחשבון" value={notes} onChange={e => setNotes(e.target.value)} disabled={!canWrite} />
                        {d.cost && <Alert severity={d.cost.margin != null && d.cost.margin < 0 ? 'warning' : 'info'} sx={{ mt: 1.5 }} data-testid="acr-inv-cost">
                            עלות Acronis לתקופה (מחשבונית שהועלתה): ${n2(d.cost.usd)} · {d.cost.lines} שורות
                            {d.cost.in_currency != null ? <> · {money(d.cost.in_currency, c)} · רווח לפני מע"מ: <b>{money(d.cost.margin, c)}</b></> : ' — הגדירו שער דולר בתעריף כדי לראות רווח'}
                        </Alert>}
                    </Box>
                    <Table size="small"><TableBody>
                        {([['סכום ביניים', d.subtotal], ...(d.discount ? [[`הנחה ${d.settings.discount_percent}%`, -d.discount]] : []), ...(d.minimum_topup ? [['השלמה למינימום', d.minimum_topup]] : []),
                            ['לפני מע"מ', d.net], [`מע"מ${d.settings.vat_mode === 'none' ? '' : ` ${d.settings.vat_percent}%`}${d.settings.vat_mode === 'included' ? ' (כלול)' : ''}`, d.vat]] as [string, number][]).map(([k, v]) => (
                            <TableRow key={k}><TableCell>{k}</TableCell><TableCell align="left">{money(v, c)}</TableCell></TableRow>
                        ))}
                        <TableRow sx={{ '& td': { fontWeight: 700, fontSize: 16 } }}><TableCell>סה"כ לתשלום</TableCell><TableCell align="left" data-testid="acr-inv-total">{money(d.total, c)}</TableCell></TableRow>
                    </TableBody></Table>
                </Box>
            </DialogContent>
            <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
                <Button startIcon={<XlsIcon />} onClick={() => api.acrInvExport([inv.id!], 'xlsx', `Acronis ${inv.tenant_name} ${inv.period_from}`)}>Excel</Button>
                <Button startIcon={<PrintIcon />} onClick={() => printInvoices([inv])}>הדפסה / PDF</Button>
                <Box sx={{ flex: 1 }} />
                {canWrite && inv.status === 'draft' && <Button onClick={() => save('approved')}>אישור</Button>}
                {canWrite && inv.status === 'approved' && <Button onClick={() => save('sent')}>סימון «נשלח»</Button>}
                {canWrite && inv.status !== 'draft' && <Button onClick={() => save('draft')}>החזרה לטיוטה</Button>}
                {canWrite && inv.status !== 'cancelled' && inv.status !== 'draft' && <Button color="warning" onClick={() => save('cancelled')}>ביטול</Button>}
                <Button onClick={() => onClose(changed)}>סגירה</Button>
                {canWrite && <Button variant="contained" startIcon={<SaveIcon />} onClick={() => save()} data-testid="acr-inv-save">שמירה וחישוב</Button>}
            </DialogActions>
        </Dialog>
    );
};

export const Invoices: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [month, setMonth] = useState(prevMonth());
    const [from, to] = useMemo(() => monthOf(month), [month]);
    const [rows, setRows] = useState<AcrInvoiceRow[] | null>(null);
    const [preview, setPreview] = useState<AcrInvoiceRow[] | null>(null);
    const [sel, setSel] = useState<number[]>([]);
    const [open, setOpen] = useState<AcrInvoiceRow | null>(null);
    const [busy, setBusy] = useState(false);
    const [replace, setReplace] = useState(false);
    const load = useCallback(() => api.acrInvoices(from, to).then(r => { setRows(r); setSel([]); }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })), [from, to, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const calc = async () => {
        setBusy(true);
        try { setPreview(await api.acrInvPreview(from, to)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'החישוב נכשל'), { variant: 'error' }); }
        setBusy(false);
    };
    const create = async () => {
        setBusy(true);
        try {
            const r = await api.acrInvCreate(from, to, [], replace);
            enqueueSnackbar(`נוצרו ${r.made} טיוטות${r.kept ? ` · ${r.kept} קיימות לא שונו` : ''}`, { variant: 'success' });
            setPreview(null);
            load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'היצירה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    const totalBy = (l: AcrInvoiceRow[]) => Object.entries(l.filter(r => r.status !== 'cancelled').reduce<Record<string, number>>((a, r) => ({ ...a, [r.currency]: (a[r.currency] || 0) + r.total }), {}))
        .map(([c, v]) => money(v, c)).join(' · ');
    const chosen = (rows || []).filter(r => sel.includes(r.id!));
    return (
        <Box sx={{ display: 'grid', gap: 2 }}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField size="small" type="month" label="חודש החיוב" InputLabelProps={{ shrink: true }} value={month} onChange={e => e.target.value && setMonth(e.target.value)} data-testid="acr-inv-month" />
                    <Button variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <RunIcon />} onClick={calc} disabled={busy} data-testid="acr-inv-preview">חישוב (בלי לשמור)</Button>
                    {canWrite && <>
                        <Button variant="contained" startIcon={<AddIcon />} onClick={create} disabled={busy} data-testid="acr-inv-create">יצירת טיוטות לחודש</Button>
                        <FormControlLabel control={<Checkbox size="small" checked={replace} onChange={e => setReplace(e.target.checked)} />} label={<Typography variant="body2">לחשב מחדש טיוטות קיימות</Typography>} />
                    </>}
                </Box>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                    החישוב לוקח את השימוש של כל שותף בתקופה ואת התעריף שלו (לשונית «תעריפים»). חשבון מאושר / שנשלח לא משתנה. הפורטל לא שולח דבר — רק Excel / CSV / הדפסה.
                </Typography>
                {preview && preview.some(r => !r.data.source) && <Alert severity="warning" sx={{ mt: 1.5 }}>
                    עוד אין תעריף — המחירים 0. צרו תעריף בלשונית «תעריפים» (וסמנו אותו כברירת מחדל) או הגדירו לכל שותף את שלו.</Alert>}
                {preview && (
                    <Table size="small" sx={{ mt: 1.5 }} data-testid="acr-inv-preview-table">
                        <TableHead><TableRow><TableCell>שותף</TableCell><TableCell>תעריף</TableCell><TableCell>שורות</TableCell><TableCell>לפני מע"מ</TableCell><TableCell>סה"כ</TableCell><TableCell>עלות Acronis</TableCell><TableCell>רווח</TableCell></TableRow></TableHead>
                        <TableBody>{preview.map(r => (
                            <TableRow key={r.tenant_path} hover sx={{ cursor: 'pointer' }} onClick={() => setOpen({ ...r, status: 'draft' })}>
                                <TableCell sx={{ fontWeight: 600 }}>{r.data.bill_to || r.tenant_name}</TableCell><TableCell>{r.data.source === 'custom' ? 'הגדרות אישיות' : r.data.source || 'ברירת מחדל'}</TableCell>
                                <TableCell sx={{ fontSize: 12 }}>{r.data.lines.map(l => `${l.label}: ${n2(l.qty)} ${l.unit}`).join(' · ') || (r.data.has_usage ? '—' : 'אין שימוש')}</TableCell>
                                <TableCell>{money(r.net, r.currency)}</TableCell><TableCell sx={{ fontWeight: 700 }}>{money(r.total, r.currency)}</TableCell>
                                <TableCell>{r.data.cost ? `$${n2(r.data.cost.usd)}` : '—'}</TableCell><TableCell>{r.data.cost?.margin != null ? money(r.data.cost.margin, r.currency) : '—'}</TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                )}
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>חשבונות {month}{rows?.length ? ` · ${totalBy(rows)}` : ''}</Typography>
                    <Button size="small" startIcon={<XlsIcon />} disabled={!chosen.length} onClick={() => api.acrInvExport(chosen.map(r => r.id!), 'xlsx', `Acronis invoices ${month}`)}>Excel</Button>
                    <Button size="small" startIcon={<CsvIcon />} disabled={!chosen.length} onClick={() => api.acrInvExport(chosen.map(r => r.id!), 'csv', `Acronis invoices ${month}`)}>CSV</Button>
                    <Button size="small" startIcon={<PrintIcon />} disabled={!chosen.length} onClick={() => printInvoices(chosen)}>הדפסה / PDF</Button>
                </Box>
                {!rows ? <CircularProgress size={20} /> : (
                    <Table size="small" data-testid="acr-invoices">
                        <TableHead><TableRow>
                            <TableCell padding="checkbox"><Checkbox size="small" checked={!!rows.length && sel.length === rows.length} indeterminate={!!sel.length && sel.length < rows.length}
                                onChange={e => setSel(e.target.checked ? rows.map(r => r.id!) : [])} /></TableCell>
                            <TableCell>שותף</TableCell><TableCell>מצב</TableCell><TableCell>לפני מע"מ</TableCell><TableCell>מע"מ</TableCell><TableCell>סה"כ</TableCell><TableCell>רווח</TableCell><TableCell>עודכן</TableCell><TableCell />
                        </TableRow></TableHead>
                        <TableBody>
                            {rows.map(r => (
                                <TableRow key={r.id} hover>
                                    <TableCell padding="checkbox"><Checkbox size="small" checked={sel.includes(r.id!)} onChange={e => setSel(s => e.target.checked ? [...s, r.id!] : s.filter(x => x !== r.id))} /></TableCell>
                                    <TableCell sx={{ fontWeight: 600, cursor: 'pointer' }} onClick={() => setOpen(r)}>{r.data.bill_to || r.tenant_name}</TableCell>
                                    <TableCell><Chip size="small" label={STATUS[r.status || 'draft'].label} color={STATUS[r.status || 'draft'].color} /></TableCell>
                                    <TableCell>{money(r.net, r.currency)}</TableCell><TableCell>{money(r.vat, r.currency)}</TableCell><TableCell sx={{ fontWeight: 700 }}>{money(r.total, r.currency)}</TableCell>
                                    <TableCell>{r.data.cost?.margin != null ? money(r.data.cost.margin, r.currency) : '—'}</TableCell>
                                    <TableCell sx={{ fontSize: 12 }}>{r.updated_at?.slice(0, 16).replace('T', ' ')}</TableCell>
                                    <TableCell>
                                        <IconButton size="small" aria-label="פתיחה" onClick={() => setOpen(r)}><EditIcon fontSize="small" /></IconButton>
                                        {canWrite && r.status === 'draft' && <IconButton size="small" color="error" aria-label="מחיקה"
                                            onClick={async () => { if (window.confirm('למחוק את הטיוטה?')) { await api.acrInvDelete(r.id!); load(); } }}><DeleteIcon fontSize="small" /></IconButton>}
                                    </TableCell>
                                </TableRow>
                            ))}
                            {!rows.length && <TableRow><TableCell colSpan={9}><Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>אין חשבונות לחודש הזה — «יצירת טיוטות לחודש»</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                )}
            </Paper>
            {open && (open.id ? <InvoiceDialog inv={open} canWrite={canWrite} onClose={ch => { setOpen(null); if (ch) load(); }} />
                : <PreviewDialog inv={open} onClose={() => setOpen(null)} />)}
        </Box>
    );
};

/** A calculated (not saved) invoice: read-only view + print. */
const PreviewDialog: React.FC<{ inv: AcrInvoiceRow; onClose: () => void }> = ({ inv, onClose }) => {
    const d = inv.data, c = inv.currency;
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{d.bill_to || inv.tenant_name} · {inv.period_from} – {inv.period_to} <Chip size="small" label="חישוב — לא נשמר" sx={{ mr: 1 }} /></DialogTitle>
            <DialogContent dividers>
                <Table size="small"><TableHead><TableRow><TableCell>פריט</TableCell><TableCell>כמות</TableCell><TableCell>חינם</TableCell><TableCell>לחיוב</TableCell><TableCell>מחיר</TableCell><TableCell>סכום</TableCell></TableRow></TableHead>
                    <TableBody>
                        {d.lines.map(l => <TableRow key={l.id}><TableCell>{l.label}<Typography variant="caption" color="text.secondary" display="block" dir="ltr">{l.metric}</Typography></TableCell>
                            <TableCell>{n2(l.qty)} {l.unit}</TableCell><TableCell>{n2(l.free_units)}</TableCell><TableCell>{n2(l.billable)}</TableCell><TableCell>{money(l.unit_price, c)}</TableCell><TableCell>{money(l.amount, c)}{l.note ? ` (${l.note})` : ''}</TableCell></TableRow>)}
                        {d.fixed.map(f => <TableRow key={f.id}><TableCell colSpan={5}>{f.label}</TableCell><TableCell>{money(f.amount, c)}</TableCell></TableRow>)}
                        <TableRow><TableCell colSpan={5}>לפני מע"מ{d.discount ? ` (אחרי הנחה ${money(d.discount, c)})` : ''}{d.minimum_topup ? ` (כולל השלמה למינימום ${money(d.minimum_topup, c)})` : ''}</TableCell><TableCell>{money(d.net, c)}</TableCell></TableRow>
                        <TableRow><TableCell colSpan={5}>מע"מ</TableCell><TableCell>{money(d.vat, c)}</TableCell></TableRow>
                        <TableRow sx={{ '& td': { fontWeight: 700 } }}><TableCell colSpan={5}>סה"כ</TableCell><TableCell>{money(d.total, c)}</TableCell></TableRow>
                    </TableBody>
                </Table>
            </DialogContent>
            <DialogActions><Button startIcon={<PrintIcon />} onClick={() => printInvoices([inv])}>הדפסה / PDF</Button><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};
