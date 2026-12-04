/**
 * «קריאות שירות» — presence (CONCEPT.md §12, stage 2d): the chip in the header (my shift / availability / where today, the
 * portal's heartbeat every minute), the team's table on «לוח המנהל» with «שינוי נוכחות» of someone else (a reason is required;
 * «שינוי נוכחות של אחרים» or the manager of the day, owner 2026-12-04), and «בעבודה
 * עכשיו» in the module's header for everyone (owner 2026-11-22: who is at work and where, as each one set «הנוכחות שלי»).
 * Being on a shift is not working on a ticket — that is the timer («השעון שלי»).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Box, Button, ButtonBase, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, IconButton, ListItemIcon, Menu, MenuItem, Popover,
    TextField, Tooltip, Typography,
} from '@mui/material';
import { Check as CheckIcon, Circle as CircleIcon, MoreVert as MoreVertIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';
import { PeoplePicker } from './SvcActionDialog';
import type { SvcPresence, SvcPresenceEvent, SvcPresenceIn } from '../../types/serviceCalls';

const STATUSES: [string, string][] = [['available', 'זמין למענה'], ['busy', 'בטיפול'], ['onsite', 'אצל לקוח'], ['break', 'בהפסקה'], ['unavailable', 'לא זמין']];
const PLACES: [string, string][] = [['office', 'משרד'], ['field', 'שטח'], ['lab', 'מעבדה'], ['home', 'מהבית']];
const DOT: Record<string, string> = { available: '#2e7d32', busy: '#1565c0', onsite: '#ed6c02', break: '#9e9e9e', unavailable: '#c62828', done: '#616161' };
const CONN: Record<string, string> = { online: 'מחובר/ת לפורטל', idle: 'לא פעיל/ה בפורטל', offline: 'הפורטל סגור' };
const clock = (iso: string | null) => (iso ? new Date(iso).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '');

/** «נוכחות» in the header (and on «היום שלי» — on a phone the header has no room): my availability; the menu starts / ends the
 * day, changes the availability and the place */
export const PresenceChip: React.FC<{ onPage?: boolean }> = ({ onPage = false }) => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const { enqueueSnackbar } = useSnackbar();
    const on = !!user && isModuleEnabled('service_calls') && checkPermission(user, 'service_calls.work', 'read');
    const canWrite = !!user && checkPermission(user, 'service_calls.work', 'write');
    const [me, setMe] = useState<SvcPresence | null>(null);
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const beat = useCallback(() => { api.svcHeartbeat().then(setMe).catch(() => undefined); }, []);
    useEffect(() => {
        if (!on) return undefined;
        beat();
        const h = setInterval(beat, 60000);
        window.addEventListener('focus', beat);
        window.addEventListener('svc-presence-changed', beat);
        window.addEventListener('svc-timer', beat);
        return () => { clearInterval(h); window.removeEventListener('focus', beat); window.removeEventListener('svc-presence-changed', beat); window.removeEventListener('svc-timer', beat); };
    }, [on, beat]);
    if (!on || !me) return null;
    const change = async (data: SvcPresenceIn) => {
        setAnchor(null);
        try { setMe(await api.svcPresenceMine(data)); window.dispatchEvent(new Event('svc-presence-changed')); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    // off the shift (not started, or ended) the chip IS the «התחלת יום» button — one choice needs no menu (owner 2026-11-23)
    const label = me.on_shift ? `${me.status_label}${me.place_label ? ` · ${me.place_label}` : ''}` : 'התחלת יום';
    const tip = me.on_shift ? `הנוכחות שלי: ${me.status_label} מ-${clock(me.since)} · היום התחיל ב-${clock(me.shift_started_at)} — לחיצה: שינוי זמינות / מקום, «סיום יום»`
        : canWrite ? (me.status === 'done' ? 'סיימת את היום — לחיצה מתחילה יום עבודה חדש' : 'לחיצה מתחילה את יום העבודה: הצוות רואה שאת/ה בעבודה ואיפה')
            : 'הנוכחות שלי בקריאות השירות: היום עוד לא התחיל';
    return (
        <>
            <Tooltip title={tip}>
                <Chip clickable={canWrite} onClick={canWrite ? e => (me.on_shift ? setAnchor(e.currentTarget) : void change({ shift: 'start' })) : undefined}
                    data-testid={onPage ? 'svc-presence-page' : 'svc-presence'} data-on-shift={me.on_shift ? '1' : '0'}
                    icon={<CircleIcon sx={{ fontSize: 12, color: `${DOT[me.status || ''] || '#bdbdbd'} !important` }} />} label={label}
                    variant={onPage ? 'outlined' : 'filled'} sx={onPage ? {} : { bgcolor: 'rgba(255,255,255,0.15)', color: 'inherit', mr: 1 }} />
            </Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} data-testid="svc-presence-menu">
                {me.on_shift && STATUSES.map(([k, l]) => (
                    <MenuItem key={k} selected={me.status === k} onClick={() => change({ status: k })} title="הזמינות שלי — הצוות רואה אותה ב«בעבודה עכשיו»">
                        <ListItemIcon>{me.status === k ? <CheckIcon fontSize="small" /> : <CircleIcon sx={{ fontSize: 12, color: DOT[k] }} />}</ListItemIcon>
                        {k === 'available' && me.status !== 'available' ? 'חזרתי למענה' : l}
                    </MenuItem>
                ))}
                {me.on_shift && <Divider />}
                {me.on_shift && <Typography variant="caption" color="text.secondary" sx={{ px: 2 }}>איפה אני היום</Typography>}
                {me.on_shift && PLACES.map(([k, l]) => (
                    <MenuItem key={k} selected={me.place === k} onClick={() => change({ place: k })} title="איפה אני עובד/ת היום — הצוות רואה את זה ב«בעבודה עכשיו»">
                        <ListItemIcon>{me.place === k && <CheckIcon fontSize="small" />}</ListItemIcon>{l}
                    </MenuItem>
                ))}
                {me.on_shift && <Divider />}
                {me.on_shift && <MenuItem onClick={() => change({ shift: 'end' })} title="מסיים את יום העבודה — ב«בעבודה עכשיו» תופיע/י תחת «סיימו היום»">סיום יום</MenuItem>}
            </Menu>
        </>
    );
};

