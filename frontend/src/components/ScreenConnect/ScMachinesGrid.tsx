/**
 * A grid of computers from ScreenConnect (all of them on the module page, a company's on «תיק לקוח»): every computer —
 * connected or not — with quick filters, search, columns to choose, CSV export, and the drawer with everything on a click.
 */
import React, { useMemo, useState } from 'react';
import { Box, Chip, InputAdornment, TextField } from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { DataGrid } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import type { ScMachine } from '../../types/screenconnect';
import { HIDDEN, isOldAgent, machineColumns, matches } from './scUtil';
import { ScMachineDrawer } from './ScMachineDrawer';

type Filter = 'all' | 'online' | 'offline' | 'never' | 'servers' | 'unlinked' | 'old';

export const ScMachinesGrid: React.FC<{ rows: ScMachine[]; showCompany: boolean; newest?: string | null; height?: string; onChanged?: () => void }> = (
    { rows, showCompany, newest, height = 'calc(100vh - 420px)', onChanged }) => {
    const [q, setQ] = useState('');
    const [filter, setFilter] = useState<Filter>('all');
    const [open, setOpen] = useState<string | null>(null);
    const counts = useMemo(() => ({
        all: rows.length, online: rows.filter(r => r.status === 'online').length, offline: rows.filter(r => r.status === 'offline').length,
        never: rows.filter(r => r.status === 'never').length, servers: rows.filter(r => r.is_server).length,
        unlinked: rows.filter(r => !r.company_id).length, old: rows.filter(r => isOldAgent(r, newest)).length,
    }), [rows, newest]);
    const shown = useMemo(() => rows.filter(r => matches(r, q) && (
        filter === 'all' || (filter === 'servers' ? r.is_server : filter === 'unlinked' ? !r.company_id : filter === 'old' ? isOldAgent(r, newest) : r.status === filter))),
    [rows, q, filter, newest]);
    const chips: { key: Filter; label: string; show?: boolean }[] = [
        { key: 'all', label: 'הכול' }, { key: 'online', label: 'מחוברים' }, { key: 'offline', label: 'לא מחוברים' },
        { key: 'never', label: 'לא התחברו מעולם' }, { key: 'servers', label: 'שרתים' },
        { key: 'unlinked', label: 'בלי חברה', show: showCompany }, { key: 'old', label: 'סוכן ישן', show: !!newest },
    ];
    const columns = useMemo(() => machineColumns({ company: showCompany, newest }), [showCompany, newest]);
    return (
        <Box data-testid="sc-grid">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <TextField size="small" placeholder="חיפוש: מחשב, משתמש, IP, מספר סידורי…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 320 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'sc-search' }} />
                {chips.filter(c => c.show !== false).map(c => (
                    <Chip key={c.key} label={`${c.label} (${counts[c.key]})`} color={filter === c.key ? 'primary' : 'default'} variant={filter === c.key ? 'filled' : 'outlined'}
                        onClick={() => setFilter(c.key)} data-testid={`sc-filter-${c.key}`} />
                ))}
            </Box>
            <Box sx={{ height, minHeight: 360 }}>
                <DataGrid rows={shown} columns={columns} getRowId={r => r.session_id} density="compact" disableRowSelectionOnClick showToolbar
                    localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    initialState={{ columns: { columnVisibilityModel: HIDDEN }, sorting: { sortModel: [{ field: 'machine_name', sort: 'asc' }] },
                        pagination: { paginationModel: { pageSize: 100 } } }}
                    pageSizeOptions={[50, 100, 250, 500]}
                    onRowClick={p => setOpen(String(p.id))} sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Box>
            <ScMachineDrawer id={open} onClose={() => setOpen(null)} onChanged={onChanged} />
        </Box>
    );
};
