/**
 * «קריאות שירות» — presence (CONCEPT.md §12, stage 2d): the chip in the header (my shift / availability / where today, the
 * portal's heartbeat every minute) and the team's table on «לוח המנהל» with the manager's fix (a reason is required).
 * Being on a shift is not working on a ticket — that is the timer («השעון שלי»).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, ListItemIcon, Menu, MenuItem, Paper, Table, TableBody,
    TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Check as CheckIcon, Circle as CircleIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';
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
    const label = me.on_shift ? `${me.status_label}${me.place_label ? ` · ${me.place_label}` : ''}` : (me.status === 'done' ? 'סיים/ה יום' : 'התחלת יום');
    return (
        <>
            <Tooltip title={me.on_shift ? `מ-${clock(me.since)} · היום התחיל ב-${clock(me.shift_started_at)}` : 'הנוכחות שלי בקריאות השירות'}>
                <Chip clickable={canWrite} onClick={canWrite ? e => setAnchor(e.currentTarget) : undefined} data-testid={onPage ? 'svc-presence-page' : 'svc-presence'}
                    icon={<CircleIcon sx={{ fontSize: 12, color: `${DOT[me.status || ''] || '#bdbdbd'} !important` }} />} label={label}
                    variant={onPage ? 'outlined' : 'filled'} sx={onPage ? {} : { bgcolor: 'rgba(255,255,255,0.15)', color: 'inherit', mr: 1 }} />
            </Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} data-testid="svc-presence-menu">
                {!me.on_shift && <MenuItem onClick={() => change({ shift: 'start' })}>התחלת יום</MenuItem>}
                {me.on_shift && STATUSES.map(([k, l]) => (
                    <MenuItem key={k} selected={me.status === k} onClick={() => change({ status: k })}>
                        <ListItemIcon>{me.status === k ? <CheckIcon fontSize="small" /> : <CircleIcon sx={{ fontSize: 12, color: DOT[k] }} />}</ListItemIcon>
                        {k === 'available' && me.status !== 'available' ? 'חזרתי למענה' : l}
                    </MenuItem>
                ))}
                {me.on_shift && <Divider />}
                {me.on_shift && <Typography variant="caption" color="text.secondary" sx={{ px: 2 }}>איפה אני היום</Typography>}
                {me.on_shift && PLACES.map(([k, l]) => (
                    <MenuItem key={k} selected={me.place === k} onClick={() => change({ place: k })}>
                        <ListItemIcon>{me.place === k && <CheckIcon fontSize="small" />}</ListItemIcon>{l}
                    </MenuItem>
                ))}
                {me.on_shift && <Divider />}
                {me.on_shift && <MenuItem onClick={() => change({ shift: 'end' })}>סיום יום</MenuItem>}
            </Menu>
        </>
    );
};

const FixDialog: React.FC<{ who: SvcPresence | null; onClose: () => void; onDone: () => void }> = ({ who, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [status, setStatus] = useState('');
    const [place, setPlace] = useState('');
    const [reason, setReason] = useState('');
    const [hist, setHist] = useState<SvcPresenceEvent[]>([]);
    useEffect(() => {
        if (!who) return undefined;
        let alive = true;
        api.svcPresenceHistory(who.user_id).then(x => { if (alive) setHist(x.events); }).catch(() => undefined);
        return () => { alive = false; };
    }, [who]);
    if (!who) return null;
    const send = async () => {
        try {
            await api.svcPresenceFix(who.user_id, { ...(status ? (status === 'done' ? { shift: 'end' as const } : { status }) : {}), ...(place ? { place } : {}), reason });
            onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
            <DialogTitle>תיקון נוכחות — {who.name}</DialogTitle>
            <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }}>
                <TextField select size="small" label="מצב" value={status} onChange={e => setStatus(e.target.value)} inputProps={{ 'data-testid': 'svc-fix-status' }}>
                    <MenuItem value="">ללא שינוי</MenuItem>
                    {STATUSES.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    <MenuItem value="done">סיים יום</MenuItem>
                </TextField>
                <TextField select size="small" label="איפה היום" value={place} onChange={e => setPlace(e.target.value)}>
                    <MenuItem value="">ללא שינוי</MenuItem>
                    {PLACES.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                </TextField>
                <TextField size="small" label="סיבה (חובה)" value={reason} onChange={e => setReason(e.target.value)} inputProps={{ 'data-testid': 'svc-fix-reason' }} />
                {hist.length > 0 && <Box>
                    <Typography variant="caption" color="text.secondary">היום:</Typography>
                    {hist.map((h, i) => (
                        <Typography key={i} variant="body2" sx={{ fontSize: 12 }}>
                            {clock(h.at)} · {h.kind === 'shift_start' ? 'התחלת יום' : h.kind === 'shift_end' ? 'סיום יום' : `${h.before || '—'} ← ${h.after || '—'}`}
                            {h.by && h.source === 'manager' ? ` · תוקן ע״י ${h.by}` : ''}{h.reason ? ` · ${h.reason}` : ''}
                        </Typography>
                    ))}
                </Box>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} color="inherit">ביטול</Button>
                <Button variant="contained" disabled={!reason.trim() || (!status && !place)} onClick={send}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/** «נוכחות» on «לוח המנהל»: who is on shift, where and how available; a manager fixes with a reason */
export const PresencePanel: React.FC<{ rows: SvcPresence[]; isManager: boolean; onChange: () => void }> = ({ rows, isManager, onChange }) => {
    const [fix, setFix] = useState<SvcPresence | null>(null);
    useEffect(() => {
        window.addEventListener('svc-presence-changed', onChange);
        return () => window.removeEventListener('svc-presence-changed', onChange);
    }, [onChange]);
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }} data-testid="svc-presence-panel">
            <Typography variant="h6" fontWeight={700} gutterBottom>נוכחות היום</Typography>
            {rows.length === 0 ? <Typography variant="body2" color="text.secondary">אף אחד עוד לא התחיל יום.</Typography> : (
                <Table size="small">
                    <TableHead><TableRow><TableCell>טכנאי</TableCell><TableCell>מצב</TableCell><TableCell>איפה</TableCell><TableCell>מאז</TableCell><TableCell>פורטל</TableCell>{isManager && <TableCell />}</TableRow></TableHead>
                    <TableBody>
                        {rows.map(p => (
                            <TableRow key={p.user_id}>
                                <TableCell>{p.name}</TableCell>
                                <TableCell>
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                                        <CircleIcon sx={{ fontSize: 10, color: DOT[p.status || ''] || '#bdbdbd' }} />{p.status_label}
                                        {p.onsite_long && <Chip size="small" color="warning" label="זמן רב אצל לקוח" />}
                                    </Box>
                                </TableCell>
                                <TableCell>{p.place_label || '—'}</TableCell>
                                <TableCell>{clock(p.since)}</TableCell>
                                <TableCell sx={{ fontSize: 12, color: p.connection === 'online' ? 'success.main' : 'text.secondary' }}>{CONN[p.connection]}</TableCell>
                                {isManager && <TableCell><Button size="small" onClick={() => setFix(p)}>תיקון</Button></TableCell>}
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            )}
            {fix && <FixDialog who={fix} onClose={() => setFix(null)} onDone={() => { setFix(null); onChange(); }} />}
        </Paper>
    );
};
