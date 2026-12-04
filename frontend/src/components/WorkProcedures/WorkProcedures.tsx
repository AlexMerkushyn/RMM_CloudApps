/**
 * «נהלי עבודה» of a company (owner 2026-10-21; backend routers/work_procedures.py, docs/WORK_PROCEDURES.md): three columns,
 * right to left (RTL) — critical (red), important (yellow), other (green); a procedure shows as its title and opens on a dark
 * full-screen layer like a photo gallery (← → go through all of them, Esc closes). «הוספת נוהל» opens the article editor
 * with «בקשת אישור: לקרוא, להבין ולאשר» and the optional quiz — the components of «מאגר מידע פנימי».
 * Writers edit and drag a procedure inside a column or to another one. ?open=<id> (the e-mail / the bell) opens one.
 * Adding and deleting have their own permissions (owner 2026-12-04): `canAdd` = portfolio.work_procedures_add,
 * `canDelete` = portfolio.work_procedures_delete, both from /auth/me (PortfolioPage); a main company's procedure is never deleted here.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link as RouterLink, useSearchParams } from 'react-router-dom';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
    LinearProgress, MenuItem, Paper, Radio, RadioGroup, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, ChevronLeft as NextIcon, ChevronRight as PrevIcon, Close as CloseIcon, DeleteOutline as DeleteIcon, DragIndicator as DragIcon,
    EditOutlined as EditIcon, HelpOutline as QuestionIcon, NotificationsActive as RemindIcon, TaskAlt as DoneIcon, PendingActions as PendingIcon,
} from '@mui/icons-material';
import { DndContext, PointerSensor, closestCorners, useDroppable, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useSnackbar } from 'notistack';
import { api, type WorkProcedure, type WpConfirmation, type WpLevel } from '../../api/client';
import { SmartArticleRenderer } from '../SmartArticleRenderer';
import { RichTextEditor } from '../RichTextEditor/RichTextEditor';
import { KmsReadConfirmSelect } from '../InternalKms/KmsArticleEditor/KmsReadConfirmSelect';
import { KmsQuizEditor, quizProblem } from '../InternalKms/KmsArticleEditor/KmsQuizEditor';
import type { KmsQuizQuestion } from '../../types/kms';
import { normalizeNbsp } from '../../utils/articleHtml';
import { apiErrorText } from '../../utils/passwords';

const LEVELS: { key: WpLevel; label: string; one: string; color: string; bg: string }[] = [
    { key: 'critical', label: 'נהלים קריטיים', one: 'נוהל קריטי', color: '#d32f2f', bg: 'rgba(211, 47, 47, 0.08)' },
    { key: 'important', label: 'נהלים חשובים', one: 'נוהל חשוב', color: '#f9a825', bg: 'rgba(249, 168, 37, 0.12)' },
    { key: 'other', label: 'נהלים נוספים', one: 'נוהל נוסף', color: '#2e7d32', bg: 'rgba(46, 125, 50, 0.08)' },
];
const LEVEL = Object.fromEntries(LEVELS.map(l => [l.key, l])) as Record<WpLevel, (typeof LEVELS)[number]>;
const date = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '');

/* ---------------- a card in a column ---------------- */

