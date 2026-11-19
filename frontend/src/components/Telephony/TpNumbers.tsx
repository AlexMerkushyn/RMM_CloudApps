/**
 * «טלפוניה» → «מספרים ומכשירים» (owner 2026-11-19): one page instead of «שיוך מספרים», «שלוחות», «טלפונים» and «אפליקציה».
 * Every internal number is one row — the portal user it belongs to, what is connected now, its desk phones — and its actions are on the row:
 * QR / link for Linphone, a new SIP password, a desk phone for the number. A click opens the details (each device, the desk phones with
 * edit / delete, where the number registered from in 90 days). Above the table: «המספר שלי», new phones that asked for a settings file,
 * and a warning when the phone list of the portal and of the PBX differ; below it: portal users without a number of the PBX.
 * Same APIs and permissions as the four tabs had (routers/telephony.py, telephony_lines.py, telephony_admin.py).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, Paper,
    Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, Computer as DesktopIcon, Delete as DeleteIcon, DeviceUnknown as OtherIcon, Edit as EditIcon, Headset as SoftIcon,
    KeyboardArrowDown as OpenIcon, KeyboardArrowUp as CloseIcon, LockReset as RotateIcon, Phone as DeskIcon, PhoneAndroid as MobileIcon, Refresh as RefreshIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { TpDrift, TpLine, TpLineDevice, TpPhone, TpProvision, TpPutResult, TpUnknown, TpUser, TpWhere } from '../../types/telephony';
import { TpQrButton, TpQrPanel } from './TpQr';

const ALE_PREFIX = '3c28a6';
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');
const normMac = (v: string) => v.replace(/[^0-9a-fA-F]/g, '').toLowerCase();
const pretty = (m: string) => (m.length === 12 ? m.match(/../g)!.join(':') : m);
const userLabel = (u: { username: string; full_name: string | null }) => (u.full_name ? `${u.full_name} (${u.username})` : u.username);

const ICON: Record<TpLineDevice['kind'], React.ReactNode> = {
    desk: <DeskIcon fontSize="small" />, mobile: <MobileIcon fontSize="small" />, desktop: <DesktopIcon fontSize="small" />, softphone: <SoftIcon fontSize="small" />,
    other: <OtherIcon fontSize="small" />,
};
const WHERE_COLOR: Record<TpWhere['kind'], 'success' | 'info' | 'warning' | 'default'> = { ours: 'success', internal: 'info', internet: 'warning', unknown: 'default' };
const Where: React.FC<{ w: TpWhere }> = ({ w }) => <Chip size="small" variant="outlined" color={WHERE_COLOR[w.kind]} label={w.label || '—'} />;

const Field: React.FC<{ label: string; value?: React.ReactNode; ltr?: boolean }> = ({ label, value, ltr }) => (value ? (
    <Box sx={{ display: 'flex', gap: 1, minWidth: 0 }}>
        <Typography variant="body2" color="text.secondary" sx={{ minWidth: 110 }}>{label}</Typography>
        <Typography variant="body2" sx={{ wordBreak: 'break-all', direction: ltr ? 'ltr' : undefined, textAlign: 'start' }}>{value}</Typography>
    </Box>) : null);

const Device: React.FC<{ d: TpLineDevice }> = ({ d }) => {
    const title = [d.brand && d.brand !== d.app ? d.brand : '', d.model, d.app].filter(Boolean).join(' ') || d.agent || 'מכשיר';
    return (
        <Paper variant="outlined" sx={{ p: 1.5, display: 'grid', gap: 0.5 }} data-testid="tp-line-device">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                {ICON[d.kind]}
                <Typography fontWeight={600}>{d.device_name || title}</Typography>
                <Chip size="small" label={d.kind_label} />
                <Where w={d.where} />
            </Box>
            <Box sx={{ display: 'grid', gap: 0.25, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                <Field label="כתובת IP" value={d.port ? `${d.ip}:${d.port}` : d.ip} ltr />
                <Field label="נרשם ב-" value={d.registered_at ? when(d.registered_at) : ''} />
                <Field label="זמן תגובה" value={d.rtt_ms != null ? `${d.rtt_ms} מ״ש${d.qualify ? ` (${d.qualify})` : ''}` : ''} />
                <Field label="שם המכשיר" value={d.device_name} ltr />
                <Field label="דגם / תוכנה" value={title} ltr />
                <Field label="גרסה" value={d.version} ltr />
                <Field label="מערכת הפעלה" value={d.os} ltr />
                <Field label="MAC" value={d.mac_text || d.phone?.mac_text} ltr />
                <Field label="ברשימת הטלפונים" value={d.phone ? [d.phone.model, d.phone.note].filter(Boolean).join(' · ') || 'כן' : ''} />
                <Field label="משך הרישום" value={d.expires_in != null ? `עוד ${Math.round(d.expires_in / 60)} דקות` : ''} />
                <Field label="איסוף הגדרות" value={d.phone?.last_fetch ? when(d.phone.last_fetch) : ''} />
            </Box>
            <Typography variant="caption" color="text.secondary" sx={{ direction: 'ltr', textAlign: 'start', wordBreak: 'break-all' }}>User-Agent: {d.agent || '—'}</Typography>
        </Paper>
    );
};

interface Form { mac: string; ext: string; model: string; note: string; edit: boolean; assign: boolean }
const EMPTY: Form = { mac: '', ext: '', model: '', note: '', edit: false, assign: false };

interface Perms { phonesRead: boolean; phonesWrite: boolean; assign: boolean; settingsRead: boolean; settingsWrite: boolean; app: boolean; view?: boolean }

/** A row's data: the PBX line (with the devices when «טלפונים» may be read) or only the number and its name. */
interface Row extends TpLine { known: boolean }

