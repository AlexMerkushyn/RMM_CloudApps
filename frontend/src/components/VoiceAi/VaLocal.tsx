/**
 * «עוזר קולי» — speech on our own server and the owner's recordings (backend services/voice_ai/local_speech.py, routers/voice_ai.py /local, /prompts;
 * docs/asterisc/VOICE_AI.md §«Локальная речь»). Shown inside the module settings (VaSettings): `LocalModels` in «קול ובינה מלאכותית»,
 * `PromptRecorder` next to every fixed text in «תסריט וטקסטים».
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, Link, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import {
    CheckCircle as OkIcon, Delete as DeleteIcon, Download as DownloadIcon, FiberManualRecord as RecIcon, PlayArrow as PlayIcon, Stop as StopIcon,
    Upload as UploadIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { VaLocal, VaPrompt } from '../../types/voiceAi';
import { apiErrorText } from '../../utils/passwords';
import { toWav } from './wav';

const PURPOSE: Record<string, string> = {
    zipformer: 'תמלול בשיחה חיה (וגם הקלטות)',
    whisper: 'תמלול הקלטות בלבד — מדויק, איטי',
    noa: 'הקראה — הקול',
    renikud: 'הקראה — ניקוד והגייה (חלק מהקול)',
};
const FOR_DEFAULT = ['zipformer', 'noa', 'renikud'];

export const LocalModels: React.FC<{ ro: boolean; onChange: () => void }> = ({ ro, onChange }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [st, setSt] = useState<VaLocal | null>(null);
    const [busy, setBusy] = useState('');
    const wasRunning = useRef(false);
    const load = useCallback(async () => {
        try {
            const r = await api.vaLocal();
            setSt(r);
            const running = r.job?.state === 'running';
            if (wasRunning.current && !running) onChange();               // a download ended: the readiness / providers change
            wasRunning.current = running;
        } catch { /* the section shows nothing until it loads */ }
    }, [onChange]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => {
        if (st?.job?.state !== 'running') return;
        const t = window.setInterval(load, 2000);
        return () => window.clearInterval(t);
    }, [st?.job?.state, load]);
    if (!st) return <CircularProgress size={20} />;
    const running = st.job?.state === 'running';
    const libs = st.packs.every(p => p.libs);
    const missing = FOR_DEFAULT.filter(k => !st.packs.find(p => p.key === k)?.installed);
    const download = async (keys: string[]) => {
        setBusy('dl');
        try { await api.vaLocalDownload(keys); enqueueSnackbar('ההורדה התחילה — אפשר להמשיך לעבוד', { variant: 'info' }); await load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'ההורדה לא התחילה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const remove = async (key: string) => {
        setBusy(key);
        try { await api.vaLocalRemove(key); enqueueSnackbar('המודל נמחק מהשרת', { variant: 'success' }); await load(); onChange(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="va-local">
            {!libs && <Alert severity="warning">
                הספריות של הדיבור המקומי לא מותקנות בשרת. מריצים פעם אחת בשרת הפורטל: <Box component="code" dir="ltr">sudo bash scripts/install_voice_service.sh</Box>
            </Alert>}
            {libs && !st.service && <Alert severity="warning">שירות הקול (servicedesk-voice) לא פועל — המודלים המקומיים רצים בתוכו.</Alert>}
            {st.cpus < 8 && <Typography variant="body2" color="text.secondary">
                {`בשרת ${st.cpus} מעבדים. נמדד על 4 מעבדים: שיחה אחת — תמלול כ-0.4 שנ׳ והקראה כ-0.5 שנ׳; ארבע שיחות שמדברות באותו רגע — עד כ-2–3 שנ׳. ליותר משתי שיחות במקביל מומלצים 8 מעבדים.`}
            </Typography>}
            <Table size="small">
                <TableHead><TableRow>
                    <TableCell>מודל</TableCell><TableCell>בשביל מה</TableCell><TableCell>גודל</TableCell><TableCell>רישיון</TableCell><TableCell>מצב</TableCell><TableCell />
                </TableRow></TableHead>
                <TableBody>{st.packs.map(p => {
                    const now = running && st.job?.current === p.key;
                    return <TableRow key={p.key} data-testid={`va-pack-${p.key}`}>
                        <TableCell>{p.label}</TableCell>
                        <TableCell>{PURPOSE[p.key] || ''}</TableCell>
                        <TableCell dir="ltr">{p.mb >= 1000 ? `${(p.mb / 1000).toFixed(1)} GB` : `${p.mb} MB`}</TableCell>
                        <TableCell><Link href={p.source} target="_blank" rel="noopener noreferrer">{p.license}</Link> · {p.author}</TableCell>
                        <TableCell>
                            {now ? <Chip size="small" icon={<CircularProgress size={12} />} label={`מוריד ${st.job?.file ?? 0}/${st.job?.files ?? '?'}`} />
                                : p.installed ? <Chip size="small" color="success" icon={<OkIcon />} label="מותקן" />
                                    : <Chip size="small" variant="outlined" label="לא הורד" />}
                        </TableCell>
                        <TableCell>
                            {!ro && !p.installed && !running && <Button size="small" startIcon={<DownloadIcon />} disabled={!!busy || !libs}
                                onClick={() => download(p.key === 'noa' || p.key === 'renikud' ? ['noa', 'renikud'] : [p.key])}>הורדה</Button>}
                            {!ro && p.installed && !running && <Button size="small" color="error" startIcon={<DeleteIcon />} disabled={!!busy} onClick={() => remove(p.key)}>מחיקה</Button>}
                        </TableCell>
                    </TableRow>;
                })}</TableBody>
            </Table>
            <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                {!ro && missing.length > 0 && !running && <Button variant="outlined" startIcon={busy === 'dl' ? <CircularProgress size={14} /> : <DownloadIcon />}
                    disabled={!!busy || !libs} onClick={() => download(missing)} data-testid="va-local-download">הורדת התמלול המהיר והקול (כ-170 MB)</Button>}
                {st.disk_free_mb != null && <Typography variant="caption" color="text.secondary">{`פנוי בדיסק: ${(st.disk_free_mb / 1000).toFixed(1)} GB`}</Typography>}
                {st.engine && st.engine.loaded.length > 0 && <Typography variant="caption" color="text.secondary">{`בזיכרון של שירות הקול: ${st.engine.loaded.join(', ')}`}</Typography>}
            </Stack>
            {st.job?.state === 'error' && <Alert severity="error">{`ההורדה נכשלה: ${st.job.error || ''}`}</Alert>}
            {st.engine && Object.keys(st.engine.errors).length > 0 && <Alert severity="error">{`טעינת מודל נכשלה: ${Object.values(st.engine.errors).join('; ')}`}</Alert>}
        </Box>
    );
};

/** The owner's own voice for one fixed text: record from the microphone or upload a WAV; it plays instead of the synthesizer while the text stays the same. */
export const PromptRecorder: React.FC<{ item: VaPrompt; currentText: string; ro: boolean; onDone: (p: VaPrompt | null) => void }> = ({ item, currentText, ro, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rec, setRec] = useState<MediaRecorder | null>(null);
    const [busy, setBusy] = useState(false);
    const chunks = useRef<Blob[]>([]);
    const unsavedText = currentText.trim() !== item.text.trim();
    const save = async (file: Blob) => {
        setBusy(true);
        try { onDone(await api.vaPromptSave(item.key, file)); enqueueSnackbar('ההקלטה נשמרה — היא תושמע במקום ההקראה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שמירת ההקלטה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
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
                try { await save(await toWav(new Blob(chunks.current, { type: r.mimeType }))); } catch { enqueueSnackbar('לא ניתן לקרוא את ההקלטה', { variant: 'error' }); }
            };
            r.start();
            setRec(r);
        } catch { enqueueSnackbar('אין גישה למיקרופון', { variant: 'error' }); }
    };
    const upload = async (f: File | undefined) => {
        if (!f) return;
        try { await save(await toWav(f)); } catch { enqueueSnackbar('לא ניתן לקרוא את הקובץ', { variant: 'error' }); }
    };
    const play = async () => {
        try { new Audio(URL.createObjectURL(await api.vaPromptAudio(item.key))).play(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'אין הקלטה'), { variant: 'error' }); }
    };
    const remove = async () => {
        try { await api.vaPromptRemove(item.key); onDone(null); enqueueSnackbar('ההקלטה נמחקה — חוזרים להקראה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Stack direction="row" gap={0.5} alignItems="center" flexWrap="wrap" data-testid={`va-prompt-${item.key}`}>
            {item.recorded
                ? <Chip size="small" color={item.matches ? 'success' : 'warning'} variant={item.matches ? 'filled' : 'outlined'}
                    label={item.matches ? `הקלטה שלכם (${item.seconds} שנ׳)` : 'הטקסט שונה — ההקלטה לא בשימוש'} />
                : <Typography variant="caption" color="text.secondary">מוקרא אוטומטית</Typography>}
            {item.recorded && <Button size="small" startIcon={<PlayIcon />} onClick={play}>השמעה</Button>}
            {!ro && <>
                <Button size="small" color={rec ? 'error' : 'primary'} variant={rec ? 'contained' : 'text'} startIcon={busy ? <CircularProgress size={12} /> : rec ? <StopIcon /> : <RecIcon />}
                    onClick={record} disabled={busy || unsavedText} data-testid={`va-prompt-rec-${item.key}`}>{rec ? 'עצירה ושמירה' : 'הקלטה'}</Button>
                <Button size="small" component="label" startIcon={<UploadIcon />} disabled={busy || unsavedText}>העלאה
                    <input hidden type="file" accept="audio/*" onChange={e => { upload(e.target.files?.[0]); e.target.value = ''; }} /></Button>
                {item.recorded && <Button size="small" color="error" startIcon={<DeleteIcon />} onClick={remove}>מחיקה</Button>}
                {unsavedText && <Typography variant="caption" color="warning.dark">שמרו קודם את הטקסט, ואז הקליטו</Typography>}
            </>}
        </Stack>
    );
};
