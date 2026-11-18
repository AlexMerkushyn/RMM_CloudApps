/**
 * «טלפוניה» → «שלוחות» (owner 2026-11-18): every internal number; a click opens what is connected to it — each registered device with all the
 * PBX tells (kind, brand / model / app and version, MAC, the computer's or phone's name, OS, IP and whether it is our address), the desk phones
 * of our MAC list and where the number registered from in the last 90 days. Read-only (routers/telephony_lines.py).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, IconButton, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import {
    Computer as DesktopIcon, DeviceUnknown as OtherIcon, KeyboardArrowDown as OpenIcon, KeyboardArrowUp as CloseIcon, PhoneAndroid as MobileIcon,
    Refresh as RefreshIcon, Phone as DeskIcon, Headset as SoftIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { TpLine, TpLineDevice, TpLines, TpWhere } from '../../types/telephony';

const when = (v: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');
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

const Row: React.FC<{ l: TpLine; open: boolean; onToggle: () => void }> = ({ l, open, onToggle }) => (
    <>
        <TableRow hover onClick={onToggle} sx={{ cursor: 'pointer', '& > td': { borderBottom: open ? 'unset' : undefined } }} data-testid={`tp-line-${l.ext}`}>
            <TableCell padding="checkbox"><IconButton size="small" aria-label={open ? 'סגירה' : 'פתיחה'}>{open ? <CloseIcon /> : <OpenIcon />}</IconButton></TableCell>
            <TableCell sx={{ fontWeight: 600 }}>{l.ext}</TableCell>
            <TableCell>{l.name || '—'}</TableCell>
            <TableCell>{l.user ? (l.user.full_name || l.user.username) : '—'}</TableCell>
            <TableCell>
                <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Chip size="small" color={l.registered ? 'success' : 'default'} label={l.registered ? `${l.registered} מחוברים` : 'לא מחובר'} />
                    {l.devices.map((d, i) => <Box key={i} component="span" sx={{ display: 'inline-flex', color: 'text.secondary' }} title={d.kind_label}>{ICON[d.kind]}</Box>)}
                </Box>
            </TableCell>
            <TableCell>{l.registered ? 'עכשיו' : (l.unregistered_since ? `מנותק מ-${when(l.unregistered_since)}` : when(l.last_registered_at))}</TableCell>
        </TableRow>
        <TableRow>
            <TableCell colSpan={6} sx={{ py: 0 }}>
                <Collapse in={open} unmountOnExit>
                    <Box sx={{ py: 1.5, display: 'grid', gap: 1.5 }} data-testid={`tp-line-detail-${l.ext}`}>
                        {l.devices.length
                            ? <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>{l.devices.map((d, i) => <Device key={i} d={d} />)}</Box>
                            : <Typography variant="body2" color="text.secondary">אין מכשיר רשום כרגע על המספר הזה.</Typography>}
                        {!!l.phones.length && <Box>
                            <Typography variant="subtitle2">טלפונים שולחניים ברשימה («טלפונים»)</Typography>
                            {l.phones.map(p => <Typography key={p.mac} variant="body2" sx={{ direction: 'ltr', textAlign: 'start' }}>
                                {p.mac_text}{p.model ? ` · ${p.model}` : ''}{p.note ? ` · ${p.note}` : ''} · איסוף הגדרות: {when(p.last_fetch)}</Typography>)}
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
                    </Box>
                </Collapse>
            </TableCell>
        </TableRow>
    </>
);

export const TpLinesPanel: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<TpLines | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [open, setOpen] = useState<Set<string>>(new Set());
    const [q, setQ] = useState('');
    const load = useCallback(async () => {
        setBusy(true);
        try { setData(await api.tpLines()); setError(''); }
        catch (e) { setError(apiErrorText(e, 'הטעינה נכשלה')); } finally { setBusy(false); }
    }, []);
    useEffect(() => { void load(); }, [load]);
    useEffect(() => { if (data?.stale && data.error) enqueueSnackbar(`המרכזייה לא ענתה — מוצג המצב האחרון שנשמר (${data.error})`, { variant: 'warning' }); }, [data, enqueueSnackbar]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!data) return <CircularProgress />;
    const needle = q.trim().toLowerCase();
    const lines = data.lines.filter(l => !needle || [l.ext, l.name, l.user?.full_name, l.user?.username, ...l.devices.flatMap(d => [d.ip, d.device_name, d.agent, d.mac])]
        .some(v => (v || '').toLowerCase().includes(needle)));
    const toggle = (ext: string) => setOpen(prev => { const n = new Set(prev); if (n.has(ext)) n.delete(ext); else n.add(ext); return n; });
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="tp-lines">
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                <TextField size="small" label="חיפוש (מספר, שם, IP, מכשיר)" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 300 }} />
                <Button size="small" variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={load} disabled={busy}>רענון</Button>
                <Button size="small" onClick={() => setOpen(open.size ? new Set() : new Set(lines.map(l => l.ext)))}>{open.size ? 'סגירת הכול' : 'פתיחת הכול'}</Button>
                <Typography variant="body2" color="text.secondary">{lines.length} מספרים · {lines.reduce((n, l) => n + l.registered, 0)} מכשירים מחוברים · {data.stale ? 'מצב שמור מ-' : 'נכון ל-'}{when(data.checked_at)}</Typography>
            </Box>
            {data.stale && <Alert severity="warning">המרכזייה לא ענתה — מוצג המצב האחרון שנשמר.</Alert>}
            <Typography variant="caption" color="text.secondary">
                המרכזייה מוסרת על כל מכשיר רק את כתובת ה-IP, את ה-User-Agent ואת משך הרישום; הדגם, הגרסה, ה-MAC, שם המכשיר ומערכת ההפעלה נקראים מתוך ה-User-Agent (Linphone שולח את שם המחשב או הטלפון, טלפון ALE את ה-MAC).
                «שלנו» — כתובת מ«הכתובות שלנו» (אבטחה) או שהמספרים שלנו נרשמו ממנה לאחרונה.
            </Typography>
            <Paper variant="outlined">
                <Table size="small">
                    <TableHead><TableRow><TableCell padding="checkbox" /><TableCell>מספר</TableCell><TableCell>שם במרכזייה</TableCell><TableCell>משתמש בפורטל</TableCell><TableCell>מכשירים</TableCell><TableCell>רשום</TableCell></TableRow></TableHead>
                    <TableBody>{lines.map(l => <Row key={l.ext} l={l} open={open.has(l.ext)} onToggle={() => toggle(l.ext)} />)}</TableBody>
                </Table>
            </Paper>
        </Box>
    );
};
