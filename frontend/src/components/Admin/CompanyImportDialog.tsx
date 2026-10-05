/**
 * «ניהול» → «חברות» → «ייבוא מאקסל»: file → column mapping → check (dry run) → import → report.
 * One row = one company. Every column goes where the user picks: a company property, the description / tags of
 * «דף הבית», a field of a «דף הבית» section, a contact, or a new field in a chosen section — the values appear on the
 * company's «בית» page. The server suggests the target of each column (POST /companies/import/preview):
 *   saved — an earlier import · label — the header is the name · alias — a known name · content — by the values
 *   new — a new field named after the header · empty — an empty column (not imported)
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
    ListSubheader, MenuItem, Radio, RadioGroup, Step, StepLabel, Stepper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
    TextField, Tooltip, Typography,
} from '@mui/material';
import { CloudUpload as UploadIcon, Download as TemplateIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type CoImportPreview, type CoImportResult } from '../../api/client';
import type { HomeTemplate } from '../../types/portfolioHome';
import { FIELD_TYPES } from '../PortfolioHome/homeUtil';
import { apiErrorText } from '../../utils/passwords';

const REASON: Record<string, [string, 'success' | 'info' | 'warning' | 'default']> = {
    saved: ['כמו בייבוא הקודם', 'success'], label: ['שם זהה', 'success'], alias: ['שם מוכר', 'info'],
    content: ['זוהה לפי התוכן', 'info'], new: ['אין שדה מתאים — שדה חדש', 'warning'], empty: ['עמודה ריקה', 'default'],
};
const ACTION: Record<string, [string, 'success' | 'info' | 'default' | 'error']> = {
    create: ['חברה חדשה', 'success'], update: ['עדכון', 'info'], skip: ['דילוג', 'default'], error: ['שגיאה', 'error'],
};

interface Mapping { target: string; label: string; type: string; section: string }

export const CompanyImportDialog: React.FC<{ open: boolean; onClose: () => void; onDone: () => void }> = ({ open, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [step, setStep] = useState(0);
    const [file, setFile] = useState<File | null>(null);
    const [preview, setPreview] = useState<CoImportPreview | null>(null);
    const [mapping, setMapping] = useState<Record<number, Mapping>>({});
    const [mode, setMode] = useState<'skip' | 'update'>('skip');
    const [remember, setRemember] = useState(true);
    const [toTemplate, setToTemplate] = useState(true);
    const [result, setResult] = useState<CoImportResult | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [dragOver, setDragOver] = useState(false);
    const [templates, setTemplates] = useState<HomeTemplate[]>([]);
    const [templateId, setTemplateId] = useState<number | null>(null);   // «דף הבית» of new companies
    const inputRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        if (!open) return;
        setStep(0); setFile(null); setPreview(null); setMapping({}); setResult(null); setError(''); setMode('skip');
        api.homeTemplates().then(l => { setTemplates(l); setTemplateId(l.find(t => t.is_default)?.id ?? null); }).catch(() => setTemplates([]));
    }, [open]);

    const loadPreview = async (f: File, sheet?: string | null, headerRow?: number | null, tpl: number | null = templateId) => {
        setBusy(true);
        setError('');
        try {
            const p = await api.previewCompanyImport(f, sheet, headerRow, tpl);
            setPreview(p);
            setMapping(Object.fromEntries(p.columns.map(c => [c.index, { target: c.target, label: c.label, type: c.type, section: c.section }])));
            setResult(null);
            setStep(1);
        } catch (e) { setError(apiErrorText(e, 'שגיאה בקריאת הקובץ')); } finally { setBusy(false); }
    };
    const pickFile = (f?: File | null) => { if (f) { setFile(f); loadPreview(f); } };
    const setCol = (i: number, patch: Partial<Mapping>) => setMapping(prev => ({ ...prev, [i]: { ...prev[i], ...patch } }));

    const cat = preview?.catalog;
    const labelOf = useMemo(() => {
        const m: Record<string, string> = {};
        cat?.props.forEach(p => { m[p.key] = p.label; });
        cat?.fields.forEach(f => { m[f.key] = `${f.section} ← ${f.label}`; });
        cat?.contacts.forEach(c => { m[c.key] = c.label; });
        return m;
    }, [cat]);
    const sectionsOf = useMemo(() => [...new Set(cat?.fields.map(f => f.section) || [])], [cat]);
    const chosen = Object.values(mapping).map(m => m.target).filter(t => t !== '__ignore__' && t !== '__new__');
    const dupTargets = chosen.filter((t, i) => chosen.indexOf(t) !== i);
    const newKeys = Object.values(mapping).filter(m => m.target === '__new__').map(m => `${m.section.trim()}|${m.label.trim()}`);
    const emptyNew = Object.values(mapping).some(m => m.target === '__new__' && (!m.label.trim() || !m.section.trim()));
    const nameMapped = chosen.includes('name');
    const blocker = !nameMapped ? 'בחרו עמודה לשם החברה' : dupTargets.length ? `יעד נבחר ליותר מעמודה אחת: ${[...new Set(dupTargets)].map(t => labelOf[t]).join(', ')}`
        : emptyNew ? 'לשדה חדש צריך שם וסעיף' : newKeys.length !== new Set(newKeys).size ? 'שני שדות חדשים באותו שם ובאותו סעיף' : '';

    const run = async (dry: boolean) => {
        if (!file || !preview) return;
        setBusy(true);
        setError('');
        try {
            const r = await api.runCompanyImport(file, {
                sheet: preview.sheet, header_row: preview.header_row, mode, dry_run: dry, remember, add_to_template: toTemplate, template_id: templateId,
                mapping: Object.entries(mapping).map(([index, m]) => ({ index: Number(index), ...m })),
            });
            setResult(r);
            setStep(dry ? 2 : 3);
            if (!dry) { onDone(); enqueueSnackbar(`נוצרו ${r.counts.create} חברות, עודכנו ${r.counts.update}`, { variant: 'success' }); }
        } catch (e) { setError(apiErrorText(e, 'שגיאה בייבוא')); } finally { setBusy(false); }
    };

    const summary = result ? ([
        [result.dry_run ? 'ייווצרו' : 'נוצרו', result.counts.create, 'success'], [result.dry_run ? 'יעודכנו' : 'עודכנו', result.counts.update, 'info'],
        [result.dry_run ? 'ידולגו' : 'דולגו', result.counts.skip, 'default'], ['שגיאות', result.counts.error, 'error'],
    ] as [string, number, 'success' | 'info' | 'default' | 'error'][]) : [];

    return (
        <Dialog open={open} onClose={() => !busy && onClose()} fullWidth maxWidth="lg" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700, pb: 1 }}>ייבוא חברות מ-Excel</DialogTitle>
            <DialogContent dividers>
                <Stepper activeStep={step} alternativeLabel sx={{ mb: 2.5 }}>
                    {['בחירת קובץ', 'מה נכנס לאן', 'בדיקה', 'סיום'].map(l => <Step key={l}><StepLabel>{l}</StepLabel></Step>)}
                </Stepper>

                {step === 0 && (
                    <>
                        <Box role="button" tabIndex={0} aria-label="בחירת קובץ Excel" data-testid="company-import-drop"
                            onClick={() => inputRef.current?.click()}
                            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inputRef.current?.click(); } }}
                            onDragOver={e => { e.preventDefault(); setDragOver(true); }} onDragLeave={() => setDragOver(false)}
                            onDrop={e => { e.preventDefault(); setDragOver(false); pickFile(e.dataTransfer.files[0]); }}
                            sx={{ border: '2px dashed', borderColor: dragOver ? 'primary.main' : 'divider', borderRadius: 3, py: 5, textAlign: 'center', cursor: 'pointer',
                                bgcolor: dragOver ? 'rgba(37,99,235,.06)' : 'rgba(15,23,42,.02)', outline: 'none', '&:hover, &:focus-visible': { borderColor: 'primary.light' } }}>
                            {busy ? <CircularProgress /> : <UploadIcon sx={{ fontSize: 44, color: 'text.disabled' }} />}
                            <Typography fontWeight={600} sx={{ mt: 1 }}>גררו קובץ לכאן או לחצו לבחירה</Typography>
                            <Typography variant="caption" color="text.secondary">Excel ‏(‎.xlsx, ‎.xls) או CSV, עד 10MB ו-5,000 שורות · כל שורה היא חברה</Typography>
                            <input ref={inputRef} type="file" hidden accept=".xlsx,.xlsm,.xls,.ods,.csv" data-testid="company-import-file"
                                onChange={e => { pickFile(e.target.files?.[0]); e.target.value = ''; }} />
                        </Box>
                        <Alert severity="info" sx={{ mt: 2 }} action={<Button size="small" startIcon={<TemplateIcon />}
                            onClick={() => api.downloadCompaniesTemplate().catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))}>הורדת תבנית</Button>}>
                            בשלב הבא תבחרו לכל עמודה לאן היא נכנסת: שם החברה, חברת אם, שדה ב«דף הבית» (טלפון, כתובת, רשת, שירותים…), איש קשר — או שדה חדש.
                            הערכים יופיעו בדף «בית» של כל חברה. התבנית מכילה את כל שדות דף הבית.
                        </Alert>
                    </>
                )}

                {step === 1 && preview && cat && (
                    <>
                        <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                            <Typography variant="body2"><b><bdi>{preview.filename}</bdi></b> · {preview.rows} חברות</Typography>
                            {preview.sheets.length > 1 && (
                                <TextField select size="small" label="גיליון" value={preview.sheet} sx={{ minWidth: 160 }} onChange={e => file && loadPreview(file, e.target.value, null)}>
                                    {preview.sheets.map(s => <MenuItem key={s} value={s}>{s}</MenuItem>)}
                                </TextField>
                            )}
                            <TextField select size="small" label="שורת הכותרות" value={preview.header_row} sx={{ width: 140 }} onChange={e => file && loadPreview(file, preview.sheet, Number(e.target.value))}>
                                {Array.from({ length: 10 }, (_, i) => i + 1).map(n => <MenuItem key={n} value={n}>שורה {n}</MenuItem>)}
                            </TextField>
                            {templates.length > 1 && (
                                <TextField select size="small" label="תבנית דף הבית לחברות החדשות" value={templateId ?? ''} sx={{ minWidth: 240 }} data-testid="import-template"
                                    onChange={e => { const id = Number(e.target.value); setTemplateId(id); if (file) loadPreview(file, preview.sheet, preview.header_row, id); }}>
                                    {templates.map(t => <MenuItem key={t.id} value={t.id}>{t.name}{t.is_default ? ' (ברירת מחדל)' : ''}</MenuItem>)}
                                </TextField>
                            )}
                            {busy && <CircularProgress size={20} />}
                        </Box>
                        <TableContainer sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: '50vh' }}>
                            <Table size="small" stickyHeader>
                                <TableHead><TableRow>
                                    <TableCell sx={{ width: '24%' }}>עמודה בקובץ</TableCell><TableCell>דוגמאות</TableCell><TableCell sx={{ width: '42%' }}>נכנס אל</TableCell>
                                </TableRow></TableHead>
                                <TableBody>
                                    {preview.columns.map(c => {
                                        const m = mapping[c.index];
                                        const dup = m && dupTargets.includes(m.target);
                                        const [reason, tone] = REASON[c.reason] ?? ['', 'default'];
                                        return (
                                            <TableRow key={c.index} sx={{ opacity: m?.target === '__ignore__' ? 0.55 : 1 }} data-testid="import-column">
                                                <TableCell>
                                                    <Typography variant="body2" fontWeight={600}>{c.header || <i>(ללא כותרת)</i>}</Typography>
                                                    <Typography variant="caption" color="text.secondary">עמודה {c.index + 1} · {c.filled} ערכים</Typography>
                                                </TableCell>
                                                <TableCell sx={{ maxWidth: 240 }}>
                                                    <Typography variant="caption" color="text.secondary" component="div" noWrap title={c.samples.join(' · ')}>{c.samples.length ? c.samples.join(' · ') : '—'}</Typography>
                                                </TableCell>
                                                <TableCell>
                                                    <TextField select size="small" fullWidth value={m?.target ?? '__ignore__'} error={dup}
                                                        inputProps={{ 'aria-label': `יעד עבור ${c.header || `עמודה ${c.index + 1}`}` }}
                                                        onChange={e => setCol(c.index, { target: e.target.value })} helperText={dup ? 'היעד נבחר ליותר מעמודה אחת' : undefined}
                                                        SelectProps={{ renderValue: v => (v === '__new__' ? '➕ שדה חדש בדף הבית' : v === '__ignore__' ? 'לא לייבא' : labelOf[v as string] || String(v)), MenuProps: { PaperProps: { sx: { maxHeight: 440 } } } }}>
                                                        <ListSubheader>החברה</ListSubheader>
                                                        {cat.props.map(p => <MenuItem key={p.key} value={p.key}>{p.label}</MenuItem>)}
                                                        {sectionsOf.flatMap(sec => [
                                                            <ListSubheader key={`h-${sec}`}>דף הבית — {sec}</ListSubheader>,
                                                            ...cat.fields.filter(f => f.section === sec).map(f => <MenuItem key={f.key} value={f.key} sx={{ pr: 3 }}>{f.label}</MenuItem>),
                                                        ])}
                                                        <ListSubheader>אנשי קשר</ListSubheader>
                                                        {cat.contacts.map(p => <MenuItem key={p.key} value={p.key}>{p.label}</MenuItem>)}
                                                        <ListSubheader>אחר</ListSubheader>
                                                        <MenuItem value="__new__">➕ שדה חדש בדף הבית</MenuItem>
                                                        <MenuItem value="__ignore__">לא לייבא</MenuItem>
                                                    </TextField>
                                                    {m?.target === '__new__' && (
                                                        <Box sx={{ display: 'grid', gridTemplateColumns: '1.2fr 0.8fr 1.2fr', gap: 1, mt: 1 }}>
                                                            <TextField size="small" label="שם השדה" value={m.label} error={!m.label.trim()} onChange={e => setCol(c.index, { label: e.target.value })} />
                                                            <TextField select size="small" label="סוג" value={m.type} onChange={e => setCol(c.index, { type: e.target.value })}>
                                                                {FIELD_TYPES.map(t => <MenuItem key={t.key} value={t.key}>{t.label}</MenuItem>)}
                                                            </TextField>
                                                            <Autocomplete freeSolo size="small" options={[...cat.sections, ...(cat.sections.includes('פרטים נוספים') ? [] : ['פרטים נוספים'])]} value={m.section}
                                                                onInputChange={(_, v) => setCol(c.index, { section: v })}
                                                                renderInput={p => <TextField {...p} label="בסעיף" error={!m.section.trim()} helperText={m.section && !cat.sections.includes(m.section) ? 'סעיף חדש' : undefined} />} />
                                                        </Box>
                                                    )}
                                                    {reason && m?.target === c.target && <Chip size="small" variant="outlined" color={tone} label={reason} sx={{ mt: 0.75 }} />}
                                                </TableCell>
                                            </TableRow>
                                        );
                                    })}
                                </TableBody>
                            </Table>
                        </TableContainer>
                        <Box sx={{ mt: 2, display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2 }}>
                            <Box>
                                <Typography variant="subtitle2">חברה שכבר קיימת (אותו שם או מזהה)</Typography>
                                <RadioGroup value={mode} onChange={e => setMode(e.target.value as typeof mode)}>
                                    <FormControlLabel value="skip" control={<Radio size="small" />} label="לדלג עליה" />
                                    <FormControlLabel value="update" control={<Radio size="small" />} label="למלא את דף הבית שלה מהקובץ (תאים ריקים לא מוחקים)" />
                                </RadioGroup>
                            </Box>
                            <Box>
                                <FormControlLabel control={<Checkbox size="small" checked={toTemplate} onChange={e => setToTemplate(e.target.checked)} />}
                                    label={<Typography variant="body2">להוסיף שדות חדשים לתבנית שנבחרה (יופיעו גם בחברות שיתווספו בהמשך)</Typography>} />
                                <FormControlLabel control={<Checkbox size="small" checked={remember} onChange={e => setRemember(e.target.checked)} />}
                                    label={<Typography variant="body2">לזכור את ההתאמה לייבוא הבא</Typography>} />
                            </Box>
                        </Box>
                        {blocker && <Alert severity="warning" sx={{ mt: 1 }}>{blocker}</Alert>}
                    </>
                )}

                {step >= 2 && result && (
                    <>
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                            {summary.map(([l, n, tone]) => <Chip key={l} color={tone} variant={n ? 'filled' : 'outlined'} label={`${l}: ${n}`} />)}
                            {!!result.warnings && <Chip color="warning" variant="outlined" label={`שורות עם הערות: ${result.warnings}`} />}
                        </Box>
                        <Alert severity={result.dry_run ? 'info' : result.counts.error ? 'warning' : 'success'} sx={{ mb: 1.5 }}>
                            {result.dry_run ? 'זו בדיקה בלבד — עדיין לא נשמר דבר. אם הכל נראה נכון, לחצו «ייבוא».' : 'הייבוא הושלם — הפרטים מופיעים בדף «בית» של כל חברה בתיק לקוח.'}
                            {result.new_fields.length > 0 && <> {result.dry_run ? 'ייווצרו' : 'נוצרו'} שדות חדשים: {result.new_fields.join(', ')}.</>}
                        </Alert>
                        <TableContainer sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: '45vh' }}>
                            <Table size="small" stickyHeader>
                                <TableHead><TableRow><TableCell>שורה</TableCell><TableCell>חברה</TableCell><TableCell>פעולה</TableCell><TableCell>הערות</TableCell></TableRow></TableHead>
                                <TableBody>
                                    {result.rows.map(r => {
                                        const [label, tone] = ACTION[r.action];
                                        return (
                                            <TableRow key={r.row}>
                                                <TableCell>{r.row}</TableCell><TableCell>{r.name}</TableCell>
                                                <TableCell><Chip size="small" color={tone} label={label} /></TableCell>
                                                <TableCell sx={{ fontSize: 13, color: 'text.secondary' }}>{[r.reason, ...r.problems].filter(Boolean).join(' · ')}</TableCell>
                                            </TableRow>
                                        );
                                    })}
                                </TableBody>
                            </Table>
                        </TableContainer>
                        {result.total_rows > result.rows.length && <Typography variant="caption" color="text.secondary">מוצגות {result.rows.length} מתוך {result.total_rows} שורות</Typography>}
                    </>
                )}
                {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
            </DialogContent>
            <DialogActions sx={{ p: 2 }}>
                {step === 1 && <Button onClick={() => setStep(0)} disabled={busy}>קובץ אחר</Button>}
                {step === 2 && <Button onClick={() => setStep(1)} disabled={busy}>חזרה להתאמה</Button>}
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose} disabled={busy}>{step === 3 ? 'סגירה' : 'ביטול'}</Button>
                {step === 1 && (
                    <Tooltip title={blocker}>
                        <span><Button variant="contained" disabled={busy || !!blocker} onClick={() => run(true)} data-testid="company-import-check"
                            startIcon={busy ? <CircularProgress size={16} color="inherit" /> : undefined}>בדיקה</Button></span>
                    </Tooltip>
                )}
                {step === 2 && (
                    <Button variant="contained" color="success" disabled={busy || !result || result.counts.create + result.counts.update === 0} onClick={() => run(false)}
                        startIcon={busy ? <CircularProgress size={16} color="inherit" /> : <UploadIcon />} data-testid="company-import-run">
                        ייבוא ({(result?.counts.create ?? 0) + (result?.counts.update ?? 0)})
                    </Button>
                )}
            </DialogActions>
        </Dialog>
    );
};
