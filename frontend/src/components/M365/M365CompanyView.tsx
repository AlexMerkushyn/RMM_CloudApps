/**
 * Microsoft 365 of one company — in the module (/m365/companies/:id) and in «תיק לקוח» (/portfolio/:id/m365).
 * Not connected → how to connect. Connected → header (tenant, domains, status, sync), KPIs and tabs: users, licenses,
 * security, the Priority push, reports, sync & details (permissions granted, runs and what could not be read).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, FormControlLabel, Paper, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs,
    Tooltip, Typography,
} from '@mui/material';
import { CloudSync as SyncIcon, LinkOff as DisconnectIcon, Microsoft as MsIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { M365CompanyRow, M365SyncRun } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { ConnectDialog, DueChip, Kpi, TenantChip } from './m365Common';
import { M365Licenses } from './M365Licenses';
import { M365Reports } from './M365Reports';
import { M365Security } from './M365Security';
import { M365Users } from './M365Users';
import { PriorityPush } from './PriorityPush';
import { MODE, PART, ago, dt } from './m365Util';

const TABS = ['users', 'licenses', 'security', 'priority', 'reports', 'sync'] as const;
type TabKey = typeof TABS[number];

export const M365CompanyView: React.FC<{ companyId: string; embedded?: boolean }> = ({ companyId, embedded }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canSettings = checkPermission(user, 'm365.settings', 'write');
    // connect / sync / disconnect this company's tenant: the module's settings or «תיק לקוח» → Microsoft 365 (write)
    const canManage = canSettings || checkPermission(user, 'portfolio.m365', 'write');
    const canPush = checkPermission(user, 'm365.priority', 'read');
    const [params, setParams] = useSearchParams();
    const [row, setRow] = useState<M365CompanyRow | null>(null);
    const [error, setError] = useState('');
    const [connect, setConnect] = useState(false);
    const [busy, setBusy] = useState(false);
    const [runs, setRuns] = useState<M365SyncRun[]>([]);
    const tab = (TABS.includes(params.get('tab') as TabKey) ? params.get('tab') : 'users') as TabKey;
    const load = useCallback(() => api.m365ByCompany(companyId).then(r => {
        setRow(r);
        if (r.tenant) api.m365Runs(r.tenant.id).then(setRuns).catch(() => undefined);
    }).catch(e => setError(apiErrorText(e, 'שגיאה'))), [companyId]);
    useEffect(() => { load(); }, [load]);
    // a queued sync: refresh until it lands
    useEffect(() => {
        if (!row?.tenant || row.tenant.last_sync_at) return;
        const t = setInterval(load, 8000);
        return () => clearInterval(t);
    }, [row, load]);

    if (error) return <Alert severity="error">{error}</Alert>;
    if (!row) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const t = row.tenant;
    if (!t) {
        return (
            <Paper variant="outlined" sx={{ p: 3, borderRadius: 3, textAlign: 'center' }} data-testid="m365-not-connected">
                <MsIcon sx={{ fontSize: 48, color: 'text.disabled' }} />
                <Typography variant="h6" fontWeight={700} sx={{ mt: 1 }}>{row.company} עוד לא מחוברת ל-Microsoft 365</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 640, mx: 'auto', my: 1 }}>
                    אחרי החיבור הפורטל קורא (בלבד) את המשתמשים, הרישיונות ומועדי החידוש, מצב ה-2FA, מנהלים, פעילות ונפחים — מעדכן את «עובדים» של החברה,
                    ומאפשר לשלוח אנשי קשר ל-Priority באישור.
                </Typography>
                {canManage ? <Button variant="contained" startIcon={<MsIcon />} onClick={() => setConnect(true)} data-testid="m365-connect">חיבור Microsoft 365</Button>
                    : <Typography variant="caption" color="text.secondary">החיבור נעשה על ידי בעל הרשאת עריכה «תיק לקוח ← Microsoft 365 של החברה».</Typography>}
                <ConnectDialog open={connect} companyId={companyId} companyName={row.company} onClose={() => setConnect(false)} onDone={load} />
            </Paper>
        );
    }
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
        if (!window.confirm(`לנתק את ${row.company} מ-Microsoft 365? הנתונים שנקראו יימחקו מהפורטל (העובדים נשארים). ב-Microsoft לא משתנה דבר — להסרה מלאה הלקוח מוחק את האפליקציה ב-Enterprise applications.`)) return;
        try { await api.m365Disconnect(t.id); enqueueSnackbar('נותק', { variant: 'success' }); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    const setTab = (v: TabKey) => setParams(p => { const n = new URLSearchParams(p); n.set('tab', v); return n; }, { replace: true });

    return (
        <Box data-testid="m365-company">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, flexWrap: 'wrap' }}>
                    <MsIcon color="primary" sx={{ fontSize: 36 }} />
                    <Box sx={{ flex: 1, minWidth: 240 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                            <Typography variant={embedded ? 'h6' : 'h5'} fontWeight={700}>{t.display_name || row.company}</Typography>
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
                        <Button variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <SyncIcon />} onClick={sync} disabled={busy} data-testid="m365-sync">סנכרון עכשיו</Button>
                        <Tooltip title="ניתוק"><Button color="error" onClick={disconnect} sx={{ minWidth: 0 }} aria-label="ניתוק"><DisconnectIcon /></Button></Tooltip>
                    </Box>}
                </Box>
                {t.last_error && <Alert severity={t.status === 'revoked' ? 'error' : 'warning'} sx={{ mt: 1.5 }}>{t.last_error}</Alert>}
                {t.missing_permissions.length > 0 && <Alert severity="warning" sx={{ mt: 1.5 }}>הטננט לא אישר את כל ההרשאות: {t.missing_permissions.join(', ')} — חלק מהנתונים לא ייקראו. הוסיפו אותן לאפליקציה וחברו מחדש.</Alert>}
            </Paper>

            {t.last_sync_at && (
                <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)', xl: 'repeat(7, 1fr)' } }}>
                    <Kpi label="משתמשים פעילים" value={s.enabled ?? 0} sub={`${s.unlicensed || 0} ללא רישיון · ${s.shared || 0} משותפות · ${s.guests || 0} אורחים`} onClick={() => setTab('users')} />
                    <Kpi label="ללא 2FA" value={s.mfa_known ? s.mfa_missing ?? 0 : '—'} tone={s.mfa_missing ? 'error.main' : 'success.main'} sub={s.mfa_known ? `${s.mfa_protected || 0} מוגנים` : 'אין נתון'} onClick={() => setTab('security')} />
                    <Kpi label="מנהלים ללא 2FA" value={s.admins_no_mfa ?? 0} tone={s.admins_no_mfa ? 'error.main' : undefined} sub={`${s.admins || 0} מנהלים`} onClick={() => setTab('security')} />
                    <Kpi label="רישיונות" value={`${s.licenses_used ?? 0} מתוך ${s.licenses_total ?? 0}`} sub={`${s.licenses_free || 0} פנויים`} tone={s.licenses_free ? 'warning.dark' : undefined} onClick={() => setTab('licenses')} />
                    <Kpi label="חידוש / סיום קרוב" value={s.next_renewal ? <DueChip date={s.next_renewal} /> : '—'} sub={`${s.expiring_30 || 0} מנויים ב-30 יום${s.expired ? ` · ${s.expired} בבעיה` : ''}`} onClick={() => setTab('licenses')} />
                    <Kpi label="לא פעילים 30 יום" value={s.inactive_30 ?? '—'} tone={s.inactive_30 ? 'warning.dark' : undefined} sub="עם רישיון" onClick={() => setTab('users')} />
                    <Kpi label="חסומים עם רישיון" value={s.disabled_licensed ?? 0} tone={s.disabled_licensed ? 'warning.dark' : undefined} sub={`${s.mailbox_near_quota || 0} תיבות מעל 90%`} />
                </Box>
            )}

            <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }} variant="scrollable">
                <Tab value="users" label="משתמשים" /><Tab value="licenses" label="רישיונות" /><Tab value="security" label="אבטחה ו-2FA" />
                {canPush && <Tab value="priority" label="שליחה ל-Priority" />}<Tab value="reports" label="דוחות" /><Tab value="sync" label="סנכרון ופרטים" />
            </Tabs>
            {tab === 'users' && <M365Users tenant={t.id} height={embedded ? 'calc(100vh - 520px)' : 'calc(100vh - 560px)'} />}
            {tab === 'licenses' && <M365Licenses tenant={t.id} />}
            {tab === 'security' && <M365Security tenant={t.id} />}
            {tab === 'priority' && canPush && <PriorityPush companyId={companyId} canWrite={checkPermission(user, 'm365.priority', 'write')} />}
            {tab === 'reports' && <M365Reports tenant={t.id} />}
            {tab === 'sync' && (
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>חיבור</Typography>
                        <Table size="small"><TableBody>
                            <TableRow><TableCell>Tenant ID</TableCell><TableCell dir="ltr">{t.tenant_id}</TableCell></TableRow>
                            <TableRow><TableCell>אופן חיבור</TableCell><TableCell>{MODE[t.mode]}</TableCell></TableRow>
                            <TableRow><TableCell>חובר</TableCell><TableCell>{dt(t.connected_at)} · {t.connected_by}</TableCell></TableRow>
                            <TableRow><TableCell>הרשאות שאושרו</TableCell><TableCell>{t.mode === 'demo' ? 'הדגמה' : t.granted_roles.map(r => <Chip key={r} size="small" label={r} sx={{ m: 0.25, height: 20 }} dir="ltr" />)}</TableCell></TableRow>
                        </TableBody></Table>
                        {canSettings && <Box sx={{ mt: 1.5 }}>
                            <FormControlLabel control={<Switch checked={t.auto_sync} onChange={async e => { await api.m365TenantOptions(t.id, { auto_sync: e.target.checked, import_unlicensed: t.options.import_unlicensed ?? null }); load(); }} />}
                                label="סנכרון אוטומטי כל לילה" />
                            <FormControlLabel control={<Switch checked={!!t.options.import_unlicensed} onChange={async e => { await api.m365TenantOptions(t.id, { auto_sync: t.auto_sync, import_unlicensed: e.target.checked }); load(); }} />}
                                label="לייבא ל«עובדים» גם משתמשים ללא רישיון" />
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
                                        <TableCell>{r.error || `${r.counts.users ?? 0} משתמשים · עובדים: ${emp.created || 0} חדשים, ${emp.updated || 0} עודכנו, ${emp.terminated || 0} עזבו`}</TableCell>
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
