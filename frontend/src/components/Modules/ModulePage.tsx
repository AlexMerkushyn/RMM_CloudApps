/**
 * One module in «ניהול» → «מודולים ואינטגרציות» (/admin/modules/<key>, docs/MODULES_HUB.md): its state, numbers and
 * dependencies, the switch, «פתיחת המודול», the setup wizard, and its settings tabs (the forms that used to live inside
 * each module). ?wizard=1 opens the wizard (after switching on a module that is not set up).
 */
import React, { useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import {
    Alert, Avatar, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Switch, Tab, Tabs, Typography,
} from '@mui/material';
import { ArrowForward as BackIcon, AutoFixHigh as WizardIcon, Launch as OpenIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import type { ModuleStatus } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { MODULES, NOOP, type ModuleDef } from './catalog';
import { ModuleWizard } from './ModuleWizard';
import { ago, useModuleToggle, useModulesStatus, type StatusLoader } from './moduleState';
import { StateChip } from './ModuleParts';

interface Props { moduleKey: string; defs?: ModuleDef[]; base?: string; backLabel?: string; loader?: StatusLoader }

export const ModulePage: React.FC<Props> = ({ moduleKey, defs = MODULES, base = '/admin/modules', backLabel = 'כל המודולים', loader }) => {
    const def = defs.find(m => m.key === moduleKey);
    const { user } = useAuth();
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const { data, error, load } = useModulesStatus(loader);
    const { toggle, busy, dialog, set } = useModuleToggle(() => { load(); });
    const [tab, setTab] = useState(() => Math.max(0, def?.tabs.findIndex(t => t.key === params.get('tab')) ?? 0));   // ?tab=<key> opens that tab
    const [wizardBtn, setWizard] = useState(false);
    const wizard = wizardBtn || params.get('wizard') === '1';     // ?wizard=1 — after switching on a module that is not set up
    const [leave, setLeave] = useState(false);

    if (!def) return <Alert severity="error">לא נמצא — <Link to={base}>{backLabel}</Link></Alert>;
    const canToggle = checkPermission(user, 'system.modules', 'write');
    const canRead = canToggle || checkPermission(user, def.settings, 'read');
    const canWrite = checkPermission(user, def.settings, 'write');
    if (!canRead) return <Alert severity="warning">אין הרשאה להגדרות של {def.title}</Alert>;
    if (def.page) return <Navigate to={def.page} replace />;      // e.g. the system mail server has its own «ניהול» page
    const s: ModuleStatus | undefined = data?.[def.key];
    const on = s?.enabled ?? false;

    const closeWizard = (finished: boolean, st: ModuleStatus | null) => {
        setWizard(false);
        if (params.get('wizard')) { params.delete('wizard'); setParams(params, { replace: true }); }
        load();
        if (finished) enqueueSnackbar(`${def.title} הוגדר`, { variant: 'success' });
        else if (st && !st.configured && st.enabled && canToggle) setLeave(true);
    };

    return (
        <Box data-testid={`module-page-${def.key}`}>
            <Button component={Link} to={base} size="small" startIcon={<BackIcon />} sx={{ mb: 1 }} data-testid="module-back">{backLabel}</Button>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2, borderTop: 4, borderTopColor: on ? def.color : 'action.disabled' }}>
                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 2, flexWrap: 'wrap' }}>
                    <Avatar sx={{ bgcolor: on ? def.color : 'action.disabledBackground', color: on ? '#fff' : 'text.disabled', width: 56, height: 56 }}>{def.icon}</Avatar>
                    <Box sx={{ flex: 1, minWidth: 240 }}>
                        <Typography variant="h5" fontWeight={700}>{def.title}</Typography>
                        <Typography color="text.secondary">{def.short}</Typography>
                        {s && <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1, flexWrap: 'wrap' }}>
                            <StateChip state={s.state} size="medium" />
                            {s.message && <Typography variant="body2">{s.message}</Typography>}
                        </Box>}
                        {s?.enabled && s.next_step && <Typography variant="body2" color="primary" sx={{ mt: 0.5 }}>הצעד הבא: {s.next_step}</Typography>}
                        {s && (s.last_activity || s.updated_at) && <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
                            {s.last_activity ? `פעילות אחרונה ${ago(s.last_activity)}` : ''}{s.last_activity && s.updated_at ? ' · ' : ''}
                            {s.updated_at ? `הגדרות עודכנו ${ago(s.updated_at)}${s.updated_by ? ` ע״י ${s.updated_by}` : ''}` : ''}
                        </Typography>}
                    </Box>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        {on && def.open && <Button variant="outlined" component={Link} to={def.open} startIcon={<OpenIcon />}>פתיחת המודול</Button>}
                        {def.wizard && on && canWrite && <Button variant="outlined" startIcon={<WizardIcon />} onClick={() => setWizard(true)} data-testid="module-wizard-open">אשף הגדרה</Button>}
                        {def.shared || def.fixed ? null : busy === def.key ? <CircularProgress size={24} /> : (
                            <Box sx={{ display: 'flex', alignItems: 'center' }}>
                                <Typography variant="body2" fontWeight={600}>{on ? 'פעיל' : 'כבוי'}</Typography>
                                <Switch checked={on} disabled={!canToggle || !s} onChange={e => toggle(def, e.target.checked, s)} inputProps={{ 'aria-label': `${def.title} פעיל` }} data-testid="module-page-switch" />
                            </Box>
                        )}
                    </Box>
                </Box>
                {s?.enabled && !!s.metrics.length && (
                    <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap', mt: 2, pt: 1.5, borderTop: 1, borderColor: 'divider' }}>
                        {s.metrics.map(m => <Box key={m.label}><Typography variant="h6" fontWeight={700} sx={{ lineHeight: 1.1 }}>{m.value}</Typography><Typography variant="caption" color="text.secondary">{m.label}</Typography></Box>)}
                    </Box>
                )}
                {s?.enabled && s.needs.filter(n => !n.ok).map(n => (
                    <Alert key={n.key} severity="warning" sx={{ mt: 1.5 }} action={<Button size="small" component={Link} to={`/admin/modules/${n.key}`}>להגדרה</Button>}>חסר: {n.label}</Alert>
                ))}
            </Paper>
            {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
            {!data ? <Box textAlign="center" py={6}><CircularProgress /></Box> : !on ? (
                <Paper variant="outlined" sx={{ p: 3, borderRadius: 3, textAlign: 'center' }} data-testid="module-off">
                    <Typography variant="h6" gutterBottom>המודול כבוי</Typography>
                    <Typography color="text.secondary" sx={{ mb: 2 }}>
                        {s?.configured ? 'הוא כבר מוגדר — הפעלה מחזירה אותו לעבודה מיד.' : def.wizard ? 'בהפעלה ייפתח אשף שמסביר כל שלב בהגדרה.' : 'הפעלה מוסיפה אותו לפורטל.'}
                    </Typography>
                    {canToggle ? <Button variant="contained" size="large" onClick={() => toggle(def, true, s)} data-testid="module-enable">הפעלת {def.title}</Button>
                        : <Typography variant="body2" color="text.secondary">רק בעלי הרשאת «מודולים» מפעילים מודולים.</Typography>}
                </Paper>
            ) : (
                <>
                    {def.tabs.length > 1 && (
                        <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }} variant="scrollable">
                            {def.tabs.map(t => <Tab key={t.key} label={t.label} />)}
                        </Tabs>
                    )}
                    <Box data-testid="module-settings">{def.tabs[tab]?.render({ canWrite, noop: NOOP })}</Box>
                </>
            )}
            {def.wizard && wizard && on && <ModuleWizard def={def} open canWrite={canWrite} onClose={closeWizard} loader={loader} />}
            <Dialog open={leave} onClose={() => setLeave(false)} maxWidth="xs" fullWidth>
                <DialogTitle>ההגדרה לא הושלמה</DialogTitle>
                <DialogContent><Typography>המודול פעיל אבל עוד לא מוגדר עד הסוף. להשאיר אותו פעיל ולהמשיך אחר כך, או לכבות?</Typography></DialogContent>
                <DialogActions>
                    <Button onClick={async () => { setLeave(false); await set(def, false); navigate(base); }} color="inherit">לכבות</Button>
                    <Button variant="contained" onClick={() => setLeave(false)}>להשאיר פעיל</Button>
                </DialogActions>
            </Dialog>
            {dialog}
        </Box>
    );
};
