/**
 * The firewalls of one company (docs/FIREWALL.md) — in «תיק לקוח» → «פיירוול» and in the module (/firewall/companies/:id):
 * a card per FortiGate with its own «טוקן» window (which connection, the token's hint, a new token only after a warning —
 * owner 2026-10-22), «לא מדווח» opens why (diagnosis), and one FortiGate in detail:
 * model / firmware / HA / load, FortiGuard licences, VPN tunnels, interfaces, security checks of its configuration,
 * configuration backups (download / compare — firewall.backups), events and what arrived (the setup check).
 */
import { HostingIpNotice } from '../Modules/HostingIpNotice';
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, LinearProgress,
    MenuItem, Paper, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    CompareArrows as DiffIcon, ContentCopy as CopyIcon, DeleteOutline as DeleteIcon, Download as DownloadIcon, Key as KeyIcon,
    Refresh as RefreshIcon, Security as FwIcon, Add as AddIcon, HelpOutline as WhyIcon, Edit as EditIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkAnyPermission, checkPermission } from '../PermissionGuard';
import type { FwCli, FwCompany, FwConfigRow, FwDevice, FwDiagnosis, FwLink, FwPathStep, FwPush, FwRelease, FwUpdates } from '../../types/firewall';
import { apiErrorText } from '../../utils/passwords';
import { ago, dt } from '../M365/m365Util';

const SEV: Record<string, { label: string; color: 'error' | 'warning' | 'info' | 'default' }> = {
    high: { label: 'גבוה', color: 'error' }, medium: { label: 'בינוני', color: 'warning' }, low: { label: 'נמוך', color: 'info' }, info: { label: 'מידע', color: 'default' },
};
const days = (d?: string | null) => (d ? Math.ceil((new Date(d).getTime() - Date.now()) / 86400000) : null);

const CodeBox: React.FC<{ text: string; testid?: string; height?: number }> = ({ text, testid, height = 320 }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <Box sx={{ position: 'relative' }}>
            <Box component="pre" dir="ltr" data-testid={testid}
                sx={{ m: 0, p: 1.5, bgcolor: '#1e1e1e', color: '#d4d4d4', borderRadius: 2, fontSize: 12, maxHeight: height, overflow: 'auto', whiteSpace: 'pre', textAlign: 'left' }}>{text}</Box>
            <Tooltip title="העתקה"><IconButton size="small" aria-label="העתקה" sx={{ position: 'absolute', top: 6, left: 6, color: '#ddd' }}
                onClick={() => navigator.clipboard?.writeText(text).then(() => enqueueSnackbar('הועתק', { variant: 'success' }))}><CopyIcon fontSize="small" /></IconButton></Tooltip>
        </Box>
    );
};

/** Connecting: a new token + the FortiOS block with it (shown once), the test command, the removal block. */
/** Which connection the dialog makes a token for: the company's first FortiGate, one more, or an existing extra one. */
type SetupTarget = { kind: 'main' } | { kind: 'new' } | { kind: 'link'; id: number; label: string | null; vdoms?: string[] | null; hour?: number; syntax?: string; events?: boolean };

/** What a new token replaces: the current token's hint and the FortiGates that use it (they stop until the new block is pasted). */
type Replacing = { hint: string | null; devices: string[] } | null;

