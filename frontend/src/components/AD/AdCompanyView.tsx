/**
 * «תיק לקוח» → Active Directory of one company (backend routers/ad_sync.py, docs/AD_SYNC.md): a PowerShell script on a server in
 * the customer's domain pushes the users over outbound HTTPS (nothing to install, no inbound ports). Here: the state of the
 * pushes, the one-time token + install command + the script, the options, and the users of the last push.
 */
import { HostingIpNotice } from '../Modules/HostingIpNotice';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, InputAdornment, MenuItem, Paper, Switch, Tab, Tabs, TextField,
    Tooltip, Typography,
} from '@mui/material';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { ContentCopy as CopyIcon, Download as DownloadIcon, Key as KeyIcon, Refresh as RefreshIcon, Storage as AdIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { PriorityPush } from '../M365/PriorityPush';
import type { AdOptions, AdState, AdUserRow } from '../../types/adSync';
import { apiErrorText } from '../../utils/passwords';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const ago = (v?: string | null) => {
    if (!v) return 'אף פעם';
    const m = Math.round((Date.now() - new Date(v).getTime()) / 60000);
    return m < 60 ? `לפני ${m} דק׳` : m < 48 * 60 ? `לפני ${Math.round(m / 60)} שע׳` : `לפני ${Math.round(m / 1440)} ימים`;
};

const Copy: React.FC<{ text: string; label: string; testid?: string }> = ({ text, label, testid }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <TextField size="small" fullWidth label={label} value={text} InputProps={{ readOnly: true, sx: { fontFamily: 'monospace', fontSize: 13 },
            endAdornment: <InputAdornment position="end"><IconButton size="small" aria-label="העתקה" data-testid={testid}
                onClick={() => { navigator.clipboard?.writeText(text).then(() => enqueueSnackbar('הועתק', { variant: 'success' })).catch(() => undefined); }}><CopyIcon fontSize="small" /></IconButton></InputAdornment> }}
            inputProps={{ dir: 'ltr' }} />
    );
};

