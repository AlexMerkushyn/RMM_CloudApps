/**
 * «ניהול» → «חברות» → «Priority»: companies ↔ customers in Priority (backend services/priority_sync/customers.py).
 *   1. התאמה  — every Priority customer with the portal company it belongs to (number / name / similar name); per row:
 *               link to a company, create a new company, or skip
 *   2. שדות   — which customer column goes to which company field (name, description, a field of «דף הבית») and which way
 *   3. החלה   — the first sync rule, «בדיקה» (nothing written), then apply; plus the ongoing two-way sync of company data
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
    InputAdornment, LinearProgress, Menu, MenuItem, Paper, Step, StepLabel, Stepper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Add as AddIcon, Delete as DeleteIcon, ExpandMore as MoreIcon, LinkOff as UnlinkIcon, Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { PsApplyResult, PsCustMapping, PsCustomerColumn, PsMatch, PsMatchRow, PsOptions } from '../../types/prioritySync';
import { apiErrorText } from '../../utils/passwords';

type Action = 'link' | 'create' | 'skip';
/** parent: a portal company, or the company of another Priority customer (also one created in this import) */
interface Choice { action: Action; company_id: string | null; rename: boolean; parent_company_id: string | null; parent_custname: string | null }
const BATCH = 20;          // customers per request — the progress moves by batches
const SEP = '\u001f';
const MATCH: Record<string, { label: string; color: 'success' | 'primary' | 'warning' | 'default' }> = {
    linked: { label: 'משויך', color: 'success' }, name: { label: 'אותו שם', color: 'primary' }, similar: { label: 'שם דומה — לאשר', color: 'warning' }, none: { label: 'אין התאמה', color: 'default' },
};
const RANK: Record<string, number> = { linked: 0, name: 1, similar: 2, none: 3 };   // matches first
const DIR: Record<string, string> = { both: 'שני הכיוונים', from_priority: 'מ-Priority לפורטל', to_priority: 'מהפורטל ל-Priority', off: 'לא מסונכרן' };
const targetLabel = (t: string) => (t === 'name' ? 'שם החברה' : t === 'about' ? 'תיאור קצר (דף הבית)' : t.startsWith('field:') ? t.slice(6).split(SEP).join(' ← ') : t);

const Changes: React.FC<{ r: PsApplyResult; cols: Record<string, string> }> = ({ r, cols }) => (
    <Box sx={{ fontSize: 12, lineHeight: 1.6 }}>
        {Object.entries(r.pull || {}).map(([c, [o, n]]) => <div key={`l${c}`}>← {cols[c] || c}: <bdi>{String(o ?? '') || '∅'}</bdi> ← <bdi>{String(n ?? '') || '∅'}</bdi></div>)}
        {Object.entries(r.push || {}).map(([c, [o, n]]) => <div key={`p${c}`}><b>→ Priority</b> {cols[c] || c}: <bdi>{String(o ?? '') || '∅'}</bdi> ← <bdi>{String(n ?? '') || '∅'}</bdi></div>)}
        {r.warnings?.map((w, i) => <div key={i} style={{ color: '#b45309' }}>{w}</div>)}
        {!Object.keys(r.pull || {}).length && !Object.keys(r.push || {}).length && !r.warnings?.length && '—'}
    </Box>
);

