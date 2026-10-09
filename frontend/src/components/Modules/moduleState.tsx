/**
 * Shared pieces of the modules hub (docs/MODULES_HUB.md): the look of a state, the status loader and the on / off
 * logic — switching on a module that is not set up opens its wizard; switching off asks first and says what happens.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import {
    Build as SetupIcon, CheckCircle as OkIcon, Error as ErrorIcon, PauseCircle as IdleIcon, PowerSettingsNew as OffIcon, Warning as WarnIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type ModuleStatus } from '../../api/client';
import { useSettings } from '../../contexts/SettingsContext';
import { apiErrorText } from '../../utils/passwords';
import type { ModuleDef } from './catalog';

export const STATE: Record<ModuleStatus['state'], { label: string; color: 'success' | 'warning' | 'error' | 'info' | 'default'; icon: React.ReactElement }> = {
    ok: { label: 'פועל', color: 'success', icon: <OkIcon /> },
    warn: { label: 'דורש תשומת לב', color: 'warning', icon: <WarnIcon /> },
    error: { label: 'שגיאה', color: 'error', icon: <ErrorIcon /> },
    idle: { label: 'מושהה', color: 'info', icon: <IdleIcon /> },
    setup: { label: 'לא הוגדר', color: 'default', icon: <SetupIcon /> },
    off: { label: 'כבוי', color: 'default', icon: <OffIcon /> },
};

export const ago = (v?: string | null) => {
    if (!v) return '';
    const min = Math.round((Date.now() - new Date(v).getTime()) / 60000);
    if (min < 1) return 'עכשיו';
    if (min < 60) return `לפני ${min} דק׳`;
    if (min < 48 * 60) return `לפני ${Math.round(min / 60)} שע׳`;
    return `לפני ${Math.round(min / 1440)} ימים`;
};

export type StatusLoader = () => Promise<{ modules: Record<string, ModuleStatus> }>;

export const useModulesStatus = (loader: StatusLoader = api.modulesStatus) => {
    const [data, setData] = useState<Record<string, ModuleStatus> | null>(null);
    const [error, setError] = useState('');
    const load = useCallback(() => loader().then(r => { setData(r.modules); setError(''); return r.modules; })
        .catch(e => { setError(apiErrorText(e, 'טעינת מצב המודולים נכשלה')); return null; }), [loader]);
    useEffect(() => { load(); }, [load]);
    return { data, error, load };
};

/** The switch of a module: on → (not set up + has a wizard) the wizard; off → a confirmation */
export const useModuleToggle = (onChanged: () => void) => {
    const { refreshSettings } = useSettings();
    const { enqueueSnackbar } = useSnackbar();
    const navigate = useNavigate();
    const [busy, setBusy] = useState('');
    const [confirmOff, setConfirmOff] = useState<ModuleDef | null>(null);

    const set = async (def: ModuleDef, on: boolean) => {
        setBusy(def.key);
        try {
            await api.toggleModule(def.key, on);
            await refreshSettings();
            onChanged();
            return true;
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שינוי המודול נכשל'), { variant: 'error' });
            return false;
        } finally { setBusy(''); }
    };
    const toggle = async (def: ModuleDef, on: boolean, status?: ModuleStatus) => {
        if (!on) { setConfirmOff(def); return; }
        if (!(await set(def, true))) return;
        if (def.wizard && status && !status.configured) navigate(`/admin/modules/${def.key}?wizard=1`);
        else enqueueSnackbar(`${def.title} הופעל`, { variant: 'success' });
    };
    const dialog = (
        <Dialog open={!!confirmOff} onClose={() => setConfirmOff(null)} maxWidth="xs" fullWidth data-testid="module-off-dialog">
            <DialogTitle>לכבות את {confirmOff?.title}?</DialogTitle>
            <DialogContent>
                <Box component="ul" sx={{ m: 0, pr: 2.5, display: 'grid', gap: 0.75 }}>
                    {confirmOff?.offEffects.map(x => <Typography component="li" variant="body2" key={x}>{x}</Typography>)}
                </Box>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>אפשר להפעיל שוב בכל רגע — בלי להגדיר מחדש.</Typography>
            </DialogContent>
            <DialogActions>
                <Button onClick={() => setConfirmOff(null)}>ביטול</Button>
                <Button color="error" variant="contained" data-testid="module-off-confirm" onClick={async () => {
                    const def = confirmOff!;
                    setConfirmOff(null);
                    if (await set(def, false)) enqueueSnackbar(`${def.title} כובה`, { variant: 'info' });
                }}>כיבוי</Button>
            </DialogActions>
        </Dialog>
    );
    return { toggle, busy, dialog, set };
};
