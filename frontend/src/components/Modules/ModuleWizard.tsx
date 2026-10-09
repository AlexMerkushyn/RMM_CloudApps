/**
 * The setup wizard of a module (docs/MODULES_HUB.md): «what it is and what you need» → the module's own steps (explanations
 * and the real settings forms — everything is saved as you go) → «check» (the live state from the backend) → «done».
 * The step is remembered per browser, so closing and coming back continues where you stopped.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
    Alert, Avatar, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, Step, StepButton, Stepper, Typography,
    useMediaQuery, useTheme,
} from '@mui/material';
import { AccessTime as TimeIcon, Celebration as DoneIcon, Refresh as RefreshIcon } from '@mui/icons-material';
import { api, type ModuleStatus } from '../../api/client';
import { NOOP, type ModuleDef } from './catalog';
import { Checklist, Lead } from './guide';
import { StateChip } from './ModuleParts';

const storeKey = (k: string) => `modwiz:${k}`;
const readStep = (k: string) => { try { return Number(localStorage.getItem(storeKey(k)) || 0) || 0; } catch { return 0; } };
const writeStep = (k: string, n: number | null) => { try { if (n === null) localStorage.removeItem(storeKey(k)); else localStorage.setItem(storeKey(k), String(n)); } catch { /* private mode */ } };

interface Props { def: ModuleDef; open: boolean; canWrite: boolean; onClose: (finished: boolean, status: ModuleStatus | null) => void;
    loader?: () => Promise<{ modules: Record<string, ModuleStatus> }> }

