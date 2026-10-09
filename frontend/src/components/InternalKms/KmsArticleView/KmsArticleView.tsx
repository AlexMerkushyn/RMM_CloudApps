/**
 * One article of «מאגר מידע פנימי» (docs/INTERNAL_KMS.md): kind, who wrote / edited it, favorite, «קראתי והבנתי»,
 * the text (code blocks have a copy button), files, history with a preview of every version, and by zone:
 * personal — «הצעה לאזור הכללי» and the state of the request; general — «העתקה לאזור האישי» and, for editors,
 * who confirmed reading. Actions follow `can_edit` from the backend.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer, IconButton, LinearProgress,
    FormControlLabel, List, ListItemButton, ListItemText, Paper, Radio, RadioGroup, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    ContentCopy as CopyIcon, Delete as DeleteIcon, FileDownload as CsvIcon, NotificationsActive as RemindIcon, Edit as EditIcon, History as HistoryIcon, Send as SendIcon, Star as StarIcon,
    StarBorder as StarOffIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import { KIND_LABEL, type KmsArticle, type KmsConfirmation, type KmsMyStatus, type KmsVersion, type KmsVersionItem } from '../../../types/kms';
import { useAuth } from '../../../contexts/AuthContext';
import { checkPermission } from '../../PermissionGuard';
import { SmartArticleRenderer } from '../../SmartArticleRenderer';
import { apiErrorText } from '../../../utils/passwords';
import { KIND_COLOR, KIND_ICON } from '../kindIcons';
import { KmsAttachmentsList } from './KmsAttachmentsList';
import { KmsPromoteDialog } from './KmsPromoteDialog';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

interface Props {
    articleId: string;
    readOnly?: boolean;                      // an approver looking at a personal article that waits for a decision
    onEdit?: () => void;
    onDelete?: (a: KmsArticle) => void;
    onOpen?: (id: string, zone: 'personal' | 'general') => void;
    onChanged?: () => void;
}

export function KmsArticleView({ articleId, readOnly, onEdit, onDelete, onOpen, onChanged }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const [a, setA] = useState<KmsArticle | null>(null);
    const [err, setErr] = useState('');
    const { user } = useAuth();
    const canRequest = checkPermission(user, 'kms.confirm_request', 'write');
    const [my, setMy] = useState<KmsMyStatus | null>(null);
    const [question, setQuestion] = useState<string | null>(null);
    const [quiz, setQuiz] = useState<{ answers: (number | null)[]; wrong: number[]; busy: boolean } | null>(null);
    const [versions, setVersions] = useState<KmsVersionItem[] | null>(null);
    const [preview, setPreview] = useState<KmsVersion | null>(null);
    const [confirmations, setConfirmations] = useState<KmsConfirmation[] | null>(null);
    const [promote, setPromote] = useState(false);

    const load = useCallback(() => api.getKmsArticle(articleId).then(art => {
        setA(art); setErr('');
        if (art.zone === 'general') {
            api.getKmsMyStatus(articleId).then(setMy).catch(() => undefined);
            if ((art.can_edit || canRequest) && art.requires_read_confirmation) api.getKmsConfirmations(articleId).then(setConfirmations).catch(() => undefined);
            else setConfirmations(null);
        }
    }).catch(e => setErr(apiErrorText(e, 'המאמר לא נמצא'))), [articleId, canRequest]);
    useEffect(() => { load(); }, [load]);

    const act = async (fn: () => Promise<unknown>, ok: string, after?: () => void) => {
        try { await fn(); enqueueSnackbar(ok, { variant: 'success' }); after?.(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const openHistory = () => api.getKmsArticleVersions(articleId).then(setVersions).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת ההיסטוריה'), { variant: 'error' }));

    if (err) return <Alert severity="warning">{err}</Alert>;
    if (!a) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const edit = a.can_edit && !readOnly;
    const p = a.promotion;
    const confirmed = confirmations?.filter(c => c.status === 'confirmed').length ?? 0;
    const questions = confirmations?.filter(c => c.status === 'question').length ?? 0;
    const overdue = !!a.confirm_due_at && a.confirm_due_at < new Date().toISOString().slice(0, 10);
    const dueText = a.confirm_due_at ? new Date(a.confirm_due_at).toLocaleDateString('he-IL') : '';
    const answer = async (status: 'confirmed' | 'question', comment?: string) => {
        if (status === 'confirmed' && a.confirm_quiz?.length) { setQuiz({ answers: a.confirm_quiz.map(() => null), wrong: [], busy: false }); return; }
        act(() => api.confirmKmsRead(a.id, { status, comment }), status === 'confirmed' ? 'תודה — האישור נשמר' : 'השאלה נשלחה למבקש/ת',
            () => { setQuestion(null); load(); onChanged?.(); });
    };
    const submitQuiz = async () => {
        if (!quiz) return;
        setQuiz({ ...quiz, busy: true });
        try {
            const r = await api.confirmKmsRead(a.id, { status: 'confirmed', answers: quiz.answers.map(x => x ?? -1) });
            if (r.ok) { setQuiz(null); enqueueSnackbar('כל התשובות נכונות — האישור נשמר', { variant: 'success' }); load(); onChanged?.(); }
            else setQuiz({ ...quiz, wrong: r.wrong || [], busy: false });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error' }); setQuiz({ ...quiz, busy: false }); }
    };
    const csv = async () => {
        try {
            const url = URL.createObjectURL(await api.downloadKmsConfirmationsCsv(a.id));
            const el = document.createElement('a'); el.href = url; el.download = `${a.title} - אישורים.csv`; document.body.appendChild(el); el.click(); el.remove(); URL.revokeObjectURL(url);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }); }
    };

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }} data-testid="kms-view">
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, flexWrap: 'wrap' }}>
                <Box sx={{ flex: 1, minWidth: 260 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <Chip size="small" icon={KIND_ICON[a.kind]} label={KIND_LABEL[a.kind]} sx={{ bgcolor: `${KIND_COLOR[a.kind]}1a`, color: KIND_COLOR[a.kind], '& .MuiChip-icon': { color: KIND_COLOR[a.kind] } }} />
                        {a.language && <Chip size="small" variant="outlined" label={a.language} dir="ltr" />}
                        <Chip size="small" variant="outlined" label={a.zone === 'personal' ? 'אישי' : 'כללי'} />
                    </Box>
                    <Typography variant="h4" fontWeight={800} sx={{ mt: 1, color: 'primary.dark' }}>{a.title}</Typography>
                    <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
                        {a.created_by_name ? `נכתב ע״י ${a.created_by_name} · ` : ''}{when(a.created_at)}
                        {a.updated_at && a.updated_at !== a.created_at ? ` · עודכן ${when(a.updated_at)}${a.updated_by_name ? ` ע״י ${a.updated_by_name}` : ''}` : ''}
                    </Typography>
                    {!!a.tags?.length && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 1 }}>{a.tags.map(t => <Chip key={t} size="small" label={t} color="primary" variant="outlined" />)}</Box>}
                </Box>
                <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
                    {!readOnly && <Tooltip title={a.is_favorite ? 'הסרה מהמועדפים' : 'הוספה למועדפים'}>
                        <IconButton onClick={() => act(() => api.setKmsFavorite(a.id, !a.is_favorite), a.is_favorite ? 'הוסר מהמועדפים' : 'נוסף למועדפים', () => { setA({ ...a, is_favorite: !a.is_favorite }); onChanged?.(); })}
                            sx={{ border: 1, borderColor: 'divider' }} aria-label="מועדף" data-testid="kms-favorite">
                            {a.is_favorite ? <StarIcon sx={{ color: '#f9a825' }} /> : <StarOffIcon />}
                        </IconButton></Tooltip>}
                    <Tooltip title="היסטוריית גרסאות"><IconButton onClick={openHistory} sx={{ border: 1, borderColor: 'divider' }} aria-label="היסטוריה"><HistoryIcon /></IconButton></Tooltip>
                    {a.zone === 'general' && !readOnly && <Tooltip title="עותק לאזור האישי שלי — להתאמה לעצמי">
                        <IconButton onClick={() => act(() => api.copyKmsToPersonal(a.id), 'נוצר עותק באזור האישי', onChanged)} sx={{ border: 1, borderColor: 'divider' }} aria-label="העתקה לאישי" data-testid="kms-copy-personal"><CopyIcon /></IconButton>
                    </Tooltip>}
                    {a.zone === 'personal' && edit && p?.status !== 'pending' && (
                        <Button variant="outlined" startIcon={<SendIcon />} onClick={() => setPromote(true)} data-testid="kms-promote">הצעה לאזור הכללי</Button>
                    )}
                    {edit && <Button variant="contained" startIcon={<EditIcon />} onClick={onEdit} data-testid="kms-edit">עריכה</Button>}
                    {edit && <Tooltip title="העברה לסל המחזור"><IconButton color="error" onClick={() => onDelete?.(a)} sx={{ border: 1, borderColor: 'divider' }} aria-label="מחיקה"><DeleteIcon /></IconButton></Tooltip>}
                </Box>
            </Box>

            {p?.status === 'pending' && !readOnly && (
                <Alert severity="info" data-testid="kms-promotion-pending" action={<Button color="inherit" size="small" onClick={() => act(() => api.cancelKmsPromotion(p.id), 'הבקשה בוטלה', load)}>ביטול הבקשה</Button>}>
                    נשלח לאישור להעברה לאזור הכללי ({when(p.requested_at)}). תקבל/י מייל כשתתקבל החלטה.
                </Alert>
            )}
            {p?.status === 'rejected' && <Alert severity="warning">הבקשה להעברה לאזור הכללי נדחתה{p.decided_by_name ? ` ע״י ${p.decided_by_name}` : ''}{p.decision_note ? `: ${p.decision_note}` : ''}. אפשר לתקן ולשלוח שוב.</Alert>}
            {p?.status === 'approved' && p.result_article_id && (
                <Alert severity="success" action={<Button color="inherit" size="small" onClick={() => onOpen?.(p.result_article_id!, 'general')}>לעותק הכללי</Button>}>
                    אושר לאזור הכללי{p.decided_by_name ? ` ע״י ${p.decided_by_name}` : ''}.
                </Alert>
            )}
            {my?.needs_confirmation && !readOnly && (
                <Alert severity={overdue ? 'error' : 'warning'} data-testid="kms-answer">
                    <Typography fontWeight={700}>התבקשת לקרוא, להבין ולאשר את המאמר{dueText ? ` עד ${dueText}` : ''}{overdue ? ' — עבר התאריך' : ''}</Typography>
                    {!!a.confirm_quiz?.length && <Typography variant="body2">לפני האישור — בוחן קצר של {a.confirm_quiz.length} שאלות על המאמר.</Typography>}
                    {my.status === 'question' && <Typography variant="body2" sx={{ mt: 0.5 }}>שאלת: «{my.comment}». כשהכול ברור — אשר/י.</Typography>}
                    <Box sx={{ display: 'flex', gap: 1, mt: 1, flexWrap: 'wrap' }}>
                        <Button size="small" variant="contained" color="success" onClick={() => answer('confirmed')} data-testid="kms-confirm-read">קראתי, הבנתי ומאשר/ת</Button>
                        <Button size="small" variant="outlined" color="inherit" onClick={() => setQuestion(my.status === 'question' ? my.comment || '' : '')} data-testid="kms-ask">יש לי שאלה</Button>
                    </Box>
                </Alert>
            )}
            {confirmations && (
                <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }} data-testid="kms-confirmations">
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                        <Typography variant="subtitle2" fontWeight={700}>אישרו {confirmed} מתוך {confirmations.length}{questions ? ` · ${questions} שאלות` : ''}</Typography>
                        {dueText && <Chip size="small" color={overdue && confirmed < confirmations.length ? 'error' : 'default'} label={`עד ${dueText}`} />}
                        <LinearProgress variant="determinate" color={confirmed === confirmations.length ? 'success' : 'primary'} value={confirmations.length ? (confirmed / confirmations.length) * 100 : 0}
                            sx={{ flex: 1, minWidth: 120, height: 8, borderRadius: 4 }} />
                        {canRequest && confirmed < confirmations.length && <Button size="small" startIcon={<RemindIcon />} data-testid="kms-remind"
                            onClick={() => act(() => api.remindKms(a.id), 'התזכורת נשלחה')}>שליחת תזכורת</Button>}
                        <Button size="small" startIcon={<CsvIcon />} onClick={csv}>ייצוא</Button>
                    </Box>
                    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                        {confirmations.map(c => (
                            <Tooltip key={c.id} title={(c.status === 'question' ? `שאלה: ${c.comment}` : c.status === 'confirmed' ? `אישר/ה ${when(c.responded_at || c.confirmed_at)}` : `נשלח ${when(c.assigned_at)}${c.reminded_at ? ` · תזכורת ${when(c.reminded_at)}` : ''}`)
                                + (c.quiz_attempts ? ` · ניסיונות בבוחן: ${c.quiz_attempts}` : '')}>
                                <Chip size="small" color={c.status === 'confirmed' ? 'success' : c.status === 'question' ? 'warning' : overdue ? 'error' : 'default'}
                                    variant={c.status === 'pending' ? 'outlined' : 'filled'}
                                    label={`${c.user_name}${c.status === 'confirmed' ? ' · אישר/ה' : c.status === 'question' ? ' · שאלה' : ' · ממתין'}`} />
                            </Tooltip>
                        ))}
                    </Box>
                    {confirmations.filter(c => c.status === 'question').map(c => (
                        <Typography key={c.id} variant="body2" sx={{ mt: 1 }}><b>{c.user_name}</b> שאל/ה: «{c.comment}»</Typography>
                    ))}
                </Paper>
            )}
            <Dialog open={!!quiz} onClose={() => setQuiz(null)} maxWidth="sm" fullWidth data-testid="kms-quiz">
                <DialogTitle>בוחן קצר לפני האישור</DialogTitle>
                <DialogContent dividers sx={{ display: 'grid', gap: 2 }}>
                    {quiz && quiz.wrong.length > 0 && <Alert severity="error">לא נכון ב{quiz.wrong.length === 1 ? 'שאלה' : `-${quiz.wrong.length} שאלות`} {quiz.wrong.map(i => i + 1).join(', ')}. כדאי לקרוא שוב את המאמר ולנסות שוב.</Alert>}
                    {quiz && a.confirm_quiz?.map((q, i) => (
                        <Box key={i} sx={{ p: 1, borderRadius: 1.5, border: 1, borderColor: quiz.wrong.includes(i) ? 'error.main' : 'transparent' }}>
                            <Typography fontWeight={700} gutterBottom>{i + 1}. {q.q}</Typography>
                            <RadioGroup value={quiz.answers[i] ?? ''} onChange={e => setQuiz({ ...quiz, wrong: quiz.wrong.filter(w => w !== i), answers: quiz.answers.map((x, j) => (j === i ? Number(e.target.value) : x)) })}>
                                {q.options.map((o, k) => <FormControlLabel key={k} value={k} control={<Radio size="small" />} label={o} data-testid={`kms-quiz-answer-${i}-${k}`} />)}
                            </RadioGroup>
                        </Box>
                    ))}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setQuiz(null)}>חזרה למאמר</Button>
                    <Button variant="contained" color="success" disabled={!quiz || quiz.busy || quiz.answers.some(x => x == null)} onClick={submitQuiz} data-testid="kms-quiz-submit">בדיקה ואישור</Button>
                </DialogActions>
            </Dialog>
            <Dialog open={question !== null} onClose={() => setQuestion(null)} maxWidth="sm" fullWidth>
                <DialogTitle>שאלה או הערה למבקש/ת</DialogTitle>
                <DialogContent>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>המבקש/ת יקבל/תקבל מייל עם השאלה. אחרי שתקבל/י תשובה — חזור/י לאשר.</Typography>
                    <TextField autoFocus fullWidth multiline minRows={3} value={question || ''} onChange={e => setQuestion(e.target.value)} inputProps={{ 'data-testid': 'kms-question' }} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setQuestion(null)}>ביטול</Button>
                    <Button variant="contained" disabled={!question?.trim()} onClick={() => answer('question', question || '')} data-testid="kms-question-send">שליחה</Button>
                </DialogActions>
            </Dialog>

            <Divider />
            <SmartArticleRenderer content={a.content || ''} />
            <Divider />
            <KmsAttachmentsList articleId={a.id} canEdit={edit} />

            <KmsPromoteDialog articleId={a.id} title={a.title} open={promote} onClose={sent => { setPromote(false); if (sent) { load(); onChanged?.(); } }} />

            <Drawer anchor="left" open={versions !== null} onClose={() => setVersions(null)}>
                <Box sx={{ width: { xs: '100vw', sm: 380 }, p: 2 }} data-testid="kms-history">
                    <Typography variant="h6" gutterBottom>היסטוריית גרסאות</Typography>
                    {!versions?.length ? <Typography color="text.secondary">אין גרסאות קודמות — הגרסה נשמרת בכל שינוי של הכותרת, הטקסט או התגיות.</Typography> : (
                        <List>
                            {versions.map(v => (
                                <ListItemButton key={v.id} divider onClick={() => api.getKmsArticleVersion(a.id, v.id).then(setPreview).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))}>
                                    <ListItemText primary={`גרסה ${v.version_number}${v.change_summary ? ` — ${v.change_summary}` : ''}`} secondary={`${when(v.created_at)} · ${v.created_by_name}`} />
                                </ListItemButton>
                            ))}
                        </List>
                    )}
                </Box>
            </Drawer>
            <Dialog open={!!preview} onClose={() => setPreview(null)} maxWidth="md" fullWidth>
                <DialogTitle>גרסה {preview?.version_number}: {preview?.title}</DialogTitle>
                <DialogContent dividers><SmartArticleRenderer content={preview?.content || ''} /></DialogContent>
                <DialogActions>
                    <Button onClick={() => setPreview(null)}>סגירה</Button>
                    {edit && preview && <Button variant="contained" onClick={() => window.confirm('לשחזר את הגרסה הזו? המצב הנוכחי יישמר בהיסטוריה.') &&
                        act(() => api.restoreKmsArticleVersion(a.id, preview.id), 'הגרסה שוחזרה', () => { setPreview(null); setVersions(null); load(); onChanged?.(); })}>שחזור הגרסה</Button>}
                </DialogActions>
            </Dialog>
        </Box>
    );
}
