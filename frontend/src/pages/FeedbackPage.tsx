import React, { useCallback, useEffect, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions,
    DialogContent, DialogTitle, Link, MenuItem, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
    TextField, Tooltip, Typography,
} from '@mui/material';
import {
    AttachFile as AttachIcon, Delete as DeleteIcon, MarkEmailRead as NotifyIcon, ExpandMore as ExpandMoreIcon, Refresh as RefreshIcon,
    Send as SendIcon, Settings as SettingsIcon,
} from '@mui/icons-material';
import { useSearchParams } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { format } from 'date-fns';
import { api } from '../api/client';
import type { FeedbackReport, FeedbackSettings } from '../types/feedback';
import { apiErrorText } from '../utils/passwords';
import { RecipientsPicker } from '../components/Users/RecipientsPicker';
import RedPandaIcon from '../components/Feedback/RedPandaIcon';

// «עדכון למדווח» with files (owner 2026-12-04) — the server checks the same (feedback_service.reporter_files)
const NOTICE_MAX_FILES = 5;
const NOTICE_MAX_MB = 10;
const NOTICE_ACCEPT = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.docx,.xlsx,.doc,.xls,.zip,.txt,.csv,.log,.eml,.msg';

const KIND: Record<string, string> = { bug: 'באג', suggestion: 'הצעה', question: 'שאלה' };
const SEVERITY: Record<string, { label: string; color: 'default' | 'info' | 'warning' | 'error' }> = {
    low: { label: 'נמוכה', color: 'default' }, normal: { label: 'רגילה', color: 'info' },
    high: { label: 'גבוהה', color: 'warning' }, critical: { label: 'קריטית', color: 'error' },
};
const STATUS: Record<string, { label: string; color: 'default' | 'info' | 'success' | 'warning' }> = {
    new: { label: 'חדש', color: 'warning' }, in_progress: { label: 'בטיפול', color: 'info' },
    done: { label: 'טופל', color: 'success' }, rejected: { label: 'נדחה', color: 'default' },
};
const EMAIL: Record<string, string> = { sent: 'נשלח', failed: 'נכשל', skipped: 'לא נשלח' };
/** Editable starting texts of the closing e-mail to the reporter, by outcome and report kind. */
const TEMPLATES: { key: string; label: string; status: string; text: (kind: string) => string }[] = [
    {
        key: 'done', label: 'טופל', status: 'done', text: kind => kind === 'suggestion'
            ? 'ההצעה שלך הוטמעה בפורטל ותהיה זמינה אחרי רענון הדף.\n\nמה השתנה:\n- \n\nתודה שעזרת לשפר את המערכת!'
            : kind === 'question'
                ? 'תשובה לשאלתך:\n\n'
                : 'הבאג שדיווחת עליו תוקן. התיקון כבר זמין בפורטל — יש לרענן את הדף (Ctrl+F5) ולבדוק.\n\nמה תוקן:\n- \n\nאם הבעיה חוזרת, אפשר לדווח שוב דרך הפנדה בפינת המסך.',
    },
    { key: 'progress', label: 'בטיפול', status: 'in_progress', text: () => 'קיבלנו את הדיווח ואנחנו מטפלים בו. נעדכן כשיהיה מוכן.' },
    { key: 'rejected', label: 'לא יטופל', status: 'rejected', text: () => 'בדקנו את הדיווח, ובשלב זה לא נטפל בו.\n\nהסיבה: ' },
];

const fmt = (v?: string | null) => (v ? format(new Date(v), 'dd/MM/yyyy HH:mm') : '—');

const TextBlock: React.FC<{ title: string; value: string | null }> = ({ title, value }) => value ? (
    <Box sx={{ mb: 1.5 }}>
        <Typography variant="subtitle2">{title}</Typography>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', bgcolor: 'action.hover', p: 1, borderRadius: 1 }}>{value}</Typography>
    </Box>
) : null;

