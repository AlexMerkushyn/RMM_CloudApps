/**
 * «חיבור והגדרות» of Microsoft 365: the portal's multi-tenant Entra app (with a step-by-step registration guide and the
 * exact redirect address and permissions to add), sync options, the Priority field rules, and the request log.
 */
import React, { useEffect, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, FormControlLabel, IconButton, MenuItem, Paper,
    Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { ContentCopy as CopyIcon, ExpandMore } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M365Request, M365Settings as S } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { dt } from './m365Util';

const Copy: React.FC<{ text: string }> = ({ text }) => {
    const { enqueueSnackbar } = useSnackbar();
    return <Tooltip title="העתקה"><IconButton size="small" onClick={() => navigator.clipboard?.writeText(text).then(() => enqueueSnackbar('הועתק', { variant: 'success', autoHideDuration: 1500 }))}><CopyIcon sx={{ fontSize: 16 }} /></IconButton></Tooltip>;
};

const Code: React.FC<{ children: string }> = ({ children }) => (
    <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', bgcolor: 'action.hover', borderRadius: 1, px: 0.75, fontFamily: 'monospace', fontSize: 13 }} dir="ltr">
        {children}<Copy text={children} />
    </Box>
);

// backend services/m365/employees_sync.py (BUILTIN_COLUMNS, EXTRA): M365 attribute → employee field → Priority contact column
const M365_FIELDS: [string, string, string | null][] = [
    ['displayName', 'שם מלא', 'NAME'], ['mail', 'אימייל', 'EMAIL'], ['mobilePhone', 'טלפון נייד', 'CELLPHONE'], ['businessPhones', 'טלפון עבודה', 'PHONENUM'],
    ['jobTitle', 'תפקיד', 'POSITIONDES'], ['givenName', 'שם פרטי', 'FIRSTNAME'], ['surname', 'שם משפחה', 'LASTNAME'], ['department', 'מחלקה', 'DEPARTMENT'],
    ['manager', 'מנהל/ת (שם המנהל)', 'MANAGERNAME'], ['displayName (לועזית)', 'שם באנגלית', 'ENAME'], ['userPrincipalName', 'שם משתמש', null],
    ['officeLocation', 'מיקום משרד', null], ['employeeId', 'מספר עובד', null], ['city', 'עיר', null],
];

