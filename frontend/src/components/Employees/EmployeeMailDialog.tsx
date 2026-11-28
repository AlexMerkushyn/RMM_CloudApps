/**
 * «שליחת מייל» to the employees marked on «עובדים» (docs/EMPLOYEE_MAIL.md, owner 2026-10-27): a subject and a text with fields
 * ({name}, {mail}, {password}…) that are filled with EACH employee's own data, templates (saved with their files), files from
 * the documents library or from the computer, a preview per recipient, then the send and the result per employee.
 * The mail goes out through the system SMTP; the password in the preview is always masked.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, IconButton, List, ListItem,
    ListItemText, Paper, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    AttachFile as AttachIcon, Close as CloseIcon, CheckCircle as OkIcon, Delete as DeleteIcon, ErrorOutline as WarnIcon, FolderOpen as LibraryIcon,
    Save as SaveIcon, Send as SendIcon, ArrowForward as BackIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkPermission } from '../PermissionGuard';
import { RichTextEditor, type RichTextEditorHandle } from '../RichTextEditor/RichTextEditor';
import { DocPicker } from '../Documents/DocPicker';
import { sizeText } from '../Documents/docUtil';
import { apiErrorText } from '../../utils/passwords';
import type { EmployeeMailTemplate, MailAttachmentRef, MailField, MailPreview, MailSendResult } from '../../types/employeeMail';

export interface MailRecipient { id: string; full_name: string; email?: string | null }

interface Props {
    open: boolean;
    companyId: string;
    recipients: MailRecipient[];
    onClose: () => void;
    onSent?: () => void;
}

type Step = 'compose' | 'preview' | 'result';

/** Mounted only while open (the page renders it conditionally), so every opening starts with an empty mail. */
export function EmployeeMailDialog({ open, companyId, recipients, onClose, onSent }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const canTemplates = checkPermission(user, 'portfolio.employee_mail_templates', 'write');
    const canLibrary = isModuleEnabled('documents') && checkPermission(user, 'documents', 'read');
    const [step, setStep] = useState<Step>('compose');
    const [fields, setFields] = useState<MailField[]>([]);
    const [templates, setTemplates] = useState<EmployeeMailTemplate[]>([]);
    const [template, setTemplate] = useState<EmployeeMailTemplate | null>(null);
    const [subject, setSubject] = useState('');
    const [body, setBody] = useState('');
    const [editorKey, setEditorKey] = useState(0);
    const [attachments, setAttachments] = useState<MailAttachmentRef[]>([]);
    const [busy, setBusy] = useState(false);
    const [picker, setPicker] = useState(false);
    const [preview, setPreview] = useState<MailPreview | null>(null);
    const [shown, setShown] = useState(0);
    const [result, setResult] = useState<MailSendResult | null>(null);
    const [withSig, setWithSig] = useState(true);              // «חתימה למיילים» of the sender (owner 2026-11-28)
    const [saveName, setSaveName] = useState<string | null>(null);
    const editor = useRef<RichTextEditorHandle>(null);
    const subjectRef = useRef<HTMLInputElement>(null);
    const lastFocus = useRef<'subject' | 'body'>('body');
    const fileRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        api.mailFields(companyId).then(setFields).catch(() => setFields([]));
        api.mailTemplates().then(setTemplates).catch(() => setTemplates([]));
    }, [companyId]);

    const missingMail = useMemo(() => recipients.filter(r => !(r.email || '').trim()), [recipients]);
    const apply = (t: EmployeeMailTemplate | null) => {
        setTemplate(t);
        if (!t) return;
        setSubject(t.subject); setBody(t.body); setAttachments(t.attachments || []); setEditorKey(k => k + 1);
    };
    const insert = (token: string) => {
        const text = `{${token}}`;
        if (lastFocus.current === 'subject' && subjectRef.current) {
            const el = subjectRef.current; const a = el.selectionStart ?? subject.length, b = el.selectionEnd ?? a;
            setSubject(subject.slice(0, a) + text + subject.slice(b));
            window.setTimeout(() => { el.focus(); el.setSelectionRange(a + text.length, a + text.length); }, 0);
        } else editor.current?.insertText(text);
    };
    const refs = useCallback(() => attachments.map(a => ({ type: a.type, id: a.id })), [attachments]);

    const upload = async (files: FileList | null) => {
        if (!files?.length) return;
        setBusy(true);
        try {
            for (const f of Array.from(files)) { const r = await api.mailUpload(f); setAttachments(a => [...a, { type: 'file', id: r.id, name: r.name, size: r.size }]); }
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'העלאת הקובץ נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); if (fileRef.current) fileRef.current.value = ''; }
    };

    const saveTemplate = async (asNew: boolean) => {
        const name = asNew ? (saveName || '').trim() : template?.name || '';
        if (!name) return;
        setBusy(true);
        try {
            const saved = await api.mailTemplateSave(asNew ? null : template?.id || null, { name, subject, body, attachments: refs() });
            setTemplates(await api.mailTemplates()); setTemplate(saved); setSaveName(null);
            enqueueSnackbar('התבנית נשמרה', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שמירת התבנית נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    const deleteTemplate = async () => {
        if (!template || !window.confirm(`למחוק את התבנית «${template.name}»?`)) return;
        try { await api.mailTemplateDelete(template.id); setTemplates(await api.mailTemplates()); setTemplate(null); enqueueSnackbar('התבנית נמחקה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'מחיקת התבנית נכשלה'), { variant: 'error' }); }
    };

    const payload = () => ({ employee_ids: recipients.map(r => r.id), subject: subject.trim(), body, attachments: refs(), template_id: template?.id || null, signature: withSig });
    const goPreview = async () => {
        setBusy(true);
        try { const p = await api.mailPreview(companyId, payload()); setPreview(p); setShown(Math.max(0, p.recipients.findIndex(r => r.ok))); setStep('preview'); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בתצוגה המקדימה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    const send = async () => {
        if (!preview) return;
        if (!window.confirm(`לשלוח את המייל ל-${preview.can_send} עובדים?${preview.uses_password ? '\nהמייל כולל את הסיסמה לאתר של כל עובד.' : ''}`)) return;
        setBusy(true);
        try { const r = await api.mailSend(companyId, payload()); setResult(r); setStep('result'); onSent?.(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שליחת המייל נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };

    const canGo = subject.trim().length > 0 && body.replace(/<[^>]*>/g, '').trim().length > 0 && recipients.length > 0;
    const cur = preview?.recipients[shown];

    return (
        <Dialog open={open} onClose={busy ? undefined : onClose} maxWidth="md" fullWidth data-testid="mail-dialog">
            <DialogTitle sx={{ display: 'flex', alignItems: 'center' }}>
                <Box sx={{ flex: 1 }}>שליחת מייל לעובדים{step === 'preview' ? ' — תצוגה מקדימה' : step === 'result' ? ' — התוצאה' : ''}</Box>
                <IconButton onClick={onClose} disabled={busy} aria-label="סגירה"><CloseIcon /></IconButton>
            </DialogTitle>
            <DialogContent dividers>
                {step === 'compose' && (
                    <Box sx={{ display: 'grid', gap: 1.5 }}>
                        <Box>
                            <Typography variant="body2" fontWeight={600}>נמענים ({recipients.length})</Typography>
                            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mt: 0.5 }} data-testid="mail-recipients">
                                {recipients.slice(0, 12).map(r => <Chip key={r.id} size="small" label={r.full_name} color={(r.email || '').trim() ? 'default' : 'warning'} variant="outlined" />)}
                                {recipients.length > 12 && <Chip size="small" label={`ועוד ${recipients.length - 12}`} />}
                            </Box>
                            {missingMail.length > 0 && <Alert severity="warning" sx={{ mt: 1, py: 0 }}>ל-{missingMail.length} עובדים אין כתובת מייל — הם ידולגו.</Alert>}
                        </Box>
                        <Autocomplete size="small" options={templates} value={template} getOptionLabel={t => t.name} onChange={(_, t) => apply(t)}
                            noOptionsText="אין תבניות" isOptionEqualToValue={(a, b) => a.id === b.id}
                            renderInput={p => <TextField {...p} label="תבנית" placeholder="בחירת תבנית (אפשר גם לכתוב מייל חדש)" inputProps={{ ...p.inputProps, 'data-testid': 'mail-template' }} />} />
                        <TextField size="small" label="נושא" value={subject} onChange={e => setSubject(e.target.value)} fullWidth inputRef={subjectRef} onFocus={() => { lastFocus.current = 'subject'; }}
                            inputProps={{ maxLength: 300, 'data-testid': 'mail-subject' }} />
                        <Box>
                            <Typography variant="caption" color="text.secondary">שדות — לחיצה מוסיפה אותם במקום הסמן; בכל מייל הם מוחלפים בנתונים של העובד עצמו:</Typography>
                            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mt: 0.5 }} data-testid="mail-fields">
                                {fields.map(f => <Chip key={f.token} size="small" clickable color={f.sensitive ? 'warning' : 'primary'} variant="outlined" label={f.label}
                                    onClick={() => insert(f.token)} onMouseDown={e => e.preventDefault()} data-testid={`mail-field-${f.token}`}
                                    title={`{${f.token}}`} />)}
                            </Box>
                        </Box>
                        <Box onFocus={() => { lastFocus.current = 'body'; }}>
                            <RichTextEditor ref={editor} key={editorKey} value={body} onChange={setBody} minHeight={220} onError={m => enqueueSnackbar(m, { variant: 'error' })} />
                        </Box>
                        <Tooltip title="החתימה שהוגדרה ב«הפרופיל שלי» תתווסף בסוף המייל (אם הוגדרה)">
                            <FormControlLabel sx={{ mt: -1 }} control={<Checkbox size="small" checked={withSig} onChange={e => setWithSig(e.target.checked)} data-testid="mail-signature" />}
                                label={<Typography variant="body2">לצרף את החתימה שלי</Typography>} />
                        </Tooltip>
                        <Box>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                <Typography variant="body2" fontWeight={600}>קבצים מצורפים</Typography>
                                {canLibrary && <Button size="small" startIcon={<LibraryIcon />} onClick={() => setPicker(true)} data-testid="mail-attach-library">מהספרייה</Button>}
                                <Button size="small" startIcon={<AttachIcon />} onClick={() => fileRef.current?.click()} disabled={busy} data-testid="mail-attach-computer">מהמחשב</Button>
                                <input ref={fileRef} type="file" multiple hidden onChange={e => upload(e.target.files)} data-testid="mail-file-input" />
                            </Box>
                            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mt: 0.5 }} data-testid="mail-attachments">
                                {attachments.map(a => <Chip key={`${a.type}${a.id}`} size="small" icon={a.type === 'doc' ? <LibraryIcon /> : <AttachIcon />}
                                    label={`${a.name}${a.size ? ` · ${sizeText(a.size)}` : ''}${a.type === 'doc' ? ' (מהספרייה)' : ''}`}
                                    onDelete={() => setAttachments(x => x.filter(y => !(y.type === a.type && y.id === a.id)))} />)}
                                {!attachments.length && <Typography variant="caption" color="text.secondary">אין קבצים מצורפים</Typography>}
                            </Box>
                        </Box>
                        <Divider />
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                            {canTemplates && <>
                                {template && <Button size="small" startIcon={<SaveIcon />} onClick={() => saveTemplate(false)} disabled={busy} data-testid="mail-template-update">עדכון התבנית «{template.name}»</Button>}
                                {saveName === null
                                    ? <Button size="small" onClick={() => setSaveName(template ? `${template.name} (עותק)` : '')} disabled={busy || !canGo} data-testid="mail-template-new">שמירה כתבנית חדשה</Button>
                                    : <>
                                        <TextField size="small" label="שם התבנית" value={saveName} onChange={e => setSaveName(e.target.value)} autoFocus inputProps={{ maxLength: 120, 'data-testid': 'mail-template-name' }} />
                                        <Button size="small" variant="outlined" onClick={() => saveTemplate(true)} disabled={busy || !saveName.trim()} data-testid="mail-template-save">שמירה</Button>
                                        <Button size="small" onClick={() => setSaveName(null)}>ביטול</Button>
                                    </>}
                                {template && <Tooltip title="מחיקת התבנית"><IconButton size="small" color="error" onClick={deleteTemplate} aria-label="מחיקת התבנית"><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                            </>}
                        </Box>
                    </Box>
                )}

                {step === 'preview' && preview && (
                    <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="mail-preview">
                        {preview.uses_password && <Alert severity="info" sx={{ py: 0 }}>המייל כולל את «סיסמה לאתר» של כל עובד — בתצוגה המקדימה היא מוסתרת (••••••) ונשלחת במייל בפועל.</Alert>}
                        <Typography variant="body2">יישלחו <b>{preview.can_send}</b> מתוך {preview.recipients.length}. לחיצה על עובד מציגה את המייל שלו.</Typography>
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '260px 1fr' } }}>
                            <Paper variant="outlined" sx={{ maxHeight: 360, overflow: 'auto' }}>
                                <List dense disablePadding>
                                    {preview.recipients.map((r, i) => (
                                        <ListItem key={r.id} disablePadding secondaryAction={r.ok ? <OkIcon color="success" fontSize="small" /> : <Tooltip title={r.reason || ''}><WarnIcon color="warning" fontSize="small" /></Tooltip>}
                                            sx={{ bgcolor: i === shown ? 'action.selected' : undefined, cursor: 'pointer', px: 1.5, py: 0.25 }} onClick={() => setShown(i)} data-testid="mail-recipient-row">
                                            <ListItemText primary={r.name || '—'} secondary={r.ok ? r.email : r.reason} primaryTypographyProps={{ variant: 'body2' }} secondaryTypographyProps={{ variant: 'caption', color: r.ok ? undefined : 'warning.main' }} />
                                        </ListItem>
                                    ))}
                                </List>
                            </Paper>
                            <Paper variant="outlined" sx={{ p: 1.5, maxHeight: 360, overflow: 'auto' }}>
                                {cur?.ok ? <>
                                    <Typography variant="caption" color="text.secondary">אל: <bdi dir="ltr">{cur.email}</bdi></Typography>
                                    <Typography fontWeight={700} sx={{ mb: 1 }} data-testid="mail-preview-subject">{cur.subject}</Typography>
                                    {/* the server wraps and sanitizes the HTML (bleach); the password is masked in a preview */}
                                    <div data-testid="mail-preview-body" dangerouslySetInnerHTML={{ __html: cur.html || '' }} />
                                    {attachments.length > 0 && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1.5 }}>קבצים מצורפים: {attachments.map(a => a.name).join(' · ')}</Typography>}
                                </> : <Typography color="text.secondary">{cur ? `לא יישלח: ${cur.reason}` : ''}</Typography>}
                            </Paper>
                        </Box>
                    </Box>
                )}

                {step === 'result' && result && (
                    <Box sx={{ display: 'grid', gap: 1 }} data-testid="mail-result">
                        <Alert severity={result.failed ? 'warning' : 'success'}>נשלחו {result.sent}{result.failed ? ` · נכשלו ${result.failed}` : ''}{result.skipped ? ` · דולגו ${result.skipped}` : ''}</Alert>
                        <List dense>
                            {result.results.map(r => (
                                <ListItem key={r.id} disableGutters>
                                    <Checkbox edge="start" checked={r.ok} disabled size="small" />
                                    <ListItemText primary={`${r.name}${r.email ? ` · ${r.email}` : ''}`} secondary={r.ok ? 'נשלח' : r.skipped ? `דולג: ${r.reason}` : `נכשל: ${r.reason}`} />
                                </ListItem>
                            ))}
                        </List>
                    </Box>
                )}
            </DialogContent>
            <DialogActions>
                {step === 'compose' && <>
                    <Button onClick={onClose}>ביטול</Button>
                    <Button variant="contained" onClick={goPreview} disabled={!canGo || busy} startIcon={busy ? <CircularProgress size={14} /> : undefined} data-testid="mail-preview-btn">תצוגה מקדימה ושליחה</Button>
                </>}
                {step === 'preview' && <>
                    <Button startIcon={<BackIcon />} onClick={() => setStep('compose')} disabled={busy}>חזרה לעריכה</Button>
                    <Box sx={{ flex: 1 }} />
                    <Button variant="contained" color="primary" startIcon={busy ? <CircularProgress size={14} /> : <SendIcon />} onClick={send} disabled={busy || !preview?.can_send} data-testid="mail-send">
                        שליחה ל-{preview?.can_send ?? 0} עובדים</Button>
                </>}
                {step === 'result' && <Button variant="contained" onClick={onClose} data-testid="mail-close">סגירה</Button>}
            </DialogActions>
            <DocPicker open={picker} taken={attachments.filter(a => a.type === 'doc').map(a => a.id)} onClose={() => setPicker(false)}
                onPick={ds => { setAttachments(a => [...a, ...ds.map(d => ({ type: 'doc' as const, id: d.id, name: d.title, size: d.orig_size, sent_as: d.sent_as }))]); setPicker(false); }} />
        </Dialog>
    );
}
