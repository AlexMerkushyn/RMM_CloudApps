/**
 * «דף הבית» of a company in «תיק לקוח» (docs/PORTFOLIO_HOME.md; backend routers/portfolio_home.py).
 * Header (name, parent / child companies, description, tags) → tiles of the other modules (employees, KB, maps,
 * diagrams, notes, Acronis) → the company's own sections (fields / contacts / text, set up by the user) with the KB card
 * → the notes board. «עריכת הדף» edits a draft of everything (sections, order, width, what is shown) and saves it at once;
 * a Creator-level user (companies:write) can save the structure as the template of pages not filled yet.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Divider, FormControlLabel, ListItemText, Menu, MenuItem, Paper, Switch, TextField, Typography,
} from '@mui/material';
import {
    Add as AddIcon, Close as CloseIcon, Edit as EditIcon, MoreVert as MoreIcon, Save as SaveIcon, SubdirectoryArrowLeft as ChildIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { NotesBoard } from '../components/NotesBoard';
import { KbCard, StatsRow } from '../components/PortfolioHome/HomeSummary';
import { SectionEditor, SectionView } from '../components/PortfolioHome/SectionCard';
import { SECTION_PRESETS, SPAN, newId, sectionHasData } from '../components/PortfolioHome/homeUtil';
import type { HomeData, HomePage, HomeSection, HomeWidgets } from '../types/portfolioHome';
import { apiErrorText } from '../utils/passwords';

const WIDGET_LABELS: { key: keyof HomeWidgets; label: string; hint: string }[] = [
    { key: 'stats', label: 'שורת נתונים', hint: 'עובדים, מאמרים, מפות, דיאגרמות, הערות' },
    { key: 'acronis', label: 'מצב הגיבויים (Acronis)', hint: 'בשורת הנתונים' },
    { key: 'kb', label: 'מאגר מידע', hint: 'מאמרים מוצמדים ומעודכנים' },
    { key: 'notes', label: 'לוח הערות', hint: '' },
    { key: 'hide_empty', label: 'הסתרת שדות ריקים', hint: 'שדות וסעיפים בלי ערך לא יוצגו' },
];

const clone = (d: HomeData): HomeData => JSON.parse(JSON.stringify(d));
const span = (w: HomeSection['width']) => ({ gridColumn: { xs: 'span 12', md: `span ${SPAN[w].md}`, lg: `span ${SPAN[w].lg}` } });

interface Props { companyId: string; onUpdate: () => void }

export const CompanyHome: React.FC<Props> = ({ companyId, onUpdate }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canEdit = checkPermission(user, 'portfolio.home', 'write');
    const canNotes = checkPermission(user, 'portfolio.notes', 'read');
    const canTemplate = checkPermission(user, 'companies', 'write');
    const [page, setPage] = useState<HomePage | null>(null);
    const [error, setError] = useState('');
    const [draft, setDraft] = useState<HomeData | null>(null);
    const [dirty, setDirty] = useState(false);
    const [saving, setSaving] = useState(false);
    const [addEl, setAddEl] = useState<HTMLElement | null>(null);
    const [moreEl, setMoreEl] = useState<HTMLElement | null>(null);
    const notesRef = useRef<HTMLDivElement>(null);

    const load = useCallback(() => api.portfolioHome(companyId).then(p => { setPage(p); setError(''); })
        .catch(e => setError(apiErrorText(e, 'טעינת הדף נכשלה'))), [companyId]);
    useEffect(() => { load(); }, [load]);

    // unsaved changes survive neither a reload nor closing the tab without a warning
    useEffect(() => {
        if (!dirty) return;
        const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
        window.addEventListener('beforeunload', h);
        return () => window.removeEventListener('beforeunload', h);
    }, [dirty]);

    if (error) return <Box sx={{ p: { xs: 1.5, md: 3 } }}><Alert severity="error" action={<Button onClick={load}>ניסיון נוסף</Button>}>{error}</Alert></Box>;
    if (!page) return <Box textAlign="center" py={8}><CircularProgress /></Box>;

    const data = draft || page.data;
    const editing = !!draft;
    const w = data?.widgets;
    const change = (d: HomeData) => { setDraft(d); setDirty(true); };
    const setSection = (id: string, s: HomeSection) => change({ ...draft!, sections: draft!.sections.map(x => (x.id === id ? s : x)) });
    const moveSection = (i: number, d: -1 | 1) => {
        const list = [...draft!.sections], j = i + d;
        if (j < 0 || j >= list.length) return;
        [list[i], list[j]] = [list[j], list[i]];
        change({ ...draft!, sections: list });
    };
    const startEdit = () => { if (page.data) { setDraft(clone(page.data)); setDirty(false); } };
    const cancel = () => { if (!dirty || window.confirm('לבטל את השינויים שלא נשמרו?')) { setDraft(null); setDirty(false); } };
    const save = async () => {
        if (!draft) return;
        setSaving(true);
        try {
            const r = await api.savePortfolioHome(companyId, draft);
            setPage({ ...page, data: r.data, from_template: false });
            setDraft(null);
            setDirty(false);
            enqueueSnackbar('הדף נשמר', { variant: 'success' });
            onUpdate();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setSaving(false); }
    };
    const addFromTemplate = async () => {
        setMoreEl(null);
        try {
            const { template } = await api.portfolioHomeTemplate();
            const have = new Set(draft!.sections.map(s => s.title.trim()));
            const add = template.sections.filter(s => !have.has(s.title.trim()))
                .map(s => ({ ...s, id: newId(), fields: s.fields?.map(f => ({ ...f, id: newId() })) }));
            if (!add.length) { enqueueSnackbar('כל סעיפי התבנית כבר קיימים בדף', { variant: 'info' }); return; }
            change({ ...draft!, sections: [...draft!.sections, ...add] });
            enqueueSnackbar(`נוספו ${add.length} סעיפים`, { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'טעינת התבנית נכשלה'), { variant: 'error' }); }
    };
    const saveTemplate = async (reset: boolean) => {
        setMoreEl(null);
        const q = reset ? 'להחזיר את התבנית המובנית? היא תוצג בכל החברות שהדף שלהן עוד לא מולא.'
            : 'לשמור את מבנה הדף (סעיפים, שדות ותצוגה — בלי הערכים) כתבנית? היא תוצג בכל החברות שהדף שלהן עוד לא מולא.';
        if (!window.confirm(q)) return;
        try {
            await api.savePortfolioHomeTemplate(reset ? null : data!);
            enqueueSnackbar(reset ? 'הוחזרה התבנית המובנית' : 'התבנית נשמרה', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שמירת התבנית נכשלה'), { variant: 'error' }); }
    };

    const c = page.company;
    const sections = (data?.sections || []).filter(s => editing || !w?.hide_empty || sectionHasData(s));
    const showKb = !editing && !!w?.kb && !!page.kb && (page.kb.pinned.length + page.kb.recent.length > 0);
    const showNotes = canNotes && (!data || w?.notes !== false);

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="company-home">
            {/* header */}
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, flexWrap: 'wrap' }}>
                    <Box sx={{ flex: 1, minWidth: 240 }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                            <Typography variant="h5" fontWeight={700}>{c.name}</Typography>
                            {!c.is_active && <Chip size="small" label="לא פעילה" />}
                            {c.parent && <Chip size="small" variant="outlined" label={`חלק מ־${c.parent.name}`} component={RouterLink} to={`/portfolio/${c.parent.id}/home`} clickable />}
                        </Box>
                        {!editing && data?.about && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, whiteSpace: 'pre-wrap', maxWidth: 900 }}>{data.about}</Typography>}
                        {!editing && !!data?.tags.length && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 1 }}>{data.tags.map(t => <Chip key={t} size="small" label={t} color="primary" variant="outlined" />)}</Box>}
                        {c.children.length > 0 && (
                            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center', mt: 1 }}>
                                <Typography variant="caption" color="text.secondary">חברות בנות:</Typography>
                                {c.children.map(ch => <Chip key={ch.id} size="small" icon={<ChildIcon />} label={ch.name} component={RouterLink} to={`/portfolio/${ch.id}/home`} clickable />)}
                            </Box>
                        )}
                    </Box>
                    {canEdit && data && (editing ? (
                        <Box sx={{ display: 'flex', gap: 1 }}>
                            <Button startIcon={<CloseIcon />} onClick={cancel} disabled={saving}>ביטול</Button>
                            <Button variant="contained" color="success" startIcon={saving ? <CircularProgress size={14} color="inherit" /> : <SaveIcon />} onClick={save} disabled={saving} data-testid="home-save">שמירה</Button>
                            <Button variant="outlined" onClick={e => setMoreEl(e.currentTarget)} aria-label="תבנית" sx={{ minWidth: 0, px: 1 }}><MoreIcon /></Button>
                        </Box>
                    ) : <Button variant="contained" startIcon={<EditIcon />} onClick={startEdit} data-testid="home-edit">עריכת הדף</Button>)}
                </Box>
            </Paper>

            {page.from_template && canEdit && !editing && (
                <Alert severity="info" sx={{ mb: 2 }}>הדף של החברה עוד לא מולא — מוצגת תבנית. לחצו «עריכת הדף» כדי למלא פרטים, להוסיף סעיפים ולבחור מה יוצג.</Alert>
            )}

            {/* page settings (edit mode) */}
            {editing && draft && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2, borderColor: 'primary.light' }} data-testid="home-settings">
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1.5 }}>הגדרות הדף</Typography>
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                        <TextField label="תיאור קצר של החברה" multiline minRows={2} value={draft.about} onChange={e => change({ ...draft, about: e.target.value })}
                            helperText="מוצג מתחת לשם — מה החברה, מה חשוב לדעת עליה" />
                        <Autocomplete multiple freeSolo options={[] as string[]} value={draft.tags} onChange={(_, v) => change({ ...draft, tags: v.map(x => x.trim()).filter(Boolean) })}
                            renderTags={(v, getTagProps) => v.map((t, i) => <Chip size="small" label={t} {...getTagProps({ index: i })} key={t} />)}
                            renderInput={p => <TextField {...p} label="תגיות" placeholder="למשל: VIP, הסכם שעות, גן ילדים — Enter להוספה" />} />
                    </Box>
                    <Typography variant="body2" fontWeight={700} sx={{ mt: 2, mb: 0.5 }}>מה מוצג בדף</Typography>
                    <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 3 }}>
                        {WIDGET_LABELS.map(x => (
                            <FormControlLabel key={x.key} control={<Switch size="small" checked={draft.widgets[x.key]} onChange={e => change({ ...draft, widgets: { ...draft.widgets, [x.key]: e.target.checked } })} />}
                                label={<ListItemText primary={x.label} secondary={x.hint || undefined} primaryTypographyProps={{ variant: 'body2' }} secondaryTypographyProps={{ variant: 'caption' }} />} />
                        ))}
                    </Box>
                    <Alert severity="warning" sx={{ mt: 1.5, py: 0 }}>אין לשמור בדף סיסמאות או מפתחות — כל מי שרואה את תיק הלקוח רואה אותם.</Alert>
                </Paper>
            )}

            {!editing && w?.stats !== false && <StatsRow page={page} showAcronis={!data || w?.acronis !== false} onNotes={() => notesRef.current?.scrollIntoView({ behavior: 'smooth' })} />}

            {/* sections */}
            {data && (sections.length > 0 || showKb || editing) && (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(12, 1fr)', gap: 2, mb: 2, alignItems: 'stretch' }}>
                    {sections.map((s, i) => (
                        <Box key={s.id} sx={span(editing && s.width === 'third' ? 'half' : s.width)}>   {/* editors need room for 3 inputs per field */}
                            {editing ? <SectionEditor s={s} first={i === 0} last={i === sections.length - 1} onChange={ns => setSection(s.id, ns)} onMove={d => moveSection(i, d)}
                                onDelete={() => change({ ...draft!, sections: draft!.sections.filter(x => x.id !== s.id) })} />
                                : <SectionView s={s} hideEmpty={!!w?.hide_empty} />}
                        </Box>
                    ))}
                    {showKb && <Box sx={span('third')}><KbCard page={page} /></Box>}
                    {editing && (
                        <Box sx={span('half')}>
                            <Button fullWidth variant="outlined" startIcon={<AddIcon />} onClick={e => setAddEl(e.currentTarget)} data-testid="home-add-section"
                                sx={{ height: '100%', minHeight: 96, borderStyle: 'dashed', borderRadius: 3 }}>הוספת סעיף</Button>
                        </Box>
                    )}
                </Box>
            )}
            {data && !editing && !sections.length && !showKb && (
                <Paper variant="outlined" sx={{ p: 3, borderRadius: 3, mb: 2, textAlign: 'center' }}>
                    <Typography color="text.secondary">אין עדיין פרטים בדף{canEdit ? ' — «עריכת הדף» כדי להוסיף סעיפים' : ''}</Typography>
                </Paper>
            )}

            {showNotes && !editing && (
                <Box ref={notesRef} sx={{ scrollMarginTop: 80 }}>
                    <NotesBoard companyId={companyId} canWrite={checkPermission(user, 'portfolio.notes', 'write')} />
                </Box>
            )}

            <Menu open={!!addEl} anchorEl={addEl} onClose={() => setAddEl(null)} slotProps={{ paper: { sx: { maxHeight: 480 } } }}>
                {SECTION_PRESETS.map((p, i) => [
                    i === 3 && <Divider key={`d${p.key}`} />,
                    <MenuItem key={p.key} onClick={() => { setAddEl(null); change({ ...draft!, sections: [...draft!.sections, { id: newId(), ...p.make() }] }); }}>
                        <ListItemText primary={p.title} secondary={p.hint} />
                    </MenuItem>,
                ])}
            </Menu>
            <Menu open={!!moreEl} anchorEl={moreEl} onClose={() => setMoreEl(null)}>
                <MenuItem onClick={addFromTemplate}><ListItemText primary="הוספת סעיפים חסרים מהתבנית" secondary="סעיפים שאין עדיין בדף" /></MenuItem>
                {canTemplate && <Divider />}
                {canTemplate && <MenuItem onClick={() => saveTemplate(false)}><ListItemText primary="שמירת המבנה כתבנית" secondary="לחברות שהדף שלהן עוד לא מולא" /></MenuItem>}
                {canTemplate && <MenuItem onClick={() => saveTemplate(true)}><ListItemText primary="חזרה לתבנית המובנית" /></MenuItem>}
            </Menu>
        </Box>
    );
};
