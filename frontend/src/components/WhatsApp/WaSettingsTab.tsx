/**
 * «הגדרות» of the WhatsApp bot: connection (Meta / Green-API / simulator, webhook or polling), branding
 * (name, phone, logo, signature), Priority, and the whole flow — commands, files, the open-ticket limit,
 * the ticket, every message (on/off, text, preview). Secrets are never shown: an empty field keeps the stored one.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Collapse, FormControlLabel, IconButton, InputAdornment, MenuItem, Paper, Radio, RadioGroup, Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    ContentCopy as CopyIcon, DeleteOutline as DeleteIcon, ExpandLess, ExpandMore, FactCheck as TestIcon, RestartAlt as DefaultIcon,
    Upload as UploadIcon,
} from '@mui/icons-material';
import { Link } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { WaCheck, WaFlow, WaSettings, WaSettingsIn } from '../../types/whatsapp';
import { apiErrorText } from '../../utils/passwords';

type Secrets = { meta_access_token: string; meta_app_secret: string; green_api_token: string; priority_api_pass: string };
const NO_SECRETS: Secrets = { meta_access_token: '', meta_app_secret: '', green_api_token: '', priority_api_pass: '' };

const SAMPLE: Record<string, string> = {
    name: 'דנה כהן', first_name: 'דנה', email: 'dana@example.com', phone: '0501234567', company: 'חברה לדוגמה', ref: 'W1A2B3',
    ticket_no: 'SC26000123', files_count: '2', filename: 'צילום.jpg', open_count: '3', portal_user: 'dana@example.com',
    portal_password: '••••••', companies_menu: '1. חברה א\n2. חברה ב', bot_name: 'בוט',
};

// shared with «בוט טכנאים» (components/WaRelay/WrSettingsTab.tsx); `prefix` keeps each page's ids apart
export const Section: React.FC<{ id: string; title: string; desc?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; prefix?: string }> =
    ({ id, title, desc, actions, children, prefix = 'wa' }) => (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2.5, scrollMarginTop: 90 }} id={`${prefix}-${id}`} data-testid={`${prefix}-section-${id}`}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', mb: 2, flexWrap: 'wrap' }}>
                <Box sx={{ flex: 1, minWidth: 220 }}>
                    <Typography variant="h6" fontWeight={700}>{title}</Typography>
                    {desc && <Typography variant="body2" color="text.secondary">{desc}</Typography>}
                </Box>
                {actions}
            </Box>
            {children}
        </Paper>
    );

export const Grid: React.FC<{ children: React.ReactNode; cols?: number }> = ({ children, cols = 2 }) => (
    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: `repeat(${cols}, 1fr)` } }}>{children}</Box>
);

export const Words: React.FC<{ label: string; value: string[]; onChange: (v: string[]) => void; disabled?: boolean; help?: string }> = ({ label, value, onChange, disabled, help }) => (
    <Autocomplete multiple freeSolo options={[]} value={value} disabled={disabled}
        onChange={(_, v) => onChange((v as string[]).map(x => x.trim()).filter(Boolean))}
        renderTags={(v, getTagProps) => v.map((o, i) => <Chip {...getTagProps({ index: i })} key={o} label={o} size="small" />)}
        renderInput={p => <TextField {...p} size="small" label={label} helperText={help || 'Enter אחרי כל מילה; ההתאמה מדויקת (בלי סימני פיסוק)'} />} />
);

export const Check: React.FC<{ label: string; run: () => Promise<WaCheck>; disabled?: boolean }> = ({ label, run, disabled }) => {
    const [busy, setBusy] = useState(false);
    const [res, setRes] = useState<WaCheck | null>(null);
    return (
        <Box>
            <Button size="small" variant="outlined" disabled={busy || disabled} startIcon={busy ? <CircularProgress size={14} /> : <TestIcon />}
                onClick={async () => { setBusy(true); setRes(null); try { setRes(await run()); } catch (e) { setRes({ ok: false, message: apiErrorText(e, 'הבדיקה נכשלה'), details: [] }); } finally { setBusy(false); } }}>
                {busy ? 'בודק…' : label}
            </Button>
            {res && (
                <Alert severity={res.ok ? 'success' : 'error'} sx={{ mt: 1 }} onClose={() => setRes(null)}>
                    <Typography fontWeight={600}>{res.message}</Typography>
                    {res.details.filter(Boolean).map((d, i) => <Typography key={i} variant="body2">• {d}</Typography>)}
                </Alert>
            )}
        </Box>
    );
};

export const SecretField: React.FC<{ label: string; isSet: boolean; value: string; onChange: (v: string) => void; onClear?: () => void; disabled?: boolean; help?: string }> =
    ({ label, isSet, value, onChange, onClear, disabled, help }) => (
        <TextField size="small" type="password" label={label} value={value} disabled={disabled} onChange={e => onChange(e.target.value)}
            placeholder={isSet ? '•••••••• (שמור)' : ''} helperText={help || (isSet ? 'ריק = להשאיר את הערך השמור' : 'נשמר מוצפן ולא מוצג')}
            inputProps={{ dir: 'ltr', autoComplete: 'new-password' }}
            InputProps={isSet && onClear ? { endAdornment: <InputAdornment position="end"><Tooltip title="מחיקת הערך השמור"><IconButton size="small" onClick={onClear} aria-label={`מחיקת ${label}`}><DeleteIcon fontSize="small" /></IconButton></Tooltip></InputAdornment> } : undefined} />
    );

const fill = (t: string, v: Record<string, string>) => t.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));

const MessageRow: React.FC<{
    k: string; meta: WaSettings['catalog']['messages'][number]; value: { enabled: boolean; text: string }; flow: WaFlow;
    placeholders: Record<string, string>; onChange: (v: { enabled: boolean; text: string }) => void; disabled: boolean; signature: string;
}> = ({ k, meta, value, flow, placeholders, onChange, disabled, signature }) => {
    const [open, setOpen] = useState(false);
    const ref = useRef<HTMLTextAreaElement>(null);
    const vals = {
        ...SAMPLE, max_files: String(flow.files.max_files), max_file_mb: String(flow.files.max_mb), finish_word: flow.commands.finish[0] || '',
        cancel_word: flow.commands.cancel[0] || '', new_word: flow.start.keywords[0] || '', limit: String(flow.limit.max_open),
        portal_url: flow.ticket.portal_url, timeout: String(flow.session.timeout_minutes),
        credentials: fill(flow.messages.credentials?.text || '', { ...SAMPLE }), new_ticket_hint: fill(flow.messages.new_ticket_hint?.text || '', { new_word: flow.start.keywords[0] || '' }),
        over_limit_note: '',
    };
    const insert = (ph: string) => {
        const el = ref.current;
        const token = `{${ph}}`;
        const s = el?.selectionStart ?? value.text.length;
        const e = el?.selectionEnd ?? s;
        onChange({ ...value, text: value.text.slice(0, s) + token + value.text.slice(e) });
    };
    const changed = value.text !== meta.default_text || value.enabled !== meta.default_enabled;
    return (
        <Box sx={{ borderBottom: 1, borderColor: 'divider', py: 1 }} data-testid={`wa-msg-${k}`}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Switch checked={value.enabled} disabled={disabled} onChange={e => onChange({ ...value, enabled: e.target.checked })} inputProps={{ 'aria-label': `${meta.label} — פעיל` }} />
                <Box sx={{ flex: 1, cursor: 'pointer' }} onClick={() => setOpen(!open)}>
                    <Typography fontWeight={600} color={value.enabled ? undefined : 'text.disabled'}>{meta.label}{changed && <Chip size="small" label="שונה" sx={{ mx: 1, height: 18 }} />}</Typography>
                    <Typography variant="caption" color="text.secondary">{meta.description}</Typography>
                </Box>
                <IconButton onClick={() => setOpen(!open)} aria-label={open ? 'סגירה' : 'עריכה'}>{open ? <ExpandLess /> : <ExpandMore />}</IconButton>
            </Box>
            <Collapse in={open} unmountOnExit>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, pt: 1 }}>
                    <Box>
                        <TextField fullWidth multiline minRows={4} value={value.text} disabled={disabled} inputRef={ref}
                            onChange={e => onChange({ ...value, text: e.target.value })} inputProps={{ maxLength: 4000 }} />
                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 1 }}>
                            {Object.entries(placeholders).map(([ph, l]) => (
                                <Chip key={ph} size="small" variant="outlined" disabled={disabled} onClick={() => insert(ph)} label={<>{l} <code dir="ltr">{`{${ph}}`}</code></>} />
                            ))}
                        </Box>
                        <Button size="small" startIcon={<DefaultIcon />} disabled={disabled || !changed} sx={{ mt: 1 }}
                            onClick={() => onChange({ enabled: meta.default_enabled, text: meta.default_text })}>ברירת מחדל</Button>
                    </Box>
                    <Box sx={{ bgcolor: '#efeae2', borderRadius: 2, p: 1.5 }}>
                        <Typography variant="caption" color="text.secondary">תצוגה מקדימה (ערכים לדוגמה)</Typography>
                        <Box sx={{ bgcolor: '#d9fdd3', borderRadius: 2.5, p: 1.25, mt: 0.5, whiteSpace: 'pre-wrap', fontSize: 14, opacity: value.enabled ? 1 : 0.5 }}>
                            {fill(value.text, vals).replace(/\n{3,}/g, '\n\n').trim()}{signature ? `\n\n${signature}` : ''}
                        </Box>
                    </Box>
                </Box>
            </Collapse>
        </Box>
    );
};

const NAV: [string, string][] = [['connection', 'חיבור'], ['branding', 'מיתוג'], ['priority', 'Priority'], ['flow', 'תהליך ופקודות'], ['interaction', 'כפתורים והמתנה'],
    ['files', 'קבצים'], ['limit', 'מגבלת קריאות'], ['ticket', 'הקריאה'], ['messages', 'הודעות'], ['alerts', 'התראות']];

export const WaSettingsTab: React.FC<{ canWrite: boolean; onSaved?: (s: WaSettings) => void }> = ({ canWrite, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<WaSettings | null>(null);
    const [form, setForm] = useState<WaSettingsIn | null>(null);
    const [secrets, setSecrets] = useState<Secrets>(NO_SECRETS);
    const [saved, setSaved] = useState('');
    const [busy, setBusy] = useState(false);
    const [logoUrl, setLogoUrl] = useState<string | null>(null);
    const [testTo, setTestTo] = useState('');
    const [testPhone, setTestPhone] = useState('');
    const logoRef = useRef<HTMLInputElement>(null);
    const ro = !canWrite;

    const apply = (x: WaSettings) => {
        setS(x);
        const f: WaSettingsIn = {
            enabled: x.enabled, provider: x.provider, receive_mode: x.receive_mode, meta_phone_number_id: x.meta_phone_number_id,
            meta_waba_id: x.meta_waba_id, meta_verify_token: x.meta_verify_token, meta_api_version: x.meta_api_version,
            green_api_url: x.green_api_url, green_id_instance: x.green_id_instance, display_phone: x.display_phone, bot_name: x.bot_name,
            signature: x.signature, signature_enabled: x.signature_enabled, priority_source: x.priority_source,
            priority_base_url: x.priority_base_url, priority_api_user: x.priority_api_user, is_mock_mode: x.is_mock_mode,
            alert_emails: x.alert_emails, flow: x.flow,
        };
        setForm(f);
        setSaved(JSON.stringify(f));
        setSecrets(NO_SECRETS);
        if (x.logo_set) api.waLogoUrl().then(setLogoUrl).catch(() => setLogoUrl(null));
        else setLogoUrl(null);
        onSaved?.(x);
    };
    useEffect(() => {
        api.waGetSettings().then(apply).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת ההגדרות'), { variant: 'error' }));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const dirty = !!form && (JSON.stringify(form) !== saved || Object.values(secrets).some(Boolean));
    const payload = (): WaSettingsIn => ({ ...form!, ...Object.fromEntries(Object.entries(secrets).filter(([, v]) => v)) });
    const set = <K extends keyof WaSettingsIn>(k: K, v: WaSettingsIn[K]) => form && setForm({ ...form, [k]: v });
    const setFlow = <K extends keyof WaFlow>(k: K, v: Partial<WaFlow[K]>) => form && setForm({ ...form, flow: { ...form.flow, [k]: { ...form.flow[k], ...v } } });
    const placeholders = s?.catalog.placeholders || {};
    const messages = useMemo(() => s?.catalog.messages || [], [s]);

    const save = async () => {
        setBusy(true);
        try {
            apply(await api.waSaveSettings(payload()));
            enqueueSnackbar('ההגדרות נשמרו', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); }
    };
    const run = async (fn: () => Promise<WaSettings>, ok: string) => {
        try { apply(await fn()); enqueueSnackbar(ok, { variant: 'success' }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };

    if (!s || !form) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const f = form.flow;
    const webhookUrl = s.webhook_url_hint;
    return (
        <Box sx={{ display: 'flex', gap: 2.5, alignItems: 'flex-start' }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
                {ro && <Alert severity="info" sx={{ mb: 2 }}>צפייה בלבד — אין לך הרשאת עריכה להגדרות.</Alert>}

                <Section id="connection" title="חיבור ל-WhatsApp" desc="ספק ה-API, מפתחות והדרך שבה מגיעות ההודעות לפורטל"
                    actions={<FormControlLabel control={<Switch checked={form.enabled} disabled={ro} onChange={e => set('enabled', e.target.checked)} inputProps={{ 'aria-label': 'הבוט פעיל' }} />}
                        label={<b>{form.enabled ? 'הבוט עונה ללקוחות' : 'הבוט לא עונה ללקוחות — רק בדיקה בסימולטור'}</b>} />}>
                    <RadioGroup row value={form.provider} onChange={e => set('provider', e.target.value as WaSettingsIn['provider'])} sx={{ mb: 2, gap: 1 }}>
                        {([['meta', 'Meta Cloud API', 'הרשמי של WhatsApp Business; דורש webhook בכתובת HTTPS ציבורית'],
                            ['green', 'Green-API', 'חיבור למספר קיים (QR); webhook או משיכה — בלי כתובת ציבורית'],
                            ['simulator', 'סימולטור בלבד', 'בלי חיבור; לבדיקת התהליך בלשונית «סימולטור»']] as const).map(([v, l, d]) => (
                            <Paper key={v} variant="outlined" sx={{ p: 1.25, borderRadius: 2, flex: '1 1 220px', borderColor: form.provider === v ? 'primary.main' : undefined, borderWidth: form.provider === v ? 2 : 1 }}>
                                <FormControlLabel value={v} disabled={ro} control={<Radio />} label={<><b>{l}</b><Typography variant="caption" display="block" color="text.secondary">{d}</Typography></>} />
                            </Paper>
                        ))}
                    </RadioGroup>
                    {form.provider === 'meta' && (
                        <Grid>
                            <TextField size="small" label="Phone number ID" value={form.meta_phone_number_id || ''} disabled={ro} onChange={e => set('meta_phone_number_id', e.target.value)} inputProps={{ dir: 'ltr' }}
                                helperText="Meta for Developers ← WhatsApp ← API Setup" />
                            <TextField size="small" label="WhatsApp Business Account ID" helperText="נדרש לבדיקה ולרישום האפליקציה לאירועים (הודעות נכנסות)" value={form.meta_waba_id || ''} disabled={ro} onChange={e => set('meta_waba_id', e.target.value)} inputProps={{ dir: 'ltr' }} />
                            <SecretField label="Access token (System User, קבוע)" isSet={s.meta_access_token_is_set} value={secrets.meta_access_token} disabled={ro}
                                onChange={v => setSecrets({ ...secrets, meta_access_token: v })} onClear={() => run(() => api.waClearSecret('meta_access_token'), 'נמחק')} />
                            <SecretField label="App secret (לבדיקת חתימת ה-webhook)" isSet={s.meta_app_secret_is_set} value={secrets.meta_app_secret} disabled={ro}
                                onChange={v => setSecrets({ ...secrets, meta_app_secret: v })} onClear={() => run(() => api.waClearSecret('meta_app_secret'), 'נמחק')}
                                help="מומלץ מאוד: בלעדיו כל מי שיודע את הכתובת יכול לשלוח הודעות מזויפות" />
                            <TextField size="small" label="Verify token" value={form.meta_verify_token || ''} disabled={ro} onChange={e => set('meta_verify_token', e.target.value)} inputProps={{ dir: 'ltr' }}
                                helperText="מילה סודית שתזינו גם ב-Meta בעת הגדרת ה-webhook" />
                            <TextField size="small" label="גרסת Graph API" value={form.meta_api_version || ''} disabled={ro} onChange={e => set('meta_api_version', e.target.value)} inputProps={{ dir: 'ltr' }} />
                        </Grid>
                    )}
                    {form.provider === 'green' && (
                        <Grid>
                            <TextField size="small" label="apiUrl" value={form.green_api_url || ''} disabled={ro} onChange={e => set('green_api_url', e.target.value)} inputProps={{ dir: 'ltr' }} placeholder="https://7103.api.greenapi.com" />
                            <TextField size="small" label="idInstance" value={form.green_id_instance || ''} disabled={ro} onChange={e => set('green_id_instance', e.target.value)} inputProps={{ dir: 'ltr' }} />
                            <SecretField label="apiTokenInstance" isSet={s.green_api_token_is_set} value={secrets.green_api_token} disabled={ro}
                                onChange={v => setSecrets({ ...secrets, green_api_token: v })} onClear={() => run(() => api.waClearSecret('green_api_token'), 'נמחק')} />
                            <TextField select size="small" label="קבלת הודעות" value={form.receive_mode} disabled={ro} onChange={e => set('receive_mode', e.target.value as 'webhook' | 'polling')}
                                helperText={form.receive_mode === 'polling' ? 'הפורטל מושך הודעות כל 5 שניות — מתאים כשהשרת לא נגיש מהאינטרנט' : 'Green-API שולח לכתובת ה-webhook למטה'}>
                                <MenuItem value="polling">משיכה (receiveNotification)</MenuItem>
                                <MenuItem value="webhook">Webhook</MenuItem>
                            </TextField>
                        </Grid>
                    )}
                    {form.provider !== 'simulator' && (form.provider === 'meta' || form.receive_mode === 'webhook') && (
                        <Alert severity="info" icon={false} sx={{ mt: 2 }}>
                            <Typography variant="body2" fontWeight={600}>כתובת ה-webhook להגדרה אצל {form.provider === 'meta' ? 'Meta (Callback URL)' : 'Green-API (webhookUrl)'}:</Typography>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.5 }}>
                                <code dir="ltr" style={{ wordBreak: 'break-all' }} data-testid="wa-webhook-url">{webhookUrl}</code>
                                <Tooltip title="העתקה"><IconButton size="small" aria-label="העתקת כתובת ה-webhook" onClick={() => navigator.clipboard?.writeText(webhookUrl).then(() => enqueueSnackbar('הועתק', { variant: 'success' }))}><CopyIcon fontSize="small" /></IconButton></Tooltip>
                                {!ro && <Button size="small" onClick={() => window.confirm('ליצור כתובת חדשה? הכתובת הישנה תפסיק לעבוד ויש לעדכן את הספק.') && run(api.waRotateWebhook, 'נוצרה כתובת חדשה')}>כתובת חדשה</Button>}
                            </Box>
                            <Typography variant="caption" color="text.secondary">
                                הכתובת חייבת להיות HTTPS ונגישה מהאינטרנט (בהתאם לכתובת הציבורית של הפורטל). {form.provider === 'meta' && 'ב-Meta יש להירשם לשדה messages.'}
                            </Typography>
                        </Alert>
                    )}
                    {canWrite && (
                        <Box sx={{ display: 'flex', gap: 2, mt: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                            <Check label="בדיקת חיבור (לפי הערכים בטופס)" run={() => api.waTestProvider(payload())} />
                            {form.provider === 'meta' && (
                                <Check label="רישום האפליקציה לאירועים" disabled={!form.meta_waba_id} run={() => api.waMetaSubscribe(payload())} />
                            )}
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                                <TextField size="small" label="שליחת הודעת בדיקה אל" value={testTo} onChange={e => setTestTo(e.target.value)} placeholder="0501234567" inputProps={{ dir: 'ltr' }} sx={{ width: 200 }}
                                    helperText={dirty ? 'לפי ההגדרות השמורות — שמרו קודם' : 'לפי ההגדרות השמורות'} />
                                <Check label="שליחה" disabled={testTo.replace(/\D/g, '').length < 9} run={() => api.waTestSend(testTo)} />
                            </Box>
                        </Box>
                    )}
                </Section>

                <Section id="branding" title="מיתוג" desc="שם, מספר, לוגו וחתימה שמופיעים ללקוח">
                    <Grid>
                        <TextField size="small" label="שם הבוט" value={form.bot_name || ''} disabled={ro} onChange={e => set('bot_name', e.target.value)} placeholder="CloudApps — קריאות שירות" />
                        <TextField size="small" label="מספר הטלפון של הבוט (לתצוגה)" value={form.display_phone || ''} disabled={ro} onChange={e => set('display_phone', e.target.value)} inputProps={{ dir: 'ltr' }} />
                    </Grid>
                    <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', mt: 2, flexWrap: 'wrap' }}>
                        <Box sx={{ width: 84, height: 84, borderRadius: '50%', border: 1, borderColor: 'divider', overflow: 'hidden', display: 'grid', placeItems: 'center', bgcolor: '#f5f5f5' }}>
                            {logoUrl ? <img src={logoUrl} alt="לוגו" style={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : <Typography variant="caption" color="text.secondary">אין לוגו</Typography>}
                        </Box>
                        <Box>
                            <Box sx={{ display: 'flex', gap: 1 }}>
                                <Button size="small" variant="outlined" startIcon={<UploadIcon />} disabled={ro} onClick={() => logoRef.current?.click()}>{s.logo_set ? 'החלפת לוגו' : 'העלאת לוגו'}</Button>
                                {s.logo_set && <Button size="small" color="error" disabled={ro} onClick={() => run(api.waDeleteLogo, 'הלוגו נמחק')}>מחיקה</Button>}
                            </Box>
                            <Typography variant="caption" color="text.secondary" display="block">PNG או JPEG עד 1MB. תמונת הפרופיל של המספר עצמו נקבעת אצל הספק (Meta / אפליקציית WhatsApp).</Typography>
                            <FormControlLabel disabled={ro || !s.logo_set} label="לשלוח את הלוגו עם הודעת הפתיחה"
                                control={<Checkbox checked={f.session.send_logo_with_welcome} onChange={e => setFlow('session', { send_logo_with_welcome: e.target.checked })} />} />
                        </Box>
                        <input ref={logoRef} type="file" hidden accept="image/png,image/jpeg"
                            onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) run(() => api.waUploadLogo(file), 'הלוגו נשמר'); }} />
                    </Box>
                    <Box sx={{ mt: 2 }}>
                        <FormControlLabel disabled={ro} label="להוסיף חתימה בסוף כל הודעה" control={<Switch checked={form.signature_enabled} onChange={e => set('signature_enabled', e.target.checked)} />} />
                        <TextField fullWidth multiline minRows={2} size="small" label="חתימה" value={form.signature || ''} disabled={ro || !form.signature_enabled} onChange={e => set('signature', e.target.value)}
                            placeholder={'בברכה,\nצוות התמיכה CloudApps'} />
                    </Box>
                </Section>

                <Section id="priority" title="Priority" desc="איפה מחפשים אנשי קשר ופותחים קריאות"
                    actions={<FormControlLabel control={<Switch checked={form.is_mock_mode} disabled={ro} onChange={e => set('is_mock_mode', e.target.checked)} />}
                        label={form.is_mock_mode ? <Chip color="warning" label="MOCK — Priority לא נקרא" /> : <Chip color="success" label="LIVE" />} />}>
                    <RadioGroup row value={form.priority_source} onChange={e => set('priority_source', e.target.value as 'm2p' | 'own')}>
                        <FormControlLabel value="m2p" disabled={ro} control={<Radio />} label="החיבור המשותף ל-Priority" />
                        <FormControlLabel value="own" disabled={ro} control={<Radio />} label="חיבור נפרד ל-WhatsApp" />
                    </RadioGroup>
                    {form.priority_source === 'm2p' && (
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                            הכתובת, המשתמש והסיסמה מוגדרים במקום אחד לכל המודולים: <Link to="/admin/modules/priority">חיבורים משותפים ← חיבור ל-Priority</Link>.
                            מצב MOCK כאן חל רק על WhatsApp.
                        </Typography>
                    )}
                    {form.priority_source === 'own' && (
                        <Grid cols={3}>
                            <TextField size="small" label="כתובת ODATA" value={form.priority_base_url || ''} disabled={ro} onChange={e => set('priority_base_url', e.target.value)} inputProps={{ dir: 'ltr' }}
                                placeholder="https://…/ODATA/Priority/tabula.ini/company/" />
                            <TextField size="small" label="משתמש API" value={form.priority_api_user || ''} disabled={ro} onChange={e => set('priority_api_user', e.target.value)} inputProps={{ dir: 'ltr' }} />
                            <SecretField label="סיסמת API" isSet={s.priority_api_pass_is_set} value={secrets.priority_api_pass} disabled={ro}
                                onChange={v => setSecrets({ ...secrets, priority_api_pass: v })} onClear={() => run(() => api.waClearSecret('priority_api_pass'), 'נמחק')} />
                        </Grid>
                    )}
                    {canWrite && (
                        <Box sx={{ display: 'flex', gap: 2, mt: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                            <Check label="בדיקת חיבור ל-Priority" run={() => api.waTestPriority(payload())} />
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                                <TextField size="small" label="בדיקת מספר לקוח" value={testPhone} onChange={e => setTestPhone(e.target.value)} placeholder="0501234567" inputProps={{ dir: 'ltr' }} sx={{ width: 200 }}
                                    helperText="זיהוי, קריאות פתוחות היום ופרטי כניסה (שמורים)" />
                                <Check label="בדיקה" disabled={testPhone.replace(/\D/g, '').length < 9} run={() => api.waTestContact(testPhone)} />
                            </Box>
                        </Box>
                    )}
                </Section>

                <Section id="flow" title="תהליך ופקודות" desc="איך פנייה מתחילה, מסתיימת ומתבטלת">
                    <Grid>
                        <TextField select size="small" label="פתיחת פנייה" value={f.start.mode} disabled={ro} onChange={e => setFlow('start', { mode: e.target.value as 'keywords' | 'any' })}>
                            <MenuItem value="keywords">רק במילת פתיחה</MenuItem>
                            <MenuItem value="any">כל הודעה פותחת פנייה</MenuItem>
                        </TextField>
                        <Words label="מילות פתיחה" value={f.start.keywords} disabled={ro} onChange={v => setFlow('start', { keywords: v })}
                            help="גם כשכל הודעה פותחת — המילה הראשונה משמשת בהנחיות ללקוח. בזמן איסוף היא נשמרת כחלק מהתיאור" />
                        <Words label="מילות סיום ושליחה" value={f.commands.finish} disabled={ro} onChange={v => setFlow('commands', { finish: v })} />
                        <Words label="מילות ביטול" value={f.commands.cancel} disabled={ro} onChange={v => setFlow('commands', { cancel: v })} />
                        <TextField select size="small" label="מספר משויך לכמה לקוחות" value={f.identify.multi_customer} disabled={ro}
                            onChange={e => setFlow('identify', { multi_customer: e.target.value as 'ask' | 'first' | 'reject' })}>
                            <MenuItem value="ask">לשאול את הלקוח (תפריט ממוספר)</MenuItem>
                            <MenuItem value="first">לבחור את הראשון</MenuItem>
                            <MenuItem value="reject">לא לפתוח (כמו «לא מזוהה»)</MenuItem>
                        </TextField>
                        <TextField size="small" type="number" label="סגירה אחרי חוסר פעילות (דקות)" value={f.session.timeout_minutes} disabled={ro}
                            onChange={e => setFlow('session', { timeout_minutes: Number(e.target.value) })} inputProps={{ min: 5, max: 1440 }} />
                        <TextField size="small" type="number" label="לא לחזור על הודעת עזרה / «לא מזוהה» (דקות)" value={f.session.idle_help_cooldown_minutes} disabled={ro}
                            onChange={e => setFlow('session', { idle_help_cooldown_minutes: Number(e.target.value) })} inputProps={{ min: 0, max: 1440 }} helperText="מונע הצפה כשמישהו כותב שוב ושוב" />
                        <Box>
                            <FormControlLabel disabled={ro} label="להתעלם מסימני פיסוק ואימוג'י בפקודות" control={<Checkbox checked={f.match.ignore_punctuation} onChange={e => setFlow('match', { ignore_punctuation: e.target.checked })} />} />
                            <FormControlLabel disabled={ro || f.start.mode !== 'any'} label="ההודעה הראשונה היא חלק מהתיאור" control={<Checkbox checked={f.start.include_first_message} onChange={e => setFlow('start', { include_first_message: e.target.checked })} />} />
                        </Box>
                    </Grid>
                </Section>

                <Section id="interaction" title="כפתורים והמתנה" desc="ללקוח קל יותר ללחוץ מאשר לכתוב: הבחירות נשלחות ככפתורים, וכשהלקוח שותק הבוט מזכיר לו מה הוא מחכה לו">
                    <Grid>
                        <Box sx={{ gridColumn: '1 / -1' }}>
                            <FormControlLabel disabled={ro} control={<Switch checked={f.interaction.buttons} onChange={e => setFlow('interaction', { buttons: e.target.checked })} />}
                                label={<Box><Typography fontWeight={600}>בחירות ככפתורים</Typography><Typography variant="caption" color="text.secondary">
                                    «{f.commands.finish[0]}» / «{f.commands.cancel[0]}», בחירת חברה, «{f.start.keywords[0]}», כן / לא. ב-Meta עד 3 כפתורים או רשימה עד 10; ב-Green-API עד 3 (תכונת בטא — אם החשבון לא תומך נשלח טקסט).
                                    הקלדת המילים והמספרים ממשיכה לעבוד תמיד.</Typography></Box>} data-testid="wa-buttons" />
                        </Box>
                        <Box>
                            <FormControlLabel disabled={ro || !f.interaction.buttons} control={<Switch checked={f.interaction.collect_prompt} onChange={e => setFlow('interaction', { collect_prompt: e.target.checked })} />}
                                label={<Box><Typography fontWeight={600}>כפתורי סיום וביטול בתחתית</Typography><Typography variant="caption" color="text.secondary">
                                    WhatsApp לא מאפשר כפתורים קבועים בתחתית הצ'אט — לכן אחרי הפסקה קצרה של הלקוח הבוט שולח שוב הודעה קצרה עם «{f.commands.finish[0]}» ו«{f.commands.cancel[0]}», והם תמיד למטה.</Typography></Box>} />
                            <TextField size="small" type="number" label="אחרי כמה שניות של שקט" value={f.interaction.collect_prompt_seconds} disabled={ro || !f.interaction.collect_prompt || !f.interaction.buttons}
                                onChange={e => setFlow('interaction', { collect_prompt_seconds: Number(e.target.value) })} inputProps={{ min: 3, max: 600 }} sx={{ mt: 1 }} />
                        </Box>
                        <Box>
                            <FormControlLabel disabled={ro} control={<Switch checked={f.interaction.presence_check} onChange={e => setFlow('interaction', { presence_check: e.target.checked })} />}
                                label={<Box><Typography fontWeight={600}>«את/ה כאן?» כשהלקוח לא מגיב</Typography><Typography variant="caption" color="text.secondary">
                                    כן — הבוט חוזר על מה שהוא מחכה לו בשלב הזה וממשיך לחכות; לא — הפנייה מבוטלת. אחרי כל פעולה של הלקוח הספירה מתחילה מחדש. סגירה סופית — לפי «סגירה אחרי חוסר פעילות».</Typography></Box>} />
                            <TextField size="small" type="number" label="אחרי כמה שניות ללא תגובה" value={f.interaction.presence_seconds} disabled={ro || !f.interaction.presence_check}
                                onChange={e => setFlow('interaction', { presence_seconds: Number(e.target.value) })} inputProps={{ min: 15, max: 3600 }} sx={{ mt: 1 }} data-testid="wa-presence-seconds" />
                        </Box>
                        <Words label="תשובות «כן»" value={f.interaction.presence_yes} disabled={ro || !f.interaction.presence_check} onChange={v => setFlow('interaction', { presence_yes: v })} help="הראשונה היא הכיתוב על הכפתור" />
                        <Words label="תשובות «לא» (= ביטול)" value={f.interaction.presence_no} disabled={ro || !f.interaction.presence_check} onChange={v => setFlow('interaction', { presence_no: v })} />
                    </Grid>
                    <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
                        הטקסטים: «כפתורי סיום וביטול», «בדיקת נוכחות», «ממשיכים — איסוף פרטים», «ממשיכים — בחירת חברה» — בסעיף «הודעות».
                    </Typography>
                </Section>

                <Section id="files" title="קבצים" desc="מה אפשר לצרף לקריאה">
                    <Grid cols={3}>
                        <TextField size="small" type="number" label="מקסימום קבצים לקריאה" value={f.files.max_files} disabled={ro} onChange={e => setFlow('files', { max_files: Number(e.target.value) })} inputProps={{ min: 0, max: 20 }} />
                        <TextField size="small" type="number" label="גודל מקסימלי לקובץ (MB)" value={f.files.max_mb} disabled={ro} onChange={e => setFlow('files', { max_mb: Number(e.target.value) })} inputProps={{ min: 1, max: 100 }} />
                        <TextField size="small" label="סיומות מותרות (ריק = הכול)" value={f.files.allowed_ext} disabled={ro} onChange={e => setFlow('files', { allowed_ext: e.target.value })} inputProps={{ dir: 'ltr' }} placeholder="jpg, png, pdf, docx" />
                    </Grid>
                    <Box sx={{ mt: 1 }}>
                        {([['image', 'תמונות'], ['document', 'מסמכים'], ['video', 'סרטונים'], ['audio', 'הודעות קוליות']] as const).map(([k, l]) => (
                            <FormControlLabel key={k} disabled={ro} label={l} control={<Checkbox checked={f.files.kinds.includes(k)}
                                onChange={e => setFlow('files', { kinds: e.target.checked ? [...f.files.kinds, k] : f.files.kinds.filter(x => x !== k) })} />} />
                        ))}
                    </Box>
                </Section>

                <Section id="limit" title="מגבלת קריאות פתוחות" desc="פנייה חדשה נחסמת כשלאיש הקשר כבר יש היום מספר קריאות בסטטוסים האלה ב-Priority"
                    actions={<Switch checked={f.limit.enabled} disabled={ro} onChange={e => setFlow('limit', { enabled: e.target.checked })} inputProps={{ 'aria-label': 'מגבלה פעילה' }} />}>
                    <Grid cols={3}>
                        <TextField size="small" type="number" label="מקסימום קריאות פתוחות היום" value={f.limit.max_open} disabled={ro || !f.limit.enabled}
                            onChange={e => setFlow('limit', { max_open: Number(e.target.value) })} inputProps={{ min: 1, max: 50 }} helperText={`בקריאה ה-${f.limit.max_open + 1} הבוט מסרב`} />
                        <Words label="סטטוסים שנספרים (CALLSTATUSCODE)" value={f.limit.statuses} disabled={ro || !f.limit.enabled} onChange={v => setFlow('limit', { statuses: v })} help="כפי שהם כתובים ב-Priority" />
                        <TextField select size="small" label="סופרים קריאות של" value={f.limit.scope} disabled={ro || !f.limit.enabled} onChange={e => setFlow('limit', { scope: e.target.value as 'contact' | 'customer' })}>
                            <MenuItem value="contact">איש הקשר (שם או טלפון)</MenuItem>
                            <MenuItem value="customer">כל הלקוח</MenuItem>
                        </TextField>
                    </Grid>
                </Section>

                <Section id="ticket" title="הקריאה ב-Priority" desc="מה נכתב בקריאה ומה הלקוח מקבל אחרי הפתיחה">
                    <Grid>
                        <TextField size="small" label="נושא (DETAILS, עד 24 תווים)" value={f.ticket.subject} disabled={ro} onChange={e => setFlow('ticket', { subject: e.target.value })}
                            helperText="חייב לכלול {ref} — לפיו מזהים קריאה שנפתחה למרות שגיאה" error={!f.ticket.subject.includes('{ref}')} />
                        <TextField size="small" label="טכנאי (TECHNICIANLOGIN)" value={f.ticket.technician} disabled={ro} onChange={e => setFlow('ticket', { technician: e.target.value })} />
                        <TextField size="small" multiline minRows={4} label="כותרת התיאור בקריאה" value={f.ticket.header} disabled={ro} onChange={e => setFlow('ticket', { header: e.target.value })}
                            helperText="לא חובה; אחריה הודעות הלקוח. שורת הפתיחה של הרשומה כבר כוללת את שם איש הקשר והשעה" />
                        <Box>
                            <TextField fullWidth size="small" label="כתובת פורטל הקריאות" value={f.ticket.portal_url} disabled={ro} onChange={e => setFlow('ticket', { portal_url: e.target.value })} inputProps={{ dir: 'ltr' }} />
                            <FormControlLabel disabled={ro} label="שעה ליד כל הודעה בקריאה" control={<Checkbox checked={f.ticket.message_times} onChange={e => setFlow('ticket', { message_times: e.target.checked })} />} />
                            <FormControlLabel disabled={ro} label="למחוק את הקבצים מהפורטל אחרי שצורפו" control={<Checkbox checked={f.ticket.purge_files} onChange={e => setFlow('ticket', { purge_files: e.target.checked })} />} />
                        </Box>
                    </Grid>
                    <Paper variant="outlined" sx={{ p: 2, mt: 2, borderRadius: 2 }}>
                        <FormControlLabel disabled={ro} label={<b>לשלוח ללקוח שם משתמש וסיסמה לפורטל (מ-Priority)</b>}
                            control={<Switch checked={f.ticket.send_credentials} onChange={e => setFlow('ticket', { send_credentials: e.target.checked })} />} />
                        <Collapse in={f.ticket.send_credentials}>
                            <Grid cols={3}>
                                <TextField size="small" label="טבלה" value={f.ticket.credentials_entity} disabled inputProps={{ dir: 'ltr' }} helperText="אנשי הקשר של הלקוח (CUSTPERSONNEL) — שם «סיסמה לאתר»" />
                                <TextField size="small" label="שדה שם המשתמש" value={f.ticket.user_field} disabled={ro} onChange={e => setFlow('ticket', { user_field: e.target.value.toUpperCase() })} inputProps={{ dir: 'ltr' }} />
                                <TextField size="small" label="שדה הסיסמה" value={f.ticket.password_field} disabled={ro} onChange={e => setFlow('ticket', { password_field: e.target.value.toUpperCase() })} inputProps={{ dir: 'ltr' }} />
                            </Grid>
                            <FormControlLabel disabled={ro} sx={{ mt: 1 }} label="להציג את הסיסמה ביומן הפניות (אחרת ••••••)"
                                control={<Checkbox checked={f.ticket.log_password} onChange={e => setFlow('ticket', { log_password: e.target.checked })} />} />
                            <Alert severity="warning" sx={{ mt: 1 }}>
                                הסיסמה נקראת מ-Priority בזמן השליחה. {f.ticket.log_password
                                    ? 'כשהיא מוצגת ביומן היא נשמרת בפורטל כחלק מההודעה וכל מי שיש לו הרשאת צפייה בפניות רואה אותה.'
                                    : 'היא לא נשמרת בפורטל ומוסתרת ביומן.'} בדקו את שמות השדות בכפתור «בדיקת מספר לקוח».
                            </Alert>
                        </Collapse>
                    </Paper>
                </Section>

                <Section id="messages" title="הודעות הבוט" desc={<>כל הודעה ניתנת לכיבוי ולעריכה. שדות בסוגריים מסולסלים מוחלפים בערכים; {'{credentials}'}, {'{new_ticket_hint}'} ו-{'{over_limit_note}'} נבנים מההודעות התואמות.</>}>
                    {messages.map(m => (
                        <MessageRow key={m.key} k={m.key} meta={m} value={f.messages[m.key] || { enabled: m.default_enabled, text: m.default_text }} flow={f}
                            placeholders={placeholders} disabled={ro} signature={form.signature_enabled ? form.signature || '' : ''}
                            onChange={v => setForm({ ...form, flow: { ...f, messages: { ...f.messages, [m.key]: v } } })} />
                    ))}
                </Section>

                <Section id="alerts" title="התראות לצוות" desc="מייל (דרך שרת הדואר של המערכת) כשפנייה דורשת טיפול: Priority נכשל, פתיחה לא אושרה, תקלה">
                    <TextField fullWidth size="small" label="כתובות לקבלת התראות" value={form.alert_emails || ''} disabled={ro} onChange={e => set('alert_emails', e.target.value)}
                        inputProps={{ dir: 'ltr' }} helperText="כמה כתובות מופרדות בפסיק; ריק = בלי התראות" />
                </Section>
                {s.updated_by && <Typography variant="caption" color="text.secondary">עודכן לאחרונה ע״י {s.updated_by}{s.updated_at ? `, ${new Date(s.updated_at).toLocaleString('he-IL')}` : ''}</Typography>}
            </Box>

            <Paper variant="outlined" component="nav" aria-label="חלקי ההגדרות"
                sx={{ width: 210, flexShrink: 0, position: 'sticky', top: 80, borderRadius: 3, p: 1.5, display: { xs: 'none', lg: 'block' } }}>
                {NAV.map(([id, l]) => (
                    <Button key={id} fullWidth sx={{ justifyContent: 'flex-start' }} onClick={() => document.getElementById(`wa-${id}`)?.scrollIntoView({ behavior: 'smooth' })}>{l}</Button>
                ))}
                {canWrite && (
                    <Box sx={{ mt: 1.5, display: 'flex', flexDirection: 'column', gap: 1 }}>
                        <Button variant="contained" onClick={save} disabled={busy || !dirty} data-testid="wa-save">{busy ? 'שומר…' : 'שמירה'}</Button>
                        {dirty && <Button onClick={() => s && apply(s)} disabled={busy}>ביטול שינויים</Button>}
                    </Box>
                )}
            </Paper>
            {canWrite && dirty && (
                <Paper elevation={6} sx={{ position: 'fixed', bottom: 16, insetInlineStart: '50%', transform: 'translateX(50%)', px: 2, py: 1, borderRadius: 3, display: { xs: 'flex', lg: 'none' }, gap: 1, zIndex: 10 }}>
                    <Button variant="contained" onClick={save} disabled={busy}>שמירה</Button>
                    <Button onClick={() => s && apply(s)} disabled={busy}>ביטול</Button>
                </Paper>
            )}
        </Box>
    );
};
