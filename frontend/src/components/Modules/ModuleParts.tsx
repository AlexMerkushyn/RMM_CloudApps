/**
 * Small live pieces of the modules hub (docs/MODULES_HUB.md): values the wizards show (redirect URI, webhook URL),
 * the tabs of modules without a settings form of their own, and the state chip.
 */
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from '@mui/material';
import { useSnackbar } from 'notistack';
import { api, type ModuleSettings, type ModuleStatus } from '../../api/client';
import { useSettings } from '../../contexts/SettingsContext';
import { apiErrorText } from '../../utils/passwords';
import type { ModuleDef } from './catalog';
import { Checklist, CopyValue, Lead } from './guide';
import { STATE } from './moduleState';

export const StateChip: React.FC<{ state: ModuleStatus['state']; size?: 'small' | 'medium' }> = ({ state, size = 'small' }) => {
    const s = STATE[state];
    return <Chip size={size} color={s.color} icon={s.icon} label={s.label} variant={state === 'off' ? 'outlined' : 'filled'} data-testid={`state-${state}`} />;
};


export const M365Redirect: React.FC<{ show: 'uri' | 'perms' }> = ({ show }) => {
    const [s, setS] = useState<{ uri: string; perms: { name: string; why: string }[] } | null>(null);
    useEffect(() => { api.m365Settings().then(x => setS({ uri: x.redirect_uri, perms: x.permissions })).catch(() => setS({ uri: '', perms: [] })); }, []);
    if (!s) return <CircularProgress size={18} />;
    return <>
        {show === 'uri' && <CopyValue label="Redirect URI (סוג Web)" value={s.uri} testid="wiz-m365-redirect" />}
        {show === 'perms' && s.perms.length > 0 && (
            <Table size="small" sx={{ mb: 2 }}>
                <TableHead><TableRow><TableCell>הרשאה (Application)</TableCell><TableCell>בשביל מה</TableCell></TableRow></TableHead>
                <TableBody>{s.perms.map(p => <TableRow key={p.name}><TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{p.name}</TableCell><TableCell>{p.why}</TableCell></TableRow>)}</TableBody>
            </Table>
        )}
    </>;
};

export const WaWebhook: React.FC = () => {
    const [s, setS] = useState<{ url: string; verify: string } | null>(null);
    useEffect(() => { api.waGetSettings().then(x => setS({ url: x.webhook_url_hint, verify: x.meta_verify_token || '' })).catch(() => setS({ url: '', verify: '' })); }, []);
    if (!s) return <CircularProgress size={18} />;
    return <>
        <CopyValue label="Callback URL" value={s.url} testid="wiz-wa-webhook" />
        {s.verify && <CopyValue label="Verify token" value={s.verify} />}
    </>;
};

/** «פתיחת קריאה»: the forms are per company */
export const TicketForms: React.FC = () => (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
        <Lead>לכל חברה טופס פתיחת קריאה משלה. עריכת הטופס: «ניהול» ← «חברות» ← בשורה של החברה «טופס».</Lead>
        <Button component={Link} to="/admin/companies" variant="outlined">לרשימת החברות</Button>
    </Paper>
);

