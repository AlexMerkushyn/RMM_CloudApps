/**
 * «סימולטור» of «בוט טכנאים»: two phones side by side — a customer ("sim<phone>") and a technician (his simulator alias,
 * never his real number). Both go through the real flow; nothing is sent to WhatsApp. Buttons in the bot's messages
 * can be clicked like on the phone.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, IconButton, MenuItem, Paper, TextField, Tooltip, Typography } from '@mui/material';
import { AttachFile as AttachIcon, DeleteSweep as ClearIcon, RestartAlt as ResetIcon, Send as SendIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { WaEvent } from '../../types/whatsapp';
import type { WrEvent, WrSettings, WrTechnician } from '../../types/waRelay';
import { apiErrorText } from '../../utils/passwords';
import { WaTimeline } from '../WhatsApp/WaTimeline';

type Who = { phone?: string; technician_id?: string };

/** The bot's log rows as one phone sees them (WaTimeline): readable labels for passed messages, 📷 for files. */
const RELAY_LABELS: Record<string, string> = { 'relay:text': 'הועבר', 'relay:photo': 'תמונה שהועברה', 'relay:image': 'תמונה שהועברה', 'relay:document': 'מסמך שהועבר',
    'template:tech_consent': 'בקשה לטכנאי (תבנית Meta)', 'template:tech_consent_reminder': 'תזכורת לטכנאי (תבנית Meta)' };
const asPhone = (events: WrEvent[]): WaEvent[] => events.map(e => {
    const file = (e.details?.file as string) || (e.details?.media as Record<string, string> | undefined)?.filename;
    const text = file ? `📷 ${file}${e.text ? `\n${e.text}` : ''}` : e.text;
    const kind = e.kind.startsWith('relay:') || e.kind.startsWith('template:') ? `message:${e.kind}` : e.kind;
    return { ...e, kind, text, conversation_id: e.session_id } as unknown as WaEvent;
});

const Phone: React.FC<{ who: Who | null; title: string; color: string; header: React.ReactNode; quick: string[]; labels: Record<string, string>; testid: string; empty: string }> =
    ({ who, title, color, header, quick, labels, testid, empty }) => {
        const { enqueueSnackbar } = useSnackbar();
        const [events, setEvents] = useState<WrEvent[]>([]);
        const [text, setText] = useState('');
        const [busy, setBusy] = useState(false);
        const [since, setSince] = useState(0);
        const last = useRef(0);
        const fileRef = useRef<HTMLInputElement>(null);
        const endRef = useRef<HTMLDivElement>(null);
        const key = who ? JSON.stringify(who) : '';

        const poll = useCallback(async () => {
            if (!who) return;
            try {
                const r = await api.wrSimThread(who, last.current);
                if (r.events.length) {
                    last.current = r.events[r.events.length - 1].id;
                    setEvents(ev => [...ev, ...r.events.filter(e => e.id > since)]);
                }
            } catch { /* next round */ }
            // eslint-disable-next-line react-hooks/exhaustive-deps
        }, [key, since]);
        useEffect(() => {
            last.current = 0;
            setEvents([]);
            poll();
            const t = window.setInterval(poll, 1500);
            return () => window.clearInterval(t);
            // eslint-disable-next-line react-hooks/exhaustive-deps
        }, [key, since]);
        useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }); }, [events.length]);

        const send = async (t?: string, file?: File) => {
            const body = t ?? text;
            if (!who || (!body.trim() && !file)) return;
            setBusy(true);
            try {
                await api.wrSimSend(who, body.trim() || undefined, file);
                if (t === undefined) setText('');
                window.setTimeout(poll, 700);
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
        };

        return (
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'hidden', display: 'flex', flexDirection: 'column' }} data-testid={testid}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, p: 1.25, bgcolor: color, color: '#fff', flexWrap: 'wrap' }}>
                    <Typography fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>
                    {header}
                    <Tooltip title="ניקוי התצוגה (היומן נשמר)"><IconButton sx={{ color: '#fff' }} aria-label={`ניקוי — ${title}`} onClick={() => setSince(last.current)}><ClearIcon /></IconButton></Tooltip>
                </Box>
                <Box sx={{ height: 'calc(100vh - 470px)', minHeight: 300, overflow: 'auto' }}>
                    {!who ? <Alert severity="info" sx={{ m: 2 }}>{empty}</Alert>
                        : <><WaTimeline events={asPhone(events)} labels={{ ...labels, ...RELAY_LABELS }} onButton={id => { if (!busy) send(id); }} /><div ref={endRef} /></>}
                </Box>
                <Box sx={{ display: 'flex', gap: 0.75, p: 1, flexWrap: 'wrap', borderTop: 1, borderColor: 'divider' }}>
                    {quick.filter(Boolean).map(w => <Chip key={w} label={w} onClick={() => send(w)} disabled={!who || busy} clickable color="success" variant="outlined" />)}
                </Box>
                <Box sx={{ display: 'flex', gap: 1, p: 1, pt: 0 }}>
                    <IconButton aria-label={`צירוף תמונה — ${title}`} disabled={!who || busy} onClick={() => fileRef.current?.click()}><AttachIcon /></IconButton>
                    <input ref={fileRef} type="file" hidden data-testid={`${testid}-file`} onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) send('', f); }} />
                    <TextField size="small" fullWidth multiline maxRows={4} placeholder="הודעה" value={text} onChange={e => setText(e.target.value)}
                        inputProps={{ 'data-testid': `${testid}-text` }} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }} />
                    <Button variant="contained" color="success" onClick={() => send()} disabled={!who || busy || !text.trim()} startIcon={<SendIcon />} data-testid={`${testid}-send`}>שליחה</Button>
                </Box>
            </Paper>
        );
    };

