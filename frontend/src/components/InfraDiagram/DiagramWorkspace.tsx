import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton,
    List, ListItemButton, ListItemText, TextField, Tooltip, Typography, Alert, Checkbox,
} from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import HistoryIcon from '@mui/icons-material/History';
import LinkIcon from '@mui/icons-material/Link';
import EditIcon from '@mui/icons-material/Edit';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { DrawioEditor, DrawioEditorHandle } from './DrawioEditor';
import type { DiagramConflict, DiagramLibrary, DiagramRecord, DiagramVersionItem } from '../../types/diagram';

type SaveState = 'saved' | 'dirty' | 'saving' | 'error' | 'conflict';

const AUTOSAVE_DELAY = 1500;

const formatDate = (iso?: string | null) => (iso ? new Date(iso).toLocaleString('he-IL', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
}) : '');

interface Props {
    diagramId: string;
    companyId: string;
    onBack: () => void;
}

/**
 * Diagram page: draw.io editor + our toolbar (name, save state, history, link to a KB article).
 * Saving: every editor change is debounced, then the editor exports XML + SVG preview and we PUT it
 * with base_version. A 409 means someone else saved meanwhile — autosave stops and the user chooses.
 */
export const DiagramWorkspace: React.FC<Props> = ({ diagramId, companyId, onBack }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canEdit = checkPermission(user, 'portfolio.diagram', 'write');
    const canLinkArticles = checkPermission(user, 'portfolio.kb', 'write');
    const canReadKb = checkPermission(user, 'portfolio.kb', 'read');

    const [diagram, setDiagram] = useState<DiagramRecord | null>(null);
    const [library, setLibrary] = useState<DiagramLibrary | null>(null);
    const [loadError, setLoadError] = useState(false);
    const [editorKey, setEditorKey] = useState(0);
    const [saveState, setSaveState] = useState<SaveState>('saved');
    const [conflict, setConflict] = useState<DiagramConflict | null>(null);
    const [renameOpen, setRenameOpen] = useState(false);
    const [nameDraft, setNameDraft] = useState('');
    const [historyOpen, setHistoryOpen] = useState(false);
    const [linkOpen, setLinkOpen] = useState(false);
    const [linkedCount, setLinkedCount] = useState<number | null>(null);

    const editorRef = useRef<DrawioEditorHandle>(null);
    const versionRef = useRef(0);
    const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const savingRef = useRef(false);
    const pendingRef = useRef(false);       // a change arrived while saving
    const lastXmlRef = useRef<string | null>(null);  // latest unsaved document
    const blockedRef = useRef(false);        // conflict: no more autosaves
    const seqRef = useRef(0);                // editor changes so far
    const exportSeqRef = useRef(0);          // changes included in the export being saved
    const previewOnlyRef = useRef(false);    // export only to create a missing preview

    const load = useCallback(async () => {
        setLoadError(false);
        try {
            const [d, lib] = await Promise.all([api.getDiagram(diagramId), api.getDiagramLibrary()]);
            versionRef.current = d.version;
            lastXmlRef.current = null;
            blockedRef.current = false;
            setDiagram(d);
            setLibrary(lib);
            setSaveState('saved');
            setConflict(null);
            setEditorKey(k => k + 1);
            if (canReadKb) {
                api.getDiagramArticles(diagramId).then(l => setLinkedCount(l.length)).catch(() => undefined);
            }
        } catch {
            setLoadError(true);
        }
    }, [diagramId, canReadKb]);

    useEffect(() => { load(); }, [load]);

    const exportNow = useCallback(() => {
        exportSeqRef.current = seqRef.current;
        editorRef.current?.requestExport();
    }, []);

    const persist = useCallback(async (exportedXml: string, svg: string | null) => {
        if (blockedRef.current) return;
        // The SVG export returns the document compressed; the autosave copy is plain XML
        const xml = lastXmlRef.current || exportedXml;
        if (previewOnlyRef.current) {
            // Diagram opened without a preview (e.g. converted from the old editor): store one, no new version
            previewOnlyRef.current = false;
            if (svg && seqRef.current === 0) {
                api.updateDiagram(diagramId, { preview_svg: svg }).catch(() => undefined);
                return;
            }
        }
        if (savingRef.current) {
            pendingRef.current = true;
            return;
        }
        const savedSeq = exportSeqRef.current;
        savingRef.current = true;
        setSaveState('saving');
        try {
            const res = await api.updateDiagram(diagramId, {
                xml, base_version: versionRef.current, ...(svg ? { preview_svg: svg } : {}),
            });
            versionRef.current = res.version;
            const clean = seqRef.current === savedSeq;
            if (clean) lastXmlRef.current = null;
            setSaveState(clean ? 'saved' : 'dirty');
            editorRef.current?.setStatus('', false);
        } catch (err: unknown) {
            const resp = (err as { response?: { status?: number; data?: { detail?: DiagramConflict } } }).response;
            if (resp?.status === 409 && resp.data?.detail) {
                blockedRef.current = true;
                setConflict(resp.data.detail);
                setSaveState('conflict');
            } else {
                setSaveState('error');
                enqueueSnackbar('שגיאה בשמירת הדיאגרמה', { variant: 'error' });
            }
        } finally {
            savingRef.current = false;
            if (pendingRef.current && !blockedRef.current) {
                pendingRef.current = false;
                exportNow();
            }
        }
    }, [diagramId, enqueueSnackbar, exportNow]);

    const scheduleSave = useCallback((immediate = false) => {
        if (timerRef.current) clearTimeout(timerRef.current);
        timerRef.current = setTimeout(exportNow, immediate ? 0 : AUTOSAVE_DELAY);
    }, [exportNow]);

    const handleChange = useCallback((xml: string) => {
        lastXmlRef.current = xml;
        seqRef.current += 1;
        if (blockedRef.current) return;
        setSaveState('dirty');
        scheduleSave();
    }, [scheduleSave]);

    // Leaving the page with unsaved edits: save the document without preview, warn on tab close
    useEffect(() => {
        const beforeUnload = (e: BeforeUnloadEvent) => {
            if (lastXmlRef.current && !blockedRef.current) {
                e.preventDefault();
                e.returnValue = '';
            }
        };
        window.addEventListener('beforeunload', beforeUnload);
        return () => {
            window.removeEventListener('beforeunload', beforeUnload);
            if (timerRef.current) clearTimeout(timerRef.current);
            const xml = lastXmlRef.current;
            if (xml && !blockedRef.current) {
                api.updateDiagram(diagramId, { xml, base_version: versionRef.current }).catch(() => undefined);
            }
        };
    }, [diagramId]);

    const handleRename = async () => {
        const name = nameDraft.trim();
        if (!name || !diagram) return;
        try {
            await api.updateDiagram(diagram.id, { name });
            setDiagram({ ...diagram, name });
            setRenameOpen(false);
        } catch {
            enqueueSnackbar('שגיאה בשינוי השם', { variant: 'error' });
        }
    };

    const saveMineAsCopy = async () => {
        if (!diagram || !lastXmlRef.current) return;
        try {
            const copy = await api.createDiagram({ name: `${diagram.name} (העותק שלי)`, company_id: companyId, xml: lastXmlRef.current });
            enqueueSnackbar(`השינויים שלך נשמרו כדיאגרמה חדשה: ${copy.name}`, { variant: 'success' });
            await load();
        } catch {
            enqueueSnackbar('שמירת העותק נכשלה', { variant: 'error' });
        }
    };

    if (loadError) {
        return (
            <Box p={3}>
                <Alert severity="error" action={<Button onClick={load}>נסה שוב</Button>}>שגיאה בטעינת הדיאגרמה</Alert>
            </Box>
        );
    }
    if (!diagram) {
        return <Box display="flex" justifyContent="center" p={6}><CircularProgress /></Box>;
    }

    const stateChip = {
        saved: <Chip size="small" color="success" variant="outlined" icon={<CheckCircleOutlineIcon sx={{ fontSize: 14 }} />} label="נשמר" />,
        dirty: <Chip size="small" color="warning" variant="outlined" label="שינויים לא שמורים" />,
        saving: <Chip size="small" variant="outlined" icon={<CircularProgress size={12} />} label="שומר..." />,
        error: <Chip size="small" color="error" variant="outlined" label="השמירה נכשלה — לחצו לניסיון חוזר" onClick={exportNow} />,
        conflict: <Chip size="small" color="error" label="התנגשות עריכה" onClick={() => setConflict(conflict)} />,
    }[saveState];

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 150px)', minHeight: 480 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.5, py: 0.75, borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
                <Tooltip title="חזרה לרשימת הדיאגרמות">
                    <IconButton size="small" onClick={onBack}><ArrowForwardIcon fontSize="small" /></IconButton>
                </Tooltip>
                <Typography variant="subtitle1" fontWeight={700} noWrap sx={{ maxWidth: 360 }}>{diagram.name}</Typography>
                {canEdit && (
                    <Tooltip title="שינוי שם">
                        <IconButton size="small" onClick={() => { setNameDraft(diagram.name); setRenameOpen(true); }}>
                            <EditIcon fontSize="inherit" />
                        </IconButton>
                    </Tooltip>
                )}
                {canEdit ? stateChip : <Chip size="small" label="צפייה בלבד" />}
                <Box sx={{ flex: 1 }} />
                {canLinkArticles && (
                    <Tooltip title="הדיאגרמה תופיע בתחתית המאמרים המקושרים">
                        <Button size="small" startIcon={<LinkIcon />} onClick={() => setLinkOpen(true)}>
                            מאמרים מקושרים{linkedCount ? ` (${linkedCount})` : ''}
                        </Button>
                    </Tooltip>
                )}
                <Button size="small" startIcon={<HistoryIcon />} onClick={() => setHistoryOpen(true)}>היסטוריה</Button>
            </Box>

            <DrawioEditor
                key={editorKey}
                ref={editorRef}
                xml={diagram.xml}
                title={diagram.name}
                library={library}
                readOnly={!canEdit}
                onChange={handleChange}
                onSaveRequest={(xml) => { lastXmlRef.current = xml; seqRef.current += 1; scheduleSave(true); }}
                onExport={persist}
                onStatus={(st) => {
                    if (st === 'ready' && canEdit && !diagram.has_preview) {
                        previewOnlyRef.current = true;
                        editorRef.current?.requestExport();
                    }
                }}
            />

            {/* Rename */}
            <Dialog open={renameOpen} onClose={() => setRenameOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>שינוי שם הדיאגרמה</DialogTitle>
                <DialogContent>
                    <TextField autoFocus fullWidth sx={{ mt: 1 }} value={nameDraft} onChange={e => setNameDraft(e.target.value)}
                        onKeyDown={e => { if (e.key === 'Enter') handleRename(); }} inputProps={{ maxLength: 255 }} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setRenameOpen(false)}>ביטול</Button>
                    <Button variant="contained" onClick={handleRename} disabled={!nameDraft.trim()}>שמור</Button>
                </DialogActions>
            </Dialog>

            {/* Edit conflict */}
            <Dialog open={!!conflict} maxWidth="sm" fullWidth>
                <DialogTitle>הדיאגרמה נשמרה בינתיים על ידי משתמש אחר</DialogTitle>
                <DialogContent>
                    <Typography>
                        {conflict?.updated_by ? `${conflict.updated_by} שמר/ה ` : 'משתמש אחר שמר '}
                        גרסה חדשה {conflict?.updated_at ? `ב-${formatDate(conflict.updated_at)}` : ''}.
                        השינויים שלך לא נשמרו כדי לא לדרוס את העבודה שלו.
                    </Typography>
                </DialogContent>
                <DialogActions>
                    <Button onClick={saveMineAsCopy} disabled={!lastXmlRef.current}>שמור את השינויים שלי כעותק</Button>
                    <Button variant="contained" onClick={load}>טען את הגרסה העדכנית</Button>
                </DialogActions>
            </Dialog>

            {historyOpen && <DiagramHistoryDialog
                open
                diagramId={diagram.id}
                canRestore={canEdit}
                library={library}
                onClose={() => setHistoryOpen(false)}
                onRestored={() => { setHistoryOpen(false); load(); }}
            />}

            {linkOpen && <ArticleLinksDialog diagramId={diagram.id} companyId={companyId} onClose={() => setLinkOpen(false)}
                onChanged={setLinkedCount} />}
        </Box>
    );
};

