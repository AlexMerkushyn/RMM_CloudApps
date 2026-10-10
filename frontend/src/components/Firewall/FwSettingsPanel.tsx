/**
 * «פיירוולים» settings (docs/FIREWALL.md): the SFTP receiver of full configuration backups — on / off, the approved port,
 * the address the FortiGates use (NAT), the size limit, its live state and the host key fingerprint — and the full guide:
 * how the module works, how to open the port, what to check, security.
 */
import React, { useEffect, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, FormControlLabel, Paper, Switch, TextField, Typography,
} from '@mui/material';
import { ExpandMore } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { FwAlertsCfg, FwSettings } from '../../types/firewall';
import { apiErrorText } from '../../utils/passwords';

const Guide: React.FC<{ title: string; children: React.ReactNode; open?: boolean }> = ({ title, children, open }) => (
    <Accordion defaultExpanded={open} variant="outlined" disableGutters sx={{ borderRadius: '12px !important', mb: 1, '&:before': { display: 'none' } }}>
        <AccordionSummary expandIcon={<ExpandMore />}><Typography fontWeight={700}>{title}</Typography></AccordionSummary>
        <AccordionDetails sx={{ pt: 0, '& li': { mb: 0.75 }, '& code': { bgcolor: 'action.hover', px: 0.5, borderRadius: 0.5, direction: 'ltr', unicodeBidi: 'embed' } }}>{children}</AccordionDetails>
    </Accordion>
);

