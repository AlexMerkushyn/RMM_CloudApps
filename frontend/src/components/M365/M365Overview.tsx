/**
 * «סקירה» of all connected customers and «חברות» (every company: connected or not, with the connect button).
 */
import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, InputAdornment, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField,
    ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { Microsoft as MsIcon, Search as SearchIcon, WarningAmber as WarnIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { M365CompanyRow, M365Overview as Ov } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { ConnectDialog, DueChip, Kpi, MfaChip, TenantChip, UsageBar } from './m365Common';
import { MfaBar } from './M365Security';
import { MODE, ago, scoreColor } from './m365Util';
import { M365Events } from './M365Events';

export const M365OverviewTab: React.FC = () => {
    const navigate = useNavigate();
    const { user } = useAuth();
    const [d, setD] = useState<Ov | null>(null);
    const [error, setError] = useState('');
    useEffect(() => { api.m365Overview().then(setD).catch(e => setError(apiErrorText(e, 'שגיאה'))); }, []);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const t = d.totals;
    const go = (companyId: string, tab = 'overview') => navigate(`/m365/companies/${companyId}?tab=${tab}`);
    if (!d.tenants.length) {
        return (
            <Paper variant="outlined" sx={{ p: 4, borderRadius: 3, textAlign: 'center' }}>
                <MsIcon sx={{ fontSize: 56, color: 'primary.main' }} />
                <Typography variant="h5" fontWeight={700} sx={{ mt: 1 }}>אין עדיין לקוחות מחוברים</Typography>
                <Typography color="text.secondary" sx={{ my: 1.5, maxWidth: 680, mx: 'auto' }}>
                    {d.app.configured ? 'האפליקציה של הפורטל מוגדרת. עכשיו מחברים לקוחות: «חברות» ← «חיבור», ומאשרים בכניסה עם מנהל של הלקוח.'
                        : 'שלב 1: רושמים אפליקציה אחת ב-Microsoft Entra של CloudApps (מדריך צעד-אחר-צעד ב«ניהול» ← «מודולים» ← Microsoft 365). שלב 2: מחברים כל לקוח בלחיצה ובאישור מנהל.'}
                </Typography>
                <Box sx={{ display: 'flex', gap: 1, justifyContent: 'center' }}>
                    {!d.app.configured && checkPermission(user, 'm365.settings', 'read') && <Button variant="contained" onClick={() => navigate('/m365/settings')}>להגדרת האפליקציה</Button>}
                    <Button variant={d.app.configured ? 'contained' : 'outlined'} onClick={() => navigate('/m365/companies')}>לרשימת החברות</Button>
                </Box>
            </Paper>
        );
    }
    return (
        <Box>
            {d.app.secret_days_left !== null && d.app.secret_days_left <= 30 && (
                <Alert severity={d.app.secret_days_left <= 7 ? 'error' : 'warning'} sx={{ mb: 2 }}>
                    תוקף ה-Client secret של אפליקציית הפורטל מסתיים בעוד {d.app.secret_days_left} ימים — צרו secret חדש ב-Entra ועדכנו ב«ניהול» ← «מודולים» ← Microsoft 365, אחרת הסנכרון ייעצר אצל כל הלקוחות.
                </Alert>
            )}
            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)', xl: 'repeat(8, 1fr)' } }}>
                <Kpi label="לקוחות מחוברים" value={t.tenants} sub={t.problems ? `${t.problems} עם בעיה` : 'כולם תקינים'} tone={t.problems ? 'warning.dark' : undefined} onClick={() => navigate('/m365/companies')} />
                <Kpi label="משתמשים פעילים" value={t.enabled} sub={`${t.guests} אורחים · ${t.shared} משותפות`} onClick={() => navigate('/m365/users')} />
                <Kpi label="ללא 2FA" value={t.mfa_missing} tone={t.mfa_missing ? 'error.main' : 'success.main'} onClick={() => navigate('/m365/users?quick=nomfa')} testid="m365-kpi-nomfa" />
                <Kpi label="מנהלים ללא 2FA" value={t.admins_no_mfa} tone={t.admins_no_mfa ? 'error.main' : undefined} sub={`${t.admins} מנהלים`} onClick={() => navigate('/m365/security')} />
                <Kpi label="רישיונות בשימוש" value={`${t.licenses_used} מתוך ${t.licenses_total}`} onClick={() => navigate('/m365/licenses')} />
                <Kpi label="רישיונות פנויים" value={t.licenses_free} tone={t.licenses_free ? 'warning.dark' : undefined} sub="נרכשו ולא בשימוש" onClick={() => navigate('/m365/licenses')} />
                <Kpi label="מנויים ב-30 יום" value={t.expiring_30} tone={t.expiring_30 ? 'warning.dark' : undefined} sub={t.expired ? `${t.expired} פג תוקף / חסד` : 'חידוש או סיום'} onClick={() => navigate('/m365/licenses')} />
                <Kpi label="לא פעילים 30 יום" value={t.inactive_30} sub={`${t.disabled_licensed} חסומים עם רישיון`} onClick={() => navigate('/m365/users?quick=inactive')} />
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', xl: '3fr 2fr' } }}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, overflow: 'auto' }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>לקוחות</Typography>
                    <Table size="small" data-testid="m365-overview-tenants">
                        <TableHead><TableRow>
                            <TableCell>חברה</TableCell><TableCell>ציון</TableCell><TableCell>מצב</TableCell><TableCell>משתמשים</TableCell><TableCell sx={{ minWidth: 200 }}>2FA</TableCell>
                            <TableCell>אירועים חשודים (7 ימים)</TableCell>
                            <TableCell sx={{ minWidth: 140 }}>רישיונות</TableCell><TableCell>חידוש קרוב</TableCell><TableCell>סנכרון</TableCell>
                        </TableRow></TableHead>
                        <TableBody>
                            {d.tenants.map(x => {
                                const s = x.summary;
                                return (
                                    <TableRow key={x.id} hover sx={{ cursor: 'pointer' }} onClick={() => go(x.company_id)}>
                                        <TableCell><Typography variant="body2" fontWeight={600}>{x.company}</Typography>
                                            <Typography variant="caption" color="text.secondary">{x.display_name}{x.mode !== 'multi' ? ` · ${MODE[x.mode]}` : ''}</Typography></TableCell>
                                        <TableCell>{s.health ? <Tooltip title={`${s.health.grade} — לפי הממצאים`}><Chip size="small" label={s.health.score}
                                            sx={{ fontWeight: 700, color: '#fff', bgcolor: scoreColor(s.health.score) }} /></Tooltip> : '—'}</TableCell>
                                        <TableCell><TenantChip status={x.status} error={x.last_error} /></TableCell>
                                        <TableCell>{s.enabled ?? '—'}</TableCell>
                                        <TableCell>{s.mfa_known ? <MfaBar protectedN={s.mfa_protected || 0} registered={Math.max(0, (s.enabled || 0) - (s.mfa_protected || 0) - (s.mfa_missing || 0) - (s.mfa_unknown || 0))} missing={s.mfa_missing || 0} unknown={s.mfa_unknown || 0} /> : '—'}</TableCell>
                                        <TableCell onClick={e => { e.stopPropagation(); go(x.company_id, 'security'); }}>{s.events_7d == null ? '—'
                                            : s.events_high_7d ? <Chip size="small" color="error" label={`${s.events_7d} · ${s.events_high_7d} גבוהים`} /> : s.events_7d}</TableCell>
                                        <TableCell>{s.licenses_total ? <UsageBar used={s.licenses_used || 0} total={s.licenses_total} /> : '—'}</TableCell>
                                        <TableCell>{s.next_renewal ? <DueChip date={s.next_renewal} /> : '—'}</TableCell>
                                        <TableCell>{x.last_sync_at ? ago(x.last_sync_at) : '—'}</TableCell>
                                    </TableRow>
                                );
                            })}
                        </TableBody>
                    </Table>
                </Paper>
                <Box sx={{ display: 'grid', gap: 2, alignContent: 'start' }}>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="m365-recent-events">
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>אירועי אבטחה אחרונים (בכל הלקוחות)</Typography>
                        <M365Events days={7} compact />
                        <Button size="small" sx={{ mt: 1 }} onClick={() => navigate('/m365/events')}>לכל האירועים</Button>
                    </Paper>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>2FA בכל הלקוחות</Typography>
                        <MfaBar protectedN={d.mfa.protected || 0} registered={d.mfa.registered || 0} missing={d.mfa.missing || 0} unknown={d.mfa.unknown || 0} />
                    </Paper>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="m365-expiring">
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>מנויים שמתחדשים / מסתיימים (60 יום)</Typography>
                        {d.expiring.length ? d.expiring.slice(0, 12).map((e, i) => (
                            <Box key={i} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.5, cursor: 'pointer' }} onClick={() => go(e.company_id, 'licenses')}>
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography variant="body2" noWrap>{e.product} · {e.total} רישיונות{e.trial ? ' · ניסיון' : ''}</Typography>
                                    <Typography variant="caption" color="text.secondary">{e.company}{e.status !== 'Enabled' ? ` · ${e.status_he}` : ''}</Typography>
                                </Box>
                                <DueChip date={e.date} status={e.status} trial={e.trial} />
                            </Box>
                        )) : <Typography variant="body2" color="text.secondary">אין חידושים קרובים</Typography>}
                    </Paper>
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700} gutterBottom><WarnIcon sx={{ fontSize: 18, verticalAlign: 'middle', color: d.admins_no_mfa.length ? 'error.main' : 'text.disabled' }} /> מנהלים ללא 2FA</Typography>
                        {d.admins_no_mfa.length ? d.admins_no_mfa.slice(0, 12).map(u => (
                            <Box key={u.id} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.5, cursor: 'pointer' }} onClick={() => go(u.company_id, 'security')}>
                                <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="body2" noWrap>{u.name}</Typography>
                                    <Typography variant="caption" color="text.secondary">{u.company} · {u.admin_roles.join(', ')}</Typography></Box>
                                <MfaChip mfa={u.mfa} />
                            </Box>
                        )) : <Typography variant="body2" color="text.secondary">לכל המנהלים יש 2FA 👍</Typography>}
                    </Paper>
                    {d.products.length > 0 && (
                        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                            <Typography variant="subtitle1" fontWeight={700} gutterBottom>רישיונות לפי מוצר</Typography>
                            {d.products.slice(0, 10).map(p => (
                                <Box key={p.product} sx={{ py: 0.5 }}>
                                    <Typography variant="body2" noWrap>{p.product} <Typography component="span" variant="caption" color="text.secondary">· {p.companies} לקוחות</Typography></Typography>
                                    <UsageBar used={p.used} total={p.total} />
                                </Box>
                            ))}
                        </Paper>
                    )}
                </Box>
            </Box>
        </Box>
    );
};

