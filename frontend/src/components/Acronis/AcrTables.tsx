/** Devices grid and alerts feed — used on their own pages and inside a customer (customer prop). */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Box, Chip, Dialog, DialogContent, DialogTitle, IconButton, InputAdornment, MenuItem, TextField, ToggleButton, ToggleButtonGroup,
    Typography,
} from '@mui/material';
import { Close as CloseIcon, Lock as LockIcon, Search as SearchIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { AcrAlert, AcrArchive, AcrDeviceShort } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { DeviceDrawer } from './DeviceDrawer';
import { SeverityChip, StatusChip } from './acrCommon';
import { KIND_LABEL, SEVERITY, ago, bytes, daysSince, dt } from './acrUtil';

const gridSx = { '& .MuiDataGrid-row': { cursor: 'pointer' }, '& .acr-bad': { bgcolor: 'rgba(211,47,47,.06)' } };

export const DevicesTable: React.FC<{ customer?: string; showCustomer?: boolean; height?: string | number; initialStatus?: string }> =
    ({ customer, showCustomer = true, height = 'calc(100vh - 330px)', initialStatus = '' }) => {
        const [rows, setRows] = useState<AcrDeviceShort[]>([]);
        const [loading, setLoading] = useState(true);
        const [err, setErr] = useState('');
        const [status, setStatus] = useState(initialStatus);
        const [kind, setKind] = useState('machine,vm');
        const [q, setQ] = useState('');
        const [open, setOpen] = useState<string | null>(null);
        const load = useCallback(() => {
            api.acrDevices({ customer, kind, status: status === 'stale' ? undefined : status || undefined })
                .then(setRows).catch(e => setErr(apiErrorText(e, 'שגיאה'))).finally(() => setLoading(false));
        }, [customer, kind, status]);
        useEffect(load, [load]);
        const shown = useMemo(() => {
            const t = q.trim().toLowerCase();
            return rows.filter(r => (status !== 'stale' || (r.plans && (daysSince(r.last_success) ?? 999) >= 2))
                && (!t || `${r.name} ${r.customer} ${r.unit || ''} ${r.ip || ''} ${r.plans || ''} ${r.os || ''}`.toLowerCase().includes(t)));
        }, [rows, q, status]);
        const columns: GridColDef<AcrDeviceShort>[] = [
            { field: 'status', headerName: 'מצב', width: 110, renderCell: p => <StatusChip status={p.row.status} /> },
            { field: 'name', headerName: 'מכשיר', flex: 1, minWidth: 180, renderCell: p => (
                <Box sx={{ lineHeight: 1.2, py: 0.5 }}><Typography variant="body2" fontWeight={600} noWrap>{p.row.name}</Typography>
                    <Typography variant="caption" color="text.secondary" noWrap>{KIND_LABEL[p.row.kind]}{p.row.os ? ` · ${p.row.os}` : ''}</Typography></Box>) },
            ...(showCustomer ? [{ field: 'customer', headerName: 'לקוח', width: 170 } as GridColDef<AcrDeviceShort>] : []),
            { field: 'unit', headerName: 'יחידה', width: 150 },
            { field: 'plans', headerName: 'תוכנית הגנה', width: 170 },
            { field: 'last_success', headerName: 'גיבוי מוצלח אחרון', width: 150, type: 'dateTime', valueGetter: (_v, r) => (r.last_success ? new Date(r.last_success) : null),
              renderCell: p => { const d = daysSince(p.row.last_success); return <Box sx={{ color: d === null ? 'text.disabled' : d >= 7 ? 'error.main' : d >= 2 ? 'warning.dark' : undefined }}>{p.row.last_success ? ago(p.row.last_success) : 'אף פעם'}</Box>; } },
            { field: 'next_backup', headerName: 'הבא', width: 130, type: 'dateTime', valueGetter: (_v, r) => (r.next_backup ? new Date(r.next_backup) : null), renderCell: p => dt(p.row.next_backup) },
            { field: 'storage', headerName: 'נפח בגיבוי', width: 110, type: 'number', renderCell: p => bytes(p.row.storage) },
            { field: 'backups', headerName: 'נקודות', width: 80, type: 'number' },
            { field: 'online', headerName: 'מחובר', width: 80, renderCell: p => (p.row.online === null ? '—' : p.row.online ? '●' : <span style={{ color: '#999' }}>○</span>) },
            { field: 'cyberfit', headerName: 'CyberFit', width: 85, type: 'number' },
            { field: 'ip', headerName: 'IP', width: 130, renderCell: p => <bdi dir="ltr">{p.row.ip}</bdi> },
        ];
        return (
            <Box>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                    <ToggleButtonGroup size="small" exclusive value={status} onChange={(_, v) => v !== null && setStatus(v)}>
                        {[['', 'הכול'], ['critical,error', 'קריטי/שגיאה'], ['warning', 'אזהרה'], ['stale', 'ללא גיבוי 2+ ימים'], ['idle,running,scheduled', 'תקין'], ['no_policies_applied', 'ללא תוכנית']]
                            .map(([v, l]) => <ToggleButton key={v} value={v}>{l}</ToggleButton>)}
                    </ToggleButtonGroup>
                    <TextField select size="small" value={kind} onChange={e => setKind(e.target.value)} sx={{ width: 190 }}>
                        <MenuItem value="machine,vm">מחשבים ומכונות וירטואליות</MenuItem><MenuItem value="machine">מחשבים ושרתים</MenuItem>
                        <MenuItem value="vm">מכונות וירטואליות</MenuItem><MenuItem value="mssql">SQL</MenuItem><MenuItem value="all">כל סוגי העומסים</MenuItem>
                    </TextField>
                    <TextField size="small" placeholder="חיפוש: מכשיר, לקוח, IP, תוכנית…" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 260, flex: 1 }}
                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                    <Typography variant="body2" color="text.secondary">{shown.length} מכשירים</Typography>
                </Box>
                {err && <Alert severity="error">{err}</Alert>}
                <Box sx={{ height }}>
                    <DataGrid rows={shown} columns={columns} getRowId={r => r.resource_id} loading={loading} density="compact" rowHeight={46}
                        localeText={heIL.components.MuiDataGrid.defaultProps.localeText} onRowClick={p => setOpen(String(p.id))} disableRowSelectionOnClick
                        initialState={{ sorting: { sortModel: [{ field: 'status', sort: 'asc' }] }, columns: { columnVisibilityModel: { ip: false, cyberfit: false } } }}
                        getRowClassName={p => (['critical', 'error'].includes(p.row.status || '') ? 'acr-bad' : '')} sx={gridSx} />
                </Box>
                <DeviceDrawer id={open} onClose={() => setOpen(null)} />
            </Box>
        );
    };

