/** Shared pieces of the Microsoft 365 screens: KPI tile, chips (2FA, status, licenses, due date), usage bar, connect dialog. */
import React, { useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, LinearProgress, Paper, Radio, RadioGroup,
    FormControlLabel, TextField, Tooltip, Typography,
} from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import type { M365License, M365Mfa } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { MFA, METHOD, TENANT_STATUS, date, days, dueColor } from './m365Util';

export const Kpi: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: string; onClick?: () => void; testid?: string }> =
    ({ label, value, sub, tone, onClick, testid }) => (
        <Paper variant="outlined" onClick={onClick} data-testid={testid}
            sx={{ p: 1.75, borderRadius: 3, cursor: onClick ? 'pointer' : 'default', transition: 'border-color .15s', '&:hover': onClick ? { borderColor: 'primary.main' } : undefined }}>
            <Typography variant="caption" color="text.secondary">{label}</Typography>
            <Typography variant="h5" fontWeight={700} color={tone} lineHeight={1.25}>{value}</Typography>
            {sub && <Typography variant="caption" color="text.secondary" display="block">{sub}</Typography>}
        </Paper>
    );

export const MfaChip: React.FC<{ mfa?: M365Mfa; status?: string }> = ({ mfa, status }) => {
    const s = status || mfa?.status || 'unknown';
    const m = MFA[s] || MFA.unknown;
    const methods = (mfa?.methods || []).filter(x => x !== 'email').map(x => METHOD[x] || x).join(', ');
    return (
        <Tooltip title={<>{m.hint}{methods && <><br />שיטות: {methods}</>}{mfa?.per_user && <><br />MFA אישי: {mfa.per_user}</>}</>}>
            <Chip size="small" label={m.label} color={m.color} variant={s === 'protected' ? 'filled' : 'outlined'} sx={{ height: 22 }} />
        </Tooltip>
    );
};

export const TenantChip: React.FC<{ status?: string; error?: string | null }> = ({ status, error }) => {
    const s = TENANT_STATUS[status || ''] || { label: 'לא מחובר', color: 'default' as const };
    return <Tooltip title={error || ''}><Chip size="small" label={s.label} color={s.color} variant={status === 'ok' ? 'filled' : 'outlined'} /></Tooltip>;
};

export const DueChip: React.FC<{ date?: string | null; status?: string; trial?: boolean }> = ({ date: d, status, trial }) => {
    const n = days(d);
    if (n === null) return <>—</>;
    const color = dueColor(n, status);
    const label = n < 0 ? `לפני ${-n} ימים` : n === 0 ? 'היום' : `בעוד ${n} ימים`;
    return (
        <Tooltip title={`${date(d)}${trial ? ' · מנוי ניסיון' : ''}${status && status !== 'Enabled' ? ` · ${status}` : ''}`}>
            <Chip size="small" label={`${date(d)} · ${label}`} color={color} variant={color === 'default' ? 'outlined' : 'filled'} sx={{ height: 22 }} />
        </Tooltip>
    );
};

export const LicenseChips: React.FC<{ licenses: M365License[]; max?: number }> = ({ licenses, max = 3 }) => {
    const paid = licenses.filter(l => !l.free);
    const shown = (paid.length ? paid : licenses).slice(0, max);
    const rest = (paid.length ? paid : licenses).length - shown.length;
    if (!licenses.length) return <Typography variant="caption" color="text.secondary">ללא רישיון</Typography>;
    return (
        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
            {shown.map(l => (
                <Tooltip key={l.sku_id} title={l.next_date ? `חידוש / סיום: ${date(l.next_date)}` : l.free ? 'רישיון חינמי' : ''}>
                    <Chip size="small" label={l.name} variant="outlined" color={l.free ? 'default' : 'primary'} sx={{ height: 22, maxWidth: 220 }} />
                </Tooltip>
            ))}
            {rest > 0 && <Chip size="small" label={`+${rest}`} sx={{ height: 22 }} />}
        </Box>
    );
};

