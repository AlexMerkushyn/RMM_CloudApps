/**
 * «ניהול» → «חברות»: list with search / inactive filter / counts, create & edit (slug generated when empty,
 * parent without cycles, active switch), delete with what it removes, Excel import with a per-row report.
 * Backend: routers/companies.py.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DataGrid, GridActionsCellItem, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
    InputAdornment, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import {
    Add as AddIcon, Dashboard as TemplateIcon, DeleteOutline as DeleteIcon, Download as DownloadIcon, Edit as EditIcon, Email as MailIcon,
    FolderShared as PortfolioIcon, Search as SearchIcon, UploadFile as UploadIcon, ViewList as FormIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type Company, type CompanyImportResult, type CompanyUsage } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';
import { HomeTemplateDialog } from './HomeTemplateDialog';

const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$/;
const slugify = (s: string) => s.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 50);

type Form = { name: string; slug: string; parent_id: string | null; is_active: boolean };
type Stats = Record<string, { employees: number; articles: number; tickets: number }>;

const USAGE_LABELS: [keyof CompanyUsage, string][] = [
    ['employees', 'עובדים'], ['articles', 'מאמרי מאגר מידע'], ['kb_folders', 'תיקיות במאגר'], ['notes', 'פתקים'],
    ['tickets', 'קריאות שירות'], ['forms', 'גרסאות טופס קריאה'], ['topologies', 'מפות רשת'], ['diagrams', 'תרשימים'], ['smtp', 'הגדרת התראות'],
];

/** ids of the company and all its descendants (cannot be its parent) */
const descendants = (companies: Company[], id: string) => {
    const out = new Set([id]);
    let grew = true;
    while (grew) {
        grew = false;
        for (const c of companies) if (c.parent_id && out.has(c.parent_id) && !out.has(c.id)) { out.add(c.id); grew = true; }
    }
    return out;
};

const CompanyDialog: React.FC<{ open: boolean; company: Company | null; companies: Company[]; onClose: () => void; onSaved: () => void }> =
    ({ open, company, companies, onClose, onSaved }) => {
        const { enqueueSnackbar } = useSnackbar();
        const [form, setForm] = useState<Form>({ name: '', slug: '', parent_id: null, is_active: true });
        const [slugTouched, setSlugTouched] = useState(false);
        const [busy, setBusy] = useState(false);
        const [error, setError] = useState<string | null>(null);

        useEffect(() => {
            if (!open) return;
            setForm(company ? { name: company.name, slug: company.slug, parent_id: company.parent_id || null, is_active: company.is_active !== false }
                : { name: '', slug: '', parent_id: null, is_active: true });
            setSlugTouched(!!company);
            setError(null);
        }, [open, company]);

        const blocked = useMemo(() => (company ? descendants(companies, company.id) : new Set<string>()), [companies, company]);
        const parents = companies.filter(c => !blocked.has(c.id));
        const slugBad = !!form.slug && !SLUG_RE.test(form.slug);
        const slugTaken = !!form.slug && companies.some(c => c.slug === form.slug && c.id !== company?.id);
        const nameTaken = companies.some(c => c.name.trim().toLowerCase() === form.name.trim().toLowerCase() && c.id !== company?.id);
        const autoSlug = slugify(form.name);

        const save = async () => {
            setBusy(true);
            setError(null);
            try {
                const body = { name: form.name, slug: form.slug, parent_id: form.parent_id, is_active: form.is_active };
                if (company) await api.updateCompany(company.id, body);
                else await api.createCompany(body);
                enqueueSnackbar(company ? 'החברה עודכנה' : 'החברה נוספה', { variant: 'success' });
                onSaved();
                onClose();
            } catch (e) {
                setError(apiErrorText(e, 'השמירה נכשלה'));
            } finally { setBusy(false); }
        };

        return (
            <Dialog open={open} onClose={() => !busy && onClose()} fullWidth maxWidth="sm">
                <DialogTitle>{company ? `עריכת ${company.name}` : 'חברה חדשה'}</DialogTitle>
                <DialogContent>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                        {error && <Alert severity="error">{error}</Alert>}
                        <TextField autoFocus required label="שם החברה" size="small" value={form.name} inputProps={{ maxLength: 255, 'data-testid': 'company-name' }}
                            onChange={e => setForm({ ...form, name: e.target.value, slug: slugTouched ? form.slug : slugify(e.target.value) })}
                            helperText={nameTaken ? 'כבר קיימת חברה בשם הזה' : undefined} color={nameTaken ? 'warning' : undefined} />
                        <TextField label="מזהה (slug)" size="small" value={form.slug} error={slugBad || slugTaken}
                            onChange={e => { setSlugTouched(true); setForm({ ...form, slug: e.target.value.toLowerCase() }); }}
                            inputProps={{ dir: 'ltr', maxLength: 50, 'data-testid': 'company-slug' }}
                            helperText={slugTaken ? 'המזהה כבר בשימוש' : slugBad ? 'אותיות לטיניות קטנות, ספרות ומקף בלבד'
                                : !form.slug ? (company ? 'חובה' : `ריק = ייווצר אוטומטית${autoSlug ? '' : ' (company-…)'}`) : 'משמש בקישורים ובייבוא; לא חובה לשנות'} />
                        <Autocomplete size="small" options={parents} value={companies.find(c => c.id === form.parent_id) || null}
                            getOptionLabel={o => o.name} isOptionEqualToValue={(a, b) => a.id === b.id}
                            onChange={(_, v) => setForm({ ...form, parent_id: v?.id || null })}
                            renderInput={p => <TextField {...p} label="חברת אם" helperText="ריק = חברה ראשית. לא ניתן לבחור את החברה עצמה או תת-חברה שלה" />} />
                        <FormControlLabel label={form.is_active ? 'פעילה' : 'לא פעילה (מוסתרת מבחירת חברה בתיק לקוח ובפתיחת קריאה)'}
                            control={<Switch checked={form.is_active} onChange={e => setForm({ ...form, is_active: e.target.checked })} />} />
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={onClose} disabled={busy}>ביטול</Button>
                    <Button variant="contained" onClick={save} disabled={busy || !form.name.trim() || slugBad || slugTaken || (!!company && !form.slug)}
                        data-testid="company-save">{company ? 'שמירה' : 'הוספה'}</Button>
                </DialogActions>
            </Dialog>
        );
    };

