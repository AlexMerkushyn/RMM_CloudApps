import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Box, Button, Card, CardActionArea, CardContent, Chip, CircularProgress, Collapse, Dialog, DialogActions,
    DialogContent, DialogTitle, IconButton, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
    TableSortLabel, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, Delete as DeleteIcon, Edit as EditIcon, Email as EmailIcon, ExpandLess, ExpandMore,
    FileUpload as FileUploadIcon, Hub as IntegrationsIcon, ManageSearch as ScanIcon, People as PeopleIcon,
    Refresh as RefreshIcon, Search as SearchIcon, Settings as SettingsIcon, ViewList as ListViewIcon,
    ViewModule as GridViewIcon, TravelExplore as ScanAllIcon, Download as ExportIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { Domain, DomainChange, SkippedDomain } from '../types/domain';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { apiErrorText } from '../utils/passwords';
import { ExpiryCell, HealthChip, Ltr } from '../components/Domains/domainUi';
import { CHANGE_CATEGORY_HE, CHANGE_KIND_HE, daysLeft, fmtAgo, fmtDateTime, SSL_STATUS_HE } from '../components/Domains/domainFormat';
import DomainSettingsDialog from '../components/Domains/DomainSettingsDialog';
import RecipientsDialog from '../components/Domains/RecipientsDialog';
import IntegrationsDialog from '../components/Domains/IntegrationsDialog';

type ViewMode = 'grid' | 'list';
type SortField = 'url' | 'health' | 'ssl' | 'domain' | 'registrant' | 'registrar' | 'dns' | 'mail' | 'scan';
type Filter = 'all' | 'fail' | 'warn' | 'expiring' | 'unscanned';

const HEALTH_RANK: Record<string, number> = { fail: 0, warn: 1, ok: 2 };
const VIEW_KEY = 'domains.viewMode';
const BAD_SSL = new Set(['expired', 'hostname_mismatch', 'self_signed', 'incomplete_chain', 'untrusted', 'not_yet_valid', 'old_protocol']);

const sslNote = (d: Domain) => {
    if (d.ssl_status === 'none') return 'אין אתר (דואר בלבד)';
    if (d.ssl_status && d.ssl_status !== 'valid') return SSL_STATUS_HE[d.ssl_status] || d.ssl_status;
    return null;
};

const minDays = (d: Domain) => {
    const values = [daysLeft(d.ssl_expiry_date), daysLeft(d.domain_expiry_date)].filter((v): v is number => v !== null);
    return values.length ? Math.min(...values) : null;
};

const readView = (): ViewMode => {
    try { return localStorage.getItem(VIEW_KEY) === 'grid' ? 'grid' : 'list'; } catch { return 'list'; }
};