/** used of total; red at ≥ 100 %, amber ≥ 90 % (licenses: free ones are money spent for nothing — shown separately) */
export const UsageBar: React.FC<{ used: number; total: number; label?: string }> = ({ used, total, label }) => {
    const p = total ? Math.min(100, Math.round((100 * used) / total)) : 0;
    return (
        <Box sx={{ minWidth: 120 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
                <Typography variant="caption">{label ?? `${used} מתוך ${total}`}</Typography>
                <Typography variant="caption" color="text.secondary">{p}%</Typography>
            </Box>
            <LinearProgress variant="determinate" value={p} sx={{ height: 6, borderRadius: 3 }} color={used > total ? 'error' : p >= 90 ? 'warning' : 'primary'} />
        </Box>
    );
};

/** Connecting a company's tenant: admin consent of the portal app (recommended), the customer's own app, or a demo (Creator). */
export const ConnectDialog: React.FC<{ open: boolean; companyId: string; companyName: string; onClose: () => void; onDone: () => void }> =
    ({ open, companyId, companyName, onClose, onDone }) => {
        const { enqueueSnackbar } = useSnackbar();
        const { user } = useAuth();
        const [mode, setMode] = useState<'multi' | 'own' | 'demo'>('multi');
        const [own, setOwn] = useState({ tenant_id: '', client_id: '', client_secret: '' });
        const [busy, setBusy] = useState(false);
        const go = async () => {
            setBusy(true);
            try {
                if (mode === 'multi') {
                    const r = await api.m365ConnectStart(companyId);
                    try { sessionStorage.setItem('m365.consent.company', companyId); sessionStorage.setItem('m365.consent.back', window.location.pathname); } catch { /* private mode */ }
                    window.location.href = r.url;          // Microsoft's admin-consent page (not a portal API URL)
                    return;
                }
                if (mode === 'own') await api.m365ConnectOwn({ company_id: companyId, ...own });
                else await api.m365ConnectDemo(companyId);
                enqueueSnackbar(mode === 'demo' ? 'חובר טננט הדגמה' : 'החיבור הצליח — הסנכרון הראשון רץ ברקע', { variant: 'success' });
                onDone();
                onClose();
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'החיבור נכשל'), { variant: 'error', autoHideDuration: 10000 }); }
            setBusy(false);
        };
        return (
            <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
                <DialogTitle>חיבור Microsoft 365 — {companyName}</DialogTitle>
                <DialogContent dividers>
                    <RadioGroup value={mode} onChange={e => setMode(e.target.value as typeof mode)}>
                        <FormControlLabel value="multi" control={<Radio size="small" />} label={<b>אישור מנהל (מומלץ)</b>} />
                        {mode === 'multi' && (
                            <Alert severity="info" sx={{ mb: 1.5, mr: 4 }}>
                                תועברו לדף הכניסה של Microsoft. היכנסו עם <b>מנהל גלובלי של {companyName}</b> ולחצו «Accept». Microsoft יחזיר אתכם לפורטל,
                                והחברה תחובר. הפורטל מקבל הרשאות <b>קריאה בלבד</b>; הלקוח יכול לבטל בכל רגע (Enterprise applications).
                            </Alert>
                        )}
                        <FormControlLabel value="own" control={<Radio size="small" />} label="אפליקציה שהלקוח רשם אצלו" />
                        {mode === 'own' && (
                            <Box sx={{ display: 'grid', gap: 1.5, mr: 4, mb: 1.5 }}>
                                <Typography variant="caption" color="text.secondary">כשהלקוח לא מאשר אפליקציה חיצונית: App registration בטננט שלו עם אותן הרשאות (Application) ו-Client secret.</Typography>
                                <TextField size="small" label="Directory (tenant) ID" value={own.tenant_id} onChange={e => setOwn({ ...own, tenant_id: e.target.value })} inputProps={{ dir: 'ltr' }} />
                                <TextField size="small" label="Application (client) ID" value={own.client_id} onChange={e => setOwn({ ...own, client_id: e.target.value })} inputProps={{ dir: 'ltr' }} />
                                <TextField size="small" type="password" label="Client secret" value={own.client_secret} onChange={e => setOwn({ ...own, client_secret: e.target.value })} inputProps={{ dir: 'ltr' }} />
                            </Box>
                        )}
                        {user?.is_superuser && <FormControlLabel value="demo" control={<Radio size="small" />} label="טננט הדגמה (נתונים לדוגמה, לבדיקת המסכים)" />}
                    </RadioGroup>
                </DialogContent>
                <DialogActions>
                    <Button onClick={onClose} disabled={busy}>ביטול</Button>
                    <Button variant="contained" onClick={go} data-testid="m365-connect-go"
                        disabled={busy || (mode === 'own' && (!own.tenant_id || !own.client_id || !own.client_secret))}
                        startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}>
                        {mode === 'multi' ? 'מעבר ל-Microsoft' : 'חיבור'}
                    </Button>
                </DialogActions>
            </Dialog>
        );
    };