// ---------------------------------------------------------------------------

interface HistoryProps {
    open: boolean;
    diagramId: string;
    canRestore: boolean;
    library: DiagramLibrary | null;
    onClose: () => void;
    onRestored: () => void;
}

const REASONS: Record<string, string> = { edit: 'לפני עריכה', restore: 'לפני שחזור', migration: 'העברה' };

const DiagramHistoryDialog: React.FC<HistoryProps> = ({ open, diagramId, canRestore, library, onClose, onRestored }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [versions, setVersions] = useState<DiagramVersionItem[] | null>(null);
    const [selected, setSelected] = useState<DiagramVersionItem | null>(null);
    const [selectedXml, setSelectedXml] = useState<string | null>(null);

    // Mounted only while open, so the state starts fresh each time
    useEffect(() => {
        api.getDiagramVersions(diagramId).then(setVersions).catch(() => setVersions([]));
    }, [diagramId]);

    const pick = async (v: DiagramVersionItem) => {
        setSelected(v);
        setSelectedXml(null);
        try {
            setSelectedXml((await api.getDiagramVersion(diagramId, v.id)).xml);
        } catch {
            enqueueSnackbar('שגיאה בטעינת הגרסה', { variant: 'error' });
        }
    };

    const restore = async () => {
        if (!selected) return;
        try {
            await api.restoreDiagramVersion(diagramId, selected.id);
            enqueueSnackbar('הגרסה שוחזרה (הגרסה הנוכחית נשמרה בהיסטוריה)', { variant: 'success' });
            onRestored();
        } catch {
            enqueueSnackbar('השחזור נכשל', { variant: 'error' });
        }
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth>
            <DialogTitle>היסטוריית גרסאות</DialogTitle>
            <DialogContent dividers sx={{ display: 'flex', gap: 2, height: '70vh', p: 0 }}>
                <Box sx={{ width: 280, borderLeft: 1, borderColor: 'divider', overflow: 'auto' }}>
                    {versions === null ? (
                        <Box p={3} textAlign="center"><CircularProgress size={24} /></Box>
                    ) : versions.length === 0 ? (
                        <Typography p={2} color="text.secondary">אין עדיין גרסאות קודמות. גרסה נשמרת לפני כל סבב עריכה.</Typography>
                    ) : (
                        <List dense>
                            {versions.map(v => (
                                <ListItemButton key={v.id} selected={selected?.id === v.id} onClick={() => pick(v)}>
                                    <ListItemText
                                        primary={`גרסה ${v.version} · ${formatDate(v.created_at)}`}
                                        secondary={`${v.created_by_name || ''} · ${REASONS[v.reason] || v.reason}`}
                                    />
                                </ListItemButton>
                            ))}
                        </List>
                    )}
                </Box>
                <Box sx={{ flex: 1, display: 'flex', minWidth: 0 }}>
                    {selected && selectedXml ? (
                        <DrawioEditor key={selected.id} xml={selectedXml} title={selected.name} library={library} readOnly />
                    ) : (
                        <Typography m="auto" color="text.secondary">{selected ? 'טוען...' : 'בחרו גרסה לצפייה'}</Typography>
                    )}
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>סגור</Button>
                {canRestore && <Button variant="contained" onClick={restore} disabled={!selectedXml}>שחזר גרסה זו</Button>}
            </DialogActions>
        </Dialog>
    );
};

