/**
 * «מחשבים» of an employee (owner 2026-11-26): the cell of the employees table (a ScreenConnect icon per computer — green when
 * connected — and an Acronis icon when the computer has its Acronis machine) and the dialog: the employee's computers, adding
 * one (the company's computers, free ones unless «show all», type to search; a computer someone has → shared or moved), removing
 * (owner 2026-11-28: one click on a computer's icon → «התחברות» / «פתיחה בדף «מחשבים»», the dialog — from there or the cell),
 * one, and the Acronis machine of each computer. Only the portal's own links — nothing is written to ScreenConnect / Acronis.
 */
import React from 'react';
import {
    Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, Tooltip, Typography,
} from '@mui/material';
import { Backup as AcronisIcon, DesktopWindows as ScIcon, LinkOff as UnlinkIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type EmpDevices, type EmpScMachine, type Employee } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { AcronisPicker, MachinePicker, ScStatusDot, TakenDialog } from './DevicePicker';
import { machineLabel, offered } from './importSources';
import { SC_COLOR } from '../ScreenConnect/scUtil';

/** `onMachine`: one click on a computer's icon — «התחברות» / «פתיחה בדף «מחשבים»» (ScMachineActions, owner 2026-11-28); a click
 *  elsewhere in the cell (no computer, the Acronis icon) opens the employee's computers dialog (`onOpen`) */
export const DevicesCell: React.FC<{ machines: EmpScMachine[]; canOpen: boolean; onOpen: () => void; onMachine?: (m: EmpScMachine) => void }> = ({ machines, canOpen, onOpen, onMachine }) => {
    if (!machines.length && !canOpen) return null;
    const paired = machines.filter(m => m.acronis);
    const tip = machines.length
        ? machines.map(m => `${machineLabel(m)}${m.removed ? ' (הוסר מ-ScreenConnect)' : ''}${m.acronis ? ` · Acronis: ${m.acronis.name || '—'}` : ''}`).join('\n')
        : 'אין מחשב משויך — לחצו לשיוך';
    return (
        <Tooltip title={<span style={{ whiteSpace: 'pre-line' }}>{tip}</span>}>
            <Box role={canOpen ? 'button' : undefined} onClick={canOpen ? ev => { ev.stopPropagation(); onOpen(); } : undefined}
                data-testid="emp-devices" sx={{ display: 'flex', alignItems: 'center', gap: 0.25, height: '100%', cursor: canOpen ? 'pointer' : 'default' }}>
                {machines.length ? machines.slice(0, 3).map(m => (
                    <ScIcon key={m.session_id} fontSize="small" sx={{ color: m.removed ? '#cbd5e1' : SC_COLOR[m.status] || '#94a3b8', ...(onMachine ? { cursor: 'pointer' } : {}) }}
                        onClick={onMachine ? ev => { ev.stopPropagation(); onMachine(m); } : undefined} data-testid="emp-device-sc" />
                )) : <ScIcon fontSize="small" sx={{ color: 'action.disabled', opacity: 0.4 }} />}
                {machines.length > 3 && <Typography variant="caption">+{machines.length - 3}</Typography>}
                {paired.length > 0 && <AcronisIcon fontSize="small" sx={{ color: '#2563eb' }} data-testid="emp-device-acronis" />}
            </Box>
        </Tooltip>
    );
};

interface DialogProps {
    companyId: string;
    employee: Employee | null;
    data: EmpDevices | null;
    names: Record<string, string>;
    canEdit: boolean;
    onClose: () => void;
    onChanged: () => void;
}

