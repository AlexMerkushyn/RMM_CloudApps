/**
 * Computers from ScreenConnect — every computer, connected or not (module page: all of them; «תיק לקוח»: the company's).
 * One line above the table (owner 2026-10-18): search + quick filters on the right, «עמודות» and the CSV export on the left
 * (no second search of the grid). With `bySite` the computers are in folding sections by Site (CustomProperty2) and Tag
 * (CustomProperty8) — «ללא אתר» always first; a computer with both is in both sections and is marked «גם ב-…» (owner
 * 2026-10-18). A click opens the drawer.
 */
import React, { useMemo, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Box, Button, Checkbox, Chip, Divider, InputAdornment, ListItemText, Menu, MenuItem, TextField, Tooltip, Typography,
} from '@mui/material';
import { Download as ExportIcon, ExpandMore, Search as SearchIcon, ViewColumn as ColumnsIcon } from '@mui/icons-material';
import { DataGrid, type GridColDef, type GridColumnVisibilityModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import type { ScMachine } from '../../types/screenconnect';
import { HIDDEN, csvCell, isOldAgent, machineColumns, matches, siteOf, tagOf } from './scUtil';
import { ScMachineDrawer } from './ScMachineDrawer';

type Filter = 'all' | 'online' | 'offline' | 'never' | 'servers' | 'unlinked' | 'old';
interface Section { key: string; label: string; source: 'none' | 'site' | 'tag'; rows: ScMachine[] }

const loadCols = (key: string): GridColumnVisibilityModel => {
    try { const v = localStorage.getItem(key); if (v) return { ...HIDDEN, ...JSON.parse(v) }; } catch { /* private mode etc. */ }
    return { ...HIDDEN };
};
const saveCols = (key: string, v: GridColumnVisibilityModel) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* ignore */ } };

