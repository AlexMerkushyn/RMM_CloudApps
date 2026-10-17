/**
 * Settings of «בוט טכנאים» (docs/WA_RELAY.md): the bot's own WhatsApp number (Meta), the technicians (portal users and
 * their personal numbers — never shown to customers), the services, words, photos, every interval, the relay, the Meta
 * template for the first message to a technician, and every message (on/off, text, preview). Secrets are never shown.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Collapse, FormControlLabel, IconButton, Paper, Radio,
    RadioGroup, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, ContentCopy as CopyIcon, DeleteOutline as DeleteIcon, ExpandLess, ExpandMore, RestartAlt as DefaultIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { WrCatalogMessage, WrFlow, WrSettings, WrSettingsIn, WrTechnician, WrUser } from '../../types/waRelay';
import { apiErrorText } from '../../utils/passwords';
import { Check, Grid, SecretField, Section, Words } from '../WhatsApp/WaSettingsTab';

type Secrets = { meta_access_token: string; meta_app_secret: string };
const NO_SECRETS: Secrets = { meta_access_token: '', meta_app_secret: '' };
const SAMPLE: Record<string, string> = {
    client_name: 'דנה', client_phone: '0501234567', tech_name: 'אבי', ref: 'T1A2B3', service: 'שליחת תמונות לטכנאי',
    services_menu: '1. שליחת תמונות לטכנאי', techs_menu: '1. אבי\n2. בני', photos_count: '2', bot_name: 'בוט',
};
const fill = (t: string, v: Record<string, string>) => t.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
const KINDS: [string, string][] = [['image', 'תמונות'], ['document', 'מסמכים'], ['video', 'סרטונים'], ['audio', 'הודעות קוליות']];

const MessageRow: React.FC<{ meta: WrCatalogMessage; value: { enabled: boolean; text: string }; vals: Record<string, string>;
    placeholders: Record<string, string>; onChange: (v: { enabled: boolean; text: string }) => void; disabled: boolean }> =
    ({ meta, value, vals, placeholders, onChange, disabled }) => {
        const [open, setOpen] = useState(false);
        const ref = useRef<HTMLTextAreaElement>(null);
        const insert = (ph: string) => {
            const s = ref.current?.selectionStart ?? value.text.length;
            const e = ref.current?.selectionEnd ?? s;
            onChange({ ...value, text: value.text.slice(0, s) + `{${ph}}` + value.text.slice(e) });
        };
        const changed = value.text !== meta.default_text || value.enabled !== meta.default_enabled;
        return (
            <Box sx={{ borderBottom: 1, borderColor: 'divider', py: 1 }} data-testid={`wr-msg-${meta.key}`}>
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
                            <TextField fullWidth multiline minRows={3} value={value.text} disabled={disabled} inputRef={ref} onChange={e => onChange({ ...value, text: e.target.value })} inputProps={{ maxLength: 4000 }} />
                            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 1 }}>
                                {Object.entries(placeholders).map(([ph, l]) => <Chip key={ph} size="small" variant="outlined" disabled={disabled} onClick={() => insert(ph)} label={<>{l} <code dir="ltr">{`{${ph}}`}</code></>} />)}
                            </Box>
                            <Button size="small" startIcon={<DefaultIcon />} disabled={disabled || !changed} sx={{ mt: 1 }} onClick={() => onChange({ enabled: meta.default_enabled, text: meta.default_text })}>ברירת מחדל</Button>
                        </Box>
                        <Box sx={{ bgcolor: '#efeae2', borderRadius: 2, p: 1.5 }}>
                            <Typography variant="caption" color="text.secondary">תצוגה מקדימה (ערכים לדוגמה)</Typography>
                            <Box sx={{ bgcolor: '#d9fdd3', borderRadius: 2.5, p: 1.25, mt: 0.5, whiteSpace: 'pre-wrap', fontSize: 14, opacity: value.enabled ? 1 : 0.5 }}>
                                {fill(value.text, vals).replace(/\n{3,}/g, '\n\n').trim()}
                            </Box>
                        </Box>
                    </Box>
                </Collapse>
            </Box>
        );
    };

/** The technicians: a portal user, the name customers see (a button, ≤ 24) and the personal number (never sent to customers). */
const Technicians: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<WrTechnician[] | null>(null);
    const [saved, setSaved] = useState('');
    const [users, setUsers] = useState<WrUser[]>([]);
    const [busy, setBusy] = useState(false);
    const apply = (list: WrTechnician[]) => { setRows(list); setSaved(JSON.stringify(list)); };
    useEffect(() => {
        api.wrTechnicians().then(apply).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הטכנאים'), { variant: 'error' }));
        api.wrUsers().then(setUsers).catch(() => undefined);
    }, [enqueueSnackbar]);
    if (!rows) return <CircularProgress size={20} />;
    const dirty = JSON.stringify(rows) !== saved;
    const set = (i: number, v: Partial<WrTechnician>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...v } : r)));
    const userLabel = (u?: WrUser) => (u ? `${u.full_name || u.username} (${u.username})` : '');
    const save = async () => {
        setBusy(true);
        try { apply(await api.wrSaveTechnicians(rows.map((r, i) => ({ ...r, order: i })))); enqueueSnackbar('הטכנאים נשמרו', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); }
    };
    return (
        <Box>
            <Box sx={{ overflowX: 'auto' }}>
                <Table size="small" sx={{ minWidth: 760 }}>
                    <TableHead><TableRow>
                        <TableCell>משתמש בפורטל</TableCell><TableCell>השם שהלקוח רואה</TableCell><TableCell>WhatsApp אישי</TableCell>
                        <TableCell>פעיל</TableCell><TableCell>זמין</TableCell><TableCell>חלון 24 שעות</TableCell><TableCell />
                    </TableRow></TableHead>
                    <TableBody>
                        {rows.map((r, i) => (
                            <TableRow key={r.id || `new-${i}`} data-testid="wr-tech-row">
                                <TableCell sx={{ minWidth: 220 }}>
                                    <Autocomplete size="small" options={users} value={users.find(u => u.id === r.user_id) || null} disabled={!canWrite}
                                        getOptionLabel={userLabel} isOptionEqualToValue={(a, b) => a.id === b.id}
                                        onChange={(_, u) => set(i, { user_id: u?.id || '', display_name: r.display_name || (u?.full_name || u?.username || '').slice(0, 24) })}
                                        renderInput={p => <TextField {...p} placeholder="בחירת משתמש" inputProps={{ ...p.inputProps, 'data-testid': 'wr-tech-user' }} />} />
                                </TableCell>
                                <TableCell><TextField size="small" value={r.display_name} disabled={!canWrite} onChange={e => set(i, { display_name: e.target.value.slice(0, 24) })}
                                    inputProps={{ 'data-testid': 'wr-tech-name' }} /></TableCell>
                                <TableCell><TextField size="small" value={r.phone} disabled={!canWrite} onChange={e => set(i, { phone: e.target.value })} placeholder="0501234567"
                                    inputProps={{ dir: 'ltr', 'data-testid': 'wr-tech-phone' }} sx={{ width: 150 }} /></TableCell>
                                <TableCell><Switch checked={r.active} disabled={!canWrite} onChange={e => set(i, { active: e.target.checked })} inputProps={{ 'aria-label': 'פעיל' }} /></TableCell>
                                <TableCell><Tooltip title="הטכנאי משנה בעצמו בהודעה לבוט («זמין» / «לא זמין»)"><Switch checked={r.available} disabled={!canWrite} onChange={e => set(i, { available: e.target.checked })} inputProps={{ 'aria-label': 'זמין' }} /></Tooltip></TableCell>
                                <TableCell>{r.id ? (r.in_window ? <Chip size="small" color="success" label="פתוח" /> : <Tooltip title="הטכנאי לא כתב לבוט ב-24 השעות האחרונות — הבקשה הראשונה תישלח כתבנית Meta"><Chip size="small" label="סגור" /></Tooltip>) : ''}</TableCell>
                                <TableCell>{canWrite && <IconButton size="small" aria-label="הסרת טכנאי" onClick={() => setRows(rows.filter((_, j) => j !== i))}><DeleteIcon fontSize="small" /></IconButton>}</TableCell>
                            </TableRow>
                        ))}
                        {rows.length === 0 && <TableRow><TableCell colSpan={7}><Typography variant="body2" color="text.secondary">אין עדיין טכנאים.</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Box>
            {canWrite && (
                <Box sx={{ display: 'flex', gap: 1, mt: 1.5 }}>
                    <Button startIcon={<AddIcon />} onClick={() => setRows([...rows, { user_id: '', display_name: '', phone: '', active: true, available: true, order: rows.length }])} data-testid="wr-tech-add">הוספת טכנאי</Button>
                    <Box sx={{ flex: 1 }} />
                    {dirty && <Button onClick={() => apply(JSON.parse(saved))} disabled={busy}>ביטול שינויים</Button>}
                    <Button variant="contained" onClick={save} disabled={busy || !dirty || rows.some(r => !r.user_id || !r.display_name.trim() || r.phone.replace(/\D/g, '').length < 9)} data-testid="wr-tech-save">שמירת הטכנאים</Button>
                </Box>
            )}
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                המספר האישי משמש רק לשליחה אל הטכנאי — הוא לא נשלח ללקוחות בשום הודעה. סדר השורות הוא סדר הכפתורים ללקוח.
            </Typography>
        </Box>
    );
};