const Card: React.FC<{ p: WorkProcedure; canEdit: boolean; onOpen: () => void }> = ({ p, canEdit, onOpen }) => {
    // a main company's procedure (owner 2026-11-26) is read-only here — never dragged, edited only in its own company
    const movable = canEdit && !p.inherited;
    const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: p.id, disabled: !movable });
    const c = p.confirmations;
    return (
        <Paper ref={setNodeRef} variant="outlined" data-testid="wp-card"
            sx={{ p: 1, pl: 1.25, mb: 1, borderRadius: 2, display: 'flex', alignItems: 'center', gap: 0.75, cursor: 'pointer',
                borderInlineStart: `4px solid ${LEVEL[p.level].color}`, opacity: isDragging ? 0.5 : 1,
                transform: CSS.Transform.toString(transform), transition, '&:hover': { bgcolor: 'action.hover' } }}
            onClick={onOpen}>
            {movable && <IconButton size="small" {...attributes} {...listeners} onClick={e => e.stopPropagation()} aria-label="גרירה" sx={{ cursor: 'grab', touchAction: 'none', p: 0.25 }}>
                <DragIcon fontSize="small" /></IconButton>}
            <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography variant="body2" fontWeight={600}>{p.title}</Typography>
                {p.inherited && <Typography variant="caption" color="text.secondary" component="div" data-testid="wp-inherited">מהחברה הראשית «{p.inherited.company}»</Typography>}
            </Box>
            {p.my && p.my.status !== 'confirmed' && <Tooltip title={p.my.status === 'question' ? 'שאלת שאלה — ממתין לתשובה' : 'ממתין לאישור שלך'}>
                <PendingIcon fontSize="small" color={p.my.status === 'question' ? 'warning' : 'error'} data-testid="wp-my-pending" /></Tooltip>}
            {p.my?.status === 'confirmed' && <Tooltip title="אישרת את הנוהל"><DoneIcon fontSize="small" color="success" /></Tooltip>}
            {c && c.total > 0 && <Tooltip title={`אישרו ${c.confirmed} מתוך ${c.total}${c.question ? ` · ${c.question} שאלות` : ''}`}>
                <Chip size="small" label={`${c.confirmed}/${c.total}`} color={c.confirmed === c.total ? 'success' : 'default'} variant="outlined" sx={{ height: 20 }} /></Tooltip>}
        </Paper>
    );
};

const Column: React.FC<{ level: WpLevel; items: WorkProcedure[]; canEdit: boolean; canAdd: boolean; onOpen: (p: WorkProcedure) => void; onAdd: () => void }> = ({ level, items, canEdit, canAdd, onOpen, onAdd }) => {
    const { setNodeRef, isOver } = useDroppable({ id: `col:${level}` });
    const m = LEVEL[level];
    return (
        <Paper variant="outlined" dir="rtl" sx={{ borderRadius: 3, overflow: 'hidden', borderColor: m.color, minHeight: 220, display: 'flex', flexDirection: 'column' }} data-testid={`wp-col-${level}`}>
            <Box sx={{ bgcolor: m.color, color: level === 'important' ? '#3e2723' : '#fff', px: 1.5, py: 1, display: 'flex', alignItems: 'center', gap: 1 }}>
                <Typography fontWeight={700} sx={{ flex: 1 }}>{m.label}</Typography>
                <Chip size="small" label={items.length} sx={{ bgcolor: 'rgba(255,255,255,0.35)', color: 'inherit', height: 20 }} />
                {canAdd && <Tooltip title="הוספת נוהל לעמודה הזו"><IconButton size="small" onClick={onAdd} sx={{ color: 'inherit' }} aria-label={`הוספה ל${m.label}`}><AddIcon fontSize="small" /></IconButton></Tooltip>}
            </Box>
            <Box ref={setNodeRef} sx={{ p: 1, flex: 1, bgcolor: isOver ? m.bg : 'transparent', transition: 'background .15s' }}>
                <SortableContext items={items.map(p => p.id)} strategy={verticalListSortingStrategy}>
                    {items.map(p => <Card key={p.id} p={p} canEdit={canEdit} onOpen={() => onOpen(p)} />)}
                </SortableContext>
                {!items.length && <Typography variant="body2" color="text.secondary" sx={{ textAlign: 'center', mt: 3 }}>אין נהלים</Typography>}
            </Box>
        </Paper>
    );
};

/* ---------------- the editor ---------------- */

