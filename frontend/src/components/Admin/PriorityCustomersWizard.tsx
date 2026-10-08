/**
 * «ניהול» → «חברות» → «Priority»: companies ↔ customers in Priority (backend services/priority_sync/customers.py).
 *   1. התאמה  — every Priority customer with the portal company it belongs to (number / name / similar name); per row:
 *               link to a company, create a new company, or skip
 *   2. שדות   — which customer column goes to which company field (name, description, a field of «דף הבית») and which way
 *   3. החלה   — the first sync rule, «בדיקה» (nothing written), then apply; plus the ongoing two-way sync of company data
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
    InputAdornment, MenuItem, Paper, Step, StepLabel, Stepper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Add as AddIcon, Delete as DeleteIcon, Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { PsApplyResult, PsCustMapping, PsCustomerColumn, PsMatch, PsMatchRow, PsOptions } from '../../types/prioritySync';
import { apiErrorText } from '../../utils/passwords';

type Action = 'link' | 'create' | 'skip';
interface Choice { action: Action; company_id: string | null }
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
    const [changed, setChanged] = useState(false);

    const load = useCallback(async (force = false) => {
        setBusy(true);
        try {
            const m = await api.psMatch(inactive, force);
            setData(m);
            const c: Record<string, Choice> = {};
            for (const r of m.customers) c[r.custname] = { action: r.match === 'linked' || r.match === 'name' ? 'link' : 'skip', company_id: r.company_id };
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
    const chosen = Object.entries(choice).filter(([, c]) => c.action !== 'skip');
    const dup = Object.values(usedBy).some(v => v.length > 1);

    const columns: GridColDef<PsMatchRow & { id: string }>[] = [
        { field: 'custname', headerName: 'מספר', width: 90, renderCell: p => <span dir="ltr">{p.row.custname}</span> },
        { field: 'custdes', headerName: 'לקוח ב-Priority', flex: 1.2, minWidth: 180,
          renderCell: p => <Box>{p.row.custdes}{p.row.inactive && <Chip size="small" label="לא פעיל" sx={{ mr: 1, height: 18 }} />}</Box> },
        { field: 'match', headerName: 'התאמה', width: 140, renderCell: p => <Chip size="small" color={MATCH[p.row.match].color} variant={p.row.match === 'none' ? 'outlined' : 'filled'}
            label={`${MATCH[p.row.match].label}${p.row.match === 'similar' ? ` ${p.row.score}%` : ''}`} /> },
        { field: 'action', headerName: 'מה לעשות', width: 160, sortable: false, renderCell: p => {
            const c = choice[p.row.custname];
            return <TextField select size="small" variant="standard" value={c?.action || 'skip'} disabled={!canWrite || p.row.match === 'linked'} onChange={e => set(p.row.custname, { action: e.target.value as Action })} sx={{ width: 140 }}>
                <MenuItem value="link">שיוך לחברה</MenuItem>{canCreate && <MenuItem value="create">חברה חדשה</MenuItem>}<MenuItem value="skip">דילוג</MenuItem>
            </TextField>;
        } },
        { field: 'company', headerName: 'חברה בפורטל', flex: 1.2, minWidth: 220, sortable: false, renderCell: p => {
            const c = choice[p.row.custname];
            if (c?.action === 'create') return <Typography variant="body2" color="secondary">תיווצר: {p.row.custdes || p.row.custname}</Typography>;
            const value = companies.find(x => x.company_id === c?.company_id) || null;
            const clash = c?.action === 'link' && c.company_id && (usedBy[c.company_id] || []).length > 1;
            return <Autocomplete size="small" sx={{ width: '100%' }} options={companies} value={value} disabled={!canWrite || p.row.match === 'linked'}
                getOptionLabel={o => o.name + (o.custname && o.custname !== p.row.custname ? ` (${o.custname})` : '')}
                isOptionEqualToValue={(a, b) => a.company_id === b.company_id}
                onChange={(_, v) => set(p.row.custname, { company_id: v ? v.company_id : null, action: v ? 'link' : c?.action === 'link' ? 'skip' : c?.action || 'skip' })}
                renderInput={pp => <TextField {...pp} variant="standard" placeholder="בחירת חברה…" error={!!clash} helperText={clash ? 'החברה נבחרה ליותר מלקוח אחד' : undefined} />} />;
        } },
    ];

    // mapping
    const mapping = opts?.customers.mapping || [];
    const setMap = (m: PsCustMapping[]) => opts && setOpts({ ...opts, customers: { ...opts.customers, mapping: m } });
    const targets = ['name', 'about', ...sections.flatMap(s => s.fields.filter(f => f !== 'מספר לקוח ב-Priority').map(f => `field:${s.title}${SEP}${f}`))];
    const saveMapping = async () => {
        if (!opts) return;
        try { const r = await api.psSaveSettings(opts); setOpts(r.options); enqueueSnackbar('השדות נשמרו', { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); return false; }
    };

    const apply = async (dry: boolean) => {
        if (!dry && !window.confirm(`להחיל על ${chosen.length} לקוחות? חברות ישויכו / ייווצרו והנתונים יסונכרנו — גם ל-Priority לפי כיוון השדות.`)) return;
        setBusy(true);
        try {
            const rows = chosen.map(([custname, c]) => ({ custname, action: c.action, company_id: c.company_id }));
            setResult({ dry, rows: await api.psApply(rows, first, dry) });
            if (!dry) { setChanged(true); enqueueSnackbar('הוחל', { variant: 'success' }); load(); }
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
        setBusy(false);
    };

    return (
        <Dialog open={open} onClose={() => onClose(changed)} maxWidth="xl" fullWidth PaperProps={{ sx: { height: '92vh' } }} data-testid="pc-wizard">
            <DialogTitle sx={{ pb: 1 }}>חברות ↔ לקוחות ב-Priority</DialogTitle>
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
                        {canWrite && <Button size="small" onClick={() => setChoice(c => { const n = { ...c }; (data?.customers || []).filter(r => r.match === 'similar').forEach(r => { n[r.custname] = { action: 'link', company_id: r.company_id }; }); return n; })}>לאשר את כל השמות הדומים</Button>}
                        {canCreate && <Button size="small" onClick={() => setChoice(c => { const n = { ...c }; rows.filter(r => r.match === 'none').forEach(r => { n[r.custname] = { action: 'create', company_id: null }; }); return n; })}>חברה חדשה לכל המוצגים בלי התאמה</Button>}
                    </Box>
                    {data && <Typography variant="caption" color="text.secondary">
                        {data.customers.length} לקוחות · {data.customers.filter(r => r.match === 'linked').length} משויכים · {data.customers.filter(r => r.match === 'name').length} באותו שם ·
                        {' '}{data.customers.filter(r => r.match === 'similar').length} בשם דומה · נבחרו לפעולה: {chosen.length} · נטען מ-Priority {new Date(data.loaded_at).toLocaleTimeString('he-IL')}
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
                        <TextField select size="small" label="בסנכרון הראשון" value={first} onChange={e => setFirst(e.target.value)} sx={{ minWidth: 300 }}>
                            <MenuItem value="fill_empty">למלא רק שדות ריקים (ערכים שונים נשארים)</MenuItem>
                            <MenuItem value="priority">Priority קובע</MenuItem>
                            <MenuItem value="portal">הפורטל קובע (נכתב ל-Priority)</MenuItem>
                        </TextField>
                        <Button variant="outlined" disabled={busy || !chosen.length} onClick={() => apply(true)} data-testid="pc-check">בדיקה (בלי לשנות)</Button>
                        {canWrite && <Button variant="contained" disabled={busy || !chosen.length} onClick={() => apply(false)} data-testid="pc-apply">החלה</Button>}
                        {busy && <CircularProgress size={20} />}
                    </Paper>
                    {result && <Box sx={{ overflow: 'auto', flex: 1 }}>
                        {result.dry && <Chip color="info" size="small" label="בדיקה — לא בוצע שינוי" sx={{ mb: 1 }} />}
                        <Table size="small" stickyHeader data-testid="pc-result">
                            <TableHead><TableRow><TableCell>לקוח</TableCell><TableCell>חברה</TableCell><TableCell>פעולה</TableCell><TableCell>שינויים</TableCell></TableRow></TableHead>
                            <TableBody>{result.rows.map((r, i) => (
                                <TableRow key={i}>
                                    <TableCell dir="ltr">{r.custname}</TableCell><TableCell>{r.name}</TableCell>
                                    <TableCell><Chip size="small" color={r.action === 'error' ? 'error' : r.action === 'create' ? 'secondary' : 'primary'} label={r.action === 'error' ? 'שגיאה' : r.action === 'create' ? 'חברה חדשה' : 'שיוך'} /></TableCell>
                                    <TableCell>{r.error ? <Typography variant="body2" color="error">{r.error}</Typography> : <Changes r={r} cols={colLabel} />}</TableCell>
                                </TableRow>
                            ))}</TableBody>
                        </Table>
                    </Box>}
                    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Typography variant="body2" sx={{ flex: 1 }}>סנכרון נתוני כל החברות המשויכות (לפי השדות שבשלב 2){opts?.customers.enabled ? ` — אוטומטית כל ${opts.customers.interval_hours} שעות` : ' — האוטומטי כבוי'}</Typography>
                        <Button size="small" disabled={busy} onClick={async () => {
                            setBusy(true);
                            try { const r = await api.psCustSync(null, true); if (Array.isArray(r)) setResult({ dry: true, rows: r.filter(x => x.action !== 'unchanged') }); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                            setBusy(false);
                        }}>בדיקה לכל החברות</Button>
                        {canWrite && <Button size="small" variant="outlined" disabled={busy} onClick={async () => {
                            if (!window.confirm('לסנכרן עכשיו את נתוני כל החברות המשויכות? שינויים נכתבים גם ל-Priority לפי כיוון השדות.')) return;
                            try { await api.psCustSync(null, false); enqueueSnackbar('הסנכרון התחיל ברקע', { variant: 'success' }); setChanged(true); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                        }}>סנכרון עכשיו</Button>}
                    </Paper>
                </>}
            </DialogContent>
            <DialogActions>
                {step > 0 && <Button onClick={() => setStep(step - 1)}>הקודם</Button>}
                {step < 2 && <Button variant="contained" onClick={async () => { if (step === 1 && canSettings && !(await saveMapping())) return; setStep(step + 1); }}>הבא</Button>}
                <Button onClick={() => onClose(changed)}>סגירה</Button>
            </DialogActions>
        </Dialog>
    );
};