const STORE = 'wr-sim-phone';

export const WrSimulator: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [settings, setSettings] = useState<WrSettings | null>(null);
    const [techs, setTechs] = useState<WrTechnician[]>([]);
    const [phone, setPhone] = useState(() => { try { return localStorage.getItem(STORE) || ''; } catch { return ''; } });
    const [tech, setTech] = useState('');
    useEffect(() => {
        api.wrGetSettings().then(setSettings).catch(() => undefined);
        api.wrTechnicians().then(t => { setTechs(t); setTech(x => x || t.find(y => y.active)?.id || ''); }).catch(() => undefined);
    }, []);
    const clean = phone.replace(/[\s-]/g, '');
    const valid = /^0?\d{9,12}$/.test(clean);
    useEffect(() => { if (valid) { try { localStorage.setItem(STORE, phone); } catch { /* private mode */ } } }, [phone, valid]);
    const labels = Object.fromEntries((settings?.catalog.messages || []).map(m => [m.key, m.label]));
    const c = settings?.flow.commands;
    const white = { width: 170, bgcolor: '#fff', borderRadius: 1 };

    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1.5, flexWrap: 'wrap' }}>
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1, minWidth: 260 }}>
                    כל ההודעות עוברות את התהליך האמיתי, אבל שום דבר לא נשלח לוואטסאפ — גם לא למספר האמיתי של הטכנאי.
                    הטיימרים (תזכורת לטכנאי, «לסגור את הערוץ?») פועלים כמו באמת — את הזמנים מקצרים בהגדרות.
                </Typography>
                <Button size="small" startIcon={<ResetIcon />} onClick={() => api.wrSimReset().then(r => enqueueSnackbar(`נסגרו ${r.closed} פניות של הסימולטור`, { variant: 'success' }))}>
                    איפוס פניות הסימולטור
                </Button>
            </Box>
            {techs.length === 0 && <Alert severity="warning" sx={{ mb: 1.5 }}>אין טכנאים — הוסיפו טכנאים בהגדרות (ניהול ← מודולים ← בוט טכנאים).</Alert>}
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, alignItems: 'start' }}>
                <Phone who={valid ? { phone: clean } : null} title="הלקוח" color="#075e54" testid="wr-sim-client" labels={labels}
                    quick={c ? [c.finish[0], c.cancel[0]] : []} empty="הזינו מספר טלפון כלשהו של לקוח לדוגמה."
                    header={<TextField size="small" value={phone} onChange={e => setPhone(e.target.value)} placeholder="0501234567"
                        inputProps={{ dir: 'ltr', 'data-testid': 'wr-sim-phone', 'aria-label': 'מספר הלקוח' }} sx={white} />} />
                <Phone who={tech ? { technician_id: tech } : null} title="הטכנאי" color="#1565c0" testid="wr-sim-tech" labels={labels}
                    quick={c ? [c.yes[0], c.no[0], c.close[0]] : []} empty="בחרו טכנאי."
                    header={<TextField select size="small" value={tech} onChange={e => setTech(e.target.value)} sx={white}
                        inputProps={{ 'aria-label': 'טכנאי', 'data-testid': 'wr-sim-tech-select' }}>
                        {techs.map(t => <MenuItem key={t.id} value={t.id}>{t.display_name}{!t.active ? ' (לא פעיל)' : !t.available ? ' (לא זמין)' : ''}</MenuItem>)}
                    </TextField>} />
            </Box>
        </Box>
    );
};