const Editor: React.FC<{ companyId: string; id: string | null; level: WpLevel; onClose: () => void; onSaved: (p: WorkProcedure) => void }> = ({ companyId, id, level: initialLevel, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [loading, setLoading] = useState(!!id);
    const [title, setTitle] = useState('');
    const [level, setLevel] = useState<WpLevel>(initialLevel);
    const [content, setContent] = useState('');
    const [requires, setRequires] = useState(false);
    const [assignees, setAssignees] = useState<string[]>([]);
    const [due, setDue] = useState('');
    const [quizOn, setQuizOn] = useState(false);
    const [quiz, setQuiz] = useState<KmsQuizQuestion[]>([]);
    const [reconfirm, setReconfirm] = useState(false);
    const [had, setHad] = useState(false);
    const [saving, setSaving] = useState(false);
    const [key, setKey] = useState(0);
    useEffect(() => {
        if (!id) return;
        api.wpGet(companyId, id).then(p => {
            setTitle(p.title); setLevel(p.level); setContent(p.content || ''); setKey(k => k + 1);
            setAssignees(p.assignees || []); setRequires(!!p.assignees?.length); setHad(!!p.assignees?.length);
            setDue(p.confirm_due_at || ''); setQuiz((p.confirm_quiz || []) as KmsQuizQuestion[]); setQuizOn(!!p.confirm_quiz?.length);
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'הטעינה נכשלה'), { variant: 'error' })).finally(() => setLoading(false));
    }, [companyId, id, enqueueSnackbar]);
    const save = async () => {
        if (!title.trim()) { enqueueSnackbar('חובה להזין כותרת', { variant: 'warning' }); return; }
        const useQuiz = requires && quizOn && quiz.length > 0;
        if (useQuiz && quizProblem(quiz)) { enqueueSnackbar(quizProblem(quiz), { variant: 'warning' }); return; }
        setSaving(true);
        const body = {
            title: title.trim(), level, content: normalizeNbsp(content), assignees: requires ? assignees : [],
            confirm_due_at: requires && due ? due : null, clear_due: !(requires && due), reconfirm: requires && reconfirm,
            confirm_quiz: useQuiz ? quiz.map(q => ({ ...q, options: q.options.map(o => o.trim()) })) : [],
        };
        try {
            const p = id ? await api.wpUpdate(companyId, id, body) : await api.wpCreate(companyId, body);
            enqueueSnackbar(id ? 'הנוהל עודכן' : 'הנוהל נוסף', { variant: 'success' });
            onSaved(p);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        setSaving(false);
    };
    return (
        <Dialog open onClose={() => !saving && onClose()} maxWidth="lg" fullWidth data-testid="wp-editor">
            <DialogTitle>{id ? 'עריכת נוהל' : 'נוהל חדש'}</DialogTitle>
            <DialogContent dividers>
                {loading ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <Box sx={{ display: 'grid', gap: 2 }}>
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr' } }}>
                        <TextField label="כותרת" value={title} onChange={e => setTitle(e.target.value)} required autoFocus={!id} inputProps={{ 'data-testid': 'wp-title' }} />
                        <TextField select label="סוג" value={level} onChange={e => setLevel(e.target.value as WpLevel)} inputProps={{ 'data-testid': 'wp-level' }}>
                            {LEVELS.map(l => <MenuItem key={l.key} value={l.key}><Box component="span" sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: l.color, display: 'inline-block', mx: 1 }} />{l.label}</MenuItem>)}
                        </TextField>
                    </Box>
                    <RichTextEditor key={key} value={content} onChange={setContent}
                        uploadImage={async file => (await api.uploadFile(file)).url} onError={msg => enqueueSnackbar(msg, { variant: 'error' })} minHeight={280} />
                    <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }} data-testid="wp-request-section">
                        <FormControlLabel control={<Checkbox checked={requires} onChange={e => setRequires(e.target.checked)} />} data-testid="wp-requires"
                            label={<Box><Typography fontWeight={600}>בקשת אישור: לקרוא, להבין ולאשר</Typography>
                                <Typography variant="caption" color="text.secondary">המשתמשים שנבחרו מקבלים מייל ועונים בנוהל «קראתי, הבנתי ומאשר/ת» או «יש לי שאלה».</Typography></Box>} />
                        {requires && <Box sx={{ mt: 1.5, display: 'grid', gap: 1.5 }}>
                            <KmsReadConfirmSelect value={assignees} onChange={setAssignees} loadUsers={api.wpAssignable} />
                            <TextField type="date" label="לאשר עד (אופציונלי)" value={due} onChange={e => setDue(e.target.value)} InputLabelProps={{ shrink: true }}
                                sx={{ maxWidth: 240 }} helperText="יום לפני ואחרי התאריך — תזכורת אוטומטית במייל" />
                            <FormControlLabel control={<Checkbox checked={quizOn} onChange={e => { setQuizOn(e.target.checked); if (e.target.checked && !quiz.length) setQuiz([{ q: '', options: ['', ''], correct: 0 }]); }} />}
                                data-testid="wp-quiz-on"
                                label={<Box><Typography fontWeight={600}>בוחן קצר לפני האישור (אופציונלי)</Typography><Typography variant="caption" color="text.secondary">עד 5 שאלות; אפשר לאשר רק אחרי שעונים נכון על כולן. התשובות הנכונות לא מוצגות למשיבים.</Typography></Box>} />
                            {quizOn && <KmsQuizEditor value={quiz} onChange={setQuiz} />}
                            {had && <FormControlLabel control={<Checkbox checked={reconfirm} onChange={e => setReconfirm(e.target.checked)} />}
                                label="השינוי מהותי — לבקש מכולם לאשר שוב (מי שכבר אישר יתבקש שוב)" />}
                        </Box>}
                    </Paper>
                </Box>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={saving}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={saving || loading} data-testid="wp-save"
                    startIcon={saving ? <CircularProgress size={14} color="inherit" /> : undefined}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

