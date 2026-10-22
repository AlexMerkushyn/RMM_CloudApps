/**
 * «ניהול» → «דואר יוצא»: the system SMTP (every service without its own SMTP sends through it),
 * where mail goes out from, the recipients / own server of each company's ticket notifications
 * and (Creator) the e-mails to users. Backend: routers/smtp_config.py, services/system_mail.py.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
    IconButton, Link, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, DeleteOutline as DeleteIcon, Edit as EditIcon, Send as SendIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type Company, type MailOverview, type SmtpServer, type SmtpServerIn } from '../../api/client';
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
    system_or_company: { label: 'שרת המערכת / שרת החברה', color: 'primary' },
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

const CompanyMailDialog: React.FC<{
    company: { id: string; name: string } | null; onClose: () => void; onSaved: () => void; canWrite: boolean; myEmail: string;
}> = ({ company, onClose, onSaved, canWrite, myEmail }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [cfg, setCfg] = useState<SmtpServer | null>(null);
    const [recipients, setRecipients] = useState('');
    const [own, setOwn] = useState(false);
    const [server, setServer] = useState<SmtpServerIn>(emptyServer());
    const [busy, setBusy] = useState(false);
    const [testOpen, setTestOpen] = useState(false);

    useEffect(() => {
        if (!company) return;
        setCfg(null);
        api.getCompanySmtp(company.id).then(c => {
            setCfg(c);
            setRecipients(c.recipients || '');
            setOwn(c.own_server);
            setServer(c.own_server ? serverFrom(c) : emptyServer());
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינה'), { variant: 'error' }));
    }, [company, enqueueSnackbar]);

    const save = async () => {
        if (!company) return;
        setBusy(true);
        try {
            await api.saveCompanySmtp(company.id, { recipients, own_server: own, server: own ? server : null });
            enqueueSnackbar('נשמר', { variant: 'success' });
            onSaved();
            onClose();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' });
        } finally { setBusy(false); }
    };

    return (
        <Dialog open={!!company} onClose={() => !busy && onClose()} maxWidth="md" fullWidth>
            <DialogTitle>התראות קריאות — {company?.name}</DialogTitle>
            <DialogContent dividers>
                {!cfg ? <Box textAlign="center" py={4}><CircularProgress /></Box> : (
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                        <TextField label="נמענים להתראות על קריאות חדשות" size="small" value={recipients} disabled={!canWrite}
                            onChange={e => setRecipients(e.target.value)} inputProps={{ dir: 'ltr', 'data-testid': 'company-recipients' }}
                            helperText="כמה כתובות מופרדות בפסיק. ריק = הנמענים שהוגדרו בשרת המערכת" />
                        <FormControlLabel disabled={!canWrite} label="לשלוח את ההתראות של החברה דרך שרת SMTP משלה"
                            control={<Switch checked={own} onChange={e => setOwn(e.target.checked)} />} />
                        {own ? <SmtpServerForm value={server} onChange={setServer} passwordSet={!!cfg.own_server && cfg.is_password_set} disabled={!canWrite} />
                            : <Alert severity="info">ההתראות נשלחות דרך שרת הדואר היוצא של המערכת.</Alert>}
                    </Box>
                )}
            </DialogContent>
            <DialogActions sx={{ p: 2 }}>
                {canWrite && (
                    <Button startIcon={<SendIcon />} disabled={busy || (own && !serverValid(server))} onClick={() => setTestOpen(true)}>שליחת בדיקה</Button>
                )}
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                {canWrite && <Button variant="contained" onClick={save} disabled={busy || !cfg || (own && !serverValid(server))}>שמירה</Button>}
            </DialogActions>
            <TestDialog open={testOpen} onClose={() => setTestOpen(false)} defaultTo={myEmail}
                onSend={async to => {
                    if (!company) return;
                    try {
                        const r = await api.testCompanySmtp(company.id, { server: own ? server : null, to });
                        enqueueSnackbar(r.message, { variant: 'success' });
                    } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); throw e; }
                }} />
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
    const [companies, setCompanies] = useState<Company[]>([]);
    const [editCompany, setEditCompany] = useState<{ id: string; name: string } | null>(null);
    const [pick, setPick] = useState<Company | null>(null);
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

    useEffect(() => {
        load();
        api.getCompanies().then(setCompanies).catch(() => undefined);
    }, [load]);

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

    const removeCompany = async (id: string, name: string) => {
        if (!window.confirm(`למחוק את הגדרות ההתראות של ${name}? ההתראות יישלחו לנמעני המערכת.`)) return;
        try { await api.deleteCompanySmtp(id); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); }
    };

    if (!data) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const sys = data.system;
    const configured = new Set(data.companies.map(c => c.company_id));

    return (
        <Box>
            <Section testId="mail-system" title="שרת הדואר היוצא של המערכת"
                subtitle="כל שירות בפורטל ששולח מייל ואין לו הגדרת SMTP משלו שולח דרך השרת הזה."
                actions={<Chip label={sys.configured ? 'מוגדר' : 'לא מוגדר'} color={sys.configured ? 'success' : 'error'} />}>
                {!sys.configured && <Alert severity="warning" sx={{ mb: 2 }}>כל עוד השרת לא מוגדר, לא יישלחו פרטי כניסה למשתמשים חדשים, איפוסי סיסמה, קודי כניסה במייל והתראות על קריאות.</Alert>}
                <SmtpServerForm value={form} onChange={setForm} passwordSet={sys.is_password_set} disabled={!canWrite}
                    recipientsLabel="נמעני ברירת מחדל להתראות על קריאות" recipientsHelp="לחברות שלא הוגדרו להן נמענים משלהן. כמה כתובות מופרדות בפסיק" />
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

            <Section testId="mail-companies" title="התראות על קריאות לפי חברה"
                subtitle="נמענים משלה לכל חברה, ואם צריך — שרת SMTP משלה. חברה שלא מופיעה כאן משתמשת בנמעני המערכת."
                actions={canWrite ? (
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', minWidth: 300 }}>
                        <Autocomplete size="small" sx={{ flex: 1 }} options={companies.filter(c => !configured.has(c.id))} value={pick}
                            getOptionLabel={o => o.name} onChange={(_, v) => setPick(v)}
                            renderInput={p => <TextField {...p} label="הוספת חברה" />} />
                        <Button variant="outlined" startIcon={<AddIcon />} disabled={!pick}
                            onClick={() => { if (pick) { setEditCompany({ id: pick.id, name: pick.name }); setPick(null); } }}>הגדרה</Button>
                    </Box>
                ) : undefined}>
                {data.companies.length === 0 ? (
                    <Typography variant="body2" color="text.secondary">אין הגדרות לפי חברה — כל ההתראות נשלחות לנמעני המערכת{sys.recipients ? <> (<bdi dir="ltr">{sys.recipients}</bdi>)</> : ''}.</Typography>
                ) : (
                    <Table size="small">
                        <TableHead>
                            <TableRow><TableCell>חברה</TableCell><TableCell>נמענים</TableCell><TableCell>שרת</TableCell><TableCell /></TableRow>
                        </TableHead>
                        <TableBody>
                            {data.companies.map(c => (
                                <TableRow key={c.company_id} hover>
                                    <TableCell sx={{ fontWeight: 500 }}>{c.company_name}</TableCell>
                                    <TableCell><bdi dir="ltr">{c.recipients || '— (נמעני המערכת)'}</bdi></TableCell>
                                    <TableCell>{c.own_server ? <Chip size="small" label={c.host} variant="outlined" /> : 'שרת המערכת'}</TableCell>
                                    <TableCell align="left" sx={{ whiteSpace: 'nowrap' }}>
                                        <Tooltip title={canWrite ? 'עריכה' : 'צפייה'}>
                                            <IconButton size="small" aria-label={`עריכת ${c.company_name}`} onClick={() => setEditCompany({ id: c.company_id, name: c.company_name })}><EditIcon fontSize="small" /></IconButton>
                                        </Tooltip>
                                        {canWrite && (
                                            <Tooltip title="מחיקת ההגדרה">
                                                <IconButton size="small" color="error" aria-label={`מחיקת ההגדרה של ${c.company_name}`} onClick={() => removeCompany(c.company_id, c.company_name)}><DeleteIcon fontSize="small" /></IconButton>
                                            </Tooltip>
                                        )}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                )}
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
            <CompanyMailDialog company={editCompany} onClose={() => setEditCompany(null)} onSaved={load} canWrite={canWrite} myEmail={user?.email || ''} />
        </Box>
    );
};