/** «תיק לקוח»: the switches of its tabs */
export const PortfolioParts: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { settings, refreshSettings } = useSettings();
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState('');
    if (!settings) return null;
    const subs: { key: keyof ModuleSettings['portfolio']['submodules']; label: string; hint: string }[] = [
        { key: 'employees', label: 'עובדים', hint: 'רשימת העובדים של החברה, ייבוא מ-Excel, סנכרון עם Priority' },
        { key: 'kb', label: 'מאגר מידע', hint: 'מאמרים, תיקיות וקבצים של החברה' },
        { key: 'network_map', label: 'מפת רשת', hint: 'מפת הרשת של הלקוח' },
        { key: 'diagram', label: 'דיאגרמת תשתית', hint: 'דיאגרמות draw.io' },
    ];
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="portfolio-parts">
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>לשוניות בתיק הלקוח</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>«דף הבית» ופתקים תמיד מוצגים. לשוניות Acronis, Microsoft 365 ו-Active Directory נשלטות מהכרטיסים שלהם.</Typography>
            {subs.map(s => (
                <Box key={s.key} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.75, borderTop: 1, borderColor: 'divider' }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2" fontWeight={600}>{s.label}</Typography>
                        <Typography variant="caption" color="text.secondary">{s.hint}</Typography>
                    </Box>
                    {busy === s.key && <CircularProgress size={16} />}
                    <Switch checked={settings.portfolio.submodules[s.key]} disabled={!canWrite || !!busy} inputProps={{ 'aria-label': s.label }}
                        onChange={async e => {
                            setBusy(s.key);
                            try { await api.toggleModule(`portfolio.${s.key}`, e.target.checked); await refreshSettings(); }
                            catch (err) { enqueueSnackbar(apiErrorText(err, 'שגיאה'), { variant: 'error' }); }
                            setBusy('');
                        }} />
                </Box>
            ))}
        </Paper>
    );
};

interface AdCompanyRow { company_id: string; company: string; enabled: boolean; last_push_at: string | null; last_host: string | null; last_domain: string | null;
    script_version: string | null; latest_version: string; last_error: string | null; stale: boolean; users: number | null }

/** «Active Directory»: the companies whose servers push */
export const AdCompanies: React.FC = () => {
    const [rows, setRows] = useState<AdCompanyRow[] | null>(null);
    const [err, setErr] = useState('');
    useEffect(() => { api.adCompanies().then(setRows).catch(e => { setErr(apiErrorText(e, 'שגיאה')); setRows([]); }); }, []);
    if (!rows) return <CircularProgress />;
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="ad-companies">
            {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
            {!rows.length ? <Typography color="text.secondary">עוד לא חוברה חברה. מתחברים מתיק הלקוח: «תיק לקוח» ← החברה ← «Active Directory» ← «חיבור — יצירת טוקן».</Typography> : (
                <Table size="small">
                    <TableHead><TableRow><TableCell>חברה</TableCell><TableCell>שרת / דומיין</TableCell><TableCell>דחיפה אחרונה</TableCell><TableCell>משתמשים</TableCell><TableCell>מצב</TableCell></TableRow></TableHead>
                    <TableBody>{rows.map(r => (
                        <TableRow key={r.company_id} hover component={Link} to={`/portfolio/${r.company_id}/ad`} sx={{ textDecoration: 'none' }}>
                            <TableCell>{r.company}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{[r.last_host, r.last_domain].filter(Boolean).join(' · ') || '—'}</TableCell>
                            <TableCell>{r.last_push_at ? new Date(r.last_push_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : 'עדיין לא'}</TableCell>
                            <TableCell>{r.users ?? '—'}</TableCell>
                            <TableCell>
                                {r.last_error ? <Chip size="small" color="error" label="שגיאה" /> : r.stale ? <Chip size="small" color="warning" label="לא שולח" /> : <Chip size="small" color="success" label="תקין" />}
                                {r.script_version && r.script_version !== r.latest_version && <Chip size="small" variant="outlined" sx={{ mr: 0.5 }} label={`סקריפט ${r.script_version}`} />}
                            </TableCell>
                        </TableRow>
                    ))}</TableBody>
                </Table>
            )}
        </Paper>
    );
};

export const Info: React.FC<{ def: ModuleDef }> = ({ def }) => (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
        <Typography variant="subtitle1" fontWeight={700} gutterBottom>מה המודול עושה</Typography>
        <Checklist items={def.about} />
        {def.open && <Button component={Link} to={def.open} variant="outlined" sx={{ mt: 2 }}>פתיחת המודול</Button>}
    </Paper>
);

