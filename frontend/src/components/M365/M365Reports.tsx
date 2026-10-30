/**
 * Ready Microsoft 365 reports (backend services/m365/reports.py): a gallery by topic → the report for all customers or
 * one company, sortable and searchable, with Excel (RTL, highlighted rows) / CSV export.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Button, Card, CardActionArea, CardContent, CircularProgress, InputAdornment, MenuItem, Paper, Table, TableBody, TableCell,
    TableHead, TableRow, TableSortLabel, TextField, Typography,
} from '@mui/material';
import { ArrowBack as BackIcon, Description as XlsIcon, Search as SearchIcon, TableChart as CsvIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M365CompanyRow, M365Report, M365ReportColumn, M365ReportMeta } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { bytes, date } from './m365Util';

const GROUPS: [string, string][] = [['אבטחה', 'מי לא מוגן ומי מנהל'], ['רישיונות', 'כסף: מה נרכש, מה בשימוש ומה מתחדש'], ['משתמשים', 'מי פעיל, מי לא, ומה הנפחים']];

const cell = (v: unknown, c: M365ReportColumn) => {
    if (v === null || v === undefined || v === '') return '—';
    if (c.kind === 'bool') return v ? 'כן' : 'לא';
    if (c.kind === 'date') return date(String(v));
    if (c.kind === 'bytes') return bytes(Number(v));
    if (c.kind === 'pct') return `${v}%`;
    return String(v);
};

export const M365Reports: React.FC<{ tenant?: number }> = ({ tenant: fixed }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [cat, setCat] = useState<M365ReportMeta[] | null>(null);
    const [companies, setCompanies] = useState<M365CompanyRow[]>([]);
    const [key, setKey] = useState<string | null>(null);
    const [tenant, setTenant] = useState<number | ''>(fixed ?? '');
    const [rep, setRep] = useState<M365Report | null>(null);
    const [busy, setBusy] = useState(false);
    const [q, setQ] = useState('');
    const [sort, setSort] = useState<{ key: string; dir: 'asc' | 'desc' } | null>(null);
    useEffect(() => {
        api.m365Reports().then(setCat).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
        if (!fixed) api.m365Tenants().then(r => setCompanies(r.filter(c => c.tenants.length))).catch(() => undefined);
    }, [fixed, enqueueSnackbar]);
    const run = (k: string, t: number | '') => {
        setKey(k); setBusy(true); setRep(null); setSort(null); setQ('');
        api.m365Report(k, t || undefined).then(setRep).catch(e => enqueueSnackbar(apiErrorText(e, 'הפקת הדוח נכשלה'), { variant: 'error' })).finally(() => setBusy(false));
    };
    const rows = useMemo(() => {
        if (!rep) return [];
        const t = q.trim().toLowerCase();
        let r = t ? rep.rows.filter(x => rep.columns.some(c => String(x[c.key] ?? '').toLowerCase().includes(t))) : rep.rows;
        if (sort) {
            r = [...r].sort((a, b) => {
                const va = a[sort.key], vb = b[sort.key];
                if (va === vb) return 0;
                if (va == null || va === '') return 1;
                if (vb == null || vb === '') return -1;
                const res = typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va).localeCompare(String(vb), 'he');
                return sort.dir === 'asc' ? res : -res;
            });
        }
        return r;
    }, [rep, q, sort]);
    const meta = cat?.find(c => c.key === key);
    const exp = async (fmt: 'xlsx' | 'csv') => {
        if (!meta) return;
        try { await api.m365ReportExport(meta.key, fmt, meta.title, tenant || undefined); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); }
    };
    if (!cat) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (!key) {
        return (
            <Box>
                {GROUPS.map(([g, hint]) => (
                    <Box key={g} sx={{ mb: 3 }}>
                        <Typography variant="h6" fontWeight={700}>{g}</Typography>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{hint}</Typography>
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', xl: 'repeat(4, 1fr)' } }}>
                            {cat.filter(c => c.group === g).map(c => (
                                <Card key={c.key} variant="outlined" sx={{ borderRadius: 3 }}>
                                    <CardActionArea onClick={() => run(c.key, tenant)} sx={{ height: '100%' }} data-testid={`m365-report-${c.key}`}>
                                        <CardContent><Typography fontWeight={700} gutterBottom>{c.title}</Typography><Typography variant="body2" color="text.secondary">{c.description}</Typography></CardContent>
                                    </CardActionArea>
                                </Card>
                            ))}
                        </Box>
                    </Box>
                ))}
            </Box>
        );
    }
    return (
        <Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                <Button startIcon={<BackIcon />} onClick={() => { setKey(null); setRep(null); }}>כל הדוחות</Button>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>{meta?.title}</Typography>
                {!fixed && (
                    <TextField select size="small" label="חברה" value={tenant} onChange={e => { const t = e.target.value === '' ? '' : Number(e.target.value); setTenant(t); if (key) run(key, t); }} sx={{ minWidth: 220 }}>
                        <MenuItem value="">כל הלקוחות</MenuItem>
                        {companies.flatMap(c => c.tenants.map(t => <MenuItem key={t.id} value={t.id}>{t.label ? `${c.company} (${t.label})` : c.company}</MenuItem>))}
                    </TextField>
                )}
                <Button variant="outlined" startIcon={<XlsIcon />} onClick={() => exp('xlsx')} disabled={!rep}>Excel</Button>
                <Button variant="outlined" startIcon={<CsvIcon />} onClick={() => exp('csv')} disabled={!rep}>CSV</Button>
            </Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{meta?.description}</Typography>
            {busy || !rep ? <Box textAlign="center" py={6}><CircularProgress /></Box> : (
                <>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                        <TextField size="small" placeholder="חיפוש בתוצאות…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 260 }}
                            InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                        <Typography variant="body2" color="text.secondary">{rows.length === rep.count ? rep.count : `${rows.length} מתוך ${rep.count}`} שורות</Typography>
                    </Box>
                    {rep.count === 0 ? <Alert severity="success">אין שורות בדוח 👍</Alert> : (
                        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto', maxHeight: 'calc(100vh - 360px)' }}>
                            <Table size="small" stickyHeader data-testid="m365-report">
                                <TableHead><TableRow>{rep.columns.map(c => (
                                    <TableCell key={c.key} sx={{ fontWeight: 700, whiteSpace: 'nowrap', bgcolor: '#1f4e79', color: '#fff !important', '& .MuiTableSortLabel-root, & .MuiTableSortLabel-icon': { color: '#fff !important' } }}>
                                        <TableSortLabel active={sort?.key === c.key} direction={sort?.key === c.key ? sort.dir : 'asc'}
                                            onClick={() => setSort(s => (s?.key === c.key ? { key: c.key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key: c.key, dir: 'asc' }))}>{c.label}</TableSortLabel>
                                    </TableCell>
                                ))}</TableRow></TableHead>
                                <TableBody>
                                    {rows.slice(0, 3000).map((r, i) => (
                                        <TableRow key={i} hover>
                                            {rep.columns.map(c => <TableCell key={c.key} sx={{ whiteSpace: 'nowrap', maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis' }}
                                                title={String(r[c.key] ?? '')}>{cell(r[c.key], c)}</TableCell>)}
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        </Paper>
                    )}
                </>
            )}
        </Box>
    );
};
