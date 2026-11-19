/**
 * «ניטור טלפונים» (docs/asterisc/INTEGRATION_PLAN.md stage 5): a number that has a desk phone and no device on the PBX for a while, during the working
 * hours, shows in the bell. The PBX only says who is registered now — the portal keeps the history itself (checks every 5 minutes).
 * Lives in «ניהול» → «מודולים ואינטגרציות» → «טלפוניה» → «ניטור טלפונים שולחניים» (owner 2026-11-19: the tab «מצב המרכזייה» was removed).
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, FormControlLabel, Paper, Switch, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpMonitor, TpMonitorSettings } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

// python weekday (Mon 0 … Sun 6) in the order of an Israeli week
const DAYS: { d: number; label: string }[] = [{ d: 6, label: 'א׳' }, { d: 0, label: 'ב׳' }, { d: 1, label: 'ג׳' }, { d: 2, label: 'ד׳' }, { d: 3, label: 'ה׳' }, { d: 4, label: 'ו׳' }, { d: 5, label: 'ש׳' }];
const hm = (m: number) => `${m >= 60 ? `${Math.floor(m / 60)} שעות ` : ''}${m % 60} דקות`;

export const TpMonitorCard: React.FC<{ m: TpMonitor; canWrite: boolean; onSaved: (m: TpMonitor) => void }> = ({ m, canWrite, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState<TpMonitorSettings>(m.settings);
    const [ignore, setIgnore] = useState(m.settings.ignore.join(', '));
    const [busy, setBusy] = useState(false);
    const dirty = JSON.stringify({ ...f, ignore: ignore.split(/[,\s]+/).filter(Boolean).sort() }) !== JSON.stringify(m.settings);
    const save = async () => {
        setBusy(true);
        try { const r = await api.tpMonitorSave({ ...f, ignore: ignore.split(/[,\s]+/).filter(Boolean) }); onSaved(r); setF(r.settings); setIgnore(r.settings.ignore.join(', ')); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const alerts = m.items.filter(i => i.alert !== null);
    return (
        <Paper variant="outlined" sx={{ p: 2, mb: 2, display: 'grid', gap: 1.25 }} data-testid="tp-monitor">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                <Typography fontWeight={600} sx={{ flexGrow: 1 }}>ניטור טלפונים שולחניים</Typography>
                <Chip size="small" color={m.settings.enabled ? (m.in_working_hours ? 'success' : 'default') : 'default'} variant={m.settings.enabled ? 'filled' : 'outlined'}
                    label={!m.settings.enabled ? 'כבוי' : m.in_working_hours ? 'בשעות העבודה — פעיל' : 'מחוץ לשעות העבודה'} />
            </Box>
            <Typography variant="body2" color="text.secondary">מספר פנימי שיש לו טלפון שולחני ברשימה ואין עליו מכשיר רשום יותר מ-{m.settings.minutes} דקות בשעות העבודה מופיע בפעמון. הבדיקה כל 5 דקות; את ההיסטוריה שומר הפורטל (המרכזייה אומרת רק מי רשום עכשיו). מספר שיש לו רק Linphone בנייד לא נבדק.</Typography>
            {m.check_fails >= 3 && <Alert severity="error">{m.check_fails} בדיקות רצופות נכשלו — אין חיבור לשרת הטלפוניה.</Alert>}
            {alerts.length > 0 && <Alert severity="warning" data-testid="tp-monitor-alerts">{alerts.map(a => `${a.ext}${a.name ? ` (${a.name})` : ''} — לא רשום כבר ${hm(a.alert!)}`).join(' · ')}</Alert>}
            {canWrite && <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'auto 120px 120px 120px 1fr' }, alignItems: 'center' }}>
                <FormControlLabel label="הניטור פעיל" control={<Switch checked={f.enabled} onChange={e => setF({ ...f, enabled: e.target.checked })} slotProps={{ input: { 'data-testid': 'tp-monitor-enabled' } as React.InputHTMLAttributes<HTMLInputElement> }} />} />
                <TextField size="small" type="number" label="דקות" value={f.minutes} onChange={e => setF({ ...f, minutes: Number(e.target.value) })} slotProps={{ htmlInput: { min: 5, max: 720, 'data-testid': 'tp-monitor-minutes' } }} />
                <TextField size="small" type="time" label="שעות עבודה — מ-" value={f.start} onChange={e => setF({ ...f, start: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
                <TextField size="small" type="time" label="עד" value={f.end} onChange={e => setF({ ...f, end: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
                <TextField size="small" label="מספרים להתעלמות (מופרדים בפסיק)" value={ignore} onChange={e => setIgnore(e.target.value)} slotProps={{ htmlInput: { dir: 'ltr' } }} />
            </Box>}
            {canWrite && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography variant="body2">ימי עבודה:</Typography>
                {DAYS.map(x => <Chip key={x.d} size="small" label={x.label} color={f.days.includes(x.d) ? 'primary' : 'default'} variant={f.days.includes(x.d) ? 'filled' : 'outlined'}
                    onClick={() => setF({ ...f, days: f.days.includes(x.d) ? f.days.filter(d => d !== x.d) : [...f.days, x.d].sort() })} />)}
                <Box sx={{ flexGrow: 1 }} />
                <Button variant="contained" size="small" onClick={save} disabled={!dirty || busy} data-testid="tp-monitor-save">שמירה</Button>
            </Box>}
        </Paper>
    );
};

/** The settings tab «ניטור טלפונים שולחניים» of the telephony module: loads the monitor and shows its card. */
export const TpMonitorPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const [m, setM] = useState<TpMonitor | null>(null);
    const [error, setError] = useState('');
    useEffect(() => { api.tpMonitor().then(setM).catch(e => setError(apiErrorText(e, 'לא ניתן לטעון את הניטור'))); }, []);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!m) return <Box sx={{ display: 'flex', justifyContent: 'center', py: 3 }}><CircularProgress size={24} /></Box>;
    return <TpMonitorCard m={m} canWrite={canWrite} onSaved={setM} />;
};
