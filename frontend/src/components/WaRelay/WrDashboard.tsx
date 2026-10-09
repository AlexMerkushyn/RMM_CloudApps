/**
 * «ערוצים ויומן» of «בוט טכנאים»: the bot's state, the requests / channels table with filters, and a drawer with the
 * whole life of a request (both sides of the chat and every step), its photos and «סגירת הערוץ».
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer,
    FormControlLabel, IconButton, InputAdornment, MenuItem, Switch, Table, TableBody, TableCell, TableRow, TextField, ToggleButton,
    ToggleButtonGroup, Typography,
} from '@mui/material';
import { Close as CloseIcon, LinkOff as CloseChannelIcon, Refresh as RefreshIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { WrEvent, WrSession, WrSessionDetail, WrStatusOut } from '../../types/waRelay';
import { apiErrorText } from '../../utils/passwords';
import { displayPhone, fmtAgo, fmtTime } from '../WhatsApp/waCommon';
import { WrTimeline } from './WrTimeline';
import { CLOSE_REASON, WR_ACTIVE, WR_STATUS_COLOR, wrKindLabel } from './wrCommon';

const FILTERS: [string, string][] = [['', 'הכול'], ['active', 'פעילים'], ['open', 'ערוץ פתוח'], ['waiting_tech', 'ממתינים לטכנאי'],
    ['closed', 'נסגרו'], ['declined', 'הטכנאי סירב'], ['no_answer', 'לא ענה'], ['cancelled', 'בוטלו'], ['error', 'תקלה']];
const FILE_STATUS: Record<string, string> = {
    stored: 'ממתין ל«סיימתי»', sent: 'הועבר', failed: 'ההעברה נכשלה', rejected_size: 'גדול מדי', rejected_limit: 'מעל המקסימום', discarded: 'לא הועבר',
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

const Photo: React.FC<{ sid: string; fid: string; name: string }> = ({ sid, fid, name }) => {
    const [url, setUrl] = useState<string | null>(null);
    useEffect(() => {
        let u: string | null = null;
        api.wrFileUrl(sid, fid).then(x => { u = x; setUrl(x); }).catch(() => setUrl(null));
        return () => { if (u) URL.revokeObjectURL(u); };
    }, [sid, fid]);
    return url ? <a href={url} target="_blank" rel="noreferrer"><img src={url} alt={name} style={{ width: 96, height: 96, objectFit: 'cover', borderRadius: 8 }} /></a> : null;
};

const SessionDrawer: React.FC<{ id: string | null; onClose: () => void; canWrite: boolean; labels: Record<string, string>; onChanged: () => void }> =
    ({ id, onClose, canWrite, labels, onChanged }) => {
        const { enqueueSnackbar } = useSnackbar();
        const [d, setD] = useState<WrSessionDetail | null>(null);
        const [showSystem, setShowSystem] = useState(true);
        const [busy, setBusy] = useState(false);
        const load = useCallback(() => {
            if (id) api.wrSession(id).then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' }));
        }, [id, enqueueSnackbar]);
        useEffect(() => { load(); }, [load]);
        const active = !!d && WR_ACTIVE.includes(d.status);
        useEffect(() => {
            if (!id || !active) return;
            const t = window.setInterval(load, 3000);
            return () => window.clearInterval(t);
        }, [id, active, load]);
        const shown = d && d.id === id ? d : null;

        return (
            <Drawer anchor="left" open={!!id} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 760 } } }}>
                {!shown ? <Box textAlign="center" py={8}><CircularProgress /></Box> : (
                    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 2 }} data-testid="wr-drawer">
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>
                                פנייה <bdi>{shown.ref}</bdi> · {shown.client_name || displayPhone(shown.client_phone)}{shown.tech_name ? ` ← ${shown.tech_name}` : ''}
                            </Typography>
                            <Chip label={shown.status_label} color={WR_STATUS_COLOR[shown.status]} />
                            <IconButton onClick={load} aria-label="רענון"><RefreshIcon /></IconButton>
                            <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                        </Box>
                        <Table size="small">
                            <TableBody>
                                {([
                                    ['לקוח', <><bdi dir="ltr">{displayPhone(shown.client_phone)}</bdi> {shown.client_name}</>, shown.simulated ? <Chip size="small" label="סימולטור" /> : null],
                                    ['טכנאי', shown.tech_name || '—', null],
                                    ['תמונות / הודעות שהועברו', `${shown.photos} תמונות`, `${shown.forwarded} הועברו`],
                                    ['התחלה / ערוץ נפתח', fmtTime(shown.started_at), shown.opened_at ? fmtTime(shown.opened_at) : '—'],
                                    ['פעילות אחרונה / סגירה', fmtTime(shown.last_activity_at), shown.closed_at ? `${fmtTime(shown.closed_at)} · ${CLOSE_REASON[shown.close_reason || ''] || shown.close_reason || ''}` : '—'],
                                ] as [string, React.ReactNode, React.ReactNode][]).map(([k, v, x]) => (
                                    <TableRow key={k}><TableCell sx={{ color: 'text.secondary', width: 190 }}>{k}</TableCell><TableCell>{v}</TableCell><TableCell sx={{ color: 'text.secondary' }}>{x}</TableCell></TableRow>
                                ))}
                            </TableBody>
                        </Table>
                        {canWrite && active && (
                            <Box>
                                <Button variant="outlined" color="warning" startIcon={<CloseChannelIcon />} disabled={busy} data-testid="wr-close"
                                    onClick={async () => {
                                        if (!window.confirm('לסגור את הפנייה? הלקוח והטכנאי יקבלו את הודעות הסגירה.')) return;
                                        setBusy(true);
                                        try { await api.wrCloseSession(shown.id); enqueueSnackbar('הסגירה נשלחה לעיבוד', { variant: 'success' }); window.setTimeout(() => { load(); onChanged(); }, 1500); }
                                        catch (e) { enqueueSnackbar(apiErrorText(e, 'הסגירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
                                    }}>סגירת הפנייה / הערוץ</Button>
                            </Box>
                        )}
                        {shown.files.length > 0 && (
                            <Box>
                                <Typography variant="subtitle2" sx={{ mb: 0.5 }}>תמונות וקבצים</Typography>
                                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                                    {shown.files.map(f => (
                                        <Box key={f.id} sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 0.5, width: 110 }}>
                                            {f.has_data && (f.mime || '').startsWith('image/') ? <Photo sid={shown.id} fid={f.id} name={f.filename} />
                                                : <Box sx={{ width: 96, height: 96, borderRadius: 2, bgcolor: 'action.hover', display: 'grid', placeItems: 'center', fontSize: 12, textAlign: 'center', p: 0.5 }}>{f.filename}</Box>}
                                            <Chip size="small" label={FILE_STATUS[f.status] || f.status} color={f.status === 'sent' ? 'success' : f.status === 'stored' ? 'info' : 'warning'} />
                                        </Box>
                                    ))}
                                </Box>
                                <Typography variant="caption" color="text.secondary">תוכן הקבצים נמחק מהפורטל אחרי ההעברה (אם האפשרות פעילה בהגדרות).</Typography>
                            </Box>
                        )}
                        <Divider />
                        <Box sx={{ display: 'flex', alignItems: 'center' }}>
                            <Typography variant="subtitle2" sx={{ flex: 1 }}>מהלך הפנייה ({shown.events.length} אירועים)</Typography>
                            <FormControlLabel control={<Switch size="small" checked={showSystem} onChange={e => setShowSystem(e.target.checked)} />} label="שלבי מערכת" />
                        </Box>
                        <WrTimeline events={shown.events} labels={labels} showSystem={showSystem} techName={shown.tech_name} clientName={shown.client_name} />
                    </Box>
                )}
            </Drawer>
        );
    };

export const WrDashboard: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [st, setSt] = useState<WrStatusOut | null>(null);
    const [rows, setRows] = useState<WrSession[]>([]);
    const [labels, setLabels] = useState<Record<string, string>>({});
    const [filter, setFilter] = useState('');
    const [q, setQ] = useState('');
    const [days, setDays] = useState(7);
    const [sim, setSim] = useState<'all' | 'real' | 'sim'>('real');
    const [open, setOpen] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [errors, setErrors] = useState<WrEvent[] | null>(null);

    const load = useCallback(async () => {
        try {
            const [s, list] = await Promise.all([api.wrStatus(), api.wrSessions({ status: filter || undefined, q: q || undefined, days,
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
        api.wrGetSettings().then(s => setLabels(Object.fromEntries(s.catalog.messages.map(m => [m.key, m.label])))).catch(() => undefined);
    }, []);

    const sum = (o?: Record<string, number>, keys?: string[]) => Object.entries(o || {}).filter(([k]) => !keys || keys.includes(k)).reduce((a, [, v]) => a + v, 0);
    const columns: GridColDef<WrSession>[] = useMemo(() => [
        { field: 'last_activity_at', headerName: 'פעילות אחרונה', width: 150, type: 'dateTime', valueGetter: (_v, r) => (r.last_activity_at ? new Date(r.last_activity_at) : null) },
        { field: 'status', headerName: 'סטטוס', width: 140, renderCell: p => <Chip size="small" label={p.row.status_label} color={WR_STATUS_COLOR[p.row.status]} /> },
        { field: 'client_phone', headerName: 'לקוח', width: 130, renderCell: p => <bdi dir="ltr">{displayPhone(p.row.client_phone)}{p.row.simulated ? ' 🧪' : ''}</bdi> },
        { field: 'client_name', headerName: 'שם', flex: 1, minWidth: 130 },
        { field: 'tech_name', headerName: 'טכנאי', flex: 1, minWidth: 120 },
        { field: 'photos', headerName: 'תמונות', width: 80, type: 'number' },
        { field: 'forwarded', headerName: 'הועברו', width: 80, type: 'number' },
        { field: 'close_reason', headerName: 'סיבת סגירה', flex: 1, minWidth: 150, valueGetter: (_v, r) => CLOSE_REASON[r.close_reason || ''] || r.close_reason || '' },
        { field: 'ref', headerName: 'מזהה', width: 90 },
    ], []);

    const state = st?.state || {};
    return (
        <Box>
            {st && !st.module_enabled && <Alert severity="warning" sx={{ mb: 2 }}>המודול כבוי (ניהול ← מודולים) — הודעות לא מטופלות.</Alert>}
            {st && st.module_enabled && !st.enabled && <Alert severity="info" sx={{ mb: 2 }}>הבוט כבוי בהגדרות. הסימולטור עובד גם כשהבוט כבוי.</Alert>}
            {st && (
                <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(3, 1fr)', lg: 'repeat(5, 1fr)' } }}>
                    <Stat label="חיבור" value={st.provider === 'meta' ? 'Meta Cloud API' : 'סימולטור'} tone={st.enabled ? 'success' : undefined}
                        hint={st.display_phone ? <bdi dir="ltr">{st.display_phone}</bdi> : st.enabled ? 'פעיל' : 'כבוי'} />
                    <Stat label="webhook אחרון" value={fmtAgo(state.last_webhook_at)} hint={state.last_error ? `⚠ ${state.last_error.slice(0, 40)}` : state.last_webhook_note || ''} />
                    <Stat label="טכנאים פעילים" value={st.technicians} tone={st.technicians ? undefined : 'warning'} hint={st.pending_inbound ? `${st.pending_inbound} הודעות בתור` : 'התור ריק'} />
                    <Stat label="7 ימים" value={sum(st.week)} hint={`${sum(st.week, ['open', 'collecting', 'closed'])} ערוצים נפתחו · ${sum(st.week, ['declined', 'no_answer'])} בלי טכנאי`} />
                    <Stat label="שגיאות ב-24 שעות" value={st.errors_24h} tone={st.errors_24h ? 'error' : 'success'}
                        hint={st.errors_24h ? <Button size="small" sx={{ p: 0, minWidth: 0 }} onClick={() => api.wrEvents({ errors: true, limit: 100 }).then(setErrors)}>להצגה</Button> : 'אין'} />
                </Box>
            )}
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                <ToggleButtonGroup size="small" exclusive value={filter} onChange={(_, v) => v !== null && setFilter(v)} sx={{ flexWrap: 'wrap' }}>
                    {FILTERS.map(([k, l]) => <ToggleButton key={k} value={k}>{l}</ToggleButton>)}
                </ToggleButtonGroup>
                <TextField size="small" placeholder="טלפון, שם, טכנאי או מזהה" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 220 }}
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
                    sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Box>
            <SessionDrawer id={open} onClose={() => setOpen(null)} canWrite={canWrite} labels={labels} onChanged={load} />
            <Dialog open={!!errors} onClose={() => setErrors(null)} maxWidth="md" fullWidth>
                <DialogTitle>שגיאות אחרונות</DialogTitle>
                <DialogContent dividers>
                    <Table size="small"><TableBody>
                        {(errors || []).map(e => (
                            <TableRow key={e.id} hover sx={{ cursor: e.session_id ? 'pointer' : undefined }}
                                onClick={() => { if (e.session_id) { setErrors(null); setOpen(e.session_id); } }}>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtTime(e.created_at)}</TableCell>
                                <TableCell><bdi dir="ltr">{displayPhone(e.phone)}</bdi></TableCell>
                                <TableCell>{wrKindLabel(e.kind, labels)}</TableCell>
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

