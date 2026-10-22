/**
 * «ניהול» → «גישה מרחוק» (Creator): remote access through Cloudflare Tunnel + Access (Duo) and the seamless login.
 * Off by default; saving the switch / port re-renders nginx through the SSL helper. Backend: routers/remote_access.py,
 * services/remote_access.py; docs/REMOTE_ACCESS.md.
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Collapse, FormControlLabel, MenuItem, Paper,
    Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { ExpandLess, ExpandMore, FactCheck as TestIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type RemoteAccessMe, type RemoteAccessOut, type RemoteAccessSettings, type RemoteLogin } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

type Check = { ok: boolean; message: string; details: string[] };

const Section: React.FC<{ title: string; desc?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; testId?: string }> =
    ({ title, desc, actions, children, testId }) => (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2.5 }} data-testid={testId}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', mb: 2, flexWrap: 'wrap' }}>
                <Box sx={{ flex: 1, minWidth: 220 }}>
                    <Typography variant="h6" fontWeight={700}>{title}</Typography>
                    {desc && <Typography variant="body2" color="text.secondary">{desc}</Typography>}
                </Box>
                {actions}
            </Box>
            {children}
        </Paper>
    );

const Words: React.FC<{ label: string; value: string[]; onChange: (v: string[]) => void; help?: string; ltr?: boolean }> = ({ label, value, onChange, help, ltr }) => (
    <Autocomplete multiple freeSolo options={[]} value={value} onChange={(_, v) => onChange((v as string[]).map(x => x.trim()).filter(Boolean))}
        renderTags={(v, getTagProps) => v.map((o, i) => <Chip {...getTagProps({ index: i })} key={o} label={<bdi dir={ltr ? 'ltr' : undefined}>{o}</bdi>} size="small" />)}
        renderInput={p => <TextField {...p} size="small" label={label} helperText={help || 'Enter אחרי כל ערך'} inputProps={{ ...p.inputProps, dir: ltr ? 'ltr' : undefined }} />} />
);

const CheckButton: React.FC<{ label: string; run: () => Promise<Check> }> = ({ label, run }) => {
    const [busy, setBusy] = useState(false);
    const [res, setRes] = useState<Check | null>(null);
    return (
        <Box>
            <Button size="small" variant="outlined" disabled={busy} startIcon={busy ? <CircularProgress size={14} /> : <TestIcon />}
                onClick={async () => { setBusy(true); setRes(null); try { setRes(await run()); } catch (e) { setRes({ ok: false, message: apiErrorText(e, 'הבדיקה נכשלה'), details: [] }); } finally { setBusy(false); } }}>
                {label}
            </Button>
            {res && (
                <Alert severity={res.ok ? 'success' : 'error'} sx={{ mt: 1 }} onClose={() => setRes(null)}>
                    <Typography fontWeight={600}>{res.message}</Typography>
                    {res.details.map((d, i) => <Typography key={i} variant="body2" dir="auto">• {d}</Typography>)}
                </Alert>
            )}
        </Box>
    );
};

const STEPS: [string, React.ReactNode][] = [
    ['ספק זהות Duo', <>Cloudflare Zero Trust ← Settings ← Authentication ← Add new: <b>SAML</b> או <b>OpenID Connect</b> עם האפליקציה «Generic SAML/OIDC» ב-Duo Admin (Duo SSO).</>],
    ['מנהרה', <>Networks ← Tunnels ← Create a tunnel (Cloudflared). מעתיקים את ה-token ומריצים על השרת: <code dir="ltr">sudo bash scripts/install_cloudflared.sh &lt;token&gt;</code></>],
    ['כתובת ציבורית', <>באותה מנהרה ← Public Hostname: למשל <code dir="ltr">portal2.example.com</code> → Service <code dir="ltr">HTTP</code> <code dir="ltr">127.0.0.1:&lt;פורט הכניסה&gt;</code> (למטה).</>],
    ['אפליקציית Access', <>Access ← Applications ← Self-hosted על הכתובת הזו, Policy: Allow + Login method = Duo (ורשימת משתמשים/קבוצה). מעתיקים את <b>Application Audience (AUD) Tag</b>.</>],
    ['נתיבים בלי Access', <><b>חובה: <bdi dir="ltr">/drawio</bdi></b> — אפליקציית Access נפרדת לנתיב <bdi dir="ltr">&lt;הכתובת&gt;/drawio</bdi> עם Policy <b>Bypass</b> ל-Everyone; בלעדיה עורך הדיאגרמות נפתח לבן דרך המנהרה (הוא רץ בחלון מבודד בלי עוגיית Access; שם רק קבצים סטטיים של draw.io). Webhook-ים של מערכות חיצוניות — באותה דרך, לפי הצורך.</>],
    ['כאן', <>ממלאים Team domain, AUD וכתובות, מפעילים ושומרים. אחר כך «בדיקת הכניסה שלי» מתוך portal2.</>],
];

export const RemoteAccessSection: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<RemoteAccessOut | null>(null);
    const [form, setForm] = useState<RemoteAccessSettings | null>(null);
    const [saved, setSaved] = useState('');
    const [busy, setBusy] = useState(false);
    const [me, setMe] = useState<RemoteAccessMe | null>(null);
    const [logins, setLogins] = useState<RemoteLogin[] | null>(null);
    const [guide, setGuide] = useState(false);
    const [advanced, setAdvanced] = useState(false);

    const apply = (d: RemoteAccessOut) => {
        setData(d);
        setForm(d.settings);
        setSaved(JSON.stringify(d.settings));
    };
    useEffect(() => {
        api.raGetSettings().then(d => { apply(d); setGuide(!d.settings.enabled); }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' }));
        api.raLogins().then(setLogins).catch(() => setLogins([]));
    }, [enqueueSnackbar]);

    if (!data || !form) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const dirty = JSON.stringify(form) !== saved;
    const set = <K extends keyof RemoteAccessSettings>(k: K, v: RemoteAccessSettings[K]) => setForm({ ...form, [k]: v });
    const save = async () => {
        if (form.enabled !== data.settings.enabled && !window.confirm(form.enabled
            ? 'להפעיל את הגישה מרחוק? nginx יקבל כניסה נוספת (127.0.0.1 בלבד) עבור cloudflared.'
            : 'לכבות את הגישה מרחוק? משתמשים שמחוברים דרך המנהרה ינותקו.')) return;
        setBusy(true);
        try {
            const r = await api.raSaveSettings(form);
            apply(r);
            enqueueSnackbar(r.nginx_applied ? 'נשמר והוחל על nginx' : 'נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 10000 }); } finally { setBusy(false); }
    };

    return (
        <Box>
            <Section testId="ra-status" title="גישה מרחוק דרך Cloudflare"
                desc="משתמשים מחוץ למשרד נכנסים דרך Cloudflare Tunnel אחרי אימות Duo ב-Cloudflare Access — בלי VPN ובלי לפתוח פורטים. המשרד ממשיך להיכנס ישירות."
                actions={<FormControlLabel control={<Switch checked={form.enabled} onChange={e => set('enabled', e.target.checked)} inputProps={{ 'aria-label': 'גישה מרחוק פעילה' }} />}
                    label={<b>{form.enabled ? 'פעיל' : 'כבוי'}</b>} />}>
                {!data.nginx_managed && <Alert severity="warning" sx={{ mb: 2 }}>nginx של הפורטל עוד לא מנוהל — יש להחיל קודם את הגדרות האתר ב«תעודת SSL».</Alert>}
                {!data.settings.enabled && <Alert severity="info" sx={{ mb: 2 }}>הפונקציה כבויה: nginx לא פותח כניסה למנהרה, וכותרות Cloudflare נמחקות מכל בקשה.</Alert>}
                {data.settings.enabled && !!data.settings.cf?.app_id && !data.settings.cf?.editor_bypass_id && <Alert severity="warning" sx={{ mb: 2 }} data-testid="ra-editor-path"
                    action={data.settings.has_cf_token ? <Button color="inherit" size="small" disabled={busy} onClick={async () => {
                        setBusy(true);
                        try { await api.raWizEditorPath(); apply(await api.raGetSettings()); enqueueSnackbar('נוסף ב-Cloudflare — עורך הדיאגרמות ייטען גם דרך המנהרה', { variant: 'success' }); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error', autoHideDuration: 15000 }); } finally { setBusy(false); }
                    }}>תיקון עורך הדיאגרמות</Button> : undefined}>
                    <b>עורך הדיאגרמות לא ייטען דרך Cloudflare</b> (מסך לבן ב«דיאגרמה»): העורך רץ בחלון מבודד, והקבצים שלו נטענים בלי עוגיית הכניסה של Cloudflare Access.
                    {data.settings.has_cf_token
                        ? ' «תיקון עורך הדיאגרמות» מוסיף ב-Cloudflare רק את הנתיב /drawio עם Bypass — קבצים סטטיים של draw.io, בלי נתוני הפורטל.'
                        : <> ידנית: Zero Trust ← Access ← Applications ← Self-hosted לנתיב <bdi dir="ltr">{data.settings.tunnel_url.replace(/^https:\/\//, '')}/drawio</bdi> עם Policy <b>Bypass</b> ל-Everyone (רק קבצים סטטיים של draw.io, בלי נתוני הפורטל).</>}
                </Alert>}
                <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                    <CheckButton label="מצב cloudflared" run={api.raTestCloudflared} />
                    <CheckButton label="מפתחות Cloudflare (JWKS)" run={() => api.raTestJwks(form.team_domain)} />
                    <Button size="small" variant="outlined" startIcon={<TestIcon />} onClick={() => api.raTestMe().then(setMe).catch(e => enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' }))}>
                        בדיקת הכניסה שלי
                    </Button>
                </Box>
                {me && (
                    <Alert severity={me.error ? 'error' : me.ingress === 'tunnel' ? 'success' : 'info'} sx={{ mt: 2 }} onClose={() => setMe(null)} data-testid="ra-me">
                        <Typography fontWeight={600}>{me.ingress === 'tunnel' ? 'הגעת דרך המנהרה' : 'הגעת ישירות (לא דרך המנהרה)'}</Typography>
                        <Typography variant="body2">כתובת: <bdi dir="ltr">{me.client_ip}</bdi> (דרך <bdi dir="ltr">{me.peer}</bdi>{me.peer_trusted ? ', פרוקסי מהימן' : ', לא מהימן'})</Typography>
                        {me.claims && <Typography variant="body2">Cloudflare: <bdi dir="ltr">{String(me.claims.email)}</bdi> · משתמשים תואמים: {(me.matched_user || []).join(', ') || 'אין'}</Typography>}
                        {me.error && <Typography variant="body2">{me.error}</Typography>}
                        {me.decisions.map(d => <Typography key={d} variant="body2">• {d}</Typography>)}
                    </Alert>
                )}
                <Button size="small" sx={{ mt: 2 }} onClick={() => setGuide(!guide)} endIcon={guide ? <ExpandLess /> : <ExpandMore />}>הגדרה ב-Cloudflare — שלב אחר שלב</Button>
                <Collapse in={guide}>
                    <Box component="ol" sx={{ m: 0, pr: 3, lineHeight: 1.9 }}>
                        {STEPS.map(([t, d]) => <li key={t}><b>{t}:</b> {d}</li>)}
                    </Box>
                </Collapse>
            </Section>

            <Section testId="ra-ingress" title="כניסות וכתובות" desc="nginx פותח כניסה נפרדת למנהרה על 127.0.0.1 בלבד; רק היא מסמנת בקשות כ«מהמנהרה»">
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr 1fr' } }}>
                    <TextField size="small" label="כתובת ישירה (משרד)" value={form.direct_url} onChange={e => set('direct_url', e.target.value)} inputProps={{ dir: 'ltr' }} placeholder="https://portal.example.com:4444" />
                    <TextField size="small" label="כתובת המנהרה (מרחוק)" value={form.tunnel_url} onChange={e => set('tunnel_url', e.target.value)} inputProps={{ dir: 'ltr' }} placeholder="https://portal2.example.com"
                        helperText="Duo של הפורטל מחזיר לכאן משתמשים שבאו דרך המנהרה" />
                    <TextField size="small" type="number" label="פורט הכניסה של המנהרה" value={form.tunnel_port} onChange={e => set('tunnel_port', Number(e.target.value))}
                        inputProps={{ min: 1024, max: 65535 }} helperText={`ב-Cloudflare: Service http://127.0.0.1:${form.tunnel_port}`} />
                    <TextField select size="small" label="כתובת בקישורים במיילים" value={form.links_via} onChange={e => set('links_via', e.target.value as 'direct' | 'tunnel')}>
                        <MenuItem value="direct">הכתובת הישירה</MenuItem>
                        <MenuItem value="tunnel">כתובת המנהרה (עובדת מכל מקום)</MenuItem>
                    </TextField>
                </Box>
            </Section>

            <Section testId="ra-cloudflare" title="Cloudflare Access" desc="הפורטל מאמת רק את האסימון החתום Cf-Access-Jwt-Assertion (RS256), לעולם לא כותרת דוא״ל פשוטה">
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <TextField size="small" label="Team domain" value={form.team_domain} onChange={e => set('team_domain', e.target.value)} inputProps={{ dir: 'ltr' }} placeholder="cloudapps.cloudflareaccess.com"
                        helperText="Zero Trust ← Settings ← Custom Pages / Team domain" />
                    <Words label="Application Audience (AUD) Tag" value={form.audiences} onChange={v => set('audiences', v)} ltr
                        help="מאפליקציית Access ← Overview; אפשר כמה" />
                </Box>
                <FormControlLabel sx={{ mt: 1 }} label={<>בדיקה בכל בקשה דרך המנהרה (מומלץ): המשתמש בפורטל חייב להיות אותו משתמש של Cloudflare, וביטול ב-Cloudflare מנתק מיד</>}
                    control={<Checkbox checked={form.verify_every_request} onChange={e => set('verify_every_request', e.target.checked)} />} />
                {!form.verify_every_request && <Alert severity="warning">בלי בדיקה בכל בקשה, אסימון פורטל שנגנב עובד דרך המנהרה עד שיפוג.</Alert>}
            </Section>

            <Section testId="ra-sso" title="כניסה אוטומטית (בלי טופס)" desc="מי שעבר Duo ב-Cloudflare נכנס לפורטל אוטומטית — לפי הדוא״ל שלו, אם המשתמש קיים ופעיל"
                actions={<Switch checked={form.sso_enabled} onChange={e => set('sso_enabled', e.target.checked)} inputProps={{ 'aria-label': 'כניסה אוטומטית' }} />}>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr 1fr' }, opacity: form.sso_enabled ? 1 : 0.6 }}>
                    <TextField select size="small" label="זיהוי המשתמש לפי" value={form.sso_match} onChange={e => set('sso_match', e.target.value as 'email' | 'username')}>
                        <MenuItem value="email">דוא״ל (מומלץ)</MenuItem>
                        <MenuItem value="username">שם משתמש = החלק שלפני @</MenuItem>
                    </TextField>
                    <Autocomplete multiple size="small" options={data.groups} getOptionLabel={o => o.name}
                        value={data.groups.filter(g => form.sso_groups.includes(g.id))} onChange={(_, v) => set('sso_groups', v.map(g => g.id))}
                        renderInput={p => <TextField {...p} label="קבוצות מורשות" helperText="ריק = כל הקבוצות" />} />
                    <TextField size="small" type="number" label="משך חיבור (שעות)" value={form.sso_session_hours} onChange={e => set('sso_session_hours', Number(e.target.value))} inputProps={{ min: 1, max: 336 }} />
                </Box>
                <Box sx={{ display: 'flex', flexDirection: 'column', mt: 1, opacity: form.sso_enabled ? 1 : 0.6 }}>
                    <FormControlLabel label="לסמוך על Duo של Cloudflare — לא לבקש שוב את Duo של הפורטל" control={<Checkbox checked={form.trust_cf_mfa} onChange={e => set('trust_cf_mfa', e.target.checked)} />} />
                    <FormControlLabel label="חיבור שנפתח דרך המנהרה תקף רק דרכה" control={<Checkbox checked={form.sso_tunnel_only} onChange={e => set('sso_tunnel_only', e.target.checked)} />} />
                    <FormControlLabel label="יציאה מהפורטל יוצאת גם מ-Cloudflare (אחרת הכניסה הבאה אוטומטית)" control={<Checkbox checked={form.logout_via_access} onChange={e => set('logout_via_access', e.target.checked)} />} />
                    <FormControlLabel label="להציג גם את טופס הכניסה הרגיל" control={<Checkbox checked={form.sso_fallback_form} onChange={e => set('sso_fallback_form', e.target.checked)} />} />
                </Box>
                <Alert severity="info" sx={{ mt: 1 }}>משתמש חדש לא נוצר אוטומטית: מי שלא קיים בפורטל מקבל הודעה, והסירוב נרשם ביומן.</Alert>
            </Section>

            <Box sx={{ mb: 2.5 }}>
                <Button size="small" onClick={() => setAdvanced(!advanced)} endIcon={advanced ? <ExpandLess /> : <ExpandMore />}>הגדרות מתקדמות</Button>
                <Collapse in={advanced}>
                    <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5, mt: 1, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr 1fr' } }}>
                        <Words label="נתיבים בלי Access" value={form.bypass_paths} onChange={v => set('bypass_paths', v)} ltr help="מתחילים ב-/api/; צריך גם Bypass ב-Cloudflare" />
                        <Words label="פרוקסי מהימנים" value={form.trusted_proxies} onChange={v => set('trusted_proxies', v)} ltr help="ממי מקבלים X-Real-IP כשאין X-Forwarded-For" />
                        <TextField size="small" type="number" label="סבולת זמן (שניות)" value={form.leeway_seconds} onChange={e => set('leeway_seconds', Number(e.target.value))} inputProps={{ min: 0, max: 300 }} />
                    </Paper>
                </Collapse>
            </Box>

            <Box sx={{ display: 'flex', gap: 1, mb: 3 }}>
                <Button variant="contained" onClick={save} disabled={busy || !dirty} data-testid="ra-save">{busy ? 'שומר…' : 'שמירה'}</Button>
                {dirty && <Button onClick={() => setForm(data.settings)} disabled={busy}>ביטול שינויים</Button>}
            </Box>

            <Section title="כניסות אחרונות מרחוק" desc="כניסות דרך המנהרה וסירובי כניסה אוטומטית (יומן הביקורת)">
                {!logins ? <CircularProgress size={20} /> : logins.length === 0 ? <Typography variant="body2" color="text.secondary">אין עדיין</Typography> : (
                    <Table size="small">
                        <TableHead><TableRow><TableCell>זמן</TableCell><TableCell>משתמש</TableCell><TableCell>אופן</TableCell><TableCell>כתובת</TableCell><TableCell>הערה</TableCell></TableRow></TableHead>
                        <TableBody>
                            {logins.map((l, i) => (
                                <TableRow key={i}>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{l.at ? new Date(l.at).toLocaleString('he-IL') : ''}</TableCell>
                                    <TableCell>{l.user}</TableCell>
                                    <TableCell>{l.action === 'SSO_DENIED' ? <Chip size="small" color="error" label="סורב" /> : l.method === 'cloudflare' ? <Chip size="small" color="success" label="אוטומטית" /> : <Chip size="small" label={l.method || 'סיסמה'} />}</TableCell>
                                    <TableCell><bdi dir="ltr">{l.ip}</bdi></TableCell>
                                    <TableCell>{l.reason || l.cf_email}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                )}
            </Section>
        </Box>
    );
};
