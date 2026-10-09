/**
 * Editor of an article in «מאגר מידע פנימי» (docs/INTERNAL_KMS.md): kind (article / how-to / script / code — a script or
 * code starts as a code block in its language), folder, tags, change note, and in the general zone the read confirmation
 * (who must confirm, «ask everyone again»). Unsaved changes are protected (leaving the page / «ביטול» ask first).
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, FormControlLabel, MenuItem, Paper, TextField, ToggleButton,
    ToggleButtonGroup, Typography,
} from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import { KIND_LABEL, type KmsFolder, type KmsKind, type KmsQuizQuestion, type KmsZone } from '../../../types/kms';
import { RichTextEditor } from '../../RichTextEditor/RichTextEditor';
import { normalizeNbsp } from '../../../utils/articleHtml';
import { apiErrorText } from '../../../utils/passwords';
import { KmsReadConfirmSelect } from './KmsReadConfirmSelect';
import { KmsQuizEditor, quizProblem } from './KmsQuizEditor';
import { KIND_ICON } from '../kindIcons';
import { useAuth } from '../../../contexts/AuthContext';
import { checkPermission } from '../../PermissionGuard';

const LANGUAGES = ['powershell', 'bash', 'cmd', 'python', 'sql', 'javascript', 'json', 'yaml', 'xml', 'html', 'css', 'php', 'csharp', 'vbscript', 'text'];
const codeTemplate = (lang: string) => `<pre><code class="language-${lang || 'text'}"></code></pre><p></p>`;

interface Props {
    zone: KmsZone;
    articleId: string | null;
    folderId: string | null;
    folders: KmsFolder[];
    onSave: (article?: { id: string }) => void;
    onCancel: () => void;
}

export function KmsArticleEditor({ zone, articleId, folderId, folders, onSave, onCancel }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canRequest = checkPermission(user, 'kms.confirm_request', 'write');   // «בקשת אישור קריאה»
    const [loading, setLoading] = useState(!!articleId);
    const [saving, setSaving] = useState(false);
    const [title, setTitle] = useState('');
    const [content, setContent] = useState('');
    const [tags, setTags] = useState<string[]>([]);
    const [kind, setKind] = useState<KmsKind>('article');
    const [language, setLanguage] = useState('');
    const [folder, setFolder] = useState<string | null>(folderId);
    const [requires, setRequires] = useState(false);
    const [due, setDue] = useState('');
    const [quizOn, setQuizOn] = useState(false);
    const [quiz, setQuiz] = useState<KmsQuizQuestion[]>([]);
    const [assignees, setAssignees] = useState<string[]>([]);
    const [hadConfirmations, setHadConfirmations] = useState(false);
    const [reconfirm, setReconfirm] = useState(false);
    const [summary, setSummary] = useState('');
    const [editorKey, setEditorKey] = useState(0);         // the editor is uncontrolled: remount after loading / a template
    const [dirty, setDirty] = useState(false);

    useEffect(() => {
        if (!articleId) return;
        (async () => {
            try {
                const a = await api.getKmsArticle(articleId);
                setTitle(a.title); setContent(a.content || ''); setTags(a.tags || []); setKind(a.kind || 'article'); setLanguage(a.language || '');
                setFolder(a.folder_id ?? null); setRequires(!!a.requires_read_confirmation); setDue(a.confirm_due_at || '');
                setQuiz(a.confirm_quiz || []); setQuizOn(!!a.confirm_quiz?.length);
                if (zone === 'general' && a.requires_read_confirmation && checkPermission(user, 'kms.confirm_request', 'write')) {
                    const c = await api.getKmsConfirmations(articleId);
                    setAssignees(c.map(x => x.user_id)); setHadConfirmations(c.some(x => x.status !== 'pending'));
                }
                setEditorKey(k => k + 1);
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת המאמר'), { variant: 'error' }); }
            finally { setLoading(false); }
        })();
    }, [articleId, zone, enqueueSnackbar, user]);

    useEffect(() => {          // leaving the page with unsaved changes asks first
        if (!dirty) return;
        const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
        window.addEventListener('beforeunload', h);
        return () => window.removeEventListener('beforeunload', h);
    }, [dirty]);

    const touch = <T,>(set: (v: T) => void) => (v: T) => { set(v); setDirty(true); };
    const chooseKind = (k: KmsKind | null) => {
        if (!k) return;
        setKind(k); setDirty(true);
        const empty = !content.replace(/<[^>]+>/g, '').trim();
        if ((k === 'script' || k === 'code') && empty) {
            const lang = language || (k === 'script' ? 'powershell' : 'text');
            setLanguage(lang); setContent(codeTemplate(lang)); setEditorKey(n => n + 1);
        }
    };
    const folderPaths = useMemo(() => {
        const by = new Map(folders.map(f => [f.id, f]));
        const path = (f: KmsFolder): string => (f.parent_id && by.get(f.parent_id) ? `${path(by.get(f.parent_id)!)} / ` : '') + f.name;
        return folders.map(f => ({ id: f.id, label: path(f) })).sort((a, b) => a.label.localeCompare(b.label, 'he'));
    }, [folders]);

    const save = async () => {
        if (!title.trim()) { enqueueSnackbar('חובה להזין כותרת', { variant: 'warning' }); return; }
        const useQuiz = zone === 'general' && canRequest && requires && quizOn && quiz.length > 0;
        if (useQuiz && quizProblem(quiz)) { enqueueSnackbar(quizProblem(quiz), { variant: 'warning' }); return; }
        setSaving(true);
        const body = {
            title: title.trim(), content: normalizeNbsp(content), tags, folder_id: folder, kind,
            language: (kind === 'script' || kind === 'code') ? (language || null) : null,
            ...(zone === 'general' && canRequest ? { requires_read_confirmation: requires, assignees: requires ? assignees : [], reconfirm: requires && reconfirm,
                confirm_due_at: requires && due ? due : null,
                confirm_quiz: useQuiz ? quiz.map(q => ({ ...q, options: q.options.map(o => o.trim()) })) : null } : {}),
        };
        try {
            const saved = articleId
                ? await api.updateKmsArticle(articleId, { ...body, change_summary: summary.trim() || undefined })
                : await api.createKmsArticle({ ...body, zone });
            enqueueSnackbar(articleId ? 'המאמר עודכן' : 'המאמר נוצר', { variant: 'success' });
            setDirty(false);
            onSave(saved);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        finally { setSaving(false); }
    };
    const cancel = () => { if (!dirty || window.confirm('לבטל את השינויים שלא נשמרו?')) onCancel(); };

    if (loading) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }} data-testid="kms-editor">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>{articleId ? 'עריכה' : 'חדש'} — {zone === 'personal' ? 'אזור אישי' : 'אזור כללי'}</Typography>
                <Button onClick={cancel} disabled={saving}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={saving} startIcon={saving ? <CircularProgress size={14} color="inherit" /> : undefined} data-testid="kms-save">שמירה</Button>
            </Box>
            <ToggleButtonGroup exclusive size="small" value={kind} onChange={(_, v) => chooseKind(v)} aria-label="סוג">
                {(Object.keys(KIND_LABEL) as KmsKind[]).map(k => <ToggleButton key={k} value={k} sx={{ gap: 0.75, px: 1.5 }} data-testid={`kms-kind-${k}`}>{KIND_ICON[k]}{KIND_LABEL[k]}</ToggleButton>)}
            </ToggleButtonGroup>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: (kind === 'script' || kind === 'code') ? '2fr 1fr 1fr' : '2fr 1fr' } }}>
                <TextField label="כותרת" value={title} onChange={e => touch(setTitle)(e.target.value)} required autoFocus={!articleId} inputProps={{ 'data-testid': 'kms-title' }} />
                {(kind === 'script' || kind === 'code') && (
                    <Autocomplete freeSolo options={LANGUAGES} value={language} onInputChange={(_, v) => touch(setLanguage)(v)}
                        renderInput={p => <TextField {...p} label="שפה" helperText="להדגשה ולתבנית" />} />
                )}
                <TextField select label="תיקייה" value={folder ?? ''} onChange={e => touch(setFolder)(e.target.value || null)}>
                    <MenuItem value="">ללא תיקייה (ברמה העליונה)</MenuItem>
                    {folderPaths.map(f => <MenuItem key={f.id} value={f.id}>{f.label}</MenuItem>)}
                </TextField>
            </Box>
            {(kind === 'script' || kind === 'code') && (
                <Alert severity="info" sx={{ py: 0 }}>הקוד נכתב בתוך בלוק הקוד (כפתור &lt;/&gt; בסרגל). בתצוגה יש לו כפתור העתקה. מתחת אפשר להוסיף הסבר — מתי ואיך להשתמש.</Alert>
            )}
            <RichTextEditor key={`${articleId || 'new'}-${editorKey}`} value={content} onChange={v => { setContent(v); setDirty(true); }}
                uploadImage={async file => (await api.uploadFile(file)).url} onError={msg => enqueueSnackbar(msg, { variant: 'error' })} minHeight={320} />
            <Autocomplete multiple freeSolo options={[] as string[]} value={tags} onChange={(_, v) => touch(setTags)(Array.from(new Set(v.map(x => x.trim()).filter(Boolean))))}
                renderTags={(v, getTagProps) => v.map((t, i) => <Chip size="small" label={t} {...getTagProps({ index: i })} key={t} />)}
                renderInput={p => <TextField {...p} label="תגיות" placeholder="Enter להוספה — למשל: Exchange, VPN, הדפסה" />} />
            {articleId && (
                <TextField size="small" label="מה השתנה (יופיע בהיסטוריית הגרסאות)" value={summary} onChange={e => setSummary(e.target.value)} placeholder="למשל: עודכנו הוראות ההתקנה" />
            )}
            {zone === 'general' && canRequest && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }} data-testid="kms-request-section">
                    <FormControlLabel control={<Checkbox checked={requires} onChange={e => touch(setRequires)(e.target.checked)} />}
                        label={<Box><Typography fontWeight={600}>בקשת אישור: לקרוא, להבין ולאשר</Typography><Typography variant="caption" color="text.secondary">המשתמשים שנבחרו מקבלים מייל, רואים את המאמר ב«לקריאה» ועונים «קראתי, הבנתי ומאשר/ת» או «יש לי שאלה». את מצב התשובות רואים במאמר וב«אישורי קריאה».</Typography></Box>}
                        data-testid="kms-requires" />
                    {requires && <Box sx={{ mt: 1.5, display: 'grid', gap: 1.5 }}>
                        <KmsReadConfirmSelect value={assignees} onChange={v => { setAssignees(v); setDirty(true); }} />
                        <TextField type="date" label="לאשר עד (אופציונלי)" value={due} onChange={e => touch(setDue)(e.target.value)} InputLabelProps={{ shrink: true }}
                            sx={{ maxWidth: 240 }} helperText="יום לפני ואחרי התאריך — תזכורת אוטומטית במייל" inputProps={{ 'data-testid': 'kms-due' }} />
                        <FormControlLabel control={<Checkbox checked={quizOn} onChange={e => { touch(setQuizOn)(e.target.checked); if (e.target.checked && !quiz.length) setQuiz([{ q: '', options: ['', ''], correct: 0 }]); }} />}
                            data-testid="kms-quiz-on"
                            label={<Box><Typography fontWeight={600}>בוחן קצר לפני האישור (אופציונלי)</Typography><Typography variant="caption" color="text.secondary">2–5 שאלות; אפשר לאשר רק אחרי שעונים נכון על כולן. התשובות הנכונות לא מוצגות למשיבים.</Typography></Box>} />
                        {quizOn && <KmsQuizEditor value={quiz} onChange={q => { setQuiz(q); setDirty(true); }} />}
                        {hadConfirmations && <FormControlLabel control={<Checkbox checked={reconfirm} onChange={e => setReconfirm(e.target.checked)} />}
                            label="השינוי מהותי — לבקש מכולם לאשר שוב (מי שכבר אישר יתבקש שוב)" />}
                    </Box>}
                </Paper>
            )}
        </Box>
    );
}