/** E-mail alerts (services/firewall/alerts.py): recipients, a switch and a threshold per kind, a test e-mail; the PSIRT state. */
const AlertsBox: React.FC<{ s: FwSettings; canWrite: boolean; onSaved: () => void }> = ({ s, canWrite, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [a, setA] = useState<FwAlertsCfg>(s.alerts);
    const [busy, setBusy] = useState(false);
    const sw = (k: keyof FwAlertsCfg, label: React.ReactNode, extra?: React.ReactNode) => {
        const v = a[k] as { enabled: boolean };
        return (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', py: 0.25 }}>
                <FormControlLabel disabled={!canWrite} sx={{ minWidth: 260 }} control={<Switch size="small" checked={v.enabled} onChange={e => setA({ ...a, [k]: { ...v, enabled: e.target.checked } })} />} label={label} />
                {extra}
            </Box>
        );
    };
    const num = (k: 'offline' | 'license' | 'backup' | 'vulns', field: 'hours' | 'days' | 'min_cvss', label: string, step = 1) => (
        <TextField size="small" type="number" label={label} sx={{ width: 150 }} disabled={!canWrite || !(a[k] as { enabled: boolean }).enabled}
            value={(a[k] as unknown as Record<string, number>)[field]} inputProps={{ step }} onChange={e => setA({ ...a, [k]: { ...a[k], [field]: Number(e.target.value) } })} />
    );
    return (
        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }} data-testid="fw-alerts">
            <Typography variant="h6" fontWeight={700} gutterBottom>התראות במייל</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>נבדקות כל 10 דקות לכל הפיירוולים המחוברים. כל פריט נשלח פעם אחת (או שוב אחרי פרק זמן קבוע לכל סוג), מייל אחד לכל פיירוול, דרך שרת הדואר של המערכת.</Typography>
            <TextField fullWidth size="small" label="נמענים" value={a.recipients} disabled={!canWrite} onChange={e => setA({ ...a, recipients: e.target.value })}
                inputProps={{ dir: 'ltr', 'data-testid': 'fw-alert-recipients' }} helperText="כמה כתובות מופרדות בפסיק; ריק = בלי התראות" sx={{ mb: 1.5 }} />
            {sw('offline', 'הפיירוול לא דיווח', num('offline', 'hours', 'אחרי שעות'))}
            {sw('license', 'רישיון FortiGuard מסתיים', num('license', 'days', 'ימים לפני'))}
            {sw('vulns', 'הקושחה פגיעה (מנוצלות בפועל — תמיד)', num('vulns', 'min_cvss', 'מ-CVSS', 0.1))}
            {sw('vpn_down', 'מנהרת VPN למטה')}
            {sw('backup', 'לא התקבל גיבוי (כשה-SFTP פעיל)', num('backup', 'days', 'אחרי ימים'))}
            {sw('reboot', 'אתחול / החלפה ב-HA')}
            {sw('config_change', 'כל שינוי תצורה')}
            {sw('checks_high', 'בעיית אבטחה חמורה בתצורה')}
            {sw('firmware_update', 'גרסת קושחה מומלצת חדשה (פעם אחת לכל גרסה)')}
            {canWrite && <Box sx={{ display: 'flex', gap: 1, mt: 1.5 }}>
                <Button variant="contained" disabled={busy} data-testid="fw-alerts-save" onClick={async () => {
                    setBusy(true);
                    try { await api.fwSaveAlerts(a); enqueueSnackbar('נשמר', { variant: 'success' }); onSaved(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
                }}>שמירה</Button>
                <Button disabled={busy || !s.alerts.recipients} onClick={async () => {
                    try { const r = await api.fwTestAlerts(); enqueueSnackbar(`נשלח מייל בדיקה אל ${r.to.join(', ')}`, { variant: 'success' }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error' }); }
                }}>מייל בדיקה</Button>
            </Box>}
            <Box sx={{ mt: 2, pt: 1.5, borderTop: 1, borderColor: 'divider', display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="body2" sx={{ flex: 1 }}>
                    עלוני אבטחה של Fortinet (PSIRT) לגרסאות FortiOS: עודכנו {s.psirt_at ? new Date(s.psirt_at).toLocaleString('he-IL') : 'עוד לא'} (פעמיים ביום, אוטומטית).
                    {' '}רשימת גרסאות FortiOS לכל דגם (כלי מסלולי השדרוג של Fortinet): {s.catalog_at ? new Date(s.catalog_at).toLocaleString('he-IL') : 'עוד לא'} (פעם ביום).
                    {s.psirt_error && <Typography component="span" color="error" variant="body2"> שגיאה: {s.psirt_error}</Typography>}
                </Typography>
                {canWrite && <Button size="small" onClick={async () => {
                    try { const r = await api.fwRefreshAdvisories(); enqueueSnackbar(`עודכן: ${r.added} עלונים חדשים${r.catalog ? ` · גרסאות ל-${r.catalog.models} דגמים` : ''}${r.catalog_error ? ` · רשימת הגרסאות נכשלה: ${r.catalog_error}` : ''}`, { variant: r.catalog_error ? 'warning' : 'success' }); onSaved(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'העדכון נכשל'), { variant: 'error' }); }
                }}>עדכון עכשיו</Button>}
            </Box>
        </Paper>
    );
};

export const FwSettingsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<FwSettings | null>(null);
    const [f, setF] = useState({ sftp_enabled: false, sftp_port: '' as string | number, sftp_public_host: '', sftp_public_port: '' as string | number, max_mb: 20 });
    const [busy, setBusy] = useState(false);
    const apply = (x: FwSettings) => {
        setS(x);
        setF({ sftp_enabled: x.sftp_enabled, sftp_port: x.sftp_port ?? '', sftp_public_host: x.sftp_public_host || '', sftp_public_port: x.sftp_public_port ?? '', max_mb: x.max_mb });
    };
    useEffect(() => { api.fwSettings().then(apply).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' })); }, [enqueueSnackbar]);
    useEffect(() => {          // the receiver picks a change up within ~20 seconds — refresh its state meanwhile
        const t = window.setInterval(() => api.fwSettings().then(x => setS(x)).catch(() => undefined), 10000);
        return () => window.clearInterval(t);
    }, []);
    if (!s) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const save = async () => {
        setBusy(true);
        try {
            apply(await api.fwSaveSettings({ sftp_enabled: f.sftp_enabled, sftp_port: f.sftp_port === '' ? null : Number(f.sftp_port),
                sftp_public_host: f.sftp_public_host.trim() || null, sftp_public_port: f.sftp_public_port === '' ? null : Number(f.sftp_public_port), max_mb: Number(f.max_mb) }));
            enqueueSnackbar('נשמר — המקלט מתעדכן תוך כ-20 שניות', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); }
    };
    const st = s.state || {};
    const listening = st.listening === '1';
    const port = f.sftp_public_port || f.sftp_port || '<פורט>';
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="fw-settings">
            <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                    <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>גיבוי מלא של התצורה (SFTP)</Typography>
                    {s.sftp_enabled
                        ? <Chip label={listening ? `מאזין בפורט ${st.port}` : st.error ? 'לא מאזין — שגיאה' : 'מופעל — ממתין להאזנה'} color={listening ? 'success' : st.error ? 'error' : 'warning'} data-testid="fw-sftp-state" />
                        : <Chip label="כבוי" data-testid="fw-sftp-state" />}
                </Box>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                    FortiGate מגביל את גוף ה-webhook לכ-16KB, ולכן תצורה שלמה לא עוברת בו. כשהאפשרות פעילה, האוטומציה של כל FortiGate מריצה את הפקודה המובנית
                    <code dir="ltr"> execute backup config sftp </code> ושולחת את קובץ התצורה המלא למקלט SFTP בפורטל. כבוי — מתקבלים רק המצב ובדיקות האבטחה, בלי גיבוי.
                </Typography>
                {st.error && <Alert severity="error" sx={{ mb: 2 }}>{st.error}</Alert>}
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(4, 1fr)' } }}>
                    <TextField size="small" type="number" label="פורט המקלט בשרת הפורטל" value={f.sftp_port} disabled={!canWrite} onChange={e => setF({ ...f, sftp_port: e.target.value })}
                        inputProps={{ min: 1024, max: 65535, 'data-testid': 'fw-sftp-port' }} helperText="1024–65535, אחרי אישור; לא 22 / 443 / 5432 / 6379 / 8000" />
                    <TextField size="small" label="כתובת שה-FortiGate פונה אליה" value={f.sftp_public_host} disabled={!canWrite} onChange={e => setF({ ...f, sftp_public_host: e.target.value })}
                        inputProps={{ dir: 'ltr' }} placeholder={s.effective_host} helperText={`ריק = ${s.effective_host} (כתובת הפורטל)`} />
                    <TextField size="small" type="number" label="פורט חיצוני (NAT)" value={f.sftp_public_port} disabled={!canWrite} onChange={e => setF({ ...f, sftp_public_port: e.target.value })}
                        inputProps={{ min: 1, max: 65535 }} helperText="ריק = כמו פורט המקלט" />
                    <TextField size="small" type="number" label="גודל קובץ מקסימלי (MB)" value={f.max_mb} disabled={!canWrite} onChange={e => setF({ ...f, max_mb: Number(e.target.value) })}
                        inputProps={{ min: 1, max: 200 }} />
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mt: 2, flexWrap: 'wrap' }}>
                    <FormControlLabel disabled={!canWrite} control={<Switch checked={f.sftp_enabled} onChange={e => setF({ ...f, sftp_enabled: e.target.checked })} inputProps={{ 'aria-label': 'מקלט SFTP פעיל' }} data-testid="fw-sftp-enabled" />}
                        label={<b>{f.sftp_enabled ? 'המקלט פעיל' : 'המקלט כבוי'}</b>} />
                    {canWrite && <Button variant="contained" onClick={save} disabled={busy} data-testid="fw-sftp-save">שמירה</Button>}
                    <Typography variant="caption" color="text.secondary">{s.accounts} חברות עם חשבון SFTP · עודכן {s.updated_by ? `ע״י ${s.updated_by}` : '—'}</Typography>
                </Box>
                <Box sx={{ mt: 2, display: 'grid', gap: 0.5, fontSize: 14 }}>
                    {s.fingerprint && <div>טביעת האצבע של מפתח השרת: <code dir="ltr">{s.fingerprint}</code></div>}
                    {st.last_upload && <div>קובץ אחרון: <span dir="ltr">{st.last_upload}</span></div>}
                    {st.last_auth_fail && <div>ניסיון כניסה כושל אחרון: <span dir="ltr">{st.last_auth_fail}</span></div>}
                </Box>
            </Paper>

            <AlertsBox key={JSON.stringify(s.alerts)} s={s} canWrite={canWrite} onSaved={() => api.fwSettings().then(apply).catch(() => undefined)} />

            <Box>
                <Guide title="איך המודול עובד" open>
                    <ol>
                        <li>לכל חברה נוצר <b>טוקן</b> ו<b>בלוק הגדרות FortiOS</b> (מודול «פיירוולים» ← «חברות» ← החברה ← «חיבור FortiGate»). הבלוק מוצג פעם אחת.</li>
                        <li>מדביקים את הבלוק ב-CLI של ה-FortiGate. הוא מוסיף אוטומציות (Automation Stitch) בשם <code>cloudapps-…</code> — שום דבר אחר לא משתנה.</li>
                        <li><b>פעם ביום</b> (בשעה שנבחרה): ה-FortiGate מריץ פקודות קריאה בלבד (<code>get system status</code>, <code>get system performance status</code>, <code>get vpn ipsec tunnel summary</code>, <code>diagnose autoupdate versions</code>…) ושולח את הפלט לפורטל ב-HTTPS (webhook), בשלושה חלקים קטנים.</li>
                        <li><b>גיבוי:</b> כשמקלט ה-SFTP פעיל — פעם ביום ומיד אחרי כל שינוי תצורה, ה-FortiGate שולח את הקובץ המלא (<code>execute backup config sftp</code>). הפורטל שומר גרסה רק כשמשהו השתנה, מוצפנת, ואפשר להשוות בין גרסאות.</li>
                        <li><b>אירועים:</b> אתחול, החלפה ב-HA, רישיון שעומד לפוג — נשלחים מיד.</li>
                        <li>הפורטל <b>אף פעם לא מתחבר לפיירוול</b> ולא שומר אצלו סיסמה של הפיירוול. כל התקשורת יוצאת מה-FortiGate.</li>
                    </ol>
                </Guide>
                <Guide title="קושחה ופגיעויות">
                    <ul>
                        <li>פעמיים ביום הפורטל קורא את עלוני האבטחה הרשמיים של Fortinet (PSIRT — RSS וקובצי CSAF) ושומר את אלה שנוגעים ל-FortiOS: אילו גרסאות פגיעות ובאיזו גרסה זה תוקן בכל ענף.</li>
                        <li>מרשימת CISA (Known Exploited Vulnerabilities) מסומנות פגיעויות שמנוצלות בפועל.</li>
                        <li>לכל פיירוול: כמה פגיעויות ידועות לגרסה שלו, לאיזו גרסה לעדכן באותו ענף, ואם התיקון קיים רק בענף חדש — לאיזו גרסה לעבור (אם הדגם תומך).</li>
                        <li>מגבלה: ה-RSS של Fortinet מכיל רק את 50 העלונים האחרונים — הרשימה בפורטל מצטברת מיום ההפעלה.</li>
                        <li>הפורטל לא מעדכן קושחה — העדכון נעשה ידנית ב-FortiGate.</li>
                    </ul>
                </Guide>
                <Guide title="עדכוני קושחה — איזו גרסה להתקין">
                    <ul>
                        <li><b>רשימת הגרסאות לכל דגם:</b> פעם ביום הפורטל קורא מכלי מסלולי השדרוג הציבורי של Fortinet (docs.fortinet.com/upgrade-tool) את כל גרסאות FortiOS שיצאו לדגם (לפי 6 התווים הראשונים של המספר הסידורי, למשל FGT60F), כולל build וסוג: <b>Mature</b> (בשלה, לייצור) או <b>Feature</b> (יכולות חדשות).</li>
                        <li><b>הגרסה המומלצת:</b> מבין הגרסאות הבשלות העדכניות של הענף הנוכחי ושל הענפים החדשים יותר — הנמוכה ביותר שאין לה פגיעויות ידועות (לפי עלוני PSIRT). אם לכולן יש — זו עם הכי מעט פגיעויות חמורות.</li>
                        <li><b>מסלול השדרוג:</b> לגרסה המומלצת (ולחדשה ביותר) — השלבים ש-Fortinet ממליצה, עם קישורים ל-Release Notes: הוראות שדרוג, הודעות חשובות, בעיות ידועות.</li>
                        <li><b>מהפיירוול עצמו (גיבוי):</b> הדיווח היומי מסתיים בפקודות קריאה <code dir="ltr">diagnose test application forticldd 14</code> ו-<code dir="ltr">diagnose fdsm image-list</code> — מה ש-FortiGuard מציע למכשיר הזה (דורש חוזה FortiCare בתוקף). הן האחרונות בשרשרת, כך שאם הן לא נתמכות בגרסה מסוימת — שאר הדיווח והגיבוי לא נפגעים. כדי לקבל אותן צריך להדביק את הבלוק המעודכן.</li>
                        <li>התראה במייל «גרסת קושחה מומלצת חדשה» נשלחת פעם אחת לכל צירוף גרסה מותקנת ← מומלצת.</li>
                        <li>כלי מסלולי השדרוג אינו API מתועד של Fortinet; אם הוא ישתנה או לא יהיה זמין — יוצג «אין נתונים» והמודול ימשיך לעבוד על נתוני PSIRT.</li>
                    </ul>
                </Guide>
                <Guide title="הפעלת גיבוי מלא ב-SFTP — שלב אחר שלב">
                    <ol>
                        <li><b>בוחרים פורט ומאשרים אותו</b> (למשל 2222). הפורט חייב להיות 1024 ומעלה ולא תפוס על ידי שירות אחר בשרת הפורטל.</li>
                        <li><b>פותחים את הפורט מבחוץ אל שרת הפורטל:</b>
                            <ul>
                                <li>אם הפורטל מאחורי FortiGate / NAT (כמו שרת הייצור): Virtual IP / Port Forwarding מ-<code>{port}</code> החיצוני אל כתובת השרת הפנימית ופורט המקלט, ומדיניות שמתירה TCP לפורט הזה. מומלץ להגביל את מקור החיבור לכתובות של ה-FortiGate של הלקוחות (או לפחות לישראל).</li>
                                <li>אם בשרת יש חומת אש (ufw / iptables) — לאפשר את הפורט.</li>
                                <li>אם הפורט החיצוני שונה מהפנימי — ממלאים «פורט חיצוני (NAT)».</li>
                                <li>אם ה-FortiGate פונה לשם או לכתובת אחרת מכתובת הפורטל — ממלאים «כתובת שה-FortiGate פונה אליה».</li>
                            </ul>
                        </li>
                        <li><b>מפעילים כאן</b> את המתג ושומרים. תוך כ-20 שניות המצב משתנה ל«מאזין בפורט …». אם מופיעה שגיאה (למשל הפורט תפוס) — בוחרים פורט אחר.</li>
                        <li><b>בודקים מבחוץ</b>, ממחשב מחוץ לרשת: <code>sftp -P {port} test@{f.sftp_public_host || s.effective_host}</code> — צריכה להופיע בקשת סיסמה (הכניסה תיכשל — זה תקין; העיקר שהפורט פתוח). אפשר להשוות את טביעת האצבע של המפתח לזו שמוצגת למעלה.</li>
                        <li><b>בכל חברה</b> לוחצים «טוקן והגדרות חדשים» — עכשיו הבלוק כולל את הגיבוי ב-SFTP עם חשבון נפרד לחברה. ב-FortiGate מדביקים קודם את בלוק ההסרה ואחר כך את הבלוק החדש.</li>
                        <li>מריצים <code>diagnose automation test cloudapps-daily</code>. ב«מה הגיע» של החברה מופיעה שורה «SFTP: גיבוי מלא חדש נשמר», ובלשונית «גיבויי תצורה» — הגרסה.</li>
                    </ol>
                </Guide>
                <Guide title="אבטחה">
                    <ul>
                        <li>לכל חברה <b>חשבון SFTP נפרד</b> עם סיסמה אקראית; הפורטל שומר רק את ה-SHA-256 שלה. טוקן חדש לחברה מחליף גם את החשבון.</li>
                        <li>החשבון יכול <b>רק להעלות קובץ</b>: אין קריאה, אין רשימת קבצים, אין מחיקה, אין תיקיות, אין Shell / פקודות / העברת פורטים. אין גישה לקבצי השרת — הקובץ נשמר ישר במסד הנתונים.</li>
                        <li>קובץ מעל הגודל המקסימלי נדחה. 10 סיסמאות שגויות מאותה כתובת — הכתובת נחסמת ל-15 דקות.</li>
                        <li>הגיבויים נשמרים <b>מוצפנים</b> (gzip + Fernet). הורדה והשוואה — רק בהרשאה «הורדת גיבויי תצורה», וכל פעולה נרשמת ביומן הביקורת.</li>
                        <li>מפתח השרת נוצר פעם אחת ונשמר מוצפן — טביעת האצבע לא משתנה בין הפעלות.</li>
                        <li>הסיסמה של חשבון ה-SFTP נמצאת בתוך הגדרות האוטומציה ב-FortiGate (כמו כל פקודת backup); היא מאפשרת רק להעלות קבצים של אותה חברה.</li>
                        <li>כשהמקלט כבוי — הפורט לא מאזין בכלל.</li>
                    </ul>
                </Guide>
                <Guide title="פתרון בעיות">
                    <ul>
                        <li><b>שום דבר לא מגיע:</b> «מה הגיע» בדף החברה ריק → ה-FortiGate לא מגיע לפורטל. ב-FortiGate: <code>diagnose debug application autod -1</code>, <code>diagnose debug enable</code>, <code>diagnose automation test cloudapps-daily</code>, ואחר כך <code>diagnose debug disable</code>.</li>
                        <li><b>«התצורה הגיעה חתוכה»:</b> הגיבוי נשלח ב-webhook (המקלט כבוי, או שהבלוק נוצר לפני שהופעל) — מפעילים את המקלט ויוצרים בלוק חדש.</li>
                        <li><b>אין קובץ SFTP:</b> בודקים שהפורט פתוח מבחוץ (שלב 4), שהמקלט «מאזין», ומריצים ידנית ב-FortiGate את פקודת <code>execute backup config sftp</code> מתוך הבלוק — היא מציגה את השגיאה.</li>
                        <li><b>«ניסיון כניסה כושל»:</b> הבלוק ב-FortiGate ישן (נוצר טוקן חדש אחריו) — מדביקים את הבלוק העדכני.</li>
                        <li><b>הגבלות FortiOS:</b> בכתובות אסור <code>?</code> (ה-CLI מפרש אותו כעזרה); גוף webhook מוגבל לכ-16KB — לכן המצב נשלח בשלושה חלקים.</li>
                    </ul>
                </Guide>
            </Box>
        </Box>
    );
};
