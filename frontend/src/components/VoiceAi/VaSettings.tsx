/**
 * «עוזר קולי» settings in «ניהול» → «מודולים ואינטגרציות» (docs/MODULES_HUB.md, docs/asterisc/VOICE_AI.md). One panel, five sections (the tabs of
 * the module): mode and hours, voice and AI (keys, providers), script and texts, tickets and alerts, the PBX connection. Keys are write-only.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControl, FormControlLabel, InputLabel, MenuItem,
    Paper, Radio, RadioGroup, Select, Slider, Stack, Switch, TextField, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material';
import { CheckCircle as OkIcon, ContentCopy as CopyIcon, ErrorOutline as MissingIcon, PlayArrow as PlayIcon, Restore as RestoreIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { VaPronounce } from './VaPronounce';
import { VaSteps } from './VaSteps';
import { api } from '../../api/client';
import type { VaConfig, VaPrompt, VaSettings } from '../../types/voiceAi';
import { apiErrorText } from '../../utils/passwords';
import { LocalModels, PromptRecorder } from './VaLocal';
import { ClaudeSpend, CreditChip } from './VaCredit';
import { VaCosts } from './VaCosts';

export type VaSection = 'mode' | 'voice' | 'script' | 'tickets' | 'pbx';

const SECRET_LABELS: Record<string, string> = {
    anthropic: 'Anthropic (Claude) — חובה', google: 'Google Cloud (תמלול / הקראה)', openai: 'OpenAI (תמלול / הקראה)', azure: 'Microsoft Azure Speech', elevenlabs: 'ElevenLabs',
    vapi: 'Vapi.ai (Private key) — רק אם בוחרים Vapi',
};

const Section: React.FC<{ title: string; hint?: React.ReactNode; children: React.ReactNode }> = ({ title, hint, children }) => (
    <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
        <Box>
            <Typography fontWeight={700}>{title}</Typography>
            {hint && <Typography variant="body2" color="text.secondary">{hint}</Typography>}
        </Box>
        {children}
    </Paper>
);

const Num: React.FC<{ label: string; value: number; onChange: (v: number) => void; disabled?: boolean; helper?: string; testid?: string }> = ({ label, value, onChange, disabled, helper, testid }) => (
    <TextField size="small" type="number" label={label} value={value} disabled={disabled} helperText={helper} onChange={e => onChange(Number(e.target.value))}
        slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': testid } }} sx={{ width: 220 }} />
);

const Copy: React.FC<{ text: string; label?: string }> = ({ text, label }) => {
    const { enqueueSnackbar } = useSnackbar();
    return <Button size="small" startIcon={<CopyIcon />} onClick={() => { navigator.clipboard.writeText(text).then(() => enqueueSnackbar('הועתק', { variant: 'success' })); }}>{label || 'העתקה'}</Button>;
};

export const ReadinessList: React.FC<{ items: { key: string; label: string; ok: boolean }[] }> = ({ items }) => (
    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }} data-testid="va-readiness">
        {items.map(r => <Chip key={r.key} size="small" variant={r.ok ? 'filled' : 'outlined'} color={r.ok ? 'success' : 'warning'}
            icon={r.ok ? <OkIcon /> : <MissingIcon />} label={r.label} />)}
    </Box>
);

export const VaSettingsPanel: React.FC<{ canWrite: boolean; section: VaSection }> = ({ canWrite, section }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<VaSettings | null>(null);
    const [cfg, setCfg] = useState<VaConfig | null>(null);
    const [mode, setMode] = useState<'D' | 'C'>('D');
    const [ips, setIps] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const load = useCallback(async () => {
        try {
            const r = await api.vaSettings();
            setS(r); setCfg(r.config); setMode(r.mode); setIps(r.allowed_ips.join(', ')); setError('');
        } catch (e) { setError(apiErrorText(e, 'לא ניתן לטעון את ההגדרות')); }
    }, []);
    useEffect(() => { load(); }, [load]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!s || !cfg) return <CircularProgress size={24} />;
    const ro = !canWrite;
    const set = <K extends keyof VaConfig>(k: K, v: VaConfig[K]) => setCfg({ ...cfg, [k]: v });
    const save = async () => {
        setBusy(true);
        try {
            const r = await api.vaSaveSettings({ mode, config: cfg, allowed_ips: ips.split(/[,\s]+/).map(x => x.trim()).filter(Boolean) });
            setS(r); setCfg(r.config); setMode(r.mode); setIps(r.allowed_ips.join(', '));
            enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const saveBar = canWrite && section !== 'pbx' && (
        <Box><Button variant="contained" onClick={save} disabled={busy} data-testid="va-save">{busy ? <CircularProgress size={18} /> : 'שמירה'}</Button></Box>
    );
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid={`va-settings-${section}`}>
            {section === 'mode' && <ModeSection s={s} cfg={cfg} set={set} mode={mode} setMode={setMode} ro={ro} />}
            {section === 'voice' && <VoiceSection s={s} cfg={cfg} set={set} ro={ro} onSecret={load} />}
            {section === 'script' && <ScriptSection s={s} cfg={cfg} set={set} ro={ro} />}
            {section === 'tickets' && <TicketsSection s={s} cfg={cfg} set={set} ro={ro} />}
            {section === 'pbx' && <PbxSection s={s} ips={ips} setIps={setIps} ro={ro} onSave={save} busy={busy} onToken={load} />}
            {saveBar}
        </Box>
    );
};

type SetFn = <K extends keyof VaConfig>(k: K, v: VaConfig[K]) => void;

const ModeSection: React.FC<{ s: VaSettings; cfg: VaConfig; set: SetFn; mode: 'D' | 'C'; setMode: (m: 'D' | 'C') => void; ro: boolean }> = ({ s, cfg, set, mode, setMode, ro }) => (
    <>
        <Section title="מה חסר כדי להפעיל" hint="ההפעלה עצמה — במתג בדף «עוזר קולי». כבוי = כל שיחה הולכת לשידורית בדיוק כמו קודם.">
            <ReadinessList items={s.readiness} />
        </Section>
        <Section title="אופן המענה" hint="אפשר לעבור בין המצבים בכל רגע — השיחה הבאה כבר תיענה במצב החדש.">
            <RadioGroup value={mode} onChange={e => setMode(e.target.value as 'D' | 'C')}>
                <FormControlLabel value="D" disabled={ro} control={<Radio slotProps={{ input: { 'data-testid': 'va-mode-D' } as never }} />} label={<Box>
                    <Typography fontWeight={600}>D — הודעה קולית ← קריאה</Typography>
                    <Typography variant="body2" color="text.secondary">«אחרי הצליל, אמרו את שמכם, החברה והבעיה». אחרי השיחה הבינה המלאכותית קוראת את ההודעה ופותחת קריאה. פשוט ואמין, בלי דיאלוג.</Typography>
                </Box>} />
                <FormControlLabel value="C" disabled={ro} control={<Radio slotProps={{ input: { 'data-testid': 'va-mode-C' } as never }} />} label={<Box>
                    <Typography fontWeight={600}>C — שיחה חיה עם העוזרת</Typography>
                    <Typography variant="body2" color="text.secondary">העוזרת שואלת שם וחברה (או מזהה את המתקשר לפי המספר), את הבעיה, מספר לחזרה, מסכמת ופותחת קריאה. אפשר להתפרץ לדבריה.</Typography>
                </Box>} />
            </RadioGroup>
        </Section>
        <Section title="מתי העוזר עונה" hint="המרכזייה מעבירה לעוזר רק שיחות שהיו הולכות לשידורית. שעה שלא מסומנת — שידורית כרגיל.">
            <FormControlLabel control={<Switch checked={cfg.contexts.day} disabled={ro} onChange={e => set('contexts', { ...cfg.contexts, day: e.target.checked })} />}
                label="ביום — כשאף אחד לא ענה (מזכירה 15 שניות ← כולם 15 שניות)" />
            <FormControlLabel control={<Switch checked={cfg.contexts.night} disabled={ro} onChange={e => set('contexts', { ...cfg.contexts, night: e.target.checked })} />}
                label="בלילה (מחוץ לשעות הפעילות)" />
            <FormControlLabel control={<Switch checked={cfg.contexts.holiday} disabled={ro} onChange={e => set('contexts', { ...cfg.contexts, holiday: e.target.checked })} />}
                label="בחגים" />
            <Typography variant="caption" color="text.secondary">לילה וחגים עובדים רק אחרי שסוכן המרכזייה חיבר גם את המסלולים האלה לעוזר (המשימה בלשונית «חיבור למרכזייה»).</Typography>
        </Section>
        <Section title="תקלה באמצע שיחה חיה (C)" hint="אם התמלול, ההקראה או Claude לא עונים באמצע השיחה.">
            <RadioGroup value={cfg.on_error} onChange={e => set('on_error', e.target.value as VaConfig['on_error'])}>
                <FormControlLabel value="record" disabled={ro} control={<Radio />} label="לעבור להודעה קולית (D) — המתקשר משאיר הודעה ונפתחת קריאה" />
                <FormControlLabel value="shidurit" disabled={ro} control={<Radio />} label="להעביר לשידורית" />
            </RadioGroup>
            <Num label="שיחות במקביל (מעבר לזה — שידורית)" value={cfg.max_calls} disabled={ro} onChange={v => set('max_calls', v)} />
        </Section>
    </>
);

const SecretRow: React.FC<{ name: string; isSet: boolean; ro: boolean; onDone: () => void; extra?: React.ReactNode }> = ({ name, isSet, ro, onDone, extra }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [v, setV] = useState('');
    const go = async (value: string | null) => {
        try { await api.vaSecret(name, value); setV(''); enqueueSnackbar(value ? 'המפתח נשמר' : 'המפתח נמחק', { variant: 'success' }); onDone(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
            <Typography sx={{ width: 260 }}>{SECRET_LABELS[name]}</Typography>
            <Chip size="small" color={isSet ? 'success' : 'default'} variant={isSet ? 'filled' : 'outlined'} label={isSet ? 'מוגדר' : 'לא מוגדר'} />
            {isSet && extra}
            {!ro && <>
                <TextField size="small" type="password" autoComplete="new-password" placeholder={isSet ? 'מפתח חדש במקום הקיים' : 'הדביקו את המפתח'} value={v} onChange={e => setV(e.target.value)}
                    slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': `va-secret-${name}` } }} sx={{ width: 300 }} />
                <Button size="small" variant="outlined" disabled={!v.trim()} onClick={() => go(v)} data-testid={`va-secret-save-${name}`}>שמירה</Button>
                {isSet && <Button size="small" color="error" onClick={() => go(null)}>מחיקה</Button>}
            </>}
        </Box>
    );
};

const VoiceSection: React.FC<{ s: VaSettings; cfg: VaConfig; set: SetFn; ro: boolean; onSecret: () => void }> = ({ s, cfg, set, ro, onSecret }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [testing, setTesting] = useState('');
    const [spendTick, setSpendTick] = useState(0);
    const stt = s.catalog.stt[cfg.stt.provider];
    const tts = s.catalog.tts[cfg.tts.provider];
    const hear = async () => {
        setTesting('tts');
        try {
            const r = await api.vaTestTts(cfg.texts.intro);
            new Audio(URL.createObjectURL(r.blob)).play();
            enqueueSnackbar(`ההקראה הוכנה ב-${r.ms} מ״ש (נשמע כמו בטלפון — 8kHz). ההגדרות שנבדקו — השמורות.`, { variant: 'info' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההקראה נכשלה'), { variant: 'error' }); } finally { setTesting(''); }
    };
    const vapiTest = async () => {
        setTesting('vapi');
        try { const r = await api.vaTestVapi(); enqueueSnackbar(`Vapi ענה תוך ${r.ms} מ״ש — המפתח תקין`, { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'Vapi לא ענה'), { variant: 'error' }); } finally { setTesting(''); }
    };
    const va = cfg.vapi;
    const vcat = s.catalog.vapi;
    const setVa = (k: keyof VaConfig['vapi'], v: unknown) => {
        const next = { ...va, [k]: v } as VaConfig['vapi'];
        if (k === 'voice') next.voice_id = vcat.voices[String(v)]?.voices[0] || '';
        set('vapi', next);
    };
    const vvoice = vcat.voices[va.voice];
    const customVoice = !!vvoice?.custom && !vvoice.voices.includes(va.voice_id);
    const tune = (k: keyof VaConfig['vapi'], label: string, step: number, fmt: (n: number) => string = n => n.toFixed(2)) => {
        const [, lo, hi] = vcat.tuning[k] || [0, 0, 1];
        const val = Number(va[k]);
        return <Box sx={{ width: 260 }} key={k}>
            <Typography variant="caption">{label}: <b>{fmt(val)}</b></Typography>
            <Slider size="small" min={lo} max={hi} step={step} value={val} disabled={ro} onChange={(_e, v) => setVa(k, v as number)} data-testid={`va-vapi-${k}`} />
        </Box>;
    };
    const ping = async () => {
        setTesting('llm');
        try { const r = await api.vaTestLlm(); enqueueSnackbar(`Claude ענה תוך ${r.ms} מ״ש (${r.model}): ${r.text}`, { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'Claude לא ענה'), { variant: 'error' }); }
        finally { setTesting(''); setSpendTick(t => t + 1); onSecret(); }          // the check marks the credit state: show it
    };
    return (
        <>
            <Section title="מפתחות API" hint="נשמרים מוצפנים ולעולם לא מוצגים. צריך מפתח של Claude ומפתח לספק התמלול ולספק ההקראה שנבחרו (אפשר אותו ספק לשניהם). «השרת שלנו» לא צריך מפתח.">
                {Object.keys(SECRET_LABELS).map(k => <SecretRow key={k} name={k} isSet={!!s.secrets[k]} ro={ro} onDone={onSecret}
                    extra={k === 'anthropic' ? <CreditChip credit={s.credit} /> : undefined} />)}
            </Section>
            <Section title="Claude — הבינה המלאכותית" hint="Haiku עונה הכי מהר (חשוב בשיחה חיה); Opus הכי מדויק. «מאמץ» נמוך = תשובה מהירה יותר.">
                <Stack direction="row" gap={2} flexWrap="wrap">
                    <FormControl size="small" sx={{ minWidth: 260 }}><InputLabel>שיחה חיה (C)</InputLabel>
                        <Select label="שיחה חיה (C)" value={cfg.llm.model_live} disabled={ro} onChange={e => set('llm', { ...cfg.llm, model_live: e.target.value })} data-testid="va-model-live">
                            {Object.entries(s.catalog.models).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
                        </Select></FormControl>
                    <FormControl size="small" sx={{ minWidth: 140 }}><InputLabel>מאמץ</InputLabel>
                        <Select label="מאמץ" value={cfg.llm.effort_live} disabled={ro} onChange={e => set('llm', { ...cfg.llm, effort_live: e.target.value })}>
                            {s.catalog.efforts.map(x => <MenuItem key={x} value={x}>{({ low: 'נמוך', medium: 'בינוני', high: 'גבוה' } as Record<string, string>)[x] || x}</MenuItem>)}
                        </Select></FormControl>
                    <FormControl size="small" sx={{ minWidth: 260 }}><InputLabel>קריאת הודעות (D) ומילוי שדות</InputLabel>
                        <Select label="קריאת הודעות (D) ומילוי שדות" value={cfg.llm.model_extract} disabled={ro} onChange={e => set('llm', { ...cfg.llm, model_extract: e.target.value })}>
                            {Object.entries(s.catalog.models).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
                        </Select></FormControl>
                </Stack>
                {!ro && <Box><Button size="small" variant="outlined" onClick={ping} disabled={!!testing || !s.secrets.anthropic} startIcon={testing === 'llm' ? <CircularProgress size={14} /> : undefined} data-testid="va-test-llm">בדיקת Claude</Button></Box>}
            </Section>
            {s.secrets.anthropic && <Section title="קרדיט והוצאות על Claude" hint="האם יש כסף בחשבון Anthropic, וכמה העוזר הוציא — לפי המחירון.">
                <ClaudeSpend tick={spendTick} />
            </Section>}
            <Section title="תמלול (דיבור ← טקסט)" hint="איכות העברית שונה בין הספקים — השוו על הקלטות אמיתיות בדף «עוזר קולי» ← «בדיקת קול».">
                <Stack direction="row" gap={2} flexWrap="wrap">
                    <FormControl size="small" sx={{ minWidth: 260 }}><InputLabel>ספק</InputLabel>
                        <Select label="ספק" value={cfg.stt.provider} disabled={ro} data-testid="va-stt-provider"
                            onChange={e => set('stt', { ...cfg.stt, provider: e.target.value, model: s.catalog.stt[e.target.value].models?.[0] || '' })}>
                            {Object.entries(s.catalog.stt).filter(([, v]) => !v.long_only).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                        </Select></FormControl>
                    {(stt.models || []).length > 1 && <FormControl size="small" sx={{ minWidth: 200 }}><InputLabel>מודל</InputLabel>
                        <Select label="מודל" value={cfg.stt.model} disabled={ro} onChange={e => set('stt', { ...cfg.stt, model: e.target.value })}>
                            {(stt.models || []).map(m => <MenuItem key={m} value={m} dir="ltr">{m}</MenuItem>)}
                        </Select></FormControl>}
                    <FormControl size="small" sx={{ minWidth: 340 }}><InputLabel>תמלול הקלטות (הודעות D)</InputLabel>
                        <Select label="תמלול הקלטות (הודעות D)" value={cfg.stt.provider_long} disabled={ro} data-testid="va-stt-long"
                            onChange={e => set('stt', { ...cfg.stt, provider_long: e.target.value })}>
                            <MenuItem value="same">כמו בשיחה</MenuItem>
                            {Object.entries(s.catalog.stt).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                        </Select></FormControl>
                </Stack>
                <Typography variant="caption" color="text.secondary">ההקלטות מתומללות אחרי השיחה, ברקע — שם אפשר ספק איטי ומדויק יותר (למשל Whisper בשרת שלנו).</Typography>
            </Section>
            <Section title="הקראה (טקסט ← דיבור)" hint="קול נשי (העוזרת מדברת בלשון נקבה).">
                <Stack direction="row" gap={2} flexWrap="wrap" alignItems="center">
                    <FormControl size="small" sx={{ minWidth: 260 }}><InputLabel>ספק</InputLabel>
                        <Select label="ספק" value={cfg.tts.provider} disabled={ro} data-testid="va-tts-provider"
                            onChange={e => set('tts', { ...cfg.tts, provider: e.target.value, voice: s.catalog.tts[e.target.value].voices?.[0] || '', model: s.catalog.tts[e.target.value].models?.[0] || '' })}>
                            {Object.entries(s.catalog.tts).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                        </Select></FormControl>
                    {(tts.voices || []).length > 0
                        ? <FormControl size="small" sx={{ minWidth: 200 }}><InputLabel>קול</InputLabel>
                            <Select label="קול" value={cfg.tts.voice} disabled={ro} onChange={e => set('tts', { ...cfg.tts, voice: e.target.value })}>
                                {(tts.voices || []).map(v => <MenuItem key={v} value={v} dir="ltr">{v}</MenuItem>)}
                            </Select></FormControl>
                        : <TextField size="small" label="מזהה קול (Voice ID)" value={cfg.tts.voice} disabled={ro} onChange={e => set('tts', { ...cfg.tts, voice: e.target.value })} slotProps={{ htmlInput: { dir: 'ltr' } }} />}
                    {(tts.models || []).length > 0 && <FormControl size="small" sx={{ minWidth: 180 }}><InputLabel>מודל</InputLabel>
                        <Select label="מודל" value={cfg.tts.model} disabled={ro} onChange={e => set('tts', { ...cfg.tts, model: e.target.value })}>
                            {(tts.models || []).map(m => <MenuItem key={m} value={m} dir="ltr">{m}</MenuItem>)}
                        </Select></FormControl>}
                    <Box sx={{ width: 220 }}>
                        <Typography variant="caption">מהירות דיבור: {cfg.tts.speed.toFixed(2)}</Typography>
                        <Slider size="small" min={0.7} max={1.4} step={0.05} value={cfg.tts.speed} disabled={ro} onChange={(_e, v) => set('tts', { ...cfg.tts, speed: v as number })} />
                    </Box>
                    {!ro && <Button size="small" variant="outlined" startIcon={testing === 'tts' ? <CircularProgress size={14} /> : <PlayIcon />} onClick={hear} disabled={!!testing} data-testid="va-hear">
                        השמעת הפתיח</Button>}
                </Stack>
                {(cfg.stt.provider === 'azure' || cfg.tts.provider === 'azure') && (
                    <TextField size="small" label="אזור Azure" value={cfg.azure_region} disabled={ro} onChange={e => set('azure_region', e.target.value)} sx={{ width: 220 }}
                        helperText="למשל westeurope" slotProps={{ htmlInput: { dir: 'ltr' } }} />)}
                <Typography variant="caption" color="text.secondary">«השמעת הפתיח» משתמשת בהגדרות השמורות — שמרו קודם אם שיניתם ספק או קול.</Typography>
                {cfg.tts.provider === 'local' && <Typography variant="caption" color="text.secondary">
                    הקול בשרת שלנו קורא רק אותיות עבריות: מספרים וראשי תיבות באנגלית (VPN) מוקראים אות אחר אות, ו-Claude מקבל הנחיה לכתוב הכול בעברית.</Typography>}
            </Section>
            <Section title="מי מנהל את השיחה החיה (מצב C)" hint="«הפורטל» — התמלול, Claude וההקראה שנבחרו כאן. «Vapi.ai» — שירות חיצוני שמנהל את כל השיחה (תמלול, מודל AI — Claude, OpenAI, Gemini או Grok — וקול); הקול עובר אליו מהשרת שלנו, והמרכזייה לא משתנה. מצב D (הודעה) תמיד דרך הפורטל.">
                <FormControl size="small" sx={{ width: 320 }}><InputLabel>שיחה חיה</InputLabel>
                    <Select label="שיחה חיה" value={cfg.engine} disabled={ro} onChange={e => set('engine', e.target.value as VaConfig['engine'])} data-testid="va-engine">
                        <MenuItem value="portal">הפורטל (הספקים שנבחרו למטה)</MenuItem>
                        <MenuItem value="vapi">Vapi.ai</MenuItem>
                    </Select></FormControl>
                {cfg.engine === 'vapi' && <>
                    <Stack direction="row" gap={2} flexWrap="wrap">
                        <FormControl size="small" sx={{ minWidth: 260 }}><InputLabel>מודל AI ב-Vapi</InputLabel>
                            <Select label="מודל AI ב-Vapi" value={va.model} disabled={ro} onChange={e => setVa('model', e.target.value)} data-testid="va-vapi-model">
                                {Object.entries(vcat.models).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
                            </Select></FormControl>
                        <FormControl size="small" sx={{ minWidth: 240 }}><InputLabel>תמלול ב-Vapi</InputLabel>
                            <Select label="תמלול ב-Vapi" value={va.transcriber} disabled={ro} onChange={e => setVa('transcriber', e.target.value)} data-testid="va-vapi-transcriber">
                                {Object.entries(vcat.transcribers).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
                            </Select></FormControl>
                        <FormControl size="small" sx={{ minWidth: 240 }}><InputLabel>קול ב-Vapi</InputLabel>
                            <Select label="קול ב-Vapi" value={va.voice} disabled={ro} onChange={e => setVa('voice', e.target.value)} data-testid="va-vapi-voice">
                                {Object.entries(vcat.voices).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                            </Select></FormControl>
                        {!!vvoice?.voices.length && <FormControl size="small" sx={{ minWidth: 200 }}><InputLabel>קול</InputLabel>
                            <Select label="קול" value={customVoice ? '__custom' : va.voice_id} disabled={ro} data-testid="va-vapi-voice-id"
                                onChange={e => setVa('voice_id', e.target.value === '__custom' ? '' : e.target.value)}>
                                {vvoice.voices.map(v => <MenuItem key={v} value={v}>{vvoice.labels?.[v] || v}</MenuItem>)}
                                {vvoice.custom && <MenuItem value="__custom">מזהה אחר מהספרייה שלכם…</MenuItem>}
                            </Select></FormControl>}
                        {customVoice && <TextField size="small" label="מזהה הקול (Voice ID)" value={va.voice_id} disabled={ro} onChange={e => setVa('voice_id', e.target.value)}
                            slotProps={{ htmlInput: { dir: 'ltr' } }} helperText="ElevenLabs → Voices → הקול → Copy voice ID" />}
                    </Stack>
                    <Typography variant="subtitle2" sx={{ mt: 1 }}>קול וקצב השיחה</Typography>
                    <Stack direction="row" gap={3} flexWrap="wrap" data-testid="va-vapi-tuning">
                        {tune('speed', 'מהירות הדיבור', 0.05)}
                        {tune('wait_s', 'השהיה לפני שהעוזרת עונה (שניות)', 0.1, n => n.toFixed(1))}
                        {tune('end_pause_s', 'המתנה כשהמתקשר עוצר באמצע משפט (שניות)', 0.1, n => n.toFixed(1))}
                        {tune('interrupt_words', 'מילים שצריך לומר כדי לקטוע את העוזרת', 1, n => n === 0 ? 'כל צליל' : String(n))}
                        {tune('temperature', 'גיוון בניסוח (0 — קבוע, 1 — חופשי)', 0.05)}
                        {va.voice === '11labs' && tune('stability', 'יציבות הקול (ElevenLabs)', 0.05)}
                        {va.voice === '11labs' && tune('similarity', 'נאמנות לקול המקורי (ElevenLabs)', 0.05)}
                    </Stack>
                    <Stack direction="row" gap={3} flexWrap="wrap">
                        <FormControlLabel control={<Switch checked={va.denoise} disabled={ro} onChange={e => setVa('denoise', e.target.checked)} />}
                            label="סינון רעשי רקע אצל המתקשר (Krisp)" />
                        <FormControlLabel control={<Switch checked={va.greeting_interrupt} disabled={ro} onChange={e => setVa('greeting_interrupt', e.target.checked)} />}
                            label="המתקשר יכול לקטוע את הפתיח" />
                    </Stack>
                    {vcat.model_providers[va.model] === 'anthropic' && <FormControlLabel control={<Switch checked={va.byok_anthropic} disabled={ro} onChange={e => setVa('byok_anthropic', e.target.checked)} />}
                        label={<Box><Typography>Claude ב-Vapi על המפתח שלנו</Typography>
                            <Typography variant="body2" color="text.secondary">מפתח Anthropic שלנו נשלח ל-Vapi בכל שיחה, ו-Claude מחויב בחשבון שלנו. כבוי — Vapi מחייב את Claude בעצמו (באותו מחיר).</Typography></Box>} />}
                    {!s.secrets.vapi && <Alert severity="warning">חסר מפתח Vapi (Private key) — למעלה ב«מפתחות API». עד שיוגדר, המרכזייה מקבלת «לא» והשיחות הולכות לשידורית.</Alert>}
                    {!ro && <Box><Button size="small" variant="outlined" onClick={vapiTest} disabled={!!testing || !s.secrets.vapi} data-testid="va-test-vapi"
                        startIcon={testing === 'vapi' ? <CircularProgress size={14} /> : undefined}>בדיקת Vapi</Button></Box>}
                    <Typography variant="caption" color="text.secondary">
                        Vapi לא פונה לפורטל: אחרי השיחה Vapi ממלא בעצמו את שדות הקריאה (על החשבון של Vapi), והפורטל מושך ממנו את השדות, התמליל והעלות ופותח את הקריאה לפי אותם כללים (מצב בדיקה, Priority / מייל). לכן עם Vapi לא צריך קרדיט ב-Anthropic: Claude של הפורטל משמש רק אם Vapi לא החזיר שדות, ולהודעה קולית (מצב D) ולסימולטור.
                        ההקלטות שלכם של הטקסטים הקבועים לא מושמעות ב-Vapi.
                    </Typography>
                </>}
            </Section>
            <Section title="כמה זה עולה" hint="לכל אפשרות — עלות לשיחה ולחודש לפי מחירוני הספקים (דולר, בלי מע״מ). אפשר לשנות את מספר השיחות, האורך והמצב.">
                <VaCosts />
            </Section>
            <Section title="השרת שלנו — בלי ספק חיצוני" hint="תמלול והקראה במודלים פתוחים שרצים בשרת הפורטל: הקול לא יוצא מהשרת (רק הטקסט נשלח ל-Claude). מורידים פעם אחת, ובוחרים «השרת שלנו» בתמלול / בהקראה למעלה.">
                <LocalModels ro={ro} onChange={onSecret} />
            </Section>
        </>
    );
};

const ScriptSection: React.FC<{ s: VaSettings; cfg: VaConfig; set: SetFn; ro: boolean }> = ({ s, cfg, set, ro }) => {
    const dg = cfg.dialog;
    const [prompts, setPrompts] = useState<Record<string, VaPrompt>>({});
    const [tick, setTick] = useState(0);
    useEffect(() => {
        let live = true;
        api.vaPrompts().then(r => { if (live) setPrompts(Object.fromEntries(r.items.map(p => [p.key, p]))); }).catch(() => { /* recordings are optional */ });
        return () => { live = false; };
    }, [tick, s.updated_at]);
    const setDg = (k: keyof VaConfig['dialog'], v: unknown) => set('dialog', { ...dg, [k]: v } as VaConfig['dialog']);
    const [mode, setMode] = useState<'all' | 'C' | 'D'>('all');
    const [q, setQ] = useState('');
    const modes = s.catalog.text_modes || {};
    const shown = Object.entries(s.catalog.texts).filter(([k, label]) => {
        const m = modes[k] || 'both';
        if (mode !== 'all' && m !== mode && m !== 'both') return false;
        const needle = q.trim();
        return !needle || label.includes(needle) || (cfg.texts[k] || '').includes(needle);
    });
    const modeChip = (k: string) => ({ C: 'C — שיחה חיה', D: 'D — הודעה', both: 'C + D' } as const)[modes[k] || 'both'];
    return (
        <>
            <Section title="שלבי השיחה החיה (C)" hint="העוזרת עוברת על השלבים לפי הסדר. אפשר לכבות שלב, לשנות סדר, להוסיף הנחיה לשלב ולהוסיף שאלות משלכם — התשובות נכנסות לפרטי הקריאה. הכללים הקבועים — בלי עצות טכניות, בלי מחירים והבטחות, בלי למסור מידע — תמיד בתוקף. בהודעה קולית (D) המתקשר אומר הכול בבת אחת אחרי «D — הנחיה לפני הצליל».">
                <VaSteps s={s} cfg={cfg} ro={ro} onChange={(steps, askEmail) => { set('steps', steps); if (askEmail) setDg('ask_email', askEmail); }} />
            </Section>
            <Section title="מילון הגייה" hint="שמות של לקוחות, מוצרים ומילים שהעוזרת אומרת לא נכון: כותבים איך זה כתוב ואיך לומר. חל על כל הקולות של הפורטל (לא על Vapi). מילים באנגלית שהקול שלנו («נועה») לא יודע לקרוא נכתבות אוטומטית באותיות עבריות — המילון קובע את ההגייה במקום הניחוש. ההשמעה משתמשת בהגדרות השמורות.">
                <VaPronounce cfg={cfg} ro={ro} onChange={rows => set('pronounce', rows)} />
            </Section>
            <Section title="התנהגות בשיחה החיה (C)">
                <FormControlLabel control={<Switch checked={dg.barge_in} disabled={ro} onChange={e => setDg('barge_in', e.target.checked)} />} label="אפשר להתפרץ לדברי העוזרת (היא עוצרת ומקשיבה)" />
                <FormControlLabel control={<Switch checked={dg.multi_language} disabled={ro} onChange={e => setDg('multi_language', e.target.checked)} />} label="לענות ברוסית / אנגלית / ערבית אם המתקשר מדבר כך (התמלול עדיין מכוון לעברית)" />
                <TextField multiline minRows={3} label="הנחיות נוספות לעוזרת (בעברית או באנגלית)" value={cfg.prompt_extra} disabled={ro} onChange={e => set('prompt_extra', e.target.value)}
                    helperText="למשל: «לשאול אם הבעיה במחשב אחד או בכולם». ההנחיות מתווספות לכללים ולא מבטלות אותם." slotProps={{ htmlInput: { 'data-testid': 'va-prompt-extra' } }} />
                <Stack direction="row" gap={2} flexWrap="wrap">
                    <Num label="שקט שמסיים משפט (מ״ש)" value={dg.end_silence_ms} disabled={ro} onChange={v => setDg('end_silence_ms', v)} helper="קצר = מהיר, ארוך = פחות קטיעות" />
                    <Num label="המתנה לתשובה (שניות)" value={dg.no_input_s} disabled={ro} onChange={v => setDg('no_input_s', v)} />
                    <Num label="מספר תורות מקסימלי" value={dg.max_turns} disabled={ro} onChange={v => setDg('max_turns', v)} />
                    <Num label="אורך שיחה מקסימלי (שניות)" value={dg.max_call_s} disabled={ro} onChange={v => setDg('max_call_s', v)} />
                    <Num label="סף זיהוי דיבור" value={dg.vad_level} disabled={ro} onChange={v => setDg('vad_level', v)} helper="גבוה = פחות רגיש לרעש" />
                </Stack>
            </Section>
            <Section title="הודעה קולית (D)">
                <Stack direction="row" gap={2} flexWrap="wrap" alignItems="center">
                    <Num label="אורך הודעה מקסימלי (שניות)" value={cfg.record.max_s} disabled={ro} onChange={v => set('record', { ...cfg.record, max_s: v })} />
                    <Num label="שקט שמסיים את ההודעה (שניות)" value={cfg.record.end_silence_s} disabled={ro} onChange={v => set('record', { ...cfg.record, end_silence_s: v })} />
                    <FormControlLabel control={<Switch checked={cfg.record.beep} disabled={ro} onChange={e => set('record', { ...cfg.record, beep: e.target.checked })} />} label="צליל לפני ההקלטה" />
                </Stack>
            </Section>
            <Section title="מה העוזרת אומרת" hint="טקסטים קבועים (מוקראים מראש ונשמרים בזיכרון — עונים מיד). {name}, {company}, {ticket} מוחלפים בערכים. הפתיח + הודעת ההקלטה + השאלה הראשונה נאמרים יחד. טקסט בלי {…} אפשר להקליט בקול שלכם — ההקלטה מושמעת במקום ההקראה כל עוד הטקסט לא השתנה.">
                <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                    <ToggleButtonGroup size="small" exclusive value={mode} onChange={(_e, v) => v && setMode(v)} data-testid="va-texts-mode">
                        <ToggleButton value="all">הכול</ToggleButton>
                        <ToggleButton value="C" data-testid="va-texts-mode-C">שיחה חיה (C)</ToggleButton>
                        <ToggleButton value="D" data-testid="va-texts-mode-D">הודעה קולית (D)</ToggleButton>
                    </ToggleButtonGroup>
                    <TextField size="small" label="חיפוש בטקסטים" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 260 }}
                        slotProps={{ htmlInput: { 'data-testid': 'va-texts-search' } }} />
                    <Typography variant="body2" color="text.secondary">{shown.length} מתוך {Object.keys(s.catalog.texts).length}</Typography>
                </Box>
                {!shown.length && <Typography color="text.secondary">אין טקסט שמתאים לסינון.</Typography>}
                {shown.map(([k, label]) => (
                    <Box key={k} sx={{ display: 'grid', gap: 0.5 }} data-testid={`va-text-row-${k}`}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                            <Chip size="small" variant="outlined" label={modeChip(k)} sx={{ mt: 1, minWidth: 92 }} />
                            <TextField fullWidth multiline size="small" label={label} value={cfg.texts[k] || ''} disabled={ro}
                                onChange={e => set('texts', { ...cfg.texts, [k]: e.target.value })} slotProps={{ htmlInput: { 'data-testid': `va-text-${k}` } }} />
                            {!ro && cfg.texts[k] !== s.catalog.defaults[k] && <Button size="small" startIcon={<RestoreIcon />} onClick={() => set('texts', { ...cfg.texts, [k]: s.catalog.defaults[k] })}>ברירת מחדל</Button>}
                        </Box>
                        {prompts[k] && <PromptRecorder item={prompts[k]} currentText={cfg.texts[k] || ''} ro={ro}
                            onDone={p => p ? setPrompts({ ...prompts, [k]: p }) : setTick(t => t + 1)} />}
                    </Box>
                ))}
            </Section>
        </>
    );
};