export const TpNumbers: React.FC<{ perms: Perms }> = ({ perms }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<Row[] | null>(null);
    const [phones, setPhones] = useState<TpPhone[]>([]);
    const [unknown, setUnknown] = useState<TpUnknown[]>([]);
    const [exts, setExts] = useState<{ ext: string; name: string }[]>([]);
    const [drift, setDrift] = useState<TpDrift | null>(null);
    const [users, setUsers] = useState<TpUser[]>([]);
    const [prov, setProv] = useState<TpProvision | null>(null);
    const [meta, setMeta] = useState<{ stale: boolean; checked_at: string | null; error: string } >({ stale: false, checked_at: null, error: '' });
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [open, setOpen] = useState<Set<string>>(new Set());
    const [q, setQ] = useState('');
    const [form, setForm] = useState<Form | null>(null);
    const [qrExt, setQrExt] = useState('');

    const load = useCallback(async () => {
        setBusy(true);
        const errs: string[] = [];
        const note = (e: unknown, fallback: string) => { const t = apiErrorText(e, fallback); if (!errs.includes(t)) errs.push(t); };
        // every part on its own: the PBX not answering must not hide the portal users or the phone list of the portal
        let lines: Row[] | null = null;
        if (perms.phonesRead) {
            try {
                const l = await api.tpLines();
                lines = l.lines.map(x => ({ ...x, known: true }));
                setMeta({ stale: l.stale, checked_at: l.checked_at, error: l.stale ? (l.error || '') : '' });
            } catch { lines = null; }                                 // demo mode / the PBX not set up: the numbers below, without devices
            try {
                const p = await api.tpPhones();
                setPhones(p.phones); setUnknown(p.unknown); setExts(p.extensions); setDrift(p.drift);
                if (p.pbx_error && !errs.includes(p.pbx_error)) errs.push(p.pbx_error);
            } catch (e) { note(e, 'לא ניתן לטעון את רשימת הטלפונים'); }
        }
        if (!lines && (perms.phonesRead || perms.settingsRead || perms.view)) {
            try {
                const e = await api.tpExtensions();
                lines = e.map(x => ({ ext: x.ext, name: x.name, user: x.user, registered: 0, devices: [], phones: [], last_registered_at: null, unregistered_since: null,
                                      history: [], known: false }));
                if (!perms.phonesRead) setExts(e.map(x => ({ ext: x.ext, name: x.name })));
            } catch (e) { note(e, 'לא ניתן לקרוא את המספרים מהמרכזייה'); }
        }
        setRows(lines);
        if (!perms.phonesRead && perms.assign) {
            try {
                const u = await api.tpUnknown();
                setUnknown(u.unknown); setExts(u.extensions);
                if (u.pbx_error && !errs.includes(u.pbx_error)) errs.push(u.pbx_error);
            } catch (e) { note(e, 'לא ניתן לטעון את הטלפונים החדשים'); }
        }
        if (perms.settingsRead) {
            try { setUsers(await api.tpUsers()); } catch (e) { note(e, 'לא ניתן לטעון משתמשים'); }
        }
        if (perms.app) {
            try {
                const d = await api.tpProvision();
                setProv(d);
                setQrExt(x => x || d.own?.extension || '');
                if (d.pbx_error && !errs.includes(d.pbx_error)) errs.push(d.pbx_error);
            } catch (e) { note(e, 'לא ניתן לטעון את נתוני האפליקציה'); }
        }
        setError(errs.join(' · '));
        setBusy(false);
    }, [perms.phonesRead, perms.settingsRead, perms.assign, perms.app, perms.view]);
    useEffect(() => { void load(); }, [load]);
    useEffect(() => { if (meta.stale && meta.error) enqueueSnackbar(`המרכזייה לא ענתה — מוצג המצב האחרון שנשמר (${meta.error})`, { variant: 'warning' }); }, [meta, enqueueSnackbar]);

    // ---------------------------------------------------------------- desk phones (the MAC list)
    const run = async (fn: () => Promise<TpPutResult>, text: string) => {
        setBusy(true);
        try {
            const r = await fn();
            const skipped = r.skipped?.length ? ` · ${r.skipped.length} דולגו` : '';
            enqueueSnackbar(`${text} — ${r.files ?? '?'} קבצי הגדרות${skipped}`, { variant: r.skipped?.length ? 'warning' : 'success' });
            await load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); setBusy(false); }
    };
    const submit = async () => {
        if (!form) return;
        const mac = normMac(form.mac);
        const body = { mac, ext: form.ext, model: form.model || undefined, note: form.note || undefined };
        let confirmNonAle = false;
        if (!form.edit && !mac.startsWith(ALE_PREFIX)) {
            if (!window.confirm('כתובת ה-MAC אינה של ALE (3C:28:A6) — זה לא טלפון M7 מוכר. להוסיף בכל זאת?')) return;
            confirmNonAle = true;
        }
        const f = form;
        setForm(null);
        await run(async () => {
            if (f.edit) return api.tpEditPhone(mac, { ext: f.ext, model: f.model || undefined, note: f.note || undefined });
            return f.assign ? api.tpAssignPhone({ ...body, confirm_non_ale: confirmNonAle }) : api.tpAddPhone({ ...body, confirm_non_ale: confirmNonAle });
        }, f.edit ? 'נשמר' : 'הטלפון נוסף');
    };
    const remove = async (p: { mac: string; mac_text: string }, ext: string) => {
        if (!window.confirm(`למחוק את הטלפון ${p.mac_text} (מספר ${ext}) מהרשימה?\nקובץ ההגדרות שלו יימחק במרכזייה; הטלפון ימשיך לעבוד עם ההגדרות האחרונות עד איתחול או איפוס.`)) return;
        await run(() => api.tpDeletePhone(p.mac), 'הטלפון נמחק');
    };
    const importFromPbx = async () => {
        setBusy(true);
        try { const r = await api.tpImportPhones(); enqueueSnackbar(`יובאו ${r.added} טלפונים מהמרכזייה`, { variant: 'success' }); await load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הייבוא נכשל'), { variant: 'error' }); setBusy(false); }
    };
    const sendToPbx = async () => {
        const removing = drift?.only_pbx.length || 0;
        if (!window.confirm('לשלוח למרכזייה את הרשימה של הפורטל? הרשימה במרכזייה תוחלף.')) return;
        await run(() => api.tpSyncPhones('to_pbx', { confirm_removals: removing > 3 && window.confirm(`${removing} טלפונים שקיימים רק במרכזייה יימחקו משם. לאשר?`) }), 'הרשימה נשלחה למרכזייה');
    };
    const takeFromPbx = async () => {
        if (!window.confirm('להחליף את הרשימה בפורטל ברשימה של המרכזייה? מה שקיים רק בפורטל יימחק.')) return;
        await run(() => api.tpSyncPhones('from_pbx', { confirm: true }), 'הרשימה נטענה מהמרכזייה');
    };

    // ---------------------------------------------------------------- the portal user of a number
    const setExt = async (u: TpUser, value: string | null) => {
        const ext = (value || '').trim() || null;
        if (ext === u.pbx_extension) return;
        setBusy(true);
        try { await api.tpSetExtension(u.id, ext); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        await load();
    };
    /** A number gets another portal user (or none): the previous one is released first — a number belongs to one user. */
    const setOwner = async (ext: string, next: TpUser | null) => {
        const prev = users.find(u => u.pbx_extension === ext) || null;
        if ((prev?.id || null) === (next?.id || null)) return;
        setBusy(true);
        try {
            if (prev) await api.tpSetExtension(prev.id, null);
            if (next) await api.tpSetExtension(next.id, ext);
            enqueueSnackbar(next ? `המספר ${ext} שויך ל${next.full_name || next.username}` : `השיוך של ${ext} נמחק`, { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        await load();
    };

    // ---------------------------------------------------------------- a new SIP password
    const rotate = async (ext: string) => {
        if (!window.confirm(`להחליף את סיסמת SIP של מספר ${ext}? הסיסמה הישנה מפסיקה לעבוד מיד. במספר עם טלפון שולחני המרכזייה מגינה על כתובת המשרד מחסימה (עד 30 דקות) ושולחת לטלפון פקודת עדכון (דורש helper גרסה 3; אחרת ההחלפה תידחה); נייד (Linphone) צריך QR חדש.`)) return;
        setBusy(true);
        try {
            const r = await api.tpRotateSecret(ext);
            enqueueSnackbar(r.protected_s
                ? `הסיסמה של ${ext} הוחלפה. כתובת המשרד מוגנת מחסימה עד ${Math.round(r.protected_s / 60)} דקות. ` + (r.resync_sent ? 'הטלפון קיבל פקודת עדכון.' : 'הטלפון לא קיבל פקודת עדכון — יש ללחוץ בו «Auto Provision Now».')
                : `הסיסמה של ${ext} הוחלפה`, { variant: r.protected_s && !r.resync_sent ? 'warning' : 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההחלפה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };

    // ---------------------------------------------------------------- what is shown
    const phonesBy = useMemo(() => {
        const m = new Map<string, TpPhone[]>();
        for (const p of phones) m.set(p.ext, [...(m.get(p.ext) || []), p]);
        return m;
    }, [phones]);
    const lineExts = new Set((rows || []).map(r => r.ext));
    const strayPhones = rows ? phones.filter(p => !lineExts.has(p.ext)) : phones;          // a phone of a number the PBX no longer has (all of them without the PBX list)
    const needle = q.trim().toLowerCase();
    const shown = (rows || []).filter(l => !needle || [l.ext, l.name, l.user?.full_name, l.user?.username, ...l.devices.flatMap(d => [d.ip, d.device_name, d.agent, d.mac]),
        ...(phonesBy.get(l.ext) || []).flatMap(p => [p.mac, p.mac_text, p.note, p.model])].some(v => (v || '').toLowerCase().includes(needle)));
    const usersWithout = rows ? users.filter(u => !u.pbx_extension || !lineExts.has(u.pbx_extension)) : users;
    const toggle = (ext: string) => setOpen(prev => { const n = new Set(prev); if (n.has(ext)) n.delete(ext); else n.add(ext); return n; });
    const canQr = (ext: string) => !!prov && (prov.can_any || prov.own?.extension === ext);
    const drifted = !!drift && (drift.only_portal.length > 0 || drift.only_pbx.length > 0 || drift.different.length > 0);
    const extName = (ext: string) => exts.find(e => e.ext === ext)?.name;
    const devicesCol = perms.phonesRead;

    const deskPhone = (p: TpPhone | { mac: string; mac_text: string; model: string | null; note: string | null; last_fetch: string | null }, ext: string) => {
        const full = phones.find(x => x.mac === p.mac);
        return (
            <Box key={p.mac} sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', py: 0.25 }} data-testid={`tp-phone-${p.mac}`}>
                <DeskIcon fontSize="small" color={full?.registered ? 'success' : 'disabled'} />
                <Typography variant="body2" sx={{ direction: 'ltr', fontFamily: 'monospace' }}>{p.mac_text}</Typography>
                {full && !full.ale && <Chip size="small" color="warning" label="לא ALE" />}
                <Typography variant="body2" color="text.secondary">{[p.model, p.note].filter(Boolean).join(' · ')}{(p.model || p.note) ? ' · ' : ''}איסוף הגדרות: {when(p.last_fetch)}</Typography>
                {full && <Chip size="small" variant={full.registered ? 'filled' : 'outlined'} color={full.registered ? 'success' : 'default'}
                    label={full.registered ? 'רשום' : full.last_registered_at ? `נרשם לאחרונה ${when(full.last_registered_at)}` : 'לא רשום'} />}
                {perms.phonesWrite && full && <>
                    <Tooltip title="עריכה"><IconButton size="small" aria-label="עריכה" onClick={() => setForm({ mac: full.mac_text, ext: full.ext, model: full.model || '', note: full.note || '', edit: true, assign: false })}><EditIcon fontSize="small" /></IconButton></Tooltip>
                    <Tooltip title="מחיקה"><IconButton size="small" aria-label="מחיקה" onClick={() => remove(full, ext)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                </>}
            </Box>
        );
    };

    const ownerCell = (l: Row) => {
        if (!perms.settingsWrite || !users.length) return l.user ? userLabel(l.user) : '—';
        const cur = users.find(u => u.pbx_extension === l.ext) || null;
        return (
            <Box onClick={e => e.stopPropagation()} sx={{ minWidth: 200 }}>
                <Autocomplete size="small" options={users} value={cur} disabled={busy} getOptionLabel={u => userLabel(u)} isOptionEqualToValue={(a, b) => a.id === b.id}
                    renderOption={(props, u) => <li {...props} key={u.id}>{userLabel(u)}{u.pbx_extension && u.pbx_extension !== l.ext ? ` · כרגע ${u.pbx_extension}` : ''}</li>}
                    onChange={(_e, v) => setOwner(l.ext, v)}
                    renderInput={p => <TextField {...p} placeholder="ללא משתמש" slotProps={{ htmlInput: { ...p.inputProps, 'data-testid': `tp-owner-${l.ext}` } }} />} />
            </Box>
        );
    };

    const lineRow = (l: Row) => {
        const isOpen = open.has(l.ext);
        const desk = phonesBy.get(l.ext) || [];
        const cols = 6 + (devicesCol ? 2 : 0);
        return (
            <React.Fragment key={l.ext}>
                <TableRow hover onClick={() => toggle(l.ext)} sx={{ cursor: 'pointer', '& > td': { borderBottom: isOpen ? 'unset' : undefined } }} data-testid={`tp-line-${l.ext}`}>
                    <TableCell padding="checkbox"><IconButton size="small" aria-label={isOpen ? 'סגירה' : 'פתיחה'}>{isOpen ? <CloseIcon /> : <OpenIcon />}</IconButton></TableCell>
                    <TableCell sx={{ fontWeight: 600 }} data-testid={`tp-ext-${l.ext}`}>{l.ext}{prov?.own?.extension === l.ext && <Chip size="small" color="primary" label="שלי" sx={{ mr: 1 }} />}</TableCell>
                    <TableCell>{l.name || '—'}</TableCell>
                    <TableCell>{ownerCell(l)}</TableCell>
                    {devicesCol && <TableCell>
                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }}>
                            <Chip size="small" color={l.registered ? 'success' : 'default'} label={l.registered ? `${l.registered} מחוברים` : 'לא מחובר'} />
                            {l.devices.map((d, i) => <Box key={i} component="span" sx={{ display: 'inline-flex', color: 'text.secondary' }} title={d.kind_label}>{ICON[d.kind]}</Box>)}
                        </Box>
                    </TableCell>}
                    {devicesCol && <TableCell>{desk.length ? <Chip size="small" variant="outlined" icon={<DeskIcon />} label={desk.length === 1 ? desk[0].mac_text : `${desk.length} טלפונים`} sx={{ direction: 'ltr' }} /> : '—'}</TableCell>}
                    <TableCell>{!l.known ? '' : l.registered ? 'עכשיו' : (l.unregistered_since ? `מנותק מ-${when(l.unregistered_since)}` : when(l.last_registered_at))}</TableCell>
                    <TableCell align="left" onClick={e => e.stopPropagation()} sx={{ whiteSpace: 'nowrap' }}>
                        {canQr(l.ext) && <TpQrButton compact ext={l.ext} testId={`tp-qr-open-${l.ext}`} />}
                        {perms.settingsWrite && <Tooltip title="החלפת סיסמת SIP של המספר"><IconButton size="small" aria-label="החלפת סיסמה" onClick={() => rotate(l.ext)} disabled={busy} data-testid={`tp-rotate-${l.ext}`}><RotateIcon fontSize="small" /></IconButton></Tooltip>}
                    </TableCell>
                </TableRow>
                <TableRow>
                    <TableCell colSpan={cols} sx={{ py: 0 }}>
                        <Collapse in={isOpen} unmountOnExit>
                            <Box sx={{ py: 1.5, display: 'grid', gap: 1.5 }} data-testid={`tp-line-detail-${l.ext}`}>
                                {devicesCol && (l.devices.length
                                    ? <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>{l.devices.map((d, i) => <Device key={i} d={d} />)}</Box>
                                    : <Typography variant="body2" color="text.secondary">אין מכשיר רשום כרגע על המספר הזה.</Typography>)}
                                {devicesCol && <Box>
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                                        <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>טלפונים שולחניים של המספר</Typography>
                                        {perms.phonesWrite && <Button size="small" startIcon={<AddIcon />} onClick={() => setForm({ ...EMPTY, ext: l.ext })} data-testid={`tp-add-${l.ext}`}>טלפון שולחני למספר הזה</Button>}
                                    </Box>
                                    {desk.length ? desk.map(p => deskPhone(p, l.ext)) : <Typography variant="body2" color="text.secondary">אין טלפון שולחני ברשימה.</Typography>}
                                </Box>}
                                {!!l.history.length && <Box>
                                    <Typography variant="subtitle2">מאיפה המספר נרשם (90 יום)</Typography>
                                    <Table size="small">
                                        <TableHead><TableRow><TableCell>כתובת</TableCell><TableCell>איפה</TableCell><TableCell>מכשיר</TableCell><TableCell>לראשונה</TableCell><TableCell>לאחרונה</TableCell></TableRow></TableHead>
                                        <TableBody>{l.history.map((h, i) => <TableRow key={i}>
                                            <TableCell sx={{ direction: 'ltr', textAlign: 'start' }}>{h.ip}</TableCell><TableCell><Where w={h.where} /></TableCell>
                                            <TableCell sx={{ direction: 'ltr', textAlign: 'start' }}>{h.agent}</TableCell><TableCell>{when(h.first_seen)}</TableCell><TableCell>{when(h.last_seen)}</TableCell>
                                        </TableRow>)}</TableBody>
                                    </Table>
                                </Box>}
                                {!devicesCol && <Typography variant="body2" color="text.secondary">המכשירים והטלפונים של המספר מוצגים למי שיש לו «רשימת הטלפונים» — צפייה.</Typography>}
                            </Box>
                        </Collapse>
                    </TableCell>
                </TableRow>
            </React.Fragment>
        );
    };

    if (!rows && !prov && !unknown.length && busy) return <CircularProgress />;
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="tp-numbers">
            {error && <Alert severity="warning">{error}</Alert>}

            {prov && (prov.own
                ? <Paper variant="outlined" sx={{ p: 2, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }} data-testid="tp-mine">
                    <Typography fontWeight={600}>המספר שלי: {prov.own.extension}{prov.own.name ? ` — ${prov.own.name}` : ''}</Typography>
                    {prov.own.devices.length ? prov.own.devices.map((d, i) => <Chip key={i} size="small" color="success" label={`${d.user_agent || 'מכשיר'} · ${d.ip || ''}`} />)
                        : <Typography variant="body2" color="text.secondary">אין מכשיר רשום כרגע.</Typography>}
                    <Box sx={{ flexGrow: 1 }} />
                    <TpQrButton ext={prov.own.extension} testId="tp-qr-mine" />
                </Paper>
                : !prov.can_any && <Alert severity="info">עוד לא שויך לך מספר פנימי. מנהל הטלפוניה משייך אותו בעמוד הזה, בעמודה «משתמש בפורטל».</Alert>)}

            {perms.phonesRead && drifted && <Alert severity="warning" data-testid="tp-drift"
                action={perms.phonesWrite ? <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <Button size="small" onClick={sendToPbx} disabled={busy}>שליחת הרשימה של הפורטל למרכזייה</Button>
                    <Button size="small" onClick={takeFromPbx} disabled={busy}>קבלת הרשימה מהמרכזייה</Button>
                </Box> : undefined}>
                רשימת הטלפונים השולחניים בפורטל ובמרכזייה שונות:
                {drift!.only_pbx.length > 0 && <div>רק במרכזייה: {drift!.only_pbx.map(pretty).join(', ')}</div>}
                {drift!.only_portal.length > 0 && <div>רק בפורטל: {drift!.only_portal.map(pretty).join(', ')}</div>}
                {drift!.different.map(d => <div key={d.mac}>{pretty(d.mac)}: בפורטל {d.portal}, במרכזייה {d.pbx}</div>)}
            </Alert>}

            {unknown.length > 0 && <Paper variant="outlined" sx={{ p: 2, borderColor: 'info.main' }} data-testid="tp-unknown">
                <Typography fontWeight={600} sx={{ mb: 1 }}>טלפונים חדשים — ביקשו קובץ הגדרות ואינם ברשימה</Typography>
                {unknown.map(u => (
                    <Box key={u.mac} sx={{ display: 'flex', alignItems: 'center', gap: 1.5, py: 0.5, flexWrap: 'wrap' }}>
                        <Typography dir="ltr" fontFamily="monospace">{u.mac_text}</Typography>
                        {!u.ale && <Chip size="small" color="warning" label="לא ALE" />}
                        <Typography variant="caption" color="text.secondary">{u.requests} בקשות · לאחרונה {when(u.last_seen)}</Typography>
                        <Box sx={{ flexGrow: 1 }} />
                        {perms.assign && <Button size="small" variant="outlined" onClick={() => setForm({ ...EMPTY, mac: u.mac_text, assign: true })} data-testid={`tp-assign-${u.mac}`}>הקצאת מספר</Button>}
                    </Box>
                ))}
            </Paper>}

            {rows && <>
                <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField size="small" label="חיפוש (מספר, שם, משתמש, IP, MAC)" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 300 }} slotProps={{ htmlInput: { 'data-testid': 'tp-numbers-search' } }} />
                    <Button size="small" variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={load} disabled={busy}>רענון</Button>
                    <Button size="small" onClick={() => setOpen(open.size ? new Set() : new Set(shown.map(l => l.ext)))}>{open.size ? 'סגירת הכול' : 'פתיחת הכול'}</Button>
                    <Box sx={{ flexGrow: 1 }} />
                    {perms.phonesWrite && phones.length === 0 && !error && <Button size="small" variant="outlined" onClick={importFromPbx} disabled={busy} data-testid="tp-import">ייבוא הטלפונים מהמרכזייה</Button>}
                    {perms.phonesWrite && <Button size="small" variant="contained" startIcon={<AddIcon />} onClick={() => setForm({ ...EMPTY })} disabled={busy} data-testid="tp-add">טלפון שולחני חדש</Button>}
                </Box>
                <Typography variant="body2" color="text.secondary">
                    {shown.length} מספרים
                    {devicesCol && <> · {shown.reduce((n, l) => n + l.registered, 0)} מכשירים מחוברים · {phones.length} טלפונים שולחניים · {meta.stale ? 'מצב שמור מ-' : 'נכון ל-'}{when(meta.checked_at)}</>}
                </Typography>
                {meta.stale && <Alert severity="warning">המרכזייה לא ענתה — מוצג המצב האחרון שנשמר.</Alert>}
                <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                    <Table size="small">
                        <TableHead><TableRow>
                            <TableCell padding="checkbox" /><TableCell>מספר</TableCell><TableCell>שם במרכזייה</TableCell><TableCell>משתמש בפורטל</TableCell>
                            {devicesCol && <TableCell>מכשירים מחוברים</TableCell>}{devicesCol && <TableCell>טלפון שולחני</TableCell>}
                            <TableCell>רשום</TableCell><TableCell />
                        </TableRow></TableHead>
                        <TableBody>
                            {shown.map(lineRow)}
                            {!shown.length && <TableRow><TableCell colSpan={8}><Typography variant="body2" color="text.secondary">אין מספרים{needle ? ' שמתאימים לחיפוש' : ''}.</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Paper>
                {devicesCol && <Typography variant="caption" color="text.secondary">
                    המרכזייה מוסרת על כל מכשיר רק את כתובת ה-IP, את ה-User-Agent ואת משך הרישום; הדגם, הגרסה, ה-MAC, שם המכשיר ומערכת ההפעלה נקראים מתוך ה-User-Agent.
                    «שלנו» — כתובת מ«הכתובות שלנו» (אבטחה) או שהמספרים שלנו נרשמו ממנה לאחרונה.
                </Typography>}
            </>}

            {perms.phonesRead && strayPhones.length > 0 && <Paper variant="outlined" sx={{ p: 2 }} data-testid="tp-stray">
                <Typography fontWeight={600} sx={{ mb: 0.5 }}>{rows ? 'טלפונים שולחניים של מספר שאינו במרכזייה' : `טלפונים שולחניים (${phones.length})`}</Typography>
                {strayPhones.map(p => <Box key={p.mac} sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><Chip size="small" label={p.ext} />{deskPhone(p, p.ext)}</Box>)}
            </Paper>}

            {perms.settingsRead && usersWithout.length > 0 && <Paper variant="outlined" sx={{ p: 2 }} data-testid="tp-users-without">
                <Typography fontWeight={600}>{rows ? `משתמשים בפורטל בלי מספר במרכזייה (${usersWithout.length})` : `שיוך מספרים פנימיים למשתמשים (${usersWithout.length})`}</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>אפשר לשייך כאן מספר שעוד לא נוצר במרכזייה (2–6 ספרות). מספר אחד — למשתמש אחד.</Typography>
                <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr', xl: '1fr 1fr 1fr' } }}>
                    {usersWithout.map(u => (
                        <Box key={u.id} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <Typography variant="body2" sx={{ width: 220, flex: 'none' }} noWrap title={userLabel(u)}>{userLabel(u)}</Typography>
                            {rows && u.pbx_extension && <Chip size="small" color="warning" variant="outlined" label="לא במרכזייה" />}
                            <Autocomplete freeSolo size="small" disabled={!perms.settingsWrite || busy} options={exts.map(e => e.ext)} value={u.pbx_extension || ''} key={`${u.id}-${u.pbx_extension}`}
                                getOptionLabel={o => { const n = extName(String(o)); return n ? `${o} — ${n}` : String(o); }} sx={{ width: 170 }}
                                onChange={(_e, v) => setExt(u, v)} onBlur={e => setExt(u, (e.target as HTMLInputElement).value.split(' ')[0])}
                                renderInput={p => <TextField {...p} placeholder="—" slotProps={{ htmlInput: { ...p.inputProps, dir: 'ltr', 'data-testid': `tp-user-${u.username}` } }} />} />
                        </Box>
                    ))}
                </Box>
            </Paper>}

            {prov && prov.can_any && !rows && <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5, maxWidth: 760 }}>
                <Typography fontWeight={600}>Linphone — קוד QR וקישור הגדרה</Typography>
                <TextField select size="small" label="מספר פנימי" value={qrExt} onChange={e => setQrExt(e.target.value)} sx={{ minWidth: 240, maxWidth: 360 }} slotProps={{ htmlInput: { 'data-testid': 'tp-qr-ext' } }}>
                    {prov.extensions.map(e => <MenuItem key={e.ext} value={e.ext}>{e.ext} — {e.name}</MenuItem>)}
                </TextField>
                <TpQrPanel ext={qrExt} />
            </Paper>}

            <Dialog open={!!form} onClose={() => setForm(null)} maxWidth="xs" fullWidth>
                <DialogTitle>{form?.edit ? 'עריכת טלפון שולחני' : form?.assign ? 'הקצאת מספר לטלפון חדש' : 'טלפון שולחני חדש'}</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }}>
                    <TextField label="כתובת MAC" size="small" value={form?.mac || ''} disabled={!!form?.edit || !!form?.assign} onChange={e => setForm(f => f && { ...f, mac: e.target.value })}
                        slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': 'tp-form-mac' } }} helperText="3C:28:A6:… (12 ספרות הקסדצימליות)" />
                    <TextField select label="מספר פנימי" size="small" value={form?.ext || ''} onChange={e => setForm(f => f && { ...f, ext: e.target.value })} slotProps={{ htmlInput: { 'data-testid': 'tp-form-ext' } }}>
                        {exts.map(e => <MenuItem key={e.ext} value={e.ext}>{e.ext} — {e.name}</MenuItem>)}
                    </TextField>
                    {!form?.assign && <TextField label="דגם (לא חובה)" size="small" value={form?.model || ''} onChange={e => setForm(f => f && { ...f, model: e.target.value })} />}
                    <TextField label="מיקום / הערה (לא חובה)" size="small" value={form?.note || ''} onChange={e => setForm(f => f && { ...f, note: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setForm(null)}>ביטול</Button>
                    <Button variant="contained" onClick={submit} disabled={busy || normMac(form?.mac || '').length !== 12 || !form?.ext} data-testid="tp-form-save">שמירה</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