/** Creator: bug reports and suggestions from the red-panda button (/feedback, ?open=<number>). */
export default function FeedbackPage() {
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [reports, setReports] = useState<FeedbackReport[]>([]);
    const [filter, setFilter] = useState<string>('open');
    const [loading, setLoading] = useState(true);
    const [current, setCurrent] = useState<FeedbackReport | null>(null);
    const [images, setImages] = useState<Record<string, string>>({});
    const [note, setNote] = useState('');
    const [settings, setSettings] = useState<FeedbackSettings | null>(null);
    const [recipients, setRecipients] = useState('');
    const [zoom, setZoom] = useState<string | null>(null);
    const [notice, setNotice] = useState<{ status: string; message: string } | null>(null);
    const [sendingNotice, setSendingNotice] = useState(false);
    const [noticeFiles, setNoticeFiles] = useState<File[]>([]);       // attached to «עדכון למדווח» (owner 2026-12-04)
    const noticePick = React.useRef<HTMLInputElement>(null);

    const load = useCallback(async () => {
        try {
            setReports(await api.getFeedbackReports());
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הדיווחים'), { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [enqueueSnackbar]);

    useEffect(() => { load(); }, [load]);

    const openReport = useCallback(async (number: number) => {
        try {
            const r = await api.getFeedbackReport(number);
            setCurrent(r);
            setNote(r.admin_note || '');
            const urls: Record<string, string> = {};
            for (const a of r.attachments) {
                urls[a.id] = URL.createObjectURL(await api.getFeedbackAttachment(a.id));
            }
            setImages(urls);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הדיווח'), { variant: 'error' });
        }
    }, [enqueueSnackbar]);

    useEffect(() => {
        const n = Number(params.get('open'));
        if (n) openReport(n);
    }, [params, openReport]);

    const close = () => {
        Object.values(images).forEach(u => URL.revokeObjectURL(u));
        setImages({});
        setCurrent(null);
        if (params.get('open')) { params.delete('open'); setParams(params, { replace: true }); }
    };

    const update = async (data: { status?: string; admin_note?: string }) => {
        if (!current) return;
        try {
            const r = await api.updateFeedbackReport(current.number, data);
            setCurrent({ ...r, attachments: current.attachments });
            setReports(list => list.map(x => (x.number === r.number ? { ...x, status: r.status, admin_note: r.admin_note } : x)));
            enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירה'), { variant: 'error' });
        }
    };

    const remove = async () => {
        if (!current || !window.confirm(`למחוק את דיווח #${current.number} וכל הצילומים שלו?`)) return;
        try {
            await api.deleteFeedbackReport(current.number);
            setReports(list => list.filter(x => x.number !== current.number));
            close();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקה'), { variant: 'error' });
        }
    };

    const resend = async () => {
        if (!current) return;
        try {
            await api.resendFeedbackEmail(current.number);
            enqueueSnackbar('המייל נשלח שוב (ברקע)', { variant: 'info' });
            window.setTimeout(load, 5000);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשליחה'), { variant: 'error' });
        }
    };

    const startNotice = (key: string) => {
        if (!current) return;
        const t = TEMPLATES.find(x => x.key === key) || TEMPLATES[0];
        if (!notice) setNoticeFiles([]);             // a new notice; switching the template keeps the files
        setNotice({ status: t.status, message: t.text(current.kind) });
    };
    const addNoticeFiles = (list: FileList | null) => {
        const got = Array.from(list || []);
        const big = got.filter(f => f.size > NOTICE_MAX_MB * 1024 * 1024);
        if (big.length) enqueueSnackbar(`גדול מדי (עד ${NOTICE_MAX_MB}MB): ${big.map(f => f.name).join(', ')}`, { variant: 'warning' });
        const next = [...noticeFiles, ...got.filter(f => f.size <= NOTICE_MAX_MB * 1024 * 1024)];
        if (next.length > NOTICE_MAX_FILES) enqueueSnackbar(`עד ${NOTICE_MAX_FILES} קבצים`, { variant: 'warning' });
        setNoticeFiles(next.slice(0, NOTICE_MAX_FILES));
        if (noticePick.current) noticePick.current.value = '';
    };

    const sendNotice = async () => {
        if (!current || !notice) return;
        setSendingNotice(true);
        try {
            const r = noticeFiles.length ? await api.notifyFeedbackReporterFiles(current.number, notice.message, noticeFiles, notice.status)
                : await api.notifyFeedbackReporter(current.number, notice.message, notice.status);
            setCurrent({ ...r, attachments: current.attachments });
            setReports(list => list.map(x => (x.number === r.number ? { ...x, status: r.status, reporter_notified_at: r.reporter_notified_at } : x)));
            setNotice(null);
            setNoticeFiles([]);
            enqueueSnackbar(`המייל נשלח אל ${r.user_email}`, { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שליחת המייל נכשלה'), { variant: 'error' });
        } finally {
            setSendingNotice(false);
        }
    };

    const openSettings = async () => {
        try {
            const s = await api.getFeedbackSettings();
            setSettings(s);
            setRecipients(s.recipients);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הגדרות'), { variant: 'error' });
        }
    };

    const saveSettings = async () => {
        try {
            setSettings(await api.updateFeedbackSettings(recipients));
            enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירה'), { variant: 'error' });
        }
    };

    const visible = reports.filter(r => filter === 'all' || (filter === 'open' ? ['new', 'in_progress'].includes(r.status) : r.status === filter));
    const count = (f: string) => reports.filter(r => f === 'all' || (f === 'open' ? ['new', 'in_progress'].includes(r.status) : r.status === f)).length;
    const diag = current?.diagnostics;

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, flexWrap: 'wrap' }}>
                <RedPandaIcon size={44} />
                <Typography variant="h4" fontWeight={600} sx={{ flexGrow: 1 }}>דיווחים והצעות</Typography>
                <Button variant="outlined" startIcon={<SettingsIcon />} onClick={openSettings}>נמעני המייל</Button>
                <Button startIcon={<RefreshIcon />} onClick={load}>רענן</Button>
            </Box>
            <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                {[['open', 'פתוחים'], ['new', 'חדשים'], ['in_progress', 'בטיפול'], ['done', 'טופלו'], ['rejected', 'נדחו'], ['all', 'הכל']].map(([k, l]) => (
                    <Chip key={k} label={`${l} (${count(k)})`} color={filter === k ? 'primary' : 'default'} variant={filter === k ? 'filled' : 'outlined'} onClick={() => setFilter(k)} />
                ))}
            </Box>
            {loading ? <CircularProgress /> : visible.length === 0 ? (
                <Paper variant="outlined" sx={{ p: 4, textAlign: 'center' }}><Typography color="text.secondary">אין דיווחים</Typography></Paper>
            ) : (
                <TableContainer component={Paper} variant="outlined">
                    <Table size="small">
                        <TableHead>
                            <TableRow>
                                <TableCell>#</TableCell><TableCell>מתי</TableCell><TableCell>סוג</TableCell><TableCell>חומרה</TableCell>
                                <TableCell>כותרת</TableCell><TableCell>מדווח</TableCell><TableCell>עמוד</TableCell><TableCell>סטטוס</TableCell><TableCell>מייל</TableCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {visible.map(r => (
                                <TableRow key={r.id} hover sx={{ cursor: 'pointer' }} onClick={() => openReport(r.number)}>
                                    <TableCell>{r.number}</TableCell>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmt(r.created_at)}</TableCell>
                                    <TableCell>{KIND[r.kind]}</TableCell>
                                    <TableCell>{r.kind === 'bug' ? <Chip size="small" color={SEVERITY[r.severity]?.color} label={SEVERITY[r.severity]?.label} /> : '—'}</TableCell>
                                    <TableCell>
                                        <Typography variant="body2" fontWeight={600}>{r.title}</Typography>
                                        {r.attachment_count > 0 && <Chip size="small" icon={<AttachIcon />} label={r.attachment_count} sx={{ height: 20 }} />}
                                    </TableCell>
                                    <TableCell>{r.user_name}</TableCell>
                                    <TableCell sx={{ maxWidth: 220 }}><Typography variant="caption" dir="ltr" noWrap component="div">{r.page_url?.replace(/^https?:\/\/[^/]+/, '')}</Typography></TableCell>
                                    <TableCell>
                                        <Chip size="small" color={STATUS[r.status]?.color} label={STATUS[r.status]?.label} />
                                        {r.reporter_notified_at && <Tooltip title={`המדווח עודכן ${fmt(r.reporter_notified_at)}`}><NotifyIcon fontSize="small" color="success" sx={{ verticalAlign: 'middle', mr: 0.5 }} /></Tooltip>}
                                    </TableCell>
                                    <TableCell>
                                        <Tooltip title={r.email_error || ''}><Typography variant="caption" color={r.email_status === 'sent' ? 'text.secondary' : 'error'}>{EMAIL[r.email_status || ''] || '…'}</Typography></Tooltip>
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            )}

            <Dialog open={!!current} onClose={close} maxWidth="md" fullWidth>
                {current && (
                    <>
                        <DialogTitle>
                            <Typography variant="caption" color="text.secondary" component="div">
                                {KIND[current.kind]} #{current.number} · {fmt(current.created_at)} · {current.user_name} ({current.user_email})
                            </Typography>
                            {current.title}
                        </DialogTitle>
                        <DialogContent dividers>
                            <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                                <TextField select size="small" label="סטטוס" value={current.status} onChange={e => update({ status: e.target.value })} sx={{ minWidth: 150 }}>
                                    {Object.entries(STATUS).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
                                </TextField>
                                {current.kind === 'bug' && <Chip color={SEVERITY[current.severity]?.color} label={`חומרה: ${SEVERITY[current.severity]?.label}`} />}
                                <Chip variant="outlined" label={`מייל: ${EMAIL[current.email_status || ''] || 'בתהליך'}`} />
                                {current.email_error && <Typography variant="caption" color="error">{current.email_error}</Typography>}
                            </Box>
                            {current.reporter_notified_at ? (
                                <Alert severity="success" sx={{ mb: 1.5 }}>
                                    המדווח עודכן במייל ב-{fmt(current.reporter_notified_at)} ע״י {current.reporter_notified_by}.
                                    {current.reporter_message && <Box component="span" sx={{ display: 'block', whiteSpace: 'pre-wrap', mt: 0.5, color: 'text.secondary' }}>{current.reporter_message}</Box>}
                                </Alert>
                            ) : ['done', 'rejected'].includes(current.status) && current.user_email && (
                                <Alert severity="info" sx={{ mb: 1.5 }} action={<Button color="inherit" size="small" onClick={() => startNotice(current.status === 'done' ? 'done' : 'rejected')}>שלח עדכון</Button>}>
                                    המדווח עדיין לא יודע שהדיווח {current.status === 'done' ? 'טופל' : 'נסגר'}.
                                </Alert>
                            )}
                            {current.page_url && (
                                <Typography variant="body2" sx={{ mb: 1.5 }}>עמוד: <Link href={current.page_url} target="_blank" rel="noopener noreferrer" dir="ltr">{current.page_url}</Link></Typography>
                            )}
                            <TextBlock title="תיאור" value={current.description} />
                            <TextBlock title="שלבים לשחזור" value={current.steps} />
                            <TextBlock title="מה היה צפוי" value={current.expected} />
                            <TextBlock title="מה קרה בפועל" value={current.actual} />
                            {current.attachments.length > 0 && (
                                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 2 }}>
                                    {current.attachments.map(a => images[a.id] && (
                                        <Box key={a.id} component="img" src={images[a.id]} alt={a.filename} onClick={() => setZoom(images[a.id])}
                                            sx={{ width: 240, maxHeight: 160, objectFit: 'cover', border: 1, borderColor: 'divider', borderRadius: 1, cursor: 'zoom-in' }} />
                                    ))}
                                </Box>
                            )}
                            {diag && (
                                <Accordion variant="outlined" sx={{ mb: 2 }}>
                                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                        <Typography fontWeight={600}>
                                            מידע טכני{diag.errors?.length ? ` · ${diag.errors.length} שגיאות בדף` : ''}{diag.api_errors?.length ? ` · ${diag.api_errors.length} שגיאות API` : ''}
                                        </Typography>
                                    </AccordionSummary>
                                    <AccordionDetails>
                                        <Typography variant="body2" dir="ltr" sx={{ textAlign: 'right' }}>{current.user_agent}</Typography>
                                        <Typography variant="body2">מסך {diag.screen} · חלון {diag.viewport} · {diag.language} · {diag.timezone} · גרסה {current.app_version}</Typography>
                                        {!!diag.api_errors?.length && (<>
                                            <Typography variant="subtitle2" sx={{ mt: 1 }}>שגיאות API אחרונות</Typography>
                                            {diag.api_errors.map((e, i) => <Typography key={i} variant="caption" component="div" dir="ltr" sx={{ fontFamily: 'monospace' }}>{e.time.slice(11, 19)} {e.method} {e.url} → {e.status} {e.detail || ''}</Typography>)}
                                        </>)}
                                        {!!diag.errors?.length && (<>
                                            <Typography variant="subtitle2" sx={{ mt: 1 }}>שגיאות בדף</Typography>
                                            {diag.errors.map((e, i) => <Typography key={i} variant="caption" component="div" dir="ltr" sx={{ fontFamily: 'monospace' }}>{e.time.slice(11, 19)} {e.message}</Typography>)}
                                        </>)}
                                        {!!diag.pages?.length && (<>
                                            <Typography variant="subtitle2" sx={{ mt: 1 }}>עמודים אחרונים</Typography>
                                            {diag.pages.map((p, i) => <Typography key={i} variant="caption" component="div" dir="ltr" sx={{ fontFamily: 'monospace' }}>{p.time.slice(11, 19)} {p.path}</Typography>)}
                                        </>)}
                                    </AccordionDetails>
                                </Accordion>
                            )}
                            <TextField label="הערת טיפול (פנימית)" fullWidth multiline minRows={2} value={note} onChange={e => setNote(e.target.value)} />
                        </DialogContent>
                        <DialogActions>
                            <Button color="error" startIcon={<DeleteIcon />} onClick={remove}>מחק</Button>
                            <Button startIcon={<SendIcon />} onClick={resend}>שלח לי שוב</Button>
                            <Button startIcon={<NotifyIcon />} disabled={!current.user_email} onClick={() => startNotice(current.status === 'rejected' ? 'rejected' : current.status === 'in_progress' ? 'progress' : 'done')}>
                                עדכן את המדווח במייל
                            </Button>
                            <Box sx={{ flexGrow: 1 }} />
                            <Button onClick={close}>סגור</Button>
                            <Button variant="contained" onClick={() => update({ admin_note: note })} disabled={note === (current.admin_note || '')}>שמור הערה</Button>
                        </DialogActions>
                    </>
                )}
            </Dialog>

            <Dialog open={!!notice} onClose={() => { if (!sendingNotice) { setNotice(null); setNoticeFiles([]); } }} maxWidth="sm" fullWidth>
                <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    <RedPandaIcon size={32} /> עדכון למדווח
                </DialogTitle>
                {notice && current && (
                    <DialogContent>
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                            אל: {current.user_name} (<bdi dir="ltr">{current.user_email}</bdi>) · בנושא #{current.number} {current.title}
                        </Typography>
                        <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                            {TEMPLATES.map(t => (
                                <Chip key={t.key} label={t.label} color={notice.status === t.status ? 'primary' : 'default'}
                                    variant={notice.status === t.status ? 'filled' : 'outlined'} onClick={() => startNotice(t.key)} />
                            ))}
                        </Box>
                        <TextField fullWidth multiline minRows={6} label="ההודעה" value={notice.message}
                            onChange={e => setNotice({ ...notice, message: e.target.value })}
                            helperText={`הסטטוס של הדיווח יעודכן ל"${STATUS[notice.status]?.label}". במייל יופיעו גם הכותרת והתיאור המקורי; תשובה למייל תגיע אליך.`} />
                        <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center', mt: 1.5 }} data-testid="feedback-notice-files">
                            <input ref={noticePick} type="file" hidden multiple accept={NOTICE_ACCEPT} data-testid="feedback-notice-file-input" onChange={e => addNoticeFiles(e.target.files)} />
                            <Button size="small" startIcon={<AttachIcon />} onClick={() => noticePick.current?.click()} disabled={sendingNotice || noticeFiles.length >= NOTICE_MAX_FILES}
                                data-testid="feedback-notice-attach">צירוף קובץ</Button>
                            {noticeFiles.map((f, i) => <Chip key={`${f.name}-${i}`} size="small" icon={<AttachIcon />} label={f.name}
                                onDelete={sendingNotice ? undefined : () => setNoticeFiles(noticeFiles.filter((_, k) => k !== i))} />)}
                            <Typography variant="caption" color="text.secondary" sx={{ width: '100%' }}>
                                עד {NOTICE_MAX_FILES} קבצים, עד {NOTICE_MAX_MB}MB כל אחד (PDF, תמונות, Word, Excel, ZIP, טקסט, מייל). הקבצים נשלחים רק במייל ולא נשמרים בפורטל.
                            </Typography>
                        </Box>
                    </DialogContent>
                )}
                <DialogActions>
                    <Button onClick={() => { setNotice(null); setNoticeFiles([]); }} disabled={sendingNotice}>ביטול</Button>
                    <Button variant="contained" onClick={sendNotice} disabled={sendingNotice || (notice?.message.trim().length || 0) < 3}
                        startIcon={sendingNotice ? <CircularProgress size={16} color="inherit" /> : <NotifyIcon />}>שלח למדווח</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!zoom} onClose={() => setZoom(null)} maxWidth="xl">
                {zoom && <Box component="img" src={zoom} sx={{ maxWidth: '100%', display: 'block' }} onClick={() => setZoom(null)} />}
            </Dialog>

            <Dialog open={!!settings} onClose={() => setSettings(null)} maxWidth="sm" fullWidth>
                <DialogTitle>נמעני מייל לדיווחים</DialogTitle>
                <DialogContent>
                    <Box sx={{ mt: 1 }}>
                        <RecipientsPicker value={recipients.split(/[,;]\s*/).map(x => x.trim()).filter(Boolean)} onChange={v => setRecipients(v.join(', '))}
                            label="מי מקבל את ההתראות" testid="feedback-recipients"
                            helperText="בחרו משתמשים מהפורטל (חיפוש לפי שם או מייל) או הקלידו כתובת ולחצו Enter. ריק = כל משתמשי Creator הפעילים" />
                    </Box>
                    <Alert severity="info" sx={{ mt: 2 }}>
                        כרגע נשלח אל: <span dir="ltr">{settings?.effective.join(', ') || '— (אין נמענים)'}</span>
                        <br />השליחה משתמשת בשרת הדואר היוצא של המערכת («ניהול» ← «דואר יוצא»).
                    </Alert>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setSettings(null)}>סגור</Button>
                    <Button variant="contained" onClick={saveSettings}>שמור</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
}
