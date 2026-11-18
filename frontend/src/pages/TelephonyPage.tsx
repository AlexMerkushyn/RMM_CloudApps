import React, { useCallback, useEffect, useState } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import {
    Alert, Autocomplete, Box, Button, Card, CardContent, Chip, CircularProgress, InputAdornment, Paper, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Typography,
} from '@mui/material';
import { Phone as PhoneIcon, Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkAnyPermission, checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import type { TpExtension, TpMonitor, TpSearchRow, TpStatus, TpUser } from '../types/telephony';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { TpLinesPanel } from '../components/Telephony/TpLines';
import { TpPhones } from '../components/Telephony/TpPhones';
import { TpTemplatePanel } from '../components/Telephony/TpTemplate';
import { TpApp } from '../components/Telephony/TpApp';
import { TpCalls } from '../components/Telephony/TpCalls';
import { TpStatsPanel } from '../components/Telephony/TpStats';
import { TpCertCard } from '../components/Telephony/TpCert';
import { TpMonitorCard } from '../components/Telephony/TpMonitor';
import { TpSecurityPanel } from '../components/Telephony/TpSecurity';
import { TpRestrictionsPanel } from '../components/Telephony/TpRestrictions';
import { VoiceAiPanel } from '../components/VoiceAi/VoiceAiPanel';
import { useSettings } from '../contexts/SettingsContext';
import { apiErrorText } from '../utils/passwords';

/**
 * Telephony — the company PBX (docs/asterisc/INTEGRATION_PLAN.md). Stage 1: the PBX state, the internal numbers of the portal users and
 * the search by phone. The portal reads the PBX through the helper; it never touches routes, trunks or the dialplan.
 */
const daysLeft = (iso?: string) => (iso ? Math.floor((new Date(iso).getTime() - Date.now()) / 86_400_000) : null);
const when = (v: string | null | undefined) => (v ? new Date(v).toLocaleString('he-IL') : '—');

const Stat: React.FC<{ label: string; value: React.ReactNode; tone?: string }> = ({ label, value, tone }) => (
    <Card variant="outlined" sx={{ borderRadius: 3 }}><CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
        <Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="h5" fontWeight={700} color={tone}>{value}</Typography>
    </CardContent></Card>
);

const StatusTab: React.FC<{ canCertWrite: boolean }> = ({ canCertWrite }) => {
    const [st, setSt] = useState<TpStatus | null>(null);
    const [exts, setExts] = useState<TpExtension[]>([]);
    const [mon, setMon] = useState<TpMonitor | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const load = useCallback(async () => {
        setBusy(true);
        try { const [a, b, c] = await Promise.all([api.tpStatus(), api.tpExtensions(), api.tpMonitor()]); setSt(a); setExts(b); setMon(c); setError(''); }
        catch (e) { setError(apiErrorText(e, 'לא ניתן לקרוא את מצב המרכזייה')); } finally { setBusy(false); }
    }, []);
    useEffect(() => { load(); }, [load]);
    const regs = new Map((st?.registrations || []).map(r => [r.ext, r.contacts]));
    const monBy = new Map((mon?.items || []).map(i => [i.ext, i]));
    const left = daysLeft(st?.cert?.not_after);
    return (
        <Box>
            {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
            {st?.demo && <Alert severity="warning" sx={{ mb: 2 }}>מצב הדגמה — הנתונים מדומים.</Alert>}
            {st && <TpCertCard canWrite={canCertWrite} />}
            {mon && <TpMonitorCard m={mon} canWrite={canCertWrite} onSaved={setMon} />}
            {st && <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                <Stat label="קבצי הגדרות לטלפונים" value={st.files ?? '—'} />
                <Stat label="טלפונים לא מוכרים (24 שעות)" value={st.unknown_macs?.length ?? 0} tone={st.unknown_macs?.length ? 'warning.dark' : undefined} />
                <Stat label="תעודת SSL — ימים לתפוגה" value={left ?? '—'} tone={left !== null && left < 14 ? 'error.main' : left !== null && left < 30 ? 'warning.dark' : undefined} />
                <Stat label="גרסת helper" value={st.helper_version} />
            </Box>}
            <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Typography fontWeight={600} sx={{ flexGrow: 1 }}>מספרים פנימיים</Typography>
                <Button size="small" startIcon={busy ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={load} disabled={busy}>רענון</Button>
            </Box>
            <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>מספר</TableCell><TableCell>שם במרכזייה</TableCell><TableCell>משתמש בפורטל</TableCell><TableCell>מכשירים רשומים</TableCell><TableCell>נראה רשום לאחרונה</TableCell></TableRow></TableHead>
                    <TableBody>
                        {exts.map(e => {
                            const c = regs.get(e.ext) || [];
                            return (
                                <TableRow key={e.ext} data-testid={`tp-ext-${e.ext}`}>
                                    <TableCell>{e.ext}</TableCell><TableCell>{e.name}</TableCell>
                                    <TableCell>{e.user ? (e.user.full_name || e.user.username) : <Typography variant="body2" color="text.secondary">—</Typography>}</TableCell>
                                    <TableCell>{c.length ? <Chip size="small" color="success" label={`${c.length} מחובר`} /> : <Chip size="small" variant="outlined" label="לא רשום" />}</TableCell>
                                    <TableCell>{c.length ? 'עכשיו' : when(monBy.get(e.ext)?.last_registered_at)}</TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </Paper>
        </Box>
    );
};

const ExtensionsTab: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [users, setUsers] = useState<TpUser[]>([]);
    const [exts, setExts] = useState<TpExtension[]>([]);
    const load = useCallback(async () => {
        try { setUsers(await api.tpUsers()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון משתמשים'), { variant: 'error' }); }
        try { setExts(await api.tpExtensions()); } catch { setExts([]); }          // the list of the PBX is a suggestion, the number can be typed
    }, [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const save = async (u: TpUser, value: string | null) => {
        const ext = (value || '').trim() || null;
        if (ext === u.pbx_extension) return;
        try { await api.tpSetExtension(u.id, ext); enqueueSnackbar('נשמר', { variant: 'success' }); await load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); await load(); }
    };
    return (
        <Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>כל משתמש בפורטל יכול להיות משויך למספר פנימי אחד במרכזייה (ולמספר — משתמש אחד). השיוך משמש ל-QR של Linphone ולכרטיס הטכנאי.</Typography>
            <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>משתמש</TableCell><TableCell>שם</TableCell><TableCell sx={{ width: 260 }}>מספר פנימי</TableCell></TableRow></TableHead>
                    <TableBody>
                        {users.map(u => (
                            <TableRow key={u.id}>
                                <TableCell>{u.username}</TableCell><TableCell>{u.full_name}</TableCell>
                                <TableCell>
                                    <Autocomplete freeSolo size="small" disabled={!canWrite} options={exts.map(e => e.ext)} value={u.pbx_extension || ''} key={`${u.id}-${u.pbx_extension}`}
                                        getOptionLabel={o => { const n = exts.find(e => e.ext === o)?.name; return n ? `${o} — ${n}` : String(o); }}
                                        onChange={(_e, v) => save(u, v)} onBlur={e => save(u, (e.target as HTMLInputElement).value.split(' ')[0])}
                                        renderInput={p => <TextField {...p} placeholder="—" slotProps={{ htmlInput: { ...p.inputProps, dir: 'ltr', 'data-testid': `tp-user-${u.username}` } }} />} />
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Paper>
        </Box>
    );
};

const SearchTab: React.FC = () => {
    const [q, setQ] = useState('');
    const [rows, setRows] = useState<TpSearchRow[] | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const run = async (e?: React.FormEvent) => {
        e?.preventDefault();
        setBusy(true);
        try { setRows(await api.tpSearch(q)); setError(''); }
        catch (err) { setRows(null); setError(apiErrorText(err, 'החיפוש נכשל')); } finally { setBusy(false); }
    };
    return (
        <Box>
            <Box component="form" onSubmit={run} sx={{ display: 'flex', gap: 1, mb: 2, maxWidth: 520 }}>
                <TextField fullWidth size="small" value={q} onChange={e => setQ(e.target.value)} placeholder="מספר טלפון בכל פורמט, למשל 050-123-4567 או +972501234567" autoFocus
                    slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': 'tp-search-input' }, input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }} />
                <Button type="submit" variant="contained" disabled={busy || !q.trim()} data-testid="tp-search-go">חיפוש</Button>
            </Box>
            {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}
            {rows && !rows.length && <Alert severity="info">לא נמצא עובד עם המספר הזה (הכרטיסיה מחפשת בטלפון הנייד ובטלפון העבודה של «עובדים»).</Alert>}
            {rows && rows.length > 0 && <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>שם</TableCell><TableCell>תפקיד</TableCell><TableCell>חברה</TableCell><TableCell>נייד</TableCell><TableCell>טלפון עבודה</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>
                        {rows.map(r => (
                            <TableRow key={r.employee_id} data-testid="tp-search-row">
                                <TableCell>{r.full_name}{!r.active && <Chip size="small" label="לא פעיל" sx={{ ml: 1 }} />}</TableCell>
                                <TableCell>{r.position}</TableCell>
                                <TableCell>{r.company_name}</TableCell>
                                <TableCell dir="ltr" sx={{ textAlign: 'right', fontWeight: r.matched.includes('mobile_phone') ? 700 : 400 }}>{r.mobile_phone}</TableCell>
                                <TableCell dir="ltr" sx={{ textAlign: 'right', fontWeight: r.matched.includes('work_phone') ? 700 : 400 }}>{r.work_phone}</TableCell>
                                <TableCell><Button size="small" component={Link} to={`/portfolio/${r.company_id}/employees`}>פתח תיק לקוח</Button></TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Paper>}
        </Box>
    );
};

const TelephonyPage: React.FC = () => {
    const { user } = useAuth();
    const canView = checkPermission(user, 'telephony.view', 'read');
    const canSettings = checkPermission(user, 'telephony.settings', 'read');
    const canWrite = checkPermission(user, 'telephony.settings', 'write');
    const canRestrictions = checkPermission(user, 'telephony.restrictions', 'read');
    const canSearch = canView && checkPermission(user, 'portfolio.employees', 'read');
    const canPhones = checkPermission(user, 'telephony.phones', 'read');
    const canAssign = checkPermission(user, 'telephony.assign', 'write');
    const canTemplate = checkPermission(user, 'telephony.template', 'read');
    const canCalls = checkAnyPermission(user, ['telephony.calls_own', 'telephony.calls_all'], 'read');
    const canApp = checkPermission(user, 'telephony.provision_own', 'write') || checkPermission(user, 'telephony.provision_any', 'write');
    const { isModuleEnabled } = useSettings();
    const canVoice = isModuleEnabled('voice_ai') && checkAnyPermission(user, ['voice_ai.calls', 'voice_ai.settings'], 'read');   // «עוזר קולי» — a tab here, not a menu item
    const tabs = [
        { key: 'status', label: 'מצב המרכזייה', show: canView },
        { key: 'calls', label: 'שיחות', show: canCalls },
        { key: 'stats', label: 'סטטיסטיקה', show: checkPermission(user, 'telephony.calls_all', 'read') },
        { key: 'phones', label: 'טלפונים', show: canPhones || canAssign },
        { key: 'lines', label: 'שלוחות', show: canPhones },
        { key: 'template', label: 'תבנית M7', show: canTemplate },
        { key: 'app', label: 'אפליקציה', show: canApp },
        { key: 'security', label: 'אבטחה', show: canSettings || canRestrictions },
        { key: 'ext', label: 'שיוך מספרים', show: canSettings },
        { key: 'search', label: 'חיפוש לפי טלפון', show: canSearch },
        { key: 'voice', label: 'עוזר קולי', show: canVoice },
    ].filter(t => t.show);
    const [params, setParams] = useSearchParams();
    const wanted = params.get('tab');
    const tab = tabs.find(t => t.key === wanted)?.key ?? tabs[0]?.key;
    const setTab = (v: string) => setParams({ tab: v }, { replace: true });        // a tab's own parameters (?va=, ?call=) do not carry over
    if (!canView && !canSettings && !canRestrictions && !canPhones && !canAssign && !canTemplate && !canApp && !canCalls && !canVoice) return <Navigate to="/" replace />;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <PhoneIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>טלפוניה</Typography>
                    <Typography variant="body2" color="text.secondary">המרכזייה של החברה (Asterisk / FreePBX): מצב, מספרים פנימיים וחיפוש לפי טלפון. הפורטל מנהל במרכזייה רק את הקצאת הטלפונים — לא ניתובים, קווים או תוכנית חיוג</Typography>
                </Box>
                {canSettings && <ModuleSettingsLink module="telephony" />}
            </Box>
            <Tabs value={tab} onChange={(_e, v) => setTab(v)} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.key} value={t.key} label={t.label} data-testid={`tp-tab-${t.key}`} />)}
            </Tabs>
            {tab === 'status' && <StatusTab canCertWrite={canWrite} />}
            {tab === 'phones' && <TpPhones canRead={canPhones} canWrite={checkPermission(user, 'telephony.phones', 'write')} canAssign={canAssign} />}
            {tab === 'lines' && <TpLinesPanel />}
            {tab === 'calls' && <TpCalls canAll={checkPermission(user, 'telephony.calls_all', 'read')} canWrite={checkPermission(user, 'telephony.calls_all', 'write')} canSimulate={canWrite} />}
            {tab === 'stats' && <TpStatsPanel canCompany={checkPermission(user, 'portfolio.home', 'read')} />}
            {tab === 'app' && <TpApp />}
            {tab === 'template' && <TpTemplatePanel canWrite={checkPermission(user, 'telephony.template', 'write')} />}
            {tab === 'security' && <Box sx={{ display: 'grid', gap: 2 }}>{canSettings && <TpSecurityPanel canWrite={canWrite} />}{canRestrictions && <TpRestrictionsPanel canWrite={checkPermission(user, 'telephony.restrictions', 'write')} />}</Box>}
            {tab === 'ext' && <ExtensionsTab canWrite={canWrite} />}
            {tab === 'search' && <SearchTab />}
            {tab === 'voice' && <VoiceAiPanel />}
        </Box>
    );
};

export default TelephonyPage;