const NAV: [string, string][] = [['connection', 'חיבור'], ['technicians', 'טכנאים'], ['services', 'שירותים ופקודות'], ['photos', 'תמונות'],
    ['timers', 'זמנים'], ['relay', 'העברת הודעות'], ['templates', 'תבנית Meta'], ['messages', 'הודעות'], ['alerts', 'התראות']];

export const WrSettingsTab: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<WrSettings | null>(null);
    const [form, setForm] = useState<WrSettingsIn | null>(null);
    const [secrets, setSecrets] = useState<Secrets>(NO_SECRETS);
    const [saved, setSaved] = useState('');
    const [busy, setBusy] = useState(false);
    const [testTo, setTestTo] = useState('');
    const ro = !canWrite;

    const apply = (x: WrSettings) => {
        setS(x);
        const f: WrSettingsIn = {
            enabled: x.enabled, provider: x.provider, meta_phone_number_id: x.meta_phone_number_id, meta_waba_id: x.meta_waba_id,
            meta_verify_token: x.meta_verify_token, meta_api_version: x.meta_api_version, meta_reuse_ticket_bot: x.meta_reuse_ticket_bot,
            display_phone: x.display_phone, bot_name: x.bot_name, alert_emails: x.alert_emails, flow: x.flow,
        };
        setForm(f);
        setSaved(JSON.stringify(f));
        setSecrets(NO_SECRETS);
    };
    useEffect(() => {
        api.wrGetSettings().then(apply).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת ההגדרות'), { variant: 'error' }));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    const messages = useMemo(() => s?.catalog.messages || [], [s]);

    if (!s || !form) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const f = form.flow;
    const dirty = JSON.stringify(form) !== saved || Object.values(secrets).some(Boolean);
    const payload = (): WrSettingsIn => ({ ...form, ...Object.fromEntries(Object.entries(secrets).filter(([, v]) => v)) });
    const set = <K extends keyof WrSettingsIn>(k: K, v: WrSettingsIn[K]) => setForm({ ...form, [k]: v });
    const setFlow = <K extends keyof WrFlow>(k: K, v: Partial<WrFlow[K]>) => setForm({ ...form, flow: { ...f, [k]: { ...f[k], ...v } } });
    const save = async () => {
        setBusy(true);
        try { apply(await api.wrSaveSettings(payload())); enqueueSnackbar('ההגדרות נשמרו', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); }
    };
    const run = async (fn: () => Promise<WrSettings>, ok: string) => {
        try { apply(await fn()); enqueueSnackbar(ok, { variant: 'success' }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const c = f.commands;
    const vals = {
        ...SAMPLE, max_photos: String(f.photos.max_photos), max_mb: String(f.photos.max_mb), finish_word: c.finish[0] || '', cancel_word: c.cancel[0] || '',
        close_word: c.close[0] || '', yes_word: c.yes[0] || '', no_word: c.no[0] || '', available_word: c.available[0] || '', unavailable_word: c.unavailable[0] || '',
        minutes: String(f.timers.inactivity_minutes), client_phone: f.relay.show_client_phone ? SAMPLE.client_phone : '',
    };
    const reuse = s.ticket_bot.provider === 'meta' && s.ticket_bot.token_set;
    const num = (label: string, v: number, on: (n: number) => void, min: number, max: number, help?: string, testid?: string) => (
        <TextField size="small" type="number" label={label} value={v} disabled={ro} onChange={e => on(Number(e.target.value))} inputProps={{ min, max, 'data-testid': testid }} helperText={help} />
    );
    const kinds = (label: string, value: string[], on: (v: string[]) => void) => (
        <Box><Typography variant="body2" fontWeight={600}>{label}</Typography>
            {KINDS.map(([k, l]) => <FormControlLabel key={k} disabled={ro} label={l} control={<Checkbox checked={value.includes(k)} onChange={e => on(e.target.checked ? [...value, k] : value.filter(x => x !== k))} />} />)}
        </Box>
    );

    return (
        <Box sx={{ display: 'flex', gap: 2.5, alignItems: 'flex-start' }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
                {ro && <Alert severity="info" sx={{ mb: 2 }}>צפייה בלבד — אין לך הרשאת עריכה להגדרות.</Alert>}

                <Section prefix="wr" id="connection" title="חיבור ל-WhatsApp" desc="מספר WhatsApp נפרד לבוט הטכנאים (Meta Cloud API)"
                    actions={<FormControlLabel control={<Switch checked={form.enabled} disabled={ro} onChange={e => set('enabled', e.target.checked)} inputProps={{ 'aria-label': 'הבוט פעיל' }} />}
                        label={<b>{form.enabled ? 'הבוט עונה ללקוחות' : 'הבוט לא עונה — רק סימולטור'}</b>} />}>
                    <RadioGroup row value={form.provider} onChange={e => set('provider', e.target.value as WrSettingsIn['provider'])} sx={{ mb: 2, gap: 1 }}>
                        {([['meta', 'Meta Cloud API', 'מספר נפרד באותו חשבון WhatsApp Business או בחשבון אחר'], ['simulator', 'סימולטור בלבד', 'בלי חיבור; לבדיקה בלשונית «סימולטור»']] as const).map(([v, l, d]) => (
                            <Paper key={v} variant="outlined" sx={{ p: 1.25, borderRadius: 2, flex: '1 1 220px', borderColor: form.provider === v ? 'primary.main' : undefined, borderWidth: form.provider === v ? 2 : 1 }}>
                                <FormControlLabel value={v} disabled={ro} control={<Radio />} label={<><b>{l}</b><Typography variant="caption" display="block" color="text.secondary">{d}</Typography></>} />
                            </Paper>
                        ))}
                    </RadioGroup>
                    {form.provider === 'meta' && (<>
                        {reuse && <FormControlLabel disabled={ro} sx={{ mb: 1 }} control={<Checkbox checked={form.meta_reuse_ticket_bot} onChange={e => set('meta_reuse_ticket_bot', e.target.checked)} />}
                            label={<Box><Typography fontWeight={600}>אותה אפליקציה של Meta כמו בוט הקריאות</Typography><Typography variant="caption" color="text.secondary">
                                משתמשים ב-Access token וב-App secret של «WhatsApp» — ממלאים רק את ה-Phone number ID של המספר החדש. ההודעות של שני המספרים מגיעות ל-webhook אחד ומנותבות לפי המספר.</Typography></Box>} />}
                        <Grid>
                            <TextField size="small" label="Phone number ID (של המספר של הבוט)" value={form.meta_phone_number_id || ''} disabled={ro} onChange={e => set('meta_phone_number_id', e.target.value)} inputProps={{ dir: 'ltr' }}
                                helperText={s.ticket_bot.phone_number_id ? `לא ${s.ticket_bot.phone_number_id} — זה המספר של בוט הקריאות` : 'Meta for Developers ← WhatsApp ← API Setup'} />
                            <TextField size="small" label="WhatsApp Business Account ID" value={form.meta_waba_id || ''} disabled={ro} onChange={e => set('meta_waba_id', e.target.value)} inputProps={{ dir: 'ltr' }} helperText="לבדיקה ולרישום האפליקציה לאירועים" />
                            {!form.meta_reuse_ticket_bot && <>
                                <SecretField label="Access token (System User, קבוע)" isSet={s.meta_access_token_is_set} value={secrets.meta_access_token} disabled={ro}
                                    onChange={v => setSecrets({ ...secrets, meta_access_token: v })} onClear={() => run(() => api.wrClearSecret('meta_access_token'), 'נמחק')} />
                                <SecretField label="App secret (חתימת ה-webhook)" isSet={s.meta_app_secret_is_set} value={secrets.meta_app_secret} disabled={ro}
                                    onChange={v => setSecrets({ ...secrets, meta_app_secret: v })} onClear={() => run(() => api.wrClearSecret('meta_app_secret'), 'נמחק')} />
                            </>}
                            <TextField size="small" label="Verify token" value={form.meta_verify_token || ''} disabled={ro} onChange={e => set('meta_verify_token', e.target.value)} inputProps={{ dir: 'ltr' }} helperText="רק כשמגדירים webhook נפרד לבוט הזה" />
                            <TextField size="small" label="גרסת Graph API" value={form.meta_api_version || ''} disabled={ro} onChange={e => set('meta_api_version', e.target.value)} inputProps={{ dir: 'ltr' }} />
                            <TextField size="small" label="שם הבוט" value={form.bot_name || ''} disabled={ro} onChange={e => set('bot_name', e.target.value)} />
                            <TextField size="small" label="מספר הבוט (לתצוגה)" value={form.display_phone || ''} disabled={ro} onChange={e => set('display_phone', e.target.value)} inputProps={{ dir: 'ltr' }} />
                        </Grid>
                        <Alert severity="info" icon={false} sx={{ mt: 2 }}>
                            {form.meta_reuse_ticket_bot
                                ? <Typography variant="body2">אין צורך ב-webhook נפרד: Meta שולחת את ההודעות של המספר הזה לאותה כתובת של בוט הקריאות, והפורטל מעביר אותן לכאן לפי ה-Phone number ID.</Typography>
                                : <>
                                    <Typography variant="body2" fontWeight={600}>כתובת ה-webhook (אם המספר באפליקציה אחרת של Meta):</Typography>
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.5 }}>
                                        <code dir="ltr" style={{ wordBreak: 'break-all' }} data-testid="wr-webhook-url">{s.webhook_url_hint}</code>
                                        <Tooltip title="העתקה"><IconButton size="small" aria-label="העתקת כתובת ה-webhook" onClick={() => navigator.clipboard?.writeText(s.webhook_url_hint).then(() => enqueueSnackbar('הועתק', { variant: 'success' }))}><CopyIcon fontSize="small" /></IconButton></Tooltip>
                                        {!ro && <Button size="small" onClick={() => window.confirm('ליצור כתובת חדשה? הכתובת הישנה תפסיק לעבוד.') && run(api.wrRotateWebhook, 'נוצרה כתובת חדשה')}>כתובת חדשה</Button>}
                                    </Box>
                                    <Typography variant="caption" color="text.secondary">אם זו אותה אפליקציה של בוט הקריאות — סמנו «אותה אפליקציה» למעלה; ל-Meta יש כתובת webhook אחת לכל אפליקציה.</Typography>
                                </>}
                        </Alert>
                    </>)}
                    {canWrite && (
                        <Box sx={{ display: 'flex', gap: 2, mt: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                            <Check label="בדיקת חיבור (לפי הטופס)" run={() => api.wrTestProvider(payload())} />
                            {form.provider === 'meta' && <Check label="רישום האפליקציה לאירועים" disabled={!form.meta_waba_id} run={() => api.wrMetaSubscribe(payload())} />}
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', flexWrap: 'wrap' }}>
                                <TextField size="small" label="שליחת בדיקה אל" value={testTo} onChange={e => setTestTo(e.target.value)} placeholder="0501234567" inputProps={{ dir: 'ltr' }} sx={{ width: 180 }}
                                    helperText={dirty ? 'לפי ההגדרות השמורות — שמרו קודם' : 'לפי ההגדרות השמורות'} />
                                <Check label="הודעה" disabled={testTo.replace(/\D/g, '').length < 9} run={() => api.wrTestSend(testTo)} />
                                {f.templates.name && <Check label="התבנית" disabled={testTo.replace(/\D/g, '').length < 9} run={() => api.wrTestSend(testTo, true)} />}
                            </Box>
                        </Box>
                    )}
                </Section>

                <Section prefix="wr" id="technicians" title="טכנאים" desc="משתמשי הפורטל שמקבלים תמונות. לכל טכנאי יכול להיות ערוץ פתוח אחד בכל רגע; לקוח שבוחר טכנאי עסוק מקבל הודעה ובוחר אחר. נשמר בנפרד מיתר ההגדרות.">
                    <Technicians canWrite={canWrite} />
                </Section>

                <Section prefix="wr" id="services" title="שירותים ופקודות" desc="ההודעה הראשונה של לקוח פותחת תפריט שירותים; כל בחירה היא כפתור, וגם הקלדה עובדת">
                    <Grid>
                        <TextField size="small" label="שם השירות «שליחת תמונות לטכנאי» (כפתור, עד 20 תווים)" value={f.services.photos_to_tech.label} disabled={ro}
                            onChange={e => setFlow('services', { photos_to_tech: { ...f.services.photos_to_tech, label: e.target.value } })} />
                        <Box>
                            <FormControlLabel disabled={ro} label="השירות פעיל" control={<Checkbox checked={f.services.photos_to_tech.enabled} onChange={e => setFlow('services', { photos_to_tech: { ...f.services.photos_to_tech, enabled: e.target.checked } })} />} />
                            <FormControlLabel disabled={ro} label="כשיש שירות אחד — לדלג על התפריט ולהציג מיד את הטכנאים" control={<Checkbox checked={f.services.skip_single} onChange={e => setFlow('services', { skip_single: e.target.checked })} />} />
                        </Box>
                    </Grid>
                    <Typography variant="subtitle2" sx={{ mt: 2, mb: 1 }}>מילים של הלקוח</Typography>
                    <Grid cols={4}>
                        <Words label="סיום ושליחת התמונות" value={c.finish} disabled={ro} onChange={v => setFlow('commands', { finish: v })} help="הראשונה — הכיתוב על הכפתור" />
                        <Words label="ביטול" value={c.cancel} disabled={ro} onChange={v => setFlow('commands', { cancel: v })} help="לפני שהערוץ נפתח — ביטול; אחר כך — סגירה" />
                        <Words label="סגירת השיחה" value={c.close} disabled={ro} onChange={v => setFlow('commands', { close: v })} help="גם הטכנאי סוגר בה את הערוץ" />
                        <Words label="עוד טכנאים (דף הבא)" value={c.more} disabled={ro} onChange={v => setFlow('commands', { more: v })} help="כשיש יותר מ-10 טכנאים" />
                    </Grid>
                    <Typography variant="subtitle2" sx={{ mt: 2, mb: 1 }}>מילים של הטכנאי</Typography>
                    <Grid cols={4}>
                        <Words label="כן" value={c.yes} disabled={ro} onChange={v => setFlow('commands', { yes: v })} help="פתיחת ערוץ / סגירה אחרי חוסר פעילות" />
                        <Words label="לא" value={c.no} disabled={ro} onChange={v => setFlow('commands', { no: v })} />
                        <Words label="זמין" value={c.available} disabled={ro} onChange={v => setFlow('commands', { available: v })} help="חוזר לרשימה ללקוחות" />
                        <Words label="לא זמין" value={c.unavailable} disabled={ro} onChange={v => setFlow('commands', { unavailable: v })} help="יוצא מהרשימה ללקוחות" />
                    </Grid>
                    <FormControlLabel disabled={ro} sx={{ mt: 1 }} label="להתעלם מסימני פיסוק ואימוג'י בפקודות" control={<Checkbox checked={f.match.ignore_punctuation} onChange={e => setFlow('match', { ignore_punctuation: e.target.checked })} />} />
                    <FormControlLabel disabled={ro} sx={{ mt: 1 }} label="בחירות ככפתורים (Meta: עד 3 כפתורים או רשימה עד 10)" control={<Switch checked={f.interaction.buttons} onChange={e => setFlow('interaction', { buttons: e.target.checked })} />} />
                </Section>

                <Section prefix="wr" id="photos" title="תמונות" desc="מה הלקוח שולח לפני «סיימתי» ומה עובר כשהערוץ פתוח">
                    <FormControlLabel disabled={ro} control={<Switch checked={f.photos.collect_first} onChange={e => setFlow('photos', { collect_first: e.target.checked })} />}
                        label={<Box><Typography fontWeight={600}>איסוף עד «{c.finish[0]}»</Typography><Typography variant="caption" color="text.secondary">
                            הלקוח שולח תמונות (וטקסט), לוחץ «{c.finish[0]}», והכול מגיע לטכנאי יחד. כבוי — כל הודעה עוברת מיד.</Typography></Box>} />
                    <Grid cols={3}>
                        {num('מקסימום תמונות', f.photos.max_photos, v => setFlow('photos', { max_photos: v }), 1, 20)}
                        {num('גודל מקסימלי לקובץ (MB)', f.photos.max_mb, v => setFlow('photos', { max_mb: v }), 1, 100)}
                    </Grid>
                    <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, mt: 1 }}>
                        {kinds('מה נאסף לפני «סיימתי»', f.photos.kinds, v => setFlow('photos', { kinds: v }))}
                        {kinds('מה עובר כשהערוץ פתוח (בנוסף לטקסט)', f.photos.kinds_open, v => setFlow('photos', { kinds_open: v }))}
                    </Box>
                    <Box>
                        <FormControlLabel disabled={ro || !f.photos.collect_first} label="טקסט לפני «סיימתי» נשלח יחד עם התמונות (אחרת — מיד)" control={<Checkbox checked={f.photos.collect_texts} onChange={e => setFlow('photos', { collect_texts: e.target.checked })} />} />
                        <FormControlLabel disabled={ro || !f.photos.collect_first} label="תמונות שממתינות נשלחות לבד כשאין פעילות (לפני «לסגור?»)" control={<Checkbox checked={f.photos.send_on_idle} onChange={e => setFlow('photos', { send_on_idle: e.target.checked })} />} />
                        <Typography variant="caption" color="text.secondary">כל הקבצים נשמרים עם השיחה (גם אחרי ההעברה). ניקוי קבצים ישנים — כפתור «ניקוי קבצים» בראש הדף «ערוצים ויומן».</Typography>
                    </Box>
                </Section>

                <Section prefix="wr" id="timers" title="זמנים" desc="כל הזמנים נבדקים כל 5 שניות">
                    <Grid cols={3}>
                        {num('תשובת הטכנאי לבקשה (שניות)', f.timers.consent_seconds, v => setFlow('timers', { consent_seconds: v }), 15, 3600, 'אחר כך — תזכורת לטכנאי ו«מנסים ליצור קשר» ללקוח', 'wr-consent-seconds')}
                        {num('אחרי התזכורת (שניות)', f.timers.consent_retry_seconds, v => setFlow('timers', { consent_retry_seconds: v }), 15, 3600, 'אחר כך — «הטכנאי לא זמין» ללקוח', 'wr-consent-retry')}
                        {num('חוסר פעילות בערוץ (דקות)', f.timers.inactivity_minutes, v => setFlow('timers', { inactivity_minutes: v }), 1, 1440, 'אין הודעות משני הצדדים — הטכנאי נשאל אם לסגור')}
                        {num('בלי תשובה ל«לסגור?» (דקות)', f.timers.close_answer_minutes, v => setFlow('timers', { close_answer_minutes: v }), 0, 1440, '0 = הערוץ נשאר פתוח עד תשובה')}
                        {num('בחירת שירות / טכנאי (דקות)', f.timers.menu_timeout_minutes, v => setFlow('timers', { menu_timeout_minutes: v }), 1, 1440, 'לקוח שלא בחר — הפנייה נסגרת')}
                        <Box>
                            <FormControlLabel disabled={ro || !f.interaction.buttons} label="כפתורי «סיימתי / ביטול» אחרי הפסקה" control={<Checkbox checked={f.timers.collect_prompt} onChange={e => setFlow('timers', { collect_prompt: e.target.checked })} />} />
                            {num('אחרי כמה שניות של שקט', f.timers.collect_prompt_seconds, v => setFlow('timers', { collect_prompt_seconds: v }), 3, 600)}
                        </Box>
                        <Box>
                            <FormControlLabel disabled={ro || !f.interaction.buttons} label="בערוץ פתוח: תזכורת «הערוץ פתוח» עם כפתור «סגירה» אחרי הפסקה"
                                control={<Checkbox checked={f.timers.open_prompt} onChange={e => setFlow('timers', { open_prompt: e.target.checked })} />} />
                            {num('אחרי כמה שניות של שקט', f.timers.open_prompt_seconds, v => setFlow('timers', { open_prompt_seconds: v }), 5, 3600,
                                'פעם אחת בכל הפסקה — כדי שכפתור הסגירה יהיה תמיד בתחתית הצ׳אט. הטקסטים: «הודעות» ← «תזכורת: הערוץ פתוח»')}
                        </Box>
                    </Grid>
                </Section>

                <Section prefix="wr" id="relay" title="העברת הודעות" desc="מה מופיע לפני כל הודעה שעוברת, ומי יכול לסגור">
                    <Grid>
                        <TextField size="small" label="לפני הודעה של לקוח (אצל הטכנאי)" value={f.relay.client_prefix} disabled={ro} onChange={e => setFlow('relay', { client_prefix: e.target.value })} helperText="ריק = בלי; {client_name}, {client_phone}" />
                        <TextField size="small" label="לפני הודעה של טכנאי (אצל הלקוח)" value={f.relay.tech_prefix} disabled={ro} onChange={e => setFlow('relay', { tech_prefix: e.target.value })} helperText="ריק = בלי; {tech_name}" />
                    </Grid>
                    <Box sx={{ mt: 1 }}>
                        <FormControlLabel disabled={ro} label={`הלקוח יכול לסגור ערוץ פתוח («${c.cancel[0]}» / «${c.close[0]}»)`} control={<Checkbox checked={f.relay.client_can_close} onChange={e => setFlow('relay', { client_can_close: e.target.checked })} />} />
                        <FormControlLabel disabled={ro} label="להודיע ללקוח כשהטכנאי / הטיימר סוגר" control={<Checkbox checked={f.relay.notify_client_on_close} onChange={e => setFlow('relay', { notify_client_on_close: e.target.checked })} />} />
                        <FormControlLabel disabled={ro} label="להציג לטכנאי את הטלפון של הלקוח ({client_phone})" control={<Checkbox checked={f.relay.show_client_phone} onChange={e => setFlow('relay', { show_client_phone: e.target.checked })} />} />
                    </Box>
                </Section>

                <Section prefix="wr" id="templates" title="תבנית Meta להודעה הראשונה לטכנאי"
                    desc="WhatsApp מאפשר לבוט לפנות ראשון רק בתבנית מאושרת, אם הטכנאי לא כתב לבוט ב-24 השעות האחרונות. בתוך החלון נשלחת ההודעה הרגילה עם כפתורים."
                    actions={<Switch checked={f.templates.enabled} disabled={ro} onChange={e => setFlow('templates', { enabled: e.target.checked })} inputProps={{ 'aria-label': 'שימוש בתבנית' }} />}>
                    <Grid cols={3}>
                        <TextField size="small" label="שם התבנית ב-Meta" value={f.templates.name} disabled={ro || !f.templates.enabled} onChange={e => setFlow('templates', { name: e.target.value.trim() })} inputProps={{ dir: 'ltr' }} placeholder="tech_channel_request" />
                        <TextField size="small" label="שפה" value={f.templates.language} disabled={ro || !f.templates.enabled} onChange={e => setFlow('templates', { language: e.target.value })} inputProps={{ dir: 'ltr' }} helperText="he / en_US — כמו בתבנית" />
                        {num('חלון (שעות)', f.templates.window_hours, v => setFlow('templates', { window_hours: v }), 1, 24, 'מעבר לזה — תבנית (ב-Meta: 24)')}
                    </Grid>
                    <Box sx={{ mt: 1 }}>
                        <Words label="ערכי המשתנים {{1}}, {{2}}… בגוף התבנית" value={f.templates.params} disabled={ro || !f.templates.enabled} onChange={v => setFlow('templates', { params: v })}
                            help="לפי הסדר; אפשר {client_name}, {client_phone}, {tech_name}, {ref}" />
                    </Box>
                    <Alert severity="info" sx={{ mt: 1.5 }}>
                        ב-WhatsApp Manager ← Message templates צרו תבנית מסוג Utility, למשל: «לקוח/ה {'{{1}}'} מבקש/ת לשלוח לך תמונות. לפתוח ערוץ?»,
                        עם שני כפתורי Quick reply: «{c.yes[0]}» ו«{c.no[0]}» (בדיוק כמו המילים של הטכנאי). אחרי האישור הזינו את שמה כאן ובדקו ב«שליחת בדיקה ← התבנית».
                        {!f.templates.enabled && ' בלי תבנית — טכנאי שלא כתב לבוט 24 שעות לא יקבל את הבקשה, והלקוח יקבל «לא ניתן לפנות לטכנאי».'}
                    </Alert>
                </Section>

                <Section prefix="wr" id="messages" title="הודעות הבוט" desc="כל הודעה ניתנת לכיבוי ולעריכה; שדות בסוגריים מסולסלים מוחלפים בערכים. מספר הטכנאי לא זמין כשדה — הוא לא נשלח ללקוחות.">
                    {(['client', 'tech'] as const).map(aud => (
                        <Box key={aud} sx={{ mb: 2 }}>
                            <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 1 }}>{aud === 'client' ? 'ללקוח' : 'לטכנאי'}</Typography>
                            {messages.filter(m => m.audience === aud).map(m => (
                                <MessageRow key={m.key} meta={m} value={f.messages[m.key] || { enabled: m.default_enabled, text: m.default_text }} vals={vals}
                                    placeholders={s.catalog.placeholders} disabled={ro} onChange={v => setForm({ ...form, flow: { ...f, messages: { ...f.messages, [m.key]: v } } })} />
                            ))}
                        </Box>
                    ))}
                </Section>

                <Section prefix="wr" id="alerts" title="התראות לצוות" desc="מייל (דרך שרת הדואר של המערכת) כשלא ניתן לפנות לטכנאי או כשיש תקלה">
                    <TextField fullWidth size="small" label="כתובות לקבלת התראות" value={form.alert_emails || ''} disabled={ro} onChange={e => set('alert_emails', e.target.value)} inputProps={{ dir: 'ltr' }} helperText="כמה כתובות מופרדות בפסיק; ריק = בלי התראות" />
                </Section>
                {s.updated_by && <Typography variant="caption" color="text.secondary">עודכן לאחרונה ע״י {s.updated_by}{s.updated_at ? `, ${new Date(s.updated_at).toLocaleString('he-IL')}` : ''}</Typography>}
            </Box>

            <Paper variant="outlined" component="nav" aria-label="חלקי ההגדרות" sx={{ width: 210, flexShrink: 0, position: 'sticky', top: 80, borderRadius: 3, p: 1.5, display: { xs: 'none', lg: 'block' } }}>
                {NAV.map(([id, l]) => <Button key={id} fullWidth sx={{ justifyContent: 'flex-start' }} onClick={() => document.getElementById(`wr-${id}`)?.scrollIntoView({ behavior: 'smooth' })}>{l}</Button>)}
                {canWrite && (
                    <Box sx={{ mt: 1.5, display: 'flex', flexDirection: 'column', gap: 1 }}>
                        <Button variant="contained" onClick={save} disabled={busy || !dirty} data-testid="wr-save">{busy ? 'שומר…' : 'שמירה'}</Button>
                        {dirty && <Button onClick={() => apply(s)} disabled={busy}>ביטול שינויים</Button>}
                        <Typography variant="caption" color="text.secondary">הטכנאים נשמרים בכפתור שלהם</Typography>
                    </Box>
                )}
            </Paper>
            {canWrite && dirty && (
                <Paper elevation={6} sx={{ position: 'fixed', bottom: 16, insetInlineStart: '50%', transform: 'translateX(50%)', px: 2, py: 1, borderRadius: 3, display: { xs: 'flex', lg: 'none' }, gap: 1, zIndex: 10 }}>
                    <Button variant="contained" onClick={save} disabled={busy}>שמירה</Button>
                    <Button onClick={() => apply(s)} disabled={busy}>ביטול</Button>
                </Paper>
            )}
        </Box>
    );
};

