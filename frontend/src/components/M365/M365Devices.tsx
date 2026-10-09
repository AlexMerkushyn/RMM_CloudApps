/** Intune managed devices (DeviceManagementManagedDevices.Read.All): compliance, encryption, last sync, owner. */
import React, { useEffect, useMemo, useState } from 'react';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { Alert, Box, Chip, ToggleButton, ToggleButtonGroup } from '@mui/material';
import { api } from '../../api/client';
import type { M365Device } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { Kpi } from './m365Common';
import { ago, dt } from './m365Util';

const COMPLIANCE: Record<string, { label: string; color: 'success' | 'error' | 'warning' | 'default' }> = {
    compliant: { label: 'תואם', color: 'success' }, noncompliant: { label: 'לא תואם', color: 'error' }, inGracePeriod: { label: 'בתקופת חסד', color: 'warning' },
    conflict: { label: 'התנגשות', color: 'warning' }, error: { label: 'שגיאה', color: 'error' }, unknown: { label: 'לא ידוע', color: 'default' },
    configManager: { label: 'Config Manager', color: 'default' },
};

export const M365Devices: React.FC<{ tenant?: number }> = ({ tenant }) => {
    const [rows, setRows] = useState<M365Device[] | null>(null);
    const [error, setError] = useState('');
    const [filter, setFilter] = useState('all');
    useEffect(() => { api.m365Devices(tenant).then(setRows).catch(e => setError(apiErrorText(e, 'שגיאה'))); }, [tenant]);
    const [old] = useState(() => Date.now() - 30 * 86400000);
    const shown = useMemo(() => (rows || []).filter(d => filter === 'all' || (filter === 'nc' && d.compliance === 'noncompliant')
        || (filter === 'unenc' && d.encrypted === false) || (filter === 'stale' && d.last_sync && new Date(d.last_sync).getTime() < old)), [rows, filter, old]);
    const columns: GridColDef<M365Device>[] = useMemo(() => [
        { field: 'name', headerName: 'מכשיר', flex: 1, minWidth: 150 },
        ...(tenant ? [] : [{ field: 'company', headerName: 'חברה', flex: 1, minWidth: 140 } as GridColDef<M365Device>]),
        { field: 'owner', headerName: 'משתמש', flex: 1.2, minWidth: 180 },
        { field: 'os', headerName: 'מערכת', width: 150, valueGetter: (_v, r) => `${r.os || ''} ${r.os_version || ''}` },
        { field: 'compliance', headerName: 'תאימות', width: 120, renderCell: p => { const c = COMPLIANCE[p.row.compliance || 'unknown'] || COMPLIANCE.unknown; return <Chip size="small" label={c.label} color={c.color} variant="outlined" />; } },
        { field: 'encrypted', headerName: 'הצפנה', width: 90, valueGetter: (_v, r) => (r.encrypted == null ? '—' : r.encrypted ? 'כן' : 'לא') },
        { field: 'owner_type', headerName: 'בעלות', width: 90, valueGetter: (_v, r) => (r.owner_type === 'company' ? 'חברה' : r.owner_type === 'personal' ? 'אישי' : '—') },
        { field: 'model', headerName: 'דגם', width: 150, valueGetter: (_v, r) => `${r.manufacturer || ''} ${r.model || ''}`.trim() },
        { field: 'serial', headerName: 'מספר סידורי', width: 130 },
        { field: 'last_sync', headerName: 'סנכרון אחרון', width: 140, valueGetter: (_v, r) => (r.last_sync ? ago(r.last_sync) : '—') },
        { field: 'enrolled', headerName: 'נרשם', width: 120, valueGetter: (_v, r) => dt(r.enrolled).split(' ')[0] },
    ], [tenant]);
    if (error) return <Alert severity="error">{error}</Alert>;
    const all = rows || [];
    return (
        <Box data-testid="m365-devices">
            <Box sx={{ display: 'grid', gap: 1.5, mb: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                <Kpi label="מכשירים" value={all.length} onClick={() => setFilter('all')} />
                <Kpi label="לא תואמים" value={all.filter(d => d.compliance === 'noncompliant').length} tone={all.some(d => d.compliance === 'noncompliant') ? 'error.main' : undefined} onClick={() => setFilter('nc')} />
                <Kpi label="בלי הצפנה" value={all.filter(d => d.encrypted === false).length} onClick={() => setFilter('unenc')} />
                <Kpi label="לא סונכרנו 30 יום" value={all.filter(d => d.last_sync && new Date(d.last_sync).getTime() < old).length} onClick={() => setFilter('stale')} />
            </Box>
            <ToggleButtonGroup size="small" exclusive value={filter} onChange={(_, v) => v && setFilter(v)} sx={{ mb: 1 }}>
                <ToggleButton value="all">הכול</ToggleButton><ToggleButton value="nc">לא תואמים</ToggleButton><ToggleButton value="unenc">בלי הצפנה</ToggleButton><ToggleButton value="stale">לא מסונכרנים</ToggleButton>
            </ToggleButtonGroup>
            <Box sx={{ height: 'calc(100vh - 480px)', minHeight: 360 }}>
                <DataGrid rows={shown} columns={columns} loading={!rows} density="compact" disableRowSelectionOnClick localeText={heIL.components.MuiDataGrid.defaultProps.localeText} />
            </Box>
        </Box>
    );
};