export const ArchivesTable: React.FC<{ customer?: string; height?: string | number }> = ({ customer, height = 520 }) => {
    const [rows, setRows] = useState<AcrArchive[] | null>(null);
    const [open, setOpen] = useState<string | null>(null);
    useEffect(() => { api.acrArchives(customer).then(setRows).catch(() => setRows([])); }, [customer]);
    const columns: GridColDef<AcrArchive>[] = [
        { field: 'device', headerName: 'מכשיר', flex: 1, minWidth: 160 },
        { field: 'plan', headerName: 'תוכנית', width: 180 },
        { field: 'storage_type', headerName: 'יעד', width: 130, renderCell: p => <Box><Typography variant="body2">{p.row.storage_type}</Typography></Box> },
        { field: 'vault', headerName: 'כספת', width: 150 },
        { field: 'size', headerName: 'נפח', width: 100, type: 'number', renderCell: p => bytes(p.row.size) },
        { field: 'original_size', headerName: 'מקורי', width: 100, type: 'number', renderCell: p => bytes(p.row.original_size) },
        { field: 'backups', headerName: 'נקודות', width: 80, type: 'number' },
        { field: 'first_backup', headerName: 'ראשון', width: 110, renderCell: p => dt(p.row.first_backup).split(' ')[0] },
        { field: 'last_backup', headerName: 'אחרון', width: 140, type: 'dateTime', valueGetter: (_v, r) => (r.last_backup ? new Date(r.last_backup) : null), renderCell: p => dt(p.row.last_backup) },
        { field: 'type', headerName: 'סוג', width: 90 },
        { field: 'encrypted', headerName: 'מוצפן', width: 75, renderCell: p => (p.row.encrypted ? <LockIcon aria-label="מוצפן" sx={{ fontSize: 16, verticalAlign: 'middle' }} /> : '') },
    ];
    const total = (rows || []).reduce((s, a) => s + (a.size || 0), 0);
    return (
        <Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{rows?.length ?? '…'} ארכיונים · {bytes(total)} סה"כ · לחיצה פותחת את המכשיר</Typography>
            <Box sx={{ height }}>
                <DataGrid rows={rows || []} columns={columns} loading={!rows} density="compact" localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    initialState={{ sorting: { sortModel: [{ field: 'size', sort: 'desc' }] } }} disableRowSelectionOnClick
                    onRowClick={p => p.row.resource_id && setOpen(p.row.resource_id)} sx={gridSx} />
            </Box>
            <DeviceDrawer id={open} onClose={() => setOpen(null)} />
        </Box>
    );
};

const FIELDS_SKIP = new Set(['Scan Result']);

