/**
 * «קריאות שירות» — time on a ticket (CONCEPT.md §10, stage 1B2b): the card's «זמנים» tab and the «השעון שלי» indicator in the
 * header. The server keeps the clock (svc_time_entries, one running timer per technician); this only shows and asks.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, IconButton, MenuItem, TextField, Tooltip, Typography } from '@mui/material';
import { DeleteOutline as DeleteIcon, Timer as TimerIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcMyTimer, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkPermission } from '../PermissionGuard';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const hm = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, '0')}`;
const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

export const TimeTab: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const [stopForm, setStopForm] = useState(false);
    const [desc, setDesc] = useState('');
    const [kind, setKind] = useState('remote');
    const [add, setAdd] = useState(false);
    const [m, setM] = useState(() => ({ start: localInput(new Date(Date.now() - 3600 * 1000)), end: localInput(new Date()), kind: 'remote', description: '', reason: '' }));
    const mineRunning = t.time.find(x => x.running && x.mine);
    const run = async (fn: () => Promise<SvcTicketCard>, ok?: string) => {
        setBusy(true);
        try { const c = await fn(); onCard(c); if (ok) enqueueSnackbar(ok, { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); return false; }
        finally { setBusy(false); }
    };
    const start = async () => {
        try { onCard(await api.svcTimerStart(t.docno)); }
        catch (e) {
            const msg = apiErrorText(e, 'לא ניתן להתחיל');
            if (msg.includes('השהה ועבור') && window.confirm(`${msg}\n\nלעצור את הטיימר שם ולהתחיל כאן?`)) await run(() => api.svcTimerStart(t.docno, true), 'הטיימר עבר לקריאה הזו');
            else if (!msg.includes('השהה ועבור')) enqueueSnackbar(msg, { variant: 'error' });
        }
    };
    return (
        <Box data-testid="svc-time">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                <Chip icon={<TimerIcon />} label={`סה״כ ${hm(t.time_total_min)}`} />
                {t.can_work && !mineRunning && <Button size="small" variant="contained" disabled={busy} onClick={start} data-testid="svc-timer-start">התחלת טיימר</Button>}
                {mineRunning && <Button size="small" variant="contained" color="warning" disabled={busy} onClick={() => setStopForm(true)} data-testid="svc-timer-stop">עצירת הטיימר</Button>}
                {t.can_work && <Button size="small" onClick={() => setAdd(!add)}>רישום ידני</Button>}
            </Box>
            {stopForm && (
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5, alignItems: 'center' }}>
                    <TextField select size="small" label="סוג עבודה" value={kind} onChange={e => setKind(e.target.value)} sx={{ minWidth: 120 }}>
                        {Object.entries(t.work_kinds).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="מה נעשה" value={desc} onChange={e => setDesc(e.target.value)} sx={{ flex: 1, minWidth: 160 }} />
                    <Button size="small" variant="contained" disabled={busy} onClick={async () => {
                        setBusy(true);
                        try { await api.svcTimerStop({ description: desc, kind }); onCard(await api.svcTicket(t.docno)); setStopForm(false); setDesc(''); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לעצור'), { variant: 'error' }); } finally { setBusy(false); }
                    }}>עצירה</Button>
                </Box>
            )}
            {add && (
                <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: '1fr 1fr', mb: 1.5 }}>
                    <TextField type="datetime-local" size="small" label="התחלה" value={m.start} onChange={e => setM({ ...m, start: e.target.value })} InputLabelProps={{ shrink: true }} />
                    <TextField type="datetime-local" size="small" label="סיום" value={m.end} onChange={e => setM({ ...m, end: e.target.value })} InputLabelProps={{ shrink: true }} />
                    <TextField select size="small" label="סוג עבודה" value={m.kind} onChange={e => setM({ ...m, kind: e.target.value })}>
                        {Object.entries(t.work_kinds).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="מה נעשה" value={m.description} onChange={e => setM({ ...m, description: e.target.value })} />
                    <TextField size="small" label="למה ידני (חובה)" value={m.reason} onChange={e => setM({ ...m, reason: e.target.value })} sx={{ gridColumn: '1 / -1' }} />
                    <Box sx={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
                        <Button size="small" variant="contained" disabled={busy || !m.reason.trim()} onClick={async () => {
                            setBusy(true);
                            try {
                                const r = await api.svcTimeAdd(t.docno, { started_at: new Date(m.start).toISOString(), ended_at: new Date(m.end).toISOString(), kind: m.kind, description: m.description, reason: m.reason });
                                onCard(r); setAdd(false);
                                enqueueSnackbar(r.warnings?.length ? `נרשם — שימו לב: ${r.warnings.join(', ')}` : 'נרשם', { variant: r.warnings?.length ? 'warning' : 'success' });
                            } catch (e) { enqueueSnackbar(apiErrorText(e, 'הרישום נכשל'), { variant: 'error' }); } finally { setBusy(false); }
                        }}>שמירה</Button>
                    </Box>
                </Box>
            )}
            {t.time.length === 0 && <Typography variant="body2" color="text.secondary">אין עדיין זמן על הקריאה.</Typography>}
            {t.time.map(x => (
                <Box key={x.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1, alignItems: 'center' }}>
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2" fontWeight={500}>
                            {x.user} · {x.running ? <Chip size="small" color="warning" label="רץ עכשיו" /> : hm(x.minutes)} · {x.kind_label}{x.source === 'manual' ? ' · ידני' : ''}
                        </Typography>
                        <Typography variant="caption" color="text.secondary">{dt(x.started_at)}{x.ended_at ? ` – ${dt(x.ended_at)}` : ''}{x.description ? ` · ${x.description}` : ''}{x.edit_reason ? ` · (${x.edit_reason})` : ''}</Typography>
                    </Box>
                    {x.mine && !x.running && t.can_work && (
                        <Tooltip title="מחיקה"><IconButton size="small" aria-label="מחיקת רשומת הזמן" onClick={() => {
                            const reason = window.prompt('למה למחוק? (חובה)');
                            if (reason && reason.trim()) run(() => api.svcTimeDelete(x.id, reason.trim()), 'נמחק');
                        }}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                    )}
                </Box>
            ))}
        </Box>
    );
};

/** «השעון שלי» in the header: the running timer anywhere in the portal → its ticket */
export const MyTimerChip: React.FC = () => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const on = !!user && isModuleEnabled('service_calls') && checkPermission(user, 'service_calls.work', 'read');
    const [tm, setTm] = useState<SvcMyTimer | null>(null);
    const [now, setNow] = useState(() => Date.now());
    const load = useCallback(() => { api.svcMyTimer().then(setTm).catch(() => setTm(null)); }, []);
    useEffect(() => {
        if (!on) return undefined;
        load();
        const a = setInterval(load, 60000);
        const b = setInterval(() => setNow(Date.now()), 1000);
        window.addEventListener('focus', load);
        window.addEventListener('svc-timer', load);
        return () => { clearInterval(a); clearInterval(b); window.removeEventListener('focus', load); window.removeEventListener('svc-timer', load); };
    }, [on, load]);
    if (!on || !tm?.running || !tm.started_at) return null;
    const sec = Math.max(0, Math.floor((now - new Date(tm.started_at).getTime()) / 1000));
    const clock = `${String(Math.floor(sec / 3600)).padStart(2, '0')}:${String(Math.floor(sec / 60) % 60).padStart(2, '0')}:${String(sec % 60).padStart(2, '0')}`;
    return (
        <Tooltip title={tm.details ? `${tm.docno} · ${tm.details}` : 'מעבר לקריאה הפעילה'}>
            <Chip component={RouterLink} to={`/service-calls?t=${tm.docno}`} clickable icon={<TimerIcon />} data-testid="svc-my-timer"
                label={<span>השעון שלי: <bdi dir="ltr">{clock}</bdi> · <bdi dir="ltr">{tm.docno}</bdi></span>}
                sx={{ bgcolor: 'rgba(255,255,255,0.15)', color: 'inherit', '& .MuiChip-icon': { color: 'inherit' } }} />
        </Tooltip>
    );
};
