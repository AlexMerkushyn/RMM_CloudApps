/**
 * «פניות»: the bot's state (connection, webhook / polling, queue, errors), the requests table with filters,
 * and a drawer with the whole life of a request (chat + every step), its files and the actions.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider,
    Drawer, FormControlLabel, IconButton, InputAdornment, MenuItem, Switch, Table, TableBody, TableCell, TableRow, TextField,
    ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    Close as CloseIcon, Download as DownloadIcon, Refresh as RefreshIcon, Replay as RetryIcon, Search as SearchIcon,
    Send as SendIcon, TaskAlt as ResolveIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { WaConversation, WaConversationDetail, WaEvent, WaStatusOut } from '../../types/whatsapp';
import { apiErrorText } from '../../utils/passwords';
import { WaTimeline } from './WaTimeline';
import { PROVIDER_LABEL, STATUS_COLOR, displayPhone, fmtAgo, fmtTime, kindLabel } from './waCommon';

const FILTERS: [string, string][] = [['', 'הכול'], ['active', 'פעילות'], ['done', 'נפתחה קריאה'], ['attention', 'דורש טיפול'],
    ['rejected_unknown', 'לא מזוהה'], ['rejected_limit', 'מגבלה'], ['cancelled', 'בוטלו'], ['expired', 'פג תוקף']];
const FILE_STATUS: Record<string, string> = {
    stored: 'ממתין', uploaded: 'צורף', upload_failed: 'הצירוף נכשל', rejected_size: 'גדול מדי', rejected_type: 'סוג לא מותר',
    rejected_limit: 'מעל המקסימום', download_failed: 'ההורדה נכשלה',
};

const Stat: React.FC<{ label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: 'success' | 'warning' | 'error' }> = ({ label, value, hint, tone }) => (
    <Card variant="outlined" sx={{ borderRadius: 3 }}>
        <CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
            <Typography variant="caption" color="text.secondary">{label}</Typography>
            <Typography variant="h6" fontWeight={700} color={tone ? `${tone}.main` : undefined}>{value}</Typography>
            {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
        </CardContent>
    </Card>
);

const ConversationDrawer: React.FC<{ id: string | null; onClose: () => void; canWrite: boolean; labels: Record<string, string>; onChanged: () => void }> =
    ({ id, onClose, canWrite, labels, onChanged }) => {
        const { enqueueSnackbar } = useSnackbar();
        const [d, setD] = useState<WaConversationDetail | null>(null);
        const [showSystem, setShowSystem] = useState(true);
        const [msg, setMsg] = useState('');
        const [resolveOpen, setResolveOpen] = useState(false);
        const [note, setNote] = useState('');
        const [ticketNo, setTicketNo] = useState('');
        const [busy, setBusy] = useState(false);

        const load = useCallback(() => {
            if (id) api.waConversation(id).then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' }));
        }, [id, enqueueSnackbar]);
        useEffect(() => {
            setD(null);
            load();
        }, [load]);
        useEffect(() => {
            if (!id || !d || !['choosing', 'collecting', 'submitting'].includes(d.status)) return;
            const t = window.setInterval(load, 3000);
            return () => window.clearInterval(t);
        }, [id, d, load]);

        const act = async (fn: () => Promise<unknown>, ok: string) => {
            setBusy(true);
            try {
                await fn();
                enqueueSnackbar(ok, { variant: 'success' });
                load();
                onChanged();
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
        };

        return (
            <Drawer anchor="left" open={!!id} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 720 } } }}>
                {!d ? <Box textAlign="center" py={8}><CircularProgress /></Box> : (
                    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 2 }} data-testid="wa-drawer">
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>
                                פנייה <bdi>{d.ref}</bdi> · {d.contact_name || d.profile_name || displayPhone(d.phone)}
                            </Typography>
                            <Chip label={d.status_label} color={STATUS_COLOR[d.status]} />
                            <IconButton onClick={load} aria-label="רענון"><RefreshIcon /></IconButton>
                            <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                        </Box>
                        {d.error && <Alert severity={d.status === 'review' || d.status === 'error' ? 'warning' : 'info'}>{d.error}</Alert>}
                        {d.note && <Alert severity="success">הערה: {d.note}</Alert>}
                        <Table size="small">
                            <TableBody>
                                {([
                                    ['טלפון', <bdi dir="ltr">{displayPhone(d.phone)}</bdi>, d.simulated ? <Chip size="small" label="סימולטור" /> : null],
                                    ['איש קשר', d.contact_name || '—', d.email],
                                    ['לקוח ב-Priority', d.company || '—', d.custname],
                                    ['קריאה', d.ticket_no ? <b><bdi>{d.ticket_no}</bdi></b> : '—', d.subject],
                                    ['קבצים', `${d.files_accepted} צורפו`, d.files_rejected || d.files_over_limit ? `${d.files_rejected} נדחו · ${d.files_over_limit} מעל המקסימום` : null],
                                    ['קריאות פתוחות היום', d.open_count ?? '—', d.attempts ? `ניסיונות פתיחה: ${d.attempts}` : null],
                                    ['התחלה / פעילות אחרונה', fmtTime(d.started_at), fmtTime(d.last_activity_at)],
                                ] as [string, React.ReactNode, React.ReactNode][]).map(([k, v, x]) => (
                                    <TableRow key={k}><TableCell sx={{ color: 'text.secondary', width: 170 }}>{k}</TableCell><TableCell>{v}</TableCell><TableCell sx={{ color: 'text.secondary' }}>{x}</TableCell></TableRow>
                                ))}
                            </TableBody>
                        </Table>
                        {canWrite && (
                            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                                {['review', 'error'].includes(d.status) && (
                                    <Button variant="contained" startIcon={<RetryIcon />} disabled={busy}
                                        onClick={() => act(() => api.waRetry(d.id), 'הניסיון החוזר נשלח לעיבוד')}>
                                        {d.ticket_no ? 'השלמת הקריאה (קבצים והודעה)' : 'ניסיון חוזר לפתוח קריאה'}
                                    </Button>
                                )}
                                {!['choosing', 'collecting', 'submitting', 'resolved'].includes(d.status) && (
                                    <Button variant="outlined" startIcon={<ResolveIcon />} disabled={busy} onClick={() => { setNote(''); setTicketNo(d.ticket_no || ''); setResolveOpen(true); }}>
                                        סימון כטופל
                                    </Button>
                                )}
                            </Box>
                        )}
                        {d.files.length > 0 && (
                            <Box>
                                <Typography variant="subtitle2" sx={{ mb: 0.5 }}>קבצים</Typography>
                                {d.files.map(f => (
                                    <Box key={f.id} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.25 }}>
                                        <Chip size="small" label={FILE_STATUS[f.status] || f.status}
                                            color={f.status === 'uploaded' ? 'success' : f.status === 'stored' ? 'info' : 'warning'} />
                                        <bdi>{f.filename}</bdi>
                                        <Typography variant="caption" color="text.secondary">{f.size ? `${Math.max(1, Math.round(f.size / 1024))} KB` : ''} {f.error}</Typography>
                                        {f.has_data && (
                                            <Tooltip title="הורדה"><IconButton size="small" aria-label={`הורדת ${f.filename}`} onClick={() => api.waDownloadFile(d.id, f.id, f.filename)}><DownloadIcon fontSize="small" /></IconButton></Tooltip>
                                        )}
                                    </Box>
                                ))}
                            </Box>
                        )}
                        <Divider />
                        <Box sx={{ display: 'flex', alignItems: 'center' }}>
                            <Typography variant="subtitle2" sx={{ flex: 1 }}>מהלך הפנייה ({d.events.length} אירועים)</Typography>
                            <FormControlLabel control={<Switch size="small" checked={showSystem} onChange={e => setShowSystem(e.target.checked)} />} label="שלבי מערכת" />
                        </Box>
                        <WaTimeline events={d.events} labels={labels} showSystem={showSystem} />
                        {canWrite && (
                            <Box sx={{ display: 'flex', gap: 1 }}>
                                <TextField size="small" fullWidth multiline maxRows={4} placeholder="הודעה ידנית ללקוח (וואטסאפ מאפשר טקסט חופשי עד 24 שעות מההודעה האחרונה של הלקוח)"
                                    value={msg} onChange={e => setMsg(e.target.value)} />
                                <Button variant="contained" disabled={!msg.trim() || busy} startIcon={<SendIcon />}
                                    onClick={() => act(async () => { await api.waMessage(d.id, msg.trim()); setMsg(''); }, 'ההודעה נשלחה')}>שליחה</Button>
                            </Box>
                        )}
                    </Box>
                )}
                <Dialog open={resolveOpen} onClose={() => setResolveOpen(false)} maxWidth="sm" fullWidth>
                    <DialogTitle>סימון הפנייה כטופלה</DialogTitle>
                    <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: '8px !important' }}>
                        <TextField label="מספר קריאה ב-Priority (אם נפתחה ידנית)" size="small" value={ticketNo} onChange={e => setTicketNo(e.target.value)} inputProps={{ dir: 'ltr' }} />
                        <TextField label="הערה" multiline minRows={3} value={note} onChange={e => setNote(e.target.value)} />
                        <Alert severity="info">הקבצים הזמניים של הפנייה יימחקו.</Alert>
                    </DialogContent>
                    <DialogActions>
                        <Button onClick={() => setResolveOpen(false)}>ביטול</Button>
                        <Button variant="contained" disabled={busy} onClick={() => d && act(async () => { await api.waResolve(d.id, note, ticketNo); setResolveOpen(false); }, 'הפנייה סומנה כטופלה')}>שמירה</Button>
                    </DialogActions>
                </Dialog>
            </Drawer>
        );
    };

export const WaDashboard: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [st, setSt] = useState<WaStatusOut | null>(null);
    const [rows, setRows] = useState<WaConversation[]>([]);
    const [labels, setLabels] = useState<Record<string, string>>({});
    const [filter, setFilter] = useState('');
    const [q, setQ] = useState('');
    const [days, setDays] = useState(7);
    const [sim, setSim] = useState<'all' | 'real' | 'sim'>('real');
    const [open, setOpen] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [errors, setErrors] = useState<WaEvent[] | null>(null);

    const load = useCallback(async () => {
        try {
            const [s, list] = await Promise.all([api.waStatus(), api.waConversations({ status: filter || undefined, q: q || undefined, days,
                simulated: sim === 'all' ? undefined : sim === 'sim' })]);
            setSt(s);
            setRows(list);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' }); } finally { setLoading(false); }
    }, [filter, q, days, sim, enqueueSnackbar]);
    useEffect(() => {
        load();
        const t = window.setInterval(load, 10000);
        return () => window.clearInterval(t);
    }, [load]);
    useEffect(() => {
        api.waGetSettings().then(s => setLabels(Object.fromEntries(s.catalog.messages.map(m => [m.key, m.label])))).catch(() => undefined);
    }, []);

    const sum = (o?: Record<string, number>, keys?: string[]) => Object.entries(o || {}).filter(([k]) => !keys || keys.includes(k)).reduce((a, [, v]) => a + v, 0);
    const columns: GridColDef<WaConversation>[] = useMemo(() => [
        { field: 'last_activity_at', headerName: 'פעילות אחרונה', width: 150, type: 'dateTime', valueGetter: (_v, r) => (r.last_activity_at ? new Date(r.last_activity_at) : null) },
        { field: 'status', headerName: 'סטטוס', width: 140, renderCell: p => <Chip size="small" label={p.row.status_label} color={STATUS_COLOR[p.row.status]} /> },
        { field: 'phone', headerName: 'טלפון', width: 130, renderCell: p => <bdi dir="ltr">{displayPhone(p.row.phone)}{p.row.simulated ? ' 🧪' : ''}</bdi> },
        { field: 'contact_name', headerName: 'איש קשר', flex: 1, minWidth: 140, valueGetter: (_v, r) => r.contact_name || r.profile_name || '' },
        { field: 'company', headerName: 'לקוח', flex: 1, minWidth: 140 },
        { field: 'ticket_no', headerName: 'קריאה', width: 120, renderCell: p => (p.row.ticket_no ? <b><bdi>{p.row.ticket_no}</bdi></b> : '') },
        { field: 'files', headerName: 'קבצים', width: 80, type: 'number', valueGetter: (_v, r) => r.files_accepted },
        { field: 'ref', headerName: 'מזהה', width: 90 },
        { field: 'error', headerName: 'הערה', flex: 1.4, minWidth: 180, valueGetter: (_v, r) => r.error || r.note || '' },
    ], []);

    const state = st?.state || {};
    const pollOk = state.last_poll_ok === '1';
    return (
        <Box>
            {st && !st.module_enabled && <Alert severity="warning" sx={{ mb: 2 }}>המודול כבוי (ניהול ← מודולים) — הודעות לא מטופלות.</Alert>}
            {st && st.module_enabled && !st.enabled && <Alert severity="info" sx={{ mb: 2 }}>הבוט כבוי בהגדרות. הסימולטור עובד גם כשהבוט כבוי.</Alert>}
            {st?.is_mock && <Alert severity="warning" sx={{ mb: 2 }}>מצב MOCK: Priority לא נקרא — אנשי קשר וקריאות הם לדוגמה בלבד.</Alert>}
            {st && (
                <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(3, 1fr)', lg: 'repeat(6, 1fr)' } }}>
                    <Stat label="חיבור" value={PROVIDER_LABEL[st.provider] || st.provider} tone={st.enabled ? 'success' : undefined}
                        hint={st.display_phone ? <bdi dir="ltr">{st.display_phone}</bdi> : st.enabled ? 'פעיל' : 'כבוי'} />
                    <Stat label={st.receive_mode === 'polling' ? 'משיכה אחרונה' : 'webhook אחרון'}
                        value={st.receive_mode === 'polling' ? fmtAgo(state.last_poll_at) : fmtAgo(state.last_webhook_at)}
                        tone={st.receive_mode === 'polling' && state.last_poll_at && !pollOk ? 'error' : undefined}
                        hint={state.last_error ? <Tooltip title={state.last_error}><span>⚠ {state.last_error.slice(0, 40)}</span></Tooltip> : state.last_webhook_note || ''} />
                    <Stat label="פניות פעילות" value={st.active} hint={st.pending_inbound ? `${st.pending_inbound} הודעות בתור` : 'התור ריק'} />
                    <Stat label="היום" value={sum(st.today)} hint={`${sum(st.today, ['done', 'resolved'])} קריאות נפתחו`} />
                    <Stat label="7 ימים" value={sum(st.week)} hint={`${sum(st.week, ['done', 'resolved'])} קריאות · ${sum(st.week, ['rejected_unknown'])} לא מזוהים`} />
                    <Stat label="שגיאות ב-24 שעות" value={st.errors_24h} tone={st.errors_24h ? 'error' : 'success'}
                        hint={st.errors_24h ? <Button size="small" sx={{ p: 0, minWidth: 0 }} onClick={() => api.waEvents({ errors: true, limit: 100 }).then(setErrors)}>להצגה</Button> : 'אין'} />
                </Box>
            )}
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                <ToggleButtonGroup size="small" exclusive value={filter} onChange={(_, v) => v !== null && setFilter(v)} sx={{ flexWrap: 'wrap' }}>
                    {FILTERS.map(([k, l]) => <ToggleButton key={k} value={k}>{l}{k === 'attention' && st ? ` (${sum(st.week, ['review', 'error'])})` : ''}</ToggleButton>)}
                </ToggleButtonGroup>
                <TextField size="small" placeholder="טלפון, שם, לקוח, קריאה או מזהה" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 240 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <TextField select size="small" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 120 }}>
                    {[1, 7, 30, 90, 365].map(d => <MenuItem key={d} value={d}>{d === 1 ? 'היום' : `${d} ימים`}</MenuItem>)}
                </TextField>
                <TextField select size="small" value={sim} onChange={e => setSim(e.target.value as 'all' | 'real' | 'sim')} sx={{ width: 140 }}>
                    <MenuItem value="real">פניות אמיתיות</MenuItem><MenuItem value="sim">סימולטור</MenuItem><MenuItem value="all">הכול</MenuItem>
                </TextField>
                <Box sx={{ flex: 1 }} />
                <Button startIcon={<RefreshIcon />} onClick={load}>רענון</Button>
            </Box>
            <Box sx={{ height: 'calc(100vh - 420px)', minHeight: 360 }}>
                <DataGrid rows={rows} columns={columns} loading={loading} density="compact" disableRowSelectionOnClick
                    onRowClick={p => setOpen(String(p.id))} localeText={heIL.components.MuiDataGrid.defaultProps.localeText}
                    getRowClassName={p => (['review', 'error'].includes(p.row.status) ? 'wa-attention' : '')}
                    sx={{ '& .wa-attention': { bgcolor: 'rgba(237,108,2,.08)' }, '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Box>
            <ConversationDrawer id={open} onClose={() => setOpen(null)} canWrite={canWrite} labels={labels} onChanged={load} />
            <Dialog open={!!errors} onClose={() => setErrors(null)} maxWidth="md" fullWidth>
                <DialogTitle>שגיאות אחרונות</DialogTitle>
                <DialogContent dividers>
                    <Table size="small"><TableBody>
                        {(errors || []).map(e => (
                            <TableRow key={e.id} hover sx={{ cursor: e.conversation_id ? 'pointer' : undefined }}
                                onClick={() => { if (e.conversation_id) { setErrors(null); setOpen(e.conversation_id); } }}>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtTime(e.created_at)}</TableCell>
                                <TableCell><bdi dir="ltr">{displayPhone(e.phone)}</bdi></TableCell>
                                <TableCell>{kindLabel(e.kind, labels)}</TableCell>
                                <TableCell>{e.text}</TableCell>
                            </TableRow>
                        ))}
                    </TableBody></Table>
                </DialogContent>
                <DialogActions><Button onClick={() => setErrors(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Box>
    );
};
