/**
 * The remote-access setup wizard (docs/REMOTE_ACCESS.md «אשף ההגדרה», owner's request 2026-10-10): two routes —
 * «everything through Cloudflare» and «hybrid» (the direct address stays + a Cloudflare one) — step by step for a
 * person who doesn't know Cloudflare. The portal does the Cloudflare side itself with an API token
 * (backend services/cloudflare_setup.py): tunnel, DNS, Access, the system paths; checks from outside; moves Meta's
 * webhook; tracks which FortiGate / AD script still uses the old address; locks the direct address only from a
 * request that came through Cloudflare. Creator only.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, Card, CardActionArea, Checkbox, Chip, CircularProgress, Collapse, FormControlLabel, MenuItem, Paper, Radio,
    Step, StepButton, Stepper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import {
    CheckCircle as OkIcon, Cloud as CloudIcon, ErrorOutline as BadIcon, ExpandLess, ExpandMore, Hub as HybridIcon, OpenInNew as OpenIcon,
    Refresh as RefreshIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import {
    api, type RaCheck, type RaCheckItem, type RaConnect, type RaMetaBot, type RaMigrate, type RaStep, type RemoteAccessMe, type RemoteAccessOut,
} from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { CopyValue, Lead, Steps, Tip } from '../Modules/guide';
import { EditorPathPanel } from './EditorPathPanel';

type Mode = 'hybrid' | 'cloudflare_only';
const MACHINE = [
    ['/api/whatsapp/webhook/', 'WhatsApp → Priority (Meta)'], ['/api/wa-relay/webhook/', 'בוט טכנאים (Meta)'],
    ['/api/integrations/fortigate/push', 'FortiGate של הלקוחות'], ['/api/integrations/ad/sync', 'סקריפטי Active Directory'],
];
const PERMS: [string, string, string][] = [
    ['Account', 'Cloudflare Tunnel', 'Edit'],
    ['Account', 'Access: Apps and Policies', 'Edit'],
    ['Account', 'Access: Organizations, Identity Providers, and Groups', 'Read'],
    ['Zone', 'DNS', 'Edit'],
    ['Zone', 'Zone', 'Read'],
];

const Result: React.FC<{ items: (RaCheckItem | RaStep)[]; testid?: string }> = ({ items, testid }) => (
    <Box sx={{ display: 'grid', gap: 0.75, my: 1.5 }} data-testid={testid}>
        {items.map((x, i) => (
            <Box key={i} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                {x.ok ? <OkIcon color="success" sx={{ fontSize: 20, mt: 0.2 }} /> : <BadIcon color="error" sx={{ fontSize: 20, mt: 0.2 }} />}
                <Typography variant="body2"><b>{x.label}</b> — <span dir="auto">{x.message}</span></Typography>
            </Box>
        ))}
    </Box>
);

const More: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => {
    const [open, setOpen] = useState(false);
    return (
        <Box sx={{ mb: 1.5 }}>
            <Button size="small" onClick={() => setOpen(!open)} endIcon={open ? <ExpandLess /> : <ExpandMore />}>{title}</Button>
            <Collapse in={open}><Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mt: 0.5 }}>{children}</Paper></Collapse>
        </Box>
    );
};

const Busy: React.FC<{ label: string; run: () => Promise<unknown>; variant?: 'contained' | 'outlined'; disabled?: boolean; testid?: string; color?: 'primary' | 'error' | 'warning' }> =
    ({ label, run, variant = 'contained', disabled, testid, color = 'primary' }) => {
        const [busy, setBusy] = useState(false);
        return <Button variant={variant} color={color} disabled={busy || disabled} data-testid={testid} startIcon={busy ? <CircularProgress size={16} /> : undefined}
            onClick={async () => { setBusy(true); try { await run(); } finally { setBusy(false); } }}>{label}</Button>;
    };

export const RemoteAccessWizard: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [out, setOut] = useState<RemoteAccessOut | null>(null);
    const [step, setStep] = useState(0);
    const [token, setToken] = useState('');
    const [manualAcc, setManualAcc] = useState('');
    const [connErr, setConnErr] = useState('');
    const [conn, setConn] = useState<RaConnect | null>(null);
    const [chk, setChk] = useState<RaCheck | null>(null);
    const [acc, setAcc] = useState('');
    const [zone, setZone] = useState('');
    const [subEdit, setSub] = useState<string | null>(null);
    const [idps, setIdps] = useState<string[]>([]);
    const [emails, setEmails] = useState<string[]>([]);
    const [extra, setExtra] = useState('');
    const [replace, setReplace] = useState(false);
    const [applied, setApplied] = useState<{ ok: boolean; steps: RaStep[]; command: string | null } | null>(null);
    const [connector, setConnector] = useState<Awaited<ReturnType<typeof api.raWizConnector>> | null>(null);
    const [probe, setProbe] = useState<RaCheckItem[] | null>(null);
    const [me, setMe] = useState<RemoteAccessMe | null>(null);
    const [mig, setMig] = useState<RaMigrate | null>(null);
    const [meta, setMeta] = useState<RaMetaBot[] | null>(null);
    const [metaRes, setMetaRes] = useState<RaCheckItem[] | null>(null);
    const [allow, setAllow] = useState('');
    const err = useCallback((e: unknown, t = 'שגיאה') => enqueueSnackbar(apiErrorText(e, t), { variant: 'error' }), [enqueueSnackbar]);

    const s = out?.settings;
    const mode = (s?.mode && s.mode !== 'off' ? s.mode : null) as Mode | null;
    const zoneName = conn?.zones.find(z => z.id === zone)?.name || '';
    const savedHost = s?.cf?.host || '';
    const sub = subEdit ?? (savedHost && zoneName && savedHost.endsWith(`.${zoneName}`) ? savedHost.slice(0, -(zoneName.length + 1)) : (mode === 'hybrid' ? 'remote' : 'portal'));
    const host = sub && zoneName ? `${sub.trim().toLowerCase()}.${zoneName}` : '';
    const created = !!s?.cf?.tunnel_id && !!s?.enabled;
    const titles = mode === 'cloudflare_only'
        ? ['מסלול', 'חיבור ל-Cloudflare', 'כתובת ומי נכנס', 'יצירה אוטומטית', 'התקנה בשרת', 'בדיקה', 'העברת השירותים', 'סגירת הגישה הישירה']
        : ['מסלול', 'חיבור ל-Cloudflare', 'כתובת ומי נכנס', 'יצירה אוטומטית', 'התקנה בשרת', 'בדיקה', 'סיום'];

    const init = useCallback((o: RemoteAccessOut) => {
        setOut(o);
        const cf = o.settings.cf || {};
        setAllow((o.settings.direct_allow || []).join(', '));
        if (cf.account_id) setAcc(cf.account_id);
        if (cf.zone_id) setZone(cf.zone_id);
        if (cf.idps) setIdps(cf.idps);
        if (cf.emails) setEmails(cf.emails);
        if (o.settings.has_cf_token) api.raWizConnect().then(c => { setConn(c); if (!cf.account_id && c.accounts.length === 1) setAcc(c.accounts[0].id); }).catch(() => undefined);
    }, []);
    const load = useCallback(() => api.raGetSettings().then(init), [init]);
    useEffect(() => { api.raGetSettings().then(init).catch(e => err(e)); api.raTestMe().then(setMe).catch(() => undefined); }, [init, err]);
    useEffect(() => {
        if (!acc || !conn) return;
        api.raWizCheck({ account_id: acc, zone_id: zone || undefined, host: host || undefined }).then(c => {
            setChk(c);
            setEmails(prev => (prev.length ? prev : c.users.map(u => u.email.toLowerCase())));
        }).catch(e => err(e));
    }, [acc, zone, conn]); // eslint-disable-line react-hooks/exhaustive-deps
    // the server step: ask every 5 seconds until the tunnel is connected
    useEffect(() => {
        if (titles[step] !== 'התקנה בשרת' || !created) return undefined;
        let stop = false;
        const tick = () => api.raWizConnector().then(c => { if (!stop) setConnector(c); }).catch(() => undefined);
        tick();
        const t = window.setInterval(() => { if (!connector?.connected) tick(); }, 5000);
        return () => { stop = true; window.clearInterval(t); };
    }, [step, created]); // eslint-disable-line react-hooks/exhaustive-deps
    useEffect(() => { if (titles[step] === 'העברת השירותים' || titles[step] === 'סגירת הגישה הישירה') api.raWizMigrate().then(setMig).catch(() => undefined); }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

    const checkDns = async () => {
        if (!acc || !zone || !host) return;
        try { setChk(await api.raWizCheck({ account_id: acc, zone_id: zone, host })); } catch (e) { err(e); }
    };
    const dnsTaken = (chk?.dns?.records || []).filter(r => !(r.type === 'CNAME' && s?.cf?.tunnel_id && r.content === `${s.cf.tunnel_id}.cfargotunnel.com`));
    const onTunnel = me?.ingress === 'tunnel';
    const team = chk?.team || s?.team_domain || '';
    const allEmails = useMemo(() => [...new Set([...emails, ...extra.split(/[\s,;]+/).map(x => x.trim().toLowerCase()).filter(x => x.includes('@'))])], [emails, extra]);

    if (!out || !s) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const next = () => setStep(Math.min(step + 1, titles.length - 1));
    const nav = (canNext = true, label = 'הבא') => (
        <Box sx={{ display: 'flex', gap: 1, mt: 2.5, pt: 2, borderTop: 1, borderColor: 'divider' }}>
            {step > 0 && <Button onClick={() => setStep(step - 1)}>הקודם</Button>}
            <Box sx={{ flex: 1 }} />
            {step < titles.length - 1 && <Button variant="contained" disabled={!canNext} onClick={next} data-testid="ra-next">{label}</Button>}
        </Box>
    );

    const ModeCard: React.FC<{ m: Mode; icon: React.ReactNode; title: string; lines: string[]; rec?: string }> = ({ m, icon, title, lines, rec }) => (
        <Card variant="outlined" sx={{ borderRadius: 3, borderWidth: 2, borderColor: mode === m ? 'primary.main' : 'divider' }}>
            <CardActionArea sx={{ p: 2, height: '100%', alignItems: 'flex-start', display: 'flex', flexDirection: 'column' }} data-testid={`ra-mode-${m}`}
                onClick={async () => { try { const r = await api.raWizMode(m); setOut({ ...out, settings: r.settings }); } catch (e) { err(e); } }}>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
                    <Radio checked={mode === m} size="small" sx={{ p: 0 }} />{icon}<Typography variant="h6" fontWeight={700}>{title}</Typography>
                    {rec && <Chip size="small" color="success" label={rec} />}
                </Box>
                {lines.map(l => <Typography key={l} variant="body2" sx={{ lineHeight: 1.8 }}>• {l}</Typography>)}
            </CardActionArea>
        </Card>
    );

    const body = () => {
        const t = titles[step];
        if (t === 'מסלול') return <>
            <Lead>האשף מגדיר את הגישה לפורטל דרך Cloudflare. את רוב העבודה ב-Cloudflare הפורטל עושה בעצמו — אתם רק יוצרים טוקן אחד, מסמנים מי נכנס, ומריצים פקודה אחת בשרת. בחרו מסלול:</Lead>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, mb: 2 }}>
                <ModeCard m="hybrid" icon={<HybridIcon color="primary" />} title="היברידי — שתי כתובות" rec="פשוט יותר"
                    lines={['הכתובת הקיימת נשארת כמו היום (משרד, WhatsApp, FortiGate, סקריפטי AD — בלי שינוי)', 'כתובת נוספת דרך Cloudflare לעבודה מבחוץ, עם כניסה מאובטחת (Duo)', 'אין צורך להגדיר מחדש אף אינטגרציה', 'מתאים כשרוצים גישה מרחוק בלי לגעת במה שעובד']} />
                <ModeCard m="cloudflare_only" icon={<CloudIcon color="primary" />} title="הכול דרך Cloudflare"
                    lines={['כל התנועה לפורטל — אנשים ומערכות — עוברת דרך Cloudflare', 'אחרי הבדיקה סוגרים את הפורטים לשרת מהאינטרנט (חוץ מ-SFTP אם צריך)', 'מערכות (Meta, FortiGate, AD) עוברות בנתיבים פטורים מכניסה — כל אחת מוגנת בטוקן שלה', 'צריך להעביר את האינטגרציות לכתובת החדשה — האשף עושה את רובו ומראה מה נשאר']} />
            </Box>
            <More title="מה ההבדל בפועל?">
                <Table size="small"><TableHead><TableRow><TableCell /><TableCell>היברידי</TableCell><TableCell>הכול דרך Cloudflare</TableCell></TableRow></TableHead>
                    <TableBody>
                        <TableRow><TableCell>עובדים מבחוץ</TableCell><TableCell>דרך Cloudflare</TableCell><TableCell>דרך Cloudflare</TableCell></TableRow>
                        <TableRow><TableCell>במשרד</TableCell><TableCell>הכתובת הישירה</TableCell><TableCell>דרך Cloudflare (אפשר להשאיר גם ישירה ל-IP של המשרד)</TableCell></TableRow>
                        <TableRow><TableCell>WhatsApp, FortiGate, AD</TableCell><TableCell>כמו היום</TableCell><TableCell>כתובת חדשה (האשף מעביר / מראה מה נשאר)</TableCell></TableRow>
                        <TableRow><TableCell>פורטים פתוחים לשרת</TableCell><TableCell>כמו היום</TableCell><TableCell>אף אחד (חוץ מ-SFTP לגיבויי FortiGate, אם בשימוש)</TableCell></TableRow>
                        <TableRow><TableCell>Acronis, Microsoft 365, Priority, מייל</TableCell><TableCell colSpan={2}>ללא שינוי — הפורטל פונה אליהם החוצה</TableCell></TableRow>
                    </TableBody></Table>
                <Typography variant="body2" sx={{ mt: 1 }}>מגבלות Cloudflare: העלאת קובץ עד 100MB; בקשה שנמשכת יותר מ-100 שניות נקטעת. גיבויי FortiGate ב-SFTP לא עוברים ב-Cloudflare (רק HTTP) — הפורט שלהם נשאר פתוח, מוגבל ל-IP של הלקוחות.</Typography>
            </More>
            <Tip>לפני שמתחילים צריך: חשבון Cloudflare שהדומיין של הפורטל (למשל cloudapps.co.il) מנוהל בו, וגישת sudo לשרת לפקודה אחת.</Tip>
            {nav(!!mode)}
        </>;

        if (t === 'חיבור ל-Cloudflare') return <>
            <Lead>יוצרים ב-Cloudflare «טוקן API» — מפתח שמאפשר לפורטל ליצור את ההגדרות בשבילכם. הוא נשמר בפורטל מוצפן ואפשר למחוק אותו בסוף.</Lead>
            <Steps items={[
                { t: <>היכנסו ל-<a href="https://dash.cloudflare.com/profile/api-tokens" target="_blank" rel="noreferrer">dash.cloudflare.com ← My Profile ← API Tokens</a> (הקישור פותח את הדף ישירות).</> },
                { t: 'לחצו «Create Token», גללו למטה ל-«Custom token» ולחצו «Get started».', d: 'Token name: למשל CloudApps portal' },
                { t: 'בחלק Permissions הוסיפו 5 שורות בדיוק כך (כל שורה: שלוש רשימות — סוג, שם, רמה; «+ Add more» לשורה נוספת):', d: <Table size="small" dir="ltr" sx={{ mt: 1, maxWidth: 560 }}><TableBody>{PERMS.map(p => <TableRow key={p[1]}><TableCell dir="ltr">{p[0]}</TableCell><TableCell dir="ltr">{p[1]}</TableCell><TableCell dir="ltr"><b>{p[2]}</b></TableCell></TableRow>)}</TableBody></Table> },
                { t: 'Account Resources: Include ← החשבון שלכם. Zone Resources: Include ← Specific zone ← הדומיין של הפורטל.', d: 'רשות, אבל עוזר לפורטל למצוא את החשבון לבד: שורה נוספת Account · Account Settings · Read.' },
                { t: 'למטה «Continue to summary» ← «Create Token». העתיקו את הטוקן (הוא מוצג פעם אחת) והדביקו כאן:' },
            ]} />
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1 }}>
                <TextField size="small" sx={{ flex: 1, minWidth: 260 }} label={s.has_cf_token ? 'טוקן שמור — להחלפה הדביקו חדש' : 'API Token'} value={token} onChange={e => setToken(e.target.value)}
                    inputProps={{ dir: 'ltr', 'data-testid': 'ra-token' }} type="password" autoComplete="off" />
                <Busy label={s.has_cf_token && !token ? 'בדיקה שוב' : 'בדיקה ושמירה'} testid="ra-connect" disabled={!token && !s.has_cf_token} run={async () => {
                    try {
                        const c = await api.raWizConnect(token || undefined, manualAcc || undefined);
                        setConn(c); setToken(''); setConnErr(''); if (c.accounts.length === 1) setAcc(c.accounts[0].id); await load();
                        enqueueSnackbar('הטוקן עובד', { variant: 'success' });
                    } catch (e) { setConnErr(apiErrorText(e, 'הטוקן לא עובד')); }
                }} />
            </Box>
            {connErr && <Alert severity="error" sx={{ mb: 1 }} data-testid="ra-connect-error">{connErr}</Alert>}
            {(connErr || manualAcc) && (
                <Box sx={{ mb: 1.5 }}>
                    <TextField size="small" label="Account ID (רק אם הפורטל לא מוצא את החשבון)" value={manualAcc} onChange={e => setManualAcc(e.target.value.trim())}
                        inputProps={{ dir: 'ltr', 'data-testid': 'ra-account-id' }} sx={{ minWidth: 360 }}
                        helperText="32 תווים. איפה: dash.cloudflare.com ← בוחרים את החשבון — הוא מופיע בכתובת (dash.cloudflare.com/<Account ID>) וגם בדף של כל דומיין, בעמודה הימנית למטה «Account ID». אחרי שמזינים — שוב «בדיקה ושמירה» (עם הטוקן)." />
                </Box>
            )}
            {conn && <>
                {conn.accounts.length > 1 && <TextField select size="small" label="חשבון Cloudflare" value={acc} onChange={e => setAcc(e.target.value)} sx={{ minWidth: 280, mb: 1.5 }}>
                    {conn.accounts.map(a => <MenuItem key={a.id} value={a.id}>{a.name}</MenuItem>)}</TextField>}
                {chk && <>
                    <Typography variant="subtitle2" sx={{ mt: 1 }}>מה הטוקן יכול לעשות</Typography>
                    <Result items={chk.permissions.map(p => ({ ...p, message: p.message }))} testid="ra-perms" />
                    {chk.team ? <Alert severity="success" sx={{ mb: 1 }}>Zero Trust פעיל: <b dir="ltr">{chk.team}</b></Alert>
                        : <Alert severity="warning" sx={{ mb: 1 }}>
                            Zero Trust עוד לא הופעל בחשבון. היכנסו ל-<a href="https://one.dash.cloudflare.com" target="_blank" rel="noreferrer">one.dash.cloudflare.com</a>, בחרו שם צוות (למשל cloudapps) ותוכנית <b>Free</b> (חינם עד 50 משתמשים; ייתכן שיבקשו אמצעי תשלום). אחר כך «בדיקה שוב».
                        </Alert>}
                </>}
            </>}
            {nav(!!conn && !!acc && !!chk && chk.permissions.every(p => p.ok) && !!chk.team)}
        </>;

        if (t === 'כתובת ומי נכנס') return <>
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>1. הכתובת ב-Cloudflare</Typography>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1 }}>
                <TextField size="small" label="שם (תת-דומיין)" value={sub} onChange={e => setSub(e.target.value.replace(/[^a-zA-Z0-9-]/g, ''))} onBlur={checkDns}
                    inputProps={{ dir: 'ltr', 'data-testid': 'ra-sub' }} sx={{ width: 180 }} />
                <Typography dir="ltr">.</Typography>
                <TextField select size="small" label="דומיין" value={zone} onChange={e => setZone(e.target.value)} sx={{ minWidth: 220 }} SelectProps={{ MenuProps: { disablePortal: false } }}>
                    {(conn?.zones || []).filter(z => !acc || !z.account_id || z.account_id === acc).map(z => <MenuItem key={z.id} value={z.id}>{z.name}</MenuItem>)}
                </TextField>
                <Button size="small" onClick={checkDns} startIcon={<RefreshIcon />}>בדיקה</Button>
            </Box>
            {host && <Typography sx={{ mb: 1 }}>הכתובת: <b dir="ltr">https://{host}</b></Typography>}
            {host && chk?.dns && (dnsTaken.length ? (
                <Alert severity="warning" sx={{ mb: 1 }}>
                    השם כבר בשימוש: <span dir="ltr">{dnsTaken.map(r => `${r.type} ${r.content}`).join(', ')}</span>.
                    {mode === 'cloudflare_only' ? ' אם זו הכתובת הנוכחית של הפורטל, החלפה תעביר את כולם ל-Cloudflare בבת אחת (גם את מי שעוד לא עבר). מומלץ שם חדש קודם, ולהחליף רק בסוף.' : ' בחרו שם אחר.'}
                    <FormControlLabel sx={{ display: 'block', mt: 0.5 }} control={<Checkbox checked={replace} onChange={e => setReplace(e.target.checked)} data-testid="ra-replace" />}
                        label="להחליף את הרשומה הקיימת (בביטול האשף היא תוחזר)" />
                </Alert>) : <Alert severity="success" sx={{ mb: 1 }}>השם פנוי.</Alert>)}

            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2 }} gutterBottom>2. איך נכנסים (שיטת כניסה ב-Cloudflare)</Typography>
            {(chk?.idps || []).length ? <Box sx={{ mb: 1 }}>
                {chk!.idps.map(i => <FormControlLabel key={i.id} control={<Checkbox checked={idps.includes(i.id)} onChange={e => setIdps(e.target.checked ? [...idps, i.id] : idps.filter(x => x !== i.id))} />}
                    label={<span dir="ltr">{i.name} ({i.type === 'onetimepin' ? 'קוד במייל' : i.type})</span>} />)}
                <Typography variant="caption" color="text.secondary" display="block">שיטה אחת מסומנת = הכניסה נפתחת ישר בה. בלי סימון = המשתמש בוחר.</Typography>
            </Box> : <Alert severity="info" sx={{ mb: 1 }}>אין עדיין שיטת כניסה מוגדרת — בלי סימון, Cloudflare ישלח קוד חד-פעמי למייל (One-time PIN). מומלץ לחבר Duo (הסבר למטה).</Alert>}
            <More title="איך מחברים את Duo כשיטת כניסה (פעם אחת)">
                <Steps items={[
                    { t: 'Duo Admin Panel ← Applications ← Protect an Application ← חפשו «Generic SAML Service Provider» ← Protect.' },
                    { t: 'בהגדרות האפליקציה ב-Duo הדביקו את שני הערכים:', d: <><CopyValue label="Entity ID" value={team ? `https://${team}/cdn-cgi/access/callback` : ''} /><CopyValue label="Assertion Consumer Service (ACS) URL" value={team ? `https://${team}/cdn-cgi/access/callback` : ''} /></> },
                    { t: 'NameID format: Email address. שמרו. העתיקו מ-Duo: Single Sign-On URL, Entity ID והורידו את Certificate.' },
                    { t: <>ב-<a href="https://one.dash.cloudflare.com" target="_blank" rel="noreferrer">Zero Trust</a> ← Settings ← Authentication ← Login methods ← Add new ← SAML: Name = Duo, Single Sign On URL, IdP Entity ID, Signing certificate מ-Duo ← Save ← Test.</> },
                    { t: 'חזרו לכאן ולחצו «רענון» — Duo יופיע ברשימה. סמנו אותו.' },
                ]} />
                <Button size="small" startIcon={<RefreshIcon />} onClick={checkDns}>רענון</Button>
            </More>

            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2 }} gutterBottom>3. מי מורשה להיכנס</Typography>
            <Tip>המייל של כל משתמש בפורטל חייב להיות זהה למייל שאיתו הוא נכנס ב-Cloudflare — אחרת הפורטל ידחה אותו. לכן הרשימה נלקחת מהמשתמשים הפעילים בפורטל.</Tip>
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, mb: 1 }} data-testid="ra-users">
                {(chk?.users || []).map(u => (
                    <FormControlLabel key={u.email} control={<Checkbox size="small" checked={emails.includes(u.email.toLowerCase())}
                        onChange={e => setEmails(e.target.checked ? [...emails, u.email.toLowerCase()] : emails.filter(x => x !== u.email.toLowerCase()))} />}
                        label={<Typography variant="body2">{u.name || u.username} · <span dir="ltr">{u.email}</span></Typography>} />
                ))}
            </Box>
            <TextField size="small" fullWidth label="מיילים נוספים (מופרדים בפסיק)" value={extra} onChange={e => setExtra(e.target.value)} inputProps={{ dir: 'ltr' }} sx={{ mb: 1 }} />
            <Typography variant="body2" color="text.secondary">סה"כ {allEmails.length} מורשים.</Typography>
            {nav(!!host && !!zone && allEmails.length > 0 && (!dnsTaken.length || replace))}
        </>;

        if (t === 'יצירה אוטומטית') return <>
            <Lead>בלחיצה אחת הפורטל ייצור ב-Cloudflare (או יעדכן, אם כבר קיים):</Lead>
            <Steps items={[
                { t: <>Tunnel בשם <b dir="ltr">cloudapps-portal</b> שמפנה את <b dir="ltr">{host}</b> אל הפורטל בשרת.</> },
                { t: <>רשומת DNS ל-<span dir="ltr">{host}</span>{replace ? ' (במקום הרשומה הקיימת)' : ''}.</> },
                { t: `אפליקציית Access: רק ${allEmails.length} המורשים נכנסים${idps.length ? ', בשיטת הכניסה שנבחרה' : ''}.` },
                ...(mode === 'cloudflare_only' ? [{ t: 'נתיבים פטורים מכניסה למערכות:', d: MACHINE.map(m => m[1]).join(' · ') }] : []),
                { t: 'בפורטל: Team domain, AUD, כתובת המנהרה ופתיחת כניסת המנהרה ב-nginx — אוטומטית.' },
            ]} />
            {!out.nginx_managed && <Alert severity="error" sx={{ mb: 2 }}>nginx של הפורטל עוד לא מנוהל. פעם אחת: «אבטחה וגישה» ← «תעודת SSL» ← «החל על האתר», ואז חזרו לכאן.</Alert>}
            <Busy label={created ? 'עדכון ב-Cloudflare' : 'יצירה ב-Cloudflare'} testid="ra-apply" disabled={!out.nginx_managed} run={async () => {
                try {
                    const r = await api.raWizApply({ account_id: acc, zone_id: zone, host, idps, emails: allEmails, domains: [], replace_dns: replace });
                    setApplied(r);
                    await load();
                    enqueueSnackbar(r.ok ? 'נוצר ונשמר' : 'חלק מהשלבים נכשלו — ראו למטה', { variant: r.ok ? 'success' : 'warning' });
                } catch (e) { err(e, 'היצירה נכשלה'); }
            }} />
            {applied && <Result items={applied.steps} testid="ra-apply-result" />}
            {applied && !applied.ok && <Tip severity="warning">תקנו לפי ההודעה (בדרך כלל: הרשאה חסרה בטוקן, או שם תפוס) ולחצו שוב. מה שכבר נוצר לא ייווצר פעמיים.</Tip>}
            {nav(created)}
        </>;

        if (t === 'התקנה בשרת') return <>
            <Lead>עכשיו מתקינים בשרת של הפורטל את «cloudflared» — התוכנה שמחברת את השרת ל-Cloudflare (רק חיבור יוצא, בלי לפתוח פורטים). פקודה אחת:</Lead>
            <Steps items={[
                { t: 'התחברו לשרת הפורטל בטרמינל (SSH), כמשתמש עם הרשאת sudo.' },
                { t: 'העתיקו את הפקודה המלאה למטה (כפתור ההעתקה), הדביקו בטרמינל ולחצו Enter. אם תתבקשו — הקלידו את סיסמת המשתמש.' },
                { t: 'חכו כחצי דקה. הדף כאן בודק כל 5 שניות ויסמן ✓ כשהשרת מחובר.' },
            ]} />
            {connector ? <CopyValue label="הפקודה להרצה בשרת" value={`cd ${out.root || '/path/to/serviceSupport'} && ${connector.command}`} testid="ra-command" />
                : <Box sx={{ my: 2 }}><CircularProgress size={20} /> טוען…</Box>}
            {connector?.local && !connector.connected && connector.local.ok && <Alert severity="warning" sx={{ mb: 1 }}>בשרת כבר רץ cloudflared של מנהרה אחרת — הפקודה תחליף אותו במנהרה של הפורטל. אם המנהרה הישנה משמשת לדבר אחר, עצרו ובדקו קודם.</Alert>}
            {connector && <Alert severity={connector.connected ? 'success' : 'info'} data-testid="ra-connector-state" icon={connector.connected ? <OkIcon /> : <CircularProgress size={18} />}>
                {connector.connected ? `השרת מחובר ל-Cloudflare (${connector.tunnel.connections} חיבורים${connector.tunnel.colos.length ? ` · ${connector.tunnel.colos.join(', ')}` : ''})` : `ממתין לחיבור… (Cloudflare: ${connector.tunnel.status || '—'} · בשרת: ${connector.local.message})`}
            </Alert>}
            <More title="הטוקן בפקודה — מה הוא ואיפה נשמר"><Typography variant="body2">זה טוקן של המנהרה (לא טוקן ה-API). הוא נשמר רק בשירות cloudflared בשרת (קריא ל-root בלבד), לא בפורטל. אפשר לקבל אותו שוב בכל רגע כאן.</Typography></More>
            {nav(!!connector?.connected)}
        </>;

        if (t === 'בדיקה') return <>
            <Lead>הפורטל בודק את הכתובת החדשה מבחוץ — כמו דפדפן, Meta או FortiGate:</Lead>
            <Busy label="בדיקה מבחוץ" testid="ra-probe" run={async () => { try { setProbe((await api.raWizProbe()).checks); } catch (e) { err(e); } }} />
            {probe && <Result items={probe} testid="ra-probe-result" />}
            {probe && probe.some(x => !x.ok) && <Tip severity="warning">DNS חדש יכול לקחת עד כמה דקות. אם אחרי 5 דקות עדיין נכשל — חזרו ל«יצירה אוטומטית» ולחצו «עדכון» (וראו את ההודעה).</Tip>}
            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2 }}>הכניסה שלכם</Typography>
            {onTunnel ? <Alert severity={me?.error ? 'error' : 'success'} data-testid="ra-wiz-me">{me?.error || `נכנסתם דרך Cloudflare בתור ${String(me?.claims?.email || '')} — הכול תקין.`}</Alert> : <>
                <Typography variant="body2" sx={{ mb: 1 }}>פתחו את הפורטל בכתובת החדשה (בכרטיסייה חדשה), היכנסו, וחזרו לאשף שם — הוא יראה אם הכניסה דרך Cloudflare תקינה:</Typography>
                <Button variant="outlined" endIcon={<OpenIcon />} href={`${s.tunnel_url}/admin/security/remote`} target="_blank" disabled={!s.tunnel_url}>{s.tunnel_url || '—'}</Button>
            </>}
            {nav((probe || []).length > 0 && (probe || []).every(x => x.ok))}
        </>;

        if (t === 'העברת השירותים') return <>
            <Lead>מעבירים את מה שמתחבר לפורטל לכתובת החדשה. סדר מומלץ — מלמעלה למטה. כל עוד הגישה הישירה פתוחה, שום דבר לא נשבר בינתיים.</Lead>
            {!mig ? <CircularProgress size={20} /> : <>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
                    <Typography fontWeight={700}>1. כתובת הפורטל {mig.portal_url_ok && <OkIcon color="success" sx={{ fontSize: 18, verticalAlign: 'middle' }} />}</Typography>
                    <Typography variant="body2" sx={{ mb: 1 }}>הכתובת שמופיעה במיילים, בבלוקים של FortiGate, בסקריפטי AD, בחזרה מ-Duo ומ-Microsoft 365. עכשיו: <b dir="ltr">{mig.portal_url || '(לפי הדפדפן)'}</b></Typography>
                    {!mig.portal_url_ok && <Busy label={`להחליף ל-${mig.tunnel_url}`} testid="ra-portal-url" run={async () => { try { await api.raWizPortalUrl(); setMig(await api.raWizMigrate()); } catch (e) { err(e); } }} />}
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
                    <Typography fontWeight={700}>2. WhatsApp (Meta) — אוטומטי</Typography>
                    <Typography variant="body2" sx={{ mb: 1 }}>הפורטל קורא מ-Meta לאן נשלחות ההודעות ומחליף רק את הכתובת (הנתיב והטוקן נשארים). Meta בודקת את הכתובת החדשה מיד.</Typography>
                    <Box sx={{ display: 'flex', gap: 1 }}>
                        <Busy variant="outlined" label="מה מוגדר עכשיו ב-Meta" run={async () => { try { setMeta((await api.raWizMeta()).bots); } catch (e) { err(e); } }} />
                        {meta && meta.some(b => !b.error) && <Busy label="העברה לכתובת החדשה" testid="ra-meta-move" run={async () => { try { setMetaRes((await api.raWizMetaMove()).results); setMeta((await api.raWizMeta()).bots); } catch (e) { err(e); } }} />}
                    </Box>
                    {meta && (meta.length ? meta.map(b => (
                        <Typography key={b.key} variant="body2" sx={{ mt: 1 }}><b>{b.label}:</b> {b.error ? <span style={{ color: '#c62828' }}>{b.error}</span> : <span dir="ltr">{b.override || b.callback || '—'}</span>}
                            {!b.error && (b.override || b.callback || '').includes(mig.tunnel_url.replace('https://', '')) && <OkIcon color="success" sx={{ fontSize: 16, verticalAlign: 'middle', ms: 0.5 }} />}</Typography>
                    )) : <Typography variant="body2" sx={{ mt: 1 }}>אין בוט WhatsApp שמחובר ל-Meta — אין מה להעביר.</Typography>)}
                    {metaRes && <Result items={metaRes} />}
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
                    <Typography fontWeight={700}>3. FortiGate של הלקוחות</Typography>
                    <Typography variant="body2" sx={{ mb: 1 }}>{mig.portal_url_ok ? 'לכל לקוח: פתחו את החברה ← «טוקן והגדרות חדשים» ← העתיקו את הבלוק והדביקו ב-FortiGate (CLI). ✓ מופיע אחרי הדיווח הבא מהכתובת החדשה.' : 'קודם החליפו את כתובת הפורטל (סעיף 1) — הבלוק נוצר לפיה.'}</Typography>
                    <Pushes rows={mig.firewalls} link={id => `/firewall/companies/${id}`} empty="אין FortiGate מחוברים" />
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
                    <Typography fontWeight={700}>4. סקריפטי Active Directory</Typography>
                    <Typography variant="body2" sx={{ mb: 1 }}>{mig.portal_url_ok ? 'לכל לקוח: «תיק לקוח» ← Active Directory ← הורדת סקריפט חדש, והחלפת הקובץ בשרת הלקוח (אותו מקום, אותו שם).' : 'קודם החליפו את כתובת הפורטל (סעיף 1).'}</Typography>
                    <Pushes rows={mig.ad} link={id => `/portfolio/${id}/ad`} empty="אין סקריפטי AD מחוברים" />
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
                    <Typography fontWeight={700}>5. Microsoft 365 — כתובת החזרה</Typography>
                    {mig.m365.client_id ? <>
                        <Steps items={[
                            { t: <>פתחו את האפליקציה ב-Azure: <a href={mig.m365.link || '#'} target="_blank" rel="noreferrer">Azure ← App registrations ← Authentication</a> (הקישור פותח את הדף הנכון).</> },
                            { t: 'תחת «Web ← Redirect URIs» לחצו «Add URI», הדביקו את הכתובת ושמרו (Save). את הישנה אפשר להשאיר.' },
                        ]} />
                        <CopyValue label="Redirect URI" value={mig.m365.redirect || ''} />
                    </> : <Typography variant="body2">Microsoft 365 לא מחובר — אין מה לעשות.</Typography>}
                </Paper>
                <Tip>Duo, Acronis, Priority, Mail2Priority ושרת הדואר — לא צריך לשנות כלום.</Tip>
            </>}
            {nav(true)}
        </>;

        if (t === 'סגירת הגישה הישירה') return <>
            <Lead>השלב האחרון: הכתובת הישירה תפסיק לענות לבקשות מבחוץ, והכול יעבור רק דרך Cloudflare.</Lead>
            {mig && (!mig.portal_url_ok || mig.firewalls.some(x => !x.ok) || mig.ad.some(x => !x.ok)) &&
                <Alert severity="warning" sx={{ mb: 2 }}>לא הכול הועבר: {[!mig.portal_url_ok && 'כתובת הפורטל', mig.firewalls.some(x => !x.ok) && `${mig.firewalls.filter(x => !x.ok).length} FortiGate`, mig.ad.some(x => !x.ok) && `${mig.ad.filter(x => !x.ok).length} סקריפטי AD`].filter(Boolean).join(', ')} — הם יפסיקו לדווח אחרי הסגירה.</Alert>}
            <Typography variant="subtitle1" fontWeight={700}>א. נעילה בפורטל</Typography>
            <Typography variant="body2" sx={{ mb: 1 }}>הפורטל עצמו יסרב לבקשות שמגיעות ישירות (לא דרך Cloudflare), חוץ מכתובות שתשאירו פתוחות — למשל רשת המשרד, למקרה ש-Cloudflare לא זמין.</Typography>
            <TextField size="small" fullWidth label="כתובות / רשתות שנשארות פתוחות ישירות" value={allow} onChange={e => setAllow(e.target.value)} inputProps={{ dir: 'ltr' }}
                helperText="למשל 192.168.0.0/16 או ה-IP הקבוע של המשרד; ריק = אף אחת. השרת עצמו תמיד פתוח." sx={{ mb: 1 }} />
            {s.direct_lock ? <Alert severity="success" sx={{ mb: 1 }} action={<Busy variant="outlined" label="פתיחה" run={async () => { try { const r = await api.raWizLock(false, allow.split(/[\s,;]+/).filter(Boolean)); setOut({ ...out, settings: r.settings }); } catch (e) { err(e); } }} />}>הגישה הישירה נעולה.</Alert>
                : onTunnel ? <Busy label="נעילת הגישה הישירה" color="warning" testid="ra-lock" run={async () => { try { const r = await api.raWizLock(true, allow.split(/[\s,;]+/).filter(Boolean)); setOut({ ...out, settings: r.settings }); enqueueSnackbar('ננעל', { variant: 'success' }); } catch (e) { err(e); } }} />
                    : <Alert severity="info" sx={{ mb: 1 }}>כדי שלא תינעלו בחוץ, הנעילה אפשרית רק כשאתם מחוברים דרך Cloudflare. פתחו <a href={`${s.tunnel_url}/admin/security/remote`} target="_blank" rel="noreferrer" dir="ltr">{s.tunnel_url}</a> והמשיכו משם.</Alert>}
            <CopyValue label="חירום — פתיחה מהשרת (אם Cloudflare לא זמין)" value={`cd ${out.root || '…'}/backend && venv/bin/python -m app.remote_unlock`} />
            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 2 }}>ב. סגירת הפורטים בפיירוול שלפני השרת</Typography>
            <Steps items={[
                { t: <>בפיירוול / הנתב שמפנה מהאינטרנט לשרת הפורטל (Port Forwarding / Virtual IP / NAT): מחקו או כבו את ההפניות של הפורטים <b dir="ltr">443</b>, <b dir="ltr">80</b>{out.https_port && out.https_port !== 443 ? <> ו-<b dir="ltr">{out.https_port}</b></> : null}.</> },
                { t: 'אם משתמשים בגיבויי FortiGate ב-SFTP — את הפורט שלו השאירו, מוגבל לכתובות של הלקוחות.' },
                { t: <>בדיקה: מהטלפון (בלי Wi-Fi של המשרד) פתחו את הכתובת הישירה הישנה — היא לא צריכה להיפתח. <span dir="ltr">{s.tunnel_url}</span> כן.</> },
            ]} />
            <Tip severity="success">זהו. מעכשיו כל הכניסות עוברות ב-Cloudflare. כדאי למחוק את טוקן ה-API (למטה) — הוא נדרש רק לשינויים.</Tip>
            {nav(true)}
        </>;

        // סיום (hybrid)
        return <>
            <Lead>הכתובת <b dir="ltr">{s.tunnel_url}</b> עובדת. הכתובת הישירה נשארת כמו שהייתה — שום אינטגרציה לא צריכה שינוי.</Lead>
            <Typography variant="subtitle1" fontWeight={700}>קישורים במיילים</Typography>
            <Typography variant="body2" sx={{ mb: 1 }}>איזו כתובת תופיע במיילים למשתמשים (פרטי כניסה, התראות):</Typography>
            <TextField select size="small" value={s.links_via} sx={{ minWidth: 300, mb: 2 }} onChange={async e => {
                try { const r = await api.raSaveSettings({ ...s, links_via: e.target.value as 'direct' | 'tunnel' }); setOut({ ...out, settings: r.settings }); enqueueSnackbar('נשמר', { variant: 'success' }); } catch (x) { err(x); }
            }}>
                <MenuItem value="direct">הכתובת הישירה ({out.portal_url || s.direct_url || '—'})</MenuItem>
                <MenuItem value="tunnel">הכתובת של Cloudflare ({s.tunnel_url})</MenuItem>
            </TextField>
            <Typography variant="subtitle1" fontWeight={700}>Microsoft 365</Typography>
            <Typography variant="body2" sx={{ mb: 1 }}>אם תחברו לקוח חדש ל-M365 כשאתם בכתובת של Cloudflare — הוסיפו ב-Azure (App registration ← Authentication ← Redirect URIs) גם את:</Typography>
            <CopyValue label="Redirect URI" value={`${s.tunnel_url}/m365/consent`} />
            <Tip>אפשרויות נוספות (כניסה אוטומטית בלי טופס אחרי Cloudflare, מי מורשה, יומן כניסות) — בלשונית «הגדרות מתקדמות».</Tip>
            {nav(true)}
        </>;
    };

    return (
        <Box data-testid="ra-wizard" sx={{ pb: 12 }}>
            <EditorPathPanel />
            <Stepper nonLinear activeStep={step} alternativeLabel sx={{ mb: 3, overflowX: 'auto', pb: 1 }}>
                {titles.map((t, i) => <Step key={t} completed={i < step}><StepButton onClick={() => setStep(i)}>{t}</StepButton></Step>)}
            </Stepper>
            {body()}
            {(s.cf?.tunnel_id || s.has_cf_token) && (
                <Box sx={{ mt: 4, pt: 2, borderTop: 1, borderColor: 'divider', display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    {s.has_cf_token && <Busy variant="outlined" label="מחיקת טוקן ה-API" run={async () => { try { await api.raWizForgetToken(); await load(); enqueueSnackbar('הטוקן נמחק', { variant: 'success' }); } catch (e) { err(e); } }} />}
                    {s.cf?.tunnel_id && <Busy variant="outlined" color="error" label="ביטול והסרה מ-Cloudflare" run={async () => {
                        if (!window.confirm('למחוק את מה שהאשף יצר ב-Cloudflare (Tunnel, DNS, Access) ולכבות את הגישה מרחוק? רשומת DNS שהוחלפה תוחזר. כתובת הפורטל לא תשתנה לבד.')) return;
                        try { const r = await api.raWizRemove(); await load(); setStep(0); enqueueSnackbar(`הוסר (${r.removed.filter(x => x.ok).length}/${r.removed.length}). כתובת הפורטל: ${r.portal_url || '—'}`, { variant: 'info' }); } catch (e) { err(e); }
                    }} />}
                </Box>
            )}
        </Box>
    );
};

const Pushes: React.FC<{ rows: RaMigrate['firewalls']; link: (id: string) => string; empty: string }> = ({ rows, link, empty }) => (
    rows.length ? (
        <Table size="small"><TableHead><TableRow><TableCell>לקוח</TableCell><TableCell>כתובת אחרונה</TableCell><TableCell>דיווח אחרון</TableCell><TableCell /></TableRow></TableHead>
            <TableBody>{rows.map(r => (
                <TableRow key={r.company_id}>
                    <TableCell><RouterLink to={link(r.company_id)} target="_blank">{r.company || r.company_id}</RouterLink></TableCell>
                    <TableCell dir="ltr">{r.portal_host || '—'}</TableCell>
                    <TableCell>{r.last_push_at ? new Date(r.last_push_at).toLocaleString('he-IL') : '—'}</TableCell>
                    <TableCell>{r.ok ? <OkIcon color="success" sx={{ fontSize: 18 }} /> : <Chip size="small" color="warning" label="עוד לא הועבר" />}</TableCell>
                </TableRow>))}</TableBody></Table>
    ) : <Typography variant="body2" color="text.secondary">{empty}</Typography>
);

export default RemoteAccessWizard;
