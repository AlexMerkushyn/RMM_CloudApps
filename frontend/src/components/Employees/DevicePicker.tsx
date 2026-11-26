/**
 * Choosing computers (owner 2026-11-26): a ScreenConnect computer of the company (type to search; free computers only unless
 * «show all»), the Acronis machine of a computer, and the question when a computer already belongs to someone — a shared
 * computer or moved to the new employee. Used by the import («מחשבים» step) and by «מחשבים» of an employee.
 */
import React from 'react';
import {
    Autocomplete, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField, Typography,
} from '@mui/material';
import { Backup as AcronisIcon, DesktopWindows as ScIcon } from '@mui/icons-material';
import type { EmpAcronisMachine, EmpScMachine } from '../../api/client';
import { machineLabel } from './importSources';

const STATUS: Record<string, [string, string]> = { online: ['מחובר', '#16a34a'], offline: ['לא מחובר', '#94a3b8'], never: ['לא התחבר', '#cbd5e1'] };

export const ScStatusDot: React.FC<{ status: string }> = ({ status }) => {
    const [label, color] = STATUS[status] || [status, '#cbd5e1'];
    return <Box component="span" title={label} sx={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', bgcolor: color, flexShrink: 0 }} />;
};

interface MachineProps {
    options: EmpScMachine[];
    value: EmpScMachine | null;
    onChange: (m: EmpScMachine | null) => void;
    /** who has a computer now: employees (by id) and rows of this import */
    owners: (m: EmpScMachine) => string[];
    label?: string;
    testId?: string;
}

export const MachinePicker: React.FC<MachineProps> = ({ options, value, onChange, owners, label = 'מחשב (ScreenConnect)', testId }) => (
    <Autocomplete size="small" options={value && !options.includes(value) ? [value, ...options] : options} value={value}
        onChange={(_, v) => onChange(v)} isOptionEqualToValue={(a, b) => a.session_id === b.session_id}
        getOptionLabel={m => machineLabel(m)} noOptionsText="אין מחשבים פנויים — סמנו «הצגת כל מחשבי החברה»"
        filterOptions={(opts, { inputValue }) => {
            const q = inputValue.trim().toLowerCase();
            return q ? opts.filter(m => [m.machine_name, m.name, m.user_name, m.serial, m.model].some(x => (x || '').toLowerCase().includes(q))) : opts;
        }}
        renderOption={(props, m) => {
            const who = owners(m);
            return (
                <li {...props} key={m.session_id}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', width: '100%' }}>
                        <ScStatusDot status={m.status} />
                        <Box sx={{ minWidth: 0, flex: 1 }}>
                            <Typography variant="body2" fontWeight={600} noWrap><bdi>{machineLabel(m)}</bdi>{m.is_server && ' · שרת'}</Typography>
                            <Typography variant="caption" color="text.secondary" noWrap component="div">
                                {[m.user_name && `משתמש: ${m.user_name}`, m.name && m.name !== m.machine_name && m.name, m.model].filter(Boolean).join(' · ') || '—'}
                            </Typography>
                            {who.length > 0 && <Typography variant="caption" color="warning.main" component="div">משויך ל: {who.join(', ')}</Typography>}
                        </Box>
                    </Box>
                </li>
            );
        }}
        renderInput={p => <TextField {...p} label={label} placeholder="התחילו להקליד שם מחשב או משתמש" inputProps={{ ...p.inputProps, 'data-testid': testId }}
            InputProps={{ ...p.InputProps, startAdornment: <><ScIcon fontSize="small" sx={{ color: 'text.disabled', mx: 0.5 }} />{p.InputProps.startAdornment}</> }} />}
    />
);

interface AcronisProps {
    acronis: EmpAcronisMachine[];
    sessionId: string;
    value: string | null;
    guess?: string | null;
    showAll: boolean;
    onChange: (resourceId: string | null) => void;
    testId?: string;
}

/** The Acronis machine of a ScreenConnect computer: free machines (or all with «show all»); a guess is marked «מוצע». */
export const AcronisPicker: React.FC<AcronisProps> = ({ acronis, sessionId, value, guess, showAll, onChange, testId }) => {
    const options = acronis.filter(a => showAll || !a.sc_session_id || a.sc_session_id === sessionId || a.resource_id === value)
        .sort((a, b) => Number(b.resource_id === guess) - Number(a.resource_id === guess));
    const current = acronis.find(a => a.resource_id === value) || null;
    return (
        <Autocomplete size="small" options={options} value={current} onChange={(_, v) => onChange(v?.resource_id ?? null)}
            isOptionEqualToValue={(a, b) => a.resource_id === b.resource_id} getOptionLabel={a => a.name || a.resource_id}
            noOptionsText="אין מחשבי Acronis פנויים"
            renderOption={(props, a) => (
                <li {...props} key={a.resource_id}>
                    <Box sx={{ minWidth: 0 }}>
                        <Typography variant="body2" fontWeight={600} noWrap><bdi>{a.name}</bdi>{a.resource_id === guess && ' · מוצע'}</Typography>
                        <Typography variant="caption" color="text.secondary" component="div" noWrap>
                            {[a.os_name, a.last_backup && `גיבוי אחרון: ${new Date(a.last_backup).toLocaleDateString('he-IL')}`,
                                a.sc_session_id && a.sc_session_id !== sessionId && 'מקושר למחשב אחר'].filter(Boolean).join(' · ') || '—'}
                        </Typography>
                    </Box>
                </li>
            )}
            renderInput={p => <TextField {...p} label="מחשב ב-Acronis" inputProps={{ ...p.inputProps, 'data-testid': testId }}
                helperText={!value && guess ? `מוצע: ${acronis.find(a => a.resource_id === guess)?.name || ''} — לחצו לבחירה` : undefined}
                FormHelperTextProps={{ sx: { cursor: 'pointer', color: 'primary.main' }, onClick: () => guess && onChange(guess) } as never}
                InputProps={{ ...p.InputProps, startAdornment: <><AcronisIcon fontSize="small" sx={{ color: 'text.disabled', mx: 0.5 }} />{p.InputProps.startAdornment}</> }} />}
        />
    );
};

interface TakenProps {
    open: boolean;
    computer: string;
    owners: string[];
    target: string;
    onChoose: (mode: 'share' | 'move' | null) => void;
}

/** The computer belongs to someone: shared by all of them, or moved to the new one (owner 2026-11-26: ask every time). */
export const TakenDialog: React.FC<TakenProps> = ({ open, computer, owners, target, onChoose }) => (
    <Dialog open={open} onClose={() => onChoose(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>המחשב כבר משויך</DialogTitle>
        <DialogContent>
            <Typography variant="body2">
                המחשב <b><bdi>{computer}</bdi></b> משויך כבר ל<b>{owners.join(', ')}</b>. מה לעשות כשמשייכים אותו ל<b>{target}</b>?
            </Typography>
        </DialogContent>
        <DialogActions sx={{ p: 2, flexWrap: 'wrap', gap: 1 }}>
            <Button onClick={() => onChoose(null)}>ביטול</Button>
            <Box sx={{ flex: 1 }} />
            <Button variant="outlined" onClick={() => onChoose('share')} data-testid="device-share">מחשב משותף</Button>
            <Button variant="contained" onClick={() => onChoose('move')} data-testid="device-move">להעביר ל{target}</Button>
        </DialogActions>
    </Dialog>
);