export const M365SettingsTab: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<S | null>(null);
    const [form, setForm] = useState({ enabled: false, client_id: '', client_secret: '', secret_expires: '', home_tenant_id: '' });
    const [opts, setOpts] = useState<S['options'] | null>(null);
    const [busy, setBusy] = useState(false);
    const [log, setLog] = useState<M365Request[] | null>(null);
    const load = () => api.m365Settings().then(x => {
        setS(x);
        setForm({ enabled: x.enabled, client_id: x.client_id || '', client_secret: '', secret_expires: x.secret_expires?.slice(0, 10) || '', home_tenant_id: x.home_tenant_id || '' });
        setOpts(x.options);
    }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }));
    useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
    if (!s || !opts) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const save = async () => {
        setBusy(true);
        try {
            const x = await api.m365SaveSettings({ ...form, secret_expires: form.secret_expires ? `${form.secret_expires}T00:00:00Z` : null, options: opts });
            setS(x); setOpts(x.options); setForm(f => ({ ...f, client_secret: '' }));
            enqueueSnackbar('ההגדרות נשמרו', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); }
        setBusy(false);
    };

    return (
        <Box sx={{ display: 'grid', gap: 2 }}>
            <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }} data-testid="m365-settings">
                <Typography variant="h6" fontWeight={700}>אפליקציית הפורטל ב-Microsoft Entra</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                    אפליקציה אחת, רשומה פעם אחת אצל CloudApps. כל לקוח מאשר אותה בלחיצה (אישור מנהל) — בלי סודות אצל הלקוחות. הפורטל רק קורא נתונים.
                </Typography>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Typography variant="body2" color="text.secondary" sx={{ gridColumn: '1 / -1' }}>
                        החיבור פועל כשמוזנים Client ID ו-Secret. הפעלה וכיבוי — במתג של המודול למעלה.
                    </Typography>
                    <TextField size="small" label="Application (client) ID" value={form.client_id} disabled={!canWrite} onChange={e => setForm({ ...form, client_id: e.target.value })} inputProps={{ dir: 'ltr' }} />
                    <TextField size="small" type="password" label="Client secret (Value)" value={form.client_secret} disabled={!canWrite} onChange={e => setForm({ ...form, client_secret: e.target.value })}
                        placeholder={s.secret_set ? 'נשמר — השאירו ריק כדי לא לשנות' : ''} inputProps={{ dir: 'ltr' }} helperText={s.secret_set ? 'הסוד נשמר מוצפן ולא מוצג' : undefined} />
                    <TextField size="small" type="date" label="תוקף ה-secret" InputLabelProps={{ shrink: true }} value={form.secret_expires} disabled={!canWrite}
                        onChange={e => setForm({ ...form, secret_expires: e.target.value })} helperText={s.secret_days_left !== null ? `נותרו ${s.secret_days_left} ימים — אזהרה תוצג 30 יום לפני` : 'הפורטל יזכיר לחדש לפני שיפוג'} />
                    <TextField size="small" label="Directory (tenant) ID של CloudApps (לא חובה)" value={form.home_tenant_id} disabled={!canWrite} onChange={e => setForm({ ...form, home_tenant_id: e.target.value })} inputProps={{ dir: 'ltr' }} />
                    <TextField size="small" label="כתובת הפורטל לחזרה מ-Microsoft" value={opts.redirect_base} disabled={!canWrite} sx={{ gridColumn: '1 / -1' }}
                        onChange={e => setOpts({ ...opts, redirect_base: e.target.value })} placeholder="https://portal.cloudapps.co.il:4444" inputProps={{ dir: 'ltr' }}
                        helperText="רק כתובת הפורטל, בלי נתיב (בלי /m365/consent). ריק = הכתובת הישירה של הפורטל. את ה-Redirect URI לרישום ב-Azure רואים למטה" />
                </Box>
                <Alert severity="info" sx={{ mt: 2 }} icon={false}>
                    Redirect URI לרישום באפליקציה (Web){(s.redirect_uris || []).length > 1 ? ' — את כולן' : ''}: {(s.redirect_uris || [s.redirect_uri]).map(u => <React.Fragment key={u}><Code>{u}</Code>{' '}</React.Fragment>)}
                    {(s.redirect_uris || []).length > 1 && <Typography variant="caption" display="block" sx={{ mt: 0.5 }}>
                        מי שעובד דרך Cloudflare חוזר מ-Microsoft לכתובת של המנהרה, ומי שעובד ישירות — לכתובת הישירה. אם אחת מהן לא רשומה באפליקציה, Microsoft מציג שגיאה AADSTS50011.
                    </Typography>}
                </Alert>
            </Paper>

            <Accordion disableGutters sx={{ borderRadius: '12px !important', border: 1, borderColor: 'divider', '&:before': { display: 'none' } }} elevation={0} defaultExpanded={!s.client_id}>
                <AccordionSummary expandIcon={<ExpandMore />}><Typography fontWeight={700}>מדריך: רישום האפליקציה ב-Microsoft Entra (פעם אחת, כ-10 דקות)</Typography></AccordionSummary>
                <AccordionDetails>
                    <Box component="ol" sx={{ pr: 2.5, m: 0, '& li': { mb: 1.25 } }}>
                        <li>נכנסים ל-<b>entra.microsoft.com</b> עם מנהל של הטננט של CloudApps ← <b>Applications</b> ← <b>App registrations</b> ← <b>New registration</b>.</li>
                        <li>Name: <Code>CloudApps Portal</Code>. Supported account types: <b>Accounts in any organizational directory (Any Microsoft Entra ID tenant — Multitenant)</b>.</li>
                        <li>Redirect URI: בוחרים <b>Web</b> ומדביקים <Code>{(s.redirect_uris || [s.redirect_uri])[0]}</Code>. {(s.redirect_uris || []).length > 1 ? <>ב-Authentication מוסיפים גם את <Code>{(s.redirect_uris || [])[1]}</Code> (הכניסה דרך Cloudflare).</> : 'אם יש גם כתובת נוספת לפורטל (למשל דרך Cloudflare) — מוסיפים גם אותה עם /m365/consent ב-Authentication.'}</li>
                        <li>לוחצים <b>Register</b> ומעתיקים את <b>Application (client) ID</b> לשדה למעלה.</li>
                        <li><b>API permissions</b> ← <b>Add a permission</b> ← <b>Microsoft Graph</b> ← <b>Application permissions</b>, ומוסיפים:
                            <Table size="small" sx={{ my: 1, maxWidth: 760 }}><TableBody>
                                {s.permissions.map(p => <TableRow key={p.name}><TableCell sx={{ width: 300 }}><Code>{p.name}</Code></TableCell><TableCell>{p.why}</TableCell></TableRow>)}
                            </TableBody></Table>
                            כולן <b>לקריאה בלבד</b>. אחר כך <b>Grant admin consent for CloudApps</b> (כדי לחבר גם את CloudApps עצמה).
                        </li>
                        <li><b>Certificates &amp; secrets</b> ← <b>New client secret</b> (תוקף 24 חודשים) ← מעתיקים את ה-<b>Value</b> (לא את ה-Secret ID) לשדה למעלה, ואת תאריך התפוגה.</li>
                        <li>מפעילים את האינטגרציה ושומרים. עכשיו בלשונית «חברות» לוחצים «חיבור» ליד לקוח ונכנסים עם <b>מנהל גלובלי של הלקוח</b> — Microsoft שואל אם לאשר, לוחצים Accept וחוזרים לפורטל.</li>
                    </Box>
                    <Alert severity="info">לקוח שלא מוכן לאשר אפליקציה חיצונית: ברירת «אפליקציה שהלקוח רשם אצלו» בחלון החיבור (אותן הרשאות, אצלו).</Alert>
                </AccordionDetails>
            </Accordion>

            <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
                <Typography variant="h6" fontWeight={700} gutterBottom>סנכרון ועובדים</Typography>
                <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField select size="small" label="סנכרון יומי בשעה" value={opts.sync_hour} disabled={!canWrite} onChange={e => setOpts({ ...opts, sync_hour: Number(e.target.value) })} sx={{ width: 170 }}>
                        {Array.from({ length: 24 }, (_, h) => <MenuItem key={h} value={h}>{`${h}:00`}</MenuItem>)}
                    </TextField>
                    <FormControlLabel control={<Switch checked={opts.import_unlicensed} disabled={!canWrite} onChange={e => setOpts({ ...opts, import_unlicensed: e.target.checked })} />}
                        label="לייבא ל«עובדים» גם משתמשים ללא רישיון" />
                    <FormControlLabel control={<Switch checked={opts.auto_deactivate} disabled={!canWrite} onChange={e => setOpts({ ...opts, auto_deactivate: e.target.checked })} />}
                        label="עובד שהושבת או הוסר ב-Microsoft 365 — לסמן כלא פעיל ב-Priority אוטומטית" />
                    <FormControlLabel control={<Switch checked={opts.fill_home !== false} disabled={!canWrite} onChange={e => setOpts({ ...opts, fill_home: e.target.checked })} />}
                        label="למלא את «דף הבית» של החברה (דומיינים, כתובת, טלפון, רישיונות) — ערכים שהוזנו ידנית לא משתנים" />
                </Box>
                <TextField select size="small" fullWidth sx={{ mt: 2 }} label="לחיצה על שם הלקוח פותחת את מרכז הניהול של Microsoft 365" value={opts.admin_link || 'partner'}
                    disabled={!canWrite} onChange={e => setOpts({ ...opts, admin_link: e.target.value as 'partner' | 'direct' })} data-testid="m365-admin-link"
                    helperText={(opts.admin_link || 'partner') === 'partner'
                        ? 'גישת שותף (CSP / GDAP): נכנסים עם המשתמש שלכם ב-CloudApps ומגיעים ישר למרכז הניהול של הלקוח — דורש הרשאות ניהול מואצלות (Partner Center ← Customers ← Admin relationships)'
                        : 'כניסה רגילה: נפתח admin.microsoft.com ונכנסים עם חשבון המנהל של הלקוח'}>
                    <MenuItem value="partner">גישת שותף — ישר לטננט של הלקוח (מומלץ ל-CSP)</MenuItem>
                    <MenuItem value="direct">כניסה רגילה עם חשבון המנהל של הלקוח</MenuItem>
                </TextField>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                    משתמשים חדשים ממתינים בלשונית «אישור לעובדים» של החברה. אחרי אישור הם מופיעים ב«עובדים», ול-Priority נשלחים רק בלחיצה על «סנכרון ל-Priority» שם.
                </Typography>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }} data-testid="m365-field-model">
                <Typography variant="h6" fontWeight={700}>שדות: Microsoft 365 ← «עובדים» ← Priority</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    מודל שדות אחד: ערך מ-Microsoft 365 נכנס לשדה של העובד שמקושר לעמודה של איש הקשר ב-Priority, ומשם — רק אחרי אישור («אישור לעובדים») ו«סנכרון ל-Priority» בדף «עובדים» — ל-Priority.
                    שמות השדות, הכיוון של כל עמודה ושאר הכללים: ניהול ← סנכרון עובדים ↔ Priority. ערך ש-Microsoft 365 מספק לא נדרס על ידי Priority בפורטל.
                </Typography>
                <Table size="small" sx={{ maxWidth: 900 }}>
                    <TableHead><TableRow><TableCell>Microsoft 365</TableCell><TableCell>שדה ב«עובדים»</TableCell><TableCell>עמודה ב-Priority</TableCell></TableRow></TableHead>
                    <TableBody>{M365_FIELDS.map(([m, f, p]) => (
                        <TableRow key={m}><TableCell dir="ltr" sx={{ fontFamily: 'monospace', fontSize: 12 }}>{m}</TableCell><TableCell>{f}</TableCell>
                            <TableCell dir="ltr" sx={{ fontFamily: 'monospace', fontSize: 12 }}>{p || <Typography component="span" variant="caption" color="text.secondary">— (רק בפורטל)</Typography>}</TableCell></TableRow>
                    ))}</TableBody>
                </Table>
            </Paper>

            {canWrite && <Box><Button variant="contained" onClick={save} disabled={busy} data-testid="m365-settings-save">שמירה</Button></Box>}

            <Accordion disableGutters elevation={0} sx={{ borderRadius: '12px !important', border: 1, borderColor: 'divider', '&:before': { display: 'none' } }}
                onChange={(_, open) => { if (open && !log) api.m365Requests().then(setLog).catch(() => setLog([])); }}>
                <AccordionSummary expandIcon={<ExpandMore />}><Typography fontWeight={700}>יומן הבקשות ל-Microsoft (14 יום)</Typography></AccordionSummary>
                <AccordionDetails>
                    {!log ? <CircularProgress size={20} /> : (
                        <Box sx={{ maxHeight: 420, overflow: 'auto' }}>
                            <Table size="small" stickyHeader>
                                <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>טננט</TableCell><TableCell>בקשה</TableCell><TableCell>תוצאה</TableCell><TableCell>זמן</TableCell></TableRow></TableHead>
                                <TableBody>{log.map(r => (
                                    <TableRow key={r.id}>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(r.at)}</TableCell><TableCell dir="ltr" sx={{ fontSize: 12 }}>{r.tenant_id?.slice(0, 8)}</TableCell>
                                        <TableCell dir="ltr" sx={{ fontFamily: 'monospace', fontSize: 12, maxWidth: 520, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.path}>{r.method} {r.path}</TableCell>
                                        <TableCell><Tooltip title={r.error || ''}><Chip size="small" label={r.status ?? 'ERR'} color={!r.status || r.status >= 400 ? 'error' : 'success'} variant="outlined" /></Tooltip></TableCell>
                                        <TableCell>{r.duration_ms} ms</TableCell>
                                    </TableRow>
                                ))}</TableBody>
                            </Table>
                        </Box>
                    )}
                </AccordionDetails>
            </Accordion>
        </Box>
    );
};