export const EmployeeDevicesDialog: React.FC<DialogProps> = ({ companyId, employee, data, names, canEdit, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [showAll, setShowAll] = React.useState(false);
    const [busy, setBusy] = React.useState(false);
    const [asking, setAsking] = React.useState<{ m: EmpScMachine; owners: string[] } | null>(null);
    if (!employee || !data) return null;
    const mine = data.machines.filter(m => (data.links[employee.id] || []).includes(m.session_id));
    const options = offered(data.machines, showAll, new Set(), mine.map(m => m.session_id));
    const owners = (m: EmpScMachine) => m.employees.filter(id => id !== employee.id).map(id => names[id] || 'עובד');

    const act = async (fn: () => Promise<unknown>, ok: string) => {
        setBusy(true);
        try {
            await fn();
            enqueueSnackbar(ok, { variant: 'success' });
            onChanged();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' });
        } finally {
            setBusy(false);
        }
    };
    const add = (m: EmpScMachine | null, mode?: 'share' | 'move') => {
        if (!m) return;
        if (!mode && owners(m).length) { setAsking({ m, owners: owners(m) }); return; }
        act(() => api.linkEmployeeDevice(companyId, employee.id, m.session_id, mode), `המחשב ${machineLabel(m)} שויך`);
    };

    return (
        <Dialog open onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
            <DialogTitle sx={{ fontWeight: 700 }}>המחשבים של {employee.full_name}</DialogTitle>
            <DialogContent dividers>
                {!mine.length && <Typography color="text.secondary" sx={{ mb: 2 }}>אין מחשב משויך.</Typography>}
                {mine.map(m => (
                    <Box key={m.session_id} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1.25, mb: 1.25 }} data-testid="emp-device-item">
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <ScStatusDot status={m.status} />
                            <Box sx={{ flex: 1, minWidth: 0 }}>
                                <Typography fontWeight={600} noWrap><bdi>{machineLabel(m)}</bdi>{m.removed && <Typography component="span" variant="caption" color="error"> · הוסר מ-ScreenConnect</Typography>}</Typography>
                                <Typography variant="caption" color="text.secondary" component="div" noWrap>
                                    {[m.user_name && `משתמש מחובר: ${m.user_name}`, m.model, m.serial && `S/N ${m.serial}`].filter(Boolean).join(' · ') || '—'}
                                </Typography>
                                {owners(m).length > 0 && <Typography variant="caption" color="warning.main">מחשב משותף עם: {owners(m).join(', ')}</Typography>}
                            </Box>
                            {canEdit && <Tooltip title="הסרת השיוך"><span><IconButton size="small" disabled={busy} data-testid="emp-device-unlink"
                                onClick={() => act(() => api.unlinkEmployeeDevice(companyId, employee.id, m.session_id), 'השיוך הוסר')}><UnlinkIcon fontSize="small" /></IconButton></span></Tooltip>}
                        </Box>
                        {data.rights.acronis && (
                            <Box sx={{ mt: 1.25 }}>
                                {canEdit
                                    ? <AcronisPicker acronis={data.acronis} sessionId={m.session_id} value={m.acronis?.resource_id ?? null} guess={m.acronis_guess}
                                        showAll={showAll} testId="emp-device-acronis-pick"
                                        onChange={v => act(() => api.pairAcronis(companyId, m.session_id, v), v ? 'המחשב קושר ל-Acronis' : 'הקישור ל-Acronis הוסר')} />
                                    : <Typography variant="body2"><AcronisIcon fontSize="inherit" /> {m.acronis?.name || 'לא מקושר ל-Acronis'}</Typography>}
                            </Box>
                        )}
                    </Box>
                ))}
                {canEdit && (
                    <Box sx={{ mt: 2 }}>
                        <Typography variant="subtitle2" sx={{ mb: 1 }}>שיוך מחשב</Typography>
                        <MachinePicker options={options} value={null} onChange={m => add(m)} owners={owners} testId="emp-device-pick" />
                        <FormControlLabel control={<Checkbox size="small" checked={showAll} onChange={e => setShowAll(e.target.checked)} data-testid="emp-devices-all" />}
                            label={<Typography variant="body2">הצגת כל מחשבי החברה (גם משויכים לעובדים אחרים)</Typography>} />
                    </Box>
                )}
                {!data.machines.length && <Alert severity="info" sx={{ mt: 1 }}>לחברה אין מחשבים ב-ScreenConnect (או שקבוצת ScreenConnect עוד לא קושרה לחברה).</Alert>}
            </DialogContent>
            <DialogActions sx={{ p: 2 }}><Button onClick={onClose} disabled={busy}>סגירה</Button></DialogActions>
            <TakenDialog open={!!asking} computer={asking ? machineLabel(asking.m) : ''} owners={asking?.owners || []} target={employee.full_name}
                onChoose={mode => { const a = asking; setAsking(null); if (a && mode) add(a.m, mode); }} />
        </Dialog>
    );
};