export const ScMachinesGrid: React.FC<{
    rows: ScMachine[]; showCompany: boolean; newest?: string | null; height?: string; onChanged?: () => void; bySite?: boolean; exportName?: string;
    /** a computer whose details open at once (`?machine=` — «פתיחה בדף «מחשבים»», owner 2026-11-28) */
    openId?: string | null;
}> = ({ rows, showCompany, newest, height = 'calc(100vh - 400px)', onChanged, bySite, exportName = 'computers', openId }) => {
    const [q, setQ] = useState('');
    const [filter, setFilter] = useState<Filter>('all');
    const [open, setOpen] = useState<string | null>(openId || null);
    const [seenOpenId, setSeenOpenId] = useState(openId);
    if (openId !== seenOpenId) {                                // a new `?machine=` while the tab is open
        setSeenOpenId(openId);
        if (openId) setOpen(openId);
    }
    const colsKey = `sc.columns.v2.${showCompany ? 'all' : 'company'}`;
    const [vis, setVis] = useState<GridColumnVisibilityModel>(() => loadCols(colsKey));
    const [colsEl, setColsEl] = useState<HTMLElement | null>(null);
    const [expanded, setExpanded] = useState<Set<string>>(new Set());
    const setVisible = (v: GridColumnVisibilityModel) => { setVis(v); saveCols(colsKey, v); };
    const counts = useMemo(() => ({
        all: rows.length, online: rows.filter(r => r.status === 'online').length, offline: rows.filter(r => r.status === 'offline').length,
        never: rows.filter(r => r.status === 'never').length, servers: rows.filter(r => r.is_server).length,
        unlinked: rows.filter(r => !r.company_id).length, old: rows.filter(r => isOldAgent(r, newest)).length,
    }), [rows, newest]);
    const shown = useMemo(() => rows.filter(r => matches(r, q) && (
        filter === 'all' || (filter === 'servers' ? r.is_server : filter === 'unlinked' ? !r.company_id : filter === 'old' ? isOldAgent(r, newest) : r.status === filter))),
    [rows, q, filter, newest]);
    const columns = useMemo(() => machineColumns({ company: showCompany, newest }), [showCompany, newest]);
    const grouped = !!bySite && rows.some(r => siteOf(r) || tagOf(r));
    const sections = useMemo<Section[]>(() => {
        if (!grouped) return [];
        const map = new Map<string, Section>();
        const add = (key: string, label: string, source: Section['source'], m: ScMachine) => {
            const s = map.get(key) || { key, label, source, rows: [] };
            s.rows.push(m);
            map.set(key, s);
        };
        for (const m of shown) {
            const site = siteOf(m), tag = tagOf(m);
            if (!site && !tag) add('none', 'ללא אתר', 'none', m);
            if (site) add(`site:${site.toLowerCase()}`, site, 'site', m);
            if (tag) add(`tag:${tag.toLowerCase()}`, tag, 'tag', m);
        }
        return [...map.values()].sort((a, b) => (a.source === 'none' ? -1 : b.source === 'none' ? 1 : a.label.localeCompare(b.label, 'he')));
    }, [grouped, shown]);
    const filtering = !!q.trim() || filter !== 'all';
    const toggle = (key: string) => setExpanded(prev => { const n = new Set(prev); if (n.has(key)) n.delete(key); else n.add(key); return n; });

    const exportCsv = () => {
        const cols = columns.filter(c => vis[c.field] !== false);
        const esc = (s: string) => (/[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
        const head = [...(grouped ? ['אתר / Tag'] : []), ...cols.map(c => c.headerName || c.field)];
        const lines = grouped
            ? sections.flatMap(s => s.rows.map(r => [s.label, ...cols.map(c => csvCell(c, r))]))
            : shown.map(r => cols.map(c => csvCell(c, r)));
        const csv = '﻿' + [head, ...lines].map(l => l.map(esc).join(',')).join('\r\n');
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
        a.download = `${exportName}-${new Date().toISOString().slice(0, 10)}.csv`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };

    const chips: { key: Filter; label: string; show?: boolean }[] = [
        { key: 'all', label: 'הכול' }, { key: 'online', label: 'מחוברים' }, { key: 'offline', label: 'לא מחוברים' },
        { key: 'never', label: 'לא התחברו מעולם' }, { key: 'servers', label: 'שרתים' },
        { key: 'unlinked', label: 'בלי חברה', show: showCompany }, { key: 'old', label: 'סוכן ישן', show: !!newest },
    ];
    /** in a Site section, a computer that also has a Tag (and the other way round) is marked — it is in both sections */
    const sectionColumns = (s?: Section): GridColDef<ScMachine>[] => (!s || s.source === 'none' ? columns : columns.map(c => (c.field !== 'name' ? c : {
        ...c, renderCell: p => {
            const other = s.source === 'site' ? tagOf(p.row) : siteOf(p.row);
            return <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}>
                <span dir="auto" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{p.row.name || '—'}</span>
                {other && <Tooltip title={`המחשב מופיע גם בקבוצה «${other}» (${s.source === 'site' ? 'Tag' : 'Site'})`}>
                    <Chip size="small" color="warning" variant="outlined" sx={{ height: 20, flexShrink: 0 }} data-testid="sc-both"
                        label={<bdi dir="auto">{`גם ב-${s.source === 'site' ? 'Tag' : 'Site'}: ${other}`}</bdi>} /></Tooltip>}
            </Box>;
        },
    })));
    const grid = (list: ScMachine[], auto: boolean, section?: Section) => (
        <DataGrid rows={list} columns={sectionColumns(section)} getRowId={r => r.session_id} density="compact" disableRowSelectionOnClick
            localeText={heIL.components.MuiDataGrid.defaultProps.localeText} columnVisibilityModel={vis} onColumnVisibilityModelChange={setVisible}
            initialState={{ sorting: { sortModel: [{ field: 'name', sort: 'asc' }] }, pagination: { paginationModel: { pageSize: auto ? 50 : 100 } } }}
            // the free (MIT) DataGrid allows at most 100 rows a page — 250 / 500 threw and the choice did nothing (owner 2026-10-21)
            pageSizeOptions={[25, 50, 100]} autoHeight={auto} hideFooter={auto && list.length <= 50}
            onRowClick={p => setOpen(String(p.id))} sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' }, ...(auto ? { border: 0 } : {}) }} />
    );
    return (
        <Box data-testid="sc-grid">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <TextField size="small" placeholder="חיפוש: מחשב, משתמש, IP, מספר סידורי…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 300 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'sc-search' }} />
                {chips.filter(c => c.show !== false).map(c => (
                    <Chip key={c.key} size="small" label={`${c.label} (${counts[c.key]})`} color={filter === c.key ? 'primary' : 'default'}
                        variant={filter === c.key ? 'filled' : 'outlined'} onClick={() => setFilter(c.key)} data-testid={`sc-filter-${c.key}`} />
                ))}
                <Box sx={{ flex: 1 }} />
                <Button size="small" startIcon={<ColumnsIcon />} onClick={e => setColsEl(e.currentTarget)} data-testid="sc-columns">עמודות</Button>
                <Button size="small" startIcon={<ExportIcon />} onClick={exportCsv} disabled={!shown.length} data-testid="sc-export">ייצוא</Button>
                <Menu anchorEl={colsEl} open={!!colsEl} onClose={() => setColsEl(null)} slotProps={{ paper: { sx: { maxHeight: 440 } } }}>
                    {columns.map(c => (
                        <MenuItem key={c.field} dense onClick={() => setVisible({ ...vis, [c.field]: vis[c.field] === false })}>
                            <Checkbox size="small" checked={vis[c.field] !== false} sx={{ py: 0 }} /><ListItemText primary={c.headerName} />
                        </MenuItem>
                    ))}
                    <Divider />
                    <MenuItem dense onClick={() => setVisible({ ...HIDDEN })}>ברירת מחדל</MenuItem>
                </Menu>
            </Box>
            {!grouped && <Box sx={{ height, minHeight: 360 }}>{grid(shown, false)}</Box>}
            {grouped && <Box data-testid="sc-sections">
                {!sections.length && <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>אין מחשבים שמתאימים לחיפוש.</Typography>}
                {sections.map(s => {
                    const isOpen = filtering || expanded.has(s.key);
                    const online = s.rows.filter(r => r.status === 'online').length;
                    const both = s.source === 'none' ? 0 : s.rows.filter(r => siteOf(r) && tagOf(r)).length;
                    return (
                        <Accordion key={s.key} expanded={isOpen} onChange={() => toggle(s.key)} disableGutters TransitionProps={{ unmountOnExit: true }}
                            sx={{ border: 1, borderColor: 'divider', borderRadius: 2, mb: 1, '&:before': { display: 'none' }, overflow: 'hidden' }} data-testid="sc-section">
                            <AccordionSummary expandIcon={<ExpandMore />} sx={{ minHeight: 44, '& .MuiAccordionSummary-content': { my: 0.75, alignItems: 'center', gap: 1 } }}>
                                <Typography fontWeight={700} dir="auto">{s.label}</Typography>
                                {s.source !== 'none' && <Chip size="small" variant="outlined" sx={{ height: 20 }} label={s.source === 'site' ? 'Site' : 'Tag'} />}
                                <Typography variant="body2" color="text.secondary">{s.rows.length} מחשבים · {online} מחוברים</Typography>
                                {both > 0 && <Chip size="small" color="warning" variant="outlined" sx={{ height: 20 }} label={`${both} גם ב-${s.source === 'site' ? 'Tag' : 'Site'}`} />}
                            </AccordionSummary>
                            <AccordionDetails sx={{ p: 0 }}>{grid(s.rows, true, s)}</AccordionDetails>
                        </Accordion>
                    );
                })}
            </Box>}
            <ScMachineDrawer id={open} onClose={() => setOpen(null)} onChanged={onChanged} />
        </Box>
    );
};
