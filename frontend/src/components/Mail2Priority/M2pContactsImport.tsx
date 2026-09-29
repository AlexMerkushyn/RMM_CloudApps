/**
 * Import of a customer's contacts from Excel into Priority (ported from static/js/contacts.js):
 * choose customer → check file (nothing is written) → import → report (+ CSV).
 */
import React, { useEffect, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, LinearProgress, Paper, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import {
    CheckCircle as DoneIcon, Download as DownloadIcon, Groups as ContactsIcon, ListAlt as PreviewIcon,
    Search as CheckIcon, TaskAlt as ImportIcon, Warning as WarnIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M2pCustomer, M2pImportRow, M2pImportStatus, M2pPreview } from '../../types/mail2priority';
import { BadgeTone, formatDateTime, m2pError, TONE_COLOR } from './common';

const ACTION_LABELS: Record<string, [string, BadgeTone]> = {
    create: ['איש קשר חדש', 'info'],
    update: ['עדכון קיים', 'ok'],
    skip: ['ידולג', 'muted'],
};
const STATUS_LABELS: Record<string, [string, BadgeTone]> = {
    ok: ['נשמר', 'ok'],
    partial: ['נשמר חלקית', 'warn'],
    error: ['שגיאה', 'err'],
    skipped: ['דולג', 'muted'],
};

type Mode = 'preview' | 'report';
interface Result {
    mode: Mode;
    title: string;
    desc: string;
    icon: 'preview' | 'done' | 'warn';
    chips: [string, number, BadgeTone | ''][];
    rows: M2pImportRow[];
    ignored: string[];
}

const M2pContactsImport: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [customer, setCustomer] = useState<M2pCustomer | null>(null);
    const [query, setQuery] = useState('');
    const [options, setOptions] = useState<M2pCustomer[]>([]);
    const [searching, setSearching] = useState(false);
    const [file, setFile] = useState<File | null>(null);
    const [checking, setChecking] = useState(false);
    const [token, setToken] = useState<string | null>(null);
    const [result, setResult] = useState<Result | null>(null);
    const [importing, setImporting] = useState(false);
    const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
    const [previewCounts, setPreviewCounts] = useState<Record<string, number>>({});
    const searchTimer = useRef<number | undefined>(undefined);
    const pollTimer = useRef<number | undefined>(undefined);
    const fileRef = useRef<HTMLInputElement>(null);

    const resetResult = () => {
        setToken(null);
        setResult(null);
    };

    // Customer search: 300 ms after typing, from 2 characters
    useEffect(() => {
        window.clearTimeout(searchTimer.current);
        const q = query.trim();
        if (q.length < 2 || (customer && q === `${customer.custname} ${customer.custdes}`)) { setOptions([]); return; }
        searchTimer.current = window.setTimeout(async () => {
            setSearching(true);
            try {
                setOptions(await api.m2pSearchCustomers(q));
            } catch (err) {
                enqueueSnackbar(`חיפוש לקוח נכשל: ${m2pError(err)}`, { variant: 'error' });
            } finally {
                setSearching(false);
            }
        }, 300);
        return () => window.clearTimeout(searchTimer.current);
    }, [query, customer, enqueueSnackbar]);

    const renderReport = (s: M2pImportStatus) => {
        const c = s.counts || {};
        setProgress(null);
        setResult({
            mode: 'report',
            icon: (c.error || 0) > 0 ? 'warn' : 'done',
            title: `דוח ייבוא${s.mock ? ' (מצב MOCK — לא נשמר ב-Priority)' : ''}`,
            desc: `${s.filename || ''} · לקוח ${s.custname} — ${s.custdes} · ${formatDateTime(s.finished_at)}`,
            chips: [
                ['נוצרו', s.rows.filter(r => r.status === 'ok' && r.action === 'create').length, 'ok'],
                ['עודכנו', s.rows.filter(r => r.status === 'ok' && r.action === 'update').length, 'ok'],
                ['נשמרו חלקית', c.partial || 0, 'warn'],
                ['שגיאות', c.error || 0, 'warn'],
                ['דולגו', c.skipped || 0, 'muted'],
                ['קיימים גם אצל לקוח אחר', c.other_companies || 0, 'warn'],
            ],
            rows: s.rows,
            ignored: [],
        });
    };

    const pollStatus = async () => {
        window.clearTimeout(pollTimer.current);
        try {
            const s = await api.m2pImportStatus();
            setProgress({ done: s.done, total: s.total });
            if (s.running) {
                pollTimer.current = window.setTimeout(pollStatus, 1000);
                return;
            }
            renderReport(s);
        } catch {
            pollTimer.current = window.setTimeout(pollStatus, 3000);
        }
    };

    // An import started before the page reload — show its progress and result
    useEffect(() => {
        api.m2pImportStatus().then(s => {
            if (s.running) {
                setResult({ mode: 'report', icon: 'preview', title: 'הייבוא מתבצע…', desc: '', chips: [], rows: [], ignored: [] });
                setProgress({ done: s.done, total: s.total });
                pollStatus();
            }
        }).catch(() => { /* no settings — does not matter */ });
        return () => window.clearTimeout(pollTimer.current);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const previewFile = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!customer) { enqueueSnackbar('יש לבחור לקוח', { variant: 'error' }); return; }
        if (!file) { enqueueSnackbar('יש לבחור קובץ Excel', { variant: 'error' }); return; }
        setChecking(true);
        try {
            const data: M2pPreview = await api.m2pPreviewContacts(customer.custname, file);
            const c = data.counts;
            setToken(data.token);
            setPreviewCounts(c);
            setResult({
                mode: 'preview',
                icon: 'preview',
                title: 'בדיקת הקובץ — עדיין לא נשמר דבר ב-Priority',
                desc: `${data.filename} · לקוח ${data.customer.custname} — ${data.customer.custdes}`,
                chips: [
                    ['סה"כ שורות', data.rows.length, ''],
                    ['חדשים', c.create || 0, 'ok'],
                    ['עדכון קיימים', c.update || 0, 'ok'],
                    ['ידולגו', c.skip || 0, 'muted'],
                    ['קיימים גם אצל לקוח אחר', c.other_companies || 0, 'warn'],
                ],
                rows: data.rows,
                ignored: data.ignored_columns,
            });
        } catch (err) {
            resetResult();
            enqueueSnackbar(m2pError(err), { variant: 'error' });
        } finally {
            setChecking(false);
        }
    };

    const startImport = async () => {
        if (!token || !customer || !result) return;
        const creates = result.rows.filter(r => r.action === 'create').length;
        const updates = result.rows.filter(r => r.action === 'update').length;
        if (!window.confirm(`לייבא ללקוח ${customer.custname} — ${customer.custdes}?\n`
            + `ייווצרו ${creates} אנשי קשר חדשים, יעודכנו ${updates} קיימים.`)) return;
        setImporting(true);
        try {
            await api.m2pStartImport(token);
            setToken(null);
            setResult(r => (r ? { ...r, title: 'הייבוא מתבצע…' } : r));
            setProgress({ done: 0, total: result.rows.length });
            pollStatus();
        } catch (err) {
            const msg = m2pError(err);
            enqueueSnackbar(msg, { variant: 'error' });
            if (/פגה/.test(msg)) resetResult();
        } finally {
            setImporting(false);
        }
    };

    const downloadCsv = () => {
        if (!result) return;
        const head = ['שורה', 'שם', 'דוא"ל', 'טלפון', 'תפקיד', 'פעולה', 'תוצאה', 'קיים גם אצל', 'הערות'];
        const lines = result.rows.map(r => [
            r.row_no, r.name, r.email, r.phone, r.position,
            (ACTION_LABELS[r.action] || [''])[0], (STATUS_LABELS[r.status] || [''])[0],
            r.other_companies.join('; '), [r.message, ...r.warnings].filter(Boolean).join('; '),
        ]);
        const csv = [head, ...lines]
            .map(cols => cols.map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))
            .join('\r\n');
        const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `import-${customer ? customer.custname : 'contacts'}.csv`;
        a.click();
        URL.revokeObjectURL(a.href);
    };

    const rowNotes = (r: M2pImportRow, mode: Mode) => (
        <>
            {r.message && <div>{r.message}</div>}
            {r.other_companies.length > 0 && (
                <Box sx={{ color: 'warning.dark' }}>⚠️ הכתובת קיימת גם אצל: {r.other_companies.join('; ')}</Box>
            )}
            {r.warnings.map((w, i) => <div key={i}>{w}</div>)}
            {r.has_password && mode === 'preview' && <div>🔑 כולל סיסמה לאתר</div>}
        </>
    );

    const running = !!progress && (!result || result.title === 'הייבוא מתבצע…');
    const canImport = result?.mode === 'preview' && !!token && ((previewCounts.create || 0) + (previewCounts.update || 0)) > 0;

    return (
        <Box>
            <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
                <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'flex-start', mb: 2 }}>
                    <ContactsIcon color="primary" />
                    <Box>
                        <Typography variant="subtitle1" fontWeight={700}>ייבוא אנשי קשר מקובץ Excel</Typography>
                        <Typography variant="body2" color="text.secondary">קובץ אחד — לקוח אחד. כתובת שכבר קיימת אצל הלקוח מתעדכנת, לא נוצרת פעמיים.</Typography>
                    </Box>
                </Box>
                <Box component="form" onSubmit={previewFile} noValidate
                    sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2 }}>
                    <Autocomplete
                        options={options} value={customer} loading={searching} filterOptions={x => x}
                        inputValue={query} onInputChange={(_, v, reason) => {
                            setQuery(v);
                            if (reason === 'input' && customer) { setCustomer(null); resetResult(); }
                        }}
                        onChange={(_, c) => { setCustomer(c); resetResult(); }}
                        getOptionLabel={c => `${c.custname} ${c.custdes}`}
                        isOptionEqualToValue={(a, b) => a.custname === b.custname}
                        noOptionsText={query.trim().length < 2 ? 'הקלד לפחות 2 תווים' : 'לא נמצאו לקוחות'}
                        renderOption={(props, c) => (
                            <li {...props} key={c.custname}>
                                <b dir="ltr">{c.custname}</b>&nbsp;<span>{c.custdes}</span>
                                {c.status && c.status !== 'פעיל' && <Chip size="small" color="warning" label={c.status} sx={{ mx: 1 }} />}
                            </li>
                        )}
                        renderInput={p => (
                            <TextField {...p} size="small" label="לקוח ב-Priority" placeholder="מספר או שם לקוח…" InputLabelProps={{ ...p.InputLabelProps, required: true }}
                                helperText={customer
                                    ? <Box component="span" sx={{ color: 'success.main' }}>נבחר: {customer.custname} — {customer.custdes}{customer.status ? ` (${customer.status})` : ''}</Box>
                                    : 'לא נבחר לקוח'} />
                        )}
                    />
                    <Box>
                        <Button variant="outlined" component="label" fullWidth sx={{ justifyContent: 'flex-start', textTransform: 'none' }}>
                            {file ? file.name : 'קובץ אנשי קשר (‎.xlsx) *'}
                            <input ref={fileRef} type="file" hidden accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                                onChange={e => { setFile(e.target.files?.[0] || null); resetResult(); }} />
                        </Button>
                        <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
                            ייצוא «אנשי קשר» מ-Priority או כל קובץ עם אותן כותרות (שם, טלפון, טלפון נייד, דואר אלקטרוני, הגדרת תפקיד…). אין עמודות חובה.
                        </Typography>
                    </Box>
                    <Box sx={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
                        <Button type="submit" variant="contained" disabled={checking || running}
                            startIcon={checking ? <CircularProgress size={16} color="inherit" /> : <CheckIcon />}>בדוק קובץ</Button>
                    </Box>
                </Box>
            </Paper>

            {result && (
                <Paper variant="outlined">
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 2, flexWrap: 'wrap' }}>
                        {result.icon === 'done' ? <DoneIcon color="success" /> : result.icon === 'warn' ? <WarnIcon color="warning" /> : <PreviewIcon color="primary" />}
                        <Box sx={{ flexGrow: 1 }}>
                            <Typography variant="subtitle1" fontWeight={700}>{result.title}</Typography>
                            {result.desc && <Typography variant="body2" color="text.secondary">{result.desc}</Typography>}
                        </Box>
                        {result.mode === 'report' && result.rows.length > 0 && (
                            <Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={downloadCsv}>הורד דוח (CSV)</Button>
                        )}
                        {result.mode === 'preview' && token && (
                            <Button variant="contained" color="success" onClick={startImport} disabled={!canImport || importing}
                                startIcon={importing ? <CircularProgress size={16} color="inherit" /> : <ImportIcon />}>ייבא ל-Priority</Button>
                        )}
                    </Box>
                    {running && progress && (
                        <Box sx={{ px: 2, pb: 2, display: 'flex', alignItems: 'center', gap: 2 }}>
                            <LinearProgress variant="determinate" value={progress.total ? Math.round((progress.done / progress.total) * 100) : 0} sx={{ flexGrow: 1, height: 8, borderRadius: 4 }} />
                            <Typography variant="body2" color="text.secondary">{progress.done} / {progress.total}</Typography>
                        </Box>
                    )}
                    {result.chips.length > 0 && (
                        <Box sx={{ display: 'flex', gap: 1, px: 2, pb: 1.5, flexWrap: 'wrap' }}>
                            {result.chips.map(([label, n, tone]) => (
                                <Chip key={label} variant="outlined" color={tone ? TONE_COLOR[tone] : 'default'} label={<>{label} <b>{n}</b></>} />
                            ))}
                        </Box>
                    )}
                    {result.mode === 'preview' && result.ignored.length > 0 && (
                        <Alert severity="info" sx={{ mx: 2, mb: 1.5 }}>עמודות שלא זוהו ולא ייובאו: {result.ignored.join(', ')}</Alert>
                    )}
                    {result.rows.length > 0 && (
                        <TableContainer sx={{ maxHeight: '60vh' }}>
                            <Table size="small" stickyHeader>
                                <TableHead>
                                    <TableRow>
                                        <TableCell>שורה</TableCell><TableCell>שם</TableCell><TableCell>דוא"ל</TableCell><TableCell>טלפון</TableCell>
                                        <TableCell>תפקיד</TableCell><TableCell>פעולה</TableCell><TableCell>הערות</TableCell>
                                    </TableRow>
                                </TableHead>
                                <TableBody>
                                    {result.rows.map(r => {
                                        const labels = result.mode === 'preview' ? ACTION_LABELS : STATUS_LABELS;
                                        const [label, tone] = labels[result.mode === 'preview' ? r.action : r.status] || ['—', 'muted' as BadgeTone];
                                        return (
                                            <TableRow key={r.row_no} hover>
                                                <TableCell>{r.row_no}</TableCell>
                                                <TableCell>{r.name}</TableCell>
                                                <TableCell dir="ltr">{r.email}</TableCell>
                                                <TableCell dir="ltr">{r.phone}</TableCell>
                                                <TableCell>{r.position}</TableCell>
                                                <TableCell>
                                                    <Chip size="small" label={label} color={TONE_COLOR[tone]} />
                                                    {result.mode === 'report' && r.status !== 'skipped' && (
                                                        <Typography variant="caption" color="text.secondary" component="div">{ACTION_LABELS[r.action]?.[0]}</Typography>
                                                    )}
                                                </TableCell>
                                                <TableCell sx={{ fontSize: 13, color: 'text.secondary', maxWidth: 380 }}>{rowNotes(r, result.mode)}</TableCell>
                                            </TableRow>
                                        );
                                    })}
                                </TableBody>
                            </Table>
                        </TableContainer>
                    )}
                </Paper>
            )}
        </Box>
    );
};

export default M2pContactsImport;
