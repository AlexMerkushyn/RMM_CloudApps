/**
 * «ניהול» → «סנכרון עובדים ↔ Priority» (backend routers/priority_sync.py, docs/PRIORITY_SYNC.md):
 *   הגדרות  — every rule of the sync and of deletions; the Priority columns with their names on the portal and direction
 *   חברות   — which companies sync, last run, «בדיקה» / «סנכרון עכשיו»
 *   מחיקות  — employees waiting for deletion (cancel) and the history
 *   יומן    — every run and what it changed
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, InputAdornment,
    MenuItem, Paper, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import { PlayArrow as RunIcon, Save as SaveIcon, Search as CheckIcon, Undo as CancelIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { PsCompany, PsDeletion, PsOptions, PsRun, PsSettings } from '../../types/prioritySync';
import { apiErrorText } from '../../utils/passwords';
import { RunRows } from '../PrioritySync/RunRows';
import { CustomerPicker } from '../PrioritySync/CustomerPicker';
import { STATUS } from '../PrioritySync/psLabels';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const DIR: Record<string, string> = { both: 'שני הכיוונים', from_priority: 'מ-Priority לפורטל', to_priority: 'מהפורטל ל-Priority', off: 'לא מסונכרן' };

const Toggle: React.FC<{ label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }> = ({ label, hint, checked, onChange, disabled }) => (
    <FormControlLabel disabled={disabled} control={<Switch checked={checked} onChange={e => onChange(e.target.checked)} />}
        label={<Box><Typography variant="body2">{label}</Typography>{hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}</Box>} />
);

const OPS: Record<string, string> = {
    customers_all: 'כל הלקוחות (עותק)', customers_some: 'לקוחות נבחרים', customer: 'בדיקת לקוח', contacts: 'אנשי קשר של לקוח', contacts_batch: 'אנשי קשר — 20 לקוחות בקריאה',
    contact_create: 'יצירת איש קשר', contact_update: 'עדכון איש קשר', contact_delete: 'מחיקת איש קשר', customer_update: 'עדכון לקוח',
};

/** Priority calls of this module per day (the API is paid per call) and our copy of the customers. */
const UsageCard: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [u, setU] = useState<{ days: { day: string; calls: Record<string, number>; total: number }[]; customers_fetched_at: string | null } | null>(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.psUsage().then(setU).catch(() => undefined), []);
    useEffect(() => { load(); }, [load]);
    if (!u) return null;
    // only this module's ops — the same Redis day also counts «קריאות שירות», Mail2Priority, WhatsApp and «עוזר קולי»
    // (all modules together: «חיבור ל-Priority» → «מי משתמש בחיבור»)
    const ops = Array.from(new Set(u.days.flatMap(d => Object.keys(d.calls)))).filter(o => o in OPS);
    const mine = (d: { calls: Record<string, number> }) => ops.reduce((a, o) => a + (d.calls[o] || 0), 0);
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="ps-usage">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>קריאות ל-Priority (המודול הזה) — 14 ימים: {u.days.reduce((a, d) => a + mine(d), 0)}</Typography>
                <Typography variant="body2" color="text.secondary">עותק הלקוחות: {dt(u.customers_fetched_at)}</Typography>
                <Button size="small" disabled={busy} onClick={async () => {
                    setBusy(true);
                    try { const r = await api.psRefreshCustomers(); enqueueSnackbar(`עודכנו ${r.customers} לקוחות (קריאה אחת)`, { variant: 'success' }); load(); }
                    catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                    setBusy(false);
                }}>רענון עותק הלקוחות</Button>
            </Box>
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>
                הלקוחות נשמרים בפורטל ומתעדכנים בקריאה אחת; אנשי קשר נקראים 20 לקוחות בקריאה; מפתח איש קשר חדש מגיע בתשובה ליצירה. שאר המודולים נספרים בנפרד — הכול יחד ב«חיבור ל-Priority».
            </Typography>
            {ops.length === 0 ? <Typography variant="body2" color="text.secondary">אין קריאות</Typography> : (
                <Box sx={{ overflow: 'auto' }}><Table size="small">
                    <TableHead><TableRow><TableCell>יום</TableCell>{ops.map(o => <TableCell key={o} sx={{ fontSize: 12 }}>{OPS[o] || o}</TableCell>)}<TableCell>סה"כ</TableCell></TableRow></TableHead>
                    <TableBody>{u.days.filter(d => mine(d)).map(d => (
                        <TableRow key={d.day}><TableCell>{new Date(d.day).toLocaleDateString('he-IL')}</TableCell>{ops.map(o => <TableCell key={o}>{d.calls[o] || ''}</TableCell>)}<TableCell sx={{ fontWeight: 700 }}>{mine(d)}</TableCell></TableRow>
                    ))}</TableBody>
                </Table></Box>
            )}
        </Paper>
    );
};