/* ---------------- the gallery-like viewer ---------------- */

const Viewer: React.FC<{ companyId: string; list: WorkProcedure[]; id: string; canDelete: boolean; onGo: (id: string | null) => void; onEdit: (p: WorkProcedure) => void;
    onChanged: () => void }> = ({ companyId, list, id, canDelete, onGo, onEdit, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [p, setP] = useState<WorkProcedure | null>(null);
    const [conf, setConf] = useState<WpConfirmation[] | null>(null);
    const [quiz, setQuiz] = useState<{ answers: (number | null)[]; wrong: number[] } | null>(null);
    const [ask, setAsk] = useState<string | null>(null);
    const i = list.findIndex(x => x.id === id);
    const prev = i > 0 ? list[i - 1] : null, next = i >= 0 && i < list.length - 1 ? list[i + 1] : null;
    const load = useCallback(() => {
        api.wpGet(companyId, id).then(x => { setP(x); if (x.can_edit) api.wpConfirmations(companyId, id).then(setConf).catch(() => setConf(null)); else setConf(null); })
            .catch(e => { enqueueSnackbar(apiErrorText(e, 'הנוהל לא נמצא'), { variant: 'error' }); onGo(null); });
    }, [companyId, id, enqueueSnackbar, onGo]);
    useEffect(() => { load(); }, [load]);          // the viewer is keyed by the id: a new one starts empty
    useEffect(() => {
        const key = (e: KeyboardEvent) => {
            if (quiz || ask !== null) return;
            if (e.key === 'ArrowLeft' && next) onGo(next.id);       // RTL: left = forward
            if (e.key === 'ArrowRight' && prev) onGo(prev.id);
        };
        window.addEventListener('keydown', key);
        return () => window.removeEventListener('keydown', key);
    }, [next, prev, onGo, quiz, ask]);
    const answer = async (body: { status: 'confirmed' | 'question'; comment?: string; answers?: number[] }) => {
        try {
            const r = await api.wpConfirm(companyId, id, body);
            if (!r.ok) { setQuiz(q => (q ? { ...q, wrong: r.wrong || [] } : q)); return; }
            setQuiz(null); setAsk(null);
            enqueueSnackbar(body.status === 'question' ? 'השאלה נשלחה למבקש/ת' : 'תודה — האישור נשמר', { variant: 'success' });
            load(); onChanged();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error' }); }
    };
    const m = p ? LEVEL[p.level] : null;
    const confirmed = conf?.filter(c => c.status === 'confirmed').length ?? 0;
    return (
        <Dialog open fullScreen onClose={() => onGo(null)} data-testid="wp-viewer"
            PaperProps={{ sx: { bgcolor: 'rgba(10, 12, 16, 0.96)', backgroundImage: 'none', boxShadow: 'none' } }}>
            <IconButton onClick={() => onGo(null)} aria-label="סגירה" sx={{ position: 'fixed', top: 12, insetInlineEnd: 12, color: '#fff', zIndex: 2 }} data-testid="wp-viewer-close"><CloseIcon /></IconButton>
            {prev && <IconButton onClick={() => onGo(prev.id)} aria-label="הקודם" sx={{ position: 'fixed', top: '50%', insetInlineStart: 8, color: '#fff', bgcolor: 'rgba(255,255,255,0.08)', zIndex: 2 }}><PrevIcon fontSize="large" /></IconButton>}
            {next && <IconButton onClick={() => onGo(next.id)} aria-label="הבא" sx={{ position: 'fixed', top: '50%', insetInlineEnd: 8, color: '#fff', bgcolor: 'rgba(255,255,255,0.08)', zIndex: 2 }}><NextIcon fontSize="large" /></IconButton>}
            <Box sx={{ minHeight: '100%', display: 'flex', justifyContent: 'center', alignItems: 'flex-start', py: { xs: 6, md: 5 }, px: { xs: 1, md: 9 } }} onClick={e => { if (e.target === e.currentTarget) onGo(null); }}>
                {!p || !m ? <CircularProgress sx={{ color: '#fff', mt: 10 }} /> : (
                    <Paper sx={{ width: '100%', maxWidth: 980, borderRadius: 3, overflow: 'hidden' }}>
                        <Box sx={{ bgcolor: m.color, color: p.level === 'important' ? '#3e2723' : '#fff', px: 3, py: 1.5, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                            <Typography variant="body2" fontWeight={700}>{m.one}</Typography>
                            <Box sx={{ flex: 1 }} />
                            <Typography variant="caption">{i + 1} / {list.length}</Typography>
                        </Box>
                        <Box sx={{ p: { xs: 2, md: 3 } }}>
                            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, mb: 1 }}>
                                <Box sx={{ flex: 1 }}>
                                    <Typography variant="h5" fontWeight={700} data-testid="wp-viewer-title">{p.title}</Typography>
                                    {p.inherited && <Typography variant="body2" color="text.secondary" data-testid="wp-viewer-inherited">
                                        נוהל של החברה הראשית «{p.inherited.company}» — חל גם על החברה הזו. עריכה רק{' '}
                                        <RouterLink to={`/portfolio/${p.inherited.company_id}/procedures?open=${p.id}`}>בחברה הראשית</RouterLink>.</Typography>}
                                </Box>
                                {p.can_edit && <Tooltip title="עריכה"><IconButton onClick={() => onEdit(p)} aria-label="עריכה"><EditIcon /></IconButton></Tooltip>}
                                {canDelete && !p.inherited && <Tooltip title="מחיקה"><IconButton color="error" aria-label="מחיקה" data-testid="wp-delete" onClick={async () => {
                                    if (!window.confirm(`למחוק את הנוהל «${p.title}»?`)) return;
                                    try { await api.wpDelete(companyId, p.id); enqueueSnackbar('הנוהל נמחק', { variant: 'success' }); onChanged(); onGo(null); }
                                    catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); }
                                }}><DeleteIcon /></IconButton></Tooltip>}
                            </Box>
                            <Typography variant="caption" color="text.secondary">{p.updated_by ? `עודכן ע״י ${p.updated_by} · ` : ''}{date(p.updated_at)}{p.confirm_due_at ? ` · לאשר עד ${date(p.confirm_due_at)}` : ''}</Typography>
                            <Box sx={{ mt: 2 }}><SmartArticleRenderer content={p.content || ''} /></Box>

                            {p.my && p.my.status !== 'confirmed' && (
                                <Alert severity={p.my.status === 'question' ? 'warning' : 'info'} sx={{ mt: 3 }} data-testid="wp-my-confirm"
                                    action={<Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                                        <Button size="small" variant="contained" color="success" data-testid="wp-confirm"
                                            onClick={() => (p.confirm_quiz?.length ? setQuiz({ answers: p.confirm_quiz.map(() => null), wrong: [] }) : answer({ status: 'confirmed' }))}>
                                            קראתי, הבנתי ומאשר/ת</Button>
                                        <Button size="small" startIcon={<QuestionIcon />} onClick={() => setAsk('')}>יש לי שאלה</Button>
                                    </Box>}>
                                    {p.my.status === 'question' ? `שאלת: «${p.my.comment}» — אפשר לאשר אחרי התשובה.` : 'התבקשת לקרוא, להבין ולאשר את הנוהל.'}
                                    {!!p.confirm_quiz?.length && ` לפני האישור — בוחן קצר של ${p.confirm_quiz.length} שאלות.`}
                                </Alert>
                            )}
                            {p.my?.status === 'confirmed' && <Alert severity="success" sx={{ mt: 3 }}>אישרת את הנוהל.</Alert>}

                            {conf && conf.length > 0 && (
                                <Paper variant="outlined" sx={{ p: 1.5, mt: 3, borderRadius: 2 }} data-testid="wp-confirmations">
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                                        <Typography variant="subtitle2" fontWeight={700}>אישרו {confirmed} מתוך {conf.length}</Typography>
                                        <LinearProgress variant="determinate" value={(confirmed / conf.length) * 100} color={confirmed === conf.length ? 'success' : 'primary'} sx={{ flex: 1, minWidth: 80, height: 6, borderRadius: 3 }} />
                                        {confirmed < conf.length && <Button size="small" startIcon={<RemindIcon />} onClick={async () => {
                                            try { const r = await api.wpRemind(companyId, p.id); enqueueSnackbar(r.sent ? `נשלחה תזכורת ל-${r.sent}` : 'כולם קיבלו תזכורת בשעה האחרונה', { variant: 'info' }); load(); }
                                            catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error' }); }
                                        }}>שליחת תזכורת</Button>}
                                    </Box>
                                    <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
                                        {conf.map(c => (
                                            <Tooltip key={c.id} title={(c.status === 'question' ? `שאלה: ${c.comment}` : c.status === 'confirmed' ? `אישר/ה ${date(c.responded_at)}` : `נשלח ${date(c.assigned_at)}`) + (c.quiz_attempts ? ` · ניסיונות בבוחן: ${c.quiz_attempts}` : '')}>
                                                <Chip size="small" color={c.status === 'confirmed' ? 'success' : c.status === 'question' ? 'warning' : 'default'}
                                                    label={`${c.user_name}${c.status === 'confirmed' ? ' · אישר/ה' : c.status === 'question' ? ' · שאלה' : ' · ממתין'}`} />
                                            </Tooltip>
                                        ))}
                                    </Box>
                                </Paper>
                            )}
                        </Box>
                    </Paper>
                )}
            </Box>
            <Dialog open={!!quiz} onClose={() => setQuiz(null)} maxWidth="sm" fullWidth data-testid="wp-quiz">
                <DialogTitle>בוחן קצר לפני האישור</DialogTitle>
                <DialogContent dividers>
                    {quiz && quiz.wrong.length > 0 && <Alert severity="error" sx={{ mb: 1 }}>לא נכון בשאלות {quiz.wrong.map(x => x + 1).join(', ')} — כדאי לקרוא שוב את הנוהל ולנסות שוב.</Alert>}
                    {quiz && p?.confirm_quiz?.map((q, qi) => (
                        <Box key={qi} sx={{ p: 1, borderRadius: 1.5, border: 1, borderColor: quiz.wrong.includes(qi) ? 'error.main' : 'transparent' }}>
                            <Typography fontWeight={600}>{qi + 1}. {q.q}</Typography>
                            <RadioGroup value={quiz.answers[qi] ?? ''} onChange={e => setQuiz({ wrong: quiz.wrong.filter(w => w !== qi), answers: quiz.answers.map((x, j) => (j === qi ? Number(e.target.value) : x)) })}>
                                {q.options.map((o, k) => <FormControlLabel key={k} value={k} control={<Radio size="small" />} label={o} data-testid={`wp-quiz-answer-${qi}-${k}`} />)}
                            </RadioGroup>
                        </Box>
                    ))}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setQuiz(null)}>ביטול</Button>
                    <Button variant="contained" disabled={!quiz || quiz.answers.some(a => a === null)} data-testid="wp-quiz-submit"
                        onClick={() => quiz && answer({ status: 'confirmed', answers: quiz.answers.map(a => a ?? -1) })}>שליחה ואישור</Button>
                </DialogActions>
            </Dialog>
            <Dialog open={ask !== null} onClose={() => setAsk(null)} maxWidth="sm" fullWidth>
                <DialogTitle>שאלה על הנוהל</DialogTitle>
                <DialogContent><TextField autoFocus fullWidth multiline minRows={3} value={ask || ''} onChange={e => setAsk(e.target.value)} placeholder="מה לא ברור?" sx={{ mt: 1 }} /></DialogContent>
                <DialogActions>
                    <Button onClick={() => setAsk(null)}>ביטול</Button>
                    <Button variant="contained" disabled={!ask?.trim()} onClick={() => answer({ status: 'question', comment: ask || '' })}>שליחה</Button>
                </DialogActions>
            </Dialog>
        </Dialog>
    );
};

