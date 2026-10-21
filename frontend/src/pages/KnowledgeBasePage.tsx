import type { DroppedFile } from '../components/KnowledgeBase/kbImport';
import React, { useEffect, useState, useMemo, useRef, lazy, Suspense } from 'react';
import { useLocation } from 'react-router-dom';
import {
    Box, Typography, Button, Paper, List, ListItemButton, ListItemText,
    Divider, TextField, Chip, IconButton, useTheme, useMediaQuery,
    Menu, MenuItem, Tooltip, Dialog, DialogTitle, Checkbox, ListItem,
    CircularProgress, Fade, Collapse, ListItemIcon, Drawer, InputAdornment,
    DialogActions, DialogContent, Select, Autocomplete,
    Card, CardContent, CardActionArea
} from '@mui/material';
import { ArticlePreviewPopover } from '../components/ArticlePreviewPopover';
import {
    Add as AddIcon,
    ArrowBack as ArrowBackIcon,
    Delete as DeleteIcon,
    Edit as EditIcon,
    Save as SaveIcon,
    Download as DownloadIcon,
    MoreVert as MoreVertIcon,
    FolderZip as FolderZipIcon,
    History as HistoryIcon,
    Description as DescriptionIcon,
    PictureAsPdf as PictureAsPdfIcon,
    Search as SearchIcon,
    Close as CloseIcon,
    Menu as MenuIcon,
    Toc as TocIcon,
    PushPin as PushPinIcon,
} from '@mui/icons-material';
import { motion } from 'framer-motion';
import { api, KnowledgeArticle, KnowledgeFolder, KBItemOrderUpdate, Company, ArticleVersion, ArticleVersionList } from '../api/client';
import { KbSidebar, type KbReveal } from '../components/KnowledgeBase/KbSidebar';
import { KbImportDialog } from '../components/KnowledgeBase/KbImportDialog';
import { ProceduresBlock } from '../components/KnowledgeBase/ProceduresBlock';
import { MAX_PROCEDURES, PROCEDURE_COLOR } from '../components/KnowledgeBase/procedures';
import { TextField as MuiTextField } from '@mui/material';
import { Policy as ProcedureIcon } from '@mui/icons-material';
import { folderPath } from '../components/KnowledgeBase/kbTree';
import ReactDiffViewer from 'react-diff-viewer';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { SmartArticleRenderer } from '../components/SmartArticleRenderer';
import { ArticleTableOfContents } from '../components/ArticleTableOfContents';
import { ArticleAttachments } from '../components/ArticleAttachments';
import { ArticleDiagrams, DiagramPicker } from '../components/ArticleDiagrams';
import { ArticleDraftExtras } from '../components/ArticleDraftExtras';
import { useSettings } from '../contexts/SettingsContext';
import { diagramHref, DIAGRAM_HREF_RE, type DiagramListItem } from '../types/diagram';
import { RichTextEditor, type RichTextEditorHandle } from '../components/RichTextEditor/RichTextEditor';
import { normalizeNbsp } from '../utils/articleHtml';
import { apiErrorText as apiError } from '../utils/passwords';


interface KnowledgeBasePageProps {
    company?: Company;
}

const MotionBox = motion(Box);

