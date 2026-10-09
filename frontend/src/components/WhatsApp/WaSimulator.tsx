/**
 * «סימולטור»: chat "as" a phone number through the real flow (and Priority, unless MOCK); the bot's answers are
 * written to the log only — nothing is sent to WhatsApp. The request shows in «פניות» with 🧪.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, FormControlLabel, IconButton, Paper, Switch, TextField, Tooltip, Typography } from '@mui/material';
import { AttachFile as AttachIcon, DeleteSweep as ClearIcon, Send as SendIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { WaEvent, WaSettings } from '../../types/whatsapp';
import { apiErrorText } from '../../utils/passwords';
import { WaTimeline } from './WaTimeline';

const STORE = 'wa-sim-phone';

export const WaSimulator: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [phone, setPhone] = useState(() => { try { return localStorage.getItem(STORE) || ''; } catch { return ''; } });
    const [text, setText] = useState('');
    const [events, setEvents] = useState<WaEvent[]>([]);
    const [pending, setPending] = useState(0);
    const [busy, setBusy] = useState(false);
    const [showSystem, setShowSystem] = useState(true);
    const [settings, setSettings] = useState<WaSettings | null>(null);
    const [since, setSince] = useState(0);
    const lastId = useRef(0);
    const fileRef = useRef<HTMLInputElement>(null);
    const endRef = useRef<HTMLDivElement>(null);
    const valid = /^0?\d{9,12}$/.test(phone.replace(/[\s-]/g, '')) || /^972\d{8,9}$/.test(phone.replace(/[\s-]/g, ''));

    useEffect(() => { api.waGetSettings().then(setSettings).catch(() => undefined); }, []);
    const poll = useCallback(async () => {
        if (!valid) return;
        try {
            const r = await api.waSimThread(phone.replace(/[\s-]/g, ''), lastId.current);
            if (r.events.length) {
                lastId.current = r.events[r.events.length - 1].id;
                setEvents(ev => [...ev, ...r.events.filter(e => e.id > since)]);
            }
            setPending(r.pending);
        } catch { /* next round */ }
    }, [phone, valid, since]);
    useEffect(() => {
        lastId.current = 0;
        setEvents([]);
        poll();
        const t = window.setInterval(poll, 1500);
        return () => window.clearInterval(t);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [phone, since]);
    useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }); }, [events.length]);

    const send = async (t?: string, file?: File) => {
        const body = t ?? text;
        if (!valid || (!body.trim() && !file)) return;
        setBusy(true);
        try {
            try { localStorage.setItem(STORE, phone); } catch { /* private mode */ }
            await api.waSimSend(phone.replace(/[\s-]/g, ''), body.trim() || undefined, file);
            if (t === undefined) setText('');
            window.setTimeout(poll, 600);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };

    const flow = settings?.flow;
    const labels = Object.fromEntries((settings?.catalog.messages || []).map(m => [m.key, m.label]));
    const quick = flow ? [flow.start.keywords[0], flow.commands.finish[0], flow.commands.cancel[0]] : [];
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '2fr 1fr' }, alignItems: 'start' }}>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'hidden' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 1.5, bgcolor: '#075e54', color: '#fff', flexWrap: 'wrap' }}>
                    <Typography fontWeight={700} sx={{ flex: 1 }}>{settings?.bot_name || 'בוט קריאות שירות'}</Typography>
                    <TextField size="small" label="מספר הלקוח" value={phone} onChange={e => setPhone(e.target.value)} placeholder="0501234567"
                        inputProps={{ dir: 'ltr', 'data-testid': 'sim-phone' }}
                        sx={{ width: 180, bgcolor: '#fff', borderRadius: 1, '& .MuiInputLabel-root': { color: '#555' } }} />
                    <Tooltip title="ניקוי התצוגה (היומן נשמר)">
                        <IconButton sx={{ color: '#fff' }} aria-label="ניקוי התצוגה" onClick={() => { setSince(lastId.current); }}><ClearIcon /></IconButton>
                    </Tooltip>
                </Box>
                <Box sx={{ height: 'calc(100vh - 430px)', minHeight: 320, overflow: 'auto' }}>
                    {!valid ? <Alert severity="info" sx={{ m: 2 }}>הזינו מספר טלפון של איש קשר ב-Priority כדי לדמות פנייה ממנו.</Alert>
                        : <><WaTimeline events={events} labels={labels} showSystem={showSystem} onButton={id => { if (!busy) send(id); }} /><div ref={endRef} /></>}
                </Box>
                <Box sx={{ display: 'flex', gap: 0.75, p: 1, flexWrap: 'wrap', borderTop: 1, borderColor: 'divider' }}>
                    {quick.map(w => <Chip key={w} label={w} onClick={() => send(w)} disabled={!valid || busy} clickable color="success" variant="outlined" />)}
                    {pending > 0 && <Chip icon={<CircularProgress size={12} />} label={`${pending} בעיבוד`} size="small" />}
                    <Box sx={{ flex: 1 }} />
                    <FormControlLabel control={<Switch size="small" checked={showSystem} onChange={e => setShowSystem(e.target.checked)} />} label="שלבי מערכת" />
                </Box>
                <Box sx={{ display: 'flex', gap: 1, p: 1, pt: 0 }}>
                    <IconButton aria-label="צירוף קובץ" disabled={!valid || busy} onClick={() => fileRef.current?.click()}><AttachIcon /></IconButton>
                    <input ref={fileRef} type="file" hidden data-testid="sim-file" onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) send('', f); }} />
                    <TextField size="small" fullWidth multiline maxRows={4} placeholder="הודעה" value={text} onChange={e => setText(e.target.value)}
                        inputProps={{ 'data-testid': 'sim-text' }}
                        onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }} />
                    <Button variant="contained" color="success" onClick={() => send()} disabled={!valid || busy || !text.trim()} startIcon={<SendIcon />}
                        data-testid="sim-send">שליחה</Button>
                </Box>
            </Paper>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2 }}>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>איך זה עובד</Typography>
                <Typography variant="body2" sx={{ mb: 1 }}>
                    ההודעות עוברות את כל התהליך האמיתי: זיהוי ב-Priority, בדיקת קריאות פתוחות, איסוף ופתיחת קריאה.
                    התשובות של הבוט רק נרשמות ביומן — שום דבר לא נשלח לוואטסאפ.
                </Typography>
                {settings?.is_mock_mode
                    ? <Alert severity="warning">מצב MOCK פעיל: Priority לא נקרא, הקריאה תהיה מספר לדוגמה.</Alert>
                    : <Alert severity="error">מצב LIVE: «{flow?.commands.finish[0]}» יפתח קריאה אמיתית ב-Priority.</Alert>}
                {flow && (
                    <Box sx={{ mt: 1.5, fontSize: 14, lineHeight: 1.9 }}>
                        <div>פתיחה: {flow.start.mode === 'any' ? 'כל הודעה' : flow.start.keywords.map(k => <Chip key={k} size="small" label={k} sx={{ mx: 0.25 }} />)}</div>
                        <div>סיום: {flow.commands.finish.map(k => <Chip key={k} size="small" label={k} sx={{ mx: 0.25 }} />)}</div>
                        <div>ביטול: {flow.commands.cancel.map(k => <Chip key={k} size="small" label={k} sx={{ mx: 0.25 }} />)}</div>
                        <div>קבצים: עד {flow.files.max_files}, עד {flow.files.max_mb}MB</div>
                        <div>מגבלה: {flow.limit.enabled ? `${flow.limit.max_open} קריאות פתוחות היום` : 'כבויה'}</div>
                    </Box>
                )}
            </Paper>
        </Box>
    );
};
