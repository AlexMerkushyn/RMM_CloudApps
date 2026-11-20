/**
 * «ניהול» → «דואר יוצא»: the system SMTP (every service without its own SMTP sends through it), its notification
 * recipients («עוזר קולי» sends to them), where mail goes out from and (Creator) the e-mails to users.
 * (The per-company recipients / server of the «פתיחת קריאה» forms went with that module, 2026-11-20.) Backend: routers/smtp_config.py, services/system_mail.py.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
    Link, Paper, Table, TableBody, TableCell, TableRow, TextField, Typography,
} from '@mui/material';
import { Send as SendIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type MailOverview, type SmtpServerIn } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';
import { MailTemplatesDialog } from '../Users/MailTemplatesDialog';
import { SmtpServerForm } from './SmtpServerForm';
import { ReleaseMailSection } from './ReleaseMailSection';
import { RecipientsPicker } from '../Users/RecipientsPicker';
import { emptyServer, serverFrom, serverValid } from './smtpForm';

const SOURCE: Record<string, { label: string; color: 'primary' | 'secondary' | 'default'; link?: string; linkLabel?: string }> = {
    system: { label: 'שרת המערכת', color: 'primary' },
    domain_module: { label: 'הגדרה של המודול (מעקב דומיינים)', color: 'secondary', link: '/domains', linkLabel: 'להגדרות המודול' },
    own: { label: 'SMTP משלו', color: 'default', link: '/mail2priority/settings', linkLabel: 'להגדרות Mail2Priority' },
};

const Section: React.FC<{ title: string; subtitle?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; testId?: string }> =
    ({ title, subtitle, actions, children, testId }) => (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2.5 }} data-testid={testId}>
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Box sx={{ flex: 1, minWidth: 220 }}>
                    <Typography variant="h6" fontWeight={700}>{title}</Typography>
                    {subtitle && <Typography variant="body2" color="text.secondary">{subtitle}</Typography>}
                </Box>
                {actions}
            </Box>
            {children}
        </Paper>
    );

/** «שכחתי סיסמה» on the login page (owner 2026-10-22, services/password_help.py): who gets the request. */
const PasswordHelpSection: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<{ recipients: string[]; effective: string[] } | null>(null);
    const [value, setValue] = useState<string[]>([]);
    useEffect(() => { api.getPasswordHelp().then(d => { setData(d); setValue(d.recipients); }).catch(() => undefined); }, []);
    if (!data) return null;
    const dirty = value.join(',') !== data.recipients.join(',');
    return (
        <Section testId="mail-password-help" title="«שכחתי סיסמה» במסך הכניסה"
            subtitle="משתמש שלוחץ «שכחתי סיסמה» לא מקבל דבר בעצמו — הנמענים כאן מקבלים מייל עם שמו וקישור ל«משתמשים», ושם מאפסים לו סיסמה. ריק = כל משתמשי Creator הפעילים."
            actions={canWrite ? <Button variant="contained" size="small" disabled={!dirty} data-testid="password-help-save" onClick={async () => {
                try { const d = await api.setPasswordHelp(value); setData(d); setValue(d.recipients); enqueueSnackbar('נשמר', { variant: 'success' }); }
                catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
            }}>שמירה</Button> : undefined}>
            <RecipientsPicker value={value} onChange={setValue} disabled={!canWrite} label="מי מקבל את הבקשות" testid="password-help-recipients" />
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                כרגע נשלח אל: <span dir="ltr">{data.effective.join(', ') || '— (אין נמענים)'}</span>. בקשה לכל משתמש — לכל היותר פעם ברבע שעה; התשובה במסך הכניסה זהה תמיד (לא מגלה אם המשתמש קיים).
            </Typography>
        </Section>
    );
};

const TestDialog: React.FC<{ open: boolean; onClose: () => void; defaultTo: string; onSend: (to: string) => Promise<void> }> = ({ open, onClose, defaultTo, onSend }) => {
    const [to, setTo] = useState(defaultTo);
    const [busy, setBusy] = useState(false);
    useEffect(() => { if (open) setTo(defaultTo); }, [open, defaultTo]);
    return (
        <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="xs" fullWidth>
            <DialogTitle>שליחת מייל בדיקה</DialogTitle>
            <DialogContent>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>הבדיקה נשלחת לפי הערכים שבטופס (גם אם עוד לא נשמרו).</Typography>
                <TextField autoFocus fullWidth size="small" label="לכתובת" value={to} onChange={e => setTo(e.target.value)} inputProps={{ dir: 'ltr', 'data-testid': 'smtp-test-to' }} />
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                <Button variant="contained" disabled={busy || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to.trim())}
                    startIcon={busy ? <CircularProgress size={14} /> : <SendIcon />}
                    onClick={async () => { setBusy(true); try { await onSend(to.trim()); onClose(); } catch { /* shown by onSend */ } finally { setBusy(false); } }}>שליחה</Button>
            </DialogActions>
        </Dialog>
    );
};

