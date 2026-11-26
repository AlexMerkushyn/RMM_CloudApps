/**
 * The «מחשבים» step of the import (owner 2026-11-26): a ScreenConnect computer for every new employee — only the company's
 * computers, free ones unless «הצגת כל מחשבי החברה»; type to search — and its Acronis machine. A computer someone already has
 * is shared or moved (the question every time). Nothing is saved before «ייבוא».
 */
import React from 'react';
import {
    Alert, Box, Button, Checkbox, CircularProgress, FormControlLabel, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography,
} from '@mui/material';
import { AutoFixHigh as SuggestIcon } from '@mui/icons-material';
import type { EmpDevices, EmpImportRow, EmpScMachine } from '../../api/client';
import { AcronisPicker, MachinePicker, TakenDialog } from './DevicePicker';
import { machineLabel, offered, suggestMachine } from './importSources';

export interface RowDevice { session_id: string; mode: 'share' | 'move' }

interface Props {
    data: EmpDevices | null;
    error: string;
    rows: EmpImportRow[];                       // the new rows of the dry run
    names: Record<string, string>;              // employee id → name
    devices: Record<string, RowDevice>;
    pairs: Record<string, string | null>;
    onDevices: (d: Record<string, RowDevice>) => void;
    onPairs: (p: Record<string, string | null>) => void;
}

export const ImportDevicesStep: React.FC<Props> = ({ data, error, rows, names, devices, pairs, onDevices, onPairs }) => {
    const [showAll, setShowAll] = React.useState(false);
    const [asking, setAsking] = React.useState<{ row: string; m: EmpScMachine; owners: string[]; target: string } | null>(null);
    if (error) return <Alert severity="warning">{error}</Alert>;
    if (!data) return <Box sx={{ py: 4, textAlign: 'center' }}><CircularProgress /></Box>;
    if (!data.machines.length) return <Alert severity="info">לחברה אין מחשבים ב-ScreenConnect (או שקבוצת ScreenConnect עוד לא קושרה לחברה). אפשר להמשיך לייבוא.</Alert>;

    const byRow = (sid: string) => Object.entries(devices).filter(([, d]) => d.session_id === sid).map(([row]) => row);
    const rowName = (row: string) => rows.find(r => String(r.row) === row)?.name || `שורה ${row}`;
    const owners = (m: EmpScMachine, exceptRow?: string) => [
        ...m.employees.map(id => names[id] || 'עובד'),
        ...byRow(m.session_id).filter(r => r !== exceptRow).map(r => `${rowName(r)} (בייבוא)`),
    ];
    const taken = new Set(Object.values(devices).map(d => d.session_id));
    const set = (row: string, d: RowDevice | null) => {
        const n = { ...devices };
        if (d) n[row] = d; else delete n[row];
        onDevices(n);
    };
    const pick = (row: string, m: EmpScMachine | null) => {
        if (!m) return set(row, null);
        const who = owners(m, row);
        if (who.length) return setAsking({ row, m, owners: who, target: rowName(row) });
        set(row, { session_id: m.session_id, mode: 'share' });
    };
    const choose = (mode: 'share' | 'move' | null) => {
        if (asking && mode) {
            const n = { ...devices, [asking.row]: { session_id: asking.m.session_id, mode } };
            if (mode === 'move') byRow(asking.m.session_id).filter(r => r !== asking.row).forEach(r => delete n[r]);    // another row of this import loses it
            onDevices(n);
        }
        setAsking(null);
    };
    const suggestAll = () => {
        const n = { ...devices };
        const used = new Set(taken);
        for (const r of rows) {
            if (n[String(r.row)]) continue;
            const sid = suggestMachine(r.who, data.machines, used);
            if (sid) { n[String(r.row)] = { session_id: sid, mode: 'share' }; used.add(sid); }
        }
        onDevices(n);
    };
    const machine = (sid?: string) => data.machines.find(m => m.session_id === sid) || null;

    return (
        <>
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                <Typography variant="body2">שייכו לכל עובד חדש את המחשב שלו (לא חובה). {Object.keys(devices).length} מתוך {rows.length} שויכו.</Typography>
                <Box sx={{ flex: 1 }} />
                <Button size="small" variant="outlined" startIcon={<SuggestIcon />} onClick={suggestAll} data-testid="import-devices-suggest">
                    הצעה לפי המשתמש המחובר
                </Button>
                <FormControlLabel control={<Checkbox size="small" checked={showAll} onChange={e => setShowAll(e.target.checked)} data-testid="import-devices-all" />}
                    label={<Typography variant="body2">הצגת כל מחשבי החברה (גם משויכים)</Typography>} />
            </Box>
            <TableContainer sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: '50vh' }}>
                <Table size="small" stickyHeader>
                    <TableHead>
                        <TableRow>
                            <TableCell sx={{ width: 60 }}>שורה</TableCell>
                            <TableCell>עובד</TableCell>
                            <TableCell sx={{ width: '36%' }}>מחשב (ScreenConnect)</TableCell>
                            {data.rights.acronis && <TableCell sx={{ width: '30%' }}>Acronis</TableCell>}
                        </TableRow>
                    </TableHead>
                    <TableBody>
                        {rows.map(r => {
                            const row = String(r.row);
                            const d = devices[row];
                            const m = machine(d?.session_id);
                            const opts = offered(data.machines, showAll, new Set([...taken].filter(s => s !== d?.session_id)));
                            const pair = m ? (m.session_id in pairs ? pairs[m.session_id] : m.acronis?.resource_id ?? null) : null;
                            return (
                                <TableRow key={row} data-testid="import-device-row">
                                    <TableCell>{r.row}</TableCell>
                                    <TableCell>
                                        <Typography variant="body2" fontWeight={600}>{r.name}</Typography>
                                        {r.who?.username && <Typography variant="caption" color="text.secondary"><bdi>{r.who.username}</bdi></Typography>}
                                    </TableCell>
                                    <TableCell>
                                        <MachinePicker options={opts} value={m} onChange={x => pick(row, x)} owners={x => owners(x, row)} label="מחשב" testId={`import-device-${row}`} />
                                        {d && m && (m.employees.length > 0 || byRow(m.session_id).length > 1) && (
                                            <Typography variant="caption" color="text.secondary">{d.mode === 'move' ? 'יועבר לעובד החדש' : 'מחשב משותף'}</Typography>
                                        )}
                                    </TableCell>
                                    {data.rights.acronis && (
                                        <TableCell>
                                            {m ? <AcronisPicker acronis={data.acronis} sessionId={m.session_id} value={pair} guess={m.acronis_guess}
                                                showAll={showAll} onChange={v => onPairs({ ...pairs, [m.session_id]: v })} testId={`import-acronis-${row}`} />
                                                : <Typography variant="caption" color="text.disabled">בחרו קודם מחשב</Typography>}
                                        </TableCell>
                                    )}
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </TableContainer>
            <TakenDialog open={!!asking} computer={asking ? machineLabel(asking.m) : ''} owners={asking?.owners || []} target={asking?.target || ''} onChoose={choose} />
        </>
    );
};
