/**
 * Acronis Cyber Protect Cloud — read-only integration (docs/acronis/). Stage 1: connection, tenant tree,
 * API explorer (Creator, GET only) and the log of every request sent to Acronis.
 * Nothing is ever changed in Acronis: the backend client sends only GET (+ the token request).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, FormControlLabel, IconButton, InputAdornment, MenuItem, Paper, Switch, Tab, Table,
    TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    ArrowForward as BackIcon, Business as CustomerIcon, ChevronLeft as ClosedIcon, ExpandMore as OpenIcon, FactCheck as TestIcon, Folder as FolderIcon,
    Handshake as PartnerIcon, Lock as LockIcon, Refresh as RefreshIcon, Shield as BrandIcon, AccountTree as UnitIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type AcrConnection, type AcrRequest, type AcrTenant } from '../api/client';
import type { AcrSyncRun } from '../types/acronis';
import { AcrCustomersTab, AcrOverviewTab } from '../components/Acronis/AcrMonitor';
import { AlertsFeed, DevicesTable } from '../components/Acronis/AcrTables';
import { AcrReportsTab } from '../components/Acronis/AcrReports';
import { AcrBillingTab } from '../components/Acronis/AcrBilling';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { apiErrorText } from '../utils/passwords';

const KIND: Record<string, { label: string; icon: React.ReactElement }> = {
    root: { label: 'Root', icon: <BrandIcon fontSize="small" /> },
    partner: { label: 'שותף', icon: <PartnerIcon fontSize="small" color="primary" /> },
    folder: { label: 'תיקייה', icon: <FolderIcon fontSize="small" sx={{ color: '#f2b84b' }} /> },
    customer: { label: 'לקוח', icon: <CustomerIcon fontSize="small" color="success" /> },
    unit: { label: 'יחידה', icon: <UnitIcon fontSize="small" color="action" /> },
};
const fmt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

const TenantNode: React.FC<{ t: AcrTenant; depth: number; connection?: number }> = ({ t, depth, connection }) => {
    const [open, setOpen] = useState(false);
    const [kids, setKids] = useState<AcrTenant[] | null>(null);
    const [err, setErr] = useState('');
    const canOpen = t.kind !== 'unit';
    const toggle = async () => {
        if (!canOpen) return;
        if (!open && kids === null) {
            try { setKids((await api.acrTenants(t.id, connection)).items); } catch (e) { setErr(apiErrorText(e, 'שגיאה')); setKids([]); }
        }
        setOpen(!open);
    };
    const k = KIND[t.kind] || { label: t.kind, icon: <CustomerIcon fontSize="small" /> };
    return (
        <Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.5, pr: depth * 3, cursor: canOpen ? 'pointer' : 'default',
                borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }} onClick={toggle} data-testid="acr-tenant">
                <Box sx={{ width: 24, display: 'flex' }}>{canOpen && (open ? <OpenIcon fontSize="small" /> : <ClosedIcon fontSize="small" />)}</Box>
                {k.icon}
                <Typography variant="body2" fontWeight={500} sx={{ opacity: t.enabled === false ? 0.5 : 1 }}>{t.name}</Typography>
                <Chip size="small" label={k.label} variant="outlined" sx={{ height: 20 }} />
                {t.enabled === false && <Chip size="small" label="מושבת" sx={{ height: 20 }} />}
                {t.customer_type && <Typography variant="caption" color="text.secondary">{t.customer_type}</Typography>}
            </Box>
            <Collapse in={open} unmountOnExit>
                {err && <Alert severity="error" sx={{ my: 0.5 }}>{err}</Alert>}
                {kids === null ? <CircularProgress size={16} sx={{ m: 1 }} /> : kids.length === 0 && !err
                    ? <Typography variant="caption" color="text.secondary" sx={{ pr: (depth + 1) * 3 + 4 }}>אין תתי-חשבונות</Typography>
                    : kids.map(c => <TenantNode key={c.id} t={c} depth={depth + 1} connection={connection} />)}
            </Collapse>
        </Box>
    );
};

/** One Acronis connection (an API client of one account / data center): settings, check, tenant tree, delete. */
const ConnectionCard: React.FC<{ conn: AcrConnection | null; canWrite: boolean; onChanged: () => void; onLog: () => void; first: boolean }> = ({ conn, canWrite, onChanged, onLog, first }) => {
    const { enqueueSnackbar } = useSnackbar();
    const isNew = !conn;
    const [form, setForm] = useState({ name: conn?.name || '', enabled: conn?.enabled ?? true, datacenter_url: conn?.datacenter_url || '', client_id: conn?.client_id || '', client_secret: '' });
    const [busy, setBusy] = useState('');
    const [check, setCheck] = useState<{ ok: boolean; message: string; details: string[] } | null>(null);
    const [roots, setRoots] = useState<AcrTenant[] | null>(null);
    const [treeErr, setTreeErr] = useState('');
    const s = conn;
    const dirty = !s || form.name !== (s.name || '') || form.enabled !== s.enabled || form.datacenter_url !== (s.datacenter_url || '') || form.client_id !== (s.client_id || '') || !!form.client_secret;

    const save = async () => {
        setBusy('save');
        try {
            if (isNew) await api.acrConnCreate(form); else await api.acrConnSave(s!.id, form);
            enqueueSnackbar('נשמר', { variant: 'success' });
            onChanged();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const test = async () => {
        if (!s) return;
        setBusy('test');
        setCheck(null);
        try {
            setCheck(await api.acrConnTest(s.id, dirty ? form : undefined));
            if (!dirty) onChanged();
        } catch (e) { setCheck({ ok: false, message: apiErrorText(e, 'הבדיקה נכשלה'), details: [] }); } finally { setBusy(''); onLog(); }
    };
    const remove = async () => {
        if (!s || !window.confirm(`למחוק את החיבור «${s.name}»? הנתונים שנקראו דרכו יימחקו מהפורטל. ב-Acronis לא משתנה דבר.`)) return;
        try { await api.acrConnDelete(s.id); enqueueSnackbar('החיבור נמחק', { variant: 'success' }); onChanged(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); }
    };
    const loadTree = async () => {
        if (!s) return;
        setTreeErr('');
        setRoots(null);
        try { setRoots((await api.acrTenants(undefined, s.id)).items); } catch (e) { setTreeErr(apiErrorText(e, 'שגיאה')); setRoots([]); } finally { onLog(); }
    };

    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5, mb: 2.5, borderColor: isNew ? 'primary.main' : undefined }} data-testid="acr-connection">
            <Box sx={{ display: 'flex', alignItems: 'center', mb: 2, gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>{isNew ? 'חיבור חדש' : s!.name}</Typography>
                {s && <Chip size="small" variant="outlined" label={`${s.customers} לקוחות · ${s.devices} מכשירים`} />}
                {s && s.last_check_ok !== null && <Chip color={s.last_check_ok ? 'success' : 'error'} label={s.last_check_ok ? `מחובר · ${fmt(s.last_check_at)}` : 'הבדיקה האחרונה נכשלה'} />}
                <FormControlLabel disabled={!canWrite} control={<Switch checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} />} label={form.enabled ? 'פעיל' : 'כבוי'} />
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr', xl: 'repeat(4, 1fr)' } }}>
                <TextField size="small" label="שם החיבור" value={form.name} disabled={!canWrite} onChange={e => setForm({ ...form, name: e.target.value })}
                    placeholder="למשל: ישראל il01 / UK — DEBUG" inputProps={{ 'data-testid': 'acr-conn-name' }} />
                <TextField size="small" label="כתובת מרכז הנתונים" value={form.datacenter_url} disabled={!canWrite} onChange={e => setForm({ ...form, datacenter_url: e.target.value })}
                    inputProps={{ dir: 'ltr' }} placeholder="https://eu3-cloud.acronis.com" helperText="הכתובת שמופיעה ליד ה-API client" />
                <TextField size="small" label="Client ID" value={form.client_id} disabled={!canWrite} onChange={e => setForm({ ...form, client_id: e.target.value })} inputProps={{ dir: 'ltr' }} />
                <TextField size="small" type="password" label="Client secret" value={form.client_secret} disabled={!canWrite} onChange={e => setForm({ ...form, client_secret: e.target.value })}
                    inputProps={{ dir: 'ltr', autoComplete: 'new-password' }} placeholder={s?.client_secret_is_set ? '•••••••• (שמור)' : ''}
                    helperText={s?.client_secret_is_set ? 'ריק = להשאיר את השמור' : 'נשמר מוצפן ולא מוצג'} />
            </Box>
            {s?.tenant_name && <Typography variant="body2" sx={{ mt: 2 }}>ה-API client שייך ל: <b>{s.tenant_name}</b> ({KIND[s.tenant_kind || '']?.label || s.tenant_kind}) · <bdi dir="ltr">{s.tenant_id}</bdi></Typography>}
            {s?.last_error && s.last_check_ok === false && <Alert severity="error" sx={{ mt: 2 }}>{s.last_error}</Alert>}
            {canWrite && (
                <Box sx={{ display: 'flex', gap: 1, mt: 2, flexWrap: 'wrap' }}>
                    <Button variant="contained" onClick={save} disabled={!dirty || !!busy || (isNew && !form.name.trim())} data-testid="acr-save">{isNew ? 'הוספה' : 'שמירה'}</Button>
                    {s && <Button variant="outlined" startIcon={busy === 'test' ? <CircularProgress size={14} /> : <TestIcon />} onClick={test} disabled={!!busy}>
                        בדיקת חיבור{dirty ? ' (לפי הטופס)' : ''}
                    </Button>}
                    {s && <Button startIcon={<RefreshIcon />} onClick={loadTree} disabled={!s.enabled || !s.tenant_id}>{roots ? 'רענון המבנה' : 'מבנה החשבונות'}</Button>}
                    <Box sx={{ flex: 1 }} />
                    {s && !first && <Button color="error" onClick={remove}>מחיקת החיבור</Button>}
                    {isNew && <Button onClick={onChanged}>ביטול</Button>}
                </Box>
            )}
            {check && (
                <Alert severity={check.ok ? 'success' : 'error'} sx={{ mt: 2 }} onClose={() => setCheck(null)}>
                    <Typography fontWeight={600}>{check.message}</Typography>
                    {check.details.map((d, i) => <Typography key={i} variant="body2">• {d}</Typography>)}
                </Alert>
            )}
            {s && s.tenant_id && !check && s.last_check_ok === null && <Alert severity="info" sx={{ mt: 2 }}>אחרי השמירה לחצו «בדיקת חיבור» — כך מזוהה החשבון הראשי והסנכרון מתחיל.</Alert>}
            {treeErr && <Alert severity="error" sx={{ mt: 2 }}>{treeErr}</Alert>}
            {roots && <Box sx={{ mt: 2 }}>{roots.length === 0 && !treeErr ? <Typography variant="body2" color="text.secondary">אין תתי-חשבונות</Typography>
                : roots.map(t => <TenantNode key={t.id} t={t} depth={0} connection={s!.id} />)}</Box>}
            <Collapse in={!s?.client_id}>
                <Alert severity="info" icon={false} sx={{ mt: 2 }}>
                    <b>איך יוצרים API client:</b> Acronis Management Portal ← Settings ← API clients ← Create API client. מעתיקים את Client ID, את ה-secret (מוצג פעם אחת)
                    ואת כתובת מרכז הנתונים. לכל חשבון / מרכז נתונים (למשל il01 ו-eu3) — API client וחיבור נפרד. מומלץ ליצור אותו ברמת החשבון הראשי <b>ע״י משתמש עם התפקיד Read-only administrator</b> —
                    ל-API client אין דגל «קריאה בלבד», והוא מקבל את התפקידים של מי שיצר אותו; כך גם Acronis עצמה תחסום כל שינוי.
                </Alert>
            </Collapse>
        </Paper>
    );
};