/** A comma separated list of addresses: the text stays as typed (a trailing comma too), the list is what parses. */
const EmailsField: React.FC<{ label: string; value: string[]; ro: boolean; onChange: (v: string[]) => void; helperText?: React.ReactNode; testid?: string }> = (
    { label, value, ro, onChange, helperText, testid }) => {
    const [text, setText] = useState(value.join(', '));
    return <TextField size="small" label={label} value={text} disabled={ro} sx={{ maxWidth: 560 }} helperText={helperText}
        onChange={e => { setText(e.target.value); onChange(e.target.value.split(/[,;\s]+/).filter(Boolean)); }}
        slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': testid } }} />;
};

const TicketsSection: React.FC<{ s: VaSettings; cfg: VaConfig; set: SetFn; ro: boolean }> = ({ s, cfg, set, ro }) => {
    const tk = cfg.ticket;
    const setTk = (k: keyof VaConfig['ticket'], v: unknown) => set('ticket', { ...tk, [k]: v } as VaConfig['ticket']);
    const byMail = tk.target === 'email';
    const usesMail = byMail || tk.unknown === 'email';
    const fallback = s.mail.recipients.length ? `ריק — לנמעני «התראות על קריאות שירות חדשות» בדף «דואר יוצא»: ${s.mail.recipients.join(', ')}`
        : 'ריק — לנמעני ההתראות על קריאות בדף «דואר יוצא» (שם עכשיו אין נמענים)';
    return (
        <>
            <Section title="לאן הולכת שיחה עם בקשה" hint="קריאה ב-Priority, או מייל עם כל פרטי השיחה, התמליל וההקלטה — דרך שרת הדואר היוצא של הפורטל.">
                <FormControl size="small" sx={{ width: 420 }}><InputLabel>שיחה עם בקשה</InputLabel>
                    <Select label="שיחה עם בקשה" value={tk.target} disabled={ro} onChange={e => setTk('target', e.target.value)} data-testid="va-target">
                        <MenuItem value="priority">לפתוח קריאה ב-Priority</MenuItem>
                        <MenuItem value="email">לשלוח מייל במקום קריאה (בלי Priority)</MenuItem>
                    </Select></FormControl>
                <FormControlLabel control={<Switch checked={tk.dry_run} disabled={ro} onChange={e => setTk('dry_run', e.target.checked)} />}
                    label={<Box><Typography fontWeight={600} color={tk.dry_run ? 'warning.dark' : undefined}>מצב בדיקה — לא לפתוח קריאות ולא לשלוח אותן באמת</Typography>
                        <Typography variant="body2" color="text.secondary">השיחה, התמליל והקריאה ש«הייתה נפתחת» (או המייל ש«היה נשלח») נשמרים ביומן. לכבות כשהכול נבדק.</Typography></Box>} />
                <FormControlLabel control={<Switch checked={tk.create} disabled={ro} onChange={e => setTk('create', e.target.checked)} />} label="לטפל בשיחות (כבוי — כל שיחה עם בקשה מסומנת «לטיפול ידני»)" />
                {usesMail && <>
                    <EmailsField label="כתובות למייל במקום קריאה (מופרדות בפסיק)" value={tk.email_to} ro={ro} onChange={v => setTk('email_to', v)} helperText={fallback} testid="va-email-to" />
                    {!s.mail.server && <Alert severity="warning">שרת הדואר היוצא של הפורטל לא הוגדר (ניהול ← דואר יוצא) — המייל לא יישלח.</Alert>}
                </>}
            </Section>
            {!byMail && <Section title="פתיחת קריאה ב-Priority" hint="דרך החיבור המשותף ל-Priority. הלקוח מזוהה לפי המספר שממנו התקשרו (ואם לא — לפי המייל שנאמר).">
                <Stack direction="row" gap={2} flexWrap="wrap">
                    <TextField size="small" label="נושא הקריאה" value={tk.subject} disabled={ro} onChange={e => setTk('subject', e.target.value)} helperText="{problem} — הבעיה בכמה מילים; Priority שומר עד 24 תווים" sx={{ width: 300 }} />
                    <TextField size="small" label="טכנאי (קוד ב-Priority)" value={tk.technician} disabled={ro} onChange={e => setTk('technician', e.target.value)} helperText="ריק — כמו Mail2Priority" sx={{ width: 220 }} />
                    <Num label="איחוד שיחות מאותו מספר (דקות)" value={tk.merge_minutes} disabled={ro} onChange={v => setTk('merge_minutes', v)} helper="שיחה חוזרת מתווספת לקריאה הקודמת; 0 — כבוי" />
                </Stack>
                <FormControl size="small" sx={{ width: 420 }}><InputLabel>מתקשר שלא נמצא ב-Priority</InputLabel>
                    <Select label="מתקשר שלא נמצא ב-Priority" value={tk.unknown} disabled={ro} onChange={e => setTk('unknown', e.target.value)} data-testid="va-unknown">
                        <MenuItem value="review">לא לפתוח — «לטיפול ידני» (פעמון + מייל)</MenuItem>
                        <MenuItem value="customer">לפתוח על לקוח קבוע</MenuItem>
                        <MenuItem value="email">לשלוח מייל עם פרטי השיחה</MenuItem>
                    </Select></FormControl>
                {tk.unknown === 'customer' && <TextField size="small" label="מספר הלקוח הקבוע ב-Priority" value={tk.default_custname} disabled={ro} onChange={e => setTk('default_custname', e.target.value)} sx={{ width: 260 }} slotProps={{ htmlInput: { dir: 'ltr' } }} />}
            </Section>}
            <Section title="התראות" hint="הפעמון מראה לכל מי שרואה את יומן העוזר שיחות דחופות ושיחות לטיפול ידני. כאן — מייל.">
                <EmailsField label="כתובות מייל (מופרדות בפסיק)" value={cfg.alerts.emails} ro={ro} onChange={v => set('alerts', { ...cfg.alerts, emails: v })} />
                <FormControlLabel control={<Switch checked={cfg.alerts.urgent_only} disabled={ro} onChange={e => set('alerts', { ...cfg.alerts, urgent_only: e.target.checked })} />}
                    label="רק שיחות דחופות (כבוי — גם שיחות שלא נפתחה להן קריאה)" />
            </Section>
            <Section title="אישור למתקשר ב-WhatsApp" hint="אחרי שנפתחה קריאה — הודעה עם מספר הקריאה, רק לנייד ורק דרך מודול WhatsApp הפעיל. ב-Meta צריך תבנית מאושרת עם משתנה אחד (מספר הקריאה).">
                <FormControlLabel control={<Switch checked={cfg.confirm.whatsapp} disabled={ro} onChange={e => set('confirm', { ...cfg.confirm, whatsapp: e.target.checked })} />} label="לשלוח אישור" />
                {cfg.confirm.whatsapp && <Stack direction="row" gap={2}>
                    <TextField size="small" label="שם התבנית ב-Meta" value={cfg.confirm.template} disabled={ro} onChange={e => set('confirm', { ...cfg.confirm, template: e.target.value })} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                    <TextField size="small" label="שפת התבנית" value={cfg.confirm.language} disabled={ro} onChange={e => set('confirm', { ...cfg.confirm, language: e.target.value })} sx={{ width: 120 }} slotProps={{ htmlInput: { dir: 'ltr' } }} />
                </Stack>}
            </Section>
            <Section title="הקלטות ופרטיות" hint="השיחה היא מידע אישי. ההקלטה נמחקת אחרי מספר הימים שנקבע; השיחה עצמה (תמליל, שדות) — אחרי 12 חודשים.">
                <FormControlLabel control={<Switch checked={cfg.store_audio} disabled={ro} onChange={e => set('store_audio', e.target.checked)} />} label="לשמור את הקלטת השיחה" />
                <Num label="שמירת הקלטות (ימים)" value={cfg.retention_days} disabled={ro} onChange={v => set('retention_days', v)} />
            </Section>
        </>
    );
};

