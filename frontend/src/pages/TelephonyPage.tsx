import React, { useState } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, InputAdornment, Paper, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Typography,
} from '@mui/material';
import { Phone as PhoneIcon, Search as SearchIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkAnyPermission, checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import type { TpSearchRow } from '../types/telephony';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { TpTemplatePanel } from '../components/Telephony/TpTemplate';
import { TpNumbers } from '../components/Telephony/TpNumbers';
import { TpCalls } from '../components/Telephony/TpCalls';
import { TpStatsPanel } from '../components/Telephony/TpStats';
import { TpSecurityPanel } from '../components/Telephony/TpSecurity';
import { TpRestrictionsPanel } from '../components/Telephony/TpRestrictions';
import { VoiceAiPanel } from '../components/VoiceAi/VoiceAiPanel';
import { useSettings } from '../contexts/SettingsContext';
import { apiErrorText } from '../utils/passwords';

/**
 * Telephony — the company PBX (docs/asterisc/INTEGRATION_PLAN.md): numbers and devices, calls, statistics, the M7 template, security, the search by
 * phone and «עוזר קולי». The desk-phone monitor and the PBX certificate are module settings («ניהול» → «מודולים ואינטגרציות» → «טלפוניה»; owner 2026-11-19). The portal reads the PBX through the helper; it never touches routes, trunks or the dialplan.
 */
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
        { key: 'calls', label: 'שיחות', show: canCalls },
        { key: 'stats', label: 'סטטיסטיקה', show: checkPermission(user, 'telephony.calls_all', 'read') },
        { key: 'numbers', label: 'מספרים ומכשירים', show: canView || canPhones || canAssign || canSettings || canApp },   // was «טלפונים», «שלוחות», «אפליקציה», «שיוך מספרים» and, until 2026-11-19 evening, «מצב המרכזייה»
        { key: 'template', label: 'תבנית M7', show: canTemplate },
        { key: 'security', label: 'אבטחה', show: canSettings || canRestrictions },
        { key: 'search', label: 'חיפוש לפי טלפון', show: canSearch },
        { key: 'voice', label: 'עוזר קולי', show: canVoice },
    ].filter(t => t.show);
    const [params, setParams] = useSearchParams();
    const OLD_TABS: Record<string, string> = { phones: 'numbers', lines: 'numbers', ext: 'numbers', app: 'numbers', status: 'numbers' };    // links made before 2026-11-19
    const wanted = OLD_TABS[params.get('tab') || ''] || params.get('tab');
    const tab = tabs.find(t => t.key === wanted)?.key ?? tabs[0]?.key;
    const setTab = (v: string) => setParams({ tab: v }, { replace: true });        // a tab's own parameters (?va=, ?call=) do not carry over
    if (!canView && !canSettings && !canRestrictions && !canPhones && !canAssign && !canTemplate && !canApp && !canCalls && !canVoice) return <Navigate to="/" replace />;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <PhoneIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>טלפוניה</Typography>
                    <Typography variant="body2" color="text.secondary">המרכזייה של החברה (Asterisk / FreePBX): מספרים ומכשירים, שיחות וחיפוש לפי טלפון. הפורטל מנהל במרכזייה רק את הקצאת הטלפונים — לא ניתובים, קווים או תוכנית חיוג</Typography>
                </Box>
                {canSettings && <ModuleSettingsLink module="telephony" />}
            </Box>
            <Tabs value={tab} onChange={(_e, v) => setTab(v)} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.key} value={t.key} label={t.label} data-testid={`tp-tab-${t.key}`} />)}
            </Tabs>
            {tab === 'numbers' && <TpNumbers perms={{ phonesRead: canPhones, phonesWrite: checkPermission(user, 'telephony.phones', 'write'), assign: canAssign,
                                                       settingsRead: canSettings, settingsWrite: canWrite, app: canApp, view: canView }} />}
            {tab === 'calls' && <TpCalls canAll={checkPermission(user, 'telephony.calls_all', 'read')} canWrite={checkPermission(user, 'telephony.calls_all', 'write')} canSimulate={canWrite} />}
            {tab === 'stats' && <TpStatsPanel canCompany={checkPermission(user, 'portfolio.home', 'read')} />}
            {tab === 'template' && <TpTemplatePanel canWrite={checkPermission(user, 'telephony.template', 'write')} />}
            {tab === 'security' && <Box sx={{ display: 'grid', gap: 2 }}>{canSettings && <TpSecurityPanel canWrite={canWrite} />}{canRestrictions && <TpRestrictionsPanel canWrite={checkPermission(user, 'telephony.restrictions', 'write')} />}</Box>}
            {tab === 'search' && <SearchTab />}
            {tab === 'voice' && <VoiceAiPanel />}
        </Box>
    );
};

export default TelephonyPage;