const ConnectionTab: React.FC<{ canWrite: boolean; onSaved: (s: AcrConnection[]) => void }> = ({ canWrite, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [list, setList] = useState<AcrConnection[] | null>(null);
    const [adding, setAdding] = useState(false);
    const [log, setLog] = useState<AcrRequest[] | null>(null);
    const loadLog = useCallback(() => api.acrRequests().then(setLog).catch(() => setLog([])), []);
    const load = useCallback(() => api.acrConnections().then(l => { setList(l); onSaved(l); setAdding(false); })
        .catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' })), [enqueueSnackbar, onSaved]);
    useEffect(() => { load(); loadLog(); }, [load, loadLog]);
    if (!list) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    return (
        <Box>
            <Alert severity="info" icon={<LockIcon />} sx={{ mb: 2 }}>
                החיבורים ל-Acronis הם <b>לקריאה בלבד</b>: הפורטל שולח רק בקשות קריאה (GET) ובקשת אסימון. כל פעולה אחרת חסומה בקוד, וכל בקשה נרשמת ביומן למטה.
                אפשר כמה חיבורים — חשבון נוסף או מרכז נתונים אחר; הנתונים של כולם מוצגים יחד.
            </Alert>
            {list.map((c, i) => <ConnectionCard key={c.id} conn={c} canWrite={canWrite} onChanged={load} onLog={loadLog} first={i === 0} />)}
            {adding ? <ConnectionCard conn={null} canWrite={canWrite} onChanged={load} onLog={loadLog} first={false} />
                : canWrite && <Button variant="outlined" sx={{ mb: 2.5 }} onClick={() => setAdding(true)} data-testid="acr-conn-add">+ הוספת חיבור ל-Acronis</Button>}

            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                    <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>יומן בקשות ל-Acronis</Typography>
                    <IconButton onClick={loadLog} aria-label="רענון היומן"><RefreshIcon /></IconButton>
                </Box>
                {!log ? <CircularProgress size={20} /> : log.length === 0 ? <Typography variant="body2" color="text.secondary">עדיין לא נשלחו בקשות</Typography> : (
                    <Box sx={{ maxHeight: 360, overflow: 'auto' }}>
                        <Table size="small" stickyHeader>
                            <TableHead><TableRow><TableCell>זמן</TableCell><TableCell>חיבור</TableCell><TableCell>פעולה</TableCell><TableCell>נתיב</TableCell><TableCell>תוצאה</TableCell><TableCell>מקור</TableCell></TableRow></TableHead>
                            <TableBody>
                                {log.map((r, i) => (
                                    <TableRow key={i}>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmt(r.at)}</TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{r.connection || '—'}</TableCell>
                                        <TableCell><Chip size="small" label={r.method} color={r.method === 'GET' ? 'default' : 'info'} /></TableCell>
                                        <TableCell sx={{ maxWidth: 520, wordBreak: 'break-all' }}><bdi dir="ltr">{r.path}</bdi>{r.tenant_scope && <Typography variant="caption" display="block" color="text.secondary">tenant: {r.tenant_scope}</Typography>}</TableCell>
                                        <TableCell>
                                            <Tooltip title={r.error || ''}><Chip size="small" color={r.status && r.status < 400 ? 'success' : 'error'} label={`${r.status ?? 'שגיאה'} · ${r.ms ?? '?'}ms`} /></Tooltip>
                                        </TableCell>
                                        <TableCell>{r.source}{r.user ? ` · ${r.user}` : ''}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Box>
                )}
            </Paper>
        </Box>
    );
};

const ExplorerTab: React.FC = () => {
    const [path, setPath] = useState('/api/2/clients/');
    const [scope, setScope] = useState('');
    const [busy, setBusy] = useState(false);
    const [res, setRes] = useState<{ ok: boolean; data: unknown; status?: number; error?: string } | null>(null);
    const [conns, setConns] = useState<AcrConnection[]>([]);
    const [conn, setConn] = useState<number | ''>('');
    useEffect(() => { api.acrConnections().then(setConns).catch(() => undefined); }, []);
    const run = async () => {
        setBusy(true);
        setRes(null);
        try { setRes(await api.acrExplore(path.trim(), scope.trim() || undefined, conn || undefined)); }
        catch (e) { setRes({ ok: false, data: null, error: apiErrorText(e, 'הבקשה נכשלה') }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5 }}>
            <Alert severity="warning" sx={{ mb: 2 }}>חוקר API ל-Creator בלבד: שולח <b>GET</b> בלבד לנתיב /api/... של Acronis. אי אפשר לשנות כלום — פעולות אחרות חסומות.</Alert>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                <TextField size="small" label="נתיב (GET)" value={path} onChange={e => setPath(e.target.value)} sx={{ flex: 1, minWidth: 320 }} inputProps={{ dir: 'ltr', 'data-testid': 'acr-path' }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><Chip size="small" label="GET" /></InputAdornment> }}
                    onKeyDown={e => { if (e.key === 'Enter') run(); }} />
                {conns.length > 1 && <TextField select size="small" label="חיבור" value={conn || conns[0].id} onChange={e => setConn(Number(e.target.value))} sx={{ minWidth: 180 }}>
                    {conns.map(c => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
                </TextField>}
                <TextField size="small" label="Tenant ID לאסימון (לא חובה)" value={scope} onChange={e => setScope(e.target.value)} sx={{ width: 300 }} inputProps={{ dir: 'ltr' }} />
                <Button variant="contained" onClick={run} disabled={busy || !path.trim()}>{busy ? <CircularProgress size={20} /> : 'שליחה'}</Button>
            </Box>
            {res && (
                <Box sx={{ mt: 2 }}>
                    {!res.ok && <Alert severity="error" sx={{ mb: 1 }}>{res.error}</Alert>}
                    <Box component="pre" dir="ltr" sx={{ m: 0, p: 1.5, bgcolor: '#0f172a', color: '#e2e8f0', borderRadius: 2, fontSize: 12.5, maxHeight: '60vh', overflow: 'auto' }}>
                        {JSON.stringify(res.data, null, 2)}
                    </Box>
                </Box>
            )}
        </Paper>
    );
};

const SyncPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [st, setSt] = useState<{ running: boolean; runs: AcrSyncRun[] } | null>(null);
    const [opts, setOpts] = useState({ sync_minutes: 60, alerts_minutes: 10, stale_days: 2 });
    const [openLog, setOpenLog] = useState<number | null>(null);
    const load = useCallback(() => api.acrSyncStatus().then(setSt).catch(() => undefined), []);
    useEffect(() => {
        load();
        api.acrGetSettings().then(s => setOpts(o => ({ ...o, ...((s as unknown as { options?: typeof o }).options || {}) }))).catch(() => undefined);
        const t = window.setInterval(load, 5000);
        return () => window.clearInterval(t);
    }, [load]);
    const last = st?.runs[0];
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5, mb: 2.5 }} data-testid="acr-sync">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>סנכרון נתונים (קריאה בלבד)</Typography>
                {st?.running ? <Chip color="info" icon={<CircularProgress size={14} color="inherit" />} label="מסנכרן…" />
                    : last && <Chip color={last.status === 'ok' ? 'success' : last.status === 'partial' ? 'warning' : 'error'} label={`${fmt(last.finished_at || last.started_at)} · ${last.status}`} />}
                {canWrite && <Button variant="contained" startIcon={<RefreshIcon />} disabled={!!st?.running}
                    onClick={() => api.acrSyncNow().then(() => { enqueueSnackbar('הסנכרון התחיל', { variant: 'info' }); window.setTimeout(load, 1000); }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))}>סנכרון עכשיו</Button>}
            </Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                הפורטל קורא מ-Acronis את הלקוחות, המכשירים ומצב ההגנה, הכספות והארכיונים, השימוש וההתראות ושומר עותק מקומי — המסכים והדוחות עובדים מהעותק ולא מעמיסים על Acronis.
                נקודות שחזור של מכשיר נטענות ישירות בעת הצפייה.
            </Typography>
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" type="number" label="סנכרון מלא כל (דקות)" value={opts.sync_minutes} disabled={!canWrite} onChange={e => setOpts({ ...opts, sync_minutes: Number(e.target.value) })} sx={{ width: 170 }} inputProps={{ min: 15 }} />
                <TextField size="small" type="number" label="התראות כל (דקות)" value={opts.alerts_minutes} disabled={!canWrite} onChange={e => setOpts({ ...opts, alerts_minutes: Number(e.target.value) })} sx={{ width: 150 }} inputProps={{ min: 5 }} />
                <TextField size="small" type="number" label="«ללא גיבוי» אחרי (ימים)" value={opts.stale_days} disabled={!canWrite} onChange={e => setOpts({ ...opts, stale_days: Number(e.target.value) })} sx={{ width: 170 }} inputProps={{ min: 1 }} />
                {canWrite && <Button onClick={() => api.acrSyncOptions(opts).then(() => enqueueSnackbar('נשמר', { variant: 'success' })).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))}>שמירה</Button>}
            </Box>
            {st && st.runs.length > 0 && (
                <Table size="small" sx={{ mt: 2 }}>
                    <TableHead><TableRow><TableCell>התחלה</TableCell><TableCell>סוג</TableCell><TableCell>מצב</TableCell><TableCell>נתונים</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{st.runs.map(r => (
                        <React.Fragment key={r.id}>
                            <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => setOpenLog(openLog === r.id ? null : r.id)}>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmt(r.started_at)}</TableCell>
                                <TableCell>{r.connection ? `${r.connection} · ` : ''}{r.trigger === 'manual' ? 'ידני' : 'מתוזמן'}{r.counts && !('tenants' in r.counts) ? ' · התראות' : ''}</TableCell>
                                <TableCell><Chip size="small" color={r.status === 'ok' ? 'success' : r.status === 'running' ? 'info' : r.status === 'partial' ? 'warning' : 'error'} label={r.status} /></TableCell>
                                <TableCell sx={{ fontSize: 12 }}>{r.counts ? Object.entries(r.counts).map(([k, v]) => `${k}: ${v}`).join(' · ') : ''}</TableCell>
                                <TableCell>{openLog === r.id ? <OpenIcon fontSize="small" /> : <ClosedIcon fontSize="small" />}</TableCell>
                            </TableRow>
                            {openLog === r.id && (
                                <TableRow><TableCell colSpan={5}>
                                    {r.errors?.map((e, i) => <Alert key={i} severity="warning" sx={{ mb: 0.5 }}>{e.step}: {e.error}</Alert>)}
                                    <Box component="pre" dir="ltr" sx={{ m: 0, fontSize: 12, whiteSpace: 'pre-wrap' }}>{r.log}</Box>
                                </TableCell></TableRow>
                            )}
                        </React.Fragment>
                    ))}</TableBody>
                </Table>
            )}
        </Paper>
    );
};