const SettingsTab: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<PsSettings | null>(null);
    const [o, setO] = useState<PsOptions | null>(null);
    const [q, setQ] = useState('');
    useEffect(() => { api.psSettings().then(d => { setData(d); setO(d.options); }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })); }, [enqueueSnackbar]);
    if (!data || !o) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const set = (p: Partial<PsOptions>) => setO({ ...o, ...p });
    const setDel = (p: Partial<PsOptions['delete']>) => setO({ ...o, delete: { ...o.delete, ...p } });
    const setSite = (p: Partial<PsOptions['site']>) => setO({ ...o, site: { ...o.site, ...p } });
    const setPol = (p: Partial<PsOptions['site']['password']>) => setO({ ...o, site: { ...o.site, password: { ...o.site.password, ...p } } });
    const setField = (col: string, p: Partial<PsOptions['fields'][string]>) => setO({ ...o, fields: { ...o.fields, [col]: { ...o.fields[col], ...p } } });
    const save = async () => {
        if (o.enabled && !data.options.enabled && !window.confirm('הסנכרון יכתוב לאנשי הקשר ב-Priority (הייצור). להפעיל? מומלץ להריץ «בדיקה» לחברה קודם.')) return;
        try { const r = await api.psSaveSettings(o); setO(r.options); setData({ ...data, options: r.options }); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const cols = data.columns.filter(c => !q || c.column.toLowerCase().includes(q.toLowerCase()) || o.fields[c.column]?.label.includes(q) || c.label.includes(q));
    const d = !canWrite;
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="ps-settings">
            {!o.enabled && <Alert severity="info">הסנכרון כבוי. «בדיקה» לחברה (לשונית «חברות») מראה מה ישתנה בלי לכתוב דבר.</Alert>}
            <UsageCard />
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 1.5 }}>
                <Typography variant="subtitle1" fontWeight={700}>סנכרון</Typography>
                <Alert severity="info" icon={false} sx={{ py: 0.5 }} data-testid="ps-model">
                    <b>איך זה עובד</b> (2026-10-19):
                    <ul style={{ margin: '4px 0', paddingInlineStart: 18 }}>
                        <li><b>קבלה מ-Priority</b> — הסנכרון האוטומטי ו«קבלת נתונים מ-Priority» רק קוראים. Priority היא הרשימה הראשית; שינויים בפורטל שעוד לא נשלחו נשארים, ואם Priority שינתה את אותו שדה — העובד מסומן «סתירה» ומישהו בוחר.</li>
                        <li><b>שליחה ל-Priority</b> — רק בכפתורי «שליחה ל-Priority» בדף «עובדים»: עובדים חדשים, שינויים, סיסמאות, סטטוסים. לעובד בלי סיסמה לאתר נוצרת סיסמה בשליחה.</li>
                        <li><b>אף אחד לא מקושר לבד</b> — עובד שנראה כמו איש קשר / עובד אחר (מייל ← טלפון ← שם, מכל מקור) מוצג כ«הצעת קישור»; מאחדים אחרי השוואה, או «לא אותו אדם».</li>
                        <li><b>נכתב מיד בלחיצה</b> — VIP («קוד תפקיד»), «גישה לאתר הלקוחות», «משתמש ראשי באתר הלקוחות», שליחת סיסמה; ובלילה — «לא פעיל» למי שעזב ב-Microsoft 365 / AD (אם הופעל אצלם).</li>
                    </ul>
                </Alert>
                <Typography variant="subtitle2">קבלה מ-Priority</Typography>
                <Toggle disabled={d} label="סנכרון אוטומטי פעיל" hint="כבוי — לא רץ סנכרון אוטומטי וגם לא «קבלת נתונים מ-Priority»; מחיקות שכבר ממתינות ממשיכות" checked={o.enabled} onChange={v => set({ enabled: v })} />
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)' } }}>
                    <TextField disabled={d} size="small" type="number" label="כל כמה שעות" value={o.interval_hours} onChange={e => set({ interval_hours: Number(e.target.value) })}
                        InputProps={{ endAdornment: <InputAdornment position="end">שעות</InputAdornment> }} inputProps={{ min: 1 }} helperText="ברירת מחדל 48" />
                    <TextField disabled={d} select size="small" label="אילו חברות" value={o.companies} onChange={e => set({ companies: e.target.value as PsOptions['companies'] })}>
                        <MenuItem value="selected">רק חברות שהופעלו (לשונית «חברות»)</MenuItem><MenuItem value="all">כל חברה עם מספר לקוח ב-Priority</MenuItem>
                    </TextField>
                </Box>
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Toggle disabled={d} label="איש קשר שאין לו עובד (ולא דומה לאף עובד) → עובד חדש בפורטל" checked={o.create_on_portal} onChange={v => set({ create_on_portal: v })} />
                    <Toggle disabled={d} label="לייבא גם אנשי קשר לא פעילים (כלא פעילים)" checked={o.import_inactive} onChange={v => set({ import_inactive: v })} />
                </Box>
                <Typography variant="subtitle2">שליחה ל-Priority</Typography>
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Toggle disabled={d} label="עובד בלי איש קשר → איש קשר חדש ב-Priority" hint="לכל מקור: הוזן, Excel, Microsoft 365, AD. כבוי — העובדים האלה מסומנים «לא יישלח» עם הסיבה" checked={o.create_in_priority} onChange={v => set({ create_in_priority: v })} />
                    <Toggle disabled={d} label="סטטוס: «לא פעיל» בפורטל ↔ «לא פעיל» ב-Priority" hint="מ-Priority — בקבלה; שינוי בפורטל — בשליחה. כבוי — «לא פעיל» מסומן «לא יישלח»" checked={o.status_sync} onChange={v => set({ status_sync: v })} />
                </Box>
                <TextField disabled={d} size="small" type="number" label="עותק הלקוחות מ-Priority — לרענן כשהוא ישן מ" value={o.customers.cache_hours} sx={{ maxWidth: 320 }}
                    onChange={e => set({ customers: { ...o.customers, cache_hours: Number(e.target.value) } })} InputProps={{ endAdornment: <InputAdornment position="end">שעות</InputAdornment> }}
                    helperText="הבוחר, ההתאמה והייבוא קוראים את העותק — בלי קריאות ל-Priority" />
                <TextField disabled={d} size="small" type="number" label="הגבלת רענון ידני של העותק — לא יותר מפעם ב" value={o.customers.refresh_min_minutes ?? 10} sx={{ maxWidth: 320 }}
                    inputProps={{ min: 0, max: 1440 }}
                    onChange={e => set({ customers: { ...o.customers, refresh_min_minutes: e.target.value === '' ? 10 : Number(e.target.value) } })}
                    InputProps={{ endAdornment: <InputAdornment position="end">דקות</InputAdornment> }}
                    helperText="כל רענון ידני / סנכרון מהמסך הוא קריאה בתשלום ל-Priority. בתוך הזמן הזה נעשה שימוש בעותק הקיים. 0 = ללא הגבלה. הסנכרון המתוזמן לא מוגבל." />
                <TextField disabled={d} select size="small" label="איש קשר מקושר שנמחק ב-Priority" value={o.priority_missing} sx={{ maxWidth: 420 }}
                    onChange={e => set({ priority_missing: e.target.value as PsOptions['priority_missing'] })}>
                    <MenuItem value="terminate">לסמן את העובד כלא פעיל</MenuItem><MenuItem value="unlink">רק לבטל את הקישור</MenuItem><MenuItem value="ignore">לא לעשות דבר</MenuItem>
                </TextField>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 1.5 }} data-testid="ps-site">
                <Typography variant="subtitle1" fontWeight={700}>אתר הלקוחות — איש קשר וסיסמה</Typography>
                <Typography variant="body2" color="text.secondary">לאנשי קשר חדשים ולעובדים שאושרו (מ-Microsoft 365 / AD) בלבד — אנשי קשר קיימים לא משתנים.</Typography>
                <Toggle disabled={d} label="לסמן «גישה לאתר הלקוחות»" checked={o.site.contact_flag} onChange={v => setSite({ contact_flag: v })} />
                <Toggle disabled={d} label="ליצור «סיסמה לאתר» כשאין" hint="הסיסמה נשמרת מוצפנת; רואים אותה רק בעלי ההרשאה «סיסמאות לאתר של העובדים»" checked={o.site.password_auto} onChange={v => setSite({ password_auto: v })} />
                <Typography variant="body2" fontWeight={600}>כללי הסיסמה (גם ליצירה ידנית בדף «עובדים»)</Typography>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(5, 1fr)' } }}>
                    {([['length', 'אורך (עד 16)'], ['upper', 'אותיות גדולות לפחות'], ['lower', 'אותיות קטנות לפחות'], ['digits', 'ספרות לפחות'], ['symbols', 'סימנים לפחות']] as const).map(([k, label]) => (
                        <TextField key={k} disabled={d} size="small" type="number" label={label} value={o.site.password[k]}
                            onChange={e => setPol({ [k]: Number(e.target.value) })} inputProps={{ min: 0, max: 16 }} />
                    ))}
                </Box>
                <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField disabled={d} size="small" label="אילו סימנים" value={o.site.password.symbol_set} onChange={e => setPol({ symbol_set: e.target.value })}
                        inputProps={{ dir: 'ltr' }} sx={{ width: 200 }} helperText="הסימנים + # & אינם נכללים אף פעם" />
                    <Toggle disabled={d} label="בלי תווים דומים (O/0, I/l/1)" checked={o.site.password.no_ambiguous} onChange={v => setPol({ no_ambiguous: v })} />
                </Box>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 1.5 }}>
                <Typography variant="subtitle1" fontWeight={700}>מחיקת עובדים</Typography>
                <Toggle disabled={d} label="מחיקת עובד מוחקת את איש הקשר ב-Priority" hint="אחרי תקופת ההמתנה; כבוי — העובד נמחק מיד מהפורטל בלבד" checked={o.delete.enabled} onChange={v => setDel({ enabled: v })} />
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' } }}>
                    <TextField disabled={d || !o.delete.enabled} size="small" type="number" label="ימי המתנה עד המחיקה" value={o.delete.delay_days}
                        onChange={e => setDel({ delay_days: Number(e.target.value) })} inputProps={{ min: 0, max: 90 }} helperText="ברירת מחדל 7; 0 = בסנכרון הבא" />
                    <TextField disabled={d || !o.delete.enabled} select size="small" label="מה קורה ב-Priority" value={o.delete.mode} onChange={e => setDel({ mode: e.target.value as 'delete' | 'inactive' })}>
                        <MenuItem value="delete">מחיקת איש הקשר</MenuItem><MenuItem value="inactive">סימון «לא פעיל» בלבד</MenuItem>
                    </TextField>
                    <TextField disabled={d || !o.delete.enabled} select size="small" label="על מי חלה ההמתנה" value={o.delete.scope} onChange={e => setDel({ scope: e.target.value as 'linked' | 'all' })}>
                        <MenuItem value="linked">עובדים שיש להם איש קשר ב-Priority</MenuItem><MenuItem value="all">כל עובד של חברה מסונכרנת</MenuItem>
                    </TextField>
                </Box>
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Toggle disabled={d || !o.delete.enabled} label="Priority סירב למחוק (מסמכים מקושרים) → «לא פעיל»" checked={o.delete.fallback_inactive} onChange={v => setDel({ fallback_inactive: v })} />
                    <Toggle disabled={d || !o.delete.enabled} label="נדרשת הרשאת «מחיקת עובד שמסונכרן»" hint="משתמשים והרשאות ← קבוצות והרשאות" checked={o.delete.require_permission} onChange={v => setDel({ require_permission: v })} />
                    <Toggle disabled={d || !o.delete.enabled} label="מייל לחברי קבוצת Creator על כל מחיקה" hint="מי נמחק, מי מחק, עד מתי אפשר לבטל + קישור לביטול" checked={o.delete.notify_creators} onChange={v => setDel({ notify_creators: v })} />
                    <Toggle disabled={d || !o.delete.enabled} label="מייל כשהמחיקה בוצעה" checked={o.delete.notify_done} onChange={v => setDel({ notify_done: v })} />
                </Box>
                <TextField disabled={d || !o.delete.enabled} size="small" label="נמענים נוספים (מופרדים בפסיק)" value={o.delete.extra_recipients} onChange={e => setDel({ extra_recipients: e.target.value })} inputProps={{ dir: 'ltr' }} />
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>שדות — כל העמודות של איש קשר ב-Priority ({data.columns.length})</Typography>
                    <TextField size="small" placeholder="חיפוש…" value={q} onChange={e => setQ(e.target.value)} />
                </Box>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>
                    כל עמודה היא שדה ב«עובדים» של החברה. השם כאן הוא ברירת המחדל לחברות חדשות; בכל חברה אפשר לשנות אותו ב«עובדים ← שדות». סיסמת אתר הלקוחות (EPIL_SITEPASS) לא מסונכרנת לעולם.
                </Typography>
                <Box sx={{ maxHeight: 520, overflow: 'auto' }}>
                    <Table size="small" stickyHeader data-testid="ps-columns">
                        <TableHead><TableRow><TableCell>עמודה ב-Priority</TableCell><TableCell>שם בפורטל</TableCell><TableCell>סוג</TableCell><TableCell>כיוון</TableCell></TableRow></TableHead>
                        <TableBody>{cols.map(c => (
                            <TableRow key={c.column}>
                                <TableCell dir="ltr" sx={{ fontFamily: 'monospace', fontSize: 12 }}>{c.column}{c.builtin && <Chip size="small" label="שדה מערכת" sx={{ ml: 1, height: 18 }} />}</TableCell>
                                <TableCell><TextField disabled={d} size="small" variant="standard" value={o.fields[c.column]?.label || ''} onChange={e => setField(c.column, { label: e.target.value })} fullWidth /></TableCell>
                                <TableCell sx={{ fontSize: 12 }}>{c.type}{c.max_length ? ` · ${c.max_length}` : ''}</TableCell>
                                <TableCell>
                                    <TextField disabled={d} select size="small" variant="standard" value={o.fields[c.column]?.direction || 'both'} onChange={e => setField(c.column, { direction: e.target.value as PsOptions['fields'][string]['direction'] })}>
                                        {Object.keys(DIR).filter(k => c.writable || !['both', 'to_priority'].includes(k)).map(k => <MenuItem key={k} value={k}>{DIR[k]}</MenuItem>)}
                                    </TextField>
                                    {!c.writable && <Tooltip title="Priority מחשב את הערך — רק קריאה"><Chip size="small" label="קריאה" sx={{ mr: 0.5, height: 18 }} /></Tooltip>}
                                </TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                </Box>
            </Paper>
            {canWrite && <Box><Button variant="contained" startIcon={<SaveIcon />} onClick={save} data-testid="ps-save">שמירה</Button></Box>}
        </Box>
    );
};

const CompaniesTab: React.FC<{ canRun: boolean; labels: Record<string, string> }> = ({ canRun, labels }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<{ enabled: boolean; interval_hours: number; mode: string; companies: PsCompany[] } | null>(null);
    const [q, setQ] = useState('');
    const [check, setCheck] = useState<{ name: string; run: PsRun | null } | null>(null);
    const [running, setRunning] = useState<string[]>([]);
    const load = useCallback(() => api.psCompanies().then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const doCheck = async (c: PsCompany) => {
        setCheck({ name: c.company, run: null });
        try { setCheck({ name: c.company, run: await api.psCheck(c.company_id) }); } catch (e) { setCheck(null); enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' }); }
    };
    // in the background: the row shows it running until its last run changes, then the result
    const run = async (c: PsCompany) => {
        if (!window.confirm(`לסנכרן עכשיו את ${c.company} עם Priority (${c.custname})? השינויים נכתבים ל-Priority.`)) return;
        try { await api.psRun(c.company_id); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); return; }
        setRunning(r => [...r, c.company_id]);
        const started = Date.now();
        while (Date.now() - started < 180000) {
            await new Promise(r => setTimeout(r, 3000));
            const d2 = await api.psCompanies().catch(() => null);
            const row = d2?.companies.find(x => x.company_id === c.company_id);
            if (row && row.last_run_at && row.last_run_at !== c.last_run_at) {
                setD(d2);
                enqueueSnackbar(`${c.company}: ${row.last_status === 'ok' ? 'הסנכרון הסתיים' : row.last_status === 'partial' ? 'הסתיים עם שגיאות' : `נכשל — ${row.last_error}`} (פרטים ביומן)`,
                    { variant: row.last_status === 'ok' ? 'success' : row.last_status === 'partial' ? 'warning' : 'error' });
                break;
            }
        }
        setRunning(r => r.filter(x => x !== c.company_id));
    };
    const rows = d.companies.filter(c => (!q || c.company.includes(q) || (c.custname || '').includes(q.toUpperCase())));
    return (
        <Box>
            {!d.enabled && <Alert severity="info" sx={{ mb: 1.5 }}>הסנכרון כבוי בהגדרות — אפשר להריץ «בדיקה», אבל לא סנכרון.</Alert>}
            <Box sx={{ display: 'flex', gap: 1, mb: 1, alignItems: 'center' }}>
                <TextField size="small" placeholder="חיפוש חברה / מספר לקוח" value={q} onChange={e => setQ(e.target.value)} />
                <Typography variant="body2" color="text.secondary">כל {d.interval_hours} שעות · {d.mode === 'all' ? 'כל החברות עם מספר לקוח' : 'רק חברות שהופעלו'}</Typography>
            </Box>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto', maxHeight: 'calc(100vh - 330px)' }}>
                <Table size="small" stickyHeader data-testid="ps-companies">
                    <TableHead><TableRow><TableCell>חברה</TableCell><TableCell>לקוח Priority</TableCell><TableCell>סנכרון אוטומטי</TableCell><TableCell>עובדים (מקושרים)</TableCell>
                        <TableCell>סנכרון אחרון</TableCell><TableCell>ממתינים למחיקה</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{rows.map(c => (
                        <TableRow key={c.company_id} hover>
                            <TableCell sx={{ fontWeight: 600 }}>{c.company}</TableCell>
                            <TableCell>{canRun
                                ? <CustomerPicker value={c.custname} onChange={async v => {
                                    try { await api.psSetCustname(c.company_id, v ? v.custname : null); enqueueSnackbar(v ? `שויך ל-${v.custname} · ${v.custdes}` : 'השיוך הוסר', { variant: 'success' }); load(); }
                                    catch (err) { enqueueSnackbar(apiErrorText(err, 'שגיאה'), { variant: 'error' }); }
                                }} />
                                : <span dir="ltr">{c.custname || '—'}</span>}</TableCell>
                            <TableCell><Switch size="small" checked={c.enabled} disabled={!canRun || !c.custname}
                                onChange={async e => { try { await api.psSetCompany(c.company_id, e.target.checked); load(); } catch (err) { enqueueSnackbar(apiErrorText(err, 'שגיאה'), { variant: 'error' }); } }} /></TableCell>
                            <TableCell>{c.employees} ({c.linked})</TableCell>
                            <TableCell>{c.last_status && <Tooltip title={c.last_error || ''}><Chip size="small" label={STATUS[c.last_status]?.label || c.last_status} color={STATUS[c.last_status]?.color} sx={{ ml: 1 }} /></Tooltip>}{dt(c.last_run_at)}</TableCell>
                            <TableCell>{c.waiting || ''}</TableCell>
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                <Button size="small" startIcon={<CheckIcon />} disabled={!c.custname} onClick={() => doCheck(c)}>בדיקה</Button>
                                {canRun && <Button size="small" startIcon={running.includes(c.company_id) ? <CircularProgress size={14} /> : <RunIcon />} disabled={!c.custname || !d.enabled || running.includes(c.company_id)}
                                    onClick={() => run(c)}>{running.includes(c.company_id) ? 'מסנכרן…' : 'סנכרון עכשיו'}</Button>}
                            </TableCell>
                        </TableRow>
                    ))}</TableBody>
                </Table>
            </Paper>
            {check && (
                <Dialog open onClose={() => setCheck(null)} maxWidth="lg" fullWidth>
                    <DialogTitle>בדיקה — {check.name}</DialogTitle>
                    <DialogContent dividers>{check.run ? <RunRows run={check.run} labels={labels} /> : <Box textAlign="center" py={4}><CircularProgress /></Box>}</DialogContent>
                    <DialogActions><Button onClick={() => setCheck(null)}>סגירה</Button></DialogActions>
                </Dialog>
            )}
        </Box>
    );
};

export const DeletionsTable: React.FC<{ rows: PsDeletion[]; canCancel: boolean; onChanged: () => void; showCompany?: boolean }> = ({ rows, canCancel, onChanged, showCompany = true }) => {
    const { enqueueSnackbar } = useSnackbar();
    const cancel = async (x: PsDeletion) => {
        try { await api.psCancelDeletion(x.id); enqueueSnackbar(`המחיקה של ${x.name} בוטלה`, { variant: 'success' }); onChanged(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    const ST: Record<string, { label: string; color: 'warning' | 'success' | 'default' | 'error' }> = {
        pending: { label: 'ממתין', color: 'warning' }, done: { label: 'נמחק', color: 'success' }, cancelled: { label: 'בוטל', color: 'default' }, failed: { label: 'נכשל', color: 'error' },
    };
    return (
        <Table size="small" data-testid="ps-deletions">
            <TableHead><TableRow><TableCell>עובד</TableCell>{showCompany && <TableCell>חברה</TableCell>}<TableCell>מצב</TableCell><TableCell>נמחק על ידי</TableCell>
                <TableCell>יימחק / נמחק</TableCell><TableCell>תוצאה</TableCell><TableCell /></TableRow></TableHead>
            <TableBody>
                {rows.map(x => (
                    <TableRow key={x.id}>
                        <TableCell sx={{ fontWeight: 600 }}>{x.name}<Typography variant="caption" color="text.secondary" display="block" dir="ltr">{x.email}</Typography></TableCell>
                        {showCompany && <TableCell>{x.company}</TableCell>}
                        <TableCell><Chip size="small" label={ST[x.status]?.label || x.status} color={ST[x.status]?.color} /></TableCell>
                        <TableCell>{x.requested_by}<Typography variant="caption" color="text.secondary" display="block">{dt(x.requested_at)}</Typography></TableCell>
                        <TableCell>{x.status === 'pending' ? dt(x.due_at) : x.status === 'cancelled' ? `בוטל ע"י ${x.cancelled_by} · ${dt(x.cancelled_at)}` : dt(x.done_at)}</TableCell>
                        <TableCell sx={{ fontSize: 12 }}>{x.result || (x.mode === 'delete' ? 'יימחק ב-Priority' : 'יסומן «לא פעיל» ב-Priority')}</TableCell>
                        <TableCell>{canCancel && x.status === 'pending' && <Button size="small" startIcon={<CancelIcon />} onClick={() => cancel(x)}>ביטול המחיקה</Button>}</TableCell>
                    </TableRow>
                ))}
                {!rows.length && <TableRow><TableCell colSpan={7}><Typography variant="body2" color="text.secondary">אין</Typography></TableCell></TableRow>}
            </TableBody>
        </Table>
    );
};

const DeletionsTab: React.FC<{ canCancel: boolean }> = ({ canCancel }) => {
    const [status, setStatus] = useState('pending');
    const [rows, setRows] = useState<PsDeletion[]>([]);
    const load = useCallback(() => api.psDeletions(status === 'all' ? undefined : status).then(setRows).catch(() => undefined), [status]);
    useEffect(() => { load(); }, [load]);
    return (
        <Box>
            <TextField select size="small" value={status} onChange={e => setStatus(e.target.value)} sx={{ mb: 1.5, minWidth: 200 }}>
                <MenuItem value="pending">ממתינים</MenuItem><MenuItem value="done">בוצעו</MenuItem><MenuItem value="cancelled">בוטלו</MenuItem><MenuItem value="all">הכול</MenuItem>
            </TextField>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}><DeletionsTable rows={rows} canCancel={canCancel} onChanged={load} /></Paper>
        </Box>
    );
};

const LogTab: React.FC<{ labels: Record<string, string> }> = ({ labels }) => {
    const [runs, setRuns] = useState<PsRun[]>([]);
    const [open, setOpen] = useState<PsRun | null>(null);
    useEffect(() => { api.psRuns().then(setRuns).catch(() => undefined); }, []);
    const TR: Record<string, string> = { schedule: 'אוטומטי', manual: 'ידני', check: 'בדיקה' };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
            <Table size="small" data-testid="ps-runs">
                <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>חברה</TableCell><TableCell>סוג</TableCell><TableCell>מצב</TableCell><TableCell>מה השתנה</TableCell><TableCell>מי</TableCell></TableRow></TableHead>
                <TableBody>{runs.map(r => (
                    <TableRow key={r.id} hover sx={{ cursor: 'pointer' }} onClick={() => api.psRunDetail(r.id).then(setOpen)}>
                        <TableCell>{dt(r.started_at)}</TableCell><TableCell>{r.company}</TableCell><TableCell>{TR[r.trigger] || r.trigger}</TableCell>
                        <TableCell><Tooltip title={r.error || ''}><Chip size="small" label={STATUS[r.status]?.label || r.status} color={STATUS[r.status]?.color} /></Tooltip></TableCell>
                        <TableCell sx={{ fontSize: 12 }}>{['pushed', 'pulled', 'created_priority', 'created_portal', 'status', 'errors'].filter(k => r.counts?.[k]).map(k => `${({ pushed: '→Priority', pulled: '←פורטל', created_priority: 'חדשים ב-Priority', created_portal: 'חדשים בפורטל', status: 'סטטוס', errors: 'שגיאות' } as Record<string, string>)[k]} ${r.counts[k]}`).join(' · ') || '—'}</TableCell>
                        <TableCell>{r.user_name}</TableCell>
                    </TableRow>
                ))}</TableBody>
            </Table>
            {open && <Dialog open onClose={() => setOpen(null)} maxWidth="lg" fullWidth><DialogTitle>{dt(open.started_at)} · {open.custname}</DialogTitle>
                <DialogContent dividers><RunRows run={open} labels={labels} /></DialogContent><DialogActions><Button onClick={() => setOpen(null)}>סגירה</Button></DialogActions></Dialog>}
        </Paper>
    );
};

export const PrioritySyncSection: React.FC = () => {
    const { user } = useAuth();
    const [tab, setTab] = useState(0);
    const [labels, setLabels] = useState<Record<string, string>>({});
    const canSettings = checkPermission(user, 'priority_sync.settings', 'read');
    const canRead = checkPermission(user, 'priority_sync.run', 'read');
    useEffect(() => { if (canSettings) api.psSettings().then(s => setLabels(Object.fromEntries(Object.entries(s.options.fields).map(([k, v]) => [k, v.label])))).catch(() => undefined); }, [canSettings]);
    const tabs = useMemo(() => [
        canSettings && { key: 'settings', label: 'הגדרות' }, canRead && { key: 'companies', label: 'חברות' },
        { key: 'deletions', label: 'מחיקות' }, canRead && { key: 'log', label: 'יומן' },
    ].filter(Boolean) as { key: string; label: string }[], [canSettings, canRead]);
    const cur = tabs[Math.min(tab, tabs.length - 1)]?.key;
    return (
        <Box data-testid="ps-section">
            <Typography variant="h6" fontWeight={700}>סנכרון עובדים ↔ אנשי קשר ב-Priority</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                «עובדים» של כל חברה מול אנשי הקשר של הלקוח שלה ב-Priority (מספר הלקוח מדף הבית). כל הכללים כאן ניתנים לשינוי.
            </Typography>
            <Tabs value={Math.min(tab, tabs.length - 1)} onChange={(_, v) => setTab(v)} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.key} label={t.label} />)}
            </Tabs>
            {cur === 'settings' && <SettingsTab canWrite={checkPermission(user, 'priority_sync.settings', 'write')} />}
            {cur === 'companies' && <CompaniesTab canRun={checkPermission(user, 'priority_sync.run', 'write')} labels={labels} />}
            {cur === 'deletions' && <DeletionsTab canCancel={checkPermission(user, 'priority_sync.cancel', 'write')} />}
            {cur === 'log' && <LogTab labels={labels} />}
        </Box>
    );
};
