import React, { useEffect, useState, useMemo, useRef, lazy, Suspense } from 'react';
import { useLocation } from 'react-router-dom';
import ReactQuill, { Quill } from 'react-quill-new';
import 'react-quill-new/dist/quill.snow.css';
import {
    Box, Typography, Button, Paper, List, ListItemButton, ListItemText,
    Divider, TextField, Chip, IconButton, useTheme, useMediaQuery,
    Menu, MenuItem, Tooltip, Dialog, DialogTitle, Checkbox, ListItem,
    CircularProgress, Fade, Collapse, ListItemIcon, Fab, Drawer
} from '@mui/material';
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
    Close as CloseIcon,
    Menu as MenuIcon,
    Toc as TocIcon,
    PushPin as PushPinIcon,
    AttachFile as AttachFileIcon
} from '@mui/icons-material';
import { motion, AnimatePresence } from 'framer-motion';
import {
    DndContext,
    closestCenter,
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
import { api, KnowledgeArticle, Company, ArticleVersion, ArticleVersionList } from '../api/client';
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

const SortableArticleItem = ({ article, selected, onSelect, isMobile, setMobileSidebarOpen, canEdit }: any) => {
    // If user cannot edit, don't even use the useSortable hook
    const sortable = useSortable({ 
        id: article.id, 
        disabled: !canEdit 
    });

    const {
        attributes,
        listeners,
        setNodeRef,
        transform,
        transition,
    } = sortable;

    const style = {
        transform: CSS.Transform.toString(transform),
        transition,
        cursor: 'pointer'
    };

    const itemContent = (
        <ListItemButton
            className="allow-read"
            {...(canEdit ? listeners : {})}
            selected={selected}
            onClick={() => {
                onSelect(article);
                if (isMobile) setMobileSidebarOpen(false);
            }}
            sx={{
                mx: 1, my: 0.5, borderRadius: 1,
                bgcolor: article.is_pinned ? 'rgba(255, 247, 64, 0.1)' : 'transparent',
                border: article.is_pinned ? '1px dashed rgba(0,0,0,0.1)' : 'none',
                cursor: 'pointer !important',
                '&.Mui-selected': {
                    bgcolor: 'primary.main',
                    color: 'white',
                    '&:hover': { bgcolor: 'primary.dark' },
                    '& .MuiListItemText-secondary': { color: 'rgba(255,255,255,0.7)' }
                },
                '&:hover': {
                    bgcolor: selected ? 'primary.main' : 'action.hover'
                }
            }}
        >
            <ListItemText
                primary={
                    <Box display="flex" alignItems="center" gap={1}>
                        <Typography sx={{ 
                            fontWeight: selected ? 700 : 500, 
                            fontSize: '0.9rem', 
                            color: selected ? 'inherit' : 'text.primary'
                        }}>
                            {article.title}
                        </Typography>
                        {article.is_pinned && <PushPinIcon fontSize="small" sx={{ color: selected ? 'white' : 'secondary.main', transform: 'rotate(45deg)', fontSize: '0.8rem' }} />}
                        {article.attachments_count > 0 && <AttachFileIcon fontSize="small" sx={{ color: selected ? 'white' : 'text.secondary', fontSize: '0.8rem', transform: 'rotate(45deg)' }} />}
                    </Box>
                }
                secondary={new Date(article.created_at).toLocaleDateString('he-IL')}
                secondaryTypographyProps={{ 
                    sx: { 
                        fontSize: '0.7rem', 
                        color: selected ? 'rgba(255,255,255,0.7)' : 'text.secondary' 
                    } 
                }}
            />
        </ListItemButton>
    );

    if (!canEdit) {
        return <Box sx={{ width: '100%', cursor: 'pointer' }}>{itemContent}</Box>;
    }

    return (
        <div ref={setNodeRef} style={style} {...attributes}>
            {itemContent}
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
    const [selectedArticle, setSelectedArticle] = useState<KnowledgeArticle | null>(null);
    const [isEditing, setIsEditing] = useState(false);
    const [searchTerm, setSearchTerm] = useState('');
    const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

    // Editor State
    const [editTitle, setEditTitle] = useState('');
    const [editContent, setEditContent] = useState('');
    const [editTags, setEditTags] = useState<string[]>([]);
    const [newTag, setNewTag] = useState('');
    const [changeSummary, setChangeSummary] = useState('');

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

    // ... (keep useEffects for deep linking and copy buttons)

    // Handle URL query params for deep linking (e.g. from Global Search)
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
    }, [location.search, articles]);

    const sensors = useSensors(
        useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
        useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
    );

    const handleDragEnd = async (event: DragEndEvent) => {
        const { active, over } = event;
        if (over && active.id !== over.id) {
            const activeArticle = articles.find(a => a.id === active.id);
            const overArticle = articles.find(a => a.id === over.id);

            if (!activeArticle || !overArticle) return;

            // Restriction: Can only move within the same group (pinned or unpinned)
            if (activeArticle.is_pinned !== overArticle.is_pinned) {
                enqueueSnackbar(activeArticle.is_pinned ? "ניתן להזיז מאמרים נעוצים רק בתוך קבוצת הנעוצים" : "ניתן להזיז מאמרים רגילים רק בתוך קבוצת המאמרים הרגילה", { variant: 'info' });
                return;
            }

            const oldIndex = articles.findIndex(a => a.id === active.id);
            const newIndex = articles.findIndex(a => a.id === over.id);

            const newArticles = arrayMove(articles, oldIndex, newIndex);

            // Re-assign order based on new positions to ensure global absolute order
            const updatedArticles = newArticles.map((a, i) => ({ ...a, order: i }));
            setArticles(updatedArticles); // Optimistic update

            try {
                if (company) {
                    const updates = updatedArticles.map((a, i) => ({ article_id: a.id, order: i }));
                    await api.reorderArticles(company.id, updates);
                }
            } catch (err) {
                console.error("Failed to reorder", err);
                enqueueSnackbar("שגיאה בשמירת סדר המאמרים", { variant: 'error' });
                // Revert or reload? Maybe just reload for safety if it fails
                loadArticles();
            }
        }
    };

    // Handle Code Block Copy Buttons
    useEffect(() => {
        if (!isEditing && selectedArticle) {
            // Small timeout to ensure DOM is ready
            const timer = setTimeout(() => {
                const codeBlocks = document.querySelectorAll('.article-content pre');
                codeBlocks.forEach((block) => {
                    // Check if button already exists
                    if (block.querySelector('.copy-code-btn')) return;

                    const button = document.createElement('button');
                    button.className = 'copy-code-btn allow-read';
                    button.innerText = 'Copy';
                    button.onclick = async () => {
                        try {
                            const code = block.querySelector('code')?.innerText || (block as HTMLElement).innerText;
                            // Safe copy: clone, remove button, get text
                            const clone = block.cloneNode(true) as HTMLElement;
                            const btn = clone.querySelector('.copy-code-btn');
                            if (btn) btn.remove();
                            const textToCopy = clone.innerText;

                            await navigator.clipboard.writeText(textToCopy);
                            button.innerText = 'Copied!';
                            setTimeout(() => button.innerText = 'Copy', 2000);
                        } catch (err) {
                            console.error('Failed to copy', err);
                        }
                    };
                    block.appendChild(button);
                });
            }, 100);
            return () => clearTimeout(timer);
        }
    }, [selectedArticle, isEditing]);


    const loadArticles = async () => {
        if (!company) return;
        try {
            const data = await api.getArticles(company.id);
            setArticles(sortArticles(data));

            // Check for auto-open param
            const params = new URLSearchParams(location.search);
            const openId = params.get('open');
            if (openId) {
                const target = data.find(a => a.id === openId);
                if (target) {
                    setSelectedArticle(target);
                }
            }
        } catch (e) {
            console.error(e);
            enqueueSnackbar("שגיאה בטעינת מאמרים", { variant: 'error' });
        }
    };

    const handleSelectArticle = (article: KnowledgeArticle) => {
        setSelectedArticle(article);
        setIsEditing(false);
    };

    const handleCreateNew = () => {
        setSelectedArticle(null);
        setEditTitle('');
        setEditContent('');
        setEditTags([]);
        setIsEditing(true);
    };

    const handleEditCurrent = () => {
        if (selectedArticle) {
            setEditTitle(selectedArticle.title);
            setEditContent(selectedArticle.content || '');
            setEditTags(selectedArticle.tags || []);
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
                // Update
                const updated = await api.updateArticle(company.id, selectedArticle.id, {
                    title: editTitle,
                    content: editContent,
                    tags: editTags,
                    change_summary: changeSummary || "עריכת תוכן"
                });
                setArticles(prev => sortArticles(prev.map(a => a.id === updated.id ? updated : a)));
                setSelectedArticle(updated);
                enqueueSnackbar("מאמר עודכן", { variant: 'success' });
            } else {
                // Create - Add to the very end
                const created = await api.createArticle(company.id, {
                    title: editTitle,
                    content: editContent,
                    tags: editTags,
                    order: articles.length // Add to end
                });
                const newArticles = [...articles, created];
                // We don't really need sortArticles here if we force order, but it helps maintain consistency
                setArticles(sortArticles(newArticles));
                setSelectedArticle(created);
                enqueueSnackbar("מאמר נוצר", { variant: 'success' });

                // Optional: Persist order for everyone
                const updates = sortArticles(newArticles).map((a, i) => ({ article_id: a.id, order: i }));
                await api.reorderArticles(company.id, updates);
            }
            setIsEditing(false);
            setChangeSummary('');
        } catch (e) {
            console.error(e);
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

    const handleTogglePin = async () => {
        if (!company || !selectedArticle) return;
        try {
            const isNowPinned = !selectedArticle.is_pinned;

            // Refined Logic for order:
            let newArticles = [...articles];
            const currentIndex = newArticles.findIndex(a => a.id === selectedArticle.id);

            // 1. Remove from current position
            const [item] = newArticles.splice(currentIndex, 1);
            item.is_pinned = isNowPinned;

            if (isNowPinned) {
                // Move to after the last pinned article
                const lastPinnedIndex = newArticles.reduce((acc, a, idx) => a.is_pinned ? idx : acc, -1);
                newArticles.splice(lastPinnedIndex + 1, 0, item);
            } else {
                // Move to the very end
                newArticles.push(item);
            }

            // Update order for everyone globally
            const updatedList = newArticles.map((a, i) => ({ ...a, order: i }));
            setArticles(updatedList);

            // Persist to backend
            const updated = await api.updateArticle(company.id, selectedArticle.id, {
                is_pinned: isNowPinned,
                order: updatedList.find(a => a.id === selectedArticle.id)?.order,
                change_summary: isNowPinned ? "הצמדת מאמר" : "ביטול הצמדה"
            });

            const reorderUpdates = updatedList.map((a, i) => ({ article_id: a.id, order: i }));
            await api.reorderArticles(company.id, reorderUpdates);

            setSelectedArticle(updated);
            enqueueSnackbar(updated.is_pinned ? "מאמר הוצמד" : "הצמדה בוטלה", { variant: 'success' });
        } catch (e) {
            console.error(e);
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
                    const msg = imported.images_count
                        ? `מאמר יובא בהצלחה עם ${imported.images_count} תמונות`
                        : "מאמר יובа בהצלחה";
                    enqueueSnackbar(msg, { variant: 'success' });
                } catch (err) {
                    console.error(err);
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
            console.error(err);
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
            console.error(err);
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

    // Table Handler
    const tableHandler = () => {
        const quill = quillRef.current?.getEditor();
        console.log('Quill instance:', quill);
        if (quill) {
            const module = quill.getModule('better-table') as any;
            console.log('Better Table Module:', module);
            if (module) {
                module.insertTable(3, 3);
            } else {
                enqueueSnackbar("Error: Table module not loaded", { variant: 'error' });
            }
        } else {
            console.error('Quill instance not found');
        }
    };

    useEffect(() => {
        console.log('Quill Version:', Quill.version);
    }, []);

    const modules = useMemo(() => ({
        table: false, // Disable native table module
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
                ['table'], // Add table button
                ['clean']
            ],
            handlers: {
                image: imageHandler,
                table: tableHandler
            }
        }
    }), [isMobile, isTablet, fontSizeArr]);



    const filteredArticles = useMemo(() => {
        return articles.filter(a =>
            a.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
            a.tags?.some(tag => tag.toLowerCase().includes(searchTerm.toLowerCase()))
        );
    }, [articles, searchTerm]);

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
                            <Box p={2} borderBottom={1} borderColor="divider" sx={{ flexShrink: 0 }}>
                                <Box display="flex" gap={1} mb={2}>
                                    {canEdit && (
                                        <>
                                            <Button
                                                variant="contained"
                                                startIcon={<AddIcon />}
                                                fullWidth
                                                onClick={handleCreateNew}
                                                sx={{ flex: 1 }}
                                                aria-label="Create new article"
                                            >
                                                חדש
                                            </Button>
                                            <Tooltip title="ייבוא מאמר (Word, PDF, TXT, Excel)">
                                                <IconButton
                                                    onClick={handleImportFile}
                                                    color="primary"
                                                    size="small"
                                                    sx={{ bgcolor: 'action.hover' }}
                                                    aria-label="Import article"
                                                >
                                                    <UploadFileIcon fontSize="small" />
                                                </IconButton>
                                            </Tooltip>
                                            <Tooltip title="ייצוא מרובה (ZIP)">
                                                <IconButton
                                                    onClick={() => {
                                                        setSelectedForBatch(articles.slice(0, 10).map(a => a.id));
                                                        setBatchExportDialogOpen(true);
                                                    }}
                                                    color="secondary"
                                                    size="small"
                                                    sx={{ bgcolor: 'action.hover' }}
                                                    aria-label="Batch export articles"
                                                >
                                                    <FolderZipIcon fontSize="small" />
                                                </IconButton>
                                            </Tooltip>
                                        </>
                                    )}
                                    {isMobile && (
                                        <IconButton onClick={() => setMobileSidebarOpen(false)} aria-label="Close sidebar" className="allow-read">
                                            <CloseIcon />
                                        </IconButton>
                                    )}
                                    <TextField
                                        fullWidth
                                        size="small"
                                        placeholder="חיפוש מאמר..."
                                        value={searchTerm}
                                        onChange={e => setSearchTerm(e.target.value)}
                                        inputProps={{ 'aria-label': 'Search articles' }}
                                        sx={{ bgcolor: 'background.paper', borderRadius: 1 }}
                                    />
                                </Box>
                            </Box>
                            <Box sx={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
                                {canEdit ? (
                                    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
                                        <List sx={{ overflow: 'auto', flex: 1, p: 0 }} component="nav" aria-label="Article list">
                                            <SortableContext items={(searchTerm.trim().length > 2 && remoteSearchResults.length > 0 ? remoteSearchResults : filteredArticles).map(a => a.id)} strategy={verticalListSortingStrategy}>
                                                {(searchTerm.trim().length > 2 && remoteSearchResults.length > 0 ? remoteSearchResults : filteredArticles).map(article => (
                                                    <React.Fragment key={article.id}>
                                                        <SortableArticleItem
                                                            article={article}
                                                            selected={selectedArticle?.id === article.id}
                                                            onSelect={(a: KnowledgeArticle) => handleSelectArticle(a)}
                                                            isMobile={isMobile}
                                                            setMobileSidebarOpen={setMobileSidebarOpen}
                                                            canEdit={canEdit}
                                                        />
                                                        <Divider variant="middle" component="li" />
                                                    </React.Fragment>
                                                ))}
                                            </SortableContext>
                                            {filteredArticles.length === 0 && remoteSearchResults.length === 0 && (
                                                <Box p={4} textAlign="center">
                                                    <Typography variant="body2" color="textSecondary">אין מאמרים תואמים</Typography>
                                                </Box>
                                            )}
                                            {isSearching && (
                                                <Box p={2} textAlign="center" aria-live="polite">
                                                    <CircularProgress size={20} />
                                                </Box>
                                            )}
                                        </List>
                                    </DndContext>
                                ) : (
                                    <List sx={{ overflow: 'auto', flex: 1, p: 0 }} component="nav" aria-label="Article list">
                                        {(searchTerm.trim().length > 2 && remoteSearchResults.length > 0 ? remoteSearchResults : filteredArticles).map(article => (
                                            <React.Fragment key={article.id}>
                                                <SortableArticleItem
                                                    article={article}
                                                    selected={selectedArticle?.id === article.id}
                                                    onSelect={(a: KnowledgeArticle) => handleSelectArticle(a)}
                                                    isMobile={isMobile}
                                                    setMobileSidebarOpen={setMobileSidebarOpen}
                                                    canEdit={canEdit}
                                                />
                                                <Divider variant="middle" component="li" />
                                            </React.Fragment>
                                        ))}
                                        {filteredArticles.length === 0 && remoteSearchResults.length === 0 && (
                                            <Box p={4} textAlign="center">
                                                <Typography variant="body2" color="textSecondary">אין מאמרים תואמים</Typography>
                                            </Box>
                                        )}
                                        {isSearching && (
                                            <Box p={2} textAlign="center" aria-live="polite">
                                                <CircularProgress size={20} />
                                            </Box>
                                        )}
                                    </List>
                                )}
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
                                                            onClick={handleTogglePin}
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
                                <ListItemButton onClick={() => {
                                    if (selectedForBatch.includes(article.id)) {
                                        setSelectedForBatch(selectedForBatch.filter(id => id !== article.id));
                                    } else {
                                        setSelectedForBatch([...selectedForBatch, article.id]);
                                    }
                                }}>
                                    <Checkbox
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
        </Box >
    );
};