/** Domain list. A click on a domain opens its page (/domains/:id) with the full report. */
export default function DomainsPage() {
    const { user } = useAuth();
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'domains', 'write');
    const [domains, setDomains] = useState<Domain[]>([]);
    const [loading, setLoading] = useState(true);
    const [busy, setBusy] = useState<Record<string, boolean>>({});
    const [viewMode, setViewMode] = useState<ViewMode>(readView);
    const [search, setSearch] = useState('');
    const [filter, setFilter] = useState<Filter>('all');
    const [sortField, setSortField] = useState<SortField>('url');
    const [sortAsc, setSortAsc] = useState(true);
    const [changes, setChanges] = useState<DomainChange[]>([]);
    const [changesOpen, setChangesOpen] = useState(false);

    const [addOpen, setAddOpen] = useState(false);
    const [newDomains, setNewDomains] = useState('');
    const [skipped, setSkipped] = useState<SkippedDomain[] | null>(null);
    const [editDomain, setEditDomain] = useState<Domain | null>(null);
    const [editUrl, setEditUrl] = useState('');
    const [settingsOpen, setSettingsOpen] = useState(false);
    const [recipientsOpen, setRecipientsOpen] = useState(false);
    const [integrationsOpen, setIntegrationsOpen] = useState(false);
    const [exporting, setExporting] = useState(false);
    const fileRef = useRef<HTMLInputElement>(null);

    const loadDomains = useCallback(async (quiet = false) => {
        try {
            if (!quiet) setLoading(true);
            setDomains(await api.getDomains());
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת דומיינים'), { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [enqueueSnackbar]);

    useEffect(() => {
        loadDomains();
        api.getRecentDomainChanges(7).then(setChanges).catch(() => setChanges([]));
    }, [loadDomains]);

    // poll while any full scan is queued or running
    const scanning = domains.some(d => d.scan_status !== 'idle');
    useEffect(() => {
        if (!scanning) return;
        const t = window.setInterval(() => loadDomains(true), 5000);
        return () => window.clearInterval(t);
    }, [scanning, loadDomains]);

    const setView = (v: ViewMode) => {
        setViewMode(v);
        try { localStorage.setItem(VIEW_KEY, v); } catch { /* storage unavailable */ }
    };

    const withBusy = async (id: string, fn: () => Promise<void>) => {
        setBusy(b => ({ ...b, [id]: true }));
        try { await fn(); } finally { setBusy(b => ({ ...b, [id]: false })); }
    };

    const handleAdd = async () => {
        const urls = newDomains.split(/[\n,;]+/).map(u => u.trim()).filter(Boolean);
        if (urls.length === 0) {
            enqueueSnackbar('יש להזין לפחות דומיין אחד', { variant: 'warning' });
            return;
        }
        try {
            const r = await api.createDomains(urls);
            enqueueSnackbar(`נוספו ${r.created.length} דומיינים`, { variant: r.created.length ? 'success' : 'info' });
            setAddOpen(false);
            setNewDomains('');
            if (r.skipped.length) setSkipped(r.skipped);
            loadDomains(true);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בהוספת דומיינים'), { variant: 'error' });
        }
    };

    const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (!file) return;
        try {
            const r = await api.importDomainsFromExcel(file);
            enqueueSnackbar(`יובאו ${r.count} דומיינים`, { variant: 'success' });
            if (r.skipped?.length) setSkipped(r.skipped);
            loadDomains(true);
        } catch (err) {
            enqueueSnackbar(apiErrorText(err, 'שגיאה בייבוא דומיינים'), { variant: 'error' });
        }
    };

    const handleCheck = (d: Domain) => withBusy(d.id, async () => {
        try {
            const updated = await api.checkDomain(d.id);
            setDomains(list => list.map(x => (x.id === d.id ? updated : x)));
            enqueueSnackbar(`${d.url}: בדיקה מהירה הושלמה`, { variant: updated.last_check_status === 'error' ? 'warning' : 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בבדיקת דומיין'), { variant: 'error' });
        }
    });

    const handleScan = (d: Domain) => withBusy(d.id, async () => {
        try {
            const updated = await api.scanDomain(d.id);
            setDomains(list => list.map(x => (x.id === d.id ? updated : x)));
            enqueueSnackbar(`${d.url}: בדיקה מלאה התחילה (כדקה)`, { variant: 'info' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בהפעלת בדיקה'), { variant: 'error' });
        }
    });

    const handleScanAll = async () => {
        if (!window.confirm(`להפעיל בדיקה מלאה לכל ${domains.length} הדומיינים? הבדיקה רצה ברקע, דומיין אחרי דומיין.`)) return;
        try {
            await api.scanAllDomains();
            enqueueSnackbar('הבדיקה המלאה הופעלה ברקע', { variant: 'info' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בהפעלת בדיקה'), { variant: 'error' });
        }
    };

    const handleNotify = (d: Domain) => withBusy(d.id, async () => {
        try {
            await api.notifyDomain(d.id);
            enqueueSnackbar('התראה נשלחה', { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשליחת התראה'), { variant: 'error' });
        }
    });

    const handleDelete = async (d: Domain) => {
        if (!window.confirm(`למחוק את ${d.url}? כל הבדיקות וההיסטוריה שלו יימחקו.`)) return;
        try {
            await api.deleteDomain(d.id);
            setDomains(list => list.filter(x => x.id !== d.id));
            enqueueSnackbar('הדומיין נמחק', { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקת דומיין'), { variant: 'error' });
        }
    };

    const handleUpdate = async () => {
        if (!editDomain || !editUrl.trim()) return;
        try {
            await api.updateDomain(editDomain.id, { url: editUrl });
            enqueueSnackbar('הדומיין עודכן', { variant: 'success' });
            setEditDomain(null);
            loadDomains(true);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בעדכון דומיין'), { variant: 'error' });
        }
    };

    const handleExport = async () => {
        setExporting(true);
        try {
            await api.exportDomainsExcel();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בייצוא לאקסל'), { variant: 'error' });
        } finally {
            setExporting(false);
        }
    };

    const counts = useMemo(() => ({
        all: domains.length,
        fail: domains.filter(d => d.health === 'fail' || BAD_SSL.has(d.ssl_status || '')).length,
        warn: domains.filter(d => d.health === 'warn').length,
        expiring: domains.filter(d => { const m = minDays(d); return m !== null && m <= 30; }).length,
        unscanned: domains.filter(d => !d.last_scan_at).length,
    }), [domains]);

    const visible = useMemo(() => {
        const q = search.trim().toLowerCase();
        let list = domains.filter(d => !q || [d.url, d.registrar_name, d.registrant_name, d.dns_provider, d.mail_provider]
            .some(v => v && v.toLowerCase().includes(q)));
        list = list.filter(d => {
            switch (filter) {
                case 'fail': return d.health === 'fail' || BAD_SSL.has(d.ssl_status || '');
                case 'warn': return d.health === 'warn';
                case 'expiring': { const m = minDays(d); return m !== null && m <= 30; }
                case 'unscanned': return !d.last_scan_at;
                default: return true;
            }
        });
        const key = (d: Domain): string | number => {
            switch (sortField) {
                case 'health': return d.health ? HEALTH_RANK[d.health] : 3;
                case 'ssl': return d.ssl_expiry_date || '9999';
                case 'domain': return d.domain_expiry_date || '9999';
                case 'registrant': return (d.registrant_name || '~').toLowerCase();
                case 'registrar': return (d.registrar_name || '~').toLowerCase();
                case 'dns': return (d.dns_provider || '~').toLowerCase();
                case 'mail': return (d.mail_provider || '~').toLowerCase();
                case 'scan': return d.last_scan_at || '';
                default: return d.url;
            }
        };
        return [...list].sort((a, b) => {
            const x = key(a), y = key(b);
            const c = x < y ? -1 : x > y ? 1 : a.url.localeCompare(b.url);
            return sortAsc ? c : -c;
        });
    }, [domains, search, filter, sortField, sortAsc]);

    const sortBy = (f: SortField) => {
        if (f === sortField) setSortAsc(!sortAsc);
        else { setSortField(f); setSortAsc(true); }
    };

    const actions = (d: Domain) => (
        <Box sx={{ display: 'flex', gap: 0.25 }} onClick={e => e.stopPropagation()}>
            {canWrite && (
                <>
                    <Tooltip title="בדיקה מהירה (SSL ורישום)">
                        <span><IconButton size="small" disabled={busy[d.id]} onClick={() => handleCheck(d)}>
                            {busy[d.id] ? <CircularProgress size={18} /> : <RefreshIcon fontSize="small" />}
                        </IconButton></span>
                    </Tooltip>
                    <Tooltip title={d.scan_status !== 'idle' ? 'בדיקה מלאה רצה...' : 'בדיקה מלאה (DNS, דואר, אבטחה)'}>
                        <span><IconButton size="small" disabled={d.scan_status !== 'idle'} onClick={() => handleScan(d)}>
                            {d.scan_status !== 'idle' ? <CircularProgress size={18} /> : <ScanIcon fontSize="small" />}
                        </IconButton></span>
                    </Tooltip>
                    <Tooltip title="שלח התראה"><IconButton size="small" onClick={() => handleNotify(d)}><EmailIcon fontSize="small" /></IconButton></Tooltip>
                    <Tooltip title="ערוך"><IconButton size="small" onClick={() => { setEditDomain(d); setEditUrl(d.url); }}><EditIcon fontSize="small" /></IconButton></Tooltip>
                    <Tooltip title="מחק"><IconButton size="small" color="error" onClick={() => handleDelete(d)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                </>
            )}
        </Box>
    );

    const head = (f: SortField, label: string) => (
        <TableCell sortDirection={sortField === f ? (sortAsc ? 'asc' : 'desc') : false}>
            <TableSortLabel active={sortField === f} direction={sortAsc ? 'asc' : 'desc'} onClick={() => sortBy(f)}>{label}</TableSortLabel>
        </TableCell>
    );

    const filterChip = (f: Filter, label: string, color: 'default' | 'error' | 'warning' | 'info' = 'default') => (
        <Chip label={`${label} (${counts[f]})`} color={filter === f ? (color === 'default' ? 'primary' : color) : 'default'}
            variant={filter === f ? 'filled' : 'outlined'} onClick={() => setFilter(f)} />
    );

    if (loading) {
        return <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px"><CircularProgress /></Box>;
    }

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 }, maxWidth: 1600, mx: 'auto' }}>
            <Box sx={{ mb: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
                <Typography variant="h4" sx={{ fontWeight: 600 }}>מעקב דומיינים</Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <Button variant="outlined" startIcon={<PeopleIcon />} onClick={() => setRecipientsOpen(true)}>נמענים</Button>
                    <Button variant="outlined" startIcon={<SettingsIcon />} onClick={() => setSettingsOpen(true)}>הגדרות</Button>
                    <Button variant="outlined" startIcon={<IntegrationsIcon />} onClick={() => setIntegrationsOpen(true)}>אינטגרציות</Button>
                    <Tooltip title="כל הדומיינים וכל נתוני הבדיקה האחרונה: ממצאים, רישום ובעלים, DNS, דואר, SSL, שרתי שמות, IP ושינויים">
                        <span><Button variant="outlined" startIcon={exporting ? <CircularProgress size={16} /> : <ExportIcon />}
                            onClick={handleExport} disabled={exporting || !domains.length}>ייצוא לאקסל</Button></span>
                    </Tooltip>
                    {canWrite && (
                        <>
                            <Button variant="outlined" startIcon={<ScanAllIcon />} onClick={handleScanAll} disabled={!domains.length}>בדיקה מלאה לכולם</Button>
                            <Button variant="outlined" startIcon={<FileUploadIcon />} onClick={() => fileRef.current?.click()}>ייבוא מאקסל</Button>
                            <input ref={fileRef} type="file" hidden accept=".xlsx" onChange={handleImport} />
                            <Button variant="contained" startIcon={<AddIcon />} onClick={() => setAddOpen(true)}>הוסף דומיינים</Button>
                        </>
                    )}
                </Box>
            </Box>

            {changes.length > 0 && (
                <Paper variant="outlined" sx={{ mb: 2 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', px: 2, py: 1, cursor: 'pointer' }} onClick={() => setChangesOpen(!changesOpen)}>
                        <Typography fontWeight={600} sx={{ flexGrow: 1 }}>
                            שינויים ב-7 הימים האחרונים ({changes.length})
                            {changes.some(c => c.severity === 'warn') && <Chip size="small" color="warning" label="יש שינויים חשובים" sx={{ mr: 1 }} />}
                        </Typography>
                        {changesOpen ? <ExpandLess /> : <ExpandMore />}
                    </Box>
                    <Collapse in={changesOpen}>
                        <Box sx={{ maxHeight: 280, overflow: 'auto', px: 2, pb: 1 }}>
                            {changes.slice(0, 100).map(c => (
                                <Box key={c.id} sx={{ display: 'flex', gap: 1, alignItems: 'baseline', py: 0.5, borderTop: 1, borderColor: 'divider', flexWrap: 'wrap', cursor: 'pointer' }}
                                    onClick={() => navigate(`/domains/${c.domain_id}?tab=history`)}>
                                    <Typography variant="caption" color="text.secondary" sx={{ minWidth: 110 }}>{fmtDateTime(c.detected_at)}</Typography>
                                    <Typography variant="body2" fontWeight={600}><Ltr>{c.domain_url}</Ltr></Typography>
                                    <Chip size="small" color={c.severity === 'warn' ? 'warning' : 'default'}
                                        label={`${CHANGE_CATEGORY_HE[c.category] || c.category} — ${CHANGE_KIND_HE[c.kind]}`} />
                                    <Typography variant="body2" sx={{ wordBreak: 'break-all' }}>
                                        {c.kind === 'changed' ? <>{c.subject}: <Ltr>{c.old_value}</Ltr> → <Ltr>{c.new_value}</Ltr></> : <Ltr>{c.subject}</Ltr>}
                                    </Typography>
                                </Box>
                            ))}
                        </Box>
                    </Collapse>
                </Paper>
            )}

            <Box sx={{ mb: 2, display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                {filterChip('all', 'הכל')}
                {filterChip('fail', 'בעיות', 'error')}
                {filterChip('warn', 'אזהרות', 'warning')}
                {filterChip('expiring', 'פג תוקף ב-30 יום', 'warning')}
                {filterChip('unscanned', 'לא נבדקו', 'info')}
            </Box>

            <Box sx={{ mb: 2, display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" placeholder="חיפוש: דומיין, בעלים, רשם, ספק DNS או דואר..." value={search}
                    onChange={e => setSearch(e.target.value)} sx={{ flexGrow: 1, minWidth: 220 }}
                    InputProps={{ startAdornment: <SearchIcon sx={{ ml: 1, color: 'text.secondary' }} /> }} />
                <ToggleButtonGroup value={viewMode} exclusive size="small" onChange={(_, v) => v && setView(v)}>
                    <ToggleButton value="list"><Tooltip title="טבלה"><ListViewIcon /></Tooltip></ToggleButton>
                    <ToggleButton value="grid"><Tooltip title="כרטיסים"><GridViewIcon /></Tooltip></ToggleButton>
                </ToggleButtonGroup>
                <Tooltip title="רענן"><IconButton onClick={() => loadDomains(true)} size="small"><RefreshIcon /></IconButton></Tooltip>
            </Box>

            {visible.length === 0 && (
                <Paper variant="outlined" sx={{ p: 4, textAlign: 'center' }}>
                    <Typography color="text.secondary">{domains.length ? 'אין דומיינים שמתאימים לסינון' : 'עדיין אין דומיינים במעקב'}</Typography>
                </Paper>
            )}

            {viewMode === 'grid' ? (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 2 }}>
                    {visible.map(d => (
                        <Card key={d.id} variant="outlined">
                            <CardActionArea onClick={() => navigate(`/domains/${d.id}`)}>
                                <CardContent>
                                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 1, mb: 1.5 }}>
                                        <Typography variant="h6" noWrap dir="ltr">{d.url}</Typography>
                                        <HealthChip health={d.health} counts={d.health_counts} />
                                    </Box>
                                    <Typography variant="caption" color="text.secondary">SSL</Typography>
                                    <ExpiryCell date={d.ssl_expiry_date} note={sslNote(d)} bad={BAD_SSL.has(d.ssl_status || '')} />
                                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>רישום הדומיין</Typography>
                                    <ExpiryCell date={d.domain_expiry_date} />
                                    <Typography variant="body2" sx={{ mt: 1.5 }} noWrap>
                                        {d.registrant_name || '—'} · {d.registrar_name || '—'}
                                    </Typography>
                                    <Typography variant="caption" color="text.secondary" noWrap component="div">
                                        DNS: {d.dns_provider || '—'} · דואר: {d.mail_provider || '—'}
                                    </Typography>
                                </CardContent>
                            </CardActionArea>
                            {canWrite && <Box sx={{ px: 1, pb: 1 }}>{actions(d)}</Box>}
                        </Card>
                    ))}
                </Box>
            ) : visible.length > 0 && (
                <TableContainer component={Paper} variant="outlined">
                    <Table size="small">
                        <TableHead>
                            <TableRow>
                                {head('url', 'דומיין')}
                                {head('health', 'מצב')}
                                {head('ssl', 'תעודת SSL')}
                                {head('domain', 'רישום הדומיין')}
                                {head('registrant', 'בעלים')}
                                {head('registrar', 'רשם')}
                                {head('dns', 'DNS')}
                                {head('mail', 'דואר')}
                                {head('scan', 'בדיקה מלאה')}
                                {canWrite && <TableCell>פעולות</TableCell>}
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {visible.map(d => (
                                <TableRow key={d.id} hover sx={{ cursor: 'pointer' }} onClick={() => navigate(`/domains/${d.id}`)}>
                                    <TableCell>
                                        <Typography fontWeight={600} dir="ltr" sx={{ textAlign: 'right' }}>{d.url}</Typography>
                                        {d.last_check_status === 'error' && (
                                            <Tooltip title={d.error_message || ''}><Typography variant="caption" color="warning.main">בדיקה אחרונה לא הושלמה</Typography></Tooltip>
                                        )}
                                    </TableCell>
                                    <TableCell><HealthChip health={d.health} counts={d.health_counts} /></TableCell>
                                    <TableCell><ExpiryCell date={d.ssl_expiry_date} note={sslNote(d)} bad={BAD_SSL.has(d.ssl_status || '')} /></TableCell>
                                    <TableCell><ExpiryCell date={d.domain_expiry_date} /></TableCell>
                                    <TableCell sx={{ maxWidth: 180 }}><Typography variant="body2" noWrap>{d.registrant_name || '—'}</Typography></TableCell>
                                    <TableCell sx={{ maxWidth: 180 }}><Typography variant="body2" noWrap>{d.registrar_name || '—'}</Typography></TableCell>
                                    <TableCell><Typography variant="body2" noWrap>{d.dns_provider || '—'}</Typography></TableCell>
                                    <TableCell sx={{ maxWidth: 160 }}><Typography variant="body2" noWrap>{d.mail_provider || '—'}</Typography></TableCell>
                                    <TableCell>
                                        {d.scan_status !== 'idle'
                                            ? <Chip size="small" color="info" label={d.scan_status === 'queued' ? 'בתור' : 'רצה...'} />
                                            : <Typography variant="caption" color="text.secondary">{fmtAgo(d.last_scan_at)}</Typography>}
                                    </TableCell>
                                    {canWrite && <TableCell>{actions(d)}</TableCell>}
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            )}

            <Dialog open={addOpen} onClose={() => setAddOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>הוספת דומיינים</DialogTitle>
                <DialogContent>
                    <TextField multiline rows={10} fullWidth sx={{ mt: 1 }} value={newDomains} onChange={e => setNewDomains(e.target.value)}
                        inputProps={{ dir: 'ltr' }} placeholder={'example.co.il\nhttps://www.another-domain.com/\nmail.example.com'}
                        helperText="דומיין בכל שורה (או מופרדים בפסיק). כתובות מלאות מנורמלות אוטומטית; כפולים מדולגים." />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setAddOpen(false)}>ביטול</Button>
                    <Button onClick={handleAdd} variant="contained">הוסף</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!skipped} onClose={() => setSkipped(null)} maxWidth="sm" fullWidth>
                <DialogTitle>דומיינים שלא נוספו</DialogTitle>
                <DialogContent>
                    {skipped?.map((s, i) => (
                        <Typography key={i} variant="body2"><Ltr>{s.url}</Ltr> — {s.reason}</Typography>
                    ))}
                </DialogContent>
                <DialogActions><Button onClick={() => setSkipped(null)}>סגור</Button></DialogActions>
            </Dialog>

            <Dialog open={!!editDomain} onClose={() => setEditDomain(null)} maxWidth="sm" fullWidth>
                <DialogTitle>עריכת דומיין</DialogTitle>
                <DialogContent>
                    <TextField label="דומיין" fullWidth value={editUrl} onChange={e => setEditUrl(e.target.value)} sx={{ mt: 1 }}
                        inputProps={{ dir: 'ltr' }} helperText="שינוי הכתובת מוחק את תוצאות הבדיקות וההיסטוריה של הכתובת הקודמת" />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEditDomain(null)}>ביטול</Button>
                    <Button onClick={handleUpdate} variant="contained">עדכן</Button>
                </DialogActions>
            </Dialog>

            <DomainSettingsDialog open={settingsOpen} canWrite={canWrite} onClose={() => setSettingsOpen(false)} />
            <RecipientsDialog open={recipientsOpen} canWrite={canWrite} onClose={() => setRecipientsOpen(false)} />
            <IntegrationsDialog open={integrationsOpen} canWrite={canWrite} onClose={() => setIntegrationsOpen(false)}
                onImported={() => loadDomains(true)} />
        </Box>
    );
}