export const MailSection: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'system.smtp', 'write');
    const [data, setData] = useState<MailOverview | null>(null);
    const [form, setForm] = useState<SmtpServerIn>(emptyServer());
    const [saved, setSaved] = useState<SmtpServerIn>(emptyServer());
    const [busy, setBusy] = useState(false);
    const [testOpen, setTestOpen] = useState(false);
    const dirty = JSON.stringify(form) !== JSON.stringify(saved);

    const load = useCallback(async () => {
        try {
            const d = await api.getMailOverview();
            setData(d);
            const f = d.system.host ? serverFrom(d.system) : emptyServer();
            setForm(f);
            setSaved(f);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הגדרות הדואר'), { variant: 'error' }); }
    }, [enqueueSnackbar]);

    useEffect(() => { load(); }, [load]);

    const save = async () => {
        setBusy(true);
        try {
            await api.saveGlobalSmtp(form);
            enqueueSnackbar('שרת הדואר היוצא נשמר', { variant: 'success' });
            await load();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' });
        } finally { setBusy(false); }
    };

    if (!data) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const sys = data.system;

    return (
        <Box>
            <Section testId="mail-system" title="שרת הדואר היוצא של המערכת"
                subtitle="כל שירות בפורטל ששולח מייל ואין לו הגדרת SMTP משלו שולח דרך השרת הזה."
                actions={<Chip label={sys.configured ? 'מוגדר' : 'לא מוגדר'} color={sys.configured ? 'success' : 'error'} />}>
                {!sys.configured && <Alert severity="warning" sx={{ mb: 2 }}>כל עוד השרת לא מוגדר, לא יישלחו פרטי כניסה למשתמשים חדשים, איפוסי סיסמה, קודי כניסה במייל והתראות.</Alert>}
                <SmtpServerForm value={form} onChange={setForm} passwordSet={sys.is_password_set} disabled={!canWrite}
                    recipientsLabel="נמעני התראות" recipientsHelp="«עוזר קולי» שולח לכתובות האלה שיחה במייל, כשבהגדרות שלו לא נקבעו כתובות. כמה כתובות מופרדות בפסיק" />
                {canWrite && (
                    <Box sx={{ display: 'flex', gap: 1, mt: 2, flexWrap: 'wrap' }}>
                        <Button variant="contained" onClick={save} disabled={busy || !dirty || !serverValid(form)} data-testid="smtp-save"
                            startIcon={busy ? <CircularProgress size={14} /> : undefined}>שמירה</Button>
                        <Button variant="outlined" startIcon={<SendIcon />} onClick={() => setTestOpen(true)} disabled={busy || !serverValid(form)} data-testid="smtp-test">שליחת מייל בדיקה</Button>
                        {dirty && <Button onClick={() => setForm(saved)} disabled={busy}>ביטול שינויים</Button>}
                    </Box>
                )}
            </Section>

            <Section testId="mail-usage" title="מי שולח דרך מה" subtitle="מודולים עם הגדרת SMTP משלהם ממשיכים להשתמש בה.">
                <Table size="small">
                    <TableBody>
                        {data.usage.map(u => {
                            const s = SOURCE[u.source];
                            return (
                                <TableRow key={u.key}>
                                    <TableCell sx={{ fontWeight: 500 }}>{u.label}</TableCell>
                                    <TableCell><Chip size="small" label={s.label} color={s.color} variant={s.color === 'default' ? 'outlined' : 'filled'} /></TableCell>
                                    <TableCell align="left">{s.link && <Link component={RouterLink} to={s.link} variant="body2">{s.linkLabel}</Link>}</TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
                    מעקב דומיינים יכול גם הוא לשלוח דרך שרת המערכת — לפי הבחירה בהגדרות המודול.
                </Typography>
            </Section>

            <ReleaseMailSection />

            <PasswordHelpSection canWrite={canWrite} />

            {user?.is_superuser && (
                <Box sx={{ mb: 2.5 }} data-testid="mail-templates">
                    <MailTemplatesDialog open onClose={() => undefined} inline />
                </Box>
            )}

            <TestDialog open={testOpen} onClose={() => setTestOpen(false)} defaultTo={user?.email || ''}
                onSend={async to => {
                    try {
                        const r = await api.testGlobalSmtp({ server: form, to });
                        enqueueSnackbar(r.message, { variant: 'success' });
                    } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); throw e; }
                }} />
        </Box>
    );
};