type Who = { user_id: string; name: string; on_shift?: boolean };

/** someone else's presence (owner 2026-12-04: «שינוי נוכחות של אחרים», or the manager of the day for his day): «התחלת יום», the
 * availability, where today, «סיום יום» — always with a reason. Without `who` the dialog first asks whose. */
const FixDialog: React.FC<{ who: Who | null; onClose: () => void; onDone: () => void }> = ({ who, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [picked, setPicked] = useState('');
    const [team, setTeam] = useState<SvcPresence[]>([]);
    const [status, setStatus] = useState('');
    const [place, setPlace] = useState('');
    const [reason, setReason] = useState('');
    const [hist, setHist] = useState<SvcPresenceEvent[]>([]);
    const uid = who?.user_id || picked;
    useEffect(() => {
        if (who) return undefined;
        let alive = true;
        api.svcPresence().then(r => { if (alive) setTeam(r.team); }).catch(() => undefined);
        return () => { alive = false; };
    }, [who]);
    useEffect(() => {
        if (!uid) return undefined;
        let alive = true;
        api.svcPresenceHistory(uid).then(x => { if (alive) setHist(x.events); }).catch(() => undefined);
        return () => { alive = false; };
    }, [uid]);
    const onShift = who ? who.on_shift : team.find(p => p.user_id === uid)?.on_shift;
    const shiftWillRun = !!onShift || (!!status && status !== 'done');
    const send = async () => {
        const data: SvcPresenceIn = { reason };
        if (status === 'start') data.shift = 'start';
        else if (status === 'done') data.shift = 'end';
        else if (status) data.status = status;
        if (place) data.place = place;
        try { await api.svcPresenceFix(uid, data); window.dispatchEvent(new Event('svc-presence-changed')); onDone(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
            <DialogTitle>שינוי נוכחות{who ? ` — ${who.name}` : ''}</DialogTitle>
            <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }} data-testid="svc-fix-dialog">
                {!who && <PeoplePicker value={picked} onChange={id => { setPicked(id); setHist([]); setStatus(''); setPlace(''); }} />}
                {uid && <>
                    <TextField select size="small" label="מצב" value={status} onChange={e => setStatus(e.target.value)} inputProps={{ 'data-testid': 'svc-fix-status' }}>
                        <MenuItem value="">ללא שינוי</MenuItem>
                        {!onShift && <MenuItem value="start">התחלת יום</MenuItem>}
                        {STATUSES.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                        {onShift !== false && <MenuItem value="done">סיום יום</MenuItem>}
                    </TextField>
                    <TextField select size="small" label="איפה היום" value={place} onChange={e => setPlace(e.target.value)} disabled={!shiftWillRun || status === 'done'}
                        helperText={!shiftWillRun ? 'קודם «התחלת יום» או מצב' : undefined} inputProps={{ 'data-testid': 'svc-fix-place' }}>
                        <MenuItem value="">ללא שינוי</MenuItem>
                        {PLACES.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="סיבה (חובה)" value={reason} onChange={e => setReason(e.target.value)} inputProps={{ maxLength: 500, 'data-testid': 'svc-fix-reason' }} />
                    {hist.length > 0 && <Box>
                        <Typography variant="caption" color="text.secondary">היום:</Typography>
                        {hist.map((h, i) => (
                            <Typography key={i} variant="body2" sx={{ fontSize: 12 }}>
                                {clock(h.at)} · {h.kind === 'shift_start' ? 'התחלת יום' : h.kind === 'shift_end' ? 'סיום יום' : `${h.before || '—'} ← ${h.after || '—'}`}
                                {h.by && h.source === 'manager' ? ` · שונה ע״י ${h.by}` : ''}{h.reason ? ` · ${h.reason}` : ''}
                            </Typography>
                        ))}
                    </Box>}
                </>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} color="inherit">ביטול</Button>
                <Button variant="contained" disabled={!uid || !reason.trim() || (!status && !place)} onClick={send} data-testid="svc-fix-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/** the menu on a row of «הצוות» on «לוח המנהל» (owner 2026-11-24; 2026-12-04 also a row without a presence yet — «התחלת יום» for him) */
export const PresenceFixMenu: React.FC<{ who: Who; onChange: () => void }> = ({ who, onChange }) => {
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [fix, setFix] = useState(false);
    return (
        <>
            <Tooltip title="שינוי נוכחות"><IconButton size="small" aria-label={`שינוי נוכחות — ${who.name}`} onClick={e => setAnchor(e.currentTarget)} data-testid="svc-team-menu"><MoreVertIcon fontSize="small" /></IconButton></Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
                <MenuItem onClick={() => { setAnchor(null); setFix(true); }}>שינוי נוכחות…</MenuItem>
            </Menu>
            {fix && <FixDialog who={who} onClose={() => setFix(false)} onDone={() => { setFix(false); onChange(); }} />}
        </>
    );
};

/** «שינוי נוכחות של עובד…» above «הצוות»: anybody in the module, also who is not in the list (did not open the portal today) */
export const PresenceFixAny: React.FC<{ onChange: () => void }> = ({ onChange }) => {
    const [open, setOpen] = useState(false);
    return (
        <>
            <Button size="small" onClick={() => setOpen(true)} data-testid="svc-fix-any">שינוי נוכחות של עובד…</Button>
            {open && <FixDialog who={null} onClose={() => setOpen(false)} onDone={() => { setOpen(false); onChange(); }} />}
        </>
    );
};

/** «בעבודה עכשיו» (owner 2026-11-22) — in the header of every «קריאות שירות» page, for everyone in the module: who started the day, how
 * available and where (what each one chose in «הנוכחות שלי»), and who already ended it. Who may fix someone else's presence
 * (`can_fix_presence` — «שינוי נוכחות של אחרים» or today's «מנהל תורן», owner 2026-12-04) gets ⋮ on each row and «שינוי נוכחות של
 * עובד…» here too, not only on «לוח המנהל». */
export const TeamPresenceButton: React.FC = () => {
    const [team, setTeam] = useState<SvcPresence[] | null>(null);
    const [canFix, setCanFix] = useState(false);
    const [fix, setFix] = useState<Who | 'any' | null>(null);
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const load = useCallback(() => { api.svcPresence().then(r => { setTeam(r.team); setCanFix(!!r.can_fix_presence); }).catch(() => undefined); }, []);
    useEffect(() => {
        load();
        const h = setInterval(load, 60000);
        window.addEventListener('svc-presence-changed', load);
        return () => { clearInterval(h); window.removeEventListener('svc-presence-changed', load); };
    }, [load]);
    if (!team) return null;
    const on = team.filter(p => p.on_shift);
    const done = team.filter(p => !p.on_shift && p.status === 'done');
    const Row: React.FC<{ p: SvcPresence }> = ({ p }) => (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, py: 0.75, borderBottom: 1, borderColor: 'divider' }} data-testid="svc-team-now-row">
            <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: '#E1F5FE', color: 'primary.dark', fontSize: 13, fontWeight: 600, flexShrink: 0,
                display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: `0 0 0 2px ${DOT[p.status || ''] || '#bdbdbd'}` }}>{p.name.trim().charAt(0)}</Box>
            <Box sx={{ minWidth: 0, flex: 1 }}>
                <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600 }}>{p.name}</Typography>
                <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                    {p.status_label}{p.place_label ? ` · ${p.place_label}` : ''}{p.since ? ` · מ-${clock(p.since)}` : ''}{p.note ? ` · ${p.note}` : ''}
                </Typography>
            </Box>
            {p.onsite_long && <Tooltip describeChild title="«אצל לקוח» יותר מהזמן שנקבע בהגדרות"><Chip size="small" color="warning" label="זמן רב אצל לקוח" /></Tooltip>}
            <Tooltip title={`${CONN[p.connection]} — רק סימן טכני, לא נוכחות`}><CircleIcon sx={{ fontSize: 9, color: p.connection === 'online' ? 'success.main' : '#CFD8DC' }} /></Tooltip>
            {canFix && <Tooltip title="שינוי נוכחות"><IconButton size="small" aria-label={`שינוי נוכחות — ${p.name}`} data-testid="svc-team-now-fix"
                onClick={() => setFix({ user_id: p.user_id, name: p.name, on_shift: p.on_shift })}><MoreVertIcon fontSize="small" /></IconButton></Tooltip>}
        </Box>
    );
    return (
        <>
            <Tooltip describeChild title="בעבודה עכשיו — מי מהצוות התחיל יום, כמה הוא זמין ואיפה; לחיצה פותחת את הרשימה">
            <ButtonBase onClick={e => { setAnchor(e.currentTarget); load(); }} data-testid="svc-team-now" aria-label="מי בעבודה עכשיו"
                sx={{ display: 'flex', alignItems: 'center', gap: 0.75, px: 1, height: 32, borderRadius: '16px', border: 1, borderColor: '#CFD8DC', '&:hover': { bgcolor: '#F5F9FC' } }}>
                <Box sx={{ display: 'flex' }}>
                    {on.slice(0, 5).map((p, i) => (
                        <Box key={p.user_id} sx={{ width: 22, height: 22, borderRadius: '50%', bgcolor: '#E1F5FE', color: 'primary.dark', fontSize: 11, fontWeight: 600, ml: i ? -0.75 : 0,
                            display: 'flex', alignItems: 'center', justifyContent: 'center', border: '2px solid #fff', boxShadow: `0 0 0 1.5px ${DOT[p.status || ''] || '#bdbdbd'}` }}>{p.name.trim().charAt(0)}</Box>
                    ))}
                </Box>
                <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>בעבודה עכשיו: {on.length}</Typography>
            </ButtonBase>
            </Tooltip>
            <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
                transformOrigin={{ vertical: 'top', horizontal: 'left' }} slotProps={{ paper: { sx: { width: 360, maxWidth: 'calc(100vw - 32px)', maxHeight: 480, p: 1.5 } } }}>
                <Box data-testid="svc-team-now-list">
                    <Typography fontWeight={700} sx={{ mb: 0.5 }}>בעבודה עכשיו</Typography>
                    {on.length === 0 ? <Typography variant="body2" color="text.secondary">אף אחד עוד לא התחיל יום.</Typography> : on.map(p => <Row key={p.user_id} p={p} />)}
                    {done.length > 0 && <>
                        <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mt: 1.25 }}>סיימו היום</Typography>
                        {done.map(p => <Row key={p.user_id} p={p} />)}
                    </>}
                    {canFix && <Button size="small" sx={{ mt: 1 }} onClick={() => setFix('any')} data-testid="svc-team-now-fix-any">שינוי נוכחות של עובד…</Button>}
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                        כל אחד מעדכן את עצמו ב«הנוכחות שלי» בראש הדף.{canFix ? ' שינוי של מישהו אחר — תמיד עם סיבה.' : ''}
                    </Typography>
                </Box>
            </Popover>
            {fix && <FixDialog who={fix === 'any' ? null : fix} onClose={() => setFix(null)} onDone={() => { setFix(null); load(); }} />}
        </>
    );
};