export const M365CompaniesTab: React.FC = () => {
    const navigate = useNavigate();
    const { user } = useAuth();
    const canConnect = checkPermission(user, 'm365.settings', 'write');
    const [rows, setRows] = useState<M365CompanyRow[] | null>(null);
    const [error, setError] = useState('');
    const [q, setQ] = useState('');
    const [filter, setFilter] = useState<'all' | 'connected' | 'not'>('all');
    const [connect, setConnect] = useState<M365CompanyRow | null>(null);
    const load = () => api.m365Tenants().then(setRows).catch(e => setError(apiErrorText(e, 'שגיאה')));
    useEffect(() => { load(); }, []);
    const shown = useMemo(() => (rows || []).filter(r => (filter === 'all' || (filter === 'connected') === !!r.tenant)
        && (!q.trim() || `${r.company} ${r.tenant?.display_name || ''} ${r.tenant?.default_domain || ''} ${r.custname || ''}`.toLowerCase().includes(q.trim().toLowerCase()))), [rows, q, filter]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!rows) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                <TextField size="small" placeholder="חיפוש חברה, דומיין או מספר לקוח…" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 260 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <ToggleButtonGroup size="small" exclusive value={filter} onChange={(_, v) => v && setFilter(v)}>
                    <ToggleButton value="all">הכול ({rows.length})</ToggleButton>
                    <ToggleButton value="connected">מחוברות ({rows.filter(r => r.tenant).length})</ToggleButton>
                    <ToggleButton value="not">לא מחוברות ({rows.filter(r => !r.tenant).length})</ToggleButton>
                </ToggleButtonGroup>
            </Box>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small" data-testid="m365-companies">
                    <TableHead><TableRow>
                        <TableCell>חברה</TableCell><TableCell>מספר לקוח Priority</TableCell><TableCell>Microsoft 365</TableCell><TableCell>משתמשים</TableCell>
                        <TableCell>ללא 2FA</TableCell><TableCell>סנכרון</TableCell><TableCell />
                    </TableRow></TableHead>
                    <TableBody>
                        {shown.map(r => (
                            <TableRow key={r.company_id} hover sx={{ cursor: r.tenant ? 'pointer' : 'default' }} onClick={() => r.tenant && navigate(`/m365/companies/${r.company_id}`)}>
                                <TableCell><Typography variant="body2" fontWeight={600}>{r.company}</Typography></TableCell>
                                <TableCell>{r.custname || <Tooltip title="ממלאים בדף הבית של החברה ← מידע כללי"><Typography variant="caption" color="text.secondary">לא הוגדר</Typography></Tooltip>}</TableCell>
                                <TableCell>{r.tenant ? <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><TenantChip status={r.tenant.status} error={r.tenant.last_error} />
                                    <Typography variant="caption" color="text.secondary" dir="ltr">{r.tenant.default_domain}</Typography>
                                    {r.tenants.length > 1 && <Tooltip title={r.tenants.map(t => t.label || t.display_name || t.default_domain).join(' · ')}><Chip size="small" variant="outlined" label={`${r.tenants.length} חשבונות`} data-testid="m365-accounts-chip" /></Tooltip>}</Box> : <Chip size="small" label="לא מחובר" variant="outlined" />}</TableCell>
                                <TableCell>{r.tenant?.summary.enabled ?? '—'}</TableCell>
                                <TableCell>{r.tenant?.summary.mfa_known ? (r.tenant.summary.mfa_missing ? <Chip size="small" color="error" label={r.tenant.summary.mfa_missing} /> : 0) : '—'}</TableCell>
                                <TableCell>{r.tenant?.last_sync_at ? ago(r.tenant.last_sync_at) : '—'}</TableCell>
                                <TableCell align="left">{!r.tenant && canConnect && <Button size="small" variant="outlined" startIcon={<MsIcon />}
                                    onClick={e => { e.stopPropagation(); setConnect(r); }} data-testid="m365-connect-row">חיבור</Button>}</TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Paper>
            {connect && <ConnectDialog open companyId={connect.company_id} companyName={connect.company} onClose={() => setConnect(null)} onDone={load} />}
        </Box>
    );
};
