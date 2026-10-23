/**
 * C-Data settings — «ניהול» → «מודולים ואינטגרציות» → C-Data (docs/cdata/README.md): the connection (the password is
 * stored encrypted and never shown), how often each part is read, the alerts, the safety switch for changes (Creator
 * only, typed «מאשר»), and the log of every call to C-Data.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Paper, Switch, Table, TableBody,
    TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { FactCheck as TestIcon, Lock as LockIcon, LockOpen as UnlockIcon, Sync as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import type { CdOptions, CdRequestRow, CdSettings } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { RecipientsPicker } from '../Users/RecipientsPicker';
import { HELP, SOURCE, ago, dt } from './cdUtil';
import { Help, Tip, TipButton } from './cdParts';

const Card: React.FC<{ title: string; help?: string; right?: React.ReactNode; children: React.ReactNode; testid?: string }> = ({ title, help, right, children, testid }) => (
    <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5, mb: 2 }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
            <Typography variant="h6" fontWeight={700}>{title}</Typography>{help && <Help text={help} />}<Box sx={{ flex: 1 }} />{right}
        </Box>
        {children}
    </Paper>
);

const PARTS: { key: 'customers' | 'invoices' | 'catalog'; label: string }[] = [
    { key: 'customers', label: 'לקוחות ומנויים' }, { key: 'invoices', label: 'חשבוניות ואשראי' }, { key: 'catalog', label: 'מחירון ודוחות' },
];

/** the connection, the sync and the alerts (cdata.settings) */
export const CdSettingsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<CdSettings | null>(null);
    const [form, setForm] = useState({ base_url: '', username: '', password: '', sync_enabled: false });
    const [opts, setOpts] = useState<CdOptions | null>(null);
    const [busy, setBusy] = useState('');
    const [check, setCheck] = useState<{ ok: boolean; text: string } | null>(null);
    const [running, setRunning] = useState(false);
    const fetchData = useCallback(async () => {
        try {
            const row = await api.cdSettings();
            setS(row);
            setForm({ base_url: row.base_url || '', username: row.username || '', password: '', sync_enabled: row.sync_enabled });
            setOpts(row.options);
            setRunning((await api.cdSyncStatus()).running);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההגדרות'), { variant: 'error' }); }
    }, [enqueueSnackbar]);
    useEffect(() => { fetchData(); }, [fetchData]);
    if (!s || !opts) return null;
    const dirty = form.base_url !== (s.base_url || '') || form.username !== (s.username || '') || !!form.password || form.sync_enabled !== s.sync_enabled
        || JSON.stringify(opts) !== JSON.stringify(s.options);
    const save = async () => {
        setBusy('save');
        try { await api.cdSaveSettings({ ...form, password: form.password || undefined, options: opts }); enqueueSnackbar('נשמר', { variant: 'success' }); await fetchData(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const test = async () => {
        setBusy('test'); setCheck(null);
        try {
            const r = await api.cdCheck({ base_url: form.base_url, username: form.username, password: form.password || undefined });
            setCheck(r.ok ? { ok: true, text: `מחובר ל-C-Data: ${r.reseller} (#${r.reseller_id}, ${r.currency})` } : { ok: false, text: r.error || 'הבדיקה נכשלה' });
            await fetchData();
        } catch (e) { setCheck({ ok: false, text: apiErrorText(e, 'הבדיקה נכשלה') }); } finally { setBusy(''); }
    };
    const syncNow = async (part?: string) => {
        setBusy(`sync${part || ''}`);
        try {
            await api.cdSync(part);
            enqueueSnackbar('הסנכרון התחיל — הקריאה הראשונה של כל הלקוחות לוקחת כמה דקות', { variant: 'info' });
            setRunning(true);
            const poll = async (n: number) => { const st = await api.cdSyncStatus().catch(() => null); if (st && !st.running) { fetchData(); return; } if (n < 200) window.setTimeout(() => poll(n + 1), 4000); };
            window.setTimeout(() => poll(0), 4000);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל סנכרון'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const setO = (k: keyof CdOptions) => (e: React.ChangeEvent<HTMLInputElement>) => setOpts({ ...opts, [k]: Number(e.target.value) });
    const a = opts.alerts;
    const setA = (patch: Partial<CdOptions['alerts']>) => setOpts({ ...opts, alerts: { ...a, ...patch } });
    return (
        <Box data-testid="cd-settings">
            <Card title="חיבור ל-C-Data" help="משתמש API של C-Data (משתמש נפרד, לא אישי). הסיסמה נשמרת מוצפנת ולא מוצגת; כל קריאה נרשמת ביומן למטה"
                right={<>{s.last_check_ok !== null && <Chip color={s.last_check_ok ? 'success' : 'error'} label={s.last_check_ok ? `מחובר · ${dt(s.last_check_at)}` : 'הבדיקה האחרונה נכשלה'} />}
                    <Tip title="קריאה אוטומטית לפי הזמנים שלמטה. כבוי = רק «סנכרון עכשיו»"><FormControlLabel disabled={!canWrite} label={form.sync_enabled ? 'סנכרון אוטומטי פעיל' : 'סנכרון אוטומטי כבוי'}
                        control={<Switch checked={form.sync_enabled} onChange={e => setForm({ ...form, sync_enabled: e.target.checked })} data-testid="cd-sync-enabled" />} /></Tip></>}>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <TextField size="small" label="כתובת ה-API" value={form.base_url} onChange={e => setForm({ ...form, base_url: e.target.value })} disabled={!canWrite}
                        sx={{ gridColumn: { md: '1 / -1' } }} inputProps={{ dir: 'ltr', 'data-testid': 'cd-base-url' }} helperText="https בלבד. ברירת המחדל: SimpleAPI של C-Data" />
                    <TextField size="small" label="משתמש API" value={form.username} onChange={e => setForm({ ...form, username: e.target.value })} disabled={!canWrite}
                        inputProps={{ dir: 'ltr', autoComplete: 'off', 'data-testid': 'cd-username' }} />
                    <TextField size="small" type="password" label="סיסמה" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} disabled={!canWrite}
                        placeholder={s.password_set ? '•••••••• (שמורה)' : ''} inputProps={{ dir: 'ltr', autoComplete: 'new-password', 'data-testid': 'cd-password' }}
                        helperText={s.password_set ? 'ריק = להשאיר את השמורה. נשמרת מוצפנת ולא מוצגת' : 'נשמרת מוצפנת ולא מוצגת'} />
                </Box>
                <Alert severity="info" sx={{ mt: 2 }}>מומלץ: ב-C-Data להגביל את משתמש ה-API לכתובת ה-IP של שרת הפורטל, ולהחליף את הסיסמה אחרי ההגדרה.</Alert>
                {s.last_error && s.last_check_ok === false && <Alert severity="error" sx={{ mt: 1 }}>{s.last_error}</Alert>}
                {canWrite && <Box sx={{ display: 'flex', gap: 1, mt: 2, flexWrap: 'wrap' }}>
                    <Button variant="contained" onClick={save} disabled={!dirty || !!busy} data-testid="cd-save">שמירה</Button>
                    <TipButton help="נכנס ל-C-Data וקורא את כרטיס המשווק (PingPong + GetReseller) — שום דבר לא משתנה" variant="outlined"
                        startIcon={busy === 'test' ? <CircularProgress size={14} /> : <TestIcon />} onClick={test} disabled={!!busy || !form.username} data-testid="cd-check">
                        בדיקת חיבור{dirty ? ' (לפי הטופס)' : ''}</TipButton>
                </Box>}
                {check && <Alert severity={check.ok ? 'success' : 'error'} sx={{ mt: 2 }} onClose={() => setCheck(null)} data-testid="cd-check-result">{check.text}</Alert>}
            </Card>

            <Card title="סנכרון" help={HELP.sync} right={running && <Chip size="small" color="info" icon={<CircularProgress size={12} />} label="רץ עכשיו" />}>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(5, 1fr)' }, mb: 2 }}>
                    <TextField size="small" type="number" label="לקוחות ומנויים כל (דקות)" value={opts.customers_minutes} onChange={setO('customers_minutes')} disabled={!canWrite}
                        inputProps={{ min: 0, max: 1440 }} helperText="0 = רק ידני. כ-90 קריאות לסבב (אחת ללקוח)" />
                    <TextField size="small" type="number" label="חשבוניות כל (שעות)" value={opts.invoices_hours} onChange={setO('invoices_hours')} disabled={!canWrite}
                        inputProps={{ min: 0, max: 720 }} helperText="0 = רק ידני. כולל מסגרות האשראי" />
                    <TextField size="small" type="number" label="מחירון כל (שעות)" value={opts.catalog_hours} onChange={setO('catalog_hours')} disabled={!canWrite}
                        inputProps={{ min: 0, max: 2160 }} helperText="0 = רק ידני. כ-2MB — פעם בשבוע מספיק" />
                    <TextField size="small" type="number" label="חשבוניות לאחור (חודשים)" value={opts.history_months} onChange={setO('history_months')} disabled={!canWrite}
                        inputProps={{ min: 1, max: 36 }} helperText="חודש סגור נקרא פעם אחת — לא משתנה" />
                    <Tip title="כמה זמן נשמר «יומן פעולות» — כל פעולה במודול ומי עשה אותה (30–3650 ימים). נמחק פעם ביום">
                        <TextField size="small" type="number" label="יומן פעולות (ימים)" value={opts.activity_days} onChange={setO('activity_days')} disabled={!canWrite}
                            inputProps={{ min: 30, max: 3650 }} helperText="ברירת מחדל: שנה" data-testid="cd-activity-days" /></Tip>
                </Box>
                <Table size="small"><TableHead><TableRow><TableCell>חלק</TableCell><TableCell>אחרון</TableCell><TableCell>תוצאה</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{PARTS.map(p => { const e = s.last_sync?.[p.key]; return <TableRow key={p.key}>
                        <TableCell><Tip title={HELP.syncPart[p.key]}><span>{p.label}</span></Tip></TableCell>
                        <TableCell>{e ? `${dt(e.at)} (${ago(e.at)})${e.trigger === 'manual' ? ' · ידני' : ''}` : 'עוד לא'}</TableCell>
                        <TableCell>{!e ? '' : e.ok ? <Typography variant="body2" dir="auto">{Object.entries(e.counts || {}).filter(([k]) => k !== 'guard').map(([k, v]) => `${k}: ${v}`).join(' · ')}</Typography>
                            : <Typography variant="body2" color="error">{e.error}</Typography>}
                            {e?.counts?.guard === true && <Typography variant="caption" color="warning.main" display="block">הרשימה קצרה בהרבה מהקודמת — לקוחות לא סומנו כמוסרים. אם זה נכון, הסנכרון הבא באותו גודל יתקבל.</Typography>}</TableCell>
                        <TableCell>{canWrite && <TipButton help={HELP.syncPart[p.key]} size="small" startIcon={busy === `sync${p.key}` ? <CircularProgress size={12} /> : <SyncIcon />}
                            disabled={!!busy || running || !s.configured} onClick={() => syncNow(p.key)} data-testid={`cd-sync-${p.key}`}>עכשיו</TipButton>}</TableCell>
                    </TableRow>; })}</TableBody></Table>
                {canWrite && <TipButton help={HELP.sync} sx={{ mt: 1 }} variant="outlined" startIcon={<SyncIcon />} disabled={!!busy || running || !s.configured} onClick={() => syncNow()}>
                    סנכרון של הכול עכשיו</TipButton>}
            </Card>

            <Card title="התראות" help="מה נבדק בכל בוקר (05:00 UTC — 08:00 בשעון קיץ) בעותק של הפורטל ונשלח במייל פעם אחת לכל פריט; שינויים שלא נעשו מהפורטל — מיד אחרי הקריאה שמצאה אותם. אותם פריטים בפעמון ובדף הסקירה"
                right={<FormControlLabel disabled={!canWrite} label={a.enabled ? 'מייל יומי פעיל' : 'מייל יומי כבוי'} control={<Switch checked={a.enabled} onChange={e => setA({ enabled: e.target.checked })} />} />}>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Box sx={{ gridColumn: { md: '1 / -1' } }}>
                        <RecipientsPicker label="נמענים" disabled={!canWrite} value={a.recipients.split(/[,;\s]+/).filter(Boolean)}
                            onChange={v => setA({ recipients: v.join(', ') })} helperText="ריק = כל קבוצת Creator. גם הודעה על כל פעולה שבוצעה ב-C-Data נשלחת אליהם" />
                    </Box>
                    <Tip title="כמה ימים לפני סוף תקופת ההתחייבות להתריע (אפשר כמה — למשל 30 ו-7)">
                        <TextField size="small" label="חידוש: ימים לפני" value={a.renewal_days.join(', ')} disabled={!canWrite} fullWidth
                            onChange={e => setA({ renewal_days: e.target.value.split(/[,\s]+/).map(Number).filter(n => n > 0 && n <= 180).slice(0, 5) })} helperText="מופרדים בפסיקים, עד 5 ערכים" /></Tip>
                    <Tip title="להתריע כשלקוח ניצל את האחוז הזה ממסגרת האשראי. 0 = לא"><TextField size="small" type="number" label="אשראי: אחוז ניצול" value={a.credit_percent} disabled={!canWrite}
                        onChange={e => setA({ credit_percent: Number(e.target.value) })} inputProps={{ min: 0, max: 100 }} fullWidth /></Tip>
                    <Tip title="כמה ימים לפני סוף הגנת המחיר להתריע. 0 = לא"><TextField size="small" type="number" label="הגנת מחיר: ימים לפני" value={a.price_protection_days} disabled={!canWrite}
                        onChange={e => setA({ price_protection_days: Number(e.target.value) })} inputProps={{ min: 0, max: 365 }} fullWidth /></Tip>
                    <Box>
                        <Tip title={'מנוי שנרכש / הוגדל וחלון הביטול עם החזר עוד פתוח — כדי לבדוק שזה נכון לפני שהוא נסגר'}><FormControlLabel disabled={!canWrite} label="חלון ביטול פתוח"
                            control={<Switch checked={a.refund_window} onChange={e => setA({ refund_window: e.target.checked })} />} /></Tip>
                        <Tip title="מנוי שהאספקה שלו אצל Microsoft נכשלה"><FormControlLabel disabled={!canWrite} label="אספקה שנכשלה"
                            control={<Switch checked={a.failed_provisioning} onChange={e => setA({ failed_provisioning: e.target.checked })} />} /></Tip>
                        <Tip title="מנויים בהתחייבות חודשית (P1M) מתחדשים כל חודש ואפשר לשנות אותם בכל חודש — בדרך כלל אין צורך בהתראה עליהם"><FormControlLabel disabled={!canWrite}
                            label="חידוש גם למנויים חודשיים" control={<Switch checked={a.renewal_monthly} onChange={e => setA({ renewal_monthly: e.target.checked })} />} /></Tip>
                        <Tip title={'שינוי בחשבון (כמות, חידוש, מנוי חדש / שנעלם, פרטי לקוח, מסגרת אשראי) שאין פעולה מהפורטל שמסבירה אותו — בפעמון, בסקירה ובמייל מיד אחרי הקריאה שמצאה אותו (גם כשהמייל היומי כבוי), עד שמסמנים «נבדק»'}>
                            <FormControlLabel disabled={!canWrite} label="שינויים שלא נעשו מהפורטל" data-testid="cd-alert-outside"
                                control={<Switch checked={a.outside_changes} onChange={e => setA({ outside_changes: e.target.checked })} />} /></Tip>
                        <Tip title="רישיונות שנקנו דרך C-Data ולא מוקצים לאף משתמש ב-Microsoft 365 (חברות משויכות עם חיבור Microsoft 365). מתריע שוב כשהמספר משתנה">
                            <FormControlLabel disabled={!canWrite} label="רישיונות פנויים"
                                control={<Switch checked={a.unused_licences} onChange={e => setA({ unused_licences: e.target.checked })} />} /></Tip>
                    </Box>
                </Box>
                {canWrite && <Button variant="contained" sx={{ mt: 2 }} onClick={save} disabled={!dirty || !!busy}>שמירה</Button>}
            </Card>
        </Box>
    );
};

/** the safety switch: changes in the live account are blocked until a Creator turns it on (typed «מאשר») */
export const CdWritesSwitch: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const creator = !!user?.is_superuser;
    const [s, setS] = useState<CdSettings | null>(null);
    const [ask, setAsk] = useState(false);
    const [typed, setTyped] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => { api.cdSettings().then(setS).catch(() => undefined); }, []);
    if (!s) return null;
    const set = async (on: boolean) => {
        setBusy(true);
        try { setS(await api.cdSetWrites(on, typed)); setAsk(false); setTyped(''); enqueueSnackbar(on ? 'שינויים ב-C-Data מותרים' : 'שינויים ב-C-Data חסומים', { variant: on ? 'warning' : 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לשנות'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Card title="מתג בטיחות: שינויים ב-C-Data" testid="cd-writes" help="החשבון ב-C-Data הוא חשבון הרכש החי: רכישה, הגדלה או ביטול עולים כסף ומחייבים לשנה. כל עוד המתג כבוי, הפורטל רק קורא — אפשר לראות תצוגה מקדימה של כל פעולה אבל לא לבצע"
            right={<Chip icon={s.writes_enabled ? <UnlockIcon /> : <LockIcon />} color={s.writes_enabled ? 'warning' : 'success'}
                label={s.writes_enabled ? 'שינויים מותרים' : 'שינויים חסומים — קריאה בלבד'} data-testid="cd-writes-state" />}>
            <Typography variant="body2" sx={{ mb: 1 }}>
                גם כשהמתג פעיל, כל פעולה דורשת: הרשאה לפעולה (שינויים במנויים / לקוחות / ניהול המשווק), סיבה, אישור (ולפעולות שאי אפשר לבטל — הקלדת השם המדויק),
                לכל היותר 30 שינויים בשעה למשתמש. כל פעולה נרשמת ב«יומן פעולות», ביומן הביקורת ונשלחת במייל.
            </Typography>
            {s.writes_changed_at && <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>שונה לאחרונה: {dt(s.writes_changed_at)} ע״י {s.writes_changed_by}</Typography>}
            {!creator && <Alert severity="info">רק Creator יכול לשנות את המתג.</Alert>}
            {creator && (s.writes_enabled
                ? <Button variant="contained" color="success" startIcon={<LockIcon />} onClick={() => set(false)} disabled={busy} data-testid="cd-writes-off">חסימת שינויים (קריאה בלבד)</Button>
                : <Button variant="outlined" color="warning" startIcon={<UnlockIcon />} onClick={() => setAsk(true)} disabled={busy || !s.configured} data-testid="cd-writes-on">לאפשר שינויים…</Button>)}
            <Dialog open={ask} onClose={() => setAsk(false)} maxWidth="xs" fullWidth>
                <DialogTitle>לאפשר שינויים בחשבון C-Data החי?</DialogTitle>
                <DialogContent>
                    <Alert severity="warning" sx={{ mb: 2 }}>מהרגע הזה משתמשים עם הרשאה יוכלו לרכוש, לשנות כמויות ולבטל מנויים — בכסף אמיתי. מומלץ לכבות שוב כשמסיימים.</Alert>
                    <TextField fullWidth size="small" label="להקלדה: מאשר" value={typed} onChange={e => setTyped(e.target.value)} inputProps={{ 'data-testid': 'cd-writes-confirm' }} />
                </DialogContent>
                <DialogActions><Button onClick={() => setAsk(false)}>ביטול</Button>
                    <Button color="warning" variant="contained" disabled={typed.trim() !== 'מאשר' || busy} onClick={() => set(true)}>הפעלה</Button></DialogActions>
            </Dialog>
        </Card>
    );
};

/** every call of the portal to C-Data — method, time, size, result; never the content */
export const CdRequestsLog: React.FC = () => {
    const [rows, setRows] = useState<CdRequestRow[] | null>(null);
    const [open, setOpen] = useState(false);
    const [writes, setWrites] = useState(false);
    useEffect(() => { if (open) api.cdRequests(500).then(setRows).catch(() => setRows([])); }, [open]);
    const shown = (rows || []).filter(r => !writes || r.write);
    return (
        <Card title="יומן הקריאות ל-C-Data" help={HELP.requestsLog} right={<Button size="small" onClick={() => setOpen(!open)} data-testid="cd-requests-toggle">{open ? 'הסתרה' : 'הצגה'}</Button>}>
            <Collapse in={open} unmountOnExit>
                <FormControlLabel control={<Switch checked={writes} onChange={e => setWrites(e.target.checked)} />} label="רק פעולות כתיבה" />
                <Box sx={{ maxHeight: 420, overflow: 'auto' }}>
                    <Table size="small" stickyHeader><TableHead><TableRow><TableCell>מתי</TableCell><TableCell>מקור</TableCell><TableCell>שיטה</TableCell><TableCell>תוצאה</TableCell>
                        <TableCell>גודל</TableCell><TableCell>זמן</TableCell><TableCell>מי</TableCell></TableRow></TableHead>
                        <TableBody>{shown.map(r => <TableRow key={r.id}>
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(r.created_at)}</TableCell><TableCell>{SOURCE[r.source || ''] || r.source}</TableCell>
                            <TableCell dir="ltr">{r.method}{r.write && <Chip size="small" color="warning" label="כתיבה" sx={{ ml: 1, height: 18 }} />}</TableCell>
                            <TableCell>{r.error ? <Typography variant="caption" color="error">{r.status || ''} {r.error}</Typography> : r.status}</TableCell>
                            <TableCell>{r.size != null ? `${Math.round(r.size / 1024)} KB` : ''}</TableCell><TableCell>{r.duration_ms != null ? `${r.duration_ms} ms` : ''}</TableCell>
                            <TableCell>{r.user_name || 'אוטומטי'}</TableCell></TableRow>)}</TableBody></Table>
                </Box>
            </Collapse>
        </Card>
    );
};