const PbxSection: React.FC<{ s: VaSettings; ips: string; setIps: (v: string) => void; ro: boolean; onSave: () => void; busy: boolean; onToken: () => void }> = ({ s, ips, setIps, ro, onSave, busy, onToken }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [token, setToken] = useState('');
    const rotate = async () => {
        if (s.token.set && !window.confirm('טוקן חדש מחליף את הקיים — המרכזייה תפסיק לשלוח שיחות לעוזר עד שסוכן המרכזייה יעדכן אותו. להמשיך?')) return;
        try { const r = await api.vaToken(); setToken(r.token); onToken(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן ליצור טוקן'), { variant: 'error' }); }
    };
    const svc = s.service;
    return (
        <>
            <Section title="שירות הקול בשרת הפורטל" hint={`המרכזייה פונה לשרת הפורטל: ${s.listen.address}, פורט ${s.listen.http_port} (שאלה «לענות?») ופורט ${s.listen.audio_port} (הקול, AudioSocket). רק מהכתובות שלמטה.`}>
                {svc ? <Alert severity="success" data-testid="va-service-ok">השירות פועל · {svc.calls} שיחות מאז {new Date(svc.since).toLocaleString('he-IL')} · עכשיו {svc.active} {svc.last_error ? ` · תקלה אחרונה: ${svc.last_error}` : ''}</Alert>
                    : <Alert severity="warning" data-testid="va-service-down">השירות servicedesk-voice לא פועל — המרכזייה מקבלת «לא» ושולחת לשידורית. מתקינים פעם אחת: sudo bash scripts/install_voice_service.sh</Alert>}
                <TextField size="small" label="כתובות המרכזייה (IP, מופרדות בפסיק)" value={ips} disabled={ro} onChange={e => setIps(e.target.value)} sx={{ maxWidth: 420 }} slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': 'va-ips' } }} />
                {!ro && <Box><Button variant="contained" onClick={onSave} disabled={busy}>שמירה</Button></Box>}
            </Section>
            <Section title="טוקן למרכזייה" hint="המרכזייה שולחת אותו בכל שאלה. בפורטל נשמר רק טביעה שלו — הוא מוצג פעם אחת, בזמן היצירה.">
                <Typography>{s.token.set ? `מוגדר (מסתיים ב-…${s.token.hint}) · ${s.token.at ? new Date(s.token.at).toLocaleString('he-IL') : ''}` : 'עוד לא נוצר'}</Typography>
                {!ro && <Box><Button variant="outlined" onClick={rotate} data-testid="va-token">{s.token.set ? 'טוקן חדש' : 'יצירת טוקן'}</Button></Box>}
            </Section>
            <Section title="המשימה לסוכן המרכזייה" hint="הפורטל לא משנה את תוכנית החיוג בעצמו. סוכן המרכזייה מוסיף את הקטע הזה (עם גיבוי ודרך חזרה) ומחבר אותו במקום «Shidurit» אחרי קבוצה 601. המשימה המלאה — docs/asterisc/PROMPT_PBX_AGENT_VOICE_AI.md.">
                <Box component="pre" dir="ltr" sx={{ m: 0, p: 1.5, bgcolor: 'action.hover', borderRadius: 1, fontSize: 12, overflowX: 'auto', textAlign: 'left' }} data-testid="va-dialplan">{s.dialplan}</Box>
                <Box><Copy text={s.dialplan} label="העתקת הקטע" /></Box>
                <Divider />
                <Typography variant="body2">כיבוי העוזר בפורטל מחזיר מיד את המצב הקודם: המרכזייה שואלת את הפורטל בכל שיחה, מקבלת «off» ומעבירה לשידורית. אם הפורטל או השירות לא עונים תוך 3 שניות — גם שידורית.</Typography>
            </Section>
            <Dialog open={!!token} onClose={() => setToken('')} maxWidth="sm" fullWidth>
                <DialogTitle>הטוקן החדש</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 1.5 }}>
                    <Alert severity="warning">מעתיקים עכשיו ומעבירים לסוכן המרכזייה. אחרי סגירת החלון אי אפשר לראות אותו שוב.</Alert>
                    <TextField value={token} fullWidth slotProps={{ htmlInput: { dir: 'ltr', readOnly: true, 'data-testid': 'va-token-value' } }} />
                </DialogContent>
                <DialogActions><Copy text={token} /><Button onClick={() => setToken('')}>סגירה</Button></DialogActions>
            </Dialog>
        </>
    );
};