export const AdCompanyView: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'portfolio.ad', 'write');
    const [s, setS] = useState<AdState | null>(null);
    const [opts, setOpts] = useState<AdOptions | null>(null);
    const [params] = useSearchParams();
    // «אישור לעובדים»: what AD brought waits here (not on «עובדים») until approved — then Priority, then «עובדים»
    const canApprove = checkPermission(user, 'portfolio.employee_approve', 'write');     // «אישור לעובדים» (owner 2026-10-17)
    const [tab, setTab] = useState(params.get('tab') === 'approve' && canApprove ? 4 : 0);
    const [fresh, setFresh] = useState<{ token: string; install: string } | null>(null);
    const [waiting, setWaiting] = useState(false);
    const [users, setUsers] = useState<AdUserRow[] | null>(null);
    const [busy, setBusy] = useState(false);
    const [remove, setRemove] = useState<{ purge: boolean; done: boolean } | null>(null);
    const firstPush = useRef<string | null>(null);
    const load = useCallback(() => api.adState(companyId).then(x => { setS(x); setOpts(x.options); return x; }), [companyId]);
    useEffect(() => { load().catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })); }, [load, enqueueSnackbar]);
    useEffect(() => { if (tab === 2 && users === null) api.adUsers(companyId).then(setUsers).catch(() => setUsers([])); }, [tab, users, companyId]);
    // after a new token: wait for the first push of the script (it runs once right after the install)
    useEffect(() => {
        if (!waiting) return;
        const t = setInterval(() => {
            load().then(x => {
                if (x.last_push_at && x.last_push_at !== firstPush.current) {
                    setWaiting(false);
                    setUsers(null);
                    enqueueSnackbar(`הדחיפה הראשונה הגיעה מ-${x.last_host} (${x.last_domain}) — ${x.last_counts?.users ?? 0} משתמשים`, { variant: 'success', autoHideDuration: 10000 });
                }
            }).catch(() => undefined);
        }, 5000);
        const stop = setTimeout(() => setWaiting(false), 15 * 60000);
        return () => { clearInterval(t); clearTimeout(stop); };
    }, [waiting, load, enqueueSnackbar]);

    if (!s || !opts) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const newToken = async () => {
        if (s.configured && !window.confirm('טוקן חדש מבטל את הקודם — הסקריפט בשרת יפסיק לדחוף עד שתריצו את ההתקנה שוב עם הטוקן החדש. להמשיך?')) return;
        try {
            const r = await api.adNewToken(companyId);
            setFresh({ token: r.token, install: r.install });
            setS(r.state);
            firstPush.current = r.state.last_push_at;
            setWaiting(true);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    const save = async () => {
        setBusy(true);
        try {
            const intervalChanged = opts.interval_hours !== s.options.interval_hours || opts.search_base !== s.options.search_base;
            const x = await api.adSave(companyId, s.enabled, opts);
            setS(x); setOpts(x.options);
            enqueueSnackbar(intervalChanged ? 'נשמר. התדירות / ה-OU נמצאים בסקריפט — הורידו אותו שוב והריצו את ההתקנה מחדש בשרת' : 'נשמר', { variant: 'success', autoHideDuration: 9000 });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    const set = (p: Partial<AdOptions>) => setOpts({ ...opts, ...p });
    const c = s.last_counts;
    const cols: GridColDef<AdUserRow & { id: string }>[] = [
        { field: 'name', headerName: 'שם', flex: 1, minWidth: 160 },
        { field: 'sam', headerName: 'משתמש', width: 140, renderCell: p => <span dir="ltr">{p.row.sam}</span> },
        { field: 'mail', headerName: 'אימייל', flex: 1, minWidth: 180, renderCell: p => <span dir="ltr">{p.row.mail}</span> },
        { field: 'title', headerName: 'תפקיד', width: 140 }, { field: 'department', headerName: 'מחלקה', width: 130 },
        { field: 'state', headerName: 'מצב', width: 200, valueGetter: (_v, r) => (r.deleted ? 2 : r.enabled ? 0 : 1), renderCell: p => (
            <Box sx={{ display: 'flex', gap: 0.5 }}>
                {p.row.deleted ? <Chip size="small" color="error" label="הוסר" /> : p.row.enabled ? <Chip size="small" color="success" variant="outlined" label="פעיל" /> : <Chip size="small" label="מושבת" />}
                {!p.row.person && <Tooltip title="חשבון שירות / ללא שם / מוחרג — לא עובד"><Chip size="small" variant="outlined" label="לא עובד" /></Tooltip>}
            </Box>) },
        { field: 'last_logon', headerName: 'כניסה אחרונה', width: 140, valueGetter: (_v, r) => r.last_logon || '', renderCell: p => dt(p.row.last_logon) },
    ];

    return (
        <Box sx={{ p: { xs: 1, md: 2 }, display: 'grid', gap: 2 }} data-testid="ad-company">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, flexWrap: 'wrap' }}>
                    <AdIcon color={s.configured && !s.stale ? 'primary' : 'disabled'} sx={{ fontSize: 36 }} />
                    <Box sx={{ flex: 1, minWidth: 260 }}>
                        <Typography variant="h6" fontWeight={700}>Active Directory מקומי</Typography>
                        <Typography variant="body2" color="text.secondary">
                            סקריפט PowerShell בשרת של הלקוח קורא את המשתמשים (קריאה בלבד, בלי התקנת תוכנה) ושולח אותם לפורטל ב-HTTPS יוצא — בלי לפתוח פורטים ובלי VPN.
                            המשתמשים נכנסים ל«עובדים», ול-Priority רק אחרי אישור.
                        </Typography>
                        {s.configured && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                            <Chip size="small" color={s.stale ? 'warning' : 'success'} label={`דחיפה אחרונה: ${ago(s.last_push_at)}`} />
                            {s.last_host && <Chip size="small" variant="outlined" label={`שרת: ${s.last_host}`} />}
                            {s.pinned_domain && <Chip size="small" variant="outlined" label={`דומיין: ${s.pinned_domain}`} />}
                            {s.script_version && <Chip size="small" variant="outlined" color={s.script_version !== s.latest_version ? 'warning' : 'default'}
                                label={`סקריפט ${s.script_version}${s.script_version !== s.latest_version ? ` (יש ${s.latest_version})` : ''}`} />}
                            <Chip size="small" variant="outlined" label={`טוקן ${s.token_hint}… · ${dt(s.token_created_at)}`} />
                        </Box>}
                    </Box>
                    {canWrite && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <Button variant={s.configured ? 'outlined' : 'contained'} startIcon={<KeyIcon />} onClick={newToken} data-testid="ad-new-token">{s.configured ? 'טוקן חדש' : 'חיבור — יצירת טוקן'}</Button>
                        <Button variant="outlined" startIcon={<DownloadIcon />} onClick={() => api.adScript(companyId).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))} data-testid="ad-script">הורדת הסקריפט</Button>
                        {(s.configured || s.last_push_at) && <Button color="error" variant="outlined" onClick={() => setRemove({ purge: false, done: false })} data-testid="ad-remove">ניתוק והסרה</Button>}
                    </Box>}
                </Box>
                {s.configured && s.script_version && s.script_version !== s.latest_version && (
                    <Alert severity="info" sx={{ mt: 1.5 }} data-testid="ad-outdated">
                        בשרת רץ סקריפט {s.script_version}; בגרסה {s.latest_version} הוא שולח גם את פרטי הסביבה (דומיין, בקרי תחום, שרתים, רשת) למילוי «דף הבית».
                        לעדכון: הורידו את הסקריפט והריצו בשרת כמנהל <bdi dir="ltr">powershell -NoProfile -ExecutionPolicy Bypass -File .\cloudapps-ad-sync.ps1 -Install</bdi> — הטוקן הקיים נשמר.
                    </Alert>
                )}
                {s.configured && s.stale && <Alert severity="warning" sx={{ mt: 1.5 }}>לא הגיעה דחיפה {s.last_push_at ? `כבר ${ago(s.last_push_at)}` : 'עדיין'} — בדקו בשרת את המשימה «CloudApps AD Sync» ואת הקובץ %ProgramData%\CloudApps\ADSync\ad-sync.log, ושכתובת ה-IP של הלקוח בקבוצה <b dir="ltr">Clients IP Address for portal</b> בחומת האש של האחסון.</Alert>}
                {s.last_error && <Alert severity="error" sx={{ mt: 1.5 }}>{dt(s.last_error_at)}: {s.last_error}
                    {canWrite && s.pinned_domain && <Button size="small" sx={{ mr: 1 }} onClick={async () => setS(await api.adUnpin(companyId))}>שחרור הדומיין המוצמד</Button>}</Alert>}
                {c && <Typography variant="body2" sx={{ mt: 1.5 }}>
                    בדחיפה האחרונה: {c.users} משתמשים{c.removed ? ` · ${c.removed} הוסרו` : ''}{c.invalid ? ` · ${c.invalid} לא תקינים` : ''} ·
                    עובדים: {String(c.employees?.created ?? 0)} חדשים, {String(c.employees?.updated ?? 0)} עודכנו, {String(c.employees?.terminated ?? 0)} לא פעילים
                    {c.employees?.secondary ? ` · ${c.employees.secondary} של Microsoft 365 (רק השלמת שדות ריקים)` : ''}
                </Typography>}
                {(s.employees_from_ad > 0 || s.pending_priority > 0) && <Typography variant="body2" sx={{ mt: 0.5 }}>
                    {s.employees_from_ad} עובדים מ-Active Directory · {s.pending_priority} ממתינים לאישור{canApprove && <> — <Button size="small" onClick={() => setTab(4)}>לאישור</Button></>}
                </Typography>}
            </Paper>

            {remove && (
                <Dialog open onClose={() => setRemove(null)} maxWidth="md" fullWidth data-testid="ad-remove-dialog">
                    <DialogTitle>ניתוק Active Directory של {s.company}</DialogTitle>
                    <DialogContent dividers sx={{ display: 'grid', gap: 2 }}>
                        <Box>
                            <Typography variant="subtitle2" gutterBottom>1. בפורטל — מיד</Typography>
                            <Typography variant="body2" color="text.secondary">הטוקן מבוטל: גם אם הסקריפט עוד בשרת, הדחיפות שלו יידחו. העובדים שכבר נוספו נשארים ב«עובדים».</Typography>
                            <FormControlLabel disabled={remove.done} control={<Checkbox checked={remove.purge} onChange={e => setRemove({ ...remove, purge: e.target.checked })} />}
                                label={`למחוק גם את רשימת משתמשי ה-AD שנאספה בפורטל (${s.users_enabled + s.users_disabled})`} />
                            {remove.done ? <Alert severity="success">נותק בפורטל — הדחיפות נדחות.</Alert> : canWrite && (
                                <Button variant="contained" color="error" onClick={async () => {
                                    try { const r = await api.adDisconnect(companyId, remove.purge); setS(r.state); setFresh(null); setWaiting(false); setUsers(null); setRemove({ ...remove, done: true }); }
                                    catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                                }} data-testid="ad-disconnect">ניתוק בפורטל</Button>
                            )}
                        </Box>
                        <Box>
                            <Typography variant="subtitle2" gutterBottom>2. בשרת של הלקוח — להסיר את הסקריפט</Typography>
                            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                                הסקריפט מוחק את המשימה «CloudApps AD Sync» ואת התיקייה %ProgramData%\CloudApps\ADSync (הסקריפט, הטוקן והיומן) ובודק שלא נשאר דבר. לא משנה דבר ב-Active Directory.
                                {s.last_host ? ` השרת שדחף לאחרונה: ${s.last_host}.` : ''}
                            </Typography>
                            <Box sx={{ display: 'grid', gap: 1 }}>
                                <Box><Button variant="outlined" startIcon={<DownloadIcon />} onClick={() => api.adUninstallScript(companyId)} data-testid="ad-uninstall-script">הורדת סקריפט ההסרה</Button></Box>
                                <Copy text="powershell -NoProfile -ExecutionPolicy Bypass -File .\cloudapps-ad-remove.ps1" label="להריץ כמנהל בשרת" />
                                <Typography variant="caption" color="text.secondary">
                                    או בלי להוריד דבר: powershell -NoProfile -ExecutionPolicy Bypass -File "%ProgramData%\CloudApps\ADSync\cloudapps-ad-sync.ps1" -Uninstall
                                </Typography>
                            </Box>
                        </Box>
                    </DialogContent>
                    <DialogActions><Button onClick={() => setRemove(null)}>סגירה</Button></DialogActions>
                </Dialog>
            )}

            {fresh && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, borderColor: 'primary.main' }} data-testid="ad-install">
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>התקנה בשרת של הלקוח — פעם אחת</Typography>
                    <HostingIpNotice what="השרת של הלקוח" sx={{ mb: 1.5 }} />
                    <Alert severity="warning" sx={{ mb: 1.5 }}>הטוקן מוצג רק עכשיו (נשמר אצלנו רק כ-hash). שמרו אותו או השתמשו בפקודה למטה.</Alert>
                    <Box sx={{ display: 'grid', gap: 1.5 }}>
                        <Copy text={fresh.token} label="טוקן" testid="ad-copy-token" />
                        <Typography variant="body2">
                            1. הורידו את הסקריפט (הכפתור «הורדת הסקריפט») והעתיקו אותו לבקר דומיין או לכל שרת שמחובר לדומיין (Windows Server 2012 R2 ומעלה, PowerShell 5.1).<br />
                            2. פתחו PowerShell כמנהל, עברו לתיקייה של הקובץ והריצו:
                        </Typography>
                        <Copy text={fresh.install} label="פקודת התקנה" testid="ad-copy-install" />
                        <Typography variant="body2" color="text.secondary">
                            הסקריפט נשמר ב-%ProgramData%\CloudApps\ADSync (הרשאות SYSTEM ומנהלים בלבד), נרשם כמשימה «CloudApps AD Sync» שרצה כ-SYSTEM כל {s.options.interval_hours} שעות (חשבון המחשב קורא את הדומיין — בלי סיסמה), ושולח מיד דחיפה ראשונה.
                            יוצא בלבד: HTTPS ל-<bdi dir="ltr">{s.push_url ? s.push_url.replace(/^https?:\/\//, '') : 'הכתובת הישירה של הפורטל'}</bdi> (תמיד הכתובת הישירה, לא דרך Cloudflare). הסרה: אותו קובץ עם ‎-Uninstall.
                        </Typography>
                        {waiting && <Alert severity="info" icon={<CircularProgress size={18} />}>ממתין לדחיפה הראשונה מהשרת…</Alert>}
                    </Box>
                </Paper>
            )}

            <Box>
                <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }}>
                    <Tab label="הגדרות" /><Tab label="מה נאסף ואיך" /><Tab label={`משתמשים (${s.users_enabled + s.users_disabled})`} /><Tab label="סביבה ורשת" data-testid="ad-env-tab" />
                    {canApprove && <Tab label={`אישור לעובדים${s.pending_priority ? ` (${s.pending_priority})` : ''}`} data-testid="ad-approve-tab" />}
                </Tabs>
                {tab === 0 && (
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 1.5 }} data-testid="ad-settings">
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr 1fr' } }}>
                            <TextField size="small" disabled={!canWrite} label="OU לקריאה (ריק = כל הדומיין)" value={opts.search_base} onChange={e => set({ search_base: e.target.value })}
                                placeholder="OU=Users,OU=Company,DC=corp,DC=local" inputProps={{ dir: 'ltr' }} />
                            <TextField size="small" disabled={!canWrite} type="number" label="כל כמה שעות" value={opts.interval_hours} onChange={e => set({ interval_hours: Number(e.target.value) })} inputProps={{ min: 1, max: 24 }} />
                            <TextField size="small" disabled={!canWrite} type="number" label="אזהרה אחרי שעות בלי דחיפה" value={opts.stale_hours} onChange={e => set({ stale_hours: Number(e.target.value) })} />
                        </Box>
                        <TextField size="small" disabled={!canWrite} label="שמות משתמש שלא נכנסים כעובדים (מופרדים בפסיק, * מותר)" value={opts.exclude} onChange={e => set({ exclude: e.target.value })} inputProps={{ dir: 'ltr' }} />
                        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                            <FormControlLabel disabled={!canWrite} control={<Switch checked={opts.require_name} onChange={e => set({ require_name: e.target.checked })} />} label="עובד רק עם שם פרטי או משפחה (מסנן חשבונות שירות)" />
                            <FormControlLabel disabled={!canWrite} control={<Switch checked={opts.require_mail} onChange={e => set({ require_mail: e.target.checked })} />} label="עובד רק עם אימייל" />
                            <FormControlLabel disabled={!canWrite} control={<Switch checked={opts.auto_deactivate} onChange={e => set({ auto_deactivate: e.target.checked })} />} label="משתמש שהושבת / הוסר → «לא פעיל» ב-Priority בלי אישור" />
                            <FormControlLabel disabled={!canWrite} control={<Switch checked={opts.pin_domain} onChange={e => set({ pin_domain: e.target.checked })} />} label="הטוקן עובד רק מהדומיין של הדחיפה הראשונה" />
                            <FormControlLabel disabled={!canWrite} control={<Switch checked={opts.fill_home} onChange={e => set({ fill_home: e.target.checked })} />} label="למלא את «דף הבית» (דומיין, רשת, שרתים, IP חיצוני) — ערכים שהוזנו ידנית לא משתנים" />
                        </Box>
                        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                            <TextField select size="small" disabled={!canWrite} label="עם Microsoft 365 — מי קובע" value={opts.primary} onChange={e => set({ primary: e.target.value as AdOptions['primary'] })} sx={{ minWidth: 300 }}
                                helperText={s.m365_connected ? 'לחברה מחובר גם Microsoft 365' : 'Microsoft 365 לא מחובר — Active Directory קובע'}>
                                <MenuItem value="auto">אוטומטי (Microsoft 365 כשמחובר)</MenuItem><MenuItem value="ad">Active Directory</MenuItem><MenuItem value="m365">Microsoft 365</MenuItem>
                            </TextField>
                            <FormControlLabel disabled={!canWrite || s.primary !== 'm365'} control={<Switch checked={opts.create_when_secondary} onChange={e => set({ create_when_secondary: e.target.checked })} />}
                                label="להוסיף גם משתמשים שיש רק ב-AD" />
                        </Box>
                        {canWrite && <Box sx={{ display: 'flex', gap: 1 }}>
                            <Button variant="contained" onClick={save} disabled={busy} data-testid="ad-save">שמירה</Button>
                            <Button startIcon={<RefreshIcon />} disabled={busy} onClick={async () => {
                                setBusy(true);
                                try { const r = await api.adReapply(companyId); enqueueSnackbar(`עובדים: ${r.created} חדשים, ${r.updated} עודכנו, ${r.terminated} לא פעילים`, { variant: 'success' }); load(); }
                                catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                                setBusy(false);
                            }}>להחיל שוב על העובדים (בלי דחיפה)</Button>
                        </Box>}
                    </Paper>
                )}
                {tab === 1 && (
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                        <Typography variant="body2" component="div" sx={{ lineHeight: 1.9 }}>
                            <b>נאסף (קריאה בלבד, ADSI מובנה ב-Windows):</b> שם, שם פרטי ומשפחה, אימייל, UPN ושם משתמש, נייד, טלפון, תפקיד, מחלקה, חברה, משרד, עיר, מספר עובד, מנהל,
                            פעיל / מושבת, שינוי אחרון וכניסה אחרונה, objectGUID (מזהה קבוע). לא נאספות סיסמאות, קבוצות או הרשאות.<br />
                            <b>סביבה (בדחיפה הראשונה ואחר כך רק כשמשהו השתנה):</b> שם הדומיין, NetBIOS, Forest ורמת תפקוד, בקרי תחום, אתרים ותתי-רשתות, רשימת השרתים, מספר תחנות לפי מערכת הפעלה,
                            שרתי DHCP ו-Exchange הרשומים ב-AD, מדיניות סיסמאות, וכתובת IP / Gateway / DNS של השרת שמריץ את הסקריפט. כתובת ה-IP החיצונית — מהחיבור עצמו. כל זה ממלא את «דף הבית».<br />
                            <b>תמונת מצב מלאה:</b> כל דחיפה כוללת את כל המשתמשים — מי שנעלם או הושבת מסומן «לא פעיל».<br />
                            <b>שדות:</b> אותם שדות של «עובדים» שמקושרים לעמודות של איש הקשר ב-Priority (כמו Microsoft 365): שם → NAME, אימייל → EMAIL, נייד → CELLPHONE, טלפון → PHONENUM,
                            תפקיד → POSITIONDES, שם פרטי / משפחה → FIRSTNAME / LASTNAME, מחלקה → DEPARTMENT, מנהל → MANAGERNAME.<br />
                            <b>Priority:</b> רק אחרי אישור («עובדים» ← «ממתינים לאישור»), דרך הסנכרון היחיד עם Priority.<br />
                            <b>אבטחה:</b> HTTPS יוצא בלבד, הטוקן בכותרת Authorization (אצלנו רק hash), מוצמד לדומיין, דחיפה אחת לדקה לכל היותר, כל דחיפה ביומן הביקורת.
                        </Typography>
                    </Paper>
                )}
                {tab === 4 && canApprove && <PriorityPush companyId={companyId} generic source="ad" canWrite={checkPermission(user, 'portfolio.employee_approve', 'write')} />}
                {tab === 3 && <AdEnvironmentView s={s} canWrite={canWrite} companyId={companyId} onState={setS} />}
                {tab === 2 && (
                    <Paper variant="outlined" sx={{ height: 'calc(100vh - 420px)', minHeight: 360, borderRadius: 3 }}>
                        <DataGrid rows={(users || []).map(u => ({ ...u, id: u.guid }))} columns={cols} loading={users === null} density="compact" disableRowSelectionOnClick
                            localeText={{ ...heIL.components.MuiDataGrid.defaultProps.localeText, noRowsLabel: 'עוד לא הגיעה דחיפה' }} />
                    </Paper>
                )}
            </Box>
        </Box>
    );
};


