/**
 * «אבטחה» (docs/asterisc/SECURITY_PLAN.md §4, stage B): the portal watches the journal of calls and the registrations of the PBX and raises a signal —
 * a call abroad or to a premium number, a number that never called out, calls at night, a burst, too many open lines, a desk phone registered from a new
 * address. The watcher is here, not on the PBX. Serious events are also e-mailed through the system SMTP.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, FormControlLabel, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpSecurity, TpSecurityEvent, TpSecuritySettings } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const SEV: Record<string, { label: string; color: 'error' | 'warning' | 'default' }> = { critical: { label: 'קריטי', color: 'error' }, high: { label: 'גבוה', color: 'error' }, medium: { label: 'בינוני', color: 'warning' } };
const DAYS: { d: number; label: string }[] = [{ d: 6, label: 'א׳' }, { d: 0, label: 'ב׳' }, { d: 1, label: 'ג׳' }, { d: 2, label: 'ד׳' }, { d: 3, label: 'ה׳' }, { d: 4, label: 'ו׳' }, { d: 5, label: 'ש׳' }];
const RULES: { key: keyof TpSecuritySettings; label: string; hint: string }[] = [
    { key: 'international', label: 'שיחה לחו״ל', hint: 'קריטי — המרכזייה מאפשרת זאת רק עם קוד PIN, וכל שיחה כזו מוצגת' },
    { key: 'premium', label: 'שיחה למספר בתשלום (1-9xx)', hint: 'קריטי — הניתוב במרכזייה אמור לחסום, שיחה כזו אומרת שהניתוב השתנה' },
    { key: 'new_caller', label: 'מספר שלא חייג החוצה זמן רב', hint: 'גבוה — פועל רק אחרי שביומן יש לפחות שבוע נתונים' },
    { key: 'off_hours', label: 'שיחה יוצאת מחוץ לשעות העבודה', hint: 'גבוה' },
    { key: 'burst', label: 'הרבה שיחות יוצאות בזמן קצר', hint: 'גבוה' },
    { key: 'long_call', label: 'שיחה יוצאת ארוכה במיוחד', hint: 'בינוני' },
    { key: 'channels', label: 'הרבה קווים יוצאים פתוחים יחד', hint: 'בינוני — המגבלה בקו היא 8' },
    { key: 'new_device', label: 'רישום מכתובת / מסוג מכשיר חדש', hint: 'גבוה לטלפון שולחני מכתובת חדשה, בינוני לסוג מכשיר חדש' },
    { key: 'many_devices', label: 'יותר מדי מכשירים על מספר אחד', hint: 'בינוני' },
    { key: 'our_bans', label: 'כתובת שלנו נחסמה', hint: 'קריטי — נבדק כל דקה: מייל מיד ושורה בפעמון עד השחרור. «שלנו» = הרשימה למטה + כתובות שהמספרים שלנו נרשמו מהן ב-14 הימים האחרונים' },
    { key: 'bans', label: 'fail2ban חסם כתובת', hint: 'בינוני לחסימת SIP וקבצי הטלפונים, גבוה ל-SSH ולממשק הניהול; fail2ban שנעצר — קריטי תמיד' },
    { key: 'config_drift', label: 'הגדרות המרכזייה השתנו', hint: 'קריטי למנהלים, גבוה לניתובים / קווים / PIN / SSH / fail2ban, בינוני למספרים והגדרות SIP — השוואה לבדיקה הקודמת' },
    { key: 'new_port', label: 'פורט חדש נפתח במרכזייה', hint: 'גבוה — פורט שאינו מקומי ולא היה פתוח קודם. מייל מסכם אחד ביום, בלי רשימה; פורטי השמע של השיחות (UDP 10000–20000) ופורטי UDP זמניים לא נחשבים' },
    { key: 'new_admin', label: 'מנהל FreePBX חדש / כניסת SSH בסיסמה נפתחה', hint: 'קריטי / גבוה' },
];
const when = (v: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

export const TpSecurityPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<TpSecurity | null>(null);
    const [f, setF] = useState<TpSecuritySettings | null>(null);
    const [mails, setMails] = useState('');
    const [busy, setBusy] = useState(false);
    const [showAll, setShowAll] = useState(false);
    const [portsOpen, setPortsOpen] = useState(false);
    const load = useCallback(async () => {
        try { const r = await api.tpSecurity(); setData(r); setF(r.settings); setMails(r.settings.emails.join(', ')); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הטעינה נכשלה'), { variant: 'error' }); }
    }, [enqueueSnackbar]);
    useEffect(() => { void load(); }, [load]);
    if (!data || !f) return <CircularProgress />;
    const body = (): TpSecuritySettings => ({ ...f, emails: mails.split(/[,\s;]+/).filter(Boolean) });
    const dirty = JSON.stringify({ ...body(), emails: [...body().emails].sort() }) !== JSON.stringify(data.settings);
    const save = async () => {
        setBusy(true);
        try { const r = await api.tpSecuritySave(body()); setData(r); setF(r.settings); setMails(r.settings.emails.join(', ')); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const ack = async (e: TpSecurityEvent) => {
        try { const r = await api.tpSecurityAck(e.id); setData({ ...data, events: data.events.map(x => (x.id === e.id ? r : x)), open: Math.max(data.open - 1, 0) }); }
        catch (x) { enqueueSnackbar(apiErrorText(x, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const ackAll = async (kind?: string) => {
        try { setData(await api.tpSecurityAckAll(kind)); } catch (x) { enqueueSnackbar(apiErrorText(x, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const num = (k: keyof TpSecuritySettings, label: string, min: number, max: number) => (
        <TextField size="small" type="number" label={label} value={f[k] as number} onChange={e => setF({ ...f, [k]: Number(e.target.value) })} slotProps={{ htmlInput: { min, max } }} />);
    const visible = data.events.filter(e => showAll || !e.ack_at);
    const portEvents = visible.filter(e => e.kind === 'new_port');           // one row for all of them (owner 2026-11-19: the list was huge)
    const portsOpenN = portEvents.filter(e => !e.ack_at).length;
    const shown = visible.filter(e => e.kind !== 'new_port' || portsOpen);
    return (
        <Box data-testid="tp-security" sx={{ display: 'grid', gap: 2 }}>
            <Alert severity={data.open ? 'warning' : 'success'}>
                {data.open ? `${data.open} התראות שלא טופלו` : 'אין התראות פתוחות'} · הפורטל עוקב אחרי יומן השיחות והרישומים של המרכזייה ומתריע בפעמון ובמייל. את הפעולה עצמה (חסימה, שינוי ניתוב) עושים במרכזייה.
            </Alert>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }} data-testid="tp-sec-check">
                <Chip size="small" color={!data.check ? 'default' : data.check.ok ? 'success' : 'warning'}
                    label={!data.check ? 'בדיקת ההגנה (כל דקה): עוד לא רצה' : data.check.ok ? `בדיקת ההגנה האחרונה: ${when(data.check.at)}` : `בדיקת ההגנה לא רצה: ${data.check.reason}`} />
                {data.check && !data.check.ok && <Typography variant="caption" color="text.secondary">בדיקה מוצלחת אחרונה: {when(data.check.last_ok)}</Typography>}
                {data.firewall && <Tooltip title={`מדיניות INPUT: ${data.firewall.input_policy || '—'}${data.firewall.input_policy6 ? ` · IPv6: ${data.firewall.input_policy6}` : ''} · חסימות של חומת האש: ${data.firewall.blocked}`}>
                    <Chip size="small" variant="outlined" color={data.firewall.freepbx.running ? 'success' : 'warning'}
                        label={data.firewall.freepbx.running ? 'חומת האש של FreePBX פועלת' : `חומת האש של FreePBX לא פועלת${data.firewall.input_policy === 'ACCEPT' ? ' (המרכזייה פתוחה — רק fail2ban מגן)' : ''}`} />
                </Tooltip>}
            </Box>
            {data.firewall_off && <Alert severity="warning" data-testid="tp-sec-fw-off">
                <b>חומת האש של המרכזייה כבויה</b> (מדיניות INPUT: ACCEPT, חומת האש של FreePBX לא פועלת) — כל {data.ports.length} הפורטים שהמרכזייה מאזינה להם פתוחים לכל מי שמגיע אליה דרך ה-FortiGate; מה שמגן כרגע הוא ה-FortiGate ו-fail2ban.
                כל עוד היא כבויה, המייל היומי אומר רק את זה, בלי רשימת פורטים. את חומת האש מפעילים במרכזייה (סוכן המרכזייה), לא מהפורטל.
            </Alert>}
            {data.our_bans.map(b => <Alert key={`${b.ip}-${b.jail}`} severity="error" data-testid="tp-our-ban">
                <b>המרכזייה חוסמת כתובת שלנו: {b.ip}</b> ({b.label}{b.jail ? ` · ${b.jail}` : ''}{b.since ? ` · מ-${when(b.since)}` : ''}) — המכשירים מהכתובת הזאת לא יכולים להתקשר. לשחרור: «הגבלות המרכזייה» למטה ← fail2ban ← החסימה.
            </Alert>)}
            {!data.listening && !data.demo && <Alert severity="warning">ההאזנה לשיחות כבויה — אין מקור לזיהוי שיחות חשודות (הגדרות המודול ← האזנה לשיחות).</Alert>}
            {data.listening && !data.baseline_ready && <Alert severity="info">ביומן {data.journal_days} ימים בלבד. הכלל «מספר שלא חייג החוצה זמן רב» ייכנס לפעולה אחרי שבוע.</Alert>}
            <Paper variant="outlined" sx={{ p: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                    <Typography fontWeight={600} sx={{ flexGrow: 1 }}>אירועים</Typography>
                    <FormControlLabel label="כולל שטופלו" control={<Switch size="small" checked={showAll} onChange={e => setShowAll(e.target.checked)} />} />
                    {canWrite && data.open > 0 && <Button size="small" onClick={() => ackAll()} data-testid="tp-sec-ack-all">סימון הכול כנבדק</Button>}
                </Box>
                {portEvents.length > 0 && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1, p: 1, borderRadius: 1, bgcolor: 'action.hover' }} data-testid="tp-sec-ports">
                    <Chip size="small" label={SEV.high.label} color={portsOpenN ? 'error' : 'default'} />
                    <Typography variant="body2" sx={{ flexGrow: 1 }}>
                        {portsOpenN ? `${portsOpenN} פורטים חדשים נפתחו במרכזייה` : `${portEvents.length} פורטים חדשים (נבדקו)`}{data.firewall_off ? ' · חומת האש כבויה, כל הפורטים פתוחים' : ''}
                        {' · '}מייל מסכם פעם ביום{data.ports_mail ? ` (אחרון: ${data.ports_mail.slice(6, 8)}.${data.ports_mail.slice(4, 6)})` : ''}
                    </Typography>
                    <Button size="small" onClick={() => setPortsOpen(!portsOpen)} data-testid="tp-sec-ports-toggle">{portsOpen ? 'הסתרת הפורטים' : 'הצגת הפורטים'}</Button>
                    {canWrite && portsOpenN > 0 && <Button size="small" onClick={() => ackAll('new_port')} data-testid="tp-sec-ports-ack">סימון הפורטים כנבדקו</Button>}
                </Box>}
                {shown.length === 0 ? (portEvents.length ? null : <Typography variant="body2" color="text.secondary">אין אירועים להצגה.</Typography>) : (
                    <Table size="small"><TableHead><TableRow><TableCell>חומרה</TableCell><TableCell>מתי</TableCell><TableCell>אירוע</TableCell><TableCell>פרטים</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>{shown.map(e => (
                            <TableRow key={e.id} sx={{ opacity: e.ack_at ? 0.55 : 1 }} data-testid="tp-sec-event">
                                <TableCell><Chip size="small" label={SEV[e.severity]?.label ?? e.severity} color={SEV[e.severity]?.color ?? 'default'} /></TableCell>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{when(e.at)}</TableCell>
                                <TableCell>{e.title}</TableCell>
                                <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{[e.detail.number, e.detail.trunk, e.detail.ip, e.detail.device].filter(Boolean).join(' · ')}</TableCell>
                                <TableCell>{e.ack_at ? <Tooltip title={`${e.ack_by ?? ''} · ${when(e.ack_at)}`}><span>נבדק</span></Tooltip>
                                    : canWrite && <Button size="small" onClick={() => ack(e)}>בדקתי</Button>}</TableCell>
                            </TableRow>))}</TableBody></Table>)}
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>הגדרות</Typography>
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                    <FormControlLabel label="העוקב פעיל" control={<Switch checked={f.enabled} disabled={!canWrite} onChange={e => setF({ ...f, enabled: e.target.checked })} />} />
                    <TextField size="small" sx={{ minWidth: 280, flexGrow: 1 }} label="נמעני מייל להתראות קריטיות וגבוהות (מופרדים בפסיק)" value={mails} disabled={!canWrite} onChange={e => setMails(e.target.value)} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                </Box>
                <Box sx={{ display: 'grid', gap: 0.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    {RULES.map(r => <Tooltip key={r.key} title={r.hint} placement="top-start"><FormControlLabel label={r.label} control={<Switch size="small" checked={f[r.key] as boolean} disabled={!canWrite} onChange={e => setF({ ...f, [r.key]: e.target.checked })} />} /></Tooltip>)}
                </Box>
                <Box sx={{ display: 'grid', gap: 1 }} data-testid="tp-known-ips">
                    <Typography variant="body2" fontWeight={600}>הכתובות שלנו (משרד, VPN, השרת) — חסימה שלהן היא התראה קריטית</Typography>
                    {f.known_ips.map((k, i) => <Box key={i} sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <TextField size="small" label="כתובת IP או טווח" value={k.ip} disabled={!canWrite} sx={{ width: 220 }} slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': `tp-known-ip-${i}` } }}
                            onChange={e => setF({ ...f, known_ips: f.known_ips.map((x, j) => j === i ? { ...x, ip: e.target.value } : x) })} placeholder="84.109.44.178" />
                        <TextField size="small" label="שם" value={k.label} disabled={!canWrite} sx={{ width: 200 }}
                            onChange={e => setF({ ...f, known_ips: f.known_ips.map((x, j) => j === i ? { ...x, label: e.target.value } : x) })} placeholder="משרד" />
                        {canWrite && <Button size="small" color="inherit" onClick={() => setF({ ...f, known_ips: f.known_ips.filter((_x, j) => j !== i) })}>הסרה</Button>}
                    </Box>)}
                    {canWrite && f.known_ips.length < 20 && <Box><Button size="small" variant="outlined" onClick={() => setF({ ...f, known_ips: [...f.known_ips, { ip: '', label: '' }] })} data-testid="tp-known-add">הוספת כתובת</Button></Box>}
                    {!!data.ours_auto.length && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }}>
                        <Typography variant="caption" color="text.secondary">נמצאו אוטומטית (המספרים שלנו נרשמו מהן):</Typography>
                        {data.ours_auto.map(a => <Tooltip key={a.ip} title={a.label}><Chip size="small" variant="outlined" label={a.ip} sx={{ direction: 'ltr' }} /></Tooltip>)}
                    </Box>}
                </Box>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(6, 1fr)' } }}>
                    {num('new_days', 'ימים ל«מספר שלא חייג»', 7, 365)}{num('burst_calls', 'שיחות ב«הרבה שיחות»', 3, 100)}{num('burst_minutes', 'דקות ל«הרבה שיחות»', 1, 120)}
                    {num('long_minutes', 'דקות ל«שיחה ארוכה»', 5, 600)}{num('channels_open', 'קווים פתוחים יחד', 2, 30)}{num('max_devices', 'מכשירים מקסימום למספר', 1, 10)}
                </Box>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField size="small" type="time" label="שעות עבודה — מ-" value={f.start} disabled={!canWrite} onChange={e => setF({ ...f, start: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
                    <TextField size="small" type="time" label="עד" value={f.end} disabled={!canWrite} onChange={e => setF({ ...f, end: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
                    {DAYS.map(x => <Chip key={x.d} size="small" label={x.label} color={f.days.includes(x.d) ? 'primary' : 'default'} variant={f.days.includes(x.d) ? 'filled' : 'outlined'}
                        onClick={canWrite ? () => setF({ ...f, days: f.days.includes(x.d) ? f.days.filter(d => d !== x.d) : [...f.days, x.d].sort() }) : undefined} />)}
                    <Box sx={{ flexGrow: 1 }} />
                    {canWrite && <Button variant="contained" size="small" onClick={save} disabled={!dirty || busy} data-testid="tp-sec-save">שמירה</Button>}
                </Box>
            </Paper>
        </Box>
    );
};
