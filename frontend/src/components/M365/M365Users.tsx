/**
 * Users of one tenant or of all of them: search, quick filters (without 2FA, inactive, admins, blocked with a license,
 * product), a grid with licenses / 2FA / activity / mailbox, and a drawer with everything about one user. «ייצוא» (owner 2026-11-26)
 * downloads exactly the rows on the screen — Excel or CSV, built by the server from our copy.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Box, Button, Chip, Divider, Drawer, IconButton, InputAdornment, ListItemIcon, ListItemText, Menu, MenuItem, Paper, Table, TableBody, TableCell, TableRow, TextField,
    ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { AdminPanelSettings as AdminIcon, Close as CloseIcon, FileDownloadOutlined as DownloadIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M365UserRow } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { LicenseChips, MfaChip, UsageBar } from './m365Common';
import { KIND, METHOD, ago, bytes, date, dt } from './m365Util';

type Quick = 'all' | 'nomfa' | 'inactive' | 'admins' | 'blocked' | 'nolicense';
const QUICK: [Quick, string][] = [['all', 'הכול'], ['nomfa', 'ללא 2FA'], ['inactive', 'לא פעילים 30 יום'], ['admins', 'מנהלים'],
    ['blocked', 'חסומים עם רישיון'], ['nolicense', 'ללא רישיון']];

const inactive = (u: M365UserRow) => u.kind === 'person' && u.enabled && (!u.last_seen || Date.now() - new Date(u.last_seen).getTime() > 30 * 86400000);

export const M365Users: React.FC<{ tenant?: number; height?: string; initialQuick?: Quick }> = ({ tenant, height = 'calc(100vh - 330px)', initialQuick = 'all' }) => {
    const [rows, setRows] = useState<M365UserRow[] | null>(null);
    const [error, setError] = useState('');
    const [q, setQ] = useState('');
    const [quick, setQuick] = useState<Quick>(initialQuick);
    const [kind, setKind] = useState('people');
    const [product, setProduct] = useState('');
    const [open, setOpen] = useState<M365UserRow | null>(null);
    const { enqueueSnackbar } = useSnackbar();
    const [exportAnchor, setExportAnchor] = useState<HTMLElement | null>(null);
    const [exporting, setExporting] = useState(false);
    useEffect(() => { api.m365Users(tenant).then(setRows).catch(e => setError(apiErrorText(e, 'טעינת המשתמשים נכשלה'))); }, [tenant]);
    const products = useMemo(() => [...new Set((rows || []).flatMap(r => r.licenses.filter(l => !l.free).map(l => l.name)))].sort(), [rows]);
    const shown = useMemo(() => {
        const t = q.trim().toLowerCase();
        return (rows || []).filter(r => {
            if (kind === 'people' && !['person', 'unlicensed'].includes(r.kind)) return false;
            if (kind !== 'people' && kind !== 'all' && r.kind !== kind) return false;
            if (product && !r.licenses.some(l => l.name === product)) return false;
            if (quick === 'nomfa' && !(r.mfa_status === 'missing' && r.enabled && r.kind === 'person')) return false;
            if (quick === 'inactive' && !inactive(r)) return false;
            if (quick === 'admins' && !r.admin_roles.length) return false;
            if (quick === 'blocked' && !(!r.enabled && r.licenses.some(l => !l.free))) return false;
            if (quick === 'nolicense' && r.kind !== 'unlicensed') return false;
            return !t || `${r.name} ${r.upn} ${r.mail || ''} ${r.job || ''} ${r.department || ''} ${r.company} ${r.mobile || ''}`.toLowerCase().includes(t);
        });
    }, [rows, q, quick, kind, product]);
    const many = new Set((rows || []).map(r => r.tenant_ref)).size > 1;

    const cols: GridColDef<M365UserRow>[] = [
        { field: 'name', headerName: 'משתמש', flex: 1.4, minWidth: 220, renderCell: p => (
            <Box sx={{ lineHeight: 1.25, py: 0.5, minWidth: 0 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                    <Typography variant="body2" fontWeight={600} noWrap sx={{ opacity: p.row.enabled ? 1 : 0.55 }}>{p.row.name}</Typography>
                    {p.row.admin_roles.length > 0 && <Tooltip title={p.row.admin_roles.join(', ')}><AdminIcon sx={{ fontSize: 16, color: 'warning.main' }} /></Tooltip>}
                    {!p.row.enabled && <Chip size="small" label="חסום" sx={{ height: 18 }} />}
                </Box>
                <Typography variant="caption" color="text.secondary" noWrap dir="ltr" component="div" sx={{ textAlign: 'right' }}>{p.row.upn}</Typography>
            </Box>) },
        ...(many ? [{ field: 'company', headerName: 'חברה', flex: 0.8, minWidth: 130 } as GridColDef<M365UserRow>] : []),
        { field: 'kind', headerName: 'סוג', width: 110, renderCell: p => <Chip size="small" label={KIND[p.row.kind]?.label || p.row.kind} color={KIND[p.row.kind]?.color} variant="outlined" sx={{ height: 22 }} /> },
        { field: 'license_names', headerName: 'רישיונות', flex: 1.3, minWidth: 200, renderCell: p => <LicenseChips licenses={p.row.licenses} max={2} /> },
        { field: 'mfa_status', headerName: '2FA', width: 140, renderCell: p => (p.row.kind === 'person' || p.row.kind === 'unlicensed' ? <MfaChip mfa={p.row.mfa} /> : '—') },
        { field: 'last_seen', headerName: 'פעילות אחרונה', width: 130, renderCell: p => (
            <Tooltip title={p.row.last_seen ? dt(p.row.last_seen) : 'אין נתון'}><span style={{ color: inactive(p.row) ? '#d03b3b' : undefined }}>{p.row.last_seen ? ago(p.row.last_seen) : '—'}</span></Tooltip>) },
        { field: 'mailbox_used', headerName: 'תיבת דואר', width: 150, renderCell: p => (p.row.mailbox_quota ? <UsageBar used={p.row.mailbox_used || 0} total={p.row.mailbox_quota} label={bytes(p.row.mailbox_used)} /> : '—') },
        { field: 'job', headerName: 'תפקיד', flex: 0.8, minWidth: 120 },
        { field: 'department', headerName: 'מחלקה', flex: 0.6, minWidth: 100 },
        { field: 'mobile', headerName: 'נייד', width: 120, renderCell: p => <span dir="ltr">{p.row.mobile || '—'}</span> },
    ];

    if (error) return <Alert severity="error">{error}</Alert>;
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                <TextField size="small" placeholder="חיפוש שם, משתמש, תפקיד, טלפון…" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 260 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <ToggleButtonGroup size="small" exclusive value={quick} onChange={(_, v) => v && setQuick(v)}>
                    {QUICK.map(([k, l]) => <ToggleButton key={k} value={k} sx={{ px: 1.25 }}>{l}</ToggleButton>)}
                </ToggleButtonGroup>
                <TextField select size="small" label="סוג" value={kind} onChange={e => setKind(e.target.value)} sx={{ width: 150 }}>
                    <MenuItem value="people">משתמשים</MenuItem><MenuItem value="all">הכול</MenuItem>
                    {Object.entries(KIND).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                </TextField>
                {products.length > 0 && (
                    <TextField select size="small" label="רישיון" value={product} onChange={e => setProduct(e.target.value)} sx={{ minWidth: 200 }}>
                        <MenuItem value="">כל הרישיונות</MenuItem>
                        {products.map(p => <MenuItem key={p} value={p}>{p}</MenuItem>)}
                    </TextField>
                )}
                <Typography variant="body2" color="text.secondary">{shown.length} מתוך {rows?.length ?? 0}</Typography>
                <Box sx={{ flex: 1 }} />
                <Tooltip title="הורדת המשתמשים שבטבלה (לפי החיפוש והסינון) — עם רישיונות, 2FA, פעילות ותיבת דואר">
                    <span><Button size="small" variant="outlined" startIcon={<DownloadIcon />} disabled={!shown.length || exporting}
                        onClick={e => setExportAnchor(e.currentTarget)} data-testid="m365-users-export">ייצוא ל-Excel</Button></span>
                </Tooltip>
                <Menu anchorEl={exportAnchor} open={!!exportAnchor} onClose={() => setExportAnchor(null)}>
                    {(['xlsx', 'csv'] as const).map(fmt => (
                        <MenuItem key={fmt} data-testid={`m365-users-export-${fmt}`} onClick={async () => {
                            setExportAnchor(null);
                            setExporting(true);
                            try { await api.m365UsersExport(shown.map(r => r.id), fmt, tenant); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); }
                            finally { setExporting(false); }
                        }}>
                            <ListItemIcon><DownloadIcon fontSize="small" /></ListItemIcon>
                            <ListItemText>{fmt === 'xlsx' ? 'Excel ‏(‎.xlsx)' : 'CSV'}</ListItemText>
                        </MenuItem>
                    ))}
                </Menu>
            </Box>
            <Box sx={{ height, minHeight: 380 }} data-testid="m365-users">
                <DataGrid rows={shown} columns={cols} loading={!rows} density="compact" getRowHeight={() => 'auto'} disableRowSelectionOnClick
                    onRowClick={p => setOpen(p.row)} localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' }, '& .MuiDataGrid-cell': { py: 0.5, display: 'flex', alignItems: 'center' } }}
                    initialState={{ sorting: { sortModel: [{ field: 'name', sort: 'asc' }] } }} />
            </Box>
            <UserDrawer user={open} onClose={() => setOpen(null)} />
        </Box>
    );
};

const Row: React.FC<{ k: string; v: React.ReactNode }> = ({ k, v }) => (
    <TableRow><TableCell sx={{ color: 'text.secondary', width: 150, border: 0, py: 0.5 }}>{k}</TableCell><TableCell sx={{ border: 0, py: 0.5 }}>{v || '—'}</TableCell></TableRow>
);

export const UserDrawer: React.FC<{ user: M365UserRow | null; onClose: () => void }> = ({ user: u, onClose }) => (
    <Drawer anchor="left" open={!!u} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', sm: 480 } } }}>
        {u && (
            <Box sx={{ p: 2.5 }} data-testid="m365-user">
                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="h6" fontWeight={700}>{u.name}</Typography>
                        <Typography variant="body2" color="text.secondary" dir="ltr" sx={{ textAlign: 'right' }}>{u.upn}</Typography>
                        <Box sx={{ display: 'flex', gap: 0.5, mt: 1, flexWrap: 'wrap' }}>
                            <Chip size="small" label={KIND[u.kind]?.label || u.kind} color={KIND[u.kind]?.color} />
                            <Chip size="small" label={u.enabled ? 'פעיל' : 'חסום'} color={u.enabled ? 'success' : 'default'} variant="outlined" />
                            {u.kind !== 'guest' && <MfaChip mfa={u.mfa} />}
                            {u.admin_roles.map(r => <Chip key={r} size="small" color="warning" label={r} />)}
                        </Box>
                    </Box>
                    <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                </Box>
                <Paper variant="outlined" sx={{ p: 1.5, mt: 2, borderRadius: 2 }}>
                    <Typography variant="subtitle2" gutterBottom>רישיונות</Typography>
                    {u.licenses.length ? u.licenses.map(l => (
                        <Box key={l.sku_id} sx={{ display: 'flex', justifyContent: 'space-between', py: 0.25 }}>
                            <Typography variant="body2">{l.name}{l.free ? ' (חינם)' : ''}</Typography>
                            <Typography variant="caption" color="text.secondary">{l.next_date ? `חידוש / סיום ${date(l.next_date)}` : ''}</Typography>
                        </Box>
                    )) : <Typography variant="body2" color="text.secondary">ללא רישיון</Typography>}
                </Paper>
                <Table size="small" sx={{ mt: 1.5 }}>
                    <TableBody>
                        <Row k="חברה" v={u.company} />
                        <Row k="תפקיד" v={u.job} /><Row k="מחלקה" v={u.department} /><Row k="משרד" v={u.office} /><Row k="מנהל/ת" v={u.manager} />
                        <Row k="נייד" v={u.mobile && <span dir="ltr">{u.mobile}</span>} />
                        <Row k="טלפון" v={u.phones.length ? <span dir="ltr">{u.phones.join(', ')}</span> : null} />
                        <Row k="דוא״ל" v={u.mail && <span dir="ltr">{u.mail}</span>} />
                        <Row k="שיטות 2FA" v={(u.mfa.methods || []).filter(m => m !== 'email').map(m => METHOD[m] || m).join(', ')} />
                        <Row k="MFA אישי" v={u.mfa.per_user} />
                        <Row k="כניסה אחרונה" v={u.last_sign_in ? `${dt(u.last_sign_in)} (${ago(u.last_sign_in)})` : null} />
                        <Row k="דואר / OneDrive / Teams" v={['exchange', 'onedrive', 'teams'].map(k => (u.activity[k] ? date(u.activity[k]) : '—')).join(' · ')} />
                        <Row k="תיבת דואר" v={u.mailbox_quota ? `${bytes(u.mailbox_used)} מתוך ${bytes(u.mailbox_quota)} (${u.mailbox_pct}%)${u.mailbox.items ? ` · ${u.mailbox.items.toLocaleString()} פריטים` : ''}` : null} />
                        <Row k="OneDrive" v={u.onedrive_used != null ? bytes(u.onedrive_used) : null} />
                        <Row k="נוצר" v={date(u.created)} /><Row k="סיסמה שונתה" v={u.password_changed ? `${date(u.password_changed)} (${ago(u.password_changed)})` : null} />
                        <Row k="מיקום שימוש" v={u.usage_location} />
                    </TableBody>
                </Table>
                <Divider sx={{ my: 1.5 }} />
                <Typography variant="caption" color="text.secondary">הנתונים נקראים מ-Microsoft 365 בלבד — שינויים נעשים במרכז הניהול של Microsoft.</Typography>
            </Box>
        )}
    </Drawer>
);
