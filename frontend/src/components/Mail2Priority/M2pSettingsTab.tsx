/**
 * Mail2Priority settings (ported from the original settings page / static/js/settings.js):
 * IMAP mailbox, attachments, auto-reply with SMTP, polling interval. The Priority connection and its MOCK mode are shared
 * («חיבורים משותפים» → «חיבור ל-Priority», routers/priority_connection.py, 2026-10-09) — shown here read-only with a link.
 * Passwords are never loaded: an empty field keeps the stored one.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, FormControlLabel, MenuItem,
    Paper, Switch, TextField, Typography,
} from '@mui/material';
import {
    AttachFile as AttachIcon, Bolt as PriorityIcon, Delete as DeleteIcon, ExpandMore as ExpandMoreIcon,
    MarkEmailRead as ImapIcon, Save as SaveIcon, Send as SendIcon, Settings as GeneralIcon, Sync as HowIcon,
    Reply as AutoReplyIcon, Block as IgnoreIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { Link } from 'react-router-dom';
import { api } from '../../api/client';
import type { M2pCheck, M2pSettings, M2pSettingsIn } from '../../types/mail2priority';
import { formatDateTime, m2pError } from './common';
import { AttachmentCheck, CheckButton } from './M2pChecks';

const PLACEHOLDERS: [string, string][] = [
    ['{ticket}', 'מספר קריאה'], ['{name}', 'שם איש הקשר'], ['{subject}', 'נושא'], ['{customer}', 'שם הלקוח'], ['{email}', 'דוא"ל'],
];

type Form = M2pSettingsIn;

const toForm = (s: M2pSettings): Form => ({
    priority_base_url: s.priority_base_url, priority_api_user: s.priority_api_user, priority_api_pass: '',
    imap_server: s.imap_server, imap_port: s.imap_port || 993, imap_email: s.imap_email, imap_password: '',
    imap_folder: s.imap_folder || 'INBOX', scan_since: s.scan_since,
    poll_interval_seconds: s.poll_interval_seconds || 60, is_mock_mode: s.is_mock_mode,
    attachments_restrict_enabled: s.attachments_restrict_enabled, attachments_allowed_ext: s.attachments_allowed_ext,
    attachments_max_mb: s.attachments_max_mb || 5,
    autoreply_enabled: s.autoreply_enabled, autoreply_from_name: s.autoreply_from_name,
    autoreply_subject: s.autoreply_subject, autoreply_body: s.autoreply_body, autoreply_daily_limit: s.autoreply_daily_limit ?? 3,
    smtp_server: s.smtp_server, smtp_port: s.smtp_port || 587, smtp_security: s.smtp_security || 'starttls',
    smtp_user: s.smtp_user, smtp_password: '', ignored_senders: s.ignored_senders || '',
});

const Section: React.FC<{ icon: React.ReactNode; title: string; desc?: string; children: React.ReactNode }> = ({ icon, title, desc, children }) => (
    <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'flex-start', mb: 2 }}>
            <Box sx={{ color: 'primary.main', mt: 0.25 }}>{icon}</Box>
            <Box>
                <Typography variant="subtitle1" fontWeight={700}>{title}</Typography>
                {desc && <Typography variant="body2" color="text.secondary">{desc}</Typography>}
            </Box>
        </Box>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>{children}</Box>
    </Paper>
);

const Row: React.FC<{ children: React.ReactNode }> = ({ children }) => (
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fit, minmax(200px, 1fr))' }, gap: 2 }}>{children}</Box>
);

const ltr = { dir: 'ltr' as const };

interface Props {
    canWrite: boolean;
    onModeChange: (isMock: boolean) => void;
}

const M2pSettingsTab: React.FC<Props> = ({ canWrite, onModeChange }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [saved, setSaved] = useState<M2pSettings | null>(null);
    const [form, setForm] = useState<Form | null>(null);
    const [dirty, setDirty] = useState(false);
    const [saving, setSaving] = useState(false);
    const [testTo, setTestTo] = useState('');
    const [testing, setTesting] = useState(false);
    const bodyRef = useRef<HTMLTextAreaElement>(null);
    const fileRef = useRef<HTMLInputElement>(null);

    const populate = (s: M2pSettings) => {
        setSaved(s);
        setForm(toForm(s));
        setDirty(false);
        onModeChange(s.is_mock_mode);
        setTestTo(v => v || s.imap_email || '');
    };

    useEffect(() => {
        api.m2pGetSettings().then(populate)
            .catch(err => enqueueSnackbar('שגיאה בטעינת ההגדרות: ' + m2pError(err), { variant: 'error' }));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useEffect(() => {
        const warn = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ''; } };
        window.addEventListener('beforeunload', warn);
        return () => window.removeEventListener('beforeunload', warn);
    }, [dirty]);

    if (!form || !saved) return <Box display="flex" justifyContent="center" mt={6}><CircularProgress /></Box>;

    const set = <K extends keyof Form>(key: K, value: Form[K]) => {
        setForm(f => (f ? { ...f, [key]: value } : f));
        setDirty(true);
    };
    const text = (key: keyof Form) => ({
        value: (form[key] ?? '') as string | number,
        onChange: (e: React.ChangeEvent<HTMLInputElement>) => set(key, e.target.value as never),
        disabled: !canWrite,
        fullWidth: true,
        size: 'small' as const,
    });
    const num = (key: keyof Form, fallback: number) => ({
        ...text(key),
        type: 'number',
        onChange: (e: React.ChangeEvent<HTMLInputElement>) => set(key, (e.target.value === '' ? '' : Number(e.target.value)) as never),
        onBlur: () => { if (!form[key]) set(key, fallback as never); },
    });
    const passwordField = (key: 'priority_api_pass' | 'imap_password', isSet: boolean, label: string) => (
        <TextField {...text(key)} type="password" label={label} autoComplete="new-password"
            placeholder={isSet ? '••••••••  (שמורה — השאר ריק כדי לא לשנות)' : 'סיסמה (מוצפנת בשמירה)'}
            helperText={<Box component="span" sx={{ color: isSet ? 'success.main' : 'warning.main' }}>{isSet ? '✓ סיסמה שמורה' : 'לא הוגדרה סיסמה'}</Box>} />
    );

    const save = async (e: React.FormEvent) => {
        e.preventDefault();
        // like the original: browser checks of URL / e-mail / number fields, the * fields are not enforced
        if (!(e.currentTarget as HTMLFormElement).reportValidity()) return;
        setSaving(true);
        try {
            const payload: Form = {
                ...form,
                priority_base_url: form.priority_base_url.trim(),
                priority_api_user: form.priority_api_user.trim(),
                imap_server: form.imap_server.trim(),
                imap_port: Number(form.imap_port) || 993,
                imap_email: form.imap_email.trim(),
                imap_folder: form.imap_folder.trim() || 'INBOX',
                scan_since: form.scan_since || null,
                poll_interval_seconds: Number(form.poll_interval_seconds) || 60,
                attachments_max_mb: Number(form.attachments_max_mb) || 5,
                autoreply_from_name: form.autoreply_from_name.trim(),
                autoreply_subject: form.autoreply_subject.trim(),
                autoreply_daily_limit: String(form.autoreply_daily_limit) === '' ? 3 : Number(form.autoreply_daily_limit),
                smtp_server: form.smtp_server.trim(),
                smtp_port: Number(form.smtp_port) || 587,
                smtp_user: form.smtp_user.trim(),
            };
            // the shared Priority connection is not saved from here (its own page) — the backend keeps it
            const { priority_base_url: _u, priority_api_user: _a, priority_api_pass: _p, is_mock_mode: _m, ...own } = payload;
            void _u; void _a; void _p; void _m;
            populate(await api.m2pSaveSettings(own as M2pSettingsIn));
            enqueueSnackbar('ההגדרות נשמרו בהצלחה', { variant: 'success' });
        } catch (err) {
            enqueueSnackbar('שגיאה בשמירת ההגדרות: ' + m2pError(err), { variant: 'error' });
        } finally {
            setSaving(false);
        }
    };

    const uploadFile = async (file?: File) => {
        if (!file) return;
        try {
            const s = await api.m2pUploadAutoreplyFile(file);
            setSaved(s);
            enqueueSnackbar('הקובץ נשמר', { variant: 'success' });
        } catch (err) {
            enqueueSnackbar(m2pError(err), { variant: 'error' });
        } finally {
            if (fileRef.current) fileRef.current.value = '';
        }
    };

    const removeFile = async () => {
        if (!window.confirm('להסיר את הקובץ מהמענה האוטומטי?')) return;
        try {
            setSaved(await api.m2pDeleteAutoreplyFile());
            enqueueSnackbar('הקובץ הוסר', { variant: 'success' });
        } catch (err) {
            enqueueSnackbar(m2pError(err), { variant: 'error' });
        }
    };

    const insertPlaceholder = (ph: string) => {
        const area = bodyRef.current;
        const value = form.autoreply_body;
        const start = area?.selectionStart ?? value.length;
        const end = area?.selectionEnd ?? start;
        set('autoreply_body', value.slice(0, start) + ph + value.slice(end));
        window.setTimeout(() => {
            area?.focus();
            area?.setSelectionRange(start + ph.length, start + ph.length);
        });
    };

    const sendTest = async () => {
        const to = testTo.trim();
        if (!to) { enqueueSnackbar('יש להזין כתובת לבדיקה', { variant: 'error' }); return; }
        if (dirty && !window.confirm('יש שינויים שלא נשמרו. הבדיקה תישלח לפי ההגדרות השמורות. להמשיך?')) return;
        setTesting(true);
        try {
            await api.m2pTestAutoreply(to);
            enqueueSnackbar(`מייל בדיקה נשלח אל ${to}`, { variant: 'success' });
        } catch (err) {
            enqueueSnackbar(m2pError(err), { variant: 'error' });
        } finally {
            setTesting(false);
        }
    };

    const autoreplyOff = !form.autoreply_enabled;

    // Connection tests use the typed values; an empty password means the stored one
    const imapBody = () => ({
        imap_server: form.imap_server, imap_port: Number(form.imap_port) || 993, imap_email: form.imap_email,
        imap_password: form.imap_password, imap_folder: form.imap_folder || 'INBOX', scan_since: form.scan_since || null,
    });
    const testImap = () => api.m2pTestImap(imapBody());
    const testSmtp = () => api.m2pTestSmtp({
        ...imapBody(), smtp_server: form.smtp_server, smtp_port: Number(form.smtp_port) || 587, smtp_security: form.smtp_security,
        smtp_user: form.smtp_user, smtp_password: form.smtp_password, autoreply_from_name: form.autoreply_from_name,
    });
    const testAgent = async (): Promise<M2pCheck> => {
        const [health, schedule, status] = await Promise.all([api.m2pHealth(), api.m2pWorkerSchedule(), api.m2pWorkerStatus()]);
        const details = [
            health.scheduler_running ? 'מתזמן הסריקות (Celery beat) פעיל' : '',
            schedule.next_run_at ? `סריקה הבאה: ${formatDateTime(schedule.next_run_at)}` : '',
            status.last_run_at ? `סריקה אחרונה: ${formatDateTime(status.last_run_at)}` : 'הסוכן עוד לא רץ',
            status.is_running ? 'סריקה מתבצעת כעת' : '',
        ].filter(Boolean);
        if (!health.scheduler_running) {
            return { ok: false, message: 'מתזמן הסריקות לא פעיל — יש להפעיל מחדש את שירות servicedesk-beat', details };
        }
        if (status.last_run_status === 'error' || status.last_run_status === 'partial') {
            const line = (status.last_run_log || '').split('\n').find(l => l.includes('💥') || l.includes('❌'));
            return { ok: false, message: 'הסוכן פועל, אבל הסריקה האחרונה הסתיימה עם שגיאות', details: line ? [...details, line.trim()] : details };
        }
        return { ok: true, message: 'הסוכן פועל תקין', details };
    };

    return (
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 1fr) 380px' }, gap: 2, alignItems: 'start' }}>
            <Box component="form" onSubmit={save} noValidate>
                {!canWrite && <Alert severity="info" sx={{ mb: 2 }}>צפייה בלבד — אין לך הרשאת עריכה להגדרות.</Alert>}

                <Section icon={<PriorityIcon />} title="חיבור ל-Priority" desc="משותף ל-Mail2Priority, WhatsApp וסנכרון העובדים — מוגדר במקום אחד">
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }} data-testid="m2p-priority-shared">
                        <Box sx={{ flex: 1, minWidth: 220 }}>
                            {saved.priority_base_url
                                ? <Typography variant="body2" dir="ltr" sx={{ textAlign: 'right', wordBreak: 'break-all' }}>{saved.priority_api_user} @ {saved.priority_base_url}</Typography>
                                : <Typography variant="body2" color="error">החיבור ל-Priority עוד לא הוגדר</Typography>}
                        </Box>
                        <Chip size="small" color={saved.is_mock_mode ? 'warning' : 'success'} label={saved.is_mock_mode ? 'MOCK' : 'LIVE'} sx={{ fontWeight: 700 }} />
                        <Button component={Link} to="/admin/modules/priority" variant="outlined" size="small">להגדרות החיבור</Button>
                    </Box>
                </Section>

                <Section icon={<ImapIcon />} title="הגדרות תיבת דואר IMAP" desc="חשבון הדואר שיסרק לקריאות חדשות">
                    <Row>
                        <TextField {...text('imap_server')} InputLabelProps={{ required: true }} label="שרת IMAP" placeholder="mail.company.co.il" inputProps={ltr} autoComplete="off" />
                        <TextField {...num('imap_port', 993)} label="פורט" inputProps={{ ...ltr, min: 1, max: 65535 }} helperText="993 = SSL | 143 = STARTTLS" />
                    </Row>
                    <Row>
                        <TextField {...text('imap_email')} InputLabelProps={{ required: true }} label="כתובת דואר אלקטרוני" type="email" placeholder="support@company.com" inputProps={ltr} autoComplete="off" />
                        {passwordField('imap_password', saved.imap_password_is_set, 'סיסמת IMAP')}
                    </Row>
                    <Row>
                        <TextField {...text('imap_folder')} label="תיקיית IMAP לסריקה" placeholder="INBOX" inputProps={ltr} helperText="לרוב INBOX" />
                        <TextField {...text('scan_since')} type="date" label="לעבד מיילים החל מתאריך" InputLabelProps={{ shrink: true }} inputProps={ltr}
                            helperText="נסרקים כל המיילים בתיקייה (גם שנקראו) מתאריך זה; ישנים יותר לא יעובדו" />
                    </Row>
                    {canWrite && <CheckButton label="בדוק תיבת דואר" run={testImap} />}
                </Section>

                <Section icon={<AttachIcon />} title="קבצים מצורפים"
                    desc="אילו קבצים מהמייל יצורפו לקריאה. תמונות מגוף המייל (חתימה, תמונות בתוך הטקסט) לא מצורפות אף פעם.">
                    <TextField {...num('attachments_max_mb', 5)} label="גודל מרבי לכל קובץ (MB)" inputProps={{ ...ltr, min: 1, max: 100, step: 1 }} sx={{ maxWidth: 320 }}
                        helperText="קובץ גדול יותר לא יצורף לקריאה, והדבר יצוין ביומן המיילים · ברירת מחדל 5" />
                    <FormControlLabel disabled={!canWrite} control={<Switch checked={form.attachments_restrict_enabled}
                        onChange={e => set('attachments_restrict_enabled', e.target.checked)} />}
                        label={<Box><Typography fontWeight={600}>הגבלת סוגי קבצים</Typography>
                            <Typography variant="body2" color="text.secondary">כאשר פעיל — יצורפו לקריאה רק קבצים עם הסיומות שברשימה. קובץ אחר לא יצורף, והדבר יצוין ביומן המיילים.</Typography></Box>} />
                    <TextField {...text('attachments_allowed_ext')} disabled={!canWrite || !form.attachments_restrict_enabled} multiline minRows={2}
                        label="סיומות מותרות" placeholder="pdf, docx, xlsx, jpg, png" inputProps={{ ...ltr, spellCheck: false }}
                        helperText="מופרדות בפסיק או ברווח, בלי נקודה. לדוגמה: pdf, docx, jpg" />
                    <AttachmentCheck restrict={form.attachments_restrict_enabled} allowed={form.attachments_allowed_ext} maxMb={Number(form.attachments_max_mb) || 5} />
                </Section>

                <Section icon={<IgnoreIcon />} title="שולחים שהמערכת מתעלמת מהם"
                    desc="מייל מהשולחים האלה לא יפתח קריאה חדשה ויישאר בתיקייה כמו שהוא. אם זו תשובה לקריאה קיימת — מספר הקריאה בנושא, או תשובה למייל שכבר נקלט לקריאה — היא תתווסף לקריאה כרגיל.">
                    <TextField {...text('ignored_senders')} disabled={!canWrite} multiline minRows={3} maxRows={12}
                        label="כתובות ודומיינים" placeholder={'supplier@example.com\n@newsletter.example.com'} inputProps={{ ...ltr, spellCheck: false, 'data-testid': 'm2p-ignored' }}
                        helperText="כתובת אחת בכל שורה, או ‎@domain‎ לכל הכתובות של דומיין (כולל תתי-דומיינים). במסך המיילים הם יסומנו «התעלמות»." />
                </Section>

                <Section icon={<AutoReplyIcon />} title="מענה אוטומטי ללקוח" desc="נשלח ללקוח מיד לאחר פתיחת קריאה חדשה, מאותה תיבת דואר.">
                    <FormControlLabel disabled={!canWrite} control={<Switch checked={form.autoreply_enabled} onChange={e => set('autoreply_enabled', e.target.checked)} />}
                        label={<Box><Typography fontWeight={600}>שליחת מענה אוטומטי</Typography>
                            <Typography variant="body2" color="text.secondary">
                                רק כשנפתחת קריאה חדשה (לא על תגובה לקריאה קיימת ולא על מיילים שנדחו). לא נשלח למיילים אוטומטיים,
                                לכתובות no-reply ולתיבת המערכת עצמה. במצב MOCK המענה לא נשלח — רק נרשם בלוג.
                            </Typography></Box>} />
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, opacity: autoreplyOff ? 0.55 : 1 }}>
                        <Row>
                            <TextField {...text('autoreply_from_name')} label="שם השולח" placeholder="לדוגמה: תמיכה — Cloudapps" inputProps={{ maxLength: 100 }}
                                helperText={`הכתובת: ${saved.imap_email || 'כתובת תיבת הדואר'}`} />
                            <TextField {...text('autoreply_subject')} label="נושא" inputProps={{ maxLength: 300, dir: 'auto' }}
                                helperText={<>מומלץ להשאיר <code dir="ltr">[{'{ticket}'}]</code> — תשובת הלקוח תתווסף אוטומטית לקריאה</>} />
                        </Row>
                        <TextField {...text('autoreply_daily_limit')} label="מגבלת מענים אוטומטיים ליום לכל נמען" type="number"
                            inputProps={{ ...ltr, min: 0, max: 1000 }} sx={{ maxWidth: 320 }}
                            helperText="ברירת מחדל 3. 0 = ללא הגבלה. המענה נשלח רק לכתובת של איש הקשר שנמצא ב-Priority (לא ל-Reply-To)." />
                        <Box>
                            <TextField {...text('autoreply_body')} label="תוכן המייל" multiline minRows={9} inputRef={bodyRef} inputProps={{ dir: 'auto' }} />
                            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 1 }}>
                                <Typography variant="body2" color="text.secondary">הוספת שדה:</Typography>
                                {PLACEHOLDERS.map(([ph, label]) => (
                                    <Chip key={ph} size="small" variant="outlined" disabled={!canWrite} onClick={() => insertPlaceholder(ph)}
                                        label={<>{label} <code dir="ltr">{ph}</code></>} />
                                ))}
                            </Box>
                        </Box>
                        <Box>
                            <Typography variant="body2" fontWeight={600} sx={{ mb: 0.5 }}>קובץ מצורף למענה</Typography>
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Typography color={saved.autoreply_attachment_name ? 'text.primary' : 'text.secondary'}>
                                    {saved.autoreply_attachment_name
                                        ? `📄 ${saved.autoreply_attachment_name} (${Math.max(1, Math.round(saved.autoreply_attachment_size / 1024))} KB)`
                                        : 'אין קובץ'}
                                </Typography>
                                {canWrite && saved.autoreply_attachment_name && (
                                    <Button size="small" color="error" startIcon={<DeleteIcon />} onClick={removeFile}>הסר</Button>
                                )}
                                {canWrite && (
                                    <Button size="small" variant="outlined" component="label" startIcon={<AttachIcon />}>
                                        בחר קובץ…
                                        <input ref={fileRef} type="file" hidden onChange={e => uploadFile(e.target.files?.[0])} />
                                    </Button>
                                )}
                            </Box>
                            <Typography variant="caption" color="text.secondary">קובץ אחד עד 5MB (למשל טופס או הוראות). נשמר מיד עם הבחירה.</Typography>
                        </Box>
                        <Accordion variant="outlined" disableGutters>
                            <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography fontWeight={600}>שרת יוצא (SMTP)</Typography></AccordionSummary>
                            <AccordionDetails sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                                <Row>
                                    <TextField {...text('smtp_server')} label="שרת SMTP" placeholder={saved.imap_server || ''} inputProps={ltr} autoComplete="off" helperText="ריק = כמו שרת ה-IMAP" />
                                    <TextField {...num('smtp_port', 587)} label="פורט" inputProps={{ ...ltr, min: 1, max: 65535 }} helperText="587 = STARTTLS | 465 = SSL" />
                                    <TextField {...text('smtp_security')} select label="הצפנה" SelectProps={{ dir: 'ltr' }}>
                                        <MenuItem value="starttls">STARTTLS</MenuItem>
                                        <MenuItem value="ssl">SSL/TLS</MenuItem>
                                        <MenuItem value="none">ללא</MenuItem>
                                    </TextField>
                                </Row>
                                <Row>
                                    <TextField {...text('smtp_user')} label="שם משתמש SMTP" placeholder={saved.imap_email || ''} inputProps={ltr} autoComplete="off" helperText="ריק = כמו ב-IMAP" />
                                    <TextField {...text('smtp_password')} type="password" label="סיסמת SMTP" autoComplete="new-password"
                                        placeholder={saved.smtp_password_is_set ? '••••••••  (שמורה — השאר ריק כדי לא לשנות)' : 'כמו סיסמת IMAP'}
                                        helperText={saved.smtp_password_is_set ? '✓ סיסמה נפרדת שמורה' : 'ריק = כמו ב-IMAP'} />
                                </Row>
                                {canWrite && <CheckButton label="בדוק חיבור SMTP (בלי לשלוח)" run={testSmtp} />}
                            </AccordionDetails>
                        </Accordion>
                        {canWrite && (
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <TextField size="small" type="email" placeholder="כתובת לבדיקה" value={testTo} onChange={e => setTestTo(e.target.value)} inputProps={ltr} />
                                <Button variant="outlined" onClick={sendTest} disabled={testing}
                                    startIcon={testing ? <CircularProgress size={16} color="inherit" /> : <SendIcon />}>שלח מייל בדיקה</Button>
                                <Typography variant="caption" color="text.secondary">נשלח לפי ההגדרות השמורות, עם מספר קריאה לדוגמה</Typography>
                            </Box>
                        )}
                    </Box>
                </Section>

                <Section icon={<GeneralIcon />} title="הגדרות כלליות" desc="מרווח סריקה ומצב פעולה">
                    <TextField {...num('poll_interval_seconds', 60)} label="מרווח סריקת דואר (שניות)" inputProps={{ ...ltr, min: 10, max: 86400 }} sx={{ maxWidth: 320 }}
                        helperText="מינימום 10 שניות · ברירת מחדל 60" />
                    {saved.is_mock_mode && (
                        <Alert severity="warning"><strong>מצב MOCK:</strong> לא נוצרות קריאות שירות אמיתיות (מספר מדומה SC99999999). המעבר ל-LIVE — בהגדרות החיבור ל-Priority.</Alert>
                    )}
                    <CheckButton label="בדוק את סוכן הסריקה" run={testAgent} />
                </Section>

                {canWrite && (
                    <Box sx={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 2, position: 'sticky', bottom: 0, py: 1.5,
                        bgcolor: 'background.default', zIndex: 1 }}>
                        {dirty && <Typography variant="body2" color="text.secondary">יש שינויים שלא נשמרו</Typography>}
                        <Button type="submit" variant="contained" disabled={saving}
                            startIcon={saving ? <CircularProgress size={16} color="inherit" /> : <SaveIcon />}>שמור הגדרות</Button>
                    </Box>
                )}
            </Box>

            <Paper variant="outlined" sx={{ p: 2, position: { lg: 'sticky' }, top: { lg: 16 } }} component="aside" aria-label="כיצד המערכת עובדת">
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
                    <HowIcon color="primary" /><Typography variant="subtitle1" fontWeight={700}>כיצד המערכת עובדת?</Typography>
                </Box>
                <Box component="ol" sx={{ pr: 2.5, m: 0, '& li': { mb: 1, fontSize: 14 } }}>
                    <li>הסוכן סורק כל X שניות את <strong>כל</strong> המיילים בתיקייה (גם שנקראו) מתאריך ההתחלה; מיילים שכבר טופלו מדולגים.</li>
                    <li>נושא עם מספר קריאה (SC########) — גוף ההודעה והקבצים נוספים לקריאה והמייל עובר לתיקייה <strong>Priority</strong>; קריאה לא קיימת — <code>[Error]</code>.</li>
                    <li>מחפש את השולח ב-Priority (ללא תלות באותיות גדולות/קטנות). טופס מהאתר (Wix) או משידורית — לפי הדוא"ל בטופס, ואם לא נמצא — לפי מספר הטלפון.</li>
                    <li>פותח קריאה: איש קשר וטלפון של השולח, טכנאי <strong>מעבדה</strong>, נושא עד 24 תווים, קבצים מצורפים (בלי תמונות מגוף המייל; לפי רשימת הסיומות, אם הוגדרה). נכנס רק גוף ההודעה — בלי חתימה, ציטוט ועיצוב.</li>
                    <li>מעדכן את נושא המייל <code>[SC26000315] נושא</code> ומעביר אותו לתיקייה <strong>Priority</strong>.</li>
                </Box>
                <Typography variant="body2" fontWeight={700} sx={{ mt: 2, mb: 1 }}>מיילים שנשארים ב-INBOX</Typography>
                <Box component="table" sx={{ width: '100%', fontSize: 14, '& td': { py: 0.5, verticalAlign: 'top' }, '& td:first-of-type': { whiteSpace: 'nowrap', pl: 1 } }}>
                    <tbody>
                        <tr><td><code>[No client]</code></td><td>השולח לא נמצא ב-Priority</td></tr>
                        <tr><td><code>[Many Companies]</code></td><td>הכתובת משויכת לכמה לקוחות</td></tr>
                        <tr><td><code>[Error]</code></td><td>מספר הקריאה לא קיים / שגיאת Priority</td></tr>
                        <tr><td><code>[Shidurit]</code></td><td>לא ניתן לפתוח קריאה מהודעת שידורית</td></tr>
                    </tbody>
                </Box>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>ביומן המיילים אפשר ללחוץ «נסה שוב» כדי לעבד מייל כזה מחדש.</Typography>
            </Paper>
        </Box>
    );
};

export default M2pSettingsTab;
