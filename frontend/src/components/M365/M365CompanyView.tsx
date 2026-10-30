/**
 * Microsoft 365 of one company — in the module (/m365/companies/:id) and in «תיק לקוח» (/portfolio/:id/m365).
 * Not connected → how to connect. Connected → header (tenant, domains, status, sync), KPIs and tabs: users, licenses,
 * security, the Priority push, reports, sync & details (permissions granted, runs and what could not be read).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, Paper, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs,
    TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, CloudSync as SyncIcon, Edit as EditIcon, LinkOff as DisconnectIcon, Microsoft as MsIcon, OpenInNew as OpenInNewIcon, VerifiedUser as PermIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { M365CompanyRow, M365SyncRun, M365Tenant } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { ConnectDialog, TenantChip } from './m365Common';
import { M365Licenses } from './M365Licenses';
import { M365Reports } from './M365Reports';
import { M365SecurityCenter } from './M365SecurityCenter';
import { M365TenantOverview } from './M365TenantOverview';
import { M365Devices } from './M365Devices';
import { HealthRing } from './m365Insight';
import { M365Users } from './M365Users';
import { PriorityPush } from './PriorityPush';
import { MODE, PART, ago, dt } from './m365Util';

const TABS = ['overview', 'users', 'licenses', 'security', 'devices', 'priority', 'reports', 'sync'] as const;
type TabKey = typeof TABS[number];

/** the account's name in the portal: its own name («משרד ראשי»), else what Microsoft calls the tenant, else the company's name */
const accountName = (t: M365Tenant, company: string) => t.label || t.display_name || company;