export const KnowledgeBasePage = ({ company }: KnowledgeBasePageProps) => {
    const { enqueueSnackbar } = useSnackbar();
    const location = useLocation();
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    // Links to company diagrams inside the article text (toolbar button "קישור לדיאגרמה")
    const canLinkDiagrams = isModuleEnabled('diagram') && checkPermission(user, 'portfolio.diagram', 'read');
    // files / diagrams chosen while a new article is written — uploaded / linked right after it is created
    const [draftFiles, setDraftFiles] = useState<File[]>([]);
    const [draftDiagrams, setDraftDiagrams] = useState<DiagramListItem[]>([]);
    const [diagramLinkOpen, setDiagramLinkOpen] = useState(false);
    const [diagramLinkTarget, setDiagramLinkTarget] = useState<DiagramListItem | null>(null);
    const [diagramLinkText, setDiagramLinkText] = useState('');
    const openDiagramLinkDialog = () => {
        setDiagramLinkTarget(null);
        setDiagramLinkText(editorRef.current?.getSelectedText() || '');
        setDiagramLinkOpen(true);
    };
    const insertDiagramLink = () => {
        if (!diagramLinkTarget || !company) return;
        editorRef.current?.insertLinkText(diagramHref(company.id, diagramLinkTarget.id), diagramLinkText.trim() || diagramLinkTarget.name);
        setDiagramLinkOpen(false);
    };
    const canEdit = checkPermission(user, 'portfolio.kb', 'write');
    // «נהלי החברה» (2026-10-09): a procedure is changed only with portfolio.procedures (backend guard_procedure)
    const canProcedures = checkPermission(user, 'portfolio.procedures', 'write');
    const canChange = (a?: KnowledgeArticle | null) => canEdit && (!a?.is_procedure || canProcedures);
    const [editAsProcedure, setEditAsProcedure] = useState(false);
    const [markOpen, setMarkOpen] = useState(false);
    const [markPick, setMarkPick] = useState<KnowledgeArticle | null>(null);

    const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
    const [folders, setFolders] = useState<KnowledgeFolder[]>([]);
    const [selectedArticle, setSelectedArticle] = useState<KnowledgeArticle | null>(null);
    const [isEditing, setIsEditing] = useState(false);
    const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
    const [treeLoading, setTreeLoading] = useState(true);
    const [reveal, setReveal] = useState<KbReveal | null>(null);
    const revealItem = (id: string, type: 'folder' | 'article') => setReveal(r => ({ id, type, n: (r?.n ?? 0) + 1 }));
    // Desktop sidebar: width (drag the edge) and hidden state, remembered in the browser
    const [sidebarWidth, setSidebarWidth] = useState(() => {
        try { return Math.min(520, Math.max(240, Number(localStorage.getItem('kb.sidebar.width')) || 320)); } catch { return 320; }
    });
    const [sidebarHidden, setSidebarHidden] = useState(() => {
        try { return localStorage.getItem('kb.sidebar.hidden') === '1'; } catch { return false; }
    });
    useEffect(() => {
        try {
            localStorage.setItem('kb.sidebar.width', String(sidebarWidth));
            localStorage.setItem('kb.sidebar.hidden', sidebarHidden ? '1' : '0');
        } catch { /* private mode */ }
    }, [sidebarWidth, sidebarHidden]);
    const startResize = (e: React.PointerEvent) => {
        e.preventDefault();
        const startX = e.clientX;
        const startW = sidebarWidth;
        // RTL: the sidebar is on the right, dragging its edge to the left makes it wider
        const move = (ev: PointerEvent) => setSidebarWidth(Math.min(520, Math.max(240, startW + (startX - ev.clientX))));
        const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); document.body.style.cursor = ''; };
        document.body.style.cursor = 'col-resize';
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
    };

    // Folder Management State
    const [folderDialogOpen, setFolderDialogOpen] = useState(false);
    const [editingFolder, setEditingFolder] = useState<KnowledgeFolder | null>(null);
    const [folderName, setFolderName] = useState('');
    const [folderParentId, setFolderParentId] = useState<string | null>(null);

    // Editor State
    const [editTitle, setEditTitle] = useState('');
    const [editContent, setEditContent] = useState('');
    const [editTags, setEditTags] = useState<string[]>([]);
    const [editFolderId, setEditFolderId] = useState<string | null>(null);
    const [editRelatedArticleIds, setEditRelatedArticleIds] = useState<string[]>([]);
    const [newTag, setNewTag] = useState('');
    const [changeSummary, setChangeSummary] = useState('');

    // Wiki/Link State
    const [articleSearchDialogOpen, setArticleSearchDialogOpen] = useState(false);
    const [linkSearchTerm, setLinkSearchTerm] = useState('');
    const [linkSearchResults, setLinkSearchResults] = useState<KnowledgeArticle[]>([]);
    const [selectedArticleForLink, setSelectedArticleForLink] = useState<KnowledgeArticle | null>(null);
    const [previewAnchorEl, setPreviewAnchorEl] = useState<HTMLElement | null>(null);
    const [previewArticleId, setPreviewArticleId] = useState<string | null>(null);
    const hoverTimeoutRef = useRef<NodeJS.Timeout | null>(null);

    // Versioning State
    const [versions, setVersions] = useState<ArticleVersionList[]>([]);
    const [versionDialogOpen, setVersionDialogOpen] = useState(false);
    const [selectedVersion, setSelectedVersion] = useState<ArticleVersion | null>(null);
    const [compareVersion, setCompareVersion] = useState<ArticleVersion | null>(null);
    const [isRestoring, setIsRestoring] = useState(false);

    const [importAnchorEl, setImportAnchorEl] = useState<null | HTMLElement>(null);
    const [exportAnchorEl, setExportAnchorEl] = useState<null | HTMLElement>(null);

    // Batch Export State
    const [batchExportDialogOpen, setBatchExportDialogOpen] = useState(false);
    const [selectedForBatch, setSelectedForBatch] = useState<string[]>([]);
    const [batchFilter, setBatchFilter] = useState('');
    const openBatchExport = (ids?: string[]) => {
        setSelectedForBatch(ids ?? (selectedArticle ? [selectedArticle.id] : []));
        setBatchFilter('');
        setBatchExportDialogOpen(true);
    };

    // Mobile/Tablet Extra State
    const [mobileActionsAnchorEl, setMobileActionsAnchorEl] = useState<null | HTMLElement>(null);
    const [tocDrawerOpen, setTocDrawerOpen] = useState(false);

    const theme = useTheme();
    const isMobile = useMediaQuery(theme.breakpoints.down('md'));
    const isTablet = useMediaQuery(theme.breakpoints.down('lg'));

    const editorRef = useRef<RichTextEditorHandle>(null);
    const articleViewRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (company) {
            setTreeLoading(true);
            setArticles([]);
            setFolders([]);
            loadArticles();
        }
    }, [company]);

    const loadArticles = async () => {
        if (!company) return;
        try {
            const data = await api.getKbTree(company.id);
            setArticles(data.articles);
            setFolders(data.folders);
            // keep the open article in sync (pin / move change it from the sidebar)
            setSelectedArticle(prev => (prev ? data.articles.find(a => a.id === prev.id) ?? prev : prev));

            // Check for auto-open param
            const params = new URLSearchParams(location.search);
            const openId = params.get('open');
            if (openId) {
                const target = data.articles.find(a => a.id === openId);
                if (target) setSelectedArticle(target);
            }
        } catch (e) {
            console.error(e);
            enqueueSnackbar("שגיאה בטעינת מאגר הידע", { variant: 'error' });
        } finally {
            setTreeLoading(false);
        }
    };

    // Handle URL query params for deep linking
    useEffect(() => {
        const params = new URLSearchParams(location.search);
        const openId = params.get('open');

        if (openId && articles.length > 0) {
            const target = articles.find(a => a.id === openId);
            if (target) {
                setSelectedArticle(target);
                setIsEditing(false);
            }
        }
    }, [location.search, articles.length > 0]); // articles.length > 0 ensures we only trigger when list is loaded

    // Link Interceptor & Hover Preview Logic
    useEffect(() => {
        const container = articleViewRef.current;
        if (!container || isEditing) return;

        const handleMouseOver = (e: MouseEvent) => {
            const target = (e.target as HTMLElement).closest('a');
            if (!target) return;
            
            const href = target.getAttribute('href');
            if (href && href.startsWith('/portfolio/kb/article/')) {
                const id = href.split('/').pop();
                if (id) {
                    if (hoverTimeoutRef.current) clearTimeout(hoverTimeoutRef.current);
                    hoverTimeoutRef.current = setTimeout(() => {
                        setPreviewAnchorEl(target as HTMLElement);
                        setPreviewArticleId(id);
                    }, 500);
                }
            }
        };

        const handleMouseOut = () => {
            if (hoverTimeoutRef.current) clearTimeout(hoverTimeoutRef.current);
            // We only close if moving away from both link AND popover
            setPreviewAnchorEl(null);
            setPreviewArticleId(null);
        };

        const handleClick = (e: MouseEvent) => {
            const target = (e.target as HTMLElement).closest('a');
            if (target) {
                const href = target.getAttribute('href');
                if (href && DIAGRAM_HREF_RE.test(href)) {
                    // Diagram links open in a new tab, so the article stays open
                    e.preventDefault();
                    window.open(href, '_blank', 'noopener');
                    return;
                }
                if (href && href.startsWith('/portfolio/kb/article/')) {
                    e.preventDefault();
                    const id = href.split('/').pop();
                    if (id) {
                        const article = articles.find(a => a.id === id);
                        if (article) handleSelectArticle(article);
                    }
                }
            }
        };

        container.addEventListener('mouseover', handleMouseOver);
        container.addEventListener('mouseout', handleMouseOut);
        container.addEventListener('click', handleClick);

        return () => {
            container.removeEventListener('mouseover', handleMouseOver);
            container.removeEventListener('mouseout', handleMouseOut);
            container.removeEventListener('click', handleClick);
        };
    }, [articles, selectedArticle, isEditing]);

    const handleCreateFolder = (parentId: string | null = null) => {
        setEditingFolder(null);
        setFolderName('');
        setFolderParentId(parentId);
        setFolderDialogOpen(true);
    };

    const handleEditFolder = (folder: KnowledgeFolder) => {
        setEditingFolder(folder);
        setFolderName(folder.name);
        setFolderParentId(folder.parent_id || null);
        setFolderDialogOpen(true);
    };

    const handleSaveFolder = async () => {
        if (!company) return;
        try {
            if (editingFolder) {
                const updated = await api.updateFolder(company.id, editingFolder.id, { name: folderName });
                setFolders(prev => prev.map(f => f.id === updated.id ? updated : f));
            } else {
                const created = await api.createFolder(company.id, { 
                    name: folderName, 
                    parent_id: folderParentId || undefined,
                    company_id: company.id
                });
                setFolders(prev => [...prev, created]);
                revealItem(created.id, 'folder');
            }
            setFolderDialogOpen(false);
        } catch (error) {
            enqueueSnackbar(apiError(error, 'שגיאה בשמירת תיקייה'), { variant: 'error' });
        }
    };

    const handleDeleteFolder = async (folder: KnowledgeFolder) => {
        if (!company) return;
        const subFolders = folders.filter(f => f.parent_id === folder.id).length;
        const inside = articles.filter(a => a.folder_id === folder.id).length;
        const parentName = folder.parent_id ? folders.find(f => f.id === folder.parent_id)?.name : null;
        const where = parentName ? `לתיקייה «${parentName}»` : 'לרמה העליונה';
        const content = subFolders || inside
            ? `\n${inside} מאמרים ו-${subFolders} תיקיות משנה שבתוכה יועברו ${where}. המאמרים לא יימחקו.`
            : '\nהתיקייה ריקה.';
        if (!window.confirm(`למחוק את התיקייה «${folder.name}»?${content}`)) return;
        try {
            await api.deleteFolder(company.id, folder.id);
            setFolderDialogOpen(false);
            enqueueSnackbar('התיקייה נמחקה', { variant: 'success' });
            loadArticles();
        } catch (error) {
            enqueueSnackbar(apiError(error, 'שגיאה במחיקת תיקייה'), { variant: 'error' });
        }
    };

    const handleSetFolderColor = async (folder: KnowledgeFolder, color: string | null) => {
        if (!company) return;
        setFolders(prev => prev.map(f => f.id === folder.id ? { ...f, color } : f));
        try {
            await api.updateFolder(company.id, folder.id, { color });
        } catch (error) {
            enqueueSnackbar(apiError(error, 'שגיאה בשמירת הצבע'), { variant: 'error' });
            loadArticles();
        }
    };

    /** Order / parent / pin changes from the sidebar: applied at once, saved without creating article versions. */
    const handleReorder = async (updates: KBItemOrderUpdate[], message?: string) => {
        if (!company || !updates.length) return;
        const byId = new Map(updates.map(u => [u.id, u]));
        setFolders(prev => prev.map(f => {
            const u = byId.get(f.id);
            return u && u.item_type === 'folder' ? { ...f, order: u.order, parent_id: u.parent_id, is_pinned: !!u.is_pinned } : f;
        }));
        setArticles(prev => prev.map(a => {
            const u = byId.get(a.id);
            return u && u.item_type === 'article' ? { ...a, order: u.order, folder_id: u.parent_id, is_pinned: !!u.is_pinned } : a;
        }));
        try {
            await api.reorderKbItems(company.id, updates);
            if (message) enqueueSnackbar(message, { variant: 'success' });
        } catch (error) {
            enqueueSnackbar(apiError(error, 'שגיאה בשמירת הסדר'), { variant: 'error' });
        } finally {
            loadArticles();
        }
    };

    const handleSelectArticle = (article: KnowledgeArticle) => {
        setSelectedArticle(article);
        setIsEditing(false);
    };

    const handleCreateNew = (folderId: string | null = null, asProcedure = false) => {
        setEditAsProcedure(asProcedure);
        setSelectedArticle(null);
        setDraftFiles([]);
        setDraftDiagrams([]);
        setEditTitle('');
        setEditContent('');
        setEditTags([]);
        setEditFolderId(folderId);
        setEditRelatedArticleIds([]);
        setIsEditing(true);
        if (isMobile) setMobileSidebarOpen(false);
    };

    const handleEditCurrent = () => {
        if (selectedArticle) {
            setEditTitle(selectedArticle.title);
            setEditContent(selectedArticle.content || '');
            setEditTags(selectedArticle.tags || []);
            setEditFolderId(selectedArticle.folder_id || null);
            setEditRelatedArticleIds(selectedArticle.related_articles?.map(a => a.id) || []);
            setIsEditing(true);
        }
    };

    const handleSave = async () => {
        if (!company) return;
        if (!editTitle) {
            enqueueSnackbar("נא להזין כותרת", { variant: 'warning' });
            return;
        }

        try {
            if (selectedArticle && selectedArticle.id) {
                const updated = await api.updateArticle(company.id, selectedArticle.id, {
                    title: editTitle,
                    content: normalizeNbsp(editContent),
                    tags: editTags,
                    folder_id: editFolderId || undefined,
                    change_summary: changeSummary || "עריכת תוכן",
                    related_article_ids: editRelatedArticleIds
                });
                setArticles(prev => prev.map(a => a.id === updated.id ? updated : a));
                setSelectedArticle(updated);
                enqueueSnackbar("מאמר עודכן", { variant: 'success' });
            } else {
                const created = await api.createArticle(company.id, {
                    title: editTitle,
                    content: normalizeNbsp(editContent),
                    tags: editTags,
                    folder_id: editFolderId || undefined,
                    related_article_ids: editRelatedArticleIds,
                    order: articles.length,
                    is_procedure: editAsProcedure || undefined,
                });
                setArticles(prev => [...prev, created]);
                setSelectedArticle(created);
                enqueueSnackbar("מאמר נוצר", { variant: 'success' });
                // what was chosen before the article existed
                const failed: string[] = [];
                for (const f of draftFiles) {
                    try { await api.uploadAttachment(created.id, f); } catch (e) { failed.push(`${f.name}: ${apiError(e, 'ההעלאה נכשלה')}`); }
                }
                for (const d of draftDiagrams) {
                    try { await api.linkDiagramArticle(d.id, created.id); } catch { failed.push(`${d.name}: הקישור נכשל`); }
                }
                if (draftFiles.length || draftDiagrams.length) {
                    if (failed.length) enqueueSnackbar(`לא הכול צורף: ${failed.join(' · ')}`, { variant: 'warning', autoHideDuration: 10000 });
                    else enqueueSnackbar(`צורפו ${draftFiles.length} קבצים ו-${draftDiagrams.length} דיאגרמות`, { variant: 'success' });
                    if (draftFiles.length) setArticles(prev => prev.map(a => a.id === created.id ? { ...a, attachments_count: draftFiles.length - failed.filter(x => draftFiles.some(f => x.startsWith(f.name))).length } : a));
                }
                setDraftFiles([]);
                setDraftDiagrams([]);
            }
            setIsEditing(false);
            setChangeSummary('');
        } catch (e) {
            console.error("jn: error saving", e);
            enqueueSnackbar(apiError(e, "שגיאה בשמירה"), { variant: 'error' });
        }
    };

    const handleOpenHistory = async () => {
        if (!company || !selectedArticle) return;
        try {
            const data = await api.getArticleVersions(company.id, selectedArticle.id);
            setVersions(data);
            setVersionDialogOpen(true);
            setSelectedVersion(null);
            setCompareVersion(null);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת היסטוריה", { variant: 'error' });
        }
    };

    const handleSelectVersion = async (vid: string) => {
        if (!company || !selectedArticle) return;
        try {
            const ver = await api.getArticleVersion(company.id, selectedArticle.id, vid);
            setSelectedVersion(ver);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת גרסה", { variant: 'error' });
        }
    };

    const handleRestoreVersion = async (vid: string) => {
        if (!company || !selectedArticle || !window.confirm("האם לשחזר לגרסה זו? המצב הנוכחי יישמר כגרסה חדשה.")) return;
        setIsRestoring(true);
        try {
            const restored = await api.restoreArticleVersion(company.id, selectedArticle.id, vid);
            setArticles(prev => prev.map(a => a.id === restored.id ? restored : a));
            setSelectedArticle(restored);
            setVersionDialogOpen(false);
            enqueueSnackbar("מאמר שוחזר בהצלחה", { variant: 'success' });
        } catch (e) {
            enqueueSnackbar("שגיאה בשחזור גרסה", { variant: 'error' });
        } finally {
            setIsRestoring(false);
        }
    };

    const handleDeleteArticle = async (article: KnowledgeArticle) => {
        if (article.is_procedure && !canProcedures) {
            enqueueSnackbar('זה נוהל של החברה — רק בעלי ההרשאה «נהלי החברה» יכולים למחוק אותו', { variant: 'warning' });
            return;
        }
        if (!company || !window.confirm(`למחוק את ${article.is_procedure ? 'הנוהל' : 'המאמר'} «${article.title}»?`)) return;
        try {
            await api.deleteArticle(company.id, article.id);
            setArticles(prev => prev.filter(a => a.id !== article.id));
            if (selectedArticle?.id === article.id) {
                setSelectedArticle(null);
                setIsEditing(false);
            }
            enqueueSnackbar("מאמר נמחק", { variant: 'success' });
        } catch (e) {
            enqueueSnackbar("שגיאה במחיקה", { variant: 'error' });
        }
    };
    const handleDelete = () => { if (selectedArticle) handleDeleteArticle(selectedArticle); };

    const procedures = articles.filter(a => a.is_procedure);
    const setProcedure = async (article: KnowledgeArticle, on: boolean) => {
        if (!company) return;
        try {
            const updated = await api.setProcedure(company.id, article.id, on);
            setArticles(prev => prev.map(a => a.id === updated.id ? { ...a, ...updated } : a));
            if (selectedArticle?.id === updated.id) setSelectedArticle({ ...selectedArticle, ...updated });
            enqueueSnackbar(on ? 'המאמר נקבע כנוהל של החברה' : 'המאמר הוסר מהנהלים', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiError(e, 'השינוי נכשל'), { variant: 'error' }); }
    };

    const handleTogglePin = async () => {
        if (!selectedArticle) return;
        await handleReorder([{
            id: selectedArticle.id, item_type: 'article', order: selectedArticle.order ?? 0,
            parent_id: selectedArticle.folder_id || undefined, is_pinned: !selectedArticle.is_pinned,
        }], selectedArticle.is_pinned ? 'ההצמדה בוטלה' : 'המאמר הוצמד לראש הרשימה');
    };

    // Import from files: the dialog imports every file as its own article (components/KnowledgeBase/KbImportDialog.tsx)
    const [importDialog, setImportDialog] = useState<{ folderId: string | null; files?: DroppedFile[] } | null>(null);
    const handleImportFile = (folderId: string | null = null, files?: DroppedFile[]) => {
        if (company) setImportDialog({ folderId, files });
    };
    const handleImported = (created: KnowledgeArticle[]) => {
        setArticles(prev => [...created.filter(c => !prev.some(a => a.id === c.id)), ...prev]);
        if (!selectedArticle && created[0]) {
            setSelectedArticle(created[0]);
            setIsEditing(false);
        }
        enqueueSnackbar(created.length === 1 ? 'המאמר יובא בהצלחה' : `יובאו ${created.length} מאמרים`, { variant: 'success' });
        loadArticles();
    };

    const handleExportFile = async (format: 'word' | 'pdf') => {
        setExportAnchorEl(null);
        if (!company || !selectedArticle) return;
        try {
            enqueueSnackbar("מייצא מאמר...", { variant: 'info' });
            await api.exportArticle(company.id, selectedArticle.id, format, selectedArticle.title);
            enqueueSnackbar("מאמר יוצא בהצלחה", { variant: 'success' });
        } catch (err) {
            console.error("jn: error exporting", err);
            enqueueSnackbar("שגיאה בייצוא מאמר", { variant: 'error' });
        }
    };

    const handleBatchExportConfirm = async (format: 'word' | 'pdf') => {
        if (!company || selectedForBatch.length === 0) return;
        try {
            enqueueSnackbar(`מייצא ${selectedForBatch.length} מאמרים...`, { variant: 'info' });
            await api.batchExportArticles(company.id, selectedForBatch, format);
            enqueueSnackbar("הייצוא הושלם", { variant: 'success' });
            setBatchExportDialogOpen(false);
        } catch (err) {
            console.error("jn: error batch exporting", err);
            enqueueSnackbar("שגיאה בייצוא מאמרים", { variant: 'error' });
        }
    };

    const uploadEditorImage = async (file: File) => (await api.uploadFile(file)).url;

    const handleInsertWikiLink = (article?: KnowledgeArticle) => {
        const targetArticle = article || selectedArticleForLink;
        if (!targetArticle) return;
        editorRef.current?.insertLink(`/portfolio/kb/article/${targetArticle.id}`, targetArticle.title);
        setArticleSearchDialogOpen(false);
        setLinkSearchTerm('');
        setLinkSearchResults([]);
        setSelectedArticleForLink(null);
    };

    useEffect(() => {
        const timer = setTimeout(() => {
            if (linkSearchTerm.trim().length > 1) {
                const results = articles.filter(a => 
                    a.title.toLowerCase().includes(linkSearchTerm.toLowerCase()) ||
                    a.tags?.some(t => t.toLowerCase().includes(linkSearchTerm.toLowerCase()))
                );
                setLinkSearchResults(results);
            } else {
                setLinkSearchResults([]);
            }
        }, 200);
        return () => clearTimeout(timer);
    }, [linkSearchTerm, articles]);



    return (
        <Box display="flex" height="calc(100vh - 120px)" overflow="hidden" sx={{ p: isMobile ? 0 : 0.5 }}>
            {/* ─── Sidebar: folders and articles (components/KnowledgeBase/KbSidebar.tsx) ─── */}
            {company && (() => {
                const sidebar = (
                    <KbSidebar
                        scopeId={company.id}
                        search={(q) => api.searchArticles(q, company.id)}
                        articleLink={(a) => `/portfolio/${company.id}/kb?open=${a.id}`}
                        onSetFolderColor={handleSetFolderColor}
                        folders={folders}
                        articles={articles}
                        loading={treeLoading}
                        selectedArticleId={isEditing && !selectedArticle ? null : selectedArticle?.id ?? null}
                        canEdit={canEdit}
                        reveal={reveal}
                        onSelectArticle={(a) => { handleSelectArticle(a); if (isMobile) setMobileSidebarOpen(false); }}
                        onCreateArticle={handleCreateNew}
                        onCreateFolder={handleCreateFolder}
                        onRenameFolder={handleEditFolder}
                        onDeleteFolder={handleDeleteFolder}
                        onDeleteArticle={handleDeleteArticle}
                        onImport={(folderId) => { handleImportFile(folderId); if (isMobile) setMobileSidebarOpen(false); }}
                        onDropFiles={canEdit ? (files, folderId) => handleImportFile(folderId, files) : undefined}
                        onBatchExport={openBatchExport}
                        onReorder={handleReorder}
                        onHide={isMobile ? () => setMobileSidebarOpen(false) : () => setSidebarHidden(true)}
                        hideLabel={isMobile ? 'סגור' : 'הסתר את רשימת המאמרים'}
                        top={<ProceduresBlock procedures={procedures} selectedId={selectedArticle?.id ?? null} canManage={canProcedures && canEdit}
                            onOpen={(a) => { handleSelectArticle(a); if (isMobile) setMobileSidebarOpen(false); }}
                            onCreate={() => handleCreateNew(null, true)} onMarkExisting={() => { setMarkPick(null); setMarkOpen(true); }} />}
                    />
                );
                if (isMobile) {
                    return (
                        <Drawer anchor="left" open={mobileSidebarOpen} onClose={() => setMobileSidebarOpen(false)}
                            PaperProps={{ sx: { width: 'min(88vw, 360px)' } }} aria-label="רשימת המאמרים">
                            {sidebar}
                        </Drawer>
                    );
                }
                if (sidebarHidden) {
                    return (
                        <Paper className="glass-panel" elevation={0} sx={{ width: 44, flexShrink: 0, display: 'flex', flexDirection: 'column', alignItems: 'center',
                            pt: 1, gap: 1, borderRight: 1, borderColor: 'divider', borderRadius: '12px 0 0 12px' }}>
                            <Tooltip title="הצג את רשימת המאמרים" placement="left">
                                <IconButton onClick={() => setSidebarHidden(false)} className="allow-read" aria-label="הצג את רשימת המאמרים">
                                    <MenuIcon />
                                </IconButton>
                            </Tooltip>
                        </Paper>
                    );
                }
                return (
                    <Paper className="glass-panel" elevation={0} aria-label="רשימת המאמרים"
                        sx={{ width: sidebarWidth, flexShrink: 0, position: 'relative', height: '100%', borderRight: 1, borderColor: 'divider',
                            borderRadius: '12px 0 0 12px', overflow: 'hidden' }}>
                        {sidebar}
                        <Box role="separator" aria-orientation="vertical" aria-label="שינוי רוחב הרשימה" title="גררו לשינוי הרוחב · לחיצה כפולה לאיפוס"
                            onPointerDown={startResize} onDoubleClick={() => setSidebarWidth(320)}
                            sx={{ position: 'absolute', top: 0, bottom: 0, insetInlineEnd: 0, width: 6, cursor: 'col-resize', zIndex: 2,
                                '&:hover': { bgcolor: 'primary.light', opacity: 0.4 } }} />
                    </Paper>
                );
            })()}

            {/* Main Content Area */}
            <MotionBox
                flex={1}
                display="flex"
                flexDirection="column"
                className="glass-panel"
                sx={{
                    bgcolor: 'background.paper',
                    borderRadius: isMobile ? 0 : '0 12px 12px 0',
                    borderLeft: 0,
                    height: '100%',
                    position: 'relative',
                    overflow: 'hidden'
                }}
                onPanEnd={(_: any, info: any) => {
                    if (isMobile && !mobileSidebarOpen && info.offset.x > 100) {
                        setMobileSidebarOpen(true);
                    }
                }}
                role="main"
            >
                {/* Mobile Header Toggle */}
                {
                    isMobile && !mobileSidebarOpen && (
                        // a labelled button: the page already has two ☰ (site menu, company list)
                        <Box sx={{ position: 'absolute', top: 10, right: 10, zIndex: 100 }}>
                            <Button
                                onClick={() => setMobileSidebarOpen(true)}
                                className="glass-panel allow-read"
                                aria-label="Open article list"
                                variant="outlined"
                                size="small"
                                startIcon={<TocIcon />}
                                sx={{ borderRadius: 5, bgcolor: 'background.paper', fontWeight: 600 }}
                            >
                                מאמרים ותיקיות
                            </Button>
                        </Box>
                    )
                }

                <Box flex={1} overflow="auto" p={isMobile ? 2 : 4} ref={articleViewRef}>
                    {isEditing ? (
                        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
                            <Box display="flex" flexDirection="column" gap={3}>
                                <Box display="flex" alignItems="center" gap={2}>
                                    <IconButton onClick={() => setIsEditing(false)} aria-label="Back to article view">
                                        <ArrowBackIcon />
                                    </IconButton>
                                    <Typography variant="h5" fontWeight={700}>
                                        {selectedArticle ? (selectedArticle.is_procedure ? 'עריכת נוהל' : 'עריכת מאמר') : editAsProcedure ? 'נוהל חדש של החברה' : 'מאמר חדש'}
                                    </Typography>
                                    <Box flexGrow={1} />
                                    <Button
                                        variant="contained"
                                        startIcon={<SaveIcon />}
                                        onClick={handleSave}
                                        sx={{ px: 4, borderRadius: 2 }}
                                    >
                                        שמור
                                    </Button>
                                </Box>

                                <TextField
                                    label="כותרת המאמר"
                                    fullWidth
                                    variant="outlined"
                                    value={editTitle}
                                    onChange={e => setEditTitle(e.target.value)}
                                    sx={{ '& .MuiOutlinedInput-root': { borderRadius: 2 } }}
                                />

                                <TextField
                                    label="תיאור השינויים (אופציונלי)"
                                    fullWidth
                                    variant="outlined"
                                    size="small"
                                    value={changeSummary}
                                    onChange={e => setChangeSummary(e.target.value)}
                                    placeholder="מה השתנה בגרסה זו? (למשל: עדכון כתובות השרתים)"
                                    sx={{ '& .MuiOutlinedInput-root': { borderRadius: 2 } }}
                                />

                                <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
                                    <TextField
                                        placeholder="תגית חדשה..."
                                        size="small"
                                        value={newTag}
                                        onChange={e => setNewTag(e.target.value)}
                                        onKeyDown={e => {
                                            if (e.key === 'Enter' && newTag) {
                                                setEditTags([...editTags, newTag]);
                                                setNewTag('');
                                            }
                                        }}
                                        sx={{ width: 150 }}
                                    />
                                    <Button size="small" onClick={() => {
                                        if (newTag) {
                                            setEditTags([...editTags, newTag]);
                                            setNewTag('');
                                        }
                                    }}>הוסף</Button>
                                    {editTags.map((tag, idx) => (
                                        <Chip
                                            key={idx}
                                            label={tag}
                                            onDelete={() => setEditTags(editTags.filter((_, i) => i !== idx))}
                                            color="primary"
                                            variant="outlined"
                                            size="small"
                                        />
                                    ))}
                                </Box>

                                <Box mb={3}>
                                    <Typography variant="subtitle2" gutterBottom>שיוך לתיקייה:</Typography>
                                    <Select
                                        fullWidth
                                        size="small"
                                        value={editFolderId || 'root'}
                                        onChange={(e) => setEditFolderId(e.target.value === 'root' ? null : e.target.value as string)}
                                        sx={{ borderRadius: 2, mb: 2 }}
                                    >
                                        <MenuItem value="root">תיקייה ראשית (Root)</MenuItem>
                                        {folders.map(f => (
                                            <MenuItem key={f.id} value={f.id}>{f.name}</MenuItem>
                                        ))}
                                    </Select>

                                    <Typography variant="subtitle2" gutterBottom>מאמרים קשורים (See Also):</Typography>
                                    <Autocomplete
                                        multiple
                                        options={articles.filter(a => a.id !== (selectedArticle?.id || 'new'))}
                                        getOptionLabel={(option) => option.title}
                                        value={articles.filter(a => editRelatedArticleIds.includes(a.id))}
                                        onChange={(_, newValue) => {
                                            setEditRelatedArticleIds(newValue.map(v => v.id));
                                        }}
                                        renderInput={(params) => (
                                            <TextField {...params} size="small" placeholder="חפש מאמרים לקישור..." />
                                        )}
                                        sx={{ 
                                            '& .MuiOutlinedInput-root': { borderRadius: 2 },
                                            mb: 3
                                        }}
                                    />
                                </Box>

                            <RichTextEditor
                                key={selectedArticle?.id || 'new'}
                                ref={editorRef}
                                value={editContent}
                                onChange={setEditContent}
                                uploadImage={uploadEditorImage}
                                onRequestWikiLink={() => setArticleSearchDialogOpen(true)}
                                onRequestDiagramLink={canLinkDiagrams ? openDiagramLinkDialog : undefined}
                                onError={msg => enqueueSnackbar(msg, { variant: 'error' })}
                                minHeight={isMobile ? 280 : 420}
                                compact={isMobile}
                            />

                                {/* A new article: files / diagrams are kept until it is saved */}
                                {!selectedArticle && company && (
                                    <ArticleDraftExtras companyId={company.id} files={draftFiles} onFiles={setDraftFiles}
                                        diagrams={draftDiagrams} onDiagrams={setDraftDiagrams} canDiagrams={canLinkDiagrams} />
                                )}
                                {selectedArticle && (
                                    <Box sx={{ mt: 3 }}>
                                        <ArticleAttachments articleId={selectedArticle.id} readOnly={!canEdit} />
                                        {company && <ArticleDiagrams articleId={selectedArticle.id} companyId={company.id} readOnly={!canEdit} />}
                                    </Box>
                                )}
                            </Box>
                        </motion.div>
                    ) : selectedArticle ? (
                        <Box sx={{ flex: 1, width: '100%' }}>
                            <motion.div
                                key={selectedArticle.id}
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ duration: 0.5 }}
                            >
                                <Box display="flex" alignItems="flex-start" mb={3} gap={2}>
                                    <Typography
                                        variant="h3"
                                        fontWeight={800}
                                        sx={{ flexGrow: 1, color: 'primary.dark' }}
                                        component="h1"
                                    >
                                        {selectedArticle.title}
                                    </Typography>
                                    <Box display="flex" gap={1}>
                                        {isMobile ? (
                                            <>
                                                <IconButton
                                                    onClick={(e) => setMobileActionsAnchorEl(e.currentTarget)}
                                                    aria-label="More actions"
                                                    className="allow-read"
                                                >
                                                    <MoreVertIcon />
                                                </IconButton>
                                                <Menu
                                                    anchorEl={mobileActionsAnchorEl}
                                                    open={Boolean(mobileActionsAnchorEl)}
                                                    onClose={() => setMobileActionsAnchorEl(null)}
                                                >
                                                    <MenuItem onClick={() => { setExportAnchorEl(mobileActionsAnchorEl); setMobileActionsAnchorEl(null); }}>
                                                        <ListItemIcon><DownloadIcon fontSize="small" /></ListItemIcon>
                                                        <ListItemText>ייצוא</ListItemText>
                                                    </MenuItem>
                                                    {canChange(selectedArticle) && (
                                                        <MenuItem onClick={() => { handleTogglePin(); setMobileActionsAnchorEl(null); }}>
                                                            <ListItemIcon><PushPinIcon fontSize="small" color={selectedArticle.is_pinned ? "secondary" : "inherit"} /></ListItemIcon>
                                                            <ListItemText>{selectedArticle.is_pinned ? "ביטול הצמדה" : "הצמדה"}</ListItemText>
                                                        </MenuItem>
                                                    )}
                                                    <MenuItem onClick={() => { handleOpenHistory(); setMobileActionsAnchorEl(null); }}>
                                                        <ListItemIcon><HistoryIcon fontSize="small" /></ListItemIcon>
                                                        <ListItemText>היסטוריה</ListItemText>
                                                    </MenuItem>
                                                    {canChange(selectedArticle) && [
                                                        <MenuItem key="edit" onClick={() => { handleEditCurrent(); setMobileActionsAnchorEl(null); }}>
                                                            <ListItemIcon><EditIcon fontSize="small" /></ListItemIcon>
                                                            <ListItemText>עריכה</ListItemText>
                                                        </MenuItem>,
                                                        <MenuItem key="delete" onClick={() => { handleDelete(); setMobileActionsAnchorEl(null); }}>
                                                            <ListItemIcon><DeleteIcon fontSize="small" color="error" /></ListItemIcon>
                                                            <ListItemText sx={{ color: 'error.main' }}>מחיקה</ListItemText>
                                                        </MenuItem>
                                                    ]}
                                                </Menu>
                                            </>
                                        ) : (
                                            <>
                                                <IconButton
                                                    onClick={(e) => setExportAnchorEl(e.currentTarget)}
                                                    sx={{ border: 1, borderColor: 'divider' }}
                                                    aria-label="Export options"
                                                    className="allow-read"
                                                >
                                                    <DownloadIcon />
                                                </IconButton>
                                                <Tooltip title="היסטוריית גרסאות">
                                                    <IconButton
                                                        onClick={handleOpenHistory}
                                                        sx={{ border: 1, borderColor: 'divider' }}
                                                        aria-label="Version history"
                                                        className="allow-read"
                                                    >
                                                        <HistoryIcon />
                                                    </IconButton>
                                                </Tooltip>
                                                {canProcedures && canEdit && (selectedArticle.is_procedure || procedures.length < MAX_PROCEDURES) && (
                                                    <Tooltip title={selectedArticle.is_procedure ? 'הסרה מנהלי החברה' : 'קביעה כנוהל של החברה'}>
                                                        <IconButton onClick={() => setProcedure(selectedArticle, !selectedArticle.is_procedure)} aria-label="נוהל של החברה" data-testid="kb-procedure-toggle"
                                                            sx={{ border: 1, borderColor: selectedArticle.is_procedure ? PROCEDURE_COLOR : 'divider', bgcolor: selectedArticle.is_procedure ? 'rgba(249,168,37,.15)' : 'transparent' }}>
                                                            <ProcedureIcon sx={{ color: selectedArticle.is_procedure ? PROCEDURE_COLOR : 'inherit' }} />
                                                        </IconButton>
                                                    </Tooltip>
                                                )}
                                                {canChange(selectedArticle) && (
                                                    <Tooltip title={selectedArticle.is_pinned ? "ביטול הצמדה" : "הצמדה"}>
                                                        <IconButton
                                                            onClick={() => handleTogglePin()}
                                                            sx={{ border: 1, borderColor: 'divider', bgcolor: selectedArticle.is_pinned ? 'action.selected' : 'transparent' }}
                                                            aria-label="Toggle pin"
                                                        >
                                                            <PushPinIcon color={selectedArticle.is_pinned ? "secondary" : "inherit"} />
                                                        </IconButton>
                                                    </Tooltip>
                                                )}
                                                {canChange(selectedArticle) && (
                                                    <>
                                                        <IconButton
                                                            onClick={handleEditCurrent}
                                                            sx={{ border: 1, borderColor: 'divider' }}
                                                            aria-label="Edit article"
                                                        >
                                                            <EditIcon />
                                                        </IconButton>
                                                        <IconButton
                                                            color="error"
                                                            onClick={handleDelete}
                                                            sx={{ border: 1, borderColor: 'divider' }}
                                                            aria-label="Delete article"
                                                        >
                                                            <DeleteIcon />
                                                        </IconButton>
                                                    </>
                                                )}
                                            </>
                                        )}
                                    </Box>
                                </Box>

                                {selectedArticle.is_procedure && (
                                    <Box data-testid="kb-procedure-banner" sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, px: 2, py: 1.25, borderRadius: 2,
                                        bgcolor: 'rgba(249,168,37,.12)', border: 1, borderColor: 'rgba(249,168,37,.45)', borderInlineStart: `4px solid ${PROCEDURE_COLOR}` }}>
                                        <ProcedureIcon sx={{ color: PROCEDURE_COLOR }} />
                                        <Box sx={{ flex: 1 }}>
                                            <Typography variant="subtitle2" fontWeight={800}>נוהל של החברה</Typography>
                                            <Typography variant="caption" color="text.secondary">
                                                יש להכיר לפני עבודה אצל הלקוח · עודכן {new Date(selectedArticle.updated_at || selectedArticle.created_at).toLocaleDateString('he-IL')}
                                                {selectedArticle.updated_by ? ` ע״י ${selectedArticle.updated_by}` : ''}
                                                {canEdit && !canProcedures ? ' · שינויים — רק בעלי ההרשאה «נהלי החברה»' : ''}
                                            </Typography>
                                        </Box>
                                    </Box>
                                )}
                                <Box mb={4} display="flex" gap={1} flexWrap="wrap">
                                    <Chip
                                        label={`עודכן: ${new Date(selectedArticle.updated_at || selectedArticle.created_at).toLocaleDateString()}`}
                                        variant="outlined"
                                        size="small"
                                        sx={{ mr: 1 }}
                                    />
                                    {selectedArticle.tags?.map((tag, idx) => (
                                        <Chip key={idx} label={tag} size="small" color="primary" variant="outlined" />
                                    ))}
                                </Box>

                                <Divider sx={{ mb: 4 }} />

                                <SmartArticleRenderer content={selectedArticle.content || ''} />

                                <Box mt={6}>
                                    <ArticleAttachments articleId={selectedArticle.id} readOnly={true} />
                                    {company && <ArticleDiagrams articleId={selectedArticle.id} companyId={company.id} readOnly />}
                                </Box>

                                {selectedArticle.related_articles && selectedArticle.related_articles.length > 0 && (
                                    <Box mt={6} pb={4} sx={{ dir: 'rtl' }}>
                                        <Typography variant="h5" fontWeight={700} gutterBottom sx={{ color: 'primary.main', display: 'flex', alignItems: 'center', gap: 1 }}>
                                            <TocIcon />
                                            מאמרים קשורים
                                        </Typography>
                                        <Divider sx={{ mb: 3 }} />
                                        <Box display="grid" gridTemplateColumns="repeat(auto-fill, minmax(280px, 1fr))" gap={2}>
                                            {selectedArticle.related_articles.map(rel => (
                                                <Card key={rel.id} variant="outlined" sx={{ borderRadius: 3, transition: '0.3s', '&:hover': { boxShadow: 6, transform: 'translateY(-4px)', borderColor: 'primary.main' } }}>
                                                    <CardActionArea 
                                                        className="allow-read"
                                                        onClick={() => {
                                                        const target = articles.find(a => a.id === rel.id);
                                                        if (target) handleSelectArticle(target);
                                                    }}>
                                                        <CardContent>
                                                            <Box display="flex" alignItems="center" gap={1.5}>
                                                                <DescriptionIcon sx={{ color: 'primary.main' }} />
                                                                <Box overflow="hidden">
                                                                    <Typography variant="subtitle1" fontWeight={700} noWrap>
                                                                        {rel.title}
                                                                    </Typography>
                                                                    <Typography variant="caption" color="text.secondary">
                                                                        עודכן: {new Date(rel.updated_at).toLocaleDateString()}
                                                                    </Typography>
                                                                </Box>
                                                            </Box>
                                                        </CardContent>
                                                    </CardActionArea>
                                                </Card>
                                            ))}
                                        </Box>
                                    </Box>
                                )}
                            </motion.div >
                        </Box >
                    ) : (
                        <Box display="flex" flexDirection="column" alignItems="center" justifyContent="center" height="100%" gap={2}>
                            <motion.div animate={{ rotate: [0, 10, -10, 0] }} transition={{ repeat: Infinity, duration: 4 }}>
                                <DescriptionIcon sx={{ fontSize: 100, color: 'action.disabled' }} />
                            </motion.div>
                            <Typography variant="h6" color="textSecondary">בחר מאמר לצפייה או צור חדש</Typography>
                            {procedures.length > 0 && (
                                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', justifyContent: 'center', mt: 1 }} data-testid="kb-procedures-landing">
                                    {procedures.map(p => (
                                        <Button key={p.id} onClick={() => handleSelectArticle(p)} startIcon={<ProcedureIcon sx={{ color: PROCEDURE_COLOR }} />}
                                            sx={{ border: 1, borderColor: 'rgba(249,168,37,.6)', bgcolor: 'rgba(249,168,37,.10)', color: 'text.primary', borderRadius: 2, px: 2, py: 1, fontWeight: 700,
                                                '&:hover': { bgcolor: 'rgba(249,168,37,.22)' } }}>
                                            נוהל: {p.title}
                                        </Button>
                                    ))}
                                </Box>
                            )}
                            {canEdit && (
                                <Button variant="outlined" startIcon={<AddIcon />} onClick={() => handleCreateNew()}>{articles.length ? 'מאמר חדש' : 'צור מאמר ראשון'}</Button>
                            )}
                        </Box>
                    )
                    }
                </Box >
            </MotionBox >

            <Dialog open={markOpen} onClose={() => setMarkOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>קביעת מאמר קיים כנוהל של החברה</DialogTitle>
                <DialogContent>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                        הנוהל יופיע בראש מאגר המידע של החברה לכל המשתמשים, ורק בעלי ההרשאה «נהלי החברה» יוכלו לשנות או למחוק אותו. עד {MAX_PROCEDURES} נהלים לחברה.
                    </Typography>
                    <Autocomplete options={articles.filter(a => !a.is_procedure)} getOptionLabel={o => o.title} value={markPick} onChange={(_, v) => setMarkPick(v)}
                        renderInput={p => <MuiTextField {...p} label="מאמר" autoFocus inputProps={{ ...p.inputProps, 'data-testid': 'kb-procedure-pick' }} />} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setMarkOpen(false)}>ביטול</Button>
                    <Button variant="contained" disabled={!markPick} data-testid="kb-procedure-pick-save"
                        onClick={async () => { if (markPick) { await setProcedure(markPick, true); setMarkOpen(false); handleSelectArticle({ ...markPick, is_procedure: true }); } }}>קביעה כנוהל</Button>
                </DialogActions>
            </Dialog>

            {/* Menus */}

            <Menu anchorEl={exportAnchorEl} open={Boolean(exportAnchorEl)} onClose={() => setExportAnchorEl(null)}>
                <MenuItem onClick={() => handleExportFile('word')} className="allow-read"><DescriptionIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא ל-Word (.docx)</MenuItem>
                <MenuItem onClick={() => handleExportFile('pdf')} className="allow-read"><PictureAsPdfIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא ל-PDF (.pdf)</MenuItem>
                <Divider />
                <MenuItem 
                    onClick={() => {
                        setExportAnchorEl(null);
                        openBatchExport();
                    }}
                    className="allow-read"
                >
                    <FolderZipIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא מרובה ל-ZIP
                </MenuItem>
            </Menu>

            {/* Batch Export Dialog */}
            <Dialog
                open={batchExportDialogOpen}
                onClose={() => setBatchExportDialogOpen(false)}
                maxWidth="sm"
                fullWidth
                PaperProps={{ className: 'glass-panel', sx: { borderRadius: 3 } }}
            >
                <DialogTitle sx={{ borderBottom: 1, borderColor: 'divider' }}>ייצוא מרובה של מאמרים</DialogTitle>
                <Box p={3}>
                    <Typography variant="body2" gutterBottom>בחר את המאמרים שברצונך לייצא לקובץ ZIP אחד:</Typography>
                    {(() => {
                        const byId = new Map(folders.map(f => [f.id, f]));
                        const path = (a: KnowledgeArticle) => folderPath(byId, a.folder_id).map(f => f.name).join(' / ');
                        const q = batchFilter.trim().toLowerCase();
                        const list = articles
                            .map(a => ({ a, path: path(a) }))
                            .filter(({ a, path }) => !q || a.title.toLowerCase().includes(q) || path.toLowerCase().includes(q))
                            .sort((x, y) => x.path.localeCompare(y.path, 'he') || x.a.title.localeCompare(y.a.title, 'he'));
                        const allOn = list.length > 0 && list.every(({ a }) => selectedForBatch.includes(a.id));
                        return (
                            <>
                                <Box display="flex" gap={1} alignItems="center" mt={1}>
                                    <TextField size="small" fullWidth placeholder="סינון לפי שם מאמר או תיקייה…" value={batchFilter}
                                        onChange={e => setBatchFilter(e.target.value)} className="allow-read"
                                        InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                                    <Button size="small" className="allow-read" sx={{ whiteSpace: 'nowrap' }} disabled={!list.length}
                                        onClick={() => setSelectedForBatch(prev => allOn
                                            ? prev.filter(id => !list.some(({ a }) => a.id === id))
                                            : Array.from(new Set([...prev, ...list.map(({ a }) => a.id)])))}>
                                        {allOn ? 'בטל הכל' : 'בחר הכל'}
                                    </Button>
                                </Box>
                                <List dense sx={{ maxHeight: 320, overflow: 'auto', mt: 1.5, border: 1, borderColor: 'divider', borderRadius: 2 }}>
                                    {list.map(({ a, path }) => (
                                        <ListItem key={a.id} disablePadding>
                                            <ListItemButton className="allow-read"
                                                onClick={() => setSelectedForBatch(prev => prev.includes(a.id) ? prev.filter(id => id !== a.id) : [...prev, a.id])}>
                                                <Checkbox className="allow-read" checked={selectedForBatch.includes(a.id)} edge="start" size="small" />
                                                <ListItemText primary={a.title} secondary={path || undefined} />
                                            </ListItemButton>
                                        </ListItem>
                                    ))}
                                    {!list.length && <Box p={2} textAlign="center" color="text.secondary">לא נמצאו מאמרים</Box>}
                                </List>
                                <Typography variant="caption" color="text.secondary">נבחרו {selectedForBatch.length} מאמרים</Typography>
                            </>
                        );
                    })()}

                    <Box mt={3} display="flex" gap={2}>
                        <Button
                            variant="contained"
                            fullWidth
                            startIcon={<DescriptionIcon />}
                            disabled={selectedForBatch.length === 0}
                            onClick={() => handleBatchExportConfirm('word')}
                            className="allow-read"
                        >
                            ייצא ל-Word (ZIP)
                        </Button>
                        <Button
                            variant="outlined"
                            fullWidth
                            startIcon={<PictureAsPdfIcon />}
                            disabled={selectedForBatch.length === 0}
                            onClick={() => handleBatchExportConfirm('pdf')}
                            className="allow-read"
                        >
                            ייצא ל-PDF (ZIP)
                        </Button>
                    </Box>
                </Box>
            </Dialog>

            {/* Folder Dialog */}
            <Dialog 
                open={folderDialogOpen} 
                onClose={() => setFolderDialogOpen(false)}
                PaperProps={{ sx: { borderRadius: 3, width: '100%', maxWidth: 400 } }}
            >
                <DialogTitle sx={{ fontWeight: 700 }}>
                    {editingFolder ? 'עריכת תיקייה' : 'תיקייה חדשה'}
                </DialogTitle>
                <DialogContent>
                    <Box sx={{ pt: 1 }}>
                        <TextField
                            fullWidth
                            label="שם התיקייה"
                            value={folderName}
                            onChange={(e) => setFolderName(e.target.value)}
                            autoFocus
                        />
                    </Box>
                </DialogContent>
                <DialogActions sx={{ p: 2, pt: 0 }}>
                    <Button onClick={() => setFolderDialogOpen(false)}>ביטול</Button>
                    {editingFolder && (
                        <Button 
                            color="error" 
                            onClick={() => handleDeleteFolder(editingFolder)}
                        >
                            מחק
                        </Button>
                    )}
                    <Button 
                        variant="contained" 
                        onClick={handleSaveFolder}
                        disabled={!folderName.trim()}
                    >
                        שמור
                    </Button>
                </DialogActions>
            </Dialog>

            {/* Version History Dialog */}
            <Dialog
                open={versionDialogOpen}
                onClose={() => setVersionDialogOpen(false)}
                maxWidth="lg"
                fullWidth
                PaperProps={{ className: 'glass-panel', sx: { borderRadius: 3 } }}
            >
                <DialogTitle sx={{ borderBottom: 1, borderColor: 'divider', display: 'flex', alignItems: 'center', gap: 2 }}>
                    <HistoryIcon color="primary" />
                    <Typography variant="h6" fontWeight={700}>היסטוריית גרסאות: {selectedArticle?.title}</Typography>
                    <Box flexGrow={1} />
                    <IconButton onClick={() => setVersionDialogOpen(false)} className="allow-read"><CloseIcon /></IconButton>
                </DialogTitle>
                <Box display="flex" height="70vh" overflow="hidden">
                    {/* Versions List */}
                    <Box sx={{ width: 300, borderRight: 1, borderColor: 'divider', bgcolor: 'rgba(0,0,0,0.02)', overflow: 'auto' }}>
                        <List>
                            {versions.map((v) => (
                                <ListItemButton
                                    key={v.id}
                                    selected={selectedVersion?.id === v.id || compareVersion?.id === v.id}
                                    onClick={() => handleSelectVersion(v.id)}
                                    sx={{ borderBottom: 1, borderColor: 'divider' }}
                                    className="allow-read"
                                >
                                    <ListItemText
                                        primary={`גרסה ${v.version_number}`}
                                        secondary={
                                            <Box sx={{ dir: 'rtl', textAlign: 'right' }}>
                                                <Typography variant="caption" display="block">
                                                    {new Date(v.created_at).toLocaleString()}
                                                </Typography>
                                                <Typography variant="caption" color="primary" display="block">
                                                    {v.created_by_name}
                                                </Typography>
                                                {v.change_summary && (
                                                    <Typography variant="caption" sx={{ fontStyle: 'italic', display: 'block', mt: 0.5 }}>
                                                        "{v.change_summary}"
                                                    </Typography>
                                                )}
                                            </Box>
                                        }
                                    />
                                </ListItemButton>
                            ))}
                        </List>
                    </Box>

                    {/* Version View / Diff */}
                    <Box flex={1} overflow="auto" p={3} sx={{ bgcolor: 'background.paper' }}>
                        {selectedVersion ? (
                            <Box>
                                <Box display="flex" gap={2} mb={3} alignItems="center">
                                    <Typography variant="h5" fontWeight={700}>פרטי גרסה {selectedVersion.version_number}</Typography>
                                    <Box flexGrow={1} />
                                    <Button
                                        variant="contained"
                                        color="primary"
                                        startIcon={<ArrowBackIcon sx={{ transform: 'rotate(180deg)' }} />}
                                        onClick={() => handleRestoreVersion(selectedVersion.id)}
                                        disabled={isRestoring || !canEdit}
                                    >
                                        {isRestoring ? <CircularProgress size={20} /> : 'שחזר גרסה זו'}
                                    </Button>
                                </Box>

                                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
                                    <Typography variant="subtitle2" color="textSecondary" gutterBottom>תוכן המאמר:</Typography>
                                    <SmartArticleRenderer content={selectedVersion.content} />
                                </Paper>

                                {selectedArticle && (
                                    <Box mt={4}>
                                        <Typography variant="h6" gutterBottom>השוואה למצב נוכחי:</Typography>
                                        <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, overflow: 'hidden' }}>
                                            <ReactDiffViewer
                                                oldValue={selectedVersion.content}
                                                newValue={selectedArticle.content}
                                                splitView={true}
                                                leftTitle={`גרסה ${selectedVersion.version_number}`}
                                                rightTitle="נוכחי"
                                            />
                                        </Box>
                                    </Box>
                                )}
                            </Box>
                        ) : (
                            <Box display="flex" flexDirection="column" alignItems="center" justifyContent="center" height="100%">
                                <HistoryIcon sx={{ fontSize: 60, color: 'action.disabled', mb: 2 }} />
                                <Typography color="textSecondary">בחר גרסה מהרשימה כדי לצפות בפרטים או להשוות שינויים</Typography>
                            </Box>
                        )}
                    </Box>
                </Box>
            </Dialog>

            {/* Diagram link dialog (toolbar "קישור לדיאגרמה") */}
            {diagramLinkOpen && company && (
                <DiagramPicker
                    companyId={company.id}
                    title="הוספת קישור לדיאגרמה"
                    selectedId={diagramLinkTarget?.id}
                    onClose={() => setDiagramLinkOpen(false)}
                    onPick={(d) => {
                        setDiagramLinkTarget(d);
                        setDiagramLinkText(t => (t && t !== diagramLinkTarget?.name ? t : d.name));
                    }}
                >
                    <Box display="flex" gap={1} mt={2} alignItems="center">
                        <TextField fullWidth size="small" label="טקסט הקישור" value={diagramLinkText}
                            onChange={e => setDiagramLinkText(e.target.value)}
                            helperText={diagramLinkTarget ? `יקשר אל: ${diagramLinkTarget.name}` : 'בחרו דיאגרמה מהרשימה'}
                            onKeyDown={e => { if (e.key === 'Enter') insertDiagramLink(); }} />
                        <Button variant="contained" onClick={insertDiagramLink} disabled={!diagramLinkTarget}>הוסף</Button>
                    </Box>
                </DiagramPicker>
            )}

            {/* Wiki Link Search Dialog */}
            <Dialog 
                open={articleSearchDialogOpen} 
                onClose={() => setArticleSearchDialogOpen(false)}
                PaperProps={{ sx: { borderRadius: 3, width: '100%', maxWidth: 500 } }}
            >
                <DialogTitle sx={{ fontWeight: 700 }}>הוספת קישור למאמר פנימי</DialogTitle>
                <DialogContent>
                    <Box sx={{ pt: 1 }}>
                        <TextField
                            fullWidth
                            label="חפש מאמר..."
                            value={linkSearchTerm}
                            onChange={(e) => setLinkSearchTerm(e.target.value)}
                            InputProps={{
                                startAdornment: (
                                    <InputAdornment position="start">
                                        <SearchIcon />
                                    </InputAdornment>
                                ),
                            }}
                            autoFocus
                            sx={{ mb: 2 }}
                        />
                        <List sx={{ maxHeight: 300, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 2 }}>
                            {linkSearchResults.length > 0 ? (
                                linkSearchResults.map(article => (
                                    <ListItem key={article.id} disablePadding>
                                        <ListItemButton 
                                            selected={selectedArticleForLink?.id === article.id}
                                            onClick={() => setSelectedArticleForLink(article)}
                                            onDoubleClick={() => handleInsertWikiLink(article)}
                                        >
                                            <ListItemIcon><DescriptionIcon fontSize="small" /></ListItemIcon>
                                            <ListItemText 
                                                primary={article.title} 
                                                secondary={article.tags?.join(', ')} 
                                            />
                                        </ListItemButton>
                                    </ListItem>
                                ))
                            ) : (
                                <Box p={3} textAlign="center">
                                    <Typography color="textSecondary">
                                        {linkSearchTerm.length > 1 ? 'לא נמצאו מאמרים' : 'הקלד לפחות 2 אותיות לחיפוש'}
                                    </Typography>
                                </Box>
                            )}
                        </List>
                    </Box>
                </DialogContent>
                <DialogActions sx={{ p: 2 }}>
                    <Button onClick={() => {
                        setArticleSearchDialogOpen(false);
                        setSelectedArticleForLink(null);
                        setLinkSearchTerm('');
                    }}>
                        ביטול
                    </Button>
                    <Button 
                        variant="contained" 
                        disabled={!selectedArticleForLink}
                        onClick={() => handleInsertWikiLink()}
                    >
                        הוסף קישור
                    </Button>
                </DialogActions>
            </Dialog>

            {company && (
                <KbImportDialog
                    open={!!importDialog}
                    companyId={company.id}
                    folders={folders}
                    initialFolderId={importDialog?.folderId ?? null}
                    initialFiles={importDialog?.files}
                    onClose={() => setImportDialog(null)}
                    onImported={handleImported}
                    onOpenArticle={(a) => { setImportDialog(null); handleSelectArticle(a); }}
                />
            )}

            {/* Hover Preview Popover */}
            <ArticlePreviewPopover 
                articleId={previewArticleId}
                anchorEl={previewAnchorEl}
                onClose={() => { setPreviewAnchorEl(null); setPreviewArticleId(null); }}
            />
        </Box >
    );
};
