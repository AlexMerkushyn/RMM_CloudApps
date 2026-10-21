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
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Divider, ListItemText, Menu, MenuItem, Paper, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, AutoAwesome as AutoIcon, Policy as ProcedureIcon, Close as CloseIcon, Dashboard as TemplateIcon, Edit as EditIcon, MoreVert as MoreIcon, Save as SaveIcon, SubdirectoryArrowLeft as ChildIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { NotesBoard } from '../components/NotesBoard';
import { KbCard, StatsRow } from '../components/PortfolioHome/HomeSummary';
import { AddSectionMenu, SectionEditor, SectionView, SortableItem, SortableList, WidgetSwitches } from '../components/PortfolioHome/SectionCard';
import { ApplyTemplateDialog, SaveTemplateDialog } from '../components/PortfolioHome/TemplateDialogs';
import { SPAN, newId, sectionHasData } from '../components/PortfolioHome/homeUtil';
import { PROCEDURE_COLOR } from '../components/KnowledgeBase/procedures';
import type { HomeData, HomePage, HomeSection } from '../types/portfolioHome';
import { apiErrorText } from '../utils/passwords';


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
    const [applyOpen, setApplyOpen] = useState(false);
    const [saveTpl, setSaveTpl] = useState(false);
    const [filling, setFilling] = useState(false);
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
    const autofill = async () => {
        setFilling(true);
        try {
            const r = await api.portfolioHomeAutofill(companyId);
            if (r.data) setPage({ ...page, data: r.data, from_template: false });
            const kept = r.kept ? ` · ${r.kept} ערכים שהוזנו ידנית נשארו` : '';
            enqueueSnackbar(r.filled + r.updated ? `מולאו ${r.filled} שדות, עודכנו ${r.updated}${kept}` : `אין פרטים חדשים${kept}`, { variant: 'success' });
            onUpdate();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'המילוי האוטומטי נכשל'), { variant: 'error' }); } finally { setFilling(false); }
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
                        {!!page.kb?.procedures?.length && (
                            <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center', mt: 1 }} data-testid="home-procedures">
                                <Typography variant="caption" fontWeight={700} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
                                    <ProcedureIcon sx={{ fontSize: 16, color: PROCEDURE_COLOR }} />נהלי החברה:
                                </Typography>
                                {page.kb.procedures.map(p => <Chip key={p.id} size="small" label={p.title} component={RouterLink} to={`/portfolio/${c.id}/kb?open=${p.id}`} clickable
                                    sx={{ bgcolor: 'rgba(249,168,37,.15)', border: 1, borderColor: 'rgba(249,168,37,.55)', fontWeight: 600 }} />)}
                            </Box>
                        )}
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
                    ) : (
                        <Box sx={{ display: 'flex', gap: 1 }}>
                            {!!page.autofill?.length && (
                                <Tooltip title={`ממלא את הדף מ-${page.autofill.map(x => (x === 'm365' ? 'Microsoft 365' : 'Active Directory')).join(' ו-')}: דומיינים, כתובת, רשת, שרתים, רישיונות… ערכים שהוזנו ידנית לא משתנים. מתבצע גם אוטומטית בכל סנכרון.`}>
                                    <span><Button variant="outlined" startIcon={filling ? <CircularProgress size={14} /> : <AutoIcon />} onClick={autofill} disabled={filling} data-testid="home-autofill">מילוי אוטומטי</Button></span>
                                </Tooltip>
                            )}
                            <Button variant="outlined" startIcon={<TemplateIcon />} onClick={() => setApplyOpen(true)} data-testid="home-apply-template">החלת תבנית</Button>
                            <Button variant="contained" startIcon={<EditIcon />} onClick={startEdit} data-testid="home-edit">עריכת הדף</Button>
                        </Box>
                    ))}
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
                    <WidgetSwitches widgets={draft.widgets} onChange={wd => change({ ...draft, widgets: wd })} />
                    <Alert severity="warning" sx={{ mt: 1.5, py: 0 }}>אין לשמור בדף סיסמאות או מפתחות — כל מי שרואה את תיק הלקוח רואה אותם.</Alert>
                </Paper>
            )}

            {!editing && w?.stats !== false && <StatsRow page={page} showAcronis={!data || w?.acronis !== false} showM365={!!w?.m365} onNotes={() => notesRef.current?.scrollIntoView({ behavior: 'smooth' })} />}

            {/* sections */}
            {data && (sections.length > 0 || showKb || editing) && (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(12, 1fr)', gap: 2, mb: 2, alignItems: 'stretch' }}>
                    {editing ? (
                        // drag a section by its handle (owner 2026-10-21; the arrows stay); editors need room for 3 inputs per field
                        <SortableList grid items={sections.map(s => s.id)}
                            onReorder={ids => change({ ...draft!, sections: ids.map(id => draft!.sections.find(x => x.id === id)!).filter(Boolean) })}>
                            {sections.map((s, i) => (
                                <SortableItem key={s.id} id={s.id} sx={span(s.width === 'third' || s.width === 'quarter' ? 'half' : s.width)} render={h => (
                                    <SectionEditor s={s} handle={h} first={i === 0} last={i === sections.length - 1} onChange={ns => setSection(s.id, ns)} onMove={d => moveSection(i, d)}
                                        onDelete={() => change({ ...draft!, sections: draft!.sections.filter(x => x.id !== s.id) })} />)} />
                            ))}
                        </SortableList>
                    ) : sections.map(s => (
                        <Box key={s.id} sx={span(s.width)}>
                            <SectionView s={s} hideEmpty={!!w?.hide_empty} auto={data.auto}
                                domains={page.domains ? { list: page.domains, companyId: page.company.id, page: page.domains_page } : undefined} />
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

            <AddSectionMenu anchor={addEl} onClose={() => setAddEl(null)} onAdd={sec => change({ ...draft!, sections: [...draft!.sections, sec] })} />
            <Menu open={!!moreEl} anchorEl={moreEl} onClose={() => setMoreEl(null)}>
                <MenuItem onClick={addFromTemplate}><ListItemText primary="הוספת סעיפים חסרים מתבנית ברירת המחדל" secondary="סעיפים שאין עדיין בדף" /></MenuItem>
                {canTemplate && <Divider />}
                {canTemplate && <MenuItem onClick={() => { setMoreEl(null); setSaveTpl(true); }}><ListItemText primary="שמירת המבנה כתבנית…" secondary="תבנית חדשה או במקום תבנית קיימת" /></MenuItem>}
            </Menu>
            <ApplyTemplateDialog open={applyOpen} companyId={companyId} companyName={page.company.name} descendants={page.company.descendants}
                onClose={() => setApplyOpen(false)} onApplied={() => { load(); onUpdate(); }} />
            <SaveTemplateDialog open={saveTpl} data={draft} onClose={() => setSaveTpl(false)} />
        </Box>
    );
};
