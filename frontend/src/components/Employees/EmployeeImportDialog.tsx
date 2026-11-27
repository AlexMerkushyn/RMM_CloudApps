/**
 * Employee import wizard: file → column mapping → check (dry run) → computers (with ScreenConnect) → import → report.
 * Owner 2026-11-26: Microsoft 365 only when ticked — a new row that looks like an M365 user takes every field from the source the
 * template / the person chose (ImportM365.tsx); the «מחשבים» step ties a ScreenConnect computer (and its Acronis machine) to
 * every new employee (ImportDevicesStep.tsx).
 * The server suggests a portal field for every Excel column (POST /employees/import/preview):
 *   saved   — the same header was mapped this way in an earlier import of this company
 *   label   — the header is the name of a portal field
 *   alias   — a known name of a system field (מייל, נייד, E-mail…)
 *   content — the values look like e-mails / mobile / landline numbers
 *   new     — no match: a new field named after the header (or "do not import")
 */
import React, { useMemo, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
    FormControlLabel, ListSubheader, MenuItem, Radio, RadioGroup, Step, StepLabel, Stepper, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { CloudUpload as UploadIcon, Download as TemplateIcon } from '@mui/icons-material';
import { CallMerge as MergeIcon } from '@mui/icons-material';
import { applyBulk, applyPattern, bulkRows, patternOf, type BulkFrom } from './bulkChoices';
import { api, type EmpDevices, type EmpImportDecision, type EmpImportOptions, type EmpImportPreview, type EmpImportResult, type EmpImportRow, type EmpSourceMode } from '../../api/client';
import { ImportDevicesStep, type RowDevice } from './ImportDevicesStep';
import { M365RowDialog, M365TemplatePanel } from './ImportM365';
import { applyTemplate, templateKeys } from './importSources';
import { M365SourceIcon } from './sourceIcons';
import { MergeDialog } from './MergeDialog';
import { FIELD_TYPES, TERMINATED, type EmpSettings, type FieldType } from './employeeFields';

const REASON: Record<string, [string, 'success' | 'info' | 'warning' | 'default']> = {
    saved: ['ייבוא קודם', 'success'],
    label: ['שם זהה לשדה', 'success'],
    alias: ['שם מוכר', 'info'],
    content: ['זוהה לפי התוכן', 'info'],
    new: ['לא נמצא שדה מתאים', 'warning'],
    empty: ['עמודה ריקה', 'default'],
};
const ACTION: Record<string, [string, 'success' | 'info' | 'default' | 'error' | 'warning']> = {
    create: ['חדש', 'success'], update: ['עדכון', 'info'], skip: ['דילוג', 'default'], error: ['שגיאה', 'error'],
    suggest: ['הצעת קישור', 'warning'], merge: ['איחוד', 'info'], same: ['ללא שינוי', 'default'],
};
const DECISION: Record<string, string> = { merge: 'יאוחד לפי הבחירה', separate: 'עובד נפרד', skip: 'דילוג' };

interface Mapping { target: string; label: string; type: FieldType }

interface Props {
    open: boolean;
    companyId: string;
    settings: EmpSettings;
    onClose: () => void;
    onDone: () => void;
}

const errText = (e: unknown, fb: string) => {
    const d = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    return typeof d === 'string' ? d : fb;
};

export const EmployeeImportDialog: React.FC<Props> = ({ open, companyId, settings, onClose, onDone }) => {
    const [step, setStep] = useState(0);
    const [file, setFile] = useState<File | null>(null);
    const [preview, setPreview] = useState<EmpImportPreview | null>(null);
    const [mapping, setMapping] = useState<Record<number, Mapping>>({});
    const [mode, setMode] = useState<'suggest' | 'skip' | 'add'>('suggest');
    // the check step (owner 2026-10-20): a matched row is compared and merged here, or waits as a «הצעת קישור»
    const [decisions, setDecisions] = useState<Record<string, EmpImportDecision>>({});
    const [comparing, setComparing] = useState<EmpImportRow | null>(null);
    const [matchBy, setMatchBy] = useState<'auto' | 'email' | 'phone' | 'username' | 'full_name'>('auto');
    const [remember, setRemember] = useState(true);
    const [result, setResult] = useState<EmpImportResult | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [dragOver, setDragOver] = useState(false);
    const inputRef = React.useRef<HTMLInputElement>(null);
    // Microsoft 365 (owner 2026-11-26): off by default; the template for every row, a row's choices by hand
    const [useM365, setUseM365] = useState(false);
    const [template, setTemplate] = useState<Record<string, EmpSourceMode>>({});
    const [m365Rows, setM365Rows] = useState<Record<string, Record<string, string>>>({});
    const [m365Row, setM365Row] = useState<EmpImportRow | null>(null);
    // computers of the new rows (owner 2026-11-26)
    const [devData, setDevData] = useState<EmpDevices | null>(null);
    const [devError, setDevError] = useState('');
    const [devNames, setDevNames] = useState<Record<string, string>>({});
    const [rowDevices, setRowDevices] = useState<Record<string, RowDevice>>({});
    const [pairs, setPairs] = useState<Record<string, string | null>>({});
    // «רק שורות עם התאמה» (owner 2026-11-27): the check step shows only rows like an existing employee or a Microsoft 365 user
    const [onlyMatched, setOnlyMatched] = useState(false);

    React.useEffect(() => {
        if (open) {
            setStep(0); setFile(null); setPreview(null); setMapping({}); setResult(null); setError(''); setMode('suggest'); setMatchBy('auto'); setDecisions({});
            setUseM365(false); setTemplate({}); setM365Rows({}); setDevData(null); setDevError(''); setRowDevices({}); setPairs({});
            setOnlyMatched(false);
        }
    }, [open]);
    const hasDevices = !!preview?.devices?.sc;
    const DONE = hasDevices ? 4 : 3;

    const fields = (preview?.settings ?? settings).fields.filter(f => f.visible);

    const loadPreview = async (f: File, sheet?: string | null, headerRow?: number | null) => {
        setBusy(true);
        setError('');
        try {
            const p = await api.previewEmployeeImport(companyId, f, sheet, headerRow);
            setPreview(p);
            setTemplate(p.m365?.template || {});
            setMapping(Object.fromEntries(p.columns.map(c => [c.index, { target: c.target, label: c.header || `עמודה ${c.index + 1}`, type: (c.new_type || 'text') as FieldType }])));
            setResult(null);
            setStep(1);
        } catch (e) {
            setError(errText(e, 'שגיאה בקריאת הקובץ'));
        } finally {
            setBusy(false);
        }
    };
    const pickFile = (f?: File | null) => { if (f) { setFile(f); loadPreview(f); } };

    const chosen = Object.values(mapping).filter(m => m.target !== '__ignore__' && m.target !== '__new__').map(m => m.target);
    const dupTargets = chosen.filter((t, i) => chosen.indexOf(t) !== i);
    const emptyNew = Object.values(mapping).some(m => m.target === '__new__' && !m.label.trim());
    const nothing = !Object.values(mapping).some(m => m.target !== '__ignore__');
    const nameKeys = (preview?.settings ?? settings).display_name_fields;
    const nameMapped = nameKeys.some(k => chosen.includes(k));
    const unmapped = fields.filter(f => !chosen.includes(f.key));

    const options = (dry: boolean, over: Partial<EmpImportOptions> = {}): EmpImportOptions => ({
        sheet: preview?.sheet, header_row: preview?.header_row,
        mapping: Object.entries(mapping).map(([index, m]) => ({ index: Number(index), target: m.target, label: m.label, type: m.type })),
        mode, match_by: matchBy, dry_run: dry, remember, decisions,
        m365: useM365, m365_template: template, m365_rows: m365Rows,
        ...(dry ? {} : {
            devices: Object.fromEntries(Object.entries(rowDevices).map(([row, d]) => [row, [d]])),
            // only the Acronis pairs a person set for a chosen computer
            pairs: Object.fromEntries(Object.entries(pairs).filter(([sid]) => Object.values(rowDevices).some(d => d.session_id === sid))),
        }),
        ...over,
    });
    const run = async (dry: boolean, over: Partial<EmpImportOptions> = {}) => {
        if (!file) return;
        setBusy(true);
        setError('');
        try {
            const r = await api.runEmployeeImport(companyId, file, options(dry, over));
            if (dry) {
                setDecisions(d => Object.fromEntries(Object.entries(d).filter(([row]) => r.rows.some(x => String(x.row) === row && x.compare))));
                setBulk(new Set());
            }
            setResult(r);
            setStep(dry ? 2 : DONE);
            if (!dry) onDone();
        } catch (e) {
            setError(errText(e, 'שגיאה בייבוא'));
        } finally {
            setBusy(false);
        }
    };

    const newRows = (result?.rows || []).filter(r => r.action === 'create');
    const m365Keys = preview ? templateKeys((preview.settings ?? settings).fields.map(f => f.key), chosen, preview.m365?.fields || []) : [];
    const labels = Object.fromEntries((preview?.settings ?? settings).fields.map(f => [f.key, f.label]));
    const applyToAll = (t: Record<string, EmpSourceMode>) => {
        const rows = applyTemplate(m365Rows);
        setTemplate(t);
        setM365Rows(rows);
        run(true, { m365_template: t, m365_rows: rows });
    };
    const saveRow = (row: number, choices: Record<string, string>) => {
        const rows = { ...m365Rows };
        if (Object.keys(choices).length) rows[String(row)] = choices; else delete rows[String(row)];
        setM365Rows(rows);
        setM365Row(null);
        run(true, { m365_rows: rows });
    };
    const toDevices = async () => {
        setStep(3);
        if (devData) return;
        try {
            const [d, emps] = await Promise.all([api.employeeDevices(companyId), api.getEmployees(companyId, 'all')]);
            setDevData(d);
            setDevNames(Object.fromEntries(emps.map(e => [e.id, e.full_name])));
        } catch (e) {
            setDevError(errText(e, 'לא ניתן לטעון את מחשבי החברה — אפשר להמשיך לייבוא בלי מחשבים'));
        }
    };

    const summary = useMemo(() => result && [
        [result.dry_run ? 'ייווצרו' : 'נוצרו', result.counts.create, 'success'],
        [result.dry_run ? 'הצעות קישור' : 'נשמרו כהצעות קישור', result.dry_run
            ? result.rows.filter(r => r.action === 'suggest' && !decisions[String(r.row)]).length : result.counts.suggest || 0, 'warning'],
        [result.dry_run ? 'יאוחדו' : 'אוחדו', result.dry_run ? Object.values(decisions).filter(d => d.action === 'merge').length : result.counts.merge || 0, 'info'],
        ['ללא שינוי', result.counts.same || 0, 'default'],
        [result.dry_run ? 'ידולגו' : 'דולגו', result.counts.skip, 'default'],
        ['שגיאות', result.counts.error, 'error'],
    ] as [string, number, 'success' | 'info' | 'default' | 'error' | 'warning'][], [result, decisions]);
    const decide = (row: number, d: EmpImportDecision | null) => {
        setBulk(b => { const n = new Set(b); n.delete(String(row)); return n; });
        setDecisions(prev => {
            const n = { ...prev };
            if (d) n[String(row)] = d; else delete n[String(row)];
            return n;
        });
    };
    // «לאחד את כל ההשלמות»: rows where the file only fills empty fields (no choice needed) are merged as they are
    const toImport = (result?.counts.create ?? 0) + (result?.counts.update ?? 0) + (result?.counts.suggest ?? 0)
        - Object.values(decisions).filter(d => d.action === 'skip').length;
    // «לכל השורות» (bulkChoices.ts): one choice for the matched rows a person has not decided by hand; `bulk` remembers the rows it decided
    const [bulk, setBulk] = useState<Set<string>>(new Set());
    const bulkable = bulkRows(result?.rows || [], decisions, bulk);
    const decideAll = (from: BulkFrom) => {
        const r = applyBulk(result?.rows || [], decisions, bulk, from);
        setDecisions(r.decisions);
        setBulk(r.bulk);
    };
    const fillOnly = (result?.rows || []).filter(r => r.compare && !r.compare.blocked && r.compare.conflicts === 0 && !decisions[String(r.row)]);
    const isMatched = (r: EmpImportRow) => !!(r.match || r.compare || (r.m365 && !r.m365.rejected));
    const matchedCount = (result?.rows || []).filter(isMatched).length;
    const shownRows = (result?.rows || []).filter(r => !onlyMatched || isMatched(r));

    return (
        <Dialog open={open} onClose={() => !busy && onClose()} fullWidth maxWidth="lg" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700, pb: 1 }}>ייבוא עובדים מ-Excel</DialogTitle>
            <DialogContent dividers>
                <Stepper activeStep={step} alternativeLabel sx={{ mb: 2.5 }}>
                    {['בחירת קובץ', 'התאמת עמודות', 'בדיקה', ...(hasDevices ? ['מחשבים'] : []), 'סיום'].map(l => <Step key={l}><StepLabel>{l}</StepLabel></Step>)}
                </Stepper>

                {step === 0 && (
                    <>
                        <Box role="button" tabIndex={0} aria-label="בחירת קובץ Excel"
                            onClick={() => inputRef.current?.click()}
                            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inputRef.current?.click(); } }}
                            onDragOver={e => { e.preventDefault(); setDragOver(true); }} onDragLeave={() => setDragOver(false)}
                            onDrop={e => { e.preventDefault(); setDragOver(false); pickFile(e.dataTransfer.files[0]); }}
                            sx={{ border: '2px dashed', borderColor: dragOver ? 'primary.main' : 'divider', borderRadius: 3, py: 5, textAlign: 'center',
                                cursor: 'pointer', bgcolor: dragOver ? 'rgba(37,99,235,.06)' : 'rgba(15,23,42,.02)', outline: 'none',
                                '&:hover, &:focus-visible': { borderColor: 'primary.light' } }}>
                            {busy ? <CircularProgress /> : <UploadIcon sx={{ fontSize: 44, color: 'text.disabled' }} />}
                            <Typography fontWeight={600} sx={{ mt: 1 }}>גררו קובץ לכאן או לחצו לבחירה</Typography>
                            <Typography variant="caption" color="text.secondary">Excel ‏(‎.xlsx, ‎.xls) או CSV, עד 10MB ו-5,000 שורות</Typography>
                            <input ref={inputRef} type="file" hidden accept=".xlsx,.xlsm,.xls,.ods,.csv" onChange={e => { pickFile(e.target.files?.[0]); e.target.value = ''; }} />
                        </Box>
                        <Alert severity="info" sx={{ mt: 2 }} action={<Button size="small" startIcon={<TemplateIcon />} onClick={() => api.downloadEmployeeTemplate(companyId)}>הורדת תבנית</Button>}>
                            בשלב הבא תראו לאיזה שדה בפורטל תיכנס כל עמודה, ותוכלו לשנות. כותרות שזהות לשמות השדות מזוהות אוטומטית —
                            התבנית מכילה את העמודות של החברה בסדר הנכון.
                        </Alert>
                    </>
                )}

                {step === 1 && preview && (
                    <>
                        <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                            <Typography variant="body2"><b><bdi>{preview.filename}</bdi></b> · {preview.rows} שורות</Typography>
                            {preview.sheets.length > 1 && (
                                <TextField select size="small" label="גיליון" value={preview.sheet} sx={{ minWidth: 160 }}
                                    onChange={e => file && loadPreview(file, e.target.value, null)}>
                                    {preview.sheets.map(s => <MenuItem key={s} value={s}>{s}</MenuItem>)}
                                </TextField>
                            )}
                            <TextField select size="small" label="שורת הכותרות" value={preview.header_row} sx={{ width: 140 }}
                                onChange={e => file && loadPreview(file, preview.sheet, Number(e.target.value))}>
                                {Array.from({ length: 10 }, (_, i) => i + 1).map(n => <MenuItem key={n} value={n}>שורה {n}</MenuItem>)}
                            </TextField>
                            {busy && <CircularProgress size={20} />}
                        </Box>
                        <TableContainer sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: '52vh' }}>
                            <Table size="small" stickyHeader>
                                <TableHead>
                                    <TableRow>
                                        <TableCell sx={{ width: '30%' }}>עמודה בקובץ</TableCell>
                                        <TableCell>דוגמאות</TableCell>
                                        <TableCell sx={{ width: '34%' }}>שדה בפורטל</TableCell>
                                    </TableRow>
                                </TableHead>
                                <TableBody>
                                    {preview.columns.map(c => {
                                        const m = mapping[c.index];
                                        const dup = m && dupTargets.includes(m.target);
                                        const [reason, tone] = REASON[c.reason] ?? ['', 'default'];
                                        const changed = m && m.target !== c.target;
                                        return (
                                            <TableRow key={c.index} sx={{ opacity: m?.target === '__ignore__' ? 0.55 : 1 }}>
                                                <TableCell>
                                                    <Typography variant="body2" fontWeight={600}>{c.header || <i>(ללא כותרת)</i>}</Typography>
                                                    <Typography variant="caption" color="text.secondary">עמודה {c.index + 1} · {c.filled} ערכים</Typography>
                                                </TableCell>
                                                <TableCell sx={{ maxWidth: 260 }}>
                                                    <Typography variant="caption" color="text.secondary" component="div" noWrap title={c.samples.join(' · ')}>
                                                        {c.samples.length ? c.samples.join(' · ') : '—'}
                                                    </Typography>
                                                </TableCell>
                                                <TableCell>
                                                    <TextField select size="small" fullWidth value={m?.target ?? '__ignore__'} error={dup}
                                                        inputProps={{ 'aria-label': `שדה עבור ${c.header || `עמודה ${c.index + 1}`}` }}
                                                        onChange={e => setMapping(prev => ({ ...prev, [c.index]: { ...prev[c.index], target: e.target.value } }))}
                                                        helperText={dup ? 'השדה נבחר ליותר מעמודה אחת' : undefined}>
                                                        <ListSubheader>שדות בפורטל</ListSubheader>
                                                        {fields.map(f => <MenuItem key={f.key} value={f.key}>{f.label}</MenuItem>)}
                                                        <MenuItem value={TERMINATED}>תאריך עזיבה (סטטוס עובד)</MenuItem>
                                                        <ListSubheader>אחר</ListSubheader>
                                                        <MenuItem value="__new__">שדה חדש</MenuItem>
                                                        <MenuItem value="__ignore__">לא לייבא</MenuItem>
                                                    </TextField>
                                                    {m?.target === '__new__' && (
                                                        <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
                                                            <TextField size="small" label="שם השדה החדש" value={m.label} error={!m.label.trim()} sx={{ flex: 1 }}
                                                                onChange={e => setMapping(prev => ({ ...prev, [c.index]: { ...prev[c.index], label: e.target.value } }))} />
                                                            <TextField select size="small" label="סוג" value={m.type} sx={{ width: 130 }}
                                                                onChange={e => setMapping(prev => ({ ...prev, [c.index]: { ...prev[c.index], type: e.target.value as FieldType } }))}>
                                                                {FIELD_TYPES.map(t => <MenuItem key={t.value} value={t.value}>{t.label}</MenuItem>)}
                                                            </TextField>
                                                        </Box>
                                                    )}
                                                    {reason && !changed && (
                                                        <Chip size="small" variant="outlined" color={tone} label={reason} sx={{ mt: 0.75 }} />
                                                    )}
                                                </TableCell>
                                            </TableRow>
                                        );
                                    })}
                                </TableBody>
                            </Table>
                        </TableContainer>
                        {!nameMapped && (
                            <Alert severity="warning" sx={{ mt: 1.5 }}>
                                אף עמודה לא מוגדרת לשם העובד ({nameKeys.map(k => fields.find(f => f.key === k)?.label || k).join(' + ')}).
                                עובדים יקבלו שם מהדוא"ל או «עובד ללא שם».
                            </Alert>
                        )}
                        {unmapped.length > 0 && (
                            <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
                                שדות שלא ימולאו מהקובץ: {unmapped.map(f => f.label).join(', ')}
                            </Typography>
                        )}
                    </>
                )}

                {step >= 1 && preview && (
                    <Box sx={{ mt: 2, display: step === 1 ? 'grid' : 'none', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2 }}>
                        <Box>
                            <Typography variant="subtitle2">עובד שכבר קיים בפורטל</Typography>
                            <RadioGroup value={mode} onChange={e => setMode(e.target.value as typeof mode)}>
                                <FormControlLabel value="suggest" control={<Radio size="small" />} label="להשוות ולבחור (בשלב הבדיקה כאן, או אחר כך ב«הצעות קישור») — ערכים ריקים בקובץ לא מוחקים" />
                                <FormControlLabel value="skip" control={<Radio size="small" />} label="לדלג עליו" />
                                <FormControlLabel value="add" control={<Radio size="small" />} label="להוסיף בכל זאת כעובד נוסף" />
                            </RadioGroup>
                        </Box>
                        <Box>
                            <TextField select size="small" fullWidth label="זיהוי עובד קיים לפי" value={matchBy} disabled={mode === 'add'}
                                onChange={e => setMatchBy(e.target.value as typeof matchBy)}>
                                <MenuItem value="auto">דוא"ל, אחר כך טלפון, אחר כך שם (כמו בכל המקורות)</MenuItem>
                                <MenuItem value="email">דוא"ל</MenuItem>
                                <MenuItem value="phone">טלפון</MenuItem>
                                <MenuItem value="username">שם משתמש</MenuItem>
                                <MenuItem value="full_name">שם העובד</MenuItem>
                            </TextField>
                            <FormControlLabel sx={{ mt: 1 }} control={<Checkbox size="small" checked={remember} onChange={e => setRemember(e.target.checked)} />}
                                label={<Typography variant="body2">לזכור את ההתאמה לייבוא הבא של החברה</Typography>} />
                            <Tooltip title={preview.m365?.available ? '' : preview.m365?.reason || ''}>
                                <FormControlLabel sx={{ display: 'flex' }} disabled={!preview.m365?.available}
                                    control={<Checkbox size="small" checked={useM365} onChange={e => setUseM365(e.target.checked)} data-testid="import-m365" />}
                                    label={<Box>
                                        <Typography variant="body2" sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}><M365SourceIcon sx={{ fontSize: 18 }} /> לבדוק התאמה מול Microsoft 365</Typography>
                                        <Typography variant="caption" color="text.secondary">
                                            {preview.m365?.available ? `עובדים חדשים יושוו ל-${preview.m365.users} משתמשי Microsoft 365 של החברה, ותבחרו מאיפה לקחת כל שדה`
                                                : preview.m365?.reason}
                                        </Typography>
                                    </Box>} />
                            </Tooltip>
                        </Box>
                    </Box>
                )}

                {(step === 2 || step === DONE) && result && (
                    <>
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                            {summary!.map(([l, n, tone]) => <Chip key={l} color={tone} variant={n ? 'filled' : 'outlined'} label={`${l}: ${n}`} />)}
                            {!!result.warnings && <Chip color="warning" variant="outlined" label={`שורות עם הערות: ${result.warnings}`} />}
                        </Box>
                        <Alert severity={result.dry_run ? 'info' : result.counts.error ? 'warning' : 'success'} sx={{ mb: 1.5 }}>
                            {result.dry_run ? 'זו בדיקה בלבד — עדיין לא נשמר דבר. אם הכל נראה נכון, לחצו «ייבוא».' : 'הייבוא הושלם.'}
                            {result.new_fields.length > 0 && <> {result.dry_run ? 'ייווצרו' : 'נוצרו'} שדות חדשים: {result.new_fields.join(', ')}.</>}
                            {Object.keys(result.added_options).length > 0 && <> נוספו אפשרויות: {Object.entries(result.added_options).map(([f, o]) => `${f} (${o.join(', ')})`).join('; ')}.</>}
                        </Alert>
                        {result.dry_run && useM365 && m365Keys.length > 0 && (
                            <M365TemplatePanel keys={m365Keys} labels={labels} template={template} busy={busy} matched={result.counts.m365 || 0}
                                manual={Object.values(m365Rows).filter(r => Object.keys(r).some(k => k !== '__link__')).length} onApply={applyToAll} />
                        )}
                        {result.dry_run && result.rows.some(r => r.compare) && (
                            <Alert severity="info" sx={{ mb: 1.5 }} action={fillOnly.length > 0 && <Button size="small" onClick={() => fillOnly.forEach(r => decide(r.row, { action: 'merge', choices: {} }))}
                                data-testid="import-merge-fill">לאחד את כל ההשלמות ({fillOnly.length})</Button>}>
                                שורות שדומות לעובד קיים (לפי מייל, טלפון או שם) לא משנות אותו לבד. «השוואה ובחירה» — מאחדים כאן ובוחרים ערך בכל שדה שונה;
                                שורה בלי בחירה תחכה כ«הצעת קישור» בדף «עובדים».
                            </Alert>
                        )}
                        {result.dry_run && bulkable.length > 0 && (
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }} data-testid="import-bulk">
                                <Typography variant="body2" fontWeight={600}>לכל השורות שדומות לעובד קיים ({bulkable.length}):</Typography>
                                <Button size="small" variant="outlined" onClick={() => decideAll('file')} data-testid="import-bulk-file">להשאיר את הערכים מהקובץ (Excel)</Button>
                                <Button size="small" variant="outlined" onClick={() => decideAll('existing')} data-testid="import-bulk-existing">להשאיר את הערכים הקיימים</Button>
                                <Typography variant="caption" color="text.secondary">
                                    שדה ריק בצד שנבחר לא מוחק את הצד השני. הסטטוס (פעיל / לא פעיל) לא משתנה בבחירה הזו, ושורות שבחרתם בהן ידנית לא משתנות. אפשר לשנות שורה בודדת ב«השוואה ובחירה».
                                </Typography>
                            </Box>
                        )}
                        {matchedCount > 0 && (
                            <FormControlLabel sx={{ mb: 0.5 }} label={`להציג רק שורות עם התאמה — לעובד קיים או ל-Microsoft 365 (${matchedCount} מתוך ${result.rows.length})`}
                                control={<Checkbox size="small" checked={onlyMatched} onChange={e => setOnlyMatched(e.target.checked)} data-testid="import-only-matched" />} />
                        )}
                        <TableContainer sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: '45vh' }}>
                            <Table size="small" stickyHeader>
                                <TableHead><TableRow><TableCell>שורה</TableCell><TableCell>עובד</TableCell><TableCell>פעולה</TableCell><TableCell>הערות</TableCell></TableRow></TableHead>
                                <TableBody>
                                    {shownRows.map(r => {
                                        const [label, tone] = ACTION[r.action] || [r.action, 'default'];
                                        const dec = decisions[String(r.row)];
                                        return (
                                            <TableRow key={r.row} data-testid="import-row">
                                                <TableCell>{r.row}</TableCell>
                                                <TableCell>{r.name}</TableCell>
                                                <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                                    <Chip size="small" color={dec ? 'info' : tone} label={dec ? DECISION[dec.action] : label} />
                                                    {result.dry_run && r.compare && <Box sx={{ mt: 0.5, display: 'flex', gap: 0.5 }}>
                                                        <Button size="small" variant="outlined" startIcon={<MergeIcon />} onClick={() => setComparing(r)} data-testid="import-compare">השוואה ובחירה</Button>
                                                        {dec && <Button size="small" onClick={() => decide(r.row, null)}>ביטול הבחירה</Button>}
                                                    </Box>}
                                                </TableCell>
                                                <TableCell sx={{ fontSize: 13, color: 'text.secondary' }}>
                                                    {r.match && <div>נמצא עובד קיים לפי {r.match.by}: <b>{r.match.name}</b></div>}
                                                    {r.m365 && (
                                                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap', mb: 0.25 }} data-testid="import-m365-row">
                                                            <M365SourceIcon sx={{ fontSize: 18, opacity: r.m365.rejected ? 0.4 : 1 }} />
                                                            <span>{r.m365.rejected ? 'לא יקושר ל-Microsoft 365 (סימנתם «לא אותו אדם»)'
                                                                : <>Microsoft 365 לפי {r.m365.by}: <b><bdi>{r.m365.name}</bdi></b>
                                                                    {r.m365.fields.some(f => f.manual) && <i> · נבחר ידנית</i>}
                                                                    {r.m365.waiting && <i> · ממתין ב«אישור לעובדים» — יאושר בייבוא</i>}</>}</span>
                                                            {result.dry_run && <Button size="small" onClick={() => setM365Row(r)} data-testid="import-m365-choose">בחירת מקור</Button>}
                                                        </Box>
                                                    )}
                                                    {(r.changes || []).map(ch => <div key={ch.label}>{ch.label}: <s style={{ opacity: 0.6 }}><bdi>{ch.old || '(ריק)'}</bdi></s> ← <bdi>{ch.new || '(ריק)'}</bdi>
                                                        {ch.priority && <i> — מקושר ל-Priority: יחכה ל«שליחה ל-Priority»</i>}</div>)}
                                                    {r.action === 'update' && r.changes && !r.changes.length && <div>אין שינוי</div>}
                                                    {[r.reason, ...r.problems].filter(Boolean).join(' · ')}
                                                </TableCell>
                                            </TableRow>
                                        );
                                    })}
                                </TableBody>
                            </Table>
                        </TableContainer>
                        {result.total_rows > result.rows.length && (
                            <Typography variant="caption" color="text.secondary">מוצגות {result.rows.length} מתוך {result.total_rows} שורות</Typography>
                        )}
                    </>
                )}
                {step === 3 && hasDevices && (
                    <ImportDevicesStep data={devData} error={devError} rows={newRows} names={devNames} devices={rowDevices} pairs={pairs}
                        onDevices={setRowDevices} onPairs={setPairs} />
                )}
                {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
            </DialogContent>
            <M365RowDialog row={m365Row} onClose={() => setM365Row(null)} onSave={c => m365Row && saveRow(m365Row.row, c)} />
            <MergeDialog companyId={companyId} onClose={() => setComparing(null)} onDone={() => setComparing(null)}
                target={comparing?.compare ? { kind: 'local', preview: comparing.compare, title: `שורה ${comparing.row} בקובץ מול «${comparing.match?.name || ''}»`,
                    initial: decisions[String(comparing.row)]?.choices, others: bulkable.filter(r => r.row !== comparing.row).length } : null}
                onChoose={c => {
                    if (!comparing) return;
                    if (c.all && comparing.compare) {           // «לאחד ולהחיל על כל השורות» (owner 2026-11-27)
                        const r = applyPattern(result?.rows || [], decisions, bulk, patternOf(comparing.compare, c.choices || {}), comparing.row);
                        r.decisions[String(comparing.row)] = { action: 'merge', choices: c.choices };
                        r.bulk.delete(String(comparing.row));
                        setDecisions(r.decisions);
                        setBulk(r.bulk);
                    } else decide(comparing.row, { action: c.action, choices: c.choices });
                    setComparing(null);
                }} />
            <DialogActions sx={{ p: 2 }}>
                {step === 1 && <Button onClick={() => setStep(0)} disabled={busy}>קובץ אחר</Button>}
                {step === 2 && <Button onClick={() => setStep(1)} disabled={busy}>חזרה להתאמה</Button>}
                {step === 3 && hasDevices && <Button onClick={() => setStep(2)} disabled={busy}>חזרה לבדיקה</Button>}
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose} disabled={busy}>{step === DONE ? 'סגירה' : 'ביטול'}</Button>
                {step === 1 && (
                    <Tooltip title={dupTargets.length ? 'אותו שדה נבחר לשתי עמודות' : emptyNew ? 'לשדה חדש צריך שם' : ''}>
                        <span>
                            <Button variant="contained" disabled={busy || nothing || !!dupTargets.length || emptyNew} onClick={() => run(true)}
                                startIcon={busy ? <CircularProgress size={16} color="inherit" /> : undefined}>בדיקה</Button>
                        </span>
                    </Tooltip>
                )}
                {step === 2 && hasDevices && newRows.length > 0 && (
                    <Button variant="contained" disabled={busy || !result} onClick={toDevices} data-testid="import-to-devices">
                        הבא: מחשבים ({newRows.length} עובדים חדשים)
                    </Button>
                )}
                {(step === 2 && !(hasDevices && newRows.length > 0) || step === 3 && hasDevices) && (
                    <Button variant="contained" color="success" disabled={busy || !result || toImport === 0}
                        onClick={() => run(false)} startIcon={busy ? <CircularProgress size={16} color="inherit" /> : <UploadIcon />}>
                        ייבוא ({toImport})
                    </Button>
                )}
            </DialogActions>
        </Dialog>
    );
};