const EnvRow: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '180px 1fr' }, gap: 1, py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
        <Typography variant="body2" color="text.secondary">{label}</Typography>
        <Typography variant="body2" component="div" sx={{ wordBreak: 'break-word' }}>{children || '—'}</Typography>
    </Box>
);

/** What the script reported about the customer's environment (also written to «דף הבית» by the backend home_autofill) */
const AdEnvironmentView: React.FC<{ s: AdState; canWrite: boolean; companyId: string; onState: (s: AdState) => void }> = ({ s, canWrite, companyId, onState }) => {
    const { enqueueSnackbar } = useSnackbar();
    const e = s.environment;
    const ltr = (items: (string | undefined | null)[]) => <bdi dir="ltr">{items.filter(Boolean).join(', ')}</bdi>;
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="ad-environment">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>
                    סביבת הלקוח {s.environment_at ? <Typography component="span" variant="caption" color="text.secondary">· עודכן {dt(s.environment_at)}</Typography> : null}
                </Typography>
                <Button size="small" component={RouterLink} to={`/portfolio/${companyId}/home`}>ל«דף הבית»</Button>
                {canWrite && s.configured && <Button size="small" startIcon={<RefreshIcon />} onClick={async () => {
                    try { onState(await api.adRefreshEnvironment(companyId)); enqueueSnackbar('הסקריפט ישלח את פרטי הסביבה בדחיפה הבאה', { variant: 'success' }); }
                    catch (err) { enqueueSnackbar(apiErrorText(err, 'שגיאה'), { variant: 'error' }); }
                }} data-testid="ad-env-refresh">לבקש שוב מהשרת</Button>}
            </Box>
            <EnvRow label="IP חיצוני (מהחיבור)">{ltr([s.last_ip])}</EnvRow>
            {!e ? <Alert severity="info" sx={{ mt: 1 }}>{s.last_push_at ? 'הסקריפט בשרת עוד לא שלח את פרטי הסביבה (גרסה 1.1 ומעלה שולחת אותם).' : 'עוד לא הגיעה דחיפה.'}</Alert> : <>
                <EnvRow label="דומיין">{ltr([e.domain.name, e.domain.netbios && `NetBIOS ${e.domain.netbios}`, e.domain.forest && e.domain.forest !== e.domain.name ? `Forest ${e.domain.forest}` : ''])}</EnvRow>
                <EnvRow label="סיומות UPN">{ltr(e.domain.upn_suffixes)}</EnvRow>
                <EnvRow label="בקרי תחום">{e.dcs.map(d => <div key={d.name}><bdi dir="ltr">{[d.name, d.ip, d.os, d.site].filter(Boolean).join(' — ')}</bdi>{d.pdc ? ' · PDC' : ''}{d.gc ? ' · GC' : ''}</div>)}</EnvRow>
                <EnvRow label="אתרים ותתי-רשתות">{e.subnets.map(x => <div key={x.name}><bdi dir="ltr">{x.name}</bdi>{x.site ? ` — ${x.site}` : ''}{x.location ? ` (${x.location})` : ''}</div>)}</EnvRow>
                <EnvRow label="רשת השרת">{e.network.map(n => <div key={n.mac || n.name}><bdi dir="ltr">{n.ip.filter(i => !i.includes(':')).join(', ')}</bdi>{n.gateway.length ? <> · GW <bdi dir="ltr">{n.gateway.join(', ')}</bdi></> : null}
                    {n.dns.length ? <> · DNS <bdi dir="ltr">{n.dns.join(', ')}</bdi></> : null}{n.dhcp ? ' · DHCP' : ' · כתובת קבועה'}</div>)}</EnvRow>
                <EnvRow label="DHCP ב-AD">{ltr(e.dhcp_servers)}</EnvRow>
                <EnvRow label={`שרתים (${e.servers.length})`}>{e.servers.map(x => <div key={x.name}><bdi dir="ltr">{x.name} — {x.os}</bdi>{x.enabled ? '' : ' · מושבת'}</div>)}</EnvRow>
                <EnvRow label="תחנות עבודה">{Object.entries(e.workstations).sort((a, b) => b[1] - a[1]).map(([os, n]) => <div key={os}><bdi dir="ltr">{os}</bdi>: {n}</div>)}</EnvRow>
                <EnvRow label="Exchange מקומי">{e.exchange ? ltr([e.exchange.organization, ...e.exchange.servers.map(x => x.name)]) : 'לא'}</EnvRow>
                <EnvRow label="מדיניות סיסמאות">{e.password_policy.min_length != null ? `אורך ${e.password_policy.min_length}${e.password_policy.complexity ? ', מורכבות' : ''}, תוקף ${e.password_policy.max_age_days || 'ללא'} ימים, נעילה אחרי ${e.password_policy.lockout || '—'}` : ''}</EnvRow>
                <EnvRow label="השרת שמריץ את הסקריפט">{ltr([e.host.name, e.host.os, [e.host.manufacturer, e.host.model].filter(Boolean).join(' '), e.host.memory_gb ? `${e.host.memory_gb} GB` : ''])}</EnvRow>
            </>}
        </Paper>
    );
};
