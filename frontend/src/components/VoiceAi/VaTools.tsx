/**
 * «עוזר קולי» tools: the simulator (type what a caller says — the same scenario and Claude as a real call, nothing is opened in Priority)
 * and the voice test (hear a text, compare the speech-to-text providers on one recording — stage 0 of the plan).
 */
import React, { useEffect, useRef, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, FormControlLabel, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, ToggleButton,
    ToggleButtonGroup, Typography,
} from '@mui/material';
import { FiberManualRecord as RecIcon, PlayArrow as PlayIcon, Send as SendIcon, Stop as StopIcon, Upload as UploadIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { VaExtract, VaSttResult } from '../../types/voiceAi';
import { apiErrorText } from '../../utils/passwords';

interface Line { who: 'caller' | 'assistant' | 'tool'; text: string }

export const VaSimulator: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [mode, setMode] = useState<'C' | 'D'>('C');
    const [name, setName] = useState('');
    const [company, setCompany] = useState('');
    const [lines, setLines] = useState<Line[]>([]);
    const [history, setHistory] = useState<unknown[]>([]);
    const [text, setText] = useState('');
    const [busy, setBusy] = useState(false);
    const [ended, setEnded] = useState(false);
    const [extract, setExtract] = useState<VaExtract | null>(null);
    const start = async () => {
        setBusy(true);
        try {
            const r = await api.vaSimStart({ mode, name, company });
            setLines([{ who: 'assistant', text: r.greeting }]); setHistory([]); setEnded(false); setExtract(null);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const send = async () => {
        const t = text.trim();
        if (!t) return;
        setBusy(true);
        setLines(l => [...l, { who: 'caller', text: t }]);
        setText('');
        try {
            if (mode === 'D') {
                const r = await api.vaSimExtract(t);
                setExtract(r);
                setLines(l => [...l, { who: 'tool', text: `Claude קרא את ההודעה תוך ${r.ms} מ״ש` }]);
                setEnded(true);
            } else {
                const r = await api.vaSimulate({ text: t, history, name, company, caller: '0501234567' });
                setHistory(r.history);
                setLines(l => [...l, ...r.replies.map(x => ({ who: 'assistant' as const, text: x })),
                    ...r.tools.map(x => ({ who: 'tool' as const, text: x.name === 'open_ticket' ? `פתיחת קריאה: ${JSON.stringify(x.input, null, 0)}` : `סיום שיחה (${String(x.input.reason)})` })),
                    { who: 'tool' as const, text: `${r.ms} מ״ש` }]);
                if (r.end) setEnded(true);
            }
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'Claude לא ענה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 2, maxWidth: 900 }}>
            <Alert severity="info">כותבים מה שהמתקשר היה אומר. אותו תסריט, אותם טקסטים ואותו Claude כמו בשיחה אמיתית — בלי קול, ובלי לפתוח קריאה ב-Priority.</Alert>
            <Stack direction="row" gap={1.5} flexWrap="wrap" alignItems="center">
                <ToggleButtonGroup size="small" exclusive value={mode} onChange={(_e, v) => v && setMode(v)}>
                    <ToggleButton value="C" data-testid="va-sim-C">C — שיחה חיה</ToggleButton>
                    <ToggleButton value="D" data-testid="va-sim-D">D — הודעה</ToggleButton>
                </ToggleButtonGroup>
                {mode === 'C' && <>
                    <TextField size="small" label="מתקשר מזוהה — שם" value={name} onChange={e => setName(e.target.value)} />
                    <TextField size="small" label="חברה" value={company} onChange={e => setCompany(e.target.value)} />
                </>}
                <Button variant="contained" onClick={start} disabled={busy} data-testid="va-sim-start">{lines.length ? 'התחלה מחדש' : 'התחלה'}</Button>
            </Stack>
            {lines.length > 0 && <Paper variant="outlined" sx={{ p: 1.5, display: 'grid', gap: 0.75 }} data-testid="va-sim-lines">
                {lines.map((l, i) => l.who === 'tool'
                    ? <Typography key={i} variant="caption" color="text.secondary" sx={{ justifySelf: 'center' }}>{l.text}</Typography>
                    : <Box key={i} sx={{ justifySelf: l.who === 'caller' ? 'start' : 'end', maxWidth: '85%', px: 1.5, py: 0.75, borderRadius: 2,
                        bgcolor: l.who === 'caller' ? 'action.hover' : 'primary.main', color: l.who === 'caller' ? 'text.primary' : 'primary.contrastText' }}>
                        <Typography variant="body2">{l.text}</Typography></Box>)}
                {busy && <CircularProgress size={18} sx={{ justifySelf: 'end' }} />}
            </Paper>}
            {lines.length > 0 && !ended && <Box component="form" onSubmit={e => { e.preventDefault(); send(); }} sx={{ display: 'flex', gap: 1 }}>
                <TextField fullWidth size="small" multiline={mode === 'D'} minRows={mode === 'D' ? 3 : 1} value={text} onChange={e => setText(e.target.value)} autoFocus
                    placeholder={mode === 'D' ? 'ההודעה שהמתקשר השאיר, כמו שהתמלול היה כותב אותה' : 'מה המתקשר אומר'} slotProps={{ htmlInput: { 'data-testid': 'va-sim-input' } }} />
                <Button type="submit" variant="contained" disabled={busy || !text.trim()} startIcon={<SendIcon />} data-testid="va-sim-send">שליחה</Button>
            </Box>}
            {ended && <Alert severity="success">השיחה הסתיימה. «התחלה מחדש» לשיחה נוספת.</Alert>}
            {extract && <Paper variant="outlined" sx={{ p: 1.5 }} data-testid="va-sim-fields">
                <Typography fontWeight={700} sx={{ mb: 1 }}>{extract.fields.has_request ? 'הקריאה שהייתה נפתחת' : 'לא נמצאה בקשה — לא הייתה נפתחת קריאה'}</Typography>
                {Object.entries(extract.fields).map(([k, v]) => <Typography key={k} variant="body2"><b>{k}</b>: {String(v)}</Typography>)}
            </Paper>}
        </Box>
    );
};

/** Browser recording → 16 kHz mono 16-bit WAV (what the test endpoint takes). */
async function toWav(blob: Blob): Promise<Blob> {
    const ctx = new AudioContext();
    const buf = await ctx.decodeAudioData(await blob.arrayBuffer());
    await ctx.close();
    const rate = 16000;
    const off = new OfflineAudioContext(1, Math.ceil(buf.duration * rate), rate);
    const src = off.createBufferSource();
    src.buffer = buf;
    src.connect(off.destination);
    src.start();
    const out = (await off.startRendering()).getChannelData(0);
    const data = new DataView(new ArrayBuffer(44 + out.length * 2));
    const str = (o: number, s: string) => { for (let i = 0; i < s.length; i++) data.setUint8(o + i, s.charCodeAt(i)); };
    str(0, 'RIFF'); data.setUint32(4, 36 + out.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ');
    data.setUint32(16, 16, true); data.setUint16(20, 1, true); data.setUint16(22, 1, true); data.setUint32(24, rate, true);
    data.setUint32(28, rate * 2, true); data.setUint16(32, 2, true); data.setUint16(34, 16, true); str(36, 'data'); data.setUint32(40, out.length * 2, true);
    for (let i = 0; i < out.length; i++) data.setInt16(44 + i * 2, Math.max(-1, Math.min(1, out[i])) * 0x7fff, true);
    return new Blob([data], { type: 'audio/wav' });
}

export const VaVoiceTest: React.FC<{ providers: Record<string, { label: string }> | null; secrets: Record<string, boolean> | null; sttSecret: Record<string, string> }> = ({ providers, secrets, sttSecret }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [say, setSay] = useState('שלום, הגעתם לקומפיוסנטר. אני העוזרת הווירטואלית.');
    const [busy, setBusy] = useState('');
    const [rec, setRec] = useState<MediaRecorder | null>(null);
    const [clip, setClip] = useState<Blob | null>(null);
    const [chosen, setChosen] = useState<string[]>([]);
    const [results, setResults] = useState<{ seconds: number; results: VaSttResult[] } | null>(null);
    const chunks = useRef<Blob[]>([]);
    useEffect(() => { if (providers && !chosen.length) setChosen(Object.keys(providers).filter(p => secrets?.[sttSecret[p]])); }, [providers, secrets, sttSecret, chosen.length]);
    const hear = async () => {
        setBusy('tts');
        try { const r = await api.vaTestTts(say); new Audio(URL.createObjectURL(r.blob)).play(); enqueueSnackbar(`הוכן תוך ${r.ms} מ״ש`, { variant: 'info' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'ההקראה נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const record = async () => {
        if (rec) { rec.stop(); return; }
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            const r = new MediaRecorder(stream);
            chunks.current = [];
            r.ondataavailable = e => chunks.current.push(e.data);
            r.onstop = async () => {
                stream.getTracks().forEach(t => t.stop());
                setRec(null);
                try { setClip(await toWav(new Blob(chunks.current, { type: r.mimeType }))); } catch { enqueueSnackbar('לא ניתן לקרוא את ההקלטה', { variant: 'error' }); }
            };
            r.start();
            setRec(r);
        } catch { enqueueSnackbar('אין גישה למיקרופון', { variant: 'error' }); }
    };
    const upload = (f: File | undefined) => { if (f) setClip(f); };
    const compare = async () => {
        if (!clip) return;
        setBusy('stt');
        try { setResults(await api.vaTestStt(clip, chosen)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'התמלול נכשל'), { variant: 'error' }); } finally { setBusy(''); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 2, maxWidth: 900 }}>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={700}>הקראה — איך העוזרת נשמעת בטלפון</Typography>
                <TextField multiline minRows={2} value={say} onChange={e => setSay(e.target.value)} slotProps={{ htmlInput: { 'data-testid': 'va-say' } }} />
                <Box><Button variant="outlined" startIcon={busy === 'tts' ? <CircularProgress size={14} /> : <PlayIcon />} onClick={hear} disabled={!!busy || !say.trim()} data-testid="va-say-go">השמעה</Button></Box>
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={700}>תמלול — השוואת ספקים על אותה הקלטה</Typography>
                <Typography variant="body2" color="text.secondary">מקליטים משפט כמו של לקוח (שם, חברה, בעיה, מספר טלפון) או מעלים WAV, ובודקים כל ספק שיש לו מפתח. ההקלטה מומרת ל-8kHz — כמו בטלפון.</Typography>
                <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
                    <Button variant={rec ? 'contained' : 'outlined'} color={rec ? 'error' : 'primary'} startIcon={rec ? <StopIcon /> : <RecIcon />} onClick={record} data-testid="va-rec">
                        {rec ? 'עצירה' : 'הקלטה מהמיקרופון'}</Button>
                    <Button component="label" variant="outlined" startIcon={<UploadIcon />}>העלאת WAV<input hidden type="file" accept=".wav,audio/wav" onChange={e => upload(e.target.files?.[0])} /></Button>
                    {clip && <Chip label={`הקלטה מוכנה (${Math.round(clip.size / 1024)} KB)`} onDelete={() => setClip(null)} />}
                </Stack>
                {providers && <Stack direction="row" gap={1} flexWrap="wrap">
                    {Object.entries(providers).map(([k, v]) => <FormControlLabel key={k} label={v.label} disabled={!secrets?.[sttSecret[k]]}
                        control={<Checkbox checked={chosen.includes(k)} onChange={e => setChosen(e.target.checked ? [...chosen, k] : chosen.filter(x => x !== k))} />} />)}
                </Stack>}
                <Box><Button variant="contained" onClick={compare} disabled={!clip || !chosen.length || !!busy} startIcon={busy === 'stt' ? <CircularProgress size={14} /> : undefined} data-testid="va-stt-go">תמלול</Button></Box>
                {results && <Table size="small">
                    <TableHead><TableRow><TableCell>ספק</TableCell><TableCell>מה נשמע</TableCell><TableCell>זמן</TableCell></TableRow></TableHead>
                    <TableBody>{results.results.map(r => <TableRow key={r.provider}>
                        <TableCell>{r.label}</TableCell>
                        <TableCell>{r.ok ? (r.text || <i>ריק</i>) : <Typography color="error.main" variant="body2">{r.error}</Typography>}</TableCell>
                        <TableCell>{r.ms != null ? `${r.ms} מ״ש` : '—'}</TableCell>
                    </TableRow>)}</TableBody>
                </Table>}
            </Paper>
        </Box>
    );
};
