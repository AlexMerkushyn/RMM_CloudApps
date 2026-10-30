/**
 * Creator: the e-mails sent to users — login details of a new user and the password reset
 * (backend services/user_mail.py). Subject, text with placeholders, one attachment, preview,
 * a test e-mail to yourself and "back to the default text".
 */
import React, { useEffect, useRef, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, DialogActions, DialogContent, DialogTitle, IconButton, Paper,
    Tab, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import { AttachFile as AttachIcon, DeleteOutline as DeleteIcon, RestartAlt as DefaultIcon, Send as SendIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type MailTemplate } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { PanelOrDialog } from '../Admin/PanelOrDialog';

const PLACEHOLDER_LABELS: Record<string, string> = {
    name: 'שם המשתמש המלא', username: 'שם משתמש', email: 'דוא"ל', password: 'סיסמה זמנית',
    portal_url: 'כתובת הפורטל', admin: 'מי שיצר / איפס', duo_step: 'שלב Duo (לפי המשתמש: «כבר מופעל» או «להפעיל בעצמכם»)',
};

export const MailTemplatesDialog: React.FC<{ open: boolean; onClose: () => void; inline?: boolean }> = ({ open, onClose, inline }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [templates, setTemplates] = useState<MailTemplate[]>([]);
    const [placeholders, setPlaceholders] = useState<string[]>([]);
    const [portalUrl, setPortalUrl] = useState('');
    const [tab, setTab] = useState(0);
    const [subject, setSubject] = useState('');
    const [body, setBody] = useState('');
    const [busy, setBusy] = useState<string | null>(null);
    const bodyRef = useRef<HTMLTextAreaElement>(null);
    const fileRef = useRef<HTMLInputElement>(null);
    const t = templates[tab];
    const dirty = !!t && (subject !== t.subject || body !== t.body);

    useEffect(() => {
        if (!open) return;
        api.getMailTemplates().then(d => {
            setTemplates(d.templates);
            setPlaceholders(d.placeholders);
            setPortalUrl(d.portal_url);
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת התבניות'), { variant: 'error' }));
    }, [open, enqueueSnackbar]);
    useEffect(() => {
        if (t) { setSubject(t.subject); setBody(t.body); }
    }, [t]);

    const replace = (updated: MailTemplate) => setTemplates(ts => ts.map(x => (x.key === updated.key ? updated : x)));
    const switchTab = (i: number) => {
        if (dirty && !window.confirm('יש שינויים שלא נשמרו בתבנית הזו. לעבור בלי לשמור?')) return;
        setTab(i);
    };
    const run = async (name: string, fn: () => Promise<void>) => {
        setBusy(name);
        try { await fn(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(null); }
    };
    const save = () => run('save', async () => {
        replace(await api.saveMailTemplate(t.key, subject, body));
        enqueueSnackbar('התבנית נשמרה', { variant: 'success' });
    });
    const toDefault = () => {
        if (!window.confirm('להחזיר את הנושא והטקסט לברירת המחדל?')) return;
        run('default', async () => {
            replace(await api.saveMailTemplate(t.key, '', ''));
            enqueueSnackbar('הוחזר טקסט ברירת המחדל', { variant: 'success' });
        });
    };
    const insert = (ph: string) => {
        const el = bodyRef.current;
        const token = `{${ph}}`;
        const start = el?.selectionStart ?? body.length;
        const end = el?.selectionEnd ?? start;
        setBody(body.slice(0, start) + token + body.slice(end));
        window.setTimeout(() => { el?.focus(); el?.setSelectionRange(start + token.length, start + token.length); });
    };
    const sample: Record<string, string> = {
        name: 'ישראל ישראלי', username: 'israel', email: 'israel@example.com', password: 'Temp-Example-2026',
        portal_url: portalUrl || 'https://portal.example.com', admin: 'מנהל המערכת', duo_step: 'חובה להפעיל אימות דו-שלבי (Duo) — ההוראות לפי המשתמש',
    };
    const fill = (s: string) => s.replace(/\{(\w+)\}/g, (m, k) => (k in sample ? sample[k] : m));

    return (
        <PanelOrDialog inline={inline} open={open} onClose={() => (!dirty || window.confirm('לסגור בלי לשמור?')) && onClose()} fullWidth maxWidth="lg" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700, pb: 0.5 }}>מיילים למשתמשים</DialogTitle>
            <Box sx={{ px: 3 }}>
                <Typography variant="body2" color="text.secondary">
                    נשלחים לכתובת המשתמש כשנפתח משתמש חדש וכשמאפסים לו סיסמה (אפשר לבטל בכל פעם בתיבת הסימון). שדה ריק = טקסט ברירת המחדל.
                </Typography>
                <Tabs value={tab} onChange={(_, v) => switchTab(v)} sx={{ mt: 1 }}>
                    {templates.map(x => <Tab key={x.key} label={x.title} />)}
                </Tabs>
            </Box>
            <DialogContent dividers>
                {!t ? <Box textAlign="center" py={4}><CircularProgress /></Box> : (
                    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, gap: 2.5 }}>
                        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                            <TextField label="נושא" size="small" value={subject} onChange={e => setSubject(e.target.value)} inputProps={{ maxLength: 300 }}
                                helperText={!t.custom_subject && subject === t.default_subject ? 'נושא ברירת המחדל' : undefined} />
                            <TextField label="תוכן המייל" multiline minRows={16} value={body} onChange={e => setBody(e.target.value)} inputRef={bodyRef}
                                inputProps={{ maxLength: 20000 }} helperText={!t.custom_body && body === t.default_body ? 'טקסט ברירת המחדל — כולל הוראות כניסה ראשונה והפעלת Duo' : 'טקסט רגיל; קישורים הופכים ללחיצים'} />
                            <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                                <Typography variant="caption" color="text.secondary">הוספת שדה:</Typography>
                                {placeholders.map(ph => (
                                    <Chip key={ph} size="small" variant="outlined" onClick={() => insert(ph)}
                                        label={<>{PLACEHOLDER_LABELS[ph] || ph} <code dir="ltr">{`{${ph}}`}</code></>} />
                                ))}
                            </Box>
                            {!body.includes('{password}') && (
                                <Alert severity="warning">הטקסט לא כולל את <code dir="ltr">{'{password}'}</code> — המשתמש לא יקבל את הסיסמה הזמנית במייל.</Alert>
                            )}
                            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                <AttachIcon color="action" />
                                <Typography variant="body2" sx={{ flex: 1 }}>
                                    {t.attachment_name
                                        ? <>קובץ מצורף: <b><bdi>{t.attachment_name}</bdi></b> ({Math.max(1, Math.round(t.attachment_size / 1024))} KB)</>
                                        : 'אין קובץ מצורף (למשל מדריך התקנת Duo, עד 10MB)'}
                                </Typography>
                                {t.attachment_name && (
                                    <Tooltip title="הסרת הקובץ">
                                        <IconButton size="small" color="error" aria-label="הסרת הקובץ המצורף"
                                            onClick={() => run('detach', async () => { replace(await api.deleteMailTemplateAttachment(t.key)); })}>
                                            <DeleteIcon fontSize="small" />
                                        </IconButton>
                                    </Tooltip>
                                )}
                                <Button size="small" variant="outlined" onClick={() => fileRef.current?.click()} disabled={busy === 'attach'}
                                    startIcon={busy === 'attach' ? <CircularProgress size={14} /> : <AttachIcon />}>
                                    {t.attachment_name ? 'החלפת קובץ' : 'צירוף קובץ'}
                                </Button>
                                <input ref={fileRef} type="file" hidden onChange={e => {
                                    const f = e.target.files?.[0];
                                    e.target.value = '';
                                    if (f) run('attach', async () => { replace(await api.uploadMailTemplateAttachment(t.key, f)); enqueueSnackbar('הקובץ צורף לתבנית', { variant: 'success' }); });
                                }} />
                            </Paper>
                            {t.updated_by && <Typography variant="caption" color="text.secondary">עודכן לאחרונה על ידי {t.updated_by}{t.updated_at ? `, ${new Date(t.updated_at + 'Z').toLocaleString('he-IL')}` : ''}</Typography>}
                        </Box>
                        <Box>
                            <Typography variant="subtitle2" sx={{ mb: 1 }}>תצוגה מקדימה (עם ערכים לדוגמה)</Typography>
                            <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'hidden' }}>
                                <Box sx={{ px: 2, py: 1.25, bgcolor: 'rgba(15,23,42,.04)', borderBottom: 1, borderColor: 'divider' }}>
                                    <Typography variant="body2"><b>נושא:</b> {fill(subject || t.default_subject)}</Typography>
                                    {t.attachment_name && <Typography variant="caption" color="text.secondary"><AttachIcon sx={{ fontSize: 14, verticalAlign: 'text-bottom', marginInlineEnd: 0.5 }} /><bdi>{t.attachment_name}</bdi></Typography>}
                                </Box>
                                <Box sx={{ p: 2, whiteSpace: 'pre-wrap', fontSize: 14, lineHeight: 1.7, maxHeight: '58vh', overflow: 'auto' }} dir="rtl">
                                    {fill(body || t.default_body)}
                                </Box>
                            </Paper>
                        </Box>
                    </Box>
                )}
            </DialogContent>
            <DialogActions sx={{ p: 2 }}>
                <Button startIcon={<DefaultIcon />} onClick={toDefault} disabled={!t || (!t.custom_body && !t.custom_subject) || !!busy}>ברירת מחדל</Button>
                <Tooltip title={dirty ? 'הבדיקה נשלחת לפי התבנית השמורה — שמרו קודם' : 'נשלח לכתובת שלך עם ערכים לדוגמה'}>
                    <span>
                        <Button startIcon={busy === 'test' ? <CircularProgress size={14} /> : <SendIcon />} disabled={!t || dirty || !!busy}
                            onClick={() => run('test', async () => { const r = await api.testMailTemplate(t.key); enqueueSnackbar(`מייל בדיקה נשלח אל ${r.to}`, { variant: 'success' }); })}>
                            שליחת בדיקה אליי
                        </Button>
                    </span>
                </Tooltip>
                <Box sx={{ flex: 1 }} />
                {!inline && <Button onClick={() => (!dirty || window.confirm('לסגור בלי לשמור?')) && onClose()}>סגירה</Button>}
                <Button variant="contained" onClick={save} disabled={!t || !dirty || !!busy}>שמירה</Button>
            </DialogActions>
        </PanelOrDialog>
    );
};