const AcronisPage: React.FC = () => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const params = useParams();
    const [conns, setConns] = useState<AcrConnection[] | null>(null);
    const canView = checkPermission(user, 'acronis.view', 'read');
    const tabs = [
        { path: '/acronis', label: 'סקירה', show: canView },
        { path: '/acronis/customers', label: 'לקוחות', show: canView },
        { path: '/acronis/devices', label: 'מכשירים', show: canView },
        { path: '/acronis/alerts', label: 'התראות', show: canView },
        { path: '/acronis/reports', label: 'דוחות', show: checkPermission(user, 'acronis.reports', 'read') },
        { path: '/acronis/billing', label: 'חיוב ושימוש', show: checkPermission(user, 'acronis.billing', 'read') },
        { path: '/acronis/settings', label: 'חיבור והגדרות', show: checkPermission(user, 'acronis.settings', 'read') },
        { path: '/acronis/explorer', label: 'חוקר API', show: !!user?.is_superuser },
    ].filter(t => t.show);
    const clean = pathname.replace(/\/$/, '');
    const current = tabs.find(t => t.path === clean) || tabs.find(t => t.path !== '/acronis' && clean.startsWith(t.path + '/'));
    if (!current) return tabs.length ? <Navigate to={tabs[0].path} replace /> : <Navigate to="/" replace />;
    const status = new URLSearchParams(window.location.search).get('status') || '';
    const uid = params['*']?.startsWith('customers/') ? params['*'].split('/')[1] : undefined;
    // one customer: no module header / tabs — its data gets the room; a link back to the list (owner's request 2026-10-08)
    if (current.path === '/acronis/customers' && uid) return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <AcrCustomersTab uid={uid} back={<Button component={Link} to="/acronis/customers" size="small" startIcon={<BackIcon />} data-testid="acr-back">כל הלקוחות</Button>} />
        </Box>
    );
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <BrandIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>Acronis</Typography>
                    <Typography variant="body2" color="text.secondary">ניטור גיבויים והגנה של כל הלקוחות — Acronis Cyber Protect Cloud (קריאה בלבד)</Typography>
                </Box>
                {conns && conns.map(c => <Chip key={c.id} label={`${c.name}: ${c.enabled ? (c.last_check_ok ? 'מחובר' : 'פעיל — לא נבדק') : 'כבוי'}`} color={c.enabled && c.last_check_ok ? 'success' : 'default'} />)}
            </Box>
            <Tabs value={current.path} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }} variant="scrollable">
                {tabs.map(t => <Tab key={t.path} value={t.path} label={t.label} component={Link} to={t.path} />)}
            </Tabs>
            {current.path === '/acronis' && <AcrOverviewTab />}
            {current.path === '/acronis/customers' && <AcrCustomersTab uid={uid} />}
            {current.path === '/acronis/devices' && <DevicesTable initialStatus={status} />}
            {current.path === '/acronis/alerts' && <AlertsFeed />}
            {current.path === '/acronis/billing' && <AcrBillingTab canWrite={checkPermission(user, 'acronis.billing', 'write')} />}
            {current.path === '/acronis/reports' && <AcrReportsTab canSave={checkPermission(user, 'acronis.reports', 'write')} />}
            {current.path === '/acronis/settings' && <>
                <SyncPanel canWrite={checkPermission(user, 'acronis.settings', 'write')} />
                <ConnectionTab canWrite={checkPermission(user, 'acronis.settings', 'write')} onSaved={setConns} />
            </>}
            {current.path === '/acronis/explorer' && <ExplorerTab />}
        </Box>
    );
};

export default AcronisPage;
