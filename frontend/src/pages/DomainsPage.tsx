import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Box, Button, Card, CardActionArea, CardContent, Chip, CircularProgress, Collapse, Dialog, DialogActions,
    DialogContent, DialogTitle, IconButton, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
    TableSortLabel, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography, MenuItem, useMediaQuery, useTheme,
} from '@mui/material';
import {
    Add as AddIcon, Delete as DeleteIcon, Edit as EditIcon, Email as EmailIcon, ExpandLess, ExpandMore,
    FileUpload as FileUploadIcon, ManageSearch as ScanIcon, Refresh as RefreshIcon, Search as SearchIcon, ViewList as ListViewIcon,
    ViewModule as GridViewIcon, TravelExplore as ScanAllIcon, Download as ExportIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { Domain, DomainChange, DomainsOverview, SkippedDomain } from '../types/domain';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { apiErrorText } from '../utils/passwords';
import { DaysChip, DmarcChip, LevelChip, Ltr } from '../components/Domains/domainUi';
import { Help } from '../components/Domains/domainHelp';
import { useCompanies } from '../components/Domains/useCompanies';
import { CHANGE_CATEGORY_HE, CHANGE_KIND_HE, daysLeft, fmtAgo, fmtDateTime, SSL_STATUS_HE } from '../components/Domains/domainFormat';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';

type ViewMode = 'grid' | 'list';
type SortField = 'url' | 'health' | 'ssl' | 'domain' | 'company' | 'issue' | 'mail' | 'scan';
type Filter = 'all' | 'fail' | 'warn' | 'ok' | 'expiring' | 'unscanned' | 'nocompany';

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
    const [allChanges, setAllChanges] = useState(false);
    const [ov, setOv] = useState<DomainsOverview | null>(null);
    const [issue, setIssue] = useState<string | null>(null);
    const [companyFilter, setCompanyFilter] = useState('');
    const [suggestOpen, setSuggestOpen] = useState(false);
    const companies = useCompanies();
    const theme = useTheme();
    const narrow = useMediaQuery(theme.breakpoints.down('md'));

    const [addOpen, setAddOpen] = useState(false);
    const [newDomains, setNewDomains] = useState('');
    const [skipped, setSkipped] = useState<SkippedDomain[] | null>(null);
    const [editDomain, setEditDomain] = useState<Domain | null>(null);
    const [editUrl, setEditUrl] = useState('');
    const [exporting, setExporting] = useState(false);
    const fileRef = useRef<HTMLInputElement>(null);

    const loadDomains = useCallback(async (quiet = false) => {
        try {
            if (!quiet) setLoading(true);
            setDomains(await api.getDomains());
            api.getDomainsOverview().then(setOv).catch(() => undefined);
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

    const isExpiring = (d: Domain) => { const m = minDays(d); return m !== null && m <= 30; };
    const counts = useMemo(() => ({
        all: domains.length,
        fail: domains.filter(d => d.health === 'fail').length,
        warn: domains.filter(d => d.health === 'warn').length,
        ok: domains.filter(d => d.health === 'ok').length,
        expiring: domains.filter(isExpiring).length,
        unscanned: domains.filter(d => !d.last_scan_at).length,
        nocompany: domains.filter(d => !d.company_id).length,
    }), [domains]);
    const suggestions = domains.filter(d => !d.company_id && d.company_suggestion?.company_id && !d.company_suggestion.dismissed);

    const visible = useMemo(() => {
        const q = search.trim().toLowerCase();
        let list = domains.filter(d => !q || [d.url, d.company, d.top_issue, d.registrar_name, d.registrant_name, d.dns_provider, d.mail_provider]
            .some(v => v && v.toLowerCase().includes(q)));
        if (companyFilter) list = list.filter(d => d.company_id === companyFilter);
        if (issue) list = list.filter(d => d.summary?.issues?.includes(issue));
        list = list.filter(d => {
            switch (filter) {
                case 'fail': return d.health === 'fail';
                case 'warn': return d.health === 'warn';
                case 'ok': return d.health === 'ok';
                case 'expiring': return isExpiring(d);
                case 'unscanned': return !d.last_scan_at;
                case 'nocompany': return !d.company_id;
                default: return true;
            }
        });
        const key = (d: Domain): string | number => {
            switch (sortField) {
                case 'health': return d.score ?? 999;
                case 'ssl': return d.ssl_expiry_date || '9999';
                case 'domain': return d.domain_expiry_date || '9999';
                case 'company': return (d.company || '~').toLowerCase();
                case 'issue': return (d.top_issue || '~').toLowerCase();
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
    }, [domains, search, filter, sortField, sortAsc, issue, companyFilter]);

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

    const head = (f: SortField, label: string, help?: string) => (
        <TableCell sortDirection={sortField === f ? (sortAsc ? 'asc' : 'desc') : false} sx={{ whiteSpace: 'nowrap' }}>
            <TableSortLabel active={sortField === f} direction={sortAsc ? 'asc' : 'desc'} onClick={() => sortBy(f)}>
                {help ? <Help k={help}><span style={{ borderBottom: '1px dotted', cursor: 'help' }}>{label}</span></Help> : label}
            </TableSortLabel>
        </TableCell>
    );

    if (loading) {
        return <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px"><CircularProgress /></Box>;
    }

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ mb: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
                <Typography variant="h4" sx={{ fontWeight: 600 }}>מעקב דומיינים</Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    {/* recipients, mail, notifications and integrations: «ניהול» → «מודולים» → מעקב דומיינים (2026-10-08) */}
                    <ModuleSettingsLink module="domain_tracking" />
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

            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(3, 1fr)', lg: 'repeat(6, 1fr)' } }} data-testid="dom-tiles">
                {([
                    ['fail', 'דורש טיפול', counts.fail, 'error.main', 'level_fail'],
                    ['warn', 'מומלץ לשפר', counts.warn, 'warning.dark', 'level_warn'],
                    ['ok', 'תקין', counts.ok, 'success.main', 'level_ok'],
                    ['expiring', 'תוקף מסתיים ב-30 יום', counts.expiring, counts.expiring ? 'warning.dark' : undefined, 'ssl'],
                    [null, 'ציון ממוצע', ov?.avg_score ?? '—', undefined, 'score'],
                    ['nocompany', 'בלי לקוח', counts.nocompany, undefined, 'company'],
                ] as const).map(([f, label, value, color, help]) => (
                    <Help key={label} k={help}>
                        <Card variant="outlined" sx={{ borderRadius: 3, borderColor: f && filter === f ? 'primary.main' : 'divider', borderWidth: f && filter === f ? 2 : 1 }}>
                            <CardActionArea disabled={!f} onClick={() => f && setFilter(filter === f ? 'all' : f)} sx={{ p: 1.5 }} data-testid={f ? `dom-tile-${f}` : undefined}>
                                <Typography variant="caption" color="text.secondary">{label}</Typography>
                                <Typography variant="h5" fontWeight={700} sx={{ color }}>{value}</Typography>
                                {f === 'nocompany' && suggestions.length > 0 && (
                                    <Chip size="small" color="primary" label={`${suggestions.length} הצעות שיוך`} sx={{ mt: 0.5 }} data-testid="dom-suggestions"
                                        onClick={e => { e.stopPropagation(); setSuggestOpen(true); }} />
                                )}
                            </CardActionArea>
                        </Card>
                    </Help>
                ))}
            </Box>

            {ov && ov.common.length > 0 && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 2 }} data-testid="dom-common">
                    <Typography variant="body2" color="text.secondary">בעיות נפוצות:</Typography>
                    {ov.common.map(c => (
                        <Chip key={c.id} size="small" label={`${c.label} (${c.count})`} color={issue === c.id ? 'primary' : 'default'}
                            variant={issue === c.id ? 'filled' : 'outlined'} onClick={() => setIssue(issue === c.id ? null : c.id)} />
                    ))}
                    {issue && <Button size="small" onClick={() => setIssue(null)}>ניקוי</Button>}
                </Box>
            )}

            {changes.length > 0 && (
                <Paper variant="outlined" sx={{ mb: 2 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', px: 2, py: 1, cursor: 'pointer', gap: 1 }} onClick={() => setChangesOpen(!changesOpen)}>
                        <Help k="changes_important"><Typography fontWeight={600} sx={{ flexGrow: 1 }}>
                            שינויים חשובים ב-7 הימים האחרונים ({changes.filter(c => c.severity === 'warn').length})
                        </Typography></Help>
                        <Box sx={{ flexGrow: 1 }} />
                        <Typography variant="caption" color="text.secondary">{changes.length} בסך הכול</Typography>
                        {changesOpen ? <ExpandLess /> : <ExpandMore />}
                    </Box>
                    <Collapse in={changesOpen}>
                        <Box sx={{ px: 2 }}><Chip size="small" variant="outlined" label={allChanges ? 'רק חשובים' : 'הצג הכול (כולל DNS ושמות)'} onClick={() => setAllChanges(!allChanges)} /></Box>
                        <Box sx={{ maxHeight: 280, overflow: 'auto', px: 2, pb: 1 }}>
                            {(allChanges ? changes : changes.filter(c => c.severity === 'warn')).slice(0, 150).map(c => (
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

            <Box sx={{ mb: 2, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" placeholder="חיפוש: דומיין, לקוח, בעיה, בעלים, ספק..." value={search}
                    onChange={e => setSearch(e.target.value)} sx={{ flexGrow: 1, minWidth: 220 }}
                    InputProps={{ startAdornment: <SearchIcon sx={{ ml: 1, color: 'text.secondary' }} /> }} />
                <TextField select size="small" label="לקוח" value={companyFilter} onChange={e => setCompanyFilter(e.target.value)} sx={{ minWidth: 200 }}>
                    <MenuItem value="">כל הלקוחות</MenuItem>
                    {companies.filter(c => domains.some(d => d.company_id === c.id)).map(c => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
                </TextField>
                {filter !== 'all' && <Chip label={`סינון: ${({ fail: 'דורש טיפול', warn: 'מומלץ לשפר', ok: 'תקין', expiring: 'תוקף מסתיים', unscanned: 'לא נבדקו', nocompany: 'בלי לקוח' } as Record<string, string>)[filter]}`} onDelete={() => setFilter('all')} />}
                {!narrow && <ToggleButtonGroup value={viewMode} exclusive size="small" onChange={(_, v) => v && setView(v)}>
                    <ToggleButton value="list"><Tooltip title="טבלה"><ListViewIcon /></Tooltip></ToggleButton>
                    <ToggleButton value="grid"><Tooltip title="כרטיסים"><GridViewIcon /></Tooltip></ToggleButton>
                </ToggleButtonGroup>}
                <Tooltip title="רענן"><IconButton onClick={() => loadDomains(true)} size="small"><RefreshIcon /></IconButton></Tooltip>
            </Box>

            {visible.length === 0 && (
                <Paper variant="outlined" sx={{ p: 4, textAlign: 'center' }}>
                    <Typography color="text.secondary">{domains.length ? 'אין דומיינים שמתאימים לסינון' : 'עדיין אין דומיינים במעקב'}</Typography>
                </Paper>
            )}

            {viewMode === 'grid' || narrow ? (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: 1.5 }} data-testid="dom-cards">
                    {visible.map(d => (
                        <Card key={d.id} variant="outlined" sx={{ borderRadius: 3 }}>
                            <CardActionArea onClick={() => navigate(`/domains/${d.id}`)}>
                                <CardContent sx={{ pb: 1 }}>
                                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 1 }}>
                                        <Typography variant="subtitle1" fontWeight={700} noWrap dir="ltr">{d.url}</Typography>
                                        <LevelChip health={d.health} score={d.score} />
                                    </Box>
                                    <Typography variant="caption" color="text.secondary" component="div" noWrap>{d.company || 'לא משויך ללקוח'}</Typography>
                                    {d.top_issue && <Typography variant="body2" sx={{ mt: 1, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{d.top_issue}</Typography>}
                                    <Box sx={{ display: 'flex', gap: 1, mt: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                                        <Typography variant="caption" color="text.secondary">SSL</Typography>
                                        <DaysChip date={d.ssl_expiry_date} help="ssl" bad={BAD_SSL.has(d.ssl_status || '')} empty={sslNote(d) || '—'} />
                                        <Typography variant="caption" color="text.secondary">רישום</Typography>
                                        <DaysChip date={d.domain_expiry_date} help="registration" />
                                        <DmarcChip dmarc={d.summary?.dmarc} mail={d.summary?.mail} />
                                    </Box>
                                </CardContent>
                            </CardActionArea>
                            {canWrite && <Box sx={{ px: 1, pb: 1 }}>{actions(d)}</Box>}
                        </Card>
                    ))}
                </Box>
            ) : visible.length > 0 && (
                <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 3 }}>
                    <Table size="small" data-testid="dom-table" sx={{ '& td': { py: 0.75 } }}>
                        <TableHead>
                            <TableRow>
                                {head('url', 'דומיין', 'company')}
                                {head('health', 'מצב', 'score')}
                                {head('issue', 'הבעיה העיקרית', 'top_issue')}
                                {head('ssl', 'SSL', 'ssl')}
                                {head('domain', 'רישום', 'registration')}
                                {head('mail', 'דואר', 'mail')}
                                {head('scan', 'בדיקה', 'last_scan')}
                                {canWrite && <TableCell />}
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {visible.map(d => (
                                <TableRow key={d.id} hover sx={{ cursor: 'pointer' }} onClick={() => navigate(`/domains/${d.id}`)}>
                                    <TableCell sx={{ maxWidth: 220 }}>
                                        <Typography fontWeight={600} dir="ltr" noWrap sx={{ textAlign: 'right' }}>{d.url}</Typography>
                                        <Typography variant="caption" color={d.company ? 'text.secondary' : 'text.disabled'} noWrap component="div">
                                            {d.company || (d.company_suggestion?.company && !d.company_suggestion.dismissed ? `הצעה: ${d.company_suggestion.company}` : 'בלי לקוח')}
                                        </Typography>
                                    </TableCell>
                                    <TableCell><LevelChip health={d.health} score={d.score} /></TableCell>
                                    <TableCell sx={{ maxWidth: 380 }}>
                                        {d.top_issue ? <Tooltip title={d.top_issue}><Typography variant="body2" noWrap>{d.top_issue}</Typography></Tooltip>
                                            : <Typography variant="body2" color="text.secondary">{d.last_scan_at ? '—' : 'עוד לא נבדק'}</Typography>}
                                    </TableCell>
                                    <TableCell><DaysChip date={d.ssl_expiry_date} help="ssl" bad={BAD_SSL.has(d.ssl_status || '')} empty={sslNote(d) || '—'} /></TableCell>
                                    <TableCell><DaysChip date={d.domain_expiry_date} help="registration" /></TableCell>
                                    <TableCell sx={{ maxWidth: 200 }}>
                                        <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center', flexWrap: 'nowrap', overflow: 'hidden' }}>
                                            <Help k="mail" extra={d.mail_provider || undefined}><Typography variant="body2" noWrap dir="auto" sx={{ minWidth: 0, cursor: 'help' }}>{d.summary?.mail === false ? 'אין דואר' : (d.mail_provider || '—').split(',')[0]}</Typography></Help>
                                            <DmarcChip dmarc={d.summary?.dmarc} mail={d.summary?.mail} />
                                        </Box>
                                    </TableCell>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                        {d.scan_status !== 'idle'
                                            ? <Chip size="small" color="info" label={d.scan_status === 'queued' ? 'בתור' : 'רצה...'} />
                                            : <Typography variant="caption" color="text.secondary">{fmtAgo(d.last_scan_at)}</Typography>}
                                    </TableCell>
                                    {canWrite && <TableCell sx={{ whiteSpace: 'nowrap' }}>{actions(d)}</TableCell>}
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            )}

            <Dialog open={suggestOpen} onClose={() => setSuggestOpen(false)} maxWidth="md" fullWidth>
                <DialogTitle>שיוך דומיינים ללקוחות</DialogTitle>
                <DialogContent>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                        הפורטל מצא לקוח מתאים לפי דומיינים מאומתים ב-Microsoft 365, כתובות מייל של עובדים ושם הבעלים ברישום. מאשרים אחד-אחד או את כל ההצעות הבטוחות.
                    </Typography>
                    <Table size="small" data-testid="dom-suggest-table">
                        <TableHead><TableRow><TableCell>דומיין</TableCell><TableCell>לקוח מוצע</TableCell><TableCell>למה</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>{suggestions.map(d => (
                            <TableRow key={d.id}>
                                <TableCell><Ltr>{d.url}</Ltr></TableCell>
                                <TableCell><b>{d.company_suggestion?.company}</b>{' '}
                                    <Chip size="small" variant="outlined" color={d.company_suggestion?.confidence === 'high' ? 'success' : d.company_suggestion?.confidence === 'medium' ? 'warning' : 'default'}
                                        label={({ high: 'בטוח', medium: 'סביר', low: 'חלש' } as Record<string, string>)[d.company_suggestion?.confidence || 'low']} /></TableCell>
                                <TableCell><Typography variant="caption">{d.company_suggestion?.reason}</Typography></TableCell>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                    <Button size="small" onClick={async () => { await api.setDomainCompany(d.id, d.company_suggestion!.company_id!); loadDomains(true); }}>אישור</Button>
                                    <Button size="small" color="inherit" onClick={async () => { await api.setDomainCompany(d.id, null, true); loadDomains(true); }}>לא זה</Button>
                                </TableCell>
                            </TableRow>))}
                        </TableBody>
                    </Table>
                    {!suggestions.length && <Typography sx={{ mt: 2 }} color="text.secondary">אין הצעות פתוחות.</Typography>}
                </DialogContent>
                <DialogActions>
                    {canWrite && <Button onClick={async () => { const r = await api.refreshDomainSuggestions(); enqueueSnackbar(`${r.suggested} הצעות`, { variant: 'info' }); loadDomains(true); }}>חיפוש הצעות מחדש</Button>}
                    <Box sx={{ flex: 1 }} />
                    <Button onClick={() => setSuggestOpen(false)}>סגירה</Button>
                    {canWrite && <Button variant="contained" disabled={!suggestions.some(d => d.company_suggestion?.confidence === 'high')} data-testid="dom-accept-high"
                        onClick={async () => { const r = await api.acceptDomainSuggestions({ confidence: 'high' }); enqueueSnackbar(`שויכו ${r.linked} דומיינים`, { variant: 'success' }); loadDomains(true); }}>
                        אישור כל ההצעות הבטוחות</Button>}
                </DialogActions>
            </Dialog>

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

        </Box>
    );
}