export const PriorityCustomersWizard: React.FC<{ open: boolean; onClose: (changed: boolean) => void }> = ({ open, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'priority_sync.customers', 'write');
    const canCreate = canWrite && checkPermission(user, 'companies', 'write');
    const canRelink = checkPermission(user, 'priority_sync.relink', 'write');      // cancel / move a link (Creator always)
    const canSettings = checkPermission(user, 'priority_sync.settings', 'write');
    const [step, setStep] = useState(0);
    const [data, setData] = useState<PsMatch | null>(null);
    const [busy, setBusy] = useState(false);
    const [inactive, setInactive] = useState(false);
    const [q, setQ] = useState('');
    const [show, setShow] = useState<'all' | 'matched' | 'chosen' | 'none'>('all');
    const [choice, setChoice] = useState<Record<string, Choice>>({});
    const [opts, setOpts] = useState<PsOptions | null>(null);
    const [cols, setCols] = useState<PsCustomerColumn[]>([]);
    const [sections, setSections] = useState<{ title: string; fields: string[] }[]>([]);
    const [first, setFirst] = useState('fill_empty');
    const [result, setResult] = useState<{ dry: boolean; rows: PsApplyResult[] } | null>(null);
    const [progress, setProgress] = useState<{ done: number; total: number; phase: string; finished: boolean } | null>(null);
    const [onlyErrors, setOnlyErrors] = useState(false);
    const [changed, setChanged] = useState(false);
    const [syncMenu, setSyncMenu] = useState<HTMLElement | null>(null);
    const [applied, setApplied] = useState(false);       // «החלה» done → the button becomes «סגירה» (owner 2026-10-18)

    const load = useCallback(async (force = false) => {
        setBusy(true);
        try {
            if (force) await api.psRefreshCustomers();          // one call to Priority; the rest reads our copy
            const m = await api.psMatch(inactive);
            setData(m);
            const c: Record<string, Choice> = {};
            // already linked customers are not offered again (owner 2026-10-18): only what is linked / created now is applied
            for (const r of m.customers) c[r.custname] = {
                action: r.match === 'name' ? 'link' : 'skip', company_id: r.company_id, rename: false,
                parent_company_id: r.parent_company_id, parent_custname: r.parent_company_id ? null : r.parent_custname,
            };
            setChoice(c);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'טעינת הלקוחות מ-Priority נכשלה'), { variant: 'error' }); }
        setBusy(false);
    }, [inactive, enqueueSnackbar]);
    useEffect(() => { if (open) load(); }, [open, load]);
    useEffect(() => {
        if (!open) return;
        api.psSettings().then(s => { setOpts(s.options); setCols(s.customer_columns); }).catch(() => undefined);
        api.homeTemplates().then(ts => {
            const t = ts.find(x => x.is_default) || ts[0];
            setSections((t?.data.sections || []).filter(s => s.kind === 'fields').map(s => ({ title: s.title, fields: (s.fields || []).map(f => f.label) })));
        }).catch(() => undefined);
    }, [open]);

    const colLabel = useMemo(() => Object.fromEntries(cols.map(c => [c.column, c.label])), [cols]);
    const companies = data?.companies || [];
    const set = (cn: string, p: Partial<Choice>) => setChoice(c => ({ ...c, [cn]: { ...c[cn], ...p } }));
    const usedBy = useMemo(() => {
        const m: Record<string, string[]> = {};
        Object.entries(choice).forEach(([cn, c]) => { if (c.action === 'link' && c.company_id) (m[c.company_id] ||= []).push(cn); });
        return m;
    }, [choice]);
    const rows = useMemo(() => (data?.customers || []).filter(r => {
        const c = choice[r.custname];
        if (show === 'matched' && r.match === 'none') return false;
        if (show === 'none' && r.match !== 'none') return false;
        if (show === 'chosen' && c?.action === 'skip') return false;
        const t = q.trim().toLowerCase();
        return !t || r.custname.toLowerCase().includes(t) || r.custdes.toLowerCase().includes(t) || (r.company || '').toLowerCase().includes(t);
    }).sort((a, b) => RANK[a.match] - RANK[b.match]).map(r => ({ id: r.custname, ...r })), [data, choice, show, q]);
    const linkedBefore = useMemo(() => new Set((data?.customers || []).filter(r => r.match === 'linked').map(r => r.custname)), [data]);
    const chosen = Object.entries(choice).filter(([cn, c]) => c.action !== 'skip' && !linkedBefore.has(cn));
    const dup = Object.values(usedBy).some(v => v.length > 1);

    const columns: GridColDef<PsMatchRow & { id: string }>[] = [
        { field: 'custname', headerName: 'מספר', width: 90, renderCell: p => <span dir="ltr">{p.row.custname}</span> },
        { field: 'custdes', headerName: 'לקוח ב-Priority', flex: 1.2, minWidth: 180,
          renderCell: p => <Box>{p.row.custdes}{p.row.inactive && <Chip size="small" label="לא פעיל" sx={{ mr: 1, height: 18 }} />}</Box> },
        { field: 'match', headerName: 'התאמה', width: 140, renderCell: p => <Chip size="small" color={MATCH[p.row.match].color} variant={p.row.match === 'none' ? 'outlined' : 'filled'}
            label={`${MATCH[p.row.match].label}${p.row.match === 'similar' ? ` ${p.row.score}%` : ''}`} /> },
        { field: 'action', headerName: 'מה לעשות', width: 160, sortable: false, renderCell: p => {
            const c = choice[p.row.custname];
            if (p.row.match === 'linked') return <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                <Typography variant="body2" color="text.secondary">משויך</Typography>
                {canRelink && <Tooltip title="ביטול השיוך (החברה תישאר בלי מספר לקוח ב-Priority)">
                    <IconButton size="small" onClick={() => relinkTo(p.row, null)} data-testid="pc-unlink"><UnlinkIcon fontSize="small" /></IconButton></Tooltip>}
            </Box>;
            return <TextField select size="small" variant="standard" value={c?.action || 'skip'} disabled={!canWrite} onChange={e => set(p.row.custname, { action: e.target.value as Action })} sx={{ width: 140 }}>
                <MenuItem value="link">שיוך לחברה</MenuItem>{canCreate && <MenuItem value="create">חברה חדשה</MenuItem>}<MenuItem value="skip">דילוג</MenuItem>
            </TextField>;
        } },
        { field: 'company', headerName: 'חברה בפורטל', flex: 1.2, minWidth: 220, sortable: false, renderCell: p => {
            const c = choice[p.row.custname];
            if (c?.action === 'create') return <Typography variant="body2" color="secondary">תיווצר: {p.row.custdes || p.row.custname}</Typography>;
            const value = companies.find(x => x.company_id === c?.company_id) || null;
            const clash = c?.action === 'link' && c.company_id && (usedBy[c.company_id] || []).length > 1;
            if (p.row.match === 'linked' && canRelink) {        // move the customer to another company (priority_sync.relink)
                return <Autocomplete size="small" sx={{ width: '100%' }} options={companies} value={value} disableClearable={false}
                    getOptionLabel={o => o.name + (o.custname && o.custname !== p.row.custname ? ` (${o.custname})` : '')}
                    isOptionEqualToValue={(a, b) => a.company_id === b.company_id}
                    onChange={(_, v) => v ? (v.company_id !== value?.company_id && relinkTo(p.row, v)) : relinkTo(p.row, null)}
                    renderInput={pp => <TextField {...pp} variant="standard" helperText="החלפה — מעבירה את השיוך" />} />;
            }
            return <Autocomplete size="small" sx={{ width: '100%' }} options={companies} value={value} disabled={!canWrite || p.row.match === 'linked'}
                getOptionLabel={o => o.name + (o.custname && o.custname !== p.row.custname ? ` (${o.custname})` : '')}
                isOptionEqualToValue={(a, b) => a.company_id === b.company_id}
                onChange={(_, v) => set(p.row.custname, { company_id: v ? v.company_id : null, action: v ? 'link' : c?.action === 'link' ? 'skip' : c?.action || 'skip' })}
                renderInput={pp => <TextField {...pp} variant="standard" placeholder="בחירת חברה…" error={!!clash} helperText={clash ? 'החברה נבחרה ליותר מלקוח אחד' : undefined} />} />;
        } },
        { field: 'rename', headerName: 'שם', width: 150, sortable: false, renderCell: p => {
            const c = choice[p.row.custname];
            if (c?.action !== 'link' || !c.company_id) return null;
            const company = companies.find(x => x.company_id === c.company_id);
            if (!company || company.name.trim() === p.row.custdes.trim()) return <Typography variant="caption" color="text.secondary">זהה</Typography>;
            return <Tooltip title={`בפורטל: «${company.name}» · ב-Priority: «${p.row.custdes}»`}>
                <FormControlLabel sx={{ m: 0 }} control={<Checkbox size="small" checked={c.rename} disabled={!canWrite} onChange={e => set(p.row.custname, { rename: e.target.checked })} />}
                    label={<Typography variant="caption">להחליף לשם מ-Priority</Typography>} />
            </Tooltip>;
        } },
        { field: 'parent', headerName: 'חברת אם', flex: 1, minWidth: 210, sortable: false, renderCell: p => {
            const c = choice[p.row.custname];
            if (!c || c.action === 'skip') return null;
            const fromPriority = p.row.parent_custname ? `${p.row.parent_custdes || p.row.parent_custname} (מ-Priority)` : null;
            if (c.parent_custname && !c.parent_company_id) return <Chip size="small" color="info" variant="outlined" label={fromPriority || c.parent_custname}
                onDelete={canWrite ? () => set(p.row.custname, { parent_custname: null }) : undefined} />;
            const value = companies.find(x => x.company_id === c.parent_company_id) || null;
            return <Autocomplete size="small" sx={{ width: '100%' }} options={companies.filter(x => x.company_id !== c.company_id)} value={value} disabled={!canWrite}
                getOptionLabel={o => o.name} isOptionEqualToValue={(a, b) => a.company_id === b.company_id}
                onChange={(_, v) => set(p.row.custname, { parent_company_id: v ? v.company_id : null, parent_custname: null })}
                renderInput={pp => <TextField {...pp} variant="standard" placeholder={fromPriority ? `הצעה: ${fromPriority}` : 'ללא'} />} />;
        } },
    ];

    // cancel / move a link (owner 2026-10-17): done at once, apart from the wizard's batch
    const relinkTo = async (row: PsMatchRow, target: { company_id: string; name: string; custname?: string | null } | null) => {
        const cur = companies.find(x => x.company_id === row.company_id);
        const msg = target
            ? `להעביר את הלקוח ${row.custname} («${row.custdes}») מ«${cur?.name || '—'}» ל«${target.name}»?${target.custname ? ` השיוך הקודם של «${target.name}» (${target.custname}) יבוטל.` : ''} לעובדים של החברות יבוטל הקישור לאנשי הקשר — הסנכרון הבא יתאים אותם מחדש.`
            : `לבטל את השיוך של «${cur?.name || '—'}» ללקוח ${row.custname}? מספר הלקוח יימחק מדף הבית והעובדים לא יסונכרנו עם Priority עד שיוך חדש.`;
        if (!window.confirm(msg)) return;
        try {
            if (target) await api.psRelink(target.company_id, row.custname);       // moves it from the current company too
            else if (row.company_id) await api.psRelink(row.company_id, null);
            enqueueSnackbar(target ? 'השיוך הועבר' : 'השיוך בוטל', { variant: 'success' });
            setChanged(true);
            load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };

    // mapping
    const mapping = opts?.customers.mapping || [];
    const setMap = (m: PsCustMapping[]) => opts && setOpts({ ...opts, customers: { ...opts.customers, mapping: m } });
    const targets = ['name', 'about', ...sections.flatMap(s => s.fields.filter(f => f !== 'מספר לקוח ב-Priority').map(f => `field:${s.title}${SEP}${f}`))];
    const saveMapping = async () => {
        if (!opts) return;
        try { const r = await api.psSaveSettings(opts); setOpts(r.options); enqueueSnackbar('השדות נשמרו', { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); return false; }
    };

    // by batches, so the progress and every row's result are seen while it runs; the parents after every company exists
    const apply = async (dry: boolean) => {
        if (!dry && !window.confirm(`להחיל על ${chosen.length} לקוחות? חברות ישויכו / ייווצרו והנתונים יסונכרנו — גם ל-Priority לפי כיוון השדות.`)) return;
        const all = chosen.map(([custname, c]) => ({ custname, action: c.action, company_id: c.company_id, rename: c.rename }));
        const parents = chosen.filter(([, c]) => c.parent_company_id || c.parent_custname)
            .map(([custname, c]) => ({ custname, parent_company_id: c.parent_company_id, parent_custname: c.parent_company_id ? null : c.parent_custname }));
        setBusy(true);
        setOnlyErrors(false);
        const out: PsApplyResult[] = [];
        setResult({ dry, rows: [] });
        setProgress({ done: 0, total: all.length + parents.length, phase: dry ? 'בדיקה' : 'שיוך ויצירת חברות', finished: false });
        try {
            for (let i = 0; i < all.length; i += BATCH) {
                const part = all.slice(i, i + BATCH);
                try { out.push(...await api.psApply(part, first, dry)); }
                catch (e) { part.forEach(p => out.push({ custname: p.custname, action: 'error', push: {}, pull: {}, warnings: [], error: apiErrorText(e, 'הבקשה נכשלה') })); }
                setResult({ dry, rows: [...out] });
                setProgress(p => p && { ...p, done: Math.min(i + BATCH, all.length) });
            }
            if (parents.length) {
                setProgress(p => p && { ...p, phase: 'חברות אם' });
                for (let i = 0; i < parents.length; i += 100) {
                    try { out.push(...await api.psParents(parents.slice(i, i + 100), dry)); }
                    catch (e) { parents.slice(i, i + 100).forEach(p => out.push({ custname: p.custname, action: 'error', push: {}, pull: {}, warnings: [], error: apiErrorText(e, 'חברת אם') })); }
                    setResult({ dry, rows: [...out] });
                    setProgress(p => p && { ...p, done: all.length + Math.min(i + 100, parents.length) });
                }
            }
        } finally {
            setProgress(p => p && { ...p, finished: true });
            setBusy(false);
        }
        const errors = out.filter(r => r.action === 'error').length;
        enqueueSnackbar(dry ? `בדיקה הסתיימה — ${errors ? `${errors} שגיאות` : 'בלי שגיאות'}` : `הסתיים: ${out.length - errors} בוצעו, ${errors} שגיאות`, { variant: errors ? 'warning' : 'success' });
        if (!dry) { setChanged(true); setApplied(true); load(); }
    };
    // the data of every linked company, by batches: one refresh of our copy, then the progress and each company's result
    const syncCompanies = async (dry: boolean) => {
        const ids = companies.filter(c => c.custname).map(c => c.company_id);
        if (!ids.length) { enqueueSnackbar('אין חברות משויכות ללקוחות Priority', { variant: 'info' }); return; }
        if (!dry && !window.confirm(`לסנכרן עכשיו את נתוני ${ids.length} החברות המשויכות? שינויים נכתבים גם ל-Priority לפי כיוון השדות.`)) return;
        setBusy(true);
        setOnlyErrors(false);
        const out: PsApplyResult[] = [];
        setResult({ dry, rows: [] });
        setProgress({ done: 0, total: ids.length, phase: dry ? 'בדיקת נתוני חברות' : 'סנכרון נתוני חברות', finished: false });
        try {
            for (let i = 0; i < ids.length; i += BATCH) {
                const part = ids.slice(i, i + BATCH);
                try {
                    const r = await api.psCustSync(part, dry, i === 0);
                    if (Array.isArray(r)) out.push(...r.map(x => ({ ...x, custname: x.custname || null })));
                } catch (e) { part.forEach(id => out.push({ custname: null, name: companies.find(c => c.company_id === id)?.name, action: 'error', push: {}, pull: {}, warnings: [], error: apiErrorText(e, 'הבקשה נכשלה') })); }
                setResult({ dry, rows: [...out] });
                setProgress(p => p && { ...p, done: Math.min(i + BATCH, ids.length) });
            }
        } finally {
            setProgress(p => p && { ...p, finished: true });
            setBusy(false);
        }
        const errors = out.filter(r => r.action === 'error').length, changedN = out.filter(r => r.action === 'update').length;
        enqueueSnackbar(`${dry ? 'בדיקה' : 'סנכרון'} הסתיים: ${changedN} חברות ${dry ? 'ישתנו' : 'עודכנו'}, ${out.length - changedN - errors} ללא שינוי, ${errors} שגיאות`, { variant: errors ? 'warning' : 'success' });
        if (!dry) setChanged(true);
    };
    const summary = useMemo(() => {
        const r = result?.rows || [];
        return { link: r.filter(x => x.action === 'link').length, create: r.filter(x => x.action === 'create').length,
            update: r.filter(x => x.action === 'update').length, same: r.filter(x => x.action === 'unchanged').length,
            parent: r.filter(x => (x.action as string) === 'parent').length, error: r.filter(x => x.action === 'error').length };
    }, [result]);

    return (
        <Dialog open={open} onClose={() => onClose(changed)} maxWidth="xl" fullWidth PaperProps={{ sx: { height: '92vh' } }} data-testid="pc-wizard">
            <DialogTitle sx={{ pb: 1, display: 'flex', alignItems: 'center', gap: 1 }}>
                <Box sx={{ flex: 1 }}>חברות ↔ לקוחות ב-Priority</Box>
                {/* the data of every linked company — apart from the wizard's own steps (owner 2026-10-17) */}
                <Tooltip title={`סנכרון נתוני כל החברות המשויכות (לפי השדות שבשלב 2)${opts?.customers.enabled ? ` — אוטומטית כל ${opts.customers.interval_hours} שעות` : ' — הסנכרון האוטומטי כבוי'}`}>
                    <Button size="small" color="inherit" sx={{ fontWeight: 400, color: 'text.secondary' }} disabled={busy} endIcon={<MoreIcon />}
                        onClick={e => setSyncMenu(e.currentTarget)} data-testid="pc-sync-menu">נתוני החברות המשויכות</Button>
                </Tooltip>
                <Menu anchorEl={syncMenu} open={!!syncMenu} onClose={() => setSyncMenu(null)}>
                    <MenuItem onClick={() => { setSyncMenu(null); setStep(2); syncCompanies(true); }} data-testid="pc-sync-check">בדיקה לכל החברות (בלי לשנות)</MenuItem>
                    {canWrite && <MenuItem onClick={() => { setSyncMenu(null); setStep(2); syncCompanies(false); }} data-testid="pc-sync-run">סנכרון עכשיו</MenuItem>}
                </Menu>
            </DialogTitle>
            <DialogContent dividers sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                <Stepper activeStep={step} sx={{ mb: 1 }}>
                    {['התאמת חברות ללקוחות', 'שדות החברה', 'בדיקה והחלה'].map((l, i) => <Step key={l} onClick={() => setStep(i)} sx={{ cursor: 'pointer' }}><StepLabel>{l}</StepLabel></Step>)}
                </Stepper>

                {step === 0 && <>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <TextField size="small" placeholder="חיפוש לקוח / חברה" value={q} onChange={e => setQ(e.target.value)}
                            InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                        <TextField select size="small" value={show} onChange={e => setShow(e.target.value as typeof show)} sx={{ minWidth: 180 }}>
                            <MenuItem value="all">כל הלקוחות</MenuItem><MenuItem value="matched">עם התאמה</MenuItem><MenuItem value="none">בלי התאמה</MenuItem><MenuItem value="chosen">שנבחרו לפעולה</MenuItem>
                        </TextField>
                        <FormControlLabel control={<Switch checked={inactive} onChange={e => setInactive(e.target.checked)} />} label="גם לקוחות לא פעילים" />
                        <Tooltip title="טעינה מחדש מ-Priority"><IconButton onClick={() => load(true)} disabled={busy}>{busy ? <CircularProgress size={18} /> : <RefreshIcon />}</IconButton></Tooltip>
                        <Box sx={{ flex: 1 }} />
                        {canWrite && <Button size="small" onClick={() => setChoice(c => { const n = { ...c }; (data?.customers || []).filter(r => r.match === 'similar').forEach(r => { n[r.custname] = { ...n[r.custname], action: 'link', company_id: r.company_id }; }); return n; })}>לאשר את כל השמות הדומים</Button>}
                        {canCreate && <Button size="small" onClick={() => setChoice(c => { const n = { ...c }; rows.filter(r => r.match === 'none').forEach(r => { n[r.custname] = { ...n[r.custname], action: 'create', company_id: null }; }); return n; })}>חברה חדשה לכל המוצגים בלי התאמה</Button>}
                        {canWrite && <Button size="small" onClick={() => setChoice(c => { const n = { ...c }; Object.keys(n).forEach(k => { if (n[k].action === 'link') n[k] = { ...n[k], rename: true }; }); return n; })}>שם מ-Priority לכל השיוכים</Button>}
                        {canWrite && <Button size="small" onClick={() => setChoice(c => { const n = { ...c }; (data?.customers || []).filter(r => r.parent_custname).forEach(r => { n[r.custname] = { ...n[r.custname], parent_company_id: r.parent_company_id, parent_custname: r.parent_company_id ? null : r.parent_custname }; }); return n; })}>חברות אם לפי Priority</Button>}
                    </Box>
                    {data && <Typography variant="caption" color="text.secondary">
                        עותק הלקוחות מ-Priority: {data.loaded_at ? new Date(data.loaded_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—'} (רענון — כפתור הרענון; כל השאר נקרא מהעותק בלי קריאות ל-Priority) ·{' '}
                        {data.customers.length} לקוחות · {data.customers.filter(r => r.match === 'linked').length} משויכים · {data.customers.filter(r => r.match === 'name').length} באותו שם ·
                        {' '}{data.customers.filter(r => r.match === 'similar').length} בשם דומה · נבחרו לפעולה: {chosen.length}
                    </Typography>}
                    {dup && <Alert severity="warning" sx={{ py: 0 }}>אותה חברה נבחרה ליותר מלקוח אחד — רק השיוך הראשון יבוצע.</Alert>}
                    <Box sx={{ flex: 1, minHeight: 300 }}>
                        <DataGrid rows={rows} columns={columns} loading={busy && !data} density="compact" disableRowSelectionOnClick rowHeight={52}
                            initialState={{ pagination: { paginationModel: { pageSize: 50 } } }} pageSizeOptions={[25, 50, 100]}
                            localeText={heIL.components.MuiDataGrid.defaultProps.localeText} data-testid="pc-match" />
                    </Box>
                </>}

                {step === 1 && opts && <>
                    <Alert severity="info">כל שורה: עמודה של הלקוח ב-Priority ← שדה של החברה בפורטל (שם, תיאור או שדה ב«דף הבית» — קיים או חדש), ובאיזה כיוון. מספר הלקוח עצמו הוא הקישור («מספר לקוח ב-Priority»).</Alert>
                    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                        <FormControlLabel disabled={!canSettings} control={<Switch checked={opts.customers.enabled} onChange={e => setOpts({ ...opts, customers: { ...opts.customers, enabled: e.target.checked } })} />}
                            label="סנכרון אוטומטי של נתוני החברות המשויכות" />
                        <TextField disabled={!canSettings} size="small" type="number" label="כל כמה שעות" value={opts.customers.interval_hours} sx={{ width: 140 }}
                            onChange={e => setOpts({ ...opts, customers: { ...opts.customers, interval_hours: Number(e.target.value) } })} />
                        <TextField disabled={!canSettings} select size="small" label="שדה שהשתנה בשני הצדדים" value={opts.customers.conflict} sx={{ width: 220 }}
                            onChange={e => setOpts({ ...opts, customers: { ...opts.customers, conflict: e.target.value as 'portal' | 'priority' } })}>
                            <MenuItem value="portal">הפורטל קובע</MenuItem><MenuItem value="priority">Priority קובע</MenuItem>
                        </TextField>
                    </Paper>
                    <Box sx={{ overflow: 'auto', flex: 1 }}>
                        <Table size="small" stickyHeader data-testid="pc-mapping">
                            <TableHead><TableRow><TableCell>עמודה ב-Priority</TableCell><TableCell>שדה בפורטל</TableCell><TableCell>כיוון</TableCell><TableCell /></TableRow></TableHead>
                            <TableBody>{mapping.map((m, i) => {
                                const col = cols.find(c => c.column === m.column);
                                const isNew = m.target.startsWith('field:') && !targets.includes(m.target);
                                return (
                                    <TableRow key={i}>
                                        <TableCell sx={{ minWidth: 260 }}>
                                            <Autocomplete size="small" disabled={!canSettings} options={cols} value={col || null} getOptionLabel={o => `${o.label} (${o.column})`}
                                                isOptionEqualToValue={(a, b) => a.column === b.column}
                                                onChange={(_, v) => v && setMap(mapping.map((x, j) => (j === i ? { ...x, column: v.column, direction: v.writable ? x.direction : 'from_priority' } : x)))}
                                                renderInput={p => <TextField {...p} variant="standard" />} />
                                        </TableCell>
                                        <TableCell sx={{ minWidth: 320 }}>
                                            <Autocomplete size="small" freeSolo disabled={!canSettings} options={targets} value={m.target} getOptionLabel={targetLabel}
                                                onChange={(_, v) => typeof v === 'string' && v && setMap(mapping.map((x, j) => (j === i ? { ...x, target: v } : x)))}
                                                onInputChange={(_, v, reason) => {
                                                    if (reason !== 'input' || !v.trim()) return;
                                                    const known = targets.find(t => targetLabel(t) === v);
                                                    const [sec, lab] = v.includes('←') ? v.split('←').map(t => t.trim()) : ['מידע כללי', v.trim()];
                                                    if (!sec || !lab) return;
                                                    setMap(mapping.map((x, j) => (j === i ? { ...x, target: known || `field:${sec}${SEP}${lab}` } : x)));
                                                }}
                                                renderInput={p => <TextField {...p} variant="standard" helperText={isNew ? 'שדה חדש (ב«מידע כללי» — או «מקטע ← שם»)' : undefined} />} />
                                        </TableCell>
                                        <TableCell>
                                            <TextField select size="small" variant="standard" disabled={!canSettings} value={m.direction}
                                                onChange={e => setMap(mapping.map((x, j) => (j === i ? { ...x, direction: e.target.value as PsCustMapping['direction'] } : x)))}>
                                                {Object.keys(DIR).filter(k => col?.writable !== false || !['both', 'to_priority'].includes(k)).map(k => <MenuItem key={k} value={k}>{DIR[k]}</MenuItem>)}
                                            </TextField>
                                        </TableCell>
                                        <TableCell>{canSettings && <IconButton size="small" color="error" onClick={() => setMap(mapping.filter((_, j) => j !== i))} aria-label="הסרה"><DeleteIcon fontSize="small" /></IconButton>}</TableCell>
                                    </TableRow>
                                );
                            })}</TableBody>
                        </Table>
                    </Box>
                    {canSettings && <Box sx={{ display: 'flex', gap: 1 }}>
                        <Button startIcon={<AddIcon />} onClick={() => setMap([...mapping, { column: cols.find(c => !mapping.some(m => m.column === c.column))?.column || 'CUSTDESLONG', target: `field:מידע כללי${SEP}שדה חדש ${mapping.length + 1}`, direction: 'from_priority' }])}>עמודה</Button>
                        <Button variant="contained" onClick={saveMapping} data-testid="pc-save-mapping">שמירת השדות</Button>
                    </Box>}
                </>}

                {step === 2 && <>
                    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Typography variant="body2" fontWeight={600}>{chosen.length} לקוחות לפעולה: {chosen.filter(([, c]) => c.action === 'link').length} שיוך, {chosen.filter(([, c]) => c.action === 'create').length} חברות חדשות</Typography>
                        <Typography variant="caption" color="text.secondary">חברות שכבר שויכו קודם לא נכללות{linkedBefore.size ? ` (${linkedBefore.size})` : ''}.</Typography>
                        <TextField select size="small" label="בסנכרון הראשון" value={first} onChange={e => setFirst(e.target.value)} sx={{ minWidth: 300 }}>
                            <MenuItem value="fill_empty">למלא רק שדות ריקים (ערכים שונים נשארים)</MenuItem>
                            <MenuItem value="priority">Priority קובע</MenuItem>
                            <MenuItem value="portal">הפורטל קובע (נכתב ל-Priority)</MenuItem>
                        </TextField>
                        <Typography variant="caption" color="text.secondary">«בדיקה» ו«החלה» — למטה.</Typography>
                    </Paper>
                    {progress && <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }} data-testid="pc-progress">
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1, flexWrap: 'wrap' }}>
                            <Typography variant="body2" fontWeight={700} sx={{ flex: 1 }}>
                                {progress.finished ? (result?.dry ? 'הבדיקה הסתיימה' : 'הייבוא הסתיים') : `${progress.phase}…`} {progress.done} מתוך {progress.total}
                            </Typography>
                            <Chip size="small" color="primary" label={`שויכו: ${summary.link}`} />
                            <Chip size="small" color="secondary" label={`חברות חדשות: ${summary.create}`} />
                            {!!summary.parent && <Chip size="small" color="info" label={`חברות אם: ${summary.parent}`} />}
                            {!!(summary.update + summary.same) && <Chip size="small" color="primary" variant="outlined" label={`עודכנו: ${summary.update} · ללא שינוי: ${summary.same}`} />}
                            <Chip size="small" color={summary.error ? 'error' : 'success'} label={`שגיאות: ${summary.error}`} />
                            {!!summary.error && <FormControlLabel control={<Checkbox size="small" checked={onlyErrors} onChange={e => setOnlyErrors(e.target.checked)} />} label="רק שגיאות" />}
                        </Box>
                        <LinearProgress variant="determinate" value={progress.total ? (progress.done / progress.total) * 100 : 100} color={summary.error ? 'warning' : 'primary'} />
                        {progress.finished && <Alert severity={summary.error ? 'warning' : 'success'} sx={{ mt: 1 }}>
                            {result?.dry ? 'לא בוצע שינוי. ' : ''}{summary.link + summary.create + summary.update + summary.same + summary.parent} {result?.dry ? 'ייבדקו / יטופלו' : 'טופלו'} בהצלחה{summary.error ? `, ${summary.error} עם שגיאה — ראו בטבלה (סמנו «רק שגיאות»)` : ' — בלי שגיאות'}.
                        </Alert>}
                    </Paper>}
                    {result && <Box sx={{ overflow: 'auto', flex: 1 }}>
                        {result.dry && <Chip color="info" size="small" label="בדיקה — לא בוצע שינוי" sx={{ mb: 1 }} />}
                        <Table size="small" stickyHeader data-testid="pc-result">
                            <TableHead><TableRow><TableCell>לקוח</TableCell><TableCell>חברה</TableCell><TableCell>פעולה</TableCell><TableCell>שינויים</TableCell></TableRow></TableHead>
                            <TableBody>{result.rows.filter(r => !onlyErrors || r.action === 'error').map((r, i) => (
                                <TableRow key={i}>
                                    <TableCell dir="ltr">{r.custname}</TableCell><TableCell>{r.name}</TableCell>
                                    <TableCell><Chip size="small" color={r.action === 'error' ? 'error' : r.action === 'create' ? 'secondary' : (r.action as string) === 'parent' ? 'info' : r.action === 'unchanged' ? 'default' : 'primary'}
                                        label={({ error: 'שגיאה', create: 'חברה חדשה', parent: 'חברת אם', link: 'שיוך', update: result?.dry ? 'ישתנה' : 'עודכן', unchanged: 'ללא שינוי' } as Record<string, string>)[r.action as string] || r.action} /></TableCell>
                                    <TableCell>{r.error ? <Typography variant="body2" color="error">{r.error}</Typography> : <Changes r={r} cols={colLabel} />}</TableCell>
                                </TableRow>
                            ))}</TableBody>
                        </Table>
                    </Box>}
                </>}
            </DialogContent>
            <DialogActions>
                {busy && <CircularProgress size={20} sx={{ me: 1 }} />}
                <Button onClick={() => { setApplied(false); onClose(changed); }} sx={{ me: 'auto' }}>סגירה</Button>
                {step > 0 && <Button onClick={() => setStep(step - 1)}>הקודם</Button>}
                {step < 2 && <Button variant="contained" onClick={async () => { if (step === 1 && canSettings && !(await saveMapping())) return; setStep(step + 1); }}>הבא</Button>}
                {step === 2 && !applied && <Button variant="outlined" disabled={busy || !chosen.length} onClick={() => apply(true)} data-testid="pc-check">בדיקה (בלי לשנות)</Button>}
                {step === 2 && canWrite && !applied && <Button variant="contained" disabled={busy || !chosen.length} onClick={() => apply(false)} data-testid="pc-apply">החלה</Button>}
                {step === 2 && applied && <Button variant="contained" disabled={busy} onClick={() => { setApplied(false); onClose(true); }} data-testid="pc-done">סגירה</Button>}
            </DialogActions>
        </Dialog>
    );
};