export const ModuleWizard: React.FC<Props> = ({ def, open, canWrite, onClose, loader = api.modulesStatus }) => {
    const theme = useTheme();
    const narrow = useMediaQuery(theme.breakpoints.down('md'));
    const steps = def.wizard || [];
    const titles = ['מה זה ומה צריך', ...steps.map(s => s.title), 'בדיקה', 'סיום'];
    const last = titles.length - 1;
    const [step, setStep] = useState(() => Math.min(readStep(def.key), last));
    const [status, setStatus] = useState<ModuleStatus | null>(null);
    const [checking, setChecking] = useState(false);

    const check = useCallback(async () => {
        setChecking(true);
        try { const r = await loader(); setStatus(r.modules[def.key] || null); return r.modules[def.key] || null; }
        catch { return null; } finally { setChecking(false); }
    }, [def.key, loader]);
    useEffect(() => { if (open) writeStep(def.key, step); }, [open, step, def.key]);
    useEffect(() => { if (open && step === last - 1) check(); }, [open, step, last, check]);

    const go = (n: number) => setStep(Math.max(0, Math.min(last, n)));
    const finish = async () => { writeStep(def.key, null); onClose(true, status || await check()); };
    const ready = !!status?.configured;

    let body: React.ReactNode;
    if (step === 0) body = (
        <Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 2 }}>
                <Avatar sx={{ bgcolor: def.color, width: 56, height: 56 }}>{def.icon}</Avatar>
                <Box>
                    <Typography variant="h5" fontWeight={700}>הגדרת {def.title}</Typography>
                    <Typography color="text.secondary">{def.short}</Typography>
                </Box>
            </Box>
            <Box sx={{ display: 'grid', gap: 3, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                <Box><Typography variant="subtitle1" fontWeight={700} gutterBottom>מה המודול עושה</Typography><Checklist items={def.about} /></Box>
                <Box>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>מה להכין מראש</Typography>
                    {def.prepare.length ? <Checklist items={def.prepare} /> : <Typography variant="body2">שום דבר — אפשר להתחיל.</Typography>}
                    {def.minutes && <Chip icon={<TimeIcon />} label={`בערך ${def.minutes} דקות`} sx={{ mt: 2 }} />}
                </Box>
            </Box>
            <Alert severity="info" sx={{ mt: 3 }}>כל שלב נשמר מיד. אפשר לסגור את האשף באמצע ולחזור אליו מאוחר יותר — הוא ימשיך מאותו מקום.</Alert>
        </Box>
    );
    else if (step <= steps.length) body = steps[step - 1].render({ canWrite, noop: NOOP });
    else if (step === last - 1) body = (
        <Box data-testid="wizard-check">
            <Lead>בודקים שהמודול מוגדר ועובד:</Lead>
            {checking && !status ? <CircularProgress /> : status && (
                <Box sx={{ display: 'grid', gap: 1.5 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}><StateChip state={status.state} size="medium" /><Typography>{status.message}</Typography></Box>
                    {status.needs.filter(n => !n.ok).map(n => <Alert key={n.key} severity="warning" action={<Button size="small" component={Link} to={`/admin/modules/${n.key}`}>להגדרה</Button>}>חסר: {n.label}</Alert>)}
                    {ready ? <Alert severity="success">ההגדרה הושלמה{status.state === 'warn' ? ' — יש נקודה לתשומת לב (למעלה), אבל אפשר להמשיך' : ''}.</Alert>
                        : <Alert severity="warning">עוד חסרים פרטים. חזרו לשלבים הקודמים, השלימו ושמרו, ואז «בדיקה שוב».</Alert>}
                </Box>
            )}
            <Button startIcon={<RefreshIcon />} onClick={check} disabled={checking} sx={{ mt: 2 }}>בדיקה שוב</Button>
        </Box>
    );
    else body = (
        <Box sx={{ textAlign: 'center', py: 4 }} data-testid="wizard-done">
            <DoneIcon sx={{ fontSize: 64, color: def.color }} />
            <Typography variant="h5" fontWeight={700} sx={{ mt: 1 }}>{def.title} מוכן!</Typography>
            {status?.next_step && <Typography color="text.secondary" sx={{ mt: 1 }}>הצעד הבא: {status.next_step}</Typography>}
            {def.open && <Button component={Link} to={def.open} variant="outlined" sx={{ mt: 3 }} onClick={() => writeStep(def.key, null)}>פתיחת המודול</Button>}
        </Box>
    );

    return (
        <Dialog open={open} onClose={() => onClose(false, status)} fullScreen={narrow} maxWidth="lg" fullWidth data-testid="module-wizard"
            PaperProps={{ sx: { minHeight: narrow ? undefined : '80vh' } }}>
            <Box sx={{ display: 'flex', flex: 1, minHeight: 0, flexDirection: { xs: 'column', md: 'row' } }}>
                <Box sx={{ width: { md: 250 }, flexShrink: 0, bgcolor: 'action.hover', p: 2, borderInlineEnd: { md: 1 }, borderColor: 'divider' }}>
                    <Typography variant="overline" color="text.secondary">אשף הגדרה</Typography>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1.5 }}>{def.title}</Typography>
                    <Stepper activeStep={step} orientation={narrow ? 'horizontal' : 'vertical'} nonLinear alternativeLabel={false}
                        sx={narrow ? { overflowX: 'auto', '& .MuiStepLabel-label': { display: 'none' } } : undefined}>
                        {titles.map((t, i) => <Step key={t} completed={i < step}><StepButton onClick={() => go(i)}>{t}</StepButton></Step>)}
                    </Stepper>
                </Box>
                <DialogContent sx={{ flex: 1, p: { xs: 2, md: 3 } }}>
                    {narrow && <Typography variant="subtitle2" color="primary" gutterBottom>{step + 1}. {titles[step]}</Typography>}
                    {!narrow && step > 0 && <Typography variant="h6" fontWeight={700} sx={{ mb: 2 }}>{titles[step]}</Typography>}
                    {body}
                </DialogContent>
            </Box>
            <DialogActions sx={{ borderTop: 1, borderColor: 'divider', px: 3, py: 1.5 }}>
                <Button onClick={() => onClose(false, status)} data-testid="wizard-close">{narrow ? 'סגירה' : 'סגירה — אמשיך אחר כך'}</Button>
                <Box sx={{ flex: 1 }} />
                {!narrow && <Typography variant="caption" color="text.secondary" sx={{ mx: 1 }}>שלב {step + 1} מתוך {titles.length}</Typography>}
                <Button disabled={step === 0} onClick={() => go(step - 1)}>הקודם</Button>
                {step < last ? <Button variant="contained" onClick={() => go(step + 1)} data-testid="wizard-next">{step === 0 ? 'מתחילים' : 'הבא'}</Button>
                    : <Button variant="contained" color="success" onClick={finish} data-testid="wizard-finish">סיום</Button>}
            </DialogActions>
        </Dialog>
    );
};