/* ---------------- the tab ---------------- */

export const WorkProcedures: React.FC<{ companyId: string; canEdit: boolean; canAdd: boolean; canDelete: boolean }> = ({ companyId, canEdit, canAdd, canDelete }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const [list, setList] = useState<WorkProcedure[] | null>(null);
    const [editing, setEditing] = useState<{ id: string | null; level: WpLevel } | null>(null);
    const openId = params.get('open');
    const load = useCallback(() => api.wpList(companyId).then(setList).catch(e => { setList([]); enqueueSnackbar(apiErrorText(e, 'הטעינה נכשלה'), { variant: 'error' }); }),
        [companyId, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    const by = useMemo(() => Object.fromEntries(LEVELS.map(l => [l.key, (list || []).filter(p => p.level === l.key).sort((a, b) => Number(!!a.inherited) - Number(!!b.inherited) || a.order - b.order)])) as Record<WpLevel, WorkProcedure[]>,
        [list]);
    const ordered = useMemo(() => LEVELS.flatMap(l => by[l.key]), [by]);
    const go = useCallback((id: string | null) => setParams(prev => { const n = new URLSearchParams(prev); if (id) n.set('open', id); else n.delete('open'); return n; }, { replace: true }), [setParams]);
    const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));
    const dragEnd = async (e: DragEndEvent) => {
        if (!e.over || !list) return;
        const moving = list.find(p => p.id === e.active.id);
        if (!moving || moving.inherited) return;
        const own = (lvl: WpLevel) => by[lvl].filter(p => !p.inherited);          // the main company's keep their place below
        const overId = String(e.over.id);
        const target: WpLevel = overId.startsWith('col:') ? overId.slice(4) as WpLevel : (list.find(p => p.id === overId)?.level || moving.level);
        const col = own(target).filter(p => p.id !== moving.id);
        const at = overId.startsWith('col:') ? col.length : Math.max(0, col.findIndex(p => p.id === overId));
        col.splice(at, 0, { ...moving, level: target });
        const updates = col.map((p, idx) => ({ id: p.id, level: target, order: idx + 1 }));
        if (moving.level !== target) own(moving.level).filter(p => p.id !== moving.id).forEach((p, idx) => updates.push({ id: p.id, level: moving.level, order: idx + 1 }));
        setList(prev => (prev || []).map(p => { const u = updates.find(x => x.id === p.id); return u ? { ...p, level: u.level, order: u.order } : p; }));
        try { await api.wpOrder(companyId, updates); } catch (err) { enqueueSnackbar(apiErrorText(err, 'השמירה נכשלה'), { variant: 'error' }); load(); }
    };
    const pending = (list || []).filter(p => p.my && p.my.status !== 'confirmed');
    if (!list) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="wp-tab">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={600} sx={{ flex: 1 }}>נהלי עבודה</Typography>
                {canAdd && <Button variant="contained" startIcon={<AddIcon />} onClick={() => setEditing({ id: null, level: 'critical' })} data-testid="wp-add">הוספת נוהל</Button>}
            </Box>
            {pending.length > 0 && <Alert severity="warning" sx={{ mb: 2 }} data-testid="wp-pending">
                {pending.length} נהלים ממתינים לאישור שלך: {pending.map(p => p.title).join(' · ')}</Alert>}
            <DndContext sensors={sensors} collisionDetection={closestCorners} onDragEnd={dragEnd}>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' } }}>
                    {LEVELS.map(l => <Column key={l.key} level={l.key} items={by[l.key]} canEdit={canEdit} canAdd={canAdd} onOpen={p => go(p.id)} onAdd={() => setEditing({ id: null, level: l.key })} />)}
                </Box>
            </DndContext>
            {openId && <Viewer key={openId} companyId={companyId} list={ordered} id={openId} canDelete={canDelete} onGo={go} onChanged={load} onEdit={p => setEditing({ id: p.id, level: p.level })} />}
            {editing && <Editor companyId={companyId} id={editing.id} level={editing.level} onClose={() => setEditing(null)}
                onSaved={p => { setEditing(null); load(); go(p.id); }} />}
        </Box>
    );
};