// ---------------------------------------------------------------------------

interface ArticleLite { id: string; title: string }

/**
 * Link this diagram to company KB articles: linked diagrams are listed under the article
 * (next to its attachments). Needs portfolio.kb write (checked by the API as well).
 */
const ArticleLinksDialog: React.FC<{ diagramId: string; companyId: string; onClose: () => void; onChanged: (n: number) => void }> = ({
    diagramId, companyId, onClose, onChanged,
}) => {
    const { enqueueSnackbar } = useSnackbar();
    const [articles, setArticles] = useState<ArticleLite[] | null>(null);
    const [linked, setLinked] = useState<Set<string>>(new Set());
    const [busy, setBusy] = useState<string | null>(null);
    const [query, setQuery] = useState('');

    // Mounted only while open
    useEffect(() => {
        Promise.all([api.getArticles(companyId), api.getDiagramArticles(diagramId)])
            .then(([all, links]: [ArticleLite[], ArticleLite[]]) => {
                setArticles(all.map(a => ({ id: a.id, title: a.title })));
                setLinked(new Set(links.map(l => l.id)));
            })
            .catch(() => setArticles([]));
    }, [companyId, diagramId]);

    const toggle = async (a: ArticleLite) => {
        setBusy(a.id);
        try {
            const next = new Set(linked);
            if (linked.has(a.id)) {
                await api.unlinkDiagramArticle(diagramId, a.id);
                next.delete(a.id);
            } else {
                await api.linkDiagramArticle(diagramId, a.id);
                next.add(a.id);
            }
            setLinked(next);
            onChanged(next.size);
        } catch {
            enqueueSnackbar('העדכון נכשל', { variant: 'error' });
        } finally {
            setBusy(null);
        }
    };

    const shown = (articles || [])
        .filter(a => a.title.toLowerCase().includes(query.toLowerCase()))
        .sort((x, y) => Number(linked.has(y.id)) - Number(linked.has(x.id)) || x.title.localeCompare(y.title, 'he'));

    return (
        <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>קישור הדיאגרמה למאמרים</DialogTitle>
            <DialogContent>
                <Typography variant="body2" color="text.secondary" mb={1}>
                    הדיאגרמה תופיע בתחתית המאמרים המסומנים, ליד הקבצים המצורפים.
                </Typography>
                <TextField autoFocus fullWidth size="small" placeholder="חיפוש מאמר..." value={query}
                    onChange={e => setQuery(e.target.value)} sx={{ mb: 1 }} />
                {articles === null ? <CircularProgress size={24} /> : (
                    <List dense sx={{ maxHeight: 380, overflow: 'auto' }}>
                        {shown.map(a => (
                            <ListItemButton key={a.id} onClick={() => toggle(a)} disabled={busy === a.id}>
                                <Checkbox edge="start" checked={linked.has(a.id)} tabIndex={-1} disableRipple size="small" />
                                <ListItemText primary={a.title} />
                            </ListItemButton>
                        ))}
                        {shown.length === 0 && <Typography color="text.secondary" p={1}>לא נמצאו מאמרים</Typography>}
                    </List>
                )}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגור</Button></DialogActions>
        </Dialog>
    );
};

export default DiagramWorkspace;
