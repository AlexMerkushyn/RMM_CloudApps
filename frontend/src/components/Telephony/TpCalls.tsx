/**
 * «שיחות» — the journal of the PBX calls (docs/asterisc/INTEGRATION_PLAN.md stage 6): mine / all, missed ones with «חזרנו», the company of each call
 * (the link only for who may open it), «קישור» for a number nobody knows (and changing / removing a binding — TpNumberDialog), and «התקשרות» — the PBX rings my phone and dials the number (helper ≥ 9).
 * Calls are personal data: kept 12 months, shown by permission.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, List, ListItemButton, ListItemIcon,
    ListItemText, MenuItem, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Link } from 'react-router-dom';
import {
    Computer as DesktopIcon, DeviceUnknown as OtherIcon, Headset as SoftIcon, Phone as DeskIcon, PhoneAndroid as MobileIcon, Link as LinkIcon, PhoneForwarded as DialIcon, Refresh as RefreshIcon, SettingsPhone as AllIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { TpNumberDialog } from './TpNumberDialog';
import { CallTicketsDialog } from '../ServiceCalls/SvcCalls';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkPermission } from '../PermissionGuard';
import type { TpCall, TpCallsData, TpMyDevice } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const PAGE = 50;
const DISP: Record<string, string> = { answered: 'נענתה', missed: 'לא נענתה', busy: 'תפוס', failed: 'נכשלה', shidurit: 'הועברה לשידורית', ai: 'נענתה ע"י העוזר הקולי' };
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');
const KIND_ICON: Record<TpMyDevice['kind'], React.ReactNode> = {
    desk: <DeskIcon />, mobile: <MobileIcon />, desktop: <DesktopIcon />, softphone: <SoftIcon />, other: <OtherIcon />,
};
const dur = (s: number | null) => (s === null ? '—' : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`);

export const TpCalls: React.FC<{ canAll: boolean; canWrite: boolean; canSimulate: boolean }> = ({ canAll, canWrite, canSimulate }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [scope, setScope] = useState<'mine' | 'all'>(canAll ? 'all' : 'mine');
    const [missed, setMissed] = useState(false);
    const [direction, setDirection] = useState('');
    const [q, setQ] = useState('');
    const [page, setPage] = useState(0);
    const [data, setData] = useState<TpCallsData | null>(null);
    const [busy, setBusy] = useState(false);
    const [bind, setBind] = useState<string | null>(null);                             // the number in «קישור המספר»
    const [tickets, setTickets] = useState<string | null>(null);                       // the call whose open tickets are shown («קריאות שירות», stage 4a)
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const svcOn = isModuleEnabled('service_calls') && checkPermission(user, 'service_calls.work', 'read');
    const svcWrite = checkPermission(user, 'service_calls.work', 'write');
    const [sim, setSim] = useState({ number: '', state: 'answered' });
    const [dialing, setDialing] = useState<string | null>(null);                       // the call whose «התקשרות» is being asked
    const [pick, setPick] = useState<{ call: TpCall; devices: TpMyDevice[] } | null>(null);
    const load = useCallback(async () => {
        setBusy(true);
        try { setData(await api.tpCalls({ scope, missed: missed || undefined, direction: direction || undefined, q: q.trim() || undefined, limit: PAGE, offset: page * PAGE })); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את יומן השיחות'), { variant: 'error' }); } finally { setBusy(false); }
    }, [scope, missed, direction, q, page, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const callback = async (c: TpCall) => {
        try { await api.tpCallback(c.id, !c.callback_at); await load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'העדכון נכשל'), { variant: 'error' }); }
    };
    /** «התקשרות חזרה» (owner 2026-11-19): the PBX rings my phone and then calls the number. One device — at once; several — which one. */
    const dialOn = async (c: TpCall, device: TpMyDevice | null) => {
        setPick(null);
        setDialing(c.id);
        try {
            const r = await api.tpDial(c.id, device?.id);
            enqueueSnackbar(`${device ? `«${device.label}»` : 'הטלפונים של מספר ' + r.ext} מצלצל${device ? '' : 'ים'} — הרימו, והמרכזייה תחייג ל-${r.number}`, { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההתקשרות נכשלה'), { variant: 'error' }); } finally { setDialing(null); }
    };
    const dial = async (c: TpCall) => {
        setDialing(c.id);
        try {
            const d = await api.tpMyDevices();
            if (!d.ext || !d.ready) { enqueueSnackbar(d.reason || 'אי אפשר להתקשר מהפורטל', { variant: 'warning' }); return; }
            if (!d.devices.length) { enqueueSnackbar(`אין מכשיר מחובר למספר ${d.ext} — פתחו את Linphone או בדקו את הטלפון השולחני`, { variant: 'warning' }); return; }
            if (d.devices.length === 1) { await dialOn(c, d.devices[0]); return; }
            setPick({ call: c, devices: d.devices });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לקרוא את המכשירים שלך'), { variant: 'error' }); } finally { setDialing(x => (x === c.id ? null : x)); }
    };
    const simulate = async () => {
        try { await api.tpSimulate({ external_number: sim.number, state: sim.state }); enqueueSnackbar('שיחת הדגמה נוצרה', { variant: 'success' }); await load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'ההדמיה נכשלה'), { variant: 'error' }); }
    };
    const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1;
    return (
        <Box>
            <Alert severity="info" sx={{ mb: 2 }}>היומן נשמר 12 חודשים ומציג שיחות לפי ההרשאה שלכם. שיחה אל מספר חירום (100 / 101 / 102 / 112) לא נרשמת בכלל.</Alert>
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                {canAll && <TextField select size="small" label="הצג" value={scope} onChange={e => { setScope(e.target.value as 'mine' | 'all'); setPage(0); }} sx={{ minWidth: 130 }}>
                    <MenuItem value="mine">השיחות שלי</MenuItem><MenuItem value="all">כל השיחות</MenuItem>
                </TextField>}
                <TextField select size="small" label="כיוון" value={direction} onChange={e => { setDirection(e.target.value); setPage(0); }} sx={{ minWidth: 120 }}>
                    <MenuItem value="">הכול (בלי פנימיות)</MenuItem><MenuItem value="in">נכנסות</MenuItem><MenuItem value="out">יוצאות</MenuItem><MenuItem value="internal">פנימיות</MenuItem>
                </TextField>
                <FormControlLabel label="שלא נענו" control={<Switch checked={missed} onChange={e => { setMissed(e.target.checked); setPage(0); }} slotProps={{ input: { 'data-testid': 'tp-calls-missed' } as React.InputHTMLAttributes<HTMLInputElement> }} />} />
                <TextField size="small" label="מספר או חברה" value={q} onChange={e => { setQ(e.target.value); setPage(0); }} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                <Box sx={{ flexGrow: 1 }} />
                <Button size="small" startIcon={<RefreshIcon />} onClick={load} disabled={busy}>רענון</Button>
            </Box>
            {data?.demo && canSimulate && <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }} data-testid="tp-sim">
                <Typography variant="body2" fontWeight={600}>הדמיית שיחה (מצב הדגמה)</Typography>
                <TextField size="small" label="מספר המתקשר" value={sim.number} onChange={e => setSim({ ...sim, number: e.target.value })} slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': 'tp-sim-number' } }} />
                <TextField select size="small" label="מצב" value={sim.state} onChange={e => setSim({ ...sim, state: e.target.value })} sx={{ minWidth: 120 }}>
                    <MenuItem value="ringing">מצלצלת</MenuItem><MenuItem value="answered">נענתה</MenuItem><MenuItem value="ended">הסתיימה</MenuItem>
                </TextField>
                <Button size="small" variant="outlined" onClick={simulate} disabled={!sim.number.trim()} data-testid="tp-sim-go">צור שיחה למספר שלי</Button>
            </Paper>}
            <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>כיוון</TableCell><TableCell>מספר</TableCell><TableCell>מי / חברה</TableCell><TableCell>פנימי</TableCell><TableCell>משך</TableCell><TableCell>סטטוס</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>
                        {(data?.items || []).map(c => (
                            <TableRow key={c.id} data-testid="tp-call-row">
                                <TableCell>{when(c.started_at)}</TableCell>
                                <TableCell>{c.direction === 'in' ? 'נכנסת' : c.direction === 'out' ? 'יוצאת' : 'פנימית'}</TableCell>
                                <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{c.external_number || '—'}{c.source === 'sim' && <Chip size="small" label="הדגמה" sx={{ ml: 1 }} />}</TableCell>
                                <TableCell>
                                    {c.employee_name || (c.match === 'many' ? <Typography component="span" variant="body2" color="text.secondary">כמה אנשים עם המספר</Typography> : c.match === 'anonymous' ? 'מספר חסוי' : c.match === 'none' ? <Typography component="span" variant="body2" color="text.secondary">לא מוכר</Typography> : '')}
                                    {c.company_name && <> · {c.company_link ? <Link to={`/portfolio/${c.company_id}/home`}>{c.company_name}</Link> : c.company_name}</>}
                                </TableCell>
                                <TableCell>{c.ext || '—'}</TableCell><TableCell>{dur(c.duration_s)}</TableCell>
                                <TableCell>{c.state !== 'ended' ? <Chip size="small" color="warning" label={c.state === 'ringing' ? 'מצלצלת' : 'בשיחה'} /> : <Chip size="small" variant="outlined" color={c.disposition === 'answered' ? 'success' : 'default'} label={DISP[c.disposition || ''] || '—'} />}</TableCell>
                                <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                                    {c.external_number && c.direction !== 'internal' && c.match !== 'anonymous' && <Tooltip title="התקשרות מהטלפון שלי">
                                        <span><IconButton size="small" color="primary" aria-label="התקשרות" onClick={() => dial(c)} disabled={!!dialing} data-testid="tp-dial">
                                            {dialing === c.id ? <CircularProgress size={18} /> : <DialIcon fontSize="small" />}
                                        </IconButton></span>
                                    </Tooltip>}
                                    {svcOn && c.direction !== 'internal' && <Button size="small" onClick={() => setTickets(c.id)} data-testid="tp-svc-tickets">קריאות</Button>}
                                    {c.direction === 'in' && c.state === 'ended' && !c.answered_at && (c.callback_at
                                        ? <Chip size="small" color="success" label={`חזרנו (${c.callback_by})`} onDelete={() => callback(c)} />
                                        : <Button size="small" onClick={() => callback(c)} data-testid="tp-callback">חזרנו ללקוח</Button>)}
                                    {canWrite && c.external_number && c.direction !== 'internal' && c.match !== 'anonymous' && ((c.match === 'none' || c.match === 'many')
                                        ? <Button size="small" onClick={() => setBind(c.external_number)} data-testid="tp-bind">קישור לחברה</Button>
                                        : <Tooltip title="קישור המספר: חברה, עובד, הסרה"><IconButton size="small" aria-label="קישור המספר" onClick={() => setBind(c.external_number)} data-testid="tp-bind-edit"><LinkIcon fontSize="small" /></IconButton></Tooltip>)}
                                </TableCell>
                            </TableRow>
                        ))}
                        {data && !data.items.length && <TableRow><TableCell colSpan={8}><Typography variant="body2" color="text.secondary">אין שיחות.</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
            {data && data.total > PAGE && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 1 }}>
                <Button size="small" disabled={page === 0} onClick={() => setPage(page - 1)}>הקודם</Button>
                <Typography variant="body2">{page + 1} / {pages} · {data.total} שיחות</Typography>
                <Button size="small" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>הבא</Button>
            </Box>}
            <Dialog open={!!pick} onClose={() => setPick(null)} maxWidth="xs" fullWidth>
                <DialogTitle>מאיזה מכשיר להתקשר ל-<span dir="ltr">{pick?.call.external_number}</span>?</DialogTitle>
                <DialogContent sx={{ pt: '0 !important' }}>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>המכשיר שתבחרו יצלצל; כשתרימו, המרכזייה תחייג ללקוח.</Typography>
                    <List dense data-testid="tp-dial-devices">
                        {pick?.devices.map(d => (
                            <ListItemButton key={d.id} onClick={() => dialOn(pick.call, d)} data-testid="tp-dial-device">
                                <ListItemIcon>{KIND_ICON[d.kind]}</ListItemIcon>
                                <ListItemText primary={d.label} secondary={`${d.kind_label}${d.ip ? ` · ${d.ip}` : ''}`} />
                            </ListItemButton>
                        ))}
                        <ListItemButton onClick={() => pick && dialOn(pick.call, null)} data-testid="tp-dial-all">
                            <ListItemIcon><AllIcon /></ListItemIcon>
                            <ListItemText primary="כל המכשירים שלי" secondary="יצלצלו כולם, והראשון שעונה מתחיל את השיחה" />
                        </ListItemButton>
                    </List>
                </DialogContent>
                <DialogActions><Button onClick={() => setPick(null)}>ביטול</Button></DialogActions>
            </Dialog>
            <TpNumberDialog number={bind} onClose={() => setBind(null)} onSaved={() => { setBind(null); load(); }} />
            <CallTicketsDialog callId={tickets} canWrite={svcWrite} onClose={() => setTickets(null)} />
        </Box>
    );
};