const SetupDialog: React.FC<{ cid: string; company: string; target: SetupTarget | null; replacing: Replacing; suggestVdoms: string[]; mainOptions: Record<string, unknown>; onClose: () => void; onDone: () => void }> = (
    { cid, company, target, replacing, suggestVdoms, mainOptions, onClose, onDone },
) => {
    const { enqueueSnackbar } = useSnackbar();
    const [syntax, setSyntax] = useState('7.2');
    const [hour, setHour] = useState(2);
    const [events, setEvents] = useState(true);
    const [multi, setMulti] = useState(false);
    const [vdoms, setVdoms] = useState('');
    const [label, setLabel] = useState('');
    const [res, setRes] = useState<FwCli | null>(null);
    const [busy, setBusy] = useState(false);
    const [seen, setSeen] = useState<SetupTarget | null>(null);
    const [understood, setUnderstood] = useState(false);
    if (target !== seen) {                    // a new opening: start from what this connection had
        setSeen(target);
        setUnderstood(false);
        if (target) {
            const o = (target.kind === 'link' ? { vdoms: target.vdoms, hour: target.hour, syntax: target.syntax, events: target.events } : target.kind === 'main' ? mainOptions : {}) as
                { vdoms?: string[] | null; hour?: number; syntax?: string; events?: boolean };
            setSyntax(o.syntax || '7.2'); setHour(typeof o.hour === 'number' ? o.hour : 2); setEvents(o.events !== false);
            setMulti(!!o.vdoms); setVdoms((o.vdoms || suggestVdoms).join(', ')); setLabel(target.kind === 'link' ? target.label || '' : '');
            setRes(null);
        }
    }
    const names = vdoms.split(/[\s,;]+/).map(x => x.trim()).filter(Boolean);
    const go = async () => {
        if (!target) return;
        setBusy(true);
        const body = { syntax, hour, events, vdoms: multi ? names : null, label: target.kind === 'main' ? undefined : label };
        try {
            setRes(target.kind === 'main' ? await api.fwNewToken(cid, body) : target.kind === 'new' ? await api.fwNewLink(cid, body) : await api.fwLinkToken(target.id, body));
            onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const close = () => { setRes(null); onClose(); };
    const title = !target ? '' : target.kind === 'new' ? 'הוספת FortiGate' : target.kind === 'link' ? `טוקן חדש — ${target.label || 'FortiGate נוסף'}` : 'חיבור FortiGate';
    return (
        <Dialog open={!!target} onClose={close} maxWidth="md" fullWidth>
            <DialogTitle>{title} — {company}</DialogTitle>
            <DialogContent dividers>
                {!res ? (<>
                    <Typography variant="body2" sx={{ mb: 2 }}>
                        הפורטל ייצור טוקן ובלוק הגדרות ל-FortiGate. ה-FortiGate עצמו שולח לפורטל (HTTPS יוצא בלבד) פעם ביום את המצב והגיבוי, ומיד כשהתצורה משתנה.
                        הפורטל לא מתחבר לפיירוול, לא שומר אצלו סיסמה, וב-FortiGate נוספות רק אוטומציות שמריצות פקודות קריאה (get / show / diagnose).
                    </Typography>
                    {target?.kind !== 'main' && <TextField size="small" fullWidth label="שם לזיהוי (למשל «סניף חיפה» או «DC»)" value={label} onChange={e => setLabel(e.target.value)} sx={{ mb: 2 }} inputProps={{ maxLength: 120 }} />}
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                        <TextField select size="small" label="גרסת FortiOS" value={syntax} onChange={e => setSyntax(e.target.value)} helperText="משנה רק את תחביר ה-Stitch">
                            <MenuItem value="7.2">7.2 ומעלה</MenuItem><MenuItem value="7.0">7.0</MenuItem>
                        </TextField>
                        <TextField select size="small" label="שעת הדיווח היומי" value={hour} onChange={e => setHour(Number(e.target.value))}>
                            {Array.from({ length: 24 }, (_, h) => <MenuItem key={h} value={h}>{`${h}:xx`}</MenuItem>)}
                        </TextField>
                    </Box>
                    <FormControlLabel sx={{ mt: 1 }} control={<Checkbox checked={events} onChange={e => setEvents(e.target.checked)} />} label="לשלוח גם אירועים: אתחול, החלפה ב-HA, רישיון שעומד לפוג" />
                    <FormControlLabel control={<Checkbox checked={multi} onChange={e => setMulti(e.target.checked)} data-testid="fw-vdom-mode" />}
                        label="ב-FortiGate מוגדרים כמה VDOM (Virtual domain configuration: multiple)" />
                    {multi && <TextField size="small" fullWidth label="שמות ה-VDOM" value={vdoms} onChange={e => setVdoms(e.target.value)} sx={{ mt: 1 }} inputProps={{ dir: 'ltr', 'data-testid': 'fw-vdoms' }}
                        helperText={<>מופרדים בפסיק, בדיוק כמו ב-FortiGate (רשימה: <span dir="ltr">config global → diagnose sys vd list</span>, שורות name=). המנהרות יוצגו לכל VDOM; הגיבוי — כל התצורה.
                            {suggestVdoms.length ? ` הפורטל ראה: ${suggestVdoms.join(', ')}.` : ''}</>} />}
                    {replacing ? (
                        <Alert severity="error" sx={{ mt: 1 }} data-testid="fw-replace-warning">
                            <Typography fontWeight={700}>הטוקן הנוכחי{replacing.hint ? <> (<bdi dir="ltr">{replacing.hint}…</bdi>)</> : ''} יפסיק לעבוד מיד אחרי יצירת החדש.</Typography>
                            <Typography variant="body2">
                                {replacing.devices.length ? <>חובה להדביק את הבלוק החדש ב-<b>{replacing.devices.join(', ')}</b> — עד אז {replacing.devices.length > 1 ? 'הם לא ידווחו' : 'הוא לא ידווח'} לפורטל (בלי מצב, גיבויים והתראות).</>
                                    : 'כל FortiGate שמשתמש בו יפסיק לדווח עד שיודבק בו הבלוק החדש.'}
                                {' '}הבלוק מוצג פעם אחת בלבד.{target?.kind === 'main' ? ' לפיירוול נוסף של החברה — «הוספת FortiGate» (טוקן נפרד, בלי לנתק את הקיימים).' : ''}
                            </Typography>
                            <FormControlLabel sx={{ mt: 0.5 }} control={<Checkbox checked={understood} onChange={e => setUnderstood(e.target.checked)} data-testid="fw-replace-ok" />}
                                label="הבנתי — אדביק את הבלוק החדש ב-FortiGate" />
                        </Alert>
                    ) : target?.kind === 'new' && <Alert severity="info" sx={{ mt: 1 }}>ל-FortiGate הזה יהיו טוקן וחשבון גיבוי משלו — הפיירוולים האחרים של החברה ממשיכים לדווח כרגיל.</Alert>}
                </>) : (<>
                    <Alert severity="success" sx={{ mb: 1.5 }}>הטוקן נוצר. <b>הבלוק מוצג פעם אחת</b> — העתיקו אותו עכשיו.</Alert>
                    <HostingIpNotice what="ה-FortiGate" sx={{ mb: 1.5 }} />
                    {res.sftp ? <Alert severity="info" sx={{ mb: 1.5 }}>הבלוק כולל גיבוי מלא ב-SFTP עם חשבון נפרד.</Alert>
                        : <Alert severity="warning" sx={{ mb: 1.5 }}>מקלט ה-SFTP כבוי — יתקבלו המצב ובדיקות האבטחה, <b>בלי גיבוי מלא</b>. להפעלה: ניהול ← מודולים ← פיירוולים ← «הגדרות, גיבוי והסבר», ואז ליצור כאן בלוק חדש.</Alert>}
                    {multi && <Alert severity="info" sx={{ mb: 1.5 }}>מצב VDOM: הבלוק עטוף ב-<span dir="ltr">config global … end</span> — מדביקים אותו כמו שהוא מהשורה הראשית של ה-CLI.</Alert>}
                    <Typography variant="subtitle2" gutterBottom>0. אם כבר הודבק בלוק קודם ב-FortiGate הזה — קודם בלוק ההסרה (בתחתית), ואחר כך החדש.</Typography>
                    <Typography variant="subtitle2" gutterBottom>1. הדביקו ב-CLI של ה-FortiGate (Dashboard ← CLI Console, או SSH):</Typography>
                    <CodeBox text={res.cli} testid="fw-cli" />
                    <Typography variant="subtitle2" sx={{ mt: 2 }} gutterBottom>2. בדיקה מיידית (שולח עכשיו מצב וגיבוי):</Typography>
                    <CodeBox text={res.test} height={80} />
                    <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>אחרי הבדיקה רעננו את הדף: ה-FortiGate יופיע, וב«מה הגיע» רואים כל דיווח שהתקבל.</Typography>
                    <Typography variant="subtitle2" sx={{ mt: 2 }} gutterBottom>להסרה מה-FortiGate (אם תרצו בעתיד):</Typography>
                    <CodeBox text={res.removal} height={120} />
                </>)}
            </DialogContent>
            <DialogActions>
                <Button onClick={close}>{res ? 'סגירה' : 'ביטול'}</Button>
                {!res && <Button variant="contained" color={replacing ? 'error' : 'primary'} onClick={go} disabled={busy || (multi && !names.length) || (!!replacing && !understood)} startIcon={busy ? <CircularProgress size={14} /> : <KeyIcon />} data-testid="fw-create-token">{replacing ? 'החלפת הטוקן' : 'יצירת טוקן והגדרות'}</Button>}
            </DialogActions>
        </Dialog>
    );
};

const Line: React.FC<{ k: string; v: React.ReactNode }> = ({ k, v }) => (
    <TableRow><TableCell sx={{ color: 'text.secondary', width: 190, py: 0.6 }}>{k}</TableCell><TableCell sx={{ py: 0.6 }}>{v ?? '—'}</TableCell></TableRow>
);

/** «לא מדווח» → why (owner 2026-10-22): refused pushes (a replaced / wrong token, another company's), a revoked token,
 * pushes that did not take, only events without the daily status, or nothing at all — from the portal's own records. */
const DiagnosisDialog: React.FC<{ device: FwDevice | null; onClose: () => void; onToken?: () => void }> = ({ device, onClose, onToken }) => {
    const [res, setRes] = useState<{ id: number; d: FwDiagnosis | null; error?: string } | null>(null);
    useEffect(() => {
        if (!device) return;
        let live = true;
        api.fwDiagnosis(device.id).then(d => live && setRes({ id: device.id, d }))
            .catch(e => live && setRes({ id: device.id, d: null, error: apiErrorText(e, 'שגיאה') }));
        return () => { live = false; };
    }, [device]);
    const d = res && device && res.id === device.id ? res.d : null;
    const error = res && device && res.id === device.id ? res.error : undefined;
    const c = d?.connection;
    return (
        <Dialog open={!!device} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{d?.online ? 'מצב הדיווח' : 'למה לא מדווח'} — {device?.name}</DialogTitle>
            <DialogContent dividers data-testid="fw-diagnosis">
                {error ? <Alert severity="error">{error}</Alert> : !d ? <Box textAlign="center" py={3}><CircularProgress /></Box> : (<>
                    <Box sx={{ display: 'grid', gap: 1, mb: 2 }}>
                        {d.reasons.map((r, i) => (
                            <Alert key={i} severity={r.level} data-testid="fw-reason"><Typography fontWeight={700}>{r.title}</Typography><Typography variant="body2">{r.text}</Typography></Alert>
                        ))}
                    </Box>
                    <Table size="small"><TableBody>
                        <Line k="דיווח יומי אחרון" v={d.last_status_at ? `${dt(d.last_status_at)} (${ago(d.last_status_at)})` : 'עוד לא'} />
                        <Line k="גיבוי אחרון" v={d.last_config_at ? `${dt(d.last_config_at)} (${ago(d.last_config_at)})` : '—'} />
                        <Line k="אירוע אחרון" v={d.last_event_at ? dt(d.last_event_at) : '—'} />
                        <Line k="כתובת IP של ה-FortiGate" v={d.last_ip ? <bdi dir="ltr">{d.last_ip}</bdi> : null} />
                        <Line k="חיבור" v={c ? (c.kind === 'link' ? `«${c.label || 'FortiGate נוסף'}» — טוקן משלו` : 'החיבור הראשי של החברה') : null} />
                        <Line k="טוקן נוכחי" v={c?.token_set ? <><bdi dir="ltr">{c.token_hint}…</bdi> · נוצר {dt(c.token_created_at)}{c.token_created_by ? ` ע״י ${c.token_created_by}` : ''}</> : 'אין — בוטל'} />
                        <Line k="דיווחים שנדחו" v={d.rejects.length ? d.rejects.map(r => `${r.count} (${r.reason === 'bad_token' ? 'טוקן לא תקף' : 'טוקן של חברה אחרת'}, אחרון ${ago(r.last_at)})`).join(' · ') : 'אין'} />
                    </TableBody></Table>
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                        «מדווח» = התקבל דיווח ב-{d.online_hours} השעות האחרונות. הפורטל לא מתחבר לפיירוול — הכל לפי מה שה-FortiGate שלח (או ניסה לשלוח).
                    </Typography>
                </>)}
            </DialogContent>
            <DialogActions>
                {onToken && <Button startIcon={<KeyIcon />} onClick={onToken}>טוקן</Button>}
                <Button onClick={onClose}>סגירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/** The commands for the «טוקן» window (owner 2026-10-27): the immediate test of each report and the removal — one box each,
 *  nothing secret (the token itself is never shown again). */
const TokenCommands: React.FC<{ events: boolean; vdoms?: string[] }> = ({ events, vdoms }) => {
    const [cmds, setCmds] = useState<{ daily: string; change: string; removal: string } | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => { api.fwCommands(events, vdoms).then(setCmds).catch(() => setFailed(true)); }, [events, vdoms]);
    if (failed) return null;
    if (!cmds) return <CircularProgress size={18} sx={{ mt: 2 }} />;
    return (
        <Box sx={{ mt: 2 }} data-testid="fw-token-commands">
            <Typography variant="subtitle2" gutterBottom>פקודות להעתקה ב-CLI של ה-FortiGate</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>בדיקה מיידית — כל פקודה שולחת עכשיו דיווח לפורטל (אחרי הדבקת הבלוק של הטוקן):</Typography>
            <Typography variant="caption" color="text.secondary">דיווח יומי — מצב, בדיקות אבטחה וגיבוי</Typography>
            <CodeBox text={cmds.daily} height={vdoms?.length ? 80 : 44} testid="fw-cmd-daily" />
            <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: 'block' }}>דיווח על שינוי תצורה</Typography>
            <CodeBox text={cmds.change} height={vdoms?.length ? 80 : 44} testid="fw-cmd-change" />
            <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: 'block' }}>הסרת כל ההגדרות של הפורטל מה-FortiGate (למחיקת החיבור או לפני בלוק חדש)</Typography>
            <CodeBox text={cmds.removal} height={150} testid="fw-cmd-removal" />
        </Box>
    );
};

