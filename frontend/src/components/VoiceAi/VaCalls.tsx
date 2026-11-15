/** «עוזר קולי» — the journal of the calls the assistant took: who, what it understood, the ticket; the card has the transcript, the recording and the timeline. */
import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Drawer, FormControlLabel, IconButton, InputAdornment, MenuItem, Paper, Switch, Table, TableBody, TableCell,
    TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Close as CloseIcon, PriorityHigh as UrgentIcon, Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { VaCallFull, VaCallRow, VaTicketStatus } from '../../types/voiceAi';
import { apiErrorText } from '../../utils/passwords';

const TICKET: Record<VaTicketStatus, { label: string; color: 'default' | 'success' | 'warning' | 'error' | 'info' }> = {
    pending: { label: 'בתהליך', color: 'info' }, created: { label: 'נפתחה קריאה', color: 'success' }, merged: { label: 'נוסף לקריאה', color: 'success' }, emailed: { label: 'נשלח במייל', color: 'success' },
    dry_run: { label: 'מצב בדיקה', color: 'warning' }, review: { label: 'לטיפול ידני', color: 'error' }, skipped: { label: 'אין בקשה', color: 'default' },
    failed: { label: 'נכשל', color: 'error' },
};
const STATUS: Record<string, string> = { routed: 'ממתין', active: 'בשיחה', done: 'הסתיימה', fallback: 'הועברה לשידורית', error: 'תקלה', abandoned: 'לא התחברה' };
const END: Record<string, string> = {
    done: 'העוזרת סיימה', caller_hangup: 'המתקשר ניתק', silence: 'שקט', limit: 'הגבלת אורך', message: 'הושארה הודעה', no_message: 'לא הושארה הודעה',
    error_message: 'תקלה — הושארה הודעה', error_shidurit: 'תקלה — לשידורית', caller_request: 'לבקשת המתקשר', no_request: 'אין בקשה', wrong_number: 'טעות במספר',
    not_cooperating: 'המתקשר לא שיתף פעולה',
};
const CTX: Record<string, string> = { day: 'יום', night: 'לילה', holiday: 'חג' };
const when = (v: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const dur = (s: number | null) => (s == null ? '—' : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`);

const TicketChip: React.FC<{ c: VaCallRow }> = ({ c }) => {
    const t = TICKET[c.ticket_status] || { label: c.ticket_status, color: 'default' as const };
    return <Chip size="small" color={t.color} variant={c.ticket_status === 'skipped' ? 'outlined' : 'filled'} label={c.ticket_no && ['created', 'merged'].includes(c.ticket_status) ? `${t.label} ${c.ticket_no}` : t.label} />;
};

export const VaCalls: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const [params, setParams] = useSearchParams();
    const [q, setQ] = useState('');
    const [ticket, setTicket] = useState('');
    const [urgent, setUrgent] = useState(false);
    const [days, setDays] = useState(30);
    const [rows, setRows] = useState<VaCallRow[]>([]);
    const [total, setTotal] = useState(0);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const open = params.get('call');
    const load = useCallback(async () => {
        setBusy(true);
        try { const r = await api.vaCalls({ q, ticket, urgent, days, limit: 200 }); setRows(r.items); setTotal(r.total); setError(''); }
        catch (e) { setError(apiErrorText(e, 'לא ניתן לטעון את השיחות')); } finally { setBusy(false); }
    }, [q, ticket, urgent, days]);
    useEffect(() => { load(); }, [load]);
    const show = (id: string | null) => { const p = new URLSearchParams(params); if (id) p.set('call', id); else p.delete('call'); setParams(p, { replace: true }); };
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" placeholder="מספר, שם, חברה, קריאה…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 260 }}
                    slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }, htmlInput: { 'data-testid': 'va-calls-q' } }} />
                <TextField select size="small" label="קריאה" value={ticket} onChange={e => setTicket(e.target.value)} sx={{ width: 190 }}>
                    <MenuItem value="">הכול</MenuItem>
                    <MenuItem value="attention">דורש טיפול</MenuItem>
                    {Object.entries(TICKET).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="תקופה" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 130 }}>
                    {[1, 7, 30, 90, 365].map(d => <MenuItem key={d} value={d}>{d === 1 ? 'יום' : `${d} ימים`}</MenuItem>)}
                </TextField>
                <FormControlLabel control={<Switch checked={urgent} onChange={e => setUrgent(e.target.checked)} />} label="רק דחופות" />
                <Box sx={{ flexGrow: 1 }} />
                <Typography variant="body2" color="text.secondary">{total} שיחות</Typography>
                <Button size="small" startIcon={busy ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={load} disabled={busy}>רענון</Button>
            </Box>
            {error && <Alert severity="error">{error}</Alert>}
            <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow>
                        <TableCell>מתי</TableCell><TableCell>מתקשר</TableCell><TableCell>חברה</TableCell><TableCell>מצב</TableCell><TableCell>הבעיה</TableCell>
                        <TableCell>קריאה</TableCell><TableCell>אורך</TableCell><TableCell>סיום</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {rows.map(c => (
                            <TableRow key={c.id} hover sx={{ cursor: 'pointer' }} onClick={() => show(c.id)} data-testid={`va-call-${c.id}`} selected={open === c.id}>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{when(c.started_at)}{c.source === 'sim' && <Chip size="small" label="בדיקה" sx={{ ms: 0.5 }} />}</TableCell>
                                <TableCell><Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                                    {c.urgent && <UrgentIcon color="error" fontSize="small" titleAccess="דחוף" />}
                                    <Box><Typography variant="body2">{c.name || '—'}</Typography><Typography variant="caption" dir="ltr" color="text.secondary">{c.caller || 'חסוי'}</Typography></Box>
                                </Box></TableCell>
                                <TableCell>{c.company_name || c.known?.company || '—'}</TableCell>
                                <TableCell><Chip size="small" variant="outlined" label={`${c.mode} · ${CTX[c.context] || c.context}`} /></TableCell>
                                <TableCell sx={{ maxWidth: 280 }}>{c.subject || '—'}</TableCell>
                                <TableCell>{c.status === 'done' ? <TicketChip c={c} /> : <Chip size="small" variant="outlined" label={STATUS[c.status] || c.status} />}</TableCell>
                                <TableCell>{dur(c.duration_s)}</TableCell>
                                <TableCell><Typography variant="caption">{END[c.end_reason || ''] || c.end_reason || ''}</Typography></TableCell>
                            </TableRow>
                        ))}
                        {!rows.length && !busy && <TableRow><TableCell colSpan={8}><Typography color="text.secondary" sx={{ py: 2, textAlign: 'center' }}>אין שיחות בתקופה הזאת</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
            <Drawer anchor="left" open={!!open} onClose={() => show(null)} slotProps={{ paper: { sx: { width: { xs: '100%', md: 640 } } } }}>
                {open && <CallCard key={open} id={open} canWrite={canWrite} onClose={() => show(null)} onChanged={load} />}
            </Drawer>
        </Box>
    );
};

const CallCard: React.FC<{ id: string; canWrite: boolean; onClose: () => void; onChanged: () => void }> = ({ id, canWrite, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [c, setC] = useState<VaCallFull | null>(null);
    const [error, setError] = useState('');
    const [audioUrl, setAudioUrl] = useState('');
    const [tick, setTick] = useState(0);
    const load = () => setTick(t => t + 1);
    useEffect(() => {
        let live = true;
        api.vaCall(id).then(r => { if (live) { setC(r); setError(''); } }).catch(e => { if (live) setError(apiErrorText(e, 'לא ניתן לטעון את השיחה')); });
        return () => { live = false; };
    }, [id, tick]);
    useEffect(() => () => { if (audioUrl) URL.revokeObjectURL(audioUrl); }, [audioUrl]);
    const listen = async () => {
        try { setAudioUrl(URL.createObjectURL(await api.vaCallAudio(id))); } catch (e) { enqueueSnackbar(apiErrorText(e, 'אין הקלטה'), { variant: 'error' }); }
    };
    const act = async (fn: () => Promise<unknown>, ok: string) => {
        try { await fn(); enqueueSnackbar(ok, { variant: 'success' }); load(); onChanged(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const f = c?.fields || {};
    return (
        <Box sx={{ p: 2, display: 'grid', gap: 2 }} data-testid="va-call-card">
            <Box sx={{ display: 'flex', alignItems: 'center' }}>
                <Typography variant="h6" fontWeight={700} sx={{ flexGrow: 1 }}>שיחה לעוזר הקולי</Typography>
                <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
            </Box>
            {error && <Alert severity="error">{error}</Alert>}
            {!c ? <CircularProgress size={24} /> : <>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    {c.status === 'done' ? <TicketChip c={c} /> : <Chip size="small" label={STATUS[c.status] || c.status} />}
                    {c.urgent && <Chip size="small" color="error" label="דחוף" />}
                    <Chip size="small" variant="outlined" label={`מצב ${c.mode} · ${CTX[c.context] || c.context}`} />
                    <Typography variant="body2" color="text.secondary">{when(c.started_at)} · {dur(c.duration_s)}</Typography>
                </Box>
                {c.ticket_error && <Alert severity="error">{c.ticket_error}</Alert>}
                {c.fallback_reason && <Alert severity="warning">תקלה בשיחה: {c.fallback_reason}</Alert>}
                {c.ack_at && <Alert severity="info">טופל ע״י {c.ack_by} · {when(c.ack_at)}</Alert>}
                <Paper variant="outlined" sx={{ p: 1.5, display: 'grid', gridTemplateColumns: '140px 1fr', rowGap: 0.5 }}>
                    {([['שם', f.caller_name || c.known?.name], ['חברה', f.company || c.known?.company], ['מספר', c.caller], ['לחזור ל', f.callback_number], ['מייל', f.email],
                        ['הבעיה', f.subject], ['פרטים', f.details], ['לקוח ב-Priority', c.contact?.custname ? `${c.contact.custname} · ${c.contact.custdes || ''} · ${c.contact.name || ''}` : '']] as [string, unknown][])
                        .filter(([, v]) => v).map(([k, v]) => <React.Fragment key={k}><Typography variant="body2" color="text.secondary">{k}</Typography><Typography variant="body2">{String(v)}</Typography></React.Fragment>)}
                    {c.can_company && c.company_id && <><Typography variant="body2" color="text.secondary">תיק לקוח</Typography>
                        <Link to={`/portfolio/${c.company_id}`}>{c.company_name}</Link></>}
                </Paper>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    {c.audio_seconds != null && (audioUrl ? <audio src={audioUrl} controls autoPlay style={{ width: '100%' }} data-testid="va-audio" />
                        : <Button variant="outlined" size="small" onClick={listen} data-testid="va-listen">האזנה להקלטה ({Math.round(c.audio_seconds)} שנ׳)</Button>)}
                    {canWrite && c.status === 'done' && ['failed', 'review', 'dry_run', 'skipped'].includes(c.ticket_status) &&
                        <Button size="small" variant="outlined" onClick={() => act(() => api.vaRetry(c.id), 'נשלח לפתיחה מחדש')} data-testid="va-retry">פתיחת קריאה מחדש</Button>}
                    {canWrite && !c.ack_at && (c.urgent || ['failed', 'review'].includes(c.ticket_status)) &&
                        <Button size="small" variant="contained" onClick={() => act(() => api.vaAck(c.id), 'סומן כטופל')} data-testid="va-ack">טופל</Button>}
                </Box>
                <Box>
                    <Typography fontWeight={700} sx={{ mb: 1 }}>השיחה</Typography>
                    <Box sx={{ display: 'grid', gap: 0.75 }} data-testid="va-transcript">
                        {c.transcript.map((t, i) => (
                            <Box key={i} sx={{ justifySelf: t.role === 'caller' ? 'start' : 'end', maxWidth: '85%', px: 1.5, py: 0.75, borderRadius: 2,
                                bgcolor: t.role === 'caller' ? 'action.hover' : 'primary.main', color: t.role === 'caller' ? 'text.primary' : 'primary.contrastText' }}>
                                <Typography variant="caption" sx={{ opacity: 0.75 }}>{t.role === 'caller' ? 'מתקשר' : 'עוזרת'}{t.t != null ? ` · ${t.t} שנ׳` : ''}</Typography>
                                <Typography variant="body2">{t.text}</Typography>
                            </Box>
                        ))}
                        {!c.transcript.length && <Typography variant="body2" color="text.secondary">אין תמליל</Typography>}
                    </Box>
                </Box>
                <Box>
                    <Typography fontWeight={700} sx={{ mb: 1 }}>מה קרה</Typography>
                    {c.events.map((e, i) => (
                        <Typography key={i} variant="body2" color={e.ok ? 'text.primary' : 'error.main'}>
                            {e.t != null ? `${e.t} שנ׳ · ` : `${new Date(e.at).toLocaleTimeString('he-IL')} · `}{e.text}
                        </Typography>
                    ))}
                    {c.metrics && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
                        {[c.metrics.stt_ms != null && `תמלול ${c.metrics.stt_ms} מ״ש`, c.metrics.tts_ms != null && `הקראה ${c.metrics.tts_ms} מ״ש`,
                            c.metrics.turns ? `${c.metrics.turns} תורות` : '', c.metrics.interrupted ? `${c.metrics.interrupted} התפרצויות` : '',
                            c.metrics.tokens_out ? `${c.metrics.tokens_in}/${c.metrics.tokens_out} טוקנים` : ''].filter(Boolean).join(' · ')}
                    </Typography>}
                </Box>
            </>}
        </Box>
    );
};
