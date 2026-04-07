import React, { useEffect, useState, useMemo, useRef, lazy, Suspense } from 'react';
import { useLocation } from 'react-router-dom';
import ReactQuill, { Quill } from 'react-quill-new';
import 'react-quill-new/dist/quill.snow.css';
import {
    Box, Typography, Button, Paper, List, ListItemButton, ListItemText,
    Divider, TextField, Chip, IconButton, useTheme, useMediaQuery,
    Menu, MenuItem, Tooltip, Dialog, DialogTitle, Checkbox, ListItem,
    CircularProgress, Fade, Collapse, ListItemIcon, Fab, Drawer, InputAdornment,
    DialogActions, DialogContent, Select, FormControl, Autocomplete,
    Card, CardContent, CardActionArea
} from '@mui/material';
import { ArticlePreviewPopover } from '../components/ArticlePreviewPopover';
import {
    Add as AddIcon,
    ArrowBack as ArrowBackIcon,
    Delete as DeleteIcon,
    Edit as EditIcon,
    Save as SaveIcon,
    UploadFile as UploadFileIcon,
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
    AttachFile as AttachFileIcon,
    CreateNewFolder as CreateNewFolderIcon,
    Folder as FolderIcon,
    FolderOpen as FolderOpenIcon,
    ArrowDropDown as ArrowDropDownIcon,
    ExpandMore as ExpandMoreIcon,
    ChevronLeft as ChevronLeftIcon
} from '@mui/icons-material';
import { motion, AnimatePresence } from 'framer-motion';
import {
    DndContext,
    closestCenter,
    closestCorners,
    KeyboardSensor,
    PointerSensor,
    useSensor,
    useSensors,
    DragEndEvent
} from '@dnd-kit/core';
import {
    arrayMove,
    SortableContext,
    sortableKeyboardCoordinates,
    verticalListSortingStrategy,
    useSortable
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { api, KnowledgeArticle, KnowledgeFolder, KBItemOrderUpdate, Company, ArticleVersion, ArticleVersionList } from '../api/client';
import ReactDiffViewer from 'react-diff-viewer';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { SmartArticleRenderer } from '../components/SmartArticleRenderer';
import { ArticleTableOfContents } from '../components/ArticleTableOfContents';
import { ArticleAttachments } from '../components/ArticleAttachments';
import QuillBetterTable from 'quill-better-table';
import 'quill-better-table/dist/quill-better-table.css';

// Register Custom Font Sizes ensuring they are applied as inline styles
const Size = Quill.import('attributors/style/size') as any;
const fontSizeArr = ['10px', '12px', '14px', '16px', '18px', '20px', '24px', '30px', '36px', '48px'];
Size.whitelist = fontSizeArr;
Quill.register(Size, true);

// Register modules
Quill.register({
    'modules/better-table': QuillBetterTable
}, true);

interface KnowledgeBasePageProps {
    company?: Company;
}

const MotionBox = motion(Box);

const KBTreeItem = ({ 
    item, 
    type,
    depth = 0, 
    selected, 
    onSelect, 
    onToggle, 
    onTogglePin,
    expandedFolders,
    isMobile, 
    setMobileSidebarOpen, 
    canEdit,
    onEditFolder,
    allArticles,
    allFolders
}: any) => {
    const isFolder = type === 'folder';
    const isExpanded = isFolder && expandedFolders?.has(item.id);

    const {
        attributes,
        listeners,
        setNodeRef,
        transform,
        transition,
        isDragging,
        isOver
    } = useSortable({ 
        id: item.id, 
        disabled: !canEdit,
        data: { type, item }
    });

    useEffect(() => {
        if (isOver && isFolder && !isExpanded && !isDragging) {
            const timer = setTimeout(() => {
                onToggle(item.id);
            }, 600);
            return () => clearTimeout(timer);
        }
    }, [isOver, isFolder, isExpanded, isDragging, onToggle, item.id]);

    const style = {
        transform: CSS.Translate.toString(transform),
        transition,
        opacity: isDragging ? 0.3 : 1,
        position: 'relative' as const,
        zIndex: isDragging ? 1000 : 1,
        touchAction: canEdit ? 'none' : 'auto',
        // Prevent folder from shifting when an article is being dragged over it for nesting
        ...(isOver && isFolder && !isDragging ? { transform: 'none' } : {})
    };

    const childrenFolders = allFolders?.filter((f: any) => f.parent_id === item.id) || [];
    const childrenArticles = allArticles?.filter((a: any) => a.folder_id === item.id) || [];

    return (
        <div ref={setNodeRef} style={style}>
            <ListItemButton
                selected={selected}
                className="allow-read"
                onClick={(e) => {
                    if (isFolder) onToggle(item.id);
                    else {
                        onSelect(item);
                        if (isMobile) setMobileSidebarOpen(false);
                    }
                }}
                sx={{
                    pl: 2 + depth * 2,
                    py: 1,
                    mx: 1,
                    borderRadius: 1,
                    mb: 0.5,
                    bgcolor: selected ? 'primary.main' : (item?.is_pinned ? '#f0f9ff' : 'transparent'),
                    border: isOver && isFolder ? '2px dashed' : 'none',
                    borderColor: 'primary.main',
                    boxShadow: item?.is_pinned && !selected ? '0 1px 3px rgba(14, 165, 233, 0.1)' : 'none',
                    '&.Mui-selected': {
                        bgcolor: 'primary.main',
                        color: 'white',
                        '&:hover': { bgcolor: 'primary.dark' },
                        '& .MuiListItemIcon-root': { color: 'white' }
                    },
                    '&:hover': {
                        bgcolor: selected ? 'primary.dark' : (item?.is_pinned ? '#e0f2fe' : 'rgba(0,0,0,0.04)')
                    }
                }}
                {...(canEdit ? listeners : {})}
                {...attributes}
            >
                <ListItemIcon sx={{ minWidth: 32, color: selected ? 'white' : 'inherit' }}>
                    {isFolder ? (
                        isExpanded ? <FolderOpenIcon fontSize="small" /> : <FolderIcon fontSize="small" />
                    ) : (
                        <DescriptionIcon fontSize="small" />
                    )}
                </ListItemIcon>
                <ListItemText 
                    primary={isFolder ? item.name : item.title} 
                    primaryTypographyProps={{ 
                        variant: 'body2', 
                        fontWeight: isFolder ? 700 : 500,
                        noWrap: true 
                    }} 
                />
                <Box display="flex" alignItems="center">
                    {canEdit && (
                        <IconButton 
                            size="small" 
                            onClick={(e) => { e.stopPropagation(); onTogglePin(item.id, type); }}
                            sx={{ 
                                opacity: item.is_pinned ? 1 : 0.4, 
                                '&:hover': { opacity: 1 }, 
                                color: selected ? 'white' : (item.is_pinned ? 'primary.main' : 'inherit'), 
                                mr: 0.5 
                            }}
                        >
                            <PushPinIcon fontSize="inherit" sx={{ transform: item.is_pinned ? 'rotate(45deg)' : 'none' }} />
                        </IconButton>
                    )}
                    {isFolder && (
                        <>
                            {canEdit && (
                                <IconButton 
                                    size="small" 
                                    onClick={(e) => { e.stopPropagation(); onEditFolder(item); }}
                                    sx={{ opacity: 0.5, '&:hover': { opacity: 1 }, color: selected ? 'white' : 'inherit' }}
                                >
                                    <EditIcon fontSize="inherit" />
                                </IconButton>
                            )}
                            <ExpandMoreIcon 
                                fontSize="small" 
                                sx={{ 
                                    transition: '0.2s', 
                                    transform: isExpanded ? 'rotate(0deg)' : 'rotate(-90deg)',
                                    color: selected ? 'white' : 'inherit'
                                }} 
                            />
                        </>
                    )}
                </Box>
            </ListItemButton>
            
            {isFolder && isExpanded && (
                <Box>
                    {childrenFolders.map((f: any) => (
                        <KBTreeItem
                            key={f.id}
                            item={f}
                            type="folder"
                            depth={depth + 1}
                            selected={selected}
                            expandedFolders={expandedFolders}
                            onToggle={onToggle}
                            onSelect={onSelect}
                            onEditFolder={onEditFolder}
                            onTogglePin={onTogglePin}
                            canEdit={canEdit}
                            isMobile={isMobile}
                            setMobileSidebarOpen={setMobileSidebarOpen}
                            allArticles={allArticles}
                            allFolders={allFolders}
                        />
                    ))}
                    {childrenArticles.map((a: any) => (
                        <KBTreeItem
                            key={a.id}
                            item={a}
                            type="article"
                            depth={depth + 1}
                            selected={selected}
                            onSelect={onSelect}
                            onTogglePin={onTogglePin}
                            canEdit={canEdit}
                            isMobile={isMobile}
                            setMobileSidebarOpen={setMobileSidebarOpen}
                        />
                    ))}
                </Box>
            )}
        </div>
    );
};

// Helper to sort articles based on pin status and order
const sortArticles = (list: KnowledgeArticle[]) => {
    return [...list].sort((a, b) => {
        if (a.is_pinned !== b.is_pinned) {
            return a.is_pinned ? -1 : 1;
        }
        if (a.order && b.order && a.order !== b.order) {
            return a.order - b.order;
        }
        const dateA = new Date(a.updated_at || a.created_at).getTime();
        const dateB = new Date(b.updated_at || b.created_at).getTime();
        return dateB - dateA;
    });
};

export const KnowledgeBasePage = ({ company }: KnowledgeBasePageProps) => {
    const { enqueueSnackbar } = useSnackbar();
    const location = useLocation();
    const { user } = useAuth();
    const canEdit = checkPermission(user, 'portfolio.kb', 'write');

    const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
    const [folders, setFolders] = useState<KnowledgeFolder[]>([]);
    const [selectedArticle, setSelectedArticle] = useState<KnowledgeArticle | null>(null);
    const [isEditing, setIsEditing] = useState(false);
    const [searchTerm, setSearchTerm] = useState('');
    const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

    // Folder Management State
    const [folderDialogOpen, setFolderDialogOpen] = useState(false);
    const [editingFolder, setEditingFolder] = useState<KnowledgeFolder | null>(null);
    const [folderName, setFolderName] = useState('');
    const [folderParentId, setFolderParentId] = useState<string | null>(null);
    const [expandedFolders, setExpandedFolders] = useState<Set<string>>(new Set());
    const [newMenuAnchorEl, setNewMenuAnchorEl] = useState<null | HTMLElement>(null);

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
    const [selectionRange, setSelectionRange] = useState<any>(null);
    const [previewAnchorEl, setPreviewAnchorEl] = useState<HTMLElement | null>(null);
    const [previewArticleId, setPreviewArticleId] = useState<string | null>(null);
    const hoverTimeoutRef = useRef<NodeJS.Timeout | null>(null);

    // Search Results (Remote)
    const [remoteSearchResults, setRemoteSearchResults] = useState<KnowledgeArticle[]>([]);
    const [isSearching, setIsSearching] = useState(false);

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

    // Mobile/Tablet Extra State
    const [mobileActionsAnchorEl, setMobileActionsAnchorEl] = useState<null | HTMLElement>(null);
    const [tocDrawerOpen, setTocDrawerOpen] = useState(false);

    const theme = useTheme();
    const isMobile = useMediaQuery(theme.breakpoints.down('md'));
    const isTablet = useMediaQuery(theme.breakpoints.down('lg'));

    const quillRef = useRef<ReactQuill>(null);
    const articleViewRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (company) {
            loadArticles();
        }
    }, [company]);

    const loadArticles = async () => {
        if (!company) return;
        try {
            const data = await api.getKbTree(company.id);
            setArticles(data.articles);
            setFolders(data.folders);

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
        }
    };

    // Live Search Logic (Debounced)
    useEffect(() => {
        const timer = setTimeout(async () => {
            if (searchTerm.trim().length > 1) {
                setIsSearching(true);
                try {
                    const results = await api.searchArticles(searchTerm);
                    const companyResults = results.filter(r => r.company_id === company?.id);
                    setRemoteSearchResults(companyResults);
                } catch (e) {
                    console.error("Search failed", e);
                } finally {
                    setIsSearching(false);
                }
            } else {
                setRemoteSearchResults([]);
            }
        }, 300);
        return () => clearTimeout(timer);
    }, [searchTerm, company?.id]);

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

    const sensors = useSensors(
        useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
        useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
    );

    const toggleFolder = (folderId: string) => {
        setExpandedFolders(prev => {
            const next = new Set(prev);
            if (next.has(folderId)) next.delete(folderId);
            else next.add(folderId);
            return next;
        });
    };

    const handleCreateFolder = (parentId: string | null = null) => {
        setEditingFolder(null);
        setFolderName('');
        setFolderParentId(parentId);
        setFolderDialogOpen(true);
        setNewMenuAnchorEl(null);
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
                if (folderParentId) setExpandedFolders(prev => new Set(prev).add(folderParentId));
            }
            setFolderDialogOpen(false);
        } catch (error) {
            enqueueSnackbar('שגיאה בשמירת תיקייה', { variant: 'error' });
        }
    };

    const handleDeleteFolder = async (folder: KnowledgeFolder) => {
        if (!company) return;
        if (!window.confirm(`האם אתה בטוח שברצונך למחוק את התיקייה "${folder.name}"? כל התתי-תיקיות והמאמרים בתוכה יועברו לרמה העליונה.`)) return;
        try {
            await api.deleteFolder(company.id, folder.id);
            setFolders(prev => prev.filter(f => f.id !== folder.id));
            loadArticles();
        } catch (error) {
            enqueueSnackbar('שגיאה במחיקת תיקייה', { variant: 'error' });
        }
    };

    const handleSelectArticle = (article: KnowledgeArticle) => {
        setSelectedArticle(article);
        setIsEditing(false);
    };

    const handleDragEnd = async (event: DragEndEvent) => {
        const { active, over } = event;
        if (!over || !company) return;

        const activeId = active.id as string;
        const overId = over.id as string;

        if (activeId === overId) return;

        const activeData = active.data.current;
        const overData = over.data.current;
        if (!activeData || !overData) return;

        // Restriction: Pin zones are separate
        if (!!activeData.item.is_pinned !== !!overData.item.is_pinned) {
            enqueueSnackbar("לא ניתן להעביר פריטים בין אזור הנעוצים לאזור הרגיל", { variant: 'info' });
            return;
        }

        const isPinned = !!activeData.item.is_pinned;
        const activeType = activeData.type;
        const overType = overData.type;

        let newParentId: string | undefined = undefined;

        // If we drop onto a folder and the active item is NOT that folder itself, nest it
        if (overType === 'folder' && activeId !== overId) {
            newParentId = overId;
        } else {
            // Reordering at same level (drop onto an article or same-folder)
            newParentId = overData.item.folder_id || overData.item.parent_id;
        }

        // Prepare updates for API
        const sameLevelFolders = folders.filter(f => (f.parent_id || undefined) === newParentId && (!!f.is_pinned === isPinned) && f.id !== activeId);
        const sameLevelArticles = articles.filter(a => (a.folder_id || undefined) === newParentId && (!!a.is_pinned === isPinned) && a.id !== activeId);
        
        let combined = [...sameLevelFolders, ...sameLevelArticles].sort((a, b) => (a.order || 0) - (b.order || 0));
        const overIdx = combined.findIndex(i => i.id === overId);
        
        const movedItem = activeType === 'folder' 
            ? { ...folders.find(f => f.id === activeId)!, parent_id: newParentId }
            : { ...articles.find(a => a.id === activeId)!, folder_id: newParentId };

        if (overIdx === -1) combined.push(movedItem as any);
        else combined.splice(overIdx, 0, movedItem as any);

        const updates: KBItemOrderUpdate[] = combined.map((item, index) => ({
            id: item.id,
            item_type: 'name' in item ? 'folder' : 'article',
            order: index,
            parent_id: newParentId,
            is_pinned: isPinned
        }));

        // Optimistic update
        if (activeType === 'folder') {
            setFolders(prev => prev.map(f => f.id === active.id ? { ...f, parent_id: newParentId, order: updates.find(u => u.id === active.id)!.order } : f));
        } else {
            setArticles(prev => prev.map(a => a.id === active.id ? { ...a, folder_id: newParentId, order: updates.find(u => u.id === active.id)!.order } : a));
        }

        try {
            await api.reorderKbItems(company.id, updates);
            loadArticles();
        } catch (error) {
            console.error("jn: error reordering", error);
            enqueueSnackbar('שגיאה בעדכון סדר המאמרים', { variant: 'error' });
            loadArticles();
        }
    };

    const renderKBTree = (parent_id: string | null = null, isPinned: boolean = false) => {
        const currentFolders = folders.filter(f => (f.parent_id || null) === parent_id && (!!f.is_pinned === isPinned));
        const currentArticles = articles.filter(a => (a.folder_id || null) === parent_id && (!!a.is_pinned === isPinned));

        return (
            <>
                {currentFolders.filter(Boolean).map(f => (
                    <KBTreeItem
                        key={f.id}
                        item={f}
                        type="folder"
                        onTogglePin={handleTogglePin}
                        depth={0}
                        selected={selectedArticle?.id === f.id}
                        onSelect={handleSelectArticle}
                        onToggle={toggleFolder}
                        expandedFolders={expandedFolders}
                        isMobile={isMobile}
                        setMobileSidebarOpen={setMobileSidebarOpen}
                        canEdit={canEdit}
                        onEditFolder={handleEditFolder}
                        allArticles={articles}
                        allFolders={folders}
                    />
                ))}
                {currentArticles.filter(Boolean).map(a => (
                    <KBTreeItem
                        key={a.id}
                        item={a}
                        type="article"
                        onTogglePin={handleTogglePin}
                        depth={0}
                        selected={selectedArticle?.id === a.id}
                        onSelect={handleSelectArticle}
                        isMobile={isMobile}
                        setMobileSidebarOpen={setMobileSidebarOpen}
                        canEdit={canEdit}
                    />
                ))}
            </>
        );
    };

    const pinnedItemsCount = articles.filter(a => a.is_pinned).length + folders.filter(f => f.is_pinned).length;

    const handleCreateNew = () => {
        setSelectedArticle(null);
        setEditTitle('');
        setEditContent('');
        setEditTags([]);
        setEditFolderId(null);
        setIsEditing(true);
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
                    content: editContent,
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
                    content: editContent,
                    tags: editTags,
                    folder_id: editFolderId || undefined,
                    related_article_ids: editRelatedArticleIds,
                    order: articles.length
                });
                setArticles(prev => [...prev, created]);
                setSelectedArticle(created);
                enqueueSnackbar("מאמר נוצר", { variant: 'success' });
            }
            setIsEditing(false);
            setChangeSummary('');
        } catch (e) {
            console.error("jn: error saving", e);
            enqueueSnackbar("שגיאה בשמירה", { variant: 'error' });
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

    const handleDelete = async () => {
        if (!company || !selectedArticle || !window.confirm("האם למחוק את המאמר?")) return;
        try {
            await api.deleteArticle(company.id, selectedArticle.id);
            setArticles(prev => prev.filter(a => a.id !== selectedArticle.id));
            setSelectedArticle(null);
            setIsEditing(false);
            enqueueSnackbar("מאמר נמחק", { variant: 'success' });
        } catch (e) {
            enqueueSnackbar("שגיאה במחיקה", { variant: 'error' });
        }
    };

    const handleTogglePin = async (id?: string, type?: 'folder' | 'article') => {
        if (!company) return;
        
        // If called without arguments, use selectedArticle
        const targetId = id || selectedArticle?.id;
        const targetType = type || 'article';
        
        if (!targetId) return;

        try {
            if (targetType === 'article') {
                const article = articles.find(a => a.id === targetId);
                if (!article) return;
                
                const isNowPinned = !article.is_pinned;
                const updated = await api.updateArticle(company.id, targetId, {
                    is_pinned: isNowPinned,
                    change_summary: isNowPinned ? "הצמדת מאמר" : "ביטול הצמדה"
                });
                
                if (selectedArticle?.id === targetId) setSelectedArticle(updated);
                enqueueSnackbar(updated.is_pinned ? "מאמר הוצמד" : "הצמדה בוטלה", { variant: 'success' });
            } else {
                const folder = folders.find(f => f.id === targetId);
                if (!folder) return;
                
                const isNowPinned = !folder.is_pinned;
                const updated = await api.updateFolder(company.id, targetId, {
                    is_pinned: isNowPinned
                });
                enqueueSnackbar(updated.is_pinned ? "תיקייה הוצמדה" : "הצמדה בוטלה", { variant: 'success' });
            }
            
            // Just reload to get correct order from backend
            loadArticles();
        } catch (e) {
            console.error("jn: error toggling pin", e);
            enqueueSnackbar("שגיאה בעדכון מצב ההצמדה", { variant: 'error' });
            loadArticles();
        }
    };

    const handleImportFile = async () => {
        if (!company) return;

        const input = document.createElement('input');
        input.type = 'file';
        input.accept = '.docx, .pdf, .txt, .xlsx, .xls';
        input.onchange = async (e) => {
            const file = (e.target as HTMLInputElement).files?.[0];
            if (file) {
                const ext = file.name.split('.').pop()?.toLowerCase();
                let format: 'word' | 'pdf' | 'txt' | 'excel' | null = null;
                
                if (ext === 'docx') format = 'word';
                else if (ext === 'pdf') format = 'pdf';
                else if (ext === 'txt') format = 'txt';
                else if (['xlsx', 'xls'].includes(ext || '')) format = 'excel';

                if (!format) {
                    enqueueSnackbar("פורמט קובץ לא נתמך", { variant: 'error' });
                    return;
                }

                try {
                    enqueueSnackbar("מייבא מאמר...", { variant: 'info' });
                    const imported = await api.importArticle(company.id, file, format);
                    setArticles([imported, ...articles]);
                    setSelectedArticle(imported);
                    enqueueSnackbar("מאמר יובא בהצלחה", { variant: 'success' });
                } catch (err) {
                    console.error("jn: error importing", err);
                    enqueueSnackbar("שגיאה בייבוא מאמר", { variant: 'error' });
                }
            }
        };
        input.click();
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

    // Image Handler for Quill
    const imageHandler = () => {
        const input = document.createElement('input');
        input.setAttribute('type', 'file');
        input.setAttribute('accept', 'image/*');
        input.click();

        input.onchange = async () => {
            const file = input.files ? input.files[0] : null;
            if (file) {
                try {
                    const res = await api.uploadFile(file);
                    const quill = quillRef.current?.getEditor();
                    const range = quill?.getSelection();
                    if (quill && range) {
                        quill.insertEmbed(range.index, 'image', res.url);
                    }
                } catch (e) {
                    enqueueSnackbar("שגיאה בהעלאת תמונה", { variant: 'error' });
                }
            }
        };
    };

    // Link Interceptor
    useEffect(() => {
        const quill = quillRef.current?.getEditor();
        if (!quill) return;

        const handleLinkClick = (e: MouseEvent) => {
            const target = e.target as HTMLElement;
            if (target.tagName === 'A' && target.getAttribute('href')?.startsWith('/portfolio/kb/article/')) {
                e.preventDefault();
                const articleId = target.getAttribute('href')?.split('/').pop();
                if (articleId) {
                    const article = articles.find(a => a.id === articleId);
                    if (article) handleSelectArticle(article);
                }
            }
        };

        quill.root.addEventListener('click', handleLinkClick);
        return () => quill.root.removeEventListener('click', handleLinkClick);
    }, [articles]);

    // Table Handler
    const tableHandler = () => {
        const quill = quillRef.current?.getEditor();
        if (quill) {
            const module = quill.getModule('better-table') as any;
            if (module) {
                module.insertTable(3, 3);
            } else {
                enqueueSnackbar("Error: Table module not loaded", { variant: 'error' });
            }
        }
    };

    const modules = useMemo(() => ({
        table: false,
        'better-table': {
            operationMenu: {
                items: {
                    unmergeCells: {
                        text: 'Unmerge Cells'
                    }
                },
                color: {
                    text: 'Background Color'
                }
            }
        },
        toolbar: {
            container: isMobile ? [
                [{ 'header': [1, 2, 3, false] }],
                ['bold', 'italic', 'underline'],
                [{ 'list': 'ordered' }, { 'list': 'bullet' }],
                [{ 'direction': 'rtl' }],
                ['link', 'image'],
                ['clean']
            ] : [
                [{ 'header': [1, 2, 3, 4, 5, 6, false] }],
                [{ 'size': fontSizeArr }],
                ['bold', 'italic', 'underline', 'strike', 'blockquote', 'code-block'],
                [{ 'list': 'ordered' }, { 'list': 'bullet' }],
                [{ 'script': 'sub' }, { 'script': 'super' }],
                [{ 'indent': '-1' }, { 'indent': '+1' }],
                [{ 'direction': 'rtl' }],
                [{ 'align': [] }],
                [{ 'color': [] }, { 'background': [] }],
                ['link', 'image', 'video'],
                ['table'],
                ['clean']
            ],
            handlers: {
                image: imageHandler,
                table: tableHandler,
                link: function(value: any) {
                    if (value) {
                        const quill = (this as any).quill;
                        const range = quill.getSelection();
                        setSelectionRange(range);
                        setArticleSearchDialogOpen(true);
                    } else {
                        (this as any).quill.format('link', false);
                    }
                }
            }
        }
    }), [isMobile, fontSizeArr]);

    const handleInsertWikiLink = (article?: KnowledgeArticle) => {
        const targetArticle = article || selectedArticleForLink;
        if (!targetArticle) return;

        const quill = (quillRef.current as any)?.getEditor();
        const range = selectionRange;
        
        if (quill) {
            const url = `/portfolio/kb/article/${targetArticle.id}`;
            if (range) {
                if (range.length > 0) {
                    // Wrap existing selection
                    quill.formatText(range.index, range.length, 'link', url);
                } else {
                    // Insert title as link
                    quill.insertText(range.index, targetArticle.title, 'link', url);
                    quill.setSelection(range.index + targetArticle.title.length);
                }
            } else {
                // No range saved, try to get current or just append
                const currentRange = quill.getSelection();
                const index = currentRange ? currentRange.index : quill.getLength();
                quill.insertText(index, targetArticle.title, 'link', url);
            }
        }
        
        setArticleSearchDialogOpen(false);
        setLinkSearchTerm('');
        setLinkSearchResults([]);
        setSelectedArticleForLink(null);
        setSelectionRange(null);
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



    const filteredArticles = useMemo(() => {
        return articles.filter(a =>
            a.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
            a.tags?.some(tag => tag.toLowerCase().includes(searchTerm.toLowerCase()))
        );
    }, [articles, searchTerm]);

    const sortableItemIds = useMemo(() => {
        return [...folders.map(f => f.id), ...articles.map(a => a.id)];
    }, [folders, articles]);

    return (
        <Box display="flex" height="calc(100vh - 120px)" overflow="hidden" sx={{ p: isMobile ? 0 : 0.5 }}>
            <AnimatePresence mode="wait">
                {(!isMobile || mobileSidebarOpen) && (
                    <motion.div
                        initial={{ x: isMobile ? -300 : 0, opacity: 0 }}
                        animate={{ x: 0, opacity: 1 }}
                        exit={{ x: -300, opacity: 0 }}
                        style={{
                            width: isMobile ? '80%' : 300,
                            zIndex: isMobile ? 1201 : 1,
                            position: isMobile ? 'fixed' : 'relative',
                            height: '100%'
                        }}
                        onPanEnd={(_, info) => {
                            if (isMobile && info.offset.x < -100) {
                                setMobileSidebarOpen(false);
                            }
                        }}
                        aria-label="Article selection sidebar"
                    >
                        <Paper
                            className="glass-panel"
                            elevation={0}
                            sx={{
                                height: '100%',
                                display: 'flex',
                                flexDirection: 'column',
                                borderRight: 1,
                                borderColor: 'divider',
                                borderRadius: isMobile ? 0 : '12px 0 0 12px',
                                overflow: 'hidden'
                            }}
                        >
                            <Box sx={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
                                <Box p={1.5} borderBottom={1} borderColor="divider">
                                    {/* Row 1: Search + Tools */}
                                    <Box display="flex" gap={1} mb={1.5} alignItems="center">
                                        <TextField
                                            size="small"
                                            placeholder="חיפוש..."
                                            value={searchTerm}
                                            onChange={(e) => setSearchTerm(e.target.value)}
                                            InputProps={{
                                                startAdornment: (
                                                    <InputAdornment position="start">
                                                        <SearchIcon fontSize="small" />
                                                    </InputAdornment>
                                                ),
                                                sx: { borderRadius: 2, height: 36, bgcolor: 'rgba(0,0,0,0.02)' }
                                            }}
                                            sx={{ flex: 1 }}
                                        />
                                        <Tooltip title="ייצוא מרובה ל-ZIP">
                                            <IconButton size="small" onClick={() => setBatchExportDialogOpen(true)} className="allow-read" sx={{ border: 1, borderColor: 'divider', borderRadius: 2, width: 36, height: 36 }}>
                                                <FolderZipIcon fontSize="small" />
                                            </IconButton>
                                        </Tooltip>
                                        <Tooltip title="ייבוא מאמר">
                                            <IconButton size="small" onClick={handleImportFile} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, width: 36, height: 36 }}>
                                                <UploadFileIcon fontSize="small" />
                                            </IconButton>
                                        </Tooltip>
                                    </Box>

                                    {/* Row 2: New Button */}
                                    {canEdit && (
                                        <Box>
                                            <Button
                                                variant="contained"
                                                startIcon={<AddIcon />}
                                                onClick={(e) => setNewMenuAnchorEl(e.currentTarget)}
                                                fullWidth
                                                sx={{ borderRadius: 2, height: 40, fontWeight: 700 }}
                                            >
                                                חדש
                                            </Button>
                                            <Menu
                                                anchorEl={newMenuAnchorEl}
                                                open={Boolean(newMenuAnchorEl)}
                                                onClose={() => setNewMenuAnchorEl(null)}
                                            >
                                                <MenuItem onClick={() => { handleCreateNew(); setNewMenuAnchorEl(null); }}>
                                                    <ListItemIcon><DescriptionIcon fontSize="small" /></ListItemIcon>
                                                    <ListItemText>מאמר חדש</ListItemText>
                                                </MenuItem>
                                                <MenuItem onClick={() => { handleCreateFolder(null); setNewMenuAnchorEl(null); }}>
                                                    <ListItemIcon><CreateNewFolderIcon fontSize="small" /></ListItemIcon>
                                                    <ListItemText>תיקייה חדשה</ListItemText>
                                                </MenuItem>
                                            </Menu>
                                        </Box>
                                    )}
                                </Box>

                                <Box sx={{ flex: 1, overflowY: 'auto', p: 1 }}>
                                    {searchTerm.trim() ? (
                                        <List>
                                            {filteredArticles.map(article => (
                                                <KBTreeItem
                                                    key={article.id}
                                                    item={article}
                                                    type="article"
                                                    selected={selectedArticle?.id === article.id}
                                                    onSelect={handleSelectArticle}
                                                    isMobile={isMobile}
                                                    setMobileSidebarOpen={setMobileSidebarOpen}
                                                    canEdit={canEdit}
                                                />
                                            ))}
                                        </List>
                                    ) : (
                                        <DndContext 
                                            sensors={sensors} 
                                            collisionDetection={closestCorners} 
                                            onDragEnd={handleDragEnd}
                                        >
                                            <SortableContext 
                                                items={sortableItemIds} 
                                                strategy={verticalListSortingStrategy}
                                            >
                                                {/* Pinned Zone */}
                                                {(articles.some(a => a.is_pinned) || folders.some(f => f.is_pinned)) && (
                                                    <>
                                                        <Typography variant="overline" sx={{ px: 2, mt: 2, display: 'block', color: 'secondary.main', fontWeight: 700 }}>
                                                            מוצמדים
                                                        </Typography>
                                                        {renderKBTree(null, true)}
                                                        <Divider sx={{ my: 1, mx: 2 }} />
                                                    </>
                                                )}

                                                {/* Regular Zone */}
                                                <Typography variant="overline" sx={{ px: 2, mt: 1, display: 'block', color: 'text.secondary', fontWeight: 700 }}>
                                                    מאגר מידע
                                                </Typography>
                                                {renderKBTree(null, false)}
                                            </SortableContext>
                                        </DndContext>
                                    )}
                                </Box>
                            </Box>
                        </Paper>
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Main Content Area */}
            <MotionBox
                flex={1}
                display="flex"
                flexDirection="column"
                className="glass-panel"
                sx={{
                    bgcolor: 'background.paper',
                    borderRadius: isMobile ? 0 : (mobileSidebarOpen ? 0 : '0 12px 12px 0'),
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
                        <Box sx={{ position: 'absolute', top: 10, right: 10, zIndex: 100 }}>
                            <IconButton
                                onClick={() => setMobileSidebarOpen(true)}
                                className="glass-panel allow-read"
                                aria-label="Open article list"
                            >
                                <MenuIcon />
                            </IconButton>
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
                                        {selectedArticle ? 'עריכת מאמר' : 'מאמר חדש'}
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

                            <Box sx={{ minHeight: isMobile ? 300 : 400 }}>
                                <ReactQuill
                                    ref={quillRef}
                                    theme="snow"
                                    value={editContent}
                                    onChange={setEditContent}
                                    modules={modules}
                                    style={{ height: isMobile ? '250px' : '350px' }}
                                />
                            </Box>

                                {/* Article Attachments - Only show for existing articles */}
                                {selectedArticle && (
                                    <Box sx={{ mt: 3 }}>
                                        <ArticleAttachments articleId={selectedArticle.id} readOnly={!canEdit} />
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
                                                    {canEdit && (
                                                        <MenuItem onClick={() => { handleTogglePin(); setMobileActionsAnchorEl(null); }}>
                                                            <ListItemIcon><PushPinIcon fontSize="small" color={selectedArticle.is_pinned ? "secondary" : "inherit"} /></ListItemIcon>
                                                            <ListItemText>{selectedArticle.is_pinned ? "ביטול הצמדה" : "הצמדה"}</ListItemText>
                                                        </MenuItem>
                                                    )}
                                                    <MenuItem onClick={() => { handleOpenHistory(); setMobileActionsAnchorEl(null); }}>
                                                        <ListItemIcon><HistoryIcon fontSize="small" /></ListItemIcon>
                                                        <ListItemText>היסטוריה</ListItemText>
                                                    </MenuItem>
                                                    {canEdit && [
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
                                                {canEdit && (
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
                                                {canEdit && (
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
                            {canEdit && (
                                <Button variant="outlined" startIcon={<AddIcon />} onClick={handleCreateNew}>צור מאמר ראשון</Button>
                            )}
                        </Box>
                    )
                    }
                </Box >
            </MotionBox >

            {/* Menus */}

            <Menu anchorEl={exportAnchorEl} open={Boolean(exportAnchorEl)} onClose={() => setExportAnchorEl(null)}>
                <MenuItem onClick={() => handleExportFile('word')} className="allow-read"><DescriptionIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא ל-Word (.docx)</MenuItem>
                <MenuItem onClick={() => handleExportFile('pdf')} className="allow-read"><PictureAsPdfIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא ל-PDF (.pdf)</MenuItem>
                <Divider />
                <MenuItem 
                    onClick={() => {
                        setExportAnchorEl(null);
                        setBatchExportDialogOpen(true);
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
                    <List sx={{ maxHeight: 300, overflow: 'auto', mt: 2, border: 1, borderColor: 'divider', borderRadius: 2 }}>
                        {articles.map(article => (
                            <ListItem key={article.id} disablePadding>
                                <ListItemButton 
                                    className="allow-read"
                                    onClick={() => {
                                    if (selectedForBatch.includes(article.id)) {
                                        setSelectedForBatch(selectedForBatch.filter(id => id !== article.id));
                                    } else {
                                        setSelectedForBatch([...selectedForBatch, article.id]);
                                    }
                                }}>
                                    <Checkbox
                                        className="allow-read"
                                        checked={selectedForBatch.includes(article.id)}
                                        edge="start"
                                    />
                                    <ListItemText primary={article.title} />
                                </ListItemButton>
                            </ListItem>
                        ))}
                    </List>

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

            {/* Hover Preview Popover */}
            <ArticlePreviewPopover 
                articleId={previewArticleId}
                anchorEl={previewAnchorEl}
                onClose={() => { setPreviewAnchorEl(null); setPreviewArticleId(null); }}
            />
        </Box >
    );
};