const RenameAccount: React.FC<{ tenant: M365Tenant; company: string; onClose: () => void; onSaved: () => void }> = ({ tenant, company, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [label, setLabel] = useState(tenant.label || '');
    const [busy, setBusy] = useState(false);
    const save = async () => {
        setBusy(true);
        try { await api.m365TenantLabel(tenant.id, label.trim() || null); onSaved(); onClose(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth data-testid="m365-rename-dialog">
            <DialogTitle>שם החשבון בפורטל</DialogTitle>
            <DialogContent>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    השם נשמר רק בפורטל (למשל «משרד ראשי» או «חברת הבת»). ב-Microsoft 365 לא משתנה דבר. ריק = השם ש-Microsoft נותנת לטננט
                    {tenant.display_name ? ` («${tenant.display_name}»)` : ''}.
                </Typography>
                <TextField autoFocus fullWidth size="small" label="שם" value={label} onChange={e => setLabel(e.target.value)} inputProps={{ maxLength: 120, 'data-testid': 'm365-rename-input' }}
                    onKeyDown={e => { if (e.key === 'Enter') save(); }} helperText={company} />
            </DialogContent>
            <DialogActions><Button onClick={onClose}>ביטול</Button><Button variant="contained" onClick={save} disabled={busy} data-testid="m365-rename-save">שמירה</Button></DialogActions>
        </Dialog>
    );
};

/** Microsoft 365 of a company: a card per account (like the firewalls' cards) and, under them, the chosen account with its own tabs. */
export const M365CompanyView: React.FC<{ companyId: string; embedded?: boolean }> = ({ companyId, embedded }) => {
    const { user } = useAuth();
    const canManage = checkPermission(user, 'm365.settings', 'write') || checkPermission(user, 'portfolio.m365', 'write');
    const [params, setParams] = useSearchParams();
    const [row, setRow] = useState<M365CompanyRow | null>(null);
    const [error, setError] = useState('');
    const [connect, setConnect] = useState(false);
    const [renaming, setRenaming] = useState<M365Tenant | null>(null);
    const load = useCallback(() => api.m365ByCompany(companyId).then(setRow).catch(e => setError(apiErrorText(e, 'שגיאה'))), [companyId]);
    useEffect(() => { load(); }, [load]);
    // a queued first sync: refresh until it lands
    const waiting = !!row?.tenants.some(t => !t.last_sync_at);
    useEffect(() => {
        if (!waiting) return;
        const t = setInterval(load, 8000);
        return () => clearInterval(t);
    }, [waiting, load]);

    if (error) return <Alert severity="error">{error}</Alert>;
    if (!row) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (!row.tenants.length) {
        return (
            <Paper variant="outlined" sx={{ p: 3, borderRadius: 3, textAlign: 'center' }} data-testid="m365-not-connected">
                <MsIcon sx={{ fontSize: 48, color: 'text.disabled' }} />
                <Typography variant="h6" fontWeight={700} sx={{ mt: 1 }}>{row.company} עוד לא מחוברת ל-Microsoft 365</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 640, mx: 'auto', my: 1 }}>
                    אחרי החיבור הפורטל קורא (בלבד) את המשתמשים, הרישיונות ומועדי החידוש, מצב ה-2FA, מנהלים, פעילות ונפחים — מעדכן את «עובדים» של החברה,
                    ומאפשר לשלוח אנשי קשר ל-Priority באישור. לחברה אפשר לחבר כמה חשבונות Microsoft 365 — לכל אחד כרטיס ולשוניות משלו.
                </Typography>
                {canManage ? <Button variant="contained" startIcon={<MsIcon />} onClick={() => setConnect(true)} data-testid="m365-connect">חיבור Microsoft 365</Button>
                    : <Typography variant="caption" color="text.secondary">החיבור נעשה על ידי בעל הרשאת עריכה «תיק לקוח ← Microsoft 365 של החברה».</Typography>}
                <ConnectDialog open={connect} companyId={companyId} companyName={row.company} onClose={() => setConnect(false)} onDone={load} />
            </Paper>
        );
    }
    const wanted = Number(params.get('account'));
    const t = row.tenants.find(x => x.id === wanted) || row.tenants[0];
    const pick = (id: number) => setParams(p => { const n = new URLSearchParams(p); n.set('account', String(id)); return n; }, { replace: true });
    return (
        <Box data-testid="m365-company">
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'stretch', mb: 2 }} data-testid="m365-accounts">
                {row.tenants.map(a => {
                    const sel = a.id === t.id;
                    return (
                        <Paper key={a.id} variant="outlined" onClick={() => pick(a.id)} data-testid="m365-account-card" data-selected={sel}
                            sx={{ p: 1.5, borderRadius: 3, cursor: 'pointer', minWidth: 240, borderColor: sel ? 'primary.main' : undefined, borderWidth: sel ? 2 : 1 }}>
                            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                                <MsIcon color={sel ? 'primary' : 'disabled'} />
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography fontWeight={700} noWrap data-testid="m365-account-name">{accountName(a, row.company)}</Typography>
                                    <Typography variant="caption" color="text.secondary" dir="ltr" display="block" noWrap>{a.default_domain || a.tenant_id}</Typography>
                                </Box>
                                {canManage && <Tooltip title="שינוי שם החשבון (רק בפורטל)">
                                    <IconButton size="small" aria-label="שינוי שם החשבון" data-testid="m365-account-rename" onClick={e => { e.stopPropagation(); setRenaming(a); }}><EditIcon fontSize="small" /></IconButton>
                                </Tooltip>}
                            </Box>
                            <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', mt: 0.5, flexWrap: 'wrap' }}>
                                <TenantChip status={a.status} error={a.last_error} />
                                <Chip size="small" variant="outlined" label={MODE[a.mode]} />
                                <Typography variant="caption" color="text.secondary">{a.summary?.enabled != null ? `${a.summary.enabled} משתמשים` : ''}</Typography>
                            </Box>
                        </Paper>
                    );
                })}
                {canManage && (
                    <Tooltip title="חשבון Microsoft 365 נוסף של החברה — עם כרטיס ולשוניות משלו, בלי לנתק את הקיימים">
                        <Button variant="outlined" startIcon={<AddIcon />} onClick={() => setConnect(true)} data-testid="m365-add-account" sx={{ minWidth: 200 }}>הוספת חשבון Microsoft 365</Button>
                    </Tooltip>
                )}
            </Box>
            <M365TenantView key={t.id} row={row} t={t} companyId={companyId} embedded={embedded} reload={load} />
            {renaming && <RenameAccount tenant={renaming} company={row.company} onClose={() => setRenaming(null)} onSaved={load} />}
            <ConnectDialog open={connect} companyId={companyId} companyName={row.company} onClose={() => setConnect(false)} onDone={load} />
        </Box>
    );
};