/** The team's own name for a FortiGate (owner 2026-10-27); empty = back to the name the device reports. */
const RenameDialog: React.FC<{ device: FwDevice; onClose: () => void; onSaved: (d: FwDevice) => void }> = ({ device, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [value, setValue] = useState(device.alias || '');
    const [busy, setBusy] = useState(false);
    const save = async () => {
        setBusy(true);
        try { onSaved(await api.fwRename(device.id, value.trim() || null)); onClose(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת השם'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
            <DialogTitle>שם הפיירוול</DialogTitle>
            <DialogContent dividers data-testid="fw-rename-dialog">
                <TextField autoFocus fullWidth size="small" label="שם בפורטל" value={value} onChange={e => setValue(e.target.value)} inputProps={{ maxLength: 120, 'data-testid': 'fw-rename-input' }}
                    onKeyDown={e => { if (e.key === 'Enter') save(); }} placeholder={device.hostname || device.serial}
                    helperText={`השם שמופיע בפורטל, בהתראות ובמיילים. ריק = השם שה-FortiGate מדווח${device.hostname ? ` (${device.hostname})` : ''}.`} />
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                    השם משתנה רק בפורטל — ב-FortiGate עצמו לא משתנה דבר, והשם שהוא מדווח ממשיך להתעדכן ברקע.
                </Typography>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={busy} data-testid="fw-rename-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/** The token of one FortiGate's connection: the company's first connection (maybe shared) or its own (fw_links). */
type TokenTarget = { device: FwDevice | null; link: FwLink | null };

const TokenDialog: React.FC<{ c: FwCompany; target: TokenTarget | null; canManage: boolean; onClose: () => void; onNew: (t: SetupTarget) => void; onChanged: () => void }> = (
    { c, target, canManage, onClose, onNew, onChanged },
) => {
    const { enqueueSnackbar } = useSnackbar();
    if (!target) return null;
    const { device, link } = target;
    const src = c.source;
    const linked = new Set(c.links.map(l => l.device_id).filter(Boolean));
    const shared = link ? [] : c.devices.filter(d => !linked.has(d.id));
    const t = link
        ? { set: link.token_set, hint: link.token_hint, at: link.token_created_at, by: link.token_created_by, push: link.last_push_at, ip: link.last_ip, sftp: link.sftp_last_at, opt: link.options }
        : { set: src.token_set, hint: src.token_hint, at: src.token_created_at, by: src.token_created_by, push: src.last_push_at, ip: src.last_ip, sftp: src.sftp_last_at, opt: src.options as FwLink['options'] };
    const name = device ? device.name : link?.label || 'FortiGate';
    const revoke = async () => {
        const msg = link
            ? `למחוק את החיבור «${link.label || 'FortiGate נוסף'}»? הטוקן וחשבון הגיבוי שלו מפסיקים מיד; הנתונים והגיבויים של הפיירוול נשמרים. ב-FortiGate עצמו כדאי להדביק את בלוק ההסרה.`
            : `לבטל את הטוקן של החיבור הראשי? ${shared.length ? shared.map(d => d.name).join(', ') + ' יפסיק' + (shared.length > 1 ? 'ו' : '') : 'FortiGate שמשתמש בו יפסיק'} לדווח (הנתונים והגיבויים נשמרים).`;
        if (!window.confirm(msg)) return;
        try { await (link ? api.fwDeleteLink(link.id) : api.fwRevoke(c.company_id)); onChanged(); onClose(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    return (
        <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}><KeyIcon color="primary" /> טוקן — {name}</DialogTitle>
            <DialogContent dividers data-testid="fw-token-dialog">
                <Table size="small"><TableBody>
                    <Line k="חיבור" v={link ? `«${link.label || 'FortiGate נוסף'}» — טוקן וחשבון גיבוי משלו` : 'החיבור הראשי של החברה'} />
                    {!link && shared.length > 1 && <Line k="משותף ל" v={shared.map(d => d.name).join(', ')} />}
                    <Line k="טוקן" v={t.set ? <bdi dir="ltr" data-testid="fw-token-hint">{t.hint}…</bdi> : <Chip size="small" color="error" label="אין טוקן — הדיווחים נדחים" />} />
                    <Line k="נוצר" v={t.at ? `${dt(t.at)}${t.by ? ` ע״י ${t.by}` : ''}` : null} />
                    <Line k="דיווח אחרון בטוקן" v={t.push ? `${ago(t.push)}${t.ip ? ` · מ-${t.ip}` : ''}` : 'עוד לא'} />
                    <Line k="גיבוי SFTP" v={!c.sftp_on ? 'כבוי בהגדרות המודול' : t.sftp ? ago(t.sftp) : 'עוד לא התקבל'} />
                    <Line k="הגדרות הבלוק" v={[t.opt?.hour !== undefined ? `דיווח יומי ב-${t.opt.hour}:xx` : null, t.opt?.syntax ? `FortiOS ${t.opt.syntax}` : null,
                        t.opt?.vdoms ? `VDOM: ${t.opt.vdoms.join(', ')}` : null].filter(Boolean).join(' · ') || null} />
                </TableBody></Table>
                <TokenCommands key={`${t.opt?.events}|${(t.opt?.vdoms || []).join(',')}`} events={t.opt?.events !== false} vdoms={t.opt?.vdoms || undefined} />
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                    הפורטל שומר רק טביעה של הטוקן, ולכן אי אפשר להציג אותו שוב. אם הבלוק אבד — יוצרים טוקן חדש ומדביקים את הבלוק החדש.
                </Typography>
            </DialogContent>
            <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
                {canManage && (t.set || link) && <Button color="error" onClick={revoke}>{link ? 'מחיקת החיבור' : 'ביטול הטוקן'}</Button>}
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose}>סגירה</Button>
                {canManage && <Button variant="contained" startIcon={<KeyIcon />} data-testid="fw-token-new" onClick={() => {
                    onClose();
                    onNew(link ? { kind: 'link', id: link.id, label: link.label, vdoms: link.options?.vdoms, hour: link.options?.hour, syntax: link.options?.syntax, events: link.options?.events } : { kind: 'main' });
                }}>{t.set ? 'טוקן והגדרות חדשים' : 'יצירת טוקן'}</Button>}
            </DialogActions>
        </Dialog>
    );
};

const Backups: React.FC<{ device: FwDevice }> = ({ device }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const can = checkPermission(user, 'firewall.backups', 'read');
    const [rows, setRows] = useState<FwConfigRow[] | null>(null);
    const [pick, setPick] = useState<number[]>([]);
    const [diff, setDiff] = useState<{ diff: string; added: number; removed: number; from: string; to: string } | null>(null);
    useEffect(() => { api.fwConfigs(device.id).then(setRows).catch(() => setRows([])); }, [device.id]);
    if (!rows) return <CircularProgress size={20} />;
    if (!rows.length) return <Alert severity="info">עוד לא התקבל גיבוי — הוא נשלח בדיווח היומי ובכל שינוי תצורה.</Alert>;
    const name = (r: FwConfigRow) => `${(device.name).replace(/\s+/g, '_')}_${(r.received_at || '').slice(0, 16).replace(/[:T]/g, '-')}.conf`;
    return (
        <Box data-testid="fw-backups">
            {!can && <Alert severity="info" sx={{ mb: 1 }}>הורדה והשוואה דורשות הרשאת «הורדת גיבויי תצורה» (הגיבוי מכיל סודות).</Alert>}
            {can && <Box sx={{ display: 'flex', gap: 1, mb: 1, alignItems: 'center' }}>
                <Button size="small" variant="outlined" startIcon={<DiffIcon />} disabled={pick.length !== 2} data-testid="fw-diff"
                    onClick={async () => { try { setDiff(await api.fwDiff(pick[0], pick[1])); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); } }}>
                    השוואה בין שני גיבויים
                </Button>
                <Typography variant="caption" color="text.secondary">סמנו שניים</Typography>
            </Box>}
            <Paper variant="outlined" sx={{ borderRadius: 2, maxHeight: 420, overflow: 'auto' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow>{can && <TableCell />}<TableCell>מתי נשמר</TableCell><TableCell>סיבה</TableCell><TableCell>גודל</TableCell><TableCell>נשלח שוב לאחרונה</TableCell>{can && <TableCell />}</TableRow></TableHead>
                    <TableBody>{rows.map(r => (
                        <TableRow key={r.id}>
                            {can && <TableCell padding="checkbox"><Checkbox size="small" checked={pick.includes(r.id)} onChange={e => setPick(e.target.checked ? [...pick.slice(-1), r.id] : pick.filter(x => x !== r.id))} /></TableCell>}
                            <TableCell>{dt(r.received_at)}</TableCell>
                            <TableCell>{r.trigger === 'change' ? <Chip size="small" color="warning" variant="outlined" label="שינוי תצורה" /> : 'דיווח יומי'}</TableCell>
                            <TableCell>{Math.max(1, Math.round(r.size / 1024))} KB</TableCell>
                            <TableCell>{r.last_seen_at && r.last_seen_at !== r.received_at ? ago(r.last_seen_at) : '—'}</TableCell>
                            {can && <TableCell><Tooltip title="הורדה (נרשם ביומן)"><IconButton size="small" aria-label="הורדה" onClick={() => api.fwDownload(r.id, name(r))}><DownloadIcon fontSize="small" /></IconButton></Tooltip></TableCell>}
                        </TableRow>
                    ))}</TableBody>
                </Table>
            </Paper>
            <Typography variant="caption" color="text.secondary">נשמרת גרסה חדשה רק כשהתצורה השתנתה. הגיבויים מוצפנים בפורטל; כל הורדה והשוואה נרשמות ביומן הביקורת.</Typography>
            <Dialog open={!!diff} onClose={() => setDiff(null)} maxWidth="lg" fullWidth>
                <DialogTitle>מה השתנה · +{diff?.added} / −{diff?.removed} שורות</DialogTitle>
                <DialogContent dividers>
                    <Box component="pre" dir="ltr" sx={{ m: 0, fontSize: 12, textAlign: 'left' }}>
                        {(diff?.diff || 'אין הבדלים').split('\n').map((l, i) => (
                            <Box key={i} component="span" sx={{ display: 'block', bgcolor: l.startsWith('+') && !l.startsWith('+++') ? 'rgba(12,163,12,.12)' : l.startsWith('-') && !l.startsWith('---') ? 'rgba(208,59,59,.12)' : undefined }}>{l}</Box>
                        ))}
                    </Box>
                </DialogContent>
                <DialogActions><Button onClick={() => setDiff(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Box>
    );
};

/** Firmware: the known vulnerabilities of this FortiOS version (Fortinet PSIRT) and what to upgrade to. */
export const FirmwareBox: React.FC<{ d: FwDevice }> = ({ d }) => {
    const f = d.firmware;
    const u = d.updates as FwUpdates | undefined;
    if (!f || !d.version) return null;
    const sev = f.exploited ? 'error' : f.critical ? 'error' : f.count ? 'warning' : 'success';
    return (
        <Alert severity={sev} icon={false} sx={{ borderRadius: 2 }} data-testid="fw-firmware">
            <Typography fontWeight={700}>
                FortiOS <span dir="ltr">{d.version}</span>: {f.count ? `${f.count} פגיעויות ידועות${f.exploited ? ` · ${f.exploited} מנוצלות בפועל!` : ''}${f.critical ? ` · ${f.critical} חמורות` : ''}` : 'אין פגיעויות ידועות'}
            </Typography>
            {f.upgrade_to && <Typography variant="body2">מומלץ לעדכן לפחות ל-<b dir="ltr">{f.upgrade_to}</b> (באותו ענף).</Typography>}
            {f.migrate && <Typography variant="body2">חלק מהפגיעויות לא יתוקנו בענף {f.branch} — {f.migrate_to ? <>יש לעבור ל-<b dir="ltr">{f.migrate_to}</b> (אם הדגם תומך)</> : 'יש לעבור לענף חדש יותר'}.</Typography>}
            {f.newer_known && !f.upgrade_to && <Typography variant="body2">גרסה חדשה יותר ידועה בענף: <b dir="ltr">{f.latest_known}</b>.</Typography>}
            {u?.recommended && <Typography variant="body2" data-testid="fw-recommended">{u.update
                ? <>גרסה מומלצת לדגם: <b dir="ltr">{u.recommended.version}</b>{u.recommended.type === 'M' ? ' (Mature)' : ''} — פרטים ומסלול שדרוג בלשונית «עדכוני קושחה».</>
                : <>זו הגרסה המומלצת לדגם כרגע.</>}</Typography>}
            <Typography variant="caption" color="text.secondary">לפי עלוני האבטחה של Fortinet (PSIRT) ורשימת הניצול הפעיל של CISA.</Typography>
        </Alert>
    );
};

const Licenses: React.FC<{ lic: FwDevice['licenses'] }> = ({ lic }) => {
    const [open, setOpen] = useState<string | null>(null);
    const groups = new Map<string, string[]>();
    (lic || []).forEach(l => { const k = l.expires || 'n/a'; groups.set(k, [...(groups.get(k) || []), l.name]); });
    if (!groups.size) return <Typography variant="body2" color="text.secondary">לא התקבלו נתוני רישיונות</Typography>;
    return (
        <Box data-testid="fw-licenses">
            {[...groups.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([date, names]) => {
                const n = days(date === 'n/a' ? null : date);
                return (
                    <Box key={date} sx={{ py: 0.5, borderBottom: 1, borderColor: 'divider' }}>
                        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }} onClick={() => setOpen(open === date ? null : date)}>
                            <Typography variant="body2">{date === 'n/a' ? 'ללא תאריך תפוגה' : `${names.length} שירותי FortiGuard`}</Typography>
                            {date !== 'n/a' && <Chip size="small" label={`${new Date(date).toLocaleDateString('he-IL')}${n !== null ? ` · ${n < 0 ? 'פג' : `עוד ${n} ימים`}` : ''}`}
                                color={n !== null && n < 0 ? 'error' : n !== null && n <= 45 ? 'warning' : 'success'} variant="outlined" sx={{ height: 22 }} />}
                        </Box>
                        {open === date && <Typography variant="caption" color="text.secondary">{names.join(' · ')}</Typography>}
                    </Box>
                );
            })}
        </Box>
    );
};

const LINK_LABEL: Record<string, string> = {
    'upgrade-information': 'הוראות שדרוג', 'special-notices': 'הודעות חשובות', 'known-issues': 'בעיות ידועות',
    'resolved-issues': 'תיקונים', 'changes-in-default-behavior': 'שינויי התנהגות', 'new-features': 'חידושים',
};
const Rel: React.FC<{ r: FwRelease | null; cur?: string | null }> = ({ r, cur }) => (r ? <>
    <b dir="ltr">{r.version}</b>{r.build && <Typography component="span" variant="caption" color="text.secondary"> build {r.build}</Typography>}{' '}
    {r.type && <Chip size="small" variant="outlined" label={r.type === 'M' ? 'Mature' : 'Feature'} color={r.type === 'M' ? 'success' : 'default'} sx={{ height: 20 }} />}
    {cur && r.version === cur && <Chip size="small" label="מותקנת" sx={{ height: 20, ms: 0.5 }} />}
</> : <>—</>);

const Path: React.FC<{ steps: FwPathStep[]; testid?: string }> = ({ steps, testid }) => (
    <Box sx={{ display: 'grid', gap: 1 }} data-testid={testid}>
        {steps.map((s, i) => (
            <Box key={s.version} sx={{ display: 'flex', gap: 1, alignItems: 'baseline', flexWrap: 'wrap' }}>
                <Chip size="small" label={i === 0 ? 'מותקנת' : `שלב ${i}`} color={i === 0 ? 'default' : 'primary'} variant={i === 0 ? 'outlined' : 'filled'} sx={{ height: 22 }} />
                <Rel r={s} />
                {i > 0 && Object.entries(s.links || {}).map(([k, url]) => (
                    <a key={k} href={url} target="_blank" rel="noreferrer" style={{ fontSize: 13 }}>{LINK_LABEL[k] || k}</a>))}
            </Box>))}
    </Box>
);

/** FortiOS releases of the model (Fortinet Upgrade Path Tool) and what FortiGuard offers the device itself. */
const Updates: React.FC<{ d: FwDevice }> = ({ d }) => {
    const u = d.updates as FwUpdates | undefined;
    const [raw, setRaw] = useState(false);
    const [allOld, setAllOld] = useState(false);
    if (!u) return null;
    const off = u.offered?.versions || [];
    const ups = off.filter(o => o.upgrade !== false);         // upgrade / unknown
    const downs = off.filter(o => o.upgrade === false);
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="fw-updates">
            {!u.versions ? <Alert severity="info">{u.error || 'רשימת הגרסאות לדגם עוד לא נקראה — היא מתעדכנת פעם ביום (או «עדכון עכשיו» בהגדרות המודול).'}</Alert>
                : u.update && u.recommended ? (
                    <Alert severity="warning" icon={false} sx={{ borderRadius: 2 }}>
                        <Typography fontWeight={700}>מומלץ לעדכן: <span dir="ltr">{d.version}</span> ← <span dir="ltr">{u.recommended.version}</span>{u.recommended.build ? ` (build ${u.recommended.build})` : ''}</Typography>
                        <Typography variant="body2">{u.reason}</Typography>
                    </Alert>
                ) : <Alert severity="success" sx={{ borderRadius: 2 }}>{u.reason || 'הגרסה המותקנת היא המומלצת'}{u.newest && u.newest.version !== d.version ? ` · קיימת גרסה חדשה יותר (${u.newest.version}${u.newest.type === 'F' ? ', Feature' : ''}) — לא נדרש לעבור אליה.` : ''}</Alert>}
            {!!u.versions && (
                <Table size="small"><TableBody>
                    <Line k={`דגם (${u.model})`} v={u.model_name || d.model} />
                    <Line k="מותקנת" v={<><b dir="ltr">{d.version}</b> build {d.build}{!u.known && <Typography component="span" variant="caption" color="warning.main"> · לא ברשימת הגרסאות הרשמית לדגם</Typography>}</>} />
                    <Line k="מומלצת" v={<Rel r={u.recommended} cur={d.version} />} />
                    <Line k={`העדכנית בענף ${d.firmware?.branch || ''}`} v={<Rel r={u.latest_in_branch} cur={d.version} />} />
                    <Line k="הבשלה (Mature) העדכנית" v={<Rel r={u.latest_mature} cur={d.version} />} />
                    <Line k="החדשה ביותר" v={<Rel r={u.newest} cur={d.version} />} />
                </TableBody></Table>
            )}
            {u.path && u.path.length > 1 && <Box>
                <Typography variant="subtitle2" gutterBottom>מסלול שדרוג מומלץ (Fortinet) אל {u.recommended?.version}</Typography>
                <Path steps={u.path} testid="fw-upgrade-path" />
            </Box>}
            {u.newest_path && u.newest_path.length > 1 && <Box>
                <Typography variant="subtitle2" gutterBottom>מסלול אל הגרסה החדשה ביותר ({u.newest?.version})</Typography>
                <Path steps={u.newest_path} />
            </Box>}
            <Box>
                <Typography variant="subtitle2" gutterBottom>מה FortiGuard מציע לפיירוול עצמו</Typography>
                {u.offered?.at ? (off.length ? (<>
                    <Typography variant="body2" sx={{ mb: 0.75 }}>{ups.length ? `${ups.length} גרסאות זמינות לעדכון:` : 'אין גרסאות חדשות יותר — המכשיר מעודכן לפי FortiGuard.'}</Typography>
                    <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }} data-testid="fw-offered">
                        {ups.map(o => {
                            const rec = o.version === u.recommended?.version;
                            return <Chip key={o.version} size="small" variant={rec ? 'filled' : 'outlined'} color={rec ? 'warning' : o.type === 'M' ? 'success' : 'default'}
                                label={<span dir="ltr">{o.version}{o.build ? ` b${o.build}` : ''}{o.type ? ` ${o.type}` : ''}{rec ? ' ★' : ''}</span>} />;
                        })}
                    </Box>
                    {!!downs.length && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>
                        ועוד {downs.length} גרסאות ישנות יותר (downgrade){' '}
                        <a href="#" onClick={e => { e.preventDefault(); setAllOld(!allOld); }}>{allOld ? 'הסתרה' : 'הצגה'}</a>
                        {allOld && <Box component="span" dir="ltr" sx={{ display: 'block', mt: 0.5 }}>{downs.map(o => `${o.version}${o.type ? ` ${o.type}` : ''}`).join(' · ')}</Box>}
                    </Typography>}
                    {u.recommended && ups.some(o => o.version === u.recommended?.version) && <Typography variant="caption" color="text.secondary" display="block">★ הגרסה המומלצת — FortiGuard מציע אותה למכשיר הזה.</Typography>}
                </>) : <Typography variant="body2" color="text.secondary">הפיירוול דיווח, אבל לא נמצאה רשימת גרסאות בפלט (אין חוזה FortiCare / אין גישה ל-FortiGuard / פורמט אחר) — ראו את הפלט.</Typography>)
                    : <Typography variant="body2" color="text.secondary">עוד לא התקבל. נשלח בדיווח היומי — אחרי הדבקת הבלוק המעודכן («טוקן והגדרות חדשים»).</Typography>}
                {u.offered?.at && <Typography variant="caption" color="text.secondary" display="block">התקבל {ago(u.offered.at)}{u.offered.raw ? <> · <a href="#" onClick={e => { e.preventDefault(); setRaw(!raw); }}>{raw ? 'הסתרת הפלט' : 'הפלט המלא'}</a></> : null}</Typography>}
                {raw && u.offered?.raw && <CodeBox text={u.offered.raw} height={240} />}
            </Box>
            <Typography variant="caption" color="text.secondary">
                מקור: כלי מסלולי השדרוג של Fortinet (docs.fortinet.com/upgrade-tool){u.fetched_at ? `, עודכן ${ago(u.fetched_at)}` : ''}. Mature = גרסה בשלה לסביבת ייצור; Feature = גרסה עם יכולות חדשות.
                הפורטל לא מעדכן את הפיירוול — לפני עדכון: גיבוי, קריאת «הודעות חשובות» ו«בעיות ידועות», ועדכון לפי המסלול שלב אחרי שלב.
            </Typography>
        </Box>
    );
};

export const FwDeviceView: React.FC<{ id: number; onDeleted?: () => void; onRenamed?: () => void }> = ({ id, onDeleted, onRenamed }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<FwDevice | null>(null);
    const [tab, setTab] = useState(0);
    const [why, setWhy] = useState(false);
    const [renaming, setRenaming] = useState(false);
    useEffect(() => { api.fwDevice(id).then(setD).catch(() => undefined); }, [id]);
    if (!d) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const lic = d.licenses || [];
    const checks = d.checks_list || [];
    const vdomCol = d.vdoms?.mode === 'multi' || (d.vpn || []).some(v => v.vdom) || (d.interfaces || []).some(i => i.vdom);
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid="fw-device">
            {renaming && <RenameDialog device={d} onClose={() => setRenaming(false)} onSaved={nd => { setD(x => (x ? { ...x, alias: nd.alias, name: nd.name } : x)); onRenamed?.(); }} />}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                <FwIcon color="primary" />
                <Typography variant="h6" fontWeight={700} data-testid="fw-device-name">{d.name}</Typography>
                {checkPermission(user, 'firewall.settings', 'write') && <Tooltip title="שינוי שם הפיירוול (רק בפורטל)">
                    <IconButton size="small" aria-label="שינוי שם" onClick={() => setRenaming(true)} data-testid="fw-rename"><EditIcon fontSize="small" /></IconButton>
                </Tooltip>}
                {d.alias && d.hostname && <Typography variant="caption" color="text.secondary">מדווח כ-<bdi dir="ltr">{d.hostname}</bdi></Typography>}
                <Chip size="small" label={d.online ? 'מדווח' : 'לא דיווח יותר מיממה — למה?'} color={d.online ? 'success' : 'warning'}
                    icon={d.online ? undefined : <WhyIcon />} onClick={d.online ? undefined : () => setWhy(true)} />
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{d.model} · <span dir="ltr">{d.serial}</span></Typography>
                {checkPermission(user, 'firewall.settings', 'write') && <Tooltip title="הסרה מהפורטל (כולל הגיבויים). ב-FortiGate לא משתנה דבר">
                    <IconButton aria-label="הסרה" onClick={async () => { if (window.confirm('להסיר את הפיירוול מהפורטל? הגיבויים שלו יימחקו.')) { try { await api.fwDeleteDevice(d.id); onDeleted?.(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); } } }}><DeleteIcon /></IconButton>
                </Tooltip>}
            </Box>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" sx={{ borderBottom: 1, borderColor: 'divider', mb: 1.5 }}>
                <Tab label="סקירה" /><Tab label={`בדיקות אבטחה (${checks.length})`} /><Tab label="VPN וממשקים" /><Tab label="גיבויי תצורה" /><Tab label="נתונים גולמיים" />
                <Tab label={`פגיעויות קושחה (${d.firmware?.count ?? 0})`} data-testid="fw-tab-vulns" />
                <Tab label={(d.updates as FwUpdates | undefined)?.update ? 'עדכוני קושחה ●' : 'עדכוני קושחה'} data-testid="fw-tab-updates" />
            </Tabs>
            {tab === 0 && <Box sx={{ mb: 2 }}><FirmwareBox d={d} /></Box>}
            {tab === 0 && (
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                    <Table size="small"><TableBody>
                        <Line k="דגם" v={d.model} />
                        <Line k="קושחה (FortiOS)" v={<><b dir="ltr">v{d.version}</b> build {d.build} {d.release && <Chip size="small" variant="outlined" label={d.release} sx={{ height: 20 }} />}</>} />
                        <Line k="מספר סידורי" v={<span dir="ltr">{d.serial}</span>} />
                        <Line k="HA" v={d.ha?.mode ? `${d.ha.mode}${d.ha.members?.length ? ` · ${d.ha.members.map(m => `${m.role === 'primary' ? 'ראשי' : 'משני'}: ${m.serial}`).join(', ')}` : ''}` : (d.info?.ha_mode || '—')} />
                        <Line k="זמן פעולה" v={d.perf?.uptime ? <span dir="ltr">{d.perf.uptime}</span> : null} />
                        <Line k="אתחול אחרון" v={d.info?.last_reboot} />
                        <Line k="מצב" v={d.info?.op_mode} />
                        <Line k="חתימות AV / IPS" v={<span dir="ltr">{[d.info?.av_db, d.info?.ips_db].filter(Boolean).join(' · ')}</span>} />
                        <Line k="דיווח אחרון" v={`${ago(d.last_status_at)} · מ-${d.last_ip || '—'}`} />
                        <Line k="גיבוי אחרון" v={d.last_config_at ? ago(d.last_config_at) : '—'} />
                    </TableBody></Table>
                    <Box sx={{ display: 'grid', gap: 2, alignContent: 'start' }}>
                        <Box>
                            <Typography variant="subtitle2" gutterBottom>עומס</Typography>
                            {([['מעבד', d.perf?.cpu], ['זיכרון', d.perf?.mem_pct]] as [string, number | undefined][]).map(([k, v]) => (
                                <Box key={k} sx={{ mb: 1 }}><Box sx={{ display: 'flex', justifyContent: 'space-between' }}><Typography variant="caption">{k}</Typography><Typography variant="caption">{v ?? '—'}%</Typography></Box>
                                    <LinearProgress variant="determinate" value={v || 0} color={(v || 0) >= 85 ? 'error' : (v || 0) >= 70 ? 'warning' : 'primary'} sx={{ height: 6, borderRadius: 3 }} /></Box>
                            ))}
                            <Typography variant="caption" color="text.secondary">{d.perf?.sessions ?? '—'} סשנים · {d.perf?.net_in_kbps ?? '—'} / {d.perf?.net_out_kbps ?? '—'} kbps</Typography>
                        </Box>
                        <Box>
                            <Typography variant="subtitle2" gutterBottom>רישיונות FortiGuard</Typography>
                            <Licenses lic={lic} />
                        </Box>
                    </Box>
                </Box>
            )}
            {tab === 1 && (checks.length ? (
                <Table size="small" data-testid="fw-checks"><TableHead><TableRow><TableCell>חומרה</TableCell><TableCell>ממצא</TableCell><TableCell>פרטים</TableCell></TableRow></TableHead>
                    <TableBody>{[...checks].sort((a, b) => ['high', 'medium', 'low', 'info'].indexOf(a.severity) - ['high', 'medium', 'low', 'info'].indexOf(b.severity)).map(c => (
                        <TableRow key={c.key}><TableCell><Chip size="small" label={SEV[c.severity]?.label} color={SEV[c.severity]?.color} variant={c.severity === 'high' ? 'filled' : 'outlined'} /></TableCell>
                            <TableCell>{c.title}</TableCell><TableCell dir="auto" sx={{ color: 'text.secondary' }}>{c.detail}</TableCell></TableRow>))}
                    </TableBody></Table>
            ) : <Alert severity={d.last_config_at ? 'success' : 'info'}>{d.last_config_at ? 'לא נמצאו בעיות בתצורה' : 'הבדיקות נעשות על הגיבוי — עוד לא התקבל'}</Alert>)}
            {tab === 2 && (
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                    <Box><Typography variant="subtitle2" gutterBottom>מנהרות IPsec ({d.vpn?.length || 0})</Typography>
                        <Table size="small"><TableHead><TableRow><TableCell>שם</TableCell>{vdomCol && <TableCell>VDOM</TableCell>}<TableCell>צד שני</TableCell><TableCell>מצב</TableCell></TableRow></TableHead>
                            <TableBody>{(d.vpn || []).map(v => <TableRow key={`${v.vdom || ''}/${v.name}`}><TableCell>{v.name}</TableCell>{vdomCol && <TableCell>{v.vdom || '—'}</TableCell>}<TableCell dir="ltr">{v.remote}</TableCell>
                                <TableCell><Chip size="small" label={v.status === 'up' ? 'פעילה' : v.status === 'partial' ? `חלקית ${v.up}/${v.selectors}` : 'למטה'} color={v.status === 'up' ? 'success' : 'error'} variant="outlined" /></TableCell></TableRow>)}</TableBody></Table></Box>
                    <Box><Typography variant="subtitle2" gutterBottom>ממשקים</Typography>
                        <Table size="small"><TableHead><TableRow><TableCell>ממשק</TableCell>{vdomCol && <TableCell>VDOM</TableCell>}<TableCell>כתובת</TableCell><TableCell>מצב</TableCell><TableCell>מהירות</TableCell></TableRow></TableHead>
                            <TableBody>{(d.interfaces || []).map(i => <TableRow key={i.name}><TableCell>{i.name}</TableCell>{vdomCol && <TableCell>{i.vdom || '—'}</TableCell>}<TableCell dir="ltr">{i.ip || '—'}{i.mode === 'dhcp' ? ' (DHCP)' : ''}</TableCell>
                                <TableCell>{i.status === 'up' ? <Chip size="small" color="success" variant="outlined" label="up" /> : <Chip size="small" label={i.status || '—'} />}</TableCell><TableCell dir="ltr">{i.speed}</TableCell></TableRow>)}</TableBody></Table></Box>
                </Box>
            )}
            {tab === 3 && <Backups device={d} />}
            {tab === 4 && (d.raw_status ? <CodeBox text={d.raw_status} height={480} /> : <Alert severity="info">אין</Alert>)}
            {tab === 5 && (d.firmware?.vulns?.length ? (
                <Table size="small" data-testid="fw-vulns"><TableHead><TableRow><TableCell>עלון</TableCell><TableCell>CVSS</TableCell><TableCell>תיקון</TableCell><TableCell>פורסם</TableCell></TableRow></TableHead>
                    <TableBody>{d.firmware.vulns.map(v => (
                        <TableRow key={v.id}>
                            <TableCell><a href={v.url || '#'} target="_blank" rel="noreferrer" dir="ltr">{v.id}</a> {v.exploited && <Chip size="small" color="error" label="מנוצל בפועל" sx={{ height: 20 }} />}
                                <Typography variant="caption" display="block" dir="ltr" sx={{ textAlign: 'start' }}>{v.title}{v.cves.length ? ` · ${v.cves.join(', ')}` : ''}</Typography></TableCell>
                            <TableCell><Chip size="small" label={v.cvss ?? '—'} color={(v.cvss || 0) >= 9 ? 'error' : (v.cvss || 0) >= 7 ? 'warning' : 'default'} variant="outlined" /></TableCell>
                            <TableCell dir="ltr">{v.fix && v.fix !== 'migrate' ? `${v.fix}+` : 'ענף חדש'}</TableCell>
                            <TableCell>{v.published ? new Date(v.published).toLocaleDateString('he-IL') : '—'}</TableCell>
                        </TableRow>))}</TableBody></Table>
            ) : <Alert severity="success">אין פגיעויות ידועות לגרסה הזו (לפי העלונים שנאספו).</Alert>)}
            {tab === 6 && <Updates d={d} />}
            <DiagnosisDialog device={why ? d : null} onClose={() => setWhy(false)} />
        </Paper>
    );
};

export const FwCompanyView: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { user } = useAuth();
    const canManage = checkAnyPermission(user, ['firewall.settings', 'portfolio.firewall'], 'write');
    const [c, setC] = useState<FwCompany | null>(null);
    const [sel, setSel] = useState<number | null>(null);
    const [setup, setSetup] = useState<SetupTarget | null>(null);
    const [token, setToken] = useState<TokenTarget | null>(null);
    const [why, setWhy] = useState<FwDevice | null>(null);
    const [log, setLog] = useState<FwPush[] | null>(null);
    const [error, setError] = useState('');
    const load = useCallback(() => api.fwCompany(companyId).then(x => { setC(x); setSel(s => s ?? x.devices[0]?.id ?? null); }).catch(e => setError(apiErrorText(e, 'שגיאה'))), [companyId]);
    useEffect(() => { load(); }, [load]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!c) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const src = c.source;
    const linkOf = (d: FwDevice) => c.links.find(l => l.device_id === d.id) || null;
    const mainDevices = c.devices.filter(d => !linkOf(d));
    const pendingLinks = c.links.filter(l => !l.device_id || !c.devices.some(d => d.id === l.device_id));
    const anyConn = src.token_set || c.links.length > 0;
    const names = (ds: FwDevice[]) => ds.map(d => d.name);
    // what a new token replaces (SetupDialog warns and asks to confirm)
    const replacing: Replacing = !setup || setup.kind === 'new' ? null
        : setup.kind === 'main' ? (src.token_set ? { hint: src.token_hint, devices: names(mainDevices) } : null)
            : (() => { const l = c.links.find(x => x.id === setup.id); return l?.token_set ? { hint: l.token_hint, devices: names(c.devices.filter(d => d.id === l.device_id)) } : null; })();
    const tokenBtn = (t: TokenTarget, testid = 'fw-token-btn') => (
        <Button size="small" variant="outlined" startIcon={<KeyIcon />} data-testid={testid} sx={{ py: 0, minHeight: 24 }}
            onClick={e => { e.stopPropagation(); setToken(t); }}>טוקן</Button>
    );
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="fw-company">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
                <FwIcon color="primary" sx={{ fontSize: 34 }} />
                <Box sx={{ flex: 1, minWidth: 240 }}>
                    <Typography fontWeight={700}>{c.devices.length ? `${c.devices.length} FortiGate מדווחים בדחיפה` : anyConn ? 'ממתינים לדיווח הראשון' : 'עוד לא חובר FortiGate'}</Typography>
                    <Typography variant="caption" color="text.secondary">
                        {anyConn ? 'הטוקן של כל פיירוול — בכפתור «טוקן» בכרטיס שלו. «לא מדווח» — לחיצה מסבירה למה.'
                            : 'יוצרים טוקן והגדרות, מדביקים ב-CLI של ה-FortiGate — והוא מתחיל לדווח לבד (HTTPS יוצא בלבד).'}
                    </Typography>
                </Box>
                <Button startIcon={<RefreshIcon />} onClick={load}>רענון</Button>
                <Button onClick={() => api.fwPushes(companyId).then(setLog)} data-testid="fw-pushes-btn">מה הגיע</Button>
                {canManage && !anyConn && !c.devices.length && <Button variant="contained" startIcon={<KeyIcon />} onClick={() => setSetup({ kind: 'main' })} data-testid="fw-setup">חיבור FortiGate</Button>}
                {canManage && (anyConn || c.devices.length > 0) && <Tooltip title="פיירוול נוסף של החברה — עם טוקן משלו, בלי לנתק את הקיימים">
                    <Button variant="outlined" startIcon={<AddIcon />} onClick={() => setSetup({ kind: 'new' })} data-testid="fw-add-link">הוספת FortiGate</Button></Tooltip>}
            </Paper>
            {(c.devices.length > 0 || pendingLinks.length > 0 || (src.token_set && !mainDevices.length)) && (
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                    {c.devices.map(d => {
                        const l = linkOf(d);
                        const tokenOk = l ? l.token_set : src.token_set;
                        return (
                            <Paper key={d.id} variant="outlined" onClick={() => setSel(d.id)} data-testid="fw-device-card"
                                sx={{ p: 1.5, borderRadius: 3, cursor: 'pointer', minWidth: 240, borderColor: sel === d.id ? 'primary.main' : undefined, borderWidth: sel === d.id ? 2 : 1 }}>
                                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                                    <Box sx={{ flex: 1 }}>
                                        <Typography fontWeight={700}>{d.name}</Typography>
                                        <Typography variant="body2" color="text.secondary">{d.model} · <b dir="ltr">v{d.version}</b></Typography>
                                    </Box>
                                    {tokenBtn({ device: d, link: l })}
                                </Box>
                                <Typography variant="caption" color="text.secondary" display="block">
                                    {l ? `«${l.label || 'FortiGate נוסף'}»` : 'החיבור הראשי'} · {tokenOk ? <>טוקן <bdi dir="ltr">{(l ? l.token_hint : src.token_hint) || ''}…</bdi></> : <Box component="span" sx={{ color: 'error.main' }}>בלי טוקן</Box>}
                                </Typography>
                                <Box sx={{ display: 'flex', gap: 0.5, mt: 0.5, flexWrap: 'wrap' }}>
                                    {d.online ? <Chip size="small" label="מדווח" color="success" sx={{ height: 20 }} />
                                        : <Tooltip title="למה? — לחיצה מציגה את הסיבה"><Chip size="small" label="לא מדווח" color="warning" icon={<WhyIcon />} sx={{ height: 20 }} data-testid="fw-why"
                                            onClick={e => { e.stopPropagation(); setWhy(d); }} /></Tooltip>}
                                    {d.vdoms?.mode === 'multi' && <Chip size="small" variant="outlined" label={`${d.vdoms.names?.length || ''} VDOM`} sx={{ height: 20 }} />}
                                    {d.vpn_down > 0 && <Chip size="small" color="error" label={`${d.vpn_down} VPN למטה`} sx={{ height: 20 }} />}
                                    {d.checks_high > 0 && <Chip size="small" color="error" variant="outlined" label={`${d.checks_high} בעיות אבטחה`} sx={{ height: 20 }} />}
                                    {d.license_next && (days(d.license_next) ?? 999) <= 45 && <Chip size="small" color="warning" label="רישיון מסתיים" sx={{ height: 20 }} />}
                                </Box>
                            </Paper>
                        );
                    })}
                    {src.token_set && !mainDevices.length && (
                        <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3, minWidth: 240, borderStyle: 'dashed' }} data-testid="fw-pending-card">
                            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                                <Typography fontWeight={700} sx={{ flex: 1 }}>החיבור הראשי</Typography>{tokenBtn({ device: null, link: null }, 'fw-token-btn-pending')}
                            </Box>
                            <Typography variant="body2" color="text.secondary">ממתין לדיווח ראשון · טוקן <bdi dir="ltr">{src.token_hint}…</bdi></Typography>
                        </Paper>
                    )}
                    {pendingLinks.map(l => (
                        <Paper key={`l${l.id}`} variant="outlined" sx={{ p: 1.5, borderRadius: 3, minWidth: 240, borderStyle: 'dashed' }} data-testid="fw-pending-card">
                            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                                <Typography fontWeight={700} sx={{ flex: 1 }}>{l.label || 'FortiGate נוסף'}</Typography>{tokenBtn({ device: null, link: l }, 'fw-token-btn-pending')}
                            </Box>
                            <Typography variant="body2" color="text.secondary">ממתין לדיווח ראשון{l.token_set ? <> · טוקן <bdi dir="ltr">{l.token_hint}…</bdi></> : ' · בלי טוקן'}</Typography>
                        </Paper>
                    ))}
                </Box>
            )}
            {sel && <FwDeviceView key={sel} id={sel} onDeleted={() => { setSel(null); load(); }} onRenamed={load} />}
            {!c.devices.length && anyConn && <Alert severity="info">הטוקן נוצר — ממתינים לדיווח הראשון. הריצו ב-FortiGate את פקודת הבדיקה מחלון ההגדרות, ובדקו ב«מה הגיע».</Alert>}
            {c.events.length > 0 && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>אירועים</Typography>
                    {c.events.slice(0, 20).map(e => (
                        <Box key={e.id} sx={{ display: 'flex', gap: 1, py: 0.4 }}><Typography variant="body2" sx={{ minWidth: 140 }} color="text.secondary">{dt(e.received_at)}</Typography><Typography variant="body2">{e.title}</Typography></Box>
                    ))}
                </Paper>
            )}
            <SetupDialog cid={companyId} company={c.company} target={setup} replacing={replacing} onClose={() => setSetup(null)} onDone={load} mainOptions={src.options || {}}
                suggestVdoms={[...new Set(c.devices.flatMap(d => d.vdoms?.names || []))]} />
            <TokenDialog c={c} target={token} canManage={canManage} onClose={() => setToken(null)} onNew={setSetup} onChanged={load} />
            <DiagnosisDialog device={why} onClose={() => setWhy(null)} onToken={() => { const d = why; setWhy(null); if (d) setToken({ device: d, link: linkOf(d) }); }} />
            <Dialog open={!!log} onClose={() => setLog(null)} maxWidth="lg" fullWidth>
                <DialogTitle>מה הגיע מה-FortiGate (100 האחרונים)</DialogTitle>
                <DialogContent dividers data-testid="fw-pushes">
                    {log && !log.length && <Alert severity="info">עוד לא הגיע דבר. בדקו שה-FortiGate יכול לפנות ל-{c.base_url} (HTTPS יוצא), ושכתובת ה-IP של הלקוח בקבוצה <b dir="ltr">Clients IP Address for portal</b> בחומת האש של האחסון.</Alert>}
                    {log?.map(p => (
                        <Box key={p.id} sx={{ mb: 1.5 }}>
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Chip size="small" label={p.ok ? 'תקין' : 'בעיה'} color={p.ok ? 'success' : 'error'} variant="outlined" />
                                <Chip size="small" label={p.kind} /><Typography variant="body2">{dt(p.received_at)} · {Math.round(p.size / 1024)} KB · מ-{p.ip}</Typography>
                                <Typography variant="body2" fontWeight={600}>{p.result}</Typography>
                            </Box>
                            {p.preview && <Box component="pre" dir="ltr" sx={{ m: 0, mt: 0.5, p: 1, bgcolor: 'action.hover', borderRadius: 1, fontSize: 11, maxHeight: 160, overflow: 'auto', textAlign: 'left' }}>{p.preview}</Box>}
                        </Box>
                    ))}
                </DialogContent>
                <DialogActions><Button onClick={() => setLog(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Box>
    );
};