export const AlertsFeed: React.FC<{ customer?: string; height?: string | number }> = ({ customer, height = 'calc(100vh - 360px)' }) => {
    const [data, setData] = useState<{ items: AcrAlert[]; severity: Record<string, number>; category: Record<string, number> } | null>(null);
    const [severity, setSeverity] = useState('critical,error,warning');
    const [category, setCategory] = useState('');
    const [days, setDays] = useState(7);
    const [q, setQ] = useState('');
    const [sel, setSel] = useState<AcrAlert | null>(null);
    useEffect(() => {
        const t = window.setTimeout(() => api.acrAlerts({ customer, severity: severity || undefined, category: category || undefined, q: q || undefined, days, limit: 2000 })
            .then(setData).catch(() => setData({ items: [], severity: {}, category: {} })), 250);
        return () => window.clearTimeout(t);
    }, [customer, severity, category, days, q]);
    const columns: GridColDef<AcrAlert>[] = [
        { field: 'updated_at', headerName: 'עודכן', width: 140, type: 'dateTime', valueGetter: (_v, r) => (r.updated_at ? new Date(r.updated_at) : null), renderCell: p => dt(p.row.updated_at) },
        { field: 'severity', headerName: 'חומרה', width: 90, renderCell: p => <SeverityChip severity={p.row.severity} /> },
        ...(customer ? [] : [{ field: 'customer', headerName: 'לקוח', width: 160 } as GridColDef<AcrAlert>]),
        { field: 'category', headerName: 'קטגוריה', width: 140 },
        { field: 'title', headerName: 'התראה', flex: 1, minWidth: 220, renderCell: p => (
            <Box sx={{ lineHeight: 1.2, py: 0.5 }}><Typography variant="body2" fontWeight={600} noWrap>{p.row.title}</Typography>
                <Typography variant="caption" color="text.secondary" noWrap>{[p.row.resource_name, p.row.plan, p.row.description].filter(Boolean).join(' · ')}</Typography></Box>) },
    ];
    const fields = (sel?.raw?.details as Record<string, unknown> | undefined)?.fields as Record<string, unknown> | undefined;
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                <ToggleButtonGroup size="small" exclusive value={severity} onChange={(_, v) => v !== null && setSeverity(v)}>
                    {[['critical,error,warning', 'דורש תשומת לב'], ['critical,error', 'קריטי/שגיאה'], ['warning', 'אזהרה'], ['information', 'מידע'], ['', 'הכול']]
                        .map(([v, l]) => <ToggleButton key={v} value={v}>{l}</ToggleButton>)}
                </ToggleButtonGroup>
                <TextField select size="small" value={category} onChange={e => setCategory(e.target.value)} sx={{ width: 220 }} label="קטגוריה">
                    <MenuItem value="">כל הקטגוריות</MenuItem>
                    {Object.entries(data?.category || {}).sort((a, b) => b[1] - a[1]).map(([c, n]) => <MenuItem key={c} value={c}>{c} ({n})</MenuItem>)}
                </TextField>
                <TextField select size="small" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 120 }}>
                    {[1, 3, 7, 30, 90].map(d => <MenuItem key={d} value={d}>{d === 1 ? '24 שעות' : `${d} ימים`}</MenuItem>)}
                </TextField>
                <TextField size="small" placeholder="חיפוש בהתראות…" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 220, flex: 1 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
            </Box>
            <Box sx={{ display: 'flex', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                {Object.entries(data?.severity || {}).map(([s, n]) => <Chip key={s} size="small" color={SEVERITY[s]?.color || 'default'} variant="outlined" label={`${SEVERITY[s]?.label || s}: ${n}`} />)}
            </Box>
            <Box sx={{ height }}>
                <DataGrid rows={data?.items || []} columns={columns} loading={!data} density="compact" rowHeight={46} localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    onRowClick={p => api.acrAlert(String(p.id)).then(setSel)} disableRowSelectionOnClick sx={gridSx} />
            </Box>
            <Dialog open={!!sel} onClose={() => setSel(null)} maxWidth="md" fullWidth>
                <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <SeverityChip severity={sel?.severity} /><Box sx={{ flex: 1 }}>{sel?.title}</Box>
                    <IconButton onClick={() => setSel(null)} aria-label="סגירה"><CloseIcon /></IconButton>
                </DialogTitle>
                <DialogContent dividers>
                    {sel && (
                        <Box>
                            <Typography variant="body2" sx={{ mb: 1 }}>{sel.customer}{sel.unit ? ` · ${sel.unit}` : ''} · {sel.category} · נוצר {dt(sel.created_at)} · עודכן {dt(sel.updated_at)}</Typography>
                            {sel.description && <Alert severity="info" sx={{ mb: 1 }}>{sel.description}</Alert>}
                            {[['מכשיר', sel.resource_name], ['תוכנית', sel.plan], ['סוג', sel.type]].filter(([, v]) => v).map(([k, v]) => (
                                <Typography key={k} variant="body2"><b>{k}:</b> {v}</Typography>))}
                            {fields && (
                                <Box sx={{ mt: 1 }}>
                                    {Object.entries(fields).filter(([k]) => !FIELDS_SKIP.has(k)).map(([k, v]) => (
                                        <Typography key={k} variant="body2"><b>{k}:</b> <bdi>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</bdi></Typography>))}
                                </Box>
                            )}
                            <details style={{ marginTop: 12 }}><summary>נתונים גולמיים</summary>
                                <Box component="pre" dir="ltr" sx={{ fontSize: 11.5, bgcolor: '#f5f5f5', p: 1, borderRadius: 1, overflow: 'auto', maxHeight: 300 }}>{JSON.stringify(sel.raw, null, 2)}</Box>
                            </details>
                        </Box>
                    )}
                </DialogContent>
            </Dialog>
        </Box>
    );
};