/** One account: its header, KPIs and tabs (users, licenses, security, devices, Priority, reports, sync & details). */
const M365TenantView: React.FC<{ row: M365CompanyRow; t: M365Tenant; companyId: string; embedded?: boolean; reload: () => Promise<unknown> }> = ({ row, t, companyId, embedded, reload: load }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canSettings = checkPermission(user, 'm365.settings', 'write');
    // connect / sync / disconnect this company's tenant: the module's settings or «תיק לקוח» → Microsoft 365 (write)
    const canManage = canSettings || checkPermission(user, 'portfolio.m365', 'write');
    const canPush = checkPermission(user, 'portfolio.employee_approve', 'write');     // «אישור לעובדים» (owner 2026-10-17)
    const [params, setParams] = useSearchParams();
    const [connect, setConnect] = useState(false);
    const [busy, setBusy] = useState(false);
    const [runs, setRuns] = useState<M365SyncRun[]>([]);
    const tab = (TABS.includes(params.get('tab') as TabKey) ? params.get('tab') : 'overview') as TabKey;
    useEffect(() => { api.m365Runs(t.id).then(setRuns).catch(() => undefined); }, [t.id, t.last_sync_at]);
    const s = t.summary || {};
    const lastRun = runs[0];
    const sync = async () => {
        setBusy(true);
        try {
            const r = await api.m365Sync(t.id);
            enqueueSnackbar(r.queued ? 'הסנכרון התחיל ברקע — הנתונים יתעדכנו בעוד רגע' : 'הסנכרון הסתיים', { variant: 'success' });
            setTimeout(load, r.queued ? 15000 : 0);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הסנכרון נכשל'), { variant: 'error' }); }
        setBusy(false);
    };
    const disconnect = async () => {
        if (!window.confirm(`לנתק את ${accountName(t, row.company)} מ-Microsoft 365? הנתונים שנקראו יימחקו מהפורטל (העובדים נשארים). ב-Microsoft לא משתנה דבר — להסרה מלאה הלקוח מוחק את האפליקציה ב-Enterprise applications.`)) return;
        try { await api.m365Disconnect(t.id); enqueueSnackbar('נותק', { variant: 'success' }); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    // «עדכון הרשאות»: the admin-consent round trip again for the same tenant — it grants whatever the portal app has now
    // (after permissions were added to the app in the CloudApps tenant); the customer's data stays
    const refreshPermissions = async () => {
        if (!window.confirm(`עדכון ההרשאות של ${row.company}:\n\nתועברו לדף של Microsoft. היכנסו עם מנהל גלובלי של ${row.company} ולחצו «Accept» — `
            + 'הלקוח יקבל את כל ההרשאות שיש עכשיו באפליקציה של הפורטל (קריאה בלבד). הנתונים של הלקוח בפורטל נשמרים, ובחזרה רץ סנכרון.')) return;
        try {
            const r = await api.m365ConnectStart(companyId);
            try { sessionStorage.setItem('m365.consent.company', companyId); sessionStorage.setItem('m365.consent.back', window.location.pathname); } catch { /* private mode */ }
            window.location.href = r.url;          // Microsoft's admin-consent page (not a portal API URL)
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל את העדכון'), { variant: 'error', autoHideDuration: 9000 }); }
    };
    const missing = t.missing_permissions.length > 0;
    const setTab = (v: TabKey) => setParams(p => { const n = new URLSearchParams(p); n.set('tab', v); return n; }, { replace: true });

    return (
        <Box data-testid="m365-account">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, flexWrap: 'wrap' }}>
                    {t.last_sync_at && s.health ? <HealthRing health={s.health} size={64} /> : <MsIcon color="primary" sx={{ fontSize: 36 }} />}
                    <Box sx={{ flex: 1, minWidth: 240 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                            {t.admin_url ? (
                                <Tooltip title="פתיחת מרכז הניהול של Microsoft 365 של הלקוח (בחלון חדש)">
                                    <Typography component="a" href={t.admin_url} target="_blank" rel="noreferrer" variant={embedded ? 'h6' : 'h5'} fontWeight={700} data-testid="m365-admin-link-name"
                                        sx={{ color: 'inherit', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 0.5, '&:hover': { color: 'primary.main', textDecoration: 'underline' } }}>
                                        {accountName(t, row.company)}<OpenInNewIcon sx={{ fontSize: 18, opacity: 0.6 }} />
                                    </Typography>
                                </Tooltip>
                            ) : <Typography variant={embedded ? 'h6' : 'h5'} fontWeight={700}>{accountName(t, row.company)}</Typography>}
                            <TenantChip status={t.status} error={t.last_error} />
                            <Chip size="small" variant="outlined" label={MODE[t.mode]} />
                        </Box>
                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }}>
                            {t.domains.slice(0, 6).map(d => <Chip key={d} size="small" label={d} variant={d === t.default_domain ? 'filled' : 'outlined'} sx={{ height: 20 }} dir="ltr" />)}
                        </Box>
                        <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>
                            סנכרון אחרון: {t.last_sync_at ? `${ago(t.last_sync_at)} (${dt(t.last_sync_at)})` : 'עוד לא — רץ עכשיו ברקע'}
                            {row.custname ? ` · לקוח Priority: ${row.custname}` : ' · אין מספר לקוח Priority בדף הבית'}
                        </Typography>
                    </Box>
                    {canManage && <Box sx={{ display: 'flex', gap: 1 }}>
                        {(t.status === 'revoked' || t.status === 'error') && t.mode === 'multi' && <Button variant="outlined" onClick={() => setConnect(true)}>חיבור מחדש</Button>}
                        {t.mode === 'multi' && t.status !== 'revoked' && (
                            <Tooltip title={missing ? `חסרות ${t.missing_permissions.length} הרשאות — לחצו כדי שהלקוח יאשר אותן` : 'אחרי שהוספתם הרשאות לאפליקציה של הפורטל — הלקוח מאשר אותן מחדש'}>
                                <Button variant={missing ? 'contained' : 'outlined'} color={missing ? 'warning' : 'primary'} startIcon={<PermIcon />}
                                    onClick={refreshPermissions} data-testid="m365-refresh-permissions">עדכון הרשאות</Button>
                            </Tooltip>
                        )}
                        <Button variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <SyncIcon />} onClick={sync} disabled={busy} data-testid="m365-sync">סנכרון עכשיו</Button>
                        <Tooltip title="ניתוק"><Button color="error" onClick={disconnect} sx={{ minWidth: 0 }} aria-label="ניתוק"><DisconnectIcon /></Button></Tooltip>
                    </Box>}
                </Box>
                {t.last_error && <Alert severity={t.status === 'revoked' ? 'error' : 'warning'} sx={{ mt: 1.5 }}>{t.last_error}</Alert>}
                {missing && (
                    <Alert severity="warning" sx={{ mt: 1.5 }} data-testid="m365-missing-permissions"
                        action={canManage && t.mode === 'multi' ? <Button color="inherit" size="small" onClick={refreshPermissions}>עדכון הרשאות</Button> : undefined}>
                        הלקוח עוד לא אישר {t.missing_permissions.length} הרשאות: <span dir="ltr">{t.missing_permissions.join(', ')}</span> — החלקים האלה לא נקראים.{' '}
                        {t.mode === 'own' ? 'החיבור הוא דרך אפליקציה של הלקוח: הוסיפו את ההרשאות באפליקציה שלו (Application permissions + Grant admin consent) ולחצו «סנכרון עכשיו».'
                            : 'לחצו «עדכון הרשאות» והיכנסו עם מנהל של הלקוח.'}
                    </Alert>
                )}
            </Paper>

            <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }} variant="scrollable">
                <Tab value="overview" label="סקירה" data-testid="m365-tab-overview" />
                <Tab value="users" label={`משתמשים${s.enabled != null ? ` (${s.enabled})` : ''}`} />
                <Tab value="licenses" label={s.expiring_30 || s.in_grace ? <Box component="span" sx={{ color: 'warning.dark' }}>רישיונות ⚠</Box> : 'רישיונות'} />
                <Tab value="security" data-testid="m365-tab-security" label={s.events_high_7d || s.admins_no_mfa ? <Box component="span" sx={{ color: 'error.main' }}>אבטחה ⚠</Box> : 'אבטחה'} />
                {(t.capabilities.devices || (s.devices || 0) > 0) && <Tab value="devices" label={`מכשירים (${s.devices || 0})`} />}
                {canPush && <Tab value="priority" label="אישור לעובדים" />}<Tab value="reports" label="דוחות" /><Tab value="sync" label="סנכרון ופרטים" />
            </Tabs>
            {tab === 'overview' && <M365TenantOverview tenant={t} onTab={v => setTab(v as TabKey)} />}
            {tab === 'devices' && <M365Devices tenant={t.id} />}
            {tab === 'users' && <M365Users tenant={t.id} height={embedded ? 'calc(100vh - 520px)' : 'calc(100vh - 560px)'} />}
            {tab === 'licenses' && <M365Licenses tenant={t.id} />}
            {tab === 'security' && <M365SecurityCenter tenant={t.id} />}
            {tab === 'priority' && canPush && <PriorityPush companyId={companyId} source="m365" canWrite={canPush} />}
            {tab === 'reports' && <M365Reports tenant={t.id} />}
            {tab === 'sync' && (
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>חיבור</Typography>
                        <Table size="small"><TableBody>
                            <TableRow><TableCell>Tenant ID</TableCell><TableCell dir="ltr">{t.tenant_id}</TableCell></TableRow>
                            <TableRow><TableCell>אופן חיבור</TableCell><TableCell>{MODE[t.mode]}</TableCell></TableRow>
                            <TableRow><TableCell>חובר</TableCell><TableCell>{dt(t.connected_at)} · {t.connected_by}</TableCell></TableRow>
                            <TableRow><TableCell>הרשאות</TableCell><TableCell>{t.mode === 'demo' ? 'הדגמה' : <>
                                {t.granted_roles.map(r => <Chip key={r} size="small" label={`✓ ${r}`} color="success" variant="outlined" sx={{ m: 0.25, height: 20 }} dir="ltr" />)}
                                {t.missing_permissions.map(r => <Chip key={r} size="small" label={`✗ ${r}`} color="warning" sx={{ m: 0.25, height: 20 }} dir="ltr" />)}
                                {canManage && t.mode === 'multi' && <Box><Button size="small" startIcon={<PermIcon />} onClick={refreshPermissions} sx={{ mt: 0.5 }}>עדכון הרשאות</Button></Box>}
                            </>}</TableCell></TableRow>
                        </TableBody></Table>
                        {canSettings && <Box sx={{ mt: 1.5 }}>
                            <FormControlLabel control={<Switch checked={t.auto_sync} onChange={async e => { await api.m365TenantOptions(t.id, { auto_sync: e.target.checked, import_unlicensed: t.options.import_unlicensed ?? null, allowed_countries: t.options.allowed_countries ?? null }); load(); }} />}
                                label="סנכרון אוטומטי כל לילה" />
                            <FormControlLabel control={<Switch checked={!!t.options.import_unlicensed} onChange={async e => { await api.m365TenantOptions(t.id, { auto_sync: t.auto_sync, import_unlicensed: e.target.checked, allowed_countries: t.options.allowed_countries ?? null }); load(); }} />}
                                label="לייבא ל«עובדים» גם משתמשים ללא רישיון" />
                            <TextField size="small" fullWidth sx={{ mt: 1.5 }} label="מדינות שכניסה מהן לא נחשבת חשודה (בדיקה בפורטל בלבד)" defaultValue={(t.options.allowed_countries || []).join(', ')}
                                inputProps={{ dir: 'ltr' }} helperText="קודים בני 2 אותיות, למשל IL, CY. ריק = הרשימה הכללית («התראות במייל»). כניסה מוצלחת ממדינה אחרת תסומן כאירוע חשוד ותיכלל בהתראות. ב-Microsoft 365 לא משתנה דבר ושום כניסה לא נחסמת — חסימה לפי מדינה נעשית אצל הלקוח ב-Conditional Access. חל מהסנכרון הבא."
                                onBlur={async e => { const v = e.target.value.split(/[,\s]+/).map(x => x.trim().toUpperCase()).filter(Boolean);
                                    await api.m365TenantOptions(t.id, { auto_sync: t.auto_sync, import_unlicensed: t.options.import_unlicensed ?? null, allowed_countries: v.length ? v : null }); load(); }} />
                        </Box>}
                    </Paper>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>סנכרונים אחרונים</Typography>
                        {lastRun?.notes?.length ? (
                            <Alert severity="info" sx={{ mb: 1 }}>
                                לא נקרא בסנכרון האחרון:{lastRun.notes.map(n => <div key={n.part}>• <b>{PART[n.part] || n.part}</b> — {n.message}</div>)}
                            </Alert>
                        ) : null}
                        <Table size="small">
                            <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>מצב</TableCell><TableCell>תוצאה</TableCell></TableRow></TableHead>
                            <TableBody>{runs.map(r => {
                                const emp = (r.counts.employees || {}) as Record<string, number>;
                                return (
                                    <TableRow key={r.id}>
                                        <TableCell>{dt(r.started_at)}<Typography variant="caption" color="text.secondary" display="block">{r.trigger === 'schedule' ? 'אוטומטי' : 'ידני'}</Typography></TableCell>
                                        <TableCell><Chip size="small" label={r.status === 'ok' ? 'הצליח' : r.status === 'partial' ? 'חלקי' : r.status === 'running' ? 'רץ' : 'נכשל'}
                                            color={r.status === 'ok' ? 'success' : r.status === 'partial' ? 'warning' : r.status === 'running' ? 'info' : 'error'} variant="outlined" /></TableCell>
                                        <TableCell>{r.error || `${r.counts.users ?? 0} משתמשים · עובדים: ${emp.created || 0} חדשים, ${emp.updated || 0} עודכנו, ${emp.terminated || 0} לא פעילים`}</TableCell>
                                    </TableRow>
                                );
                            })}</TableBody>
                        </Table>
                    </Paper>
                </Box>
            )}
            <ConnectDialog open={connect} companyId={companyId} companyName={row.company} onClose={() => setConnect(false)} onDone={load} />
        </Box>
    );
};