const DeleteDialog: React.FC<{ company: Company | null; onClose: () => void; onDeleted: () => void }> = ({ company, onClose, onDeleted }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [usage, setUsage] = useState<CompanyUsage | null>(null);
    const [confirm, setConfirm] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        setUsage(null);
        setConfirm('');
        if (company) api.getCompanyUsage(company.id).then(setUsage).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
    }, [company, enqueueSnackbar]);
    const items = usage ? USAGE_LABELS.filter(([k]) => usage[k] > 0) : [];
    const doDelete = async () => {
        if (!company) return;
        setBusy(true);
        try {
            await api.deleteCompany(company.id);
            enqueueSnackbar(`החברה ${company.name} נמחקה`, { variant: 'success' });
            onDeleted();
            onClose();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Dialog open={!!company} onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
            <DialogTitle>מחיקת {company?.name}</DialogTitle>
            <DialogContent>
                {!usage ? <Box textAlign="center" py={3}><CircularProgress /></Box> : (
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                        <Alert severity="error">המחיקה סופית ולא ניתנת לביטול (אלא משחזור גיבוי).</Alert>
                        {items.length ? (
                            <Box>
                                <Typography variant="body2" sx={{ mb: 1 }}>יימחקו יחד עם החברה:</Typography>
                                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                                    {items.map(([k, label]) => <Chip key={k} size="small" color="error" variant="outlined" label={`${label}: ${usage[k]}`} />)}
                                </Box>
                            </Box>
                        ) : <Typography variant="body2">לחברה אין נתונים נוספים.</Typography>}
                        {usage.children > 0 && <Alert severity="info">{usage.children} תת-חברות יהפכו לחברות ראשיות (הן לא יימחקו).</Alert>}
                        <TextField size="small" label="להקליד את שם החברה לאישור" value={confirm} onChange={e => setConfirm(e.target.value)}
                            inputProps={{ 'data-testid': 'company-delete-confirm' }} />
                    </Box>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                <Button color="error" variant="contained" disabled={busy || !usage || confirm.trim() !== company?.name.trim()} onClick={doDelete}
                    data-testid="company-delete">מחיקה</Button>
            </DialogActions>
        </Dialog>
    );
};

const ImportDialog: React.FC<{ open: boolean; onClose: () => void; onDone: () => void }> = ({ open, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [result, setResult] = useState<CompanyImportResult | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const fileRef = useRef<HTMLInputElement>(null);
    useEffect(() => { if (open) { setResult(null); setError(null); } }, [open]);
    const upload = async (f: File) => {
        setBusy(true);
        setError(null);
        try {
            const r = await api.importCompaniesExcel(f);
            setResult(r);
            if (r.imported) onDone();
        } catch (e) { setError(apiErrorText(e, 'הייבוא נכשל')); } finally { setBusy(false); }
    };
    const STATUS: Record<string, { label: string; color: 'success' | 'default' | 'error' }> = {
        created: { label: 'נוספה', color: 'success' }, skipped: { label: 'דולגה', color: 'default' }, error: { label: 'שגיאה', color: 'error' },
    };
    return (
        <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="md" fullWidth>
            <DialogTitle>ייבוא חברות מקובץ</DialogTitle>
            <DialogContent dividers>
                <Typography variant="body2" sx={{ mb: 1 }}>
                    Excel (‎.xlsx, ‎.xls) או CSV. עמודות לפי הכותרת: <b>שם חברה</b> (חובה), <b>מזהה</b> (ריק = אוטומטי), <b>חברת אם</b> (שם או מזהה), <b>פעילה</b> (כן / לא).
                    חברה שכבר קיימת (אותו שם או מזהה) מדולגת.
                </Typography>
                <Box sx={{ display: 'flex', gap: 1, my: 2, flexWrap: 'wrap' }}>
                    <Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <UploadIcon />} disabled={busy}
                        onClick={() => fileRef.current?.click()}>בחירת קובץ</Button>
                    <Button startIcon={<DownloadIcon />} onClick={() => api.downloadCompaniesTemplate().catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))}>הורדת תבנית</Button>
                    <input ref={fileRef} type="file" hidden accept=".xlsx,.xls,.xlsm,.ods,.csv" data-testid="company-import-file"
                        onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) upload(f); }} />
                </Box>
                {error && <Alert severity="error">{error}</Alert>}
                {result && (
                    <>
                        <Alert severity={result.errors ? 'warning' : 'success'} sx={{ mb: 1.5 }}>{result.message}</Alert>
                        <Table size="small">
                            <TableHead><TableRow><TableCell>שורה</TableCell><TableCell>שם</TableCell><TableCell>מזהה</TableCell><TableCell>תוצאה</TableCell><TableCell>הערה</TableCell></TableRow></TableHead>
                            <TableBody>
                                {result.rows.map(r => (
                                    <TableRow key={r.row}>
                                        <TableCell>{r.row}</TableCell><TableCell>{r.name}</TableCell><TableCell><bdi dir="ltr">{r.slug}</bdi></TableCell>
                                        <TableCell><Chip size="small" label={STATUS[r.status].label} color={STATUS[r.status].color} /></TableCell>
                                        <TableCell>{r.message}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </>
                )}
            </DialogContent>
            <DialogActions><Button onClick={onClose} disabled={busy}>סגירה</Button></DialogActions>
        </Dialog>
    );
};

export const CompaniesSection: React.FC = () => {
    const { user } = useAuth();
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const canRead = checkPermission(user, 'companies', 'read');
    const canWrite = checkPermission(user, 'companies', 'write');
    const canMail = checkPermission(user, 'system.smtp', 'read');
    const canForms = checkPermission(user, 'tickets.forms', 'write');
    const canPortfolio = checkPermission(user, 'portfolio', 'read');
    const [companies, setCompanies] = useState<Company[]>([]);
    const [stats, setStats] = useState<Stats>({});
    const [loading, setLoading] = useState(true);
    const [search, setSearch] = useState('');
    const [showInactive, setShowInactive] = useState(true);
    const [edit, setEdit] = useState<{ open: boolean; company: Company | null }>({ open: false, company: null });
    const [toDelete, setToDelete] = useState<Company | null>(null);
    const [importOpen, setImportOpen] = useState(false);
    const [templateOpen, setTemplateOpen] = useState(false);

    const load = useCallback(async () => {
        try {
            setCompanies(await api.getCompanies());
            if (canRead) {
                const s = await api.getCompaniesStats();
                setStats(Object.fromEntries(s.map(x => [x.company_id, x])));
            }
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת החברות'), { variant: 'error' }); } finally { setLoading(false); }
    }, [canRead, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);

    const byId = useMemo(() => Object.fromEntries(companies.map(c => [c.id, c])), [companies]);
    const q = search.trim().toLowerCase();
    const rows = companies.filter(c => (showInactive || c.is_active !== false)
        && (!q || c.name.toLowerCase().includes(q) || c.slug.includes(q) || (c.parent_id && byId[c.parent_id]?.name.toLowerCase().includes(q))));
    const inactive = companies.filter(c => c.is_active === false).length;

    const toggleActive = async (c: Company) => {
        try {
            await api.updateCompany(c.id, { is_active: c.is_active === false });
            load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'העדכון נכשל'), { variant: 'error' }); }
    };

    const columns: GridColDef<Company>[] = [
        {
            field: 'name', headerName: 'שם החברה', flex: 1, minWidth: 200,
            renderCell: p => (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, height: '100%' }}>
                    <Typography variant="body2" fontWeight={500} color={p.row.is_active === false ? 'text.disabled' : undefined} noWrap>{p.row.name}</Typography>
                    {p.row.is_active === false && <Chip size="small" label="לא פעילה" />}
                </Box>
            ),
        },
        { field: 'parent', headerName: 'חברת אם', width: 190, valueGetter: (_v, row) => (row.parent_id ? byId[row.parent_id]?.name || '' : '') },
        { field: 'slug', headerName: 'מזהה', width: 160, renderCell: p => <bdi dir="ltr">{p.row.slug}</bdi> },
        ...(canRead ? [
            { field: 'employees', headerName: 'עובדים', width: 90, type: 'number' as const, valueGetter: (_v: unknown, row: Company) => stats[row.id]?.employees || 0 },
            { field: 'articles', headerName: 'מאמרים', width: 90, type: 'number' as const, valueGetter: (_v: unknown, row: Company) => stats[row.id]?.articles || 0 },
            { field: 'tickets', headerName: 'קריאות', width: 90, type: 'number' as const, valueGetter: (_v: unknown, row: Company) => stats[row.id]?.tickets || 0 },
        ] : []),
        { field: 'created_at', headerName: 'נוצרה', width: 110, valueGetter: (_v, row) => (row.created_at ? new Date(row.created_at) : null), type: 'date' },
        {
            field: 'actions', type: 'actions', headerName: 'פעולות', width: 220,
            getActions: p => [
                ...(canWrite ? [
                    <GridActionsCellItem key="edit" icon={<EditIcon />} label="עריכה" onClick={() => setEdit({ open: true, company: p.row })} />,
                    <GridActionsCellItem key="active" icon={<Switch size="small" checked={p.row.is_active !== false} />} label={p.row.is_active === false ? 'הפעלה' : 'השבתה'}
                        onClick={() => toggleActive(p.row)} />,
                ] : []),
                ...(canMail ? [<GridActionsCellItem key="mail" icon={<MailIcon />} label="התראות במייל" onClick={() => navigate('/admin/mail')} showInMenu />] : []),
                ...(canForms ? [<GridActionsCellItem key="form" icon={<FormIcon />} label="טופס קריאה" onClick={() => navigate(`/companies/${p.row.id}/form`)} showInMenu />] : []),
                ...(canPortfolio ? [<GridActionsCellItem key="portfolio" icon={<PortfolioIcon />} label="תיק לקוח" onClick={() => navigate(`/portfolio/${p.row.id}/home`)} showInMenu />] : []),
                ...(canWrite ? [<GridActionsCellItem key="delete" icon={<DeleteIcon color="error" />} label="מחיקה" onClick={() => setToDelete(p.row)} showInMenu />] : []),
            ],
        },
    ];

    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', mb: 2, flexWrap: 'wrap' }}>
                <TextField size="small" placeholder="חיפוש לפי שם, מזהה או חברת אם" value={search} onChange={e => setSearch(e.target.value)}
                    sx={{ minWidth: 260, flex: { xs: 1, md: 'none' } }} inputProps={{ 'data-testid': 'company-search' }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                {inactive > 0 && (
                    <FormControlLabel label={`להציג לא פעילות (${inactive})`} control={<Switch checked={showInactive} onChange={e => setShowInactive(e.target.checked)} />} />
                )}
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{rows.length} מתוך {companies.length}</Typography>
                {canWrite && <Button variant="outlined" startIcon={<TemplateIcon />} onClick={() => setTemplateOpen(true)} data-testid="home-template">תבנית דף הבית</Button>}
                {canWrite && <Button variant="outlined" startIcon={<UploadIcon />} onClick={() => setImportOpen(true)}>ייבוא מאקסל</Button>}
                {canWrite && <Button variant="contained" startIcon={<AddIcon />} onClick={() => setEdit({ open: true, company: null })} data-testid="company-add">חברה חדשה</Button>}
            </Box>
            <Box sx={{ height: 'calc(100vh - 260px)', minHeight: 420, width: '100%' }}>
                <DataGrid rows={rows} columns={columns} loading={loading} disableRowSelectionOnClick density="compact"
                    initialState={{ sorting: { sortModel: [{ field: 'name', sort: 'asc' }] } }}
                    localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    onRowDoubleClick={p => canWrite && setEdit({ open: true, company: p.row as Company })} />
            </Box>
            <CompanyDialog open={edit.open} company={edit.company} companies={companies} onClose={() => setEdit({ open: false, company: null })} onSaved={load} />
            <DeleteDialog company={toDelete} onClose={() => setToDelete(null)} onDeleted={load} />
            <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} onDone={load} />
            <HomeTemplateDialog open={templateOpen} onClose={() => setTemplateOpen(false)} />
        </Box>
    );
};
