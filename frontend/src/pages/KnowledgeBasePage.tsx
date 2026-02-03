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
    Toc as TocIcon
} from '@mui/icons-material';
import { motion, AnimatePresence } from 'framer-motion';
import { api, KnowledgeArticle, Company, ArticleVersion, ArticleVersionList } from '../api/client';
import ReactDiffViewer from 'react-diff-viewer';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { SmartArticleRenderer } from '../components/SmartArticleRenderer';
import { ArticleTableOfContents } from '../components/ArticleTableOfContents';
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

export const KnowledgeBasePage = ({ company }: KnowledgeBasePageProps) => {
    const { enqueueSnackbar } = useSnackbar();
    const location = useLocation();
    const { user } = useAuth();
    const canEdit = user?.role === 'admin' || user?.role === 'technician';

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
            if (searchTerm.trim().length > 2) {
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
                    button.className = 'copy-code-btn';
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
            setArticles(data);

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
                setArticles(prev => prev.map(a => a.id === updated.id ? updated : a));
                setSelectedArticle(updated);
                enqueueSnackbar("מאמר עודכן", { variant: 'success' });
            } else {
                // Create
                const created = await api.createArticle(company.id, {
                    title: editTitle,
                    content: editContent,
                    tags: editTags
                });
                setArticles([created, ...articles]);
                setSelectedArticle(created);
                enqueueSnackbar("מאמר נוצר", { variant: 'success' });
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

    const handleImportFile = async (format: 'word' | 'pdf') => {
        setImportAnchorEl(null);
        if (!company) return;

        const input = document.createElement('input');
        input.type = 'file';
        input.accept = format === 'word' ? '.docx' : '.pdf';
        input.onchange = async (e) => {
            const file = (e.target as HTMLInputElement).files?.[0];
            if (file) {
                try {
                    enqueueSnackbar("מייבא מאמר...", { variant: 'info' });
                    const imported = await api.importArticle(company.id, file, format);
                    setArticles([imported, ...articles]);
                    setSelectedArticle(imported);
                    const msg = imported.images_count
                        ? `מאמר יובא בהצלחה עם ${imported.images_count} תמונות`
                        : "מאמר יובא בהצלחה";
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
                            <Box p={2} borderBottom={1} borderColor="divider">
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
                                            <Tooltip title="ייבוא מאמר">
                                                <IconButton
                                                    onClick={(e) => setImportAnchorEl(e.currentTarget)}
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
                                        <IconButton onClick={() => setMobileSidebarOpen(false)} aria-label="Close sidebar">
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
                                <List sx={{ overflow: 'auto', flex: 1, p: 0 }} component="nav" aria-label="Article list">
                                    {(searchTerm.trim().length > 2 && remoteSearchResults.length > 0 ? remoteSearchResults : filteredArticles).map(article => (
                                        <React.Fragment key={article.id}>
                                            <ListItemButton
                                                selected={selectedArticle?.id === article.id}
                                                onClick={() => {
                                                    handleSelectArticle(article);
                                                    if (isMobile) setMobileSidebarOpen(false);
                                                }}
                                                aria-current={selectedArticle?.id === article.id ? 'page' : undefined}
                                                sx={{
                                                    mx: 1, my: 0.5, borderRadius: 1,
                                                    '&.Mui-selected': {
                                                        bgcolor: 'primary.light',
                                                        color: 'white',
                                                        '&:hover': { bgcolor: 'primary.main' }
                                                    }
                                                }}
                                            >
                                                <ListItemText
                                                    primary={article.title}
                                                    secondary={new Date(article.created_at).toLocaleDateString()}
                                                    primaryTypographyProps={{
                                                        sx: {
                                                            fontWeight: selectedArticle?.id === article.id ? 700 : 400,
                                                            fontSize: '0.9rem'
                                                        }
                                                    }}
                                                    secondaryTypographyProps={{ sx: { fontSize: '0.75rem', color: selectedArticle?.id === article.id ? 'rgba(255,255,255,0.7)' : 'text.disabled' } }}
                                                />
                                            </ListItemButton>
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
                {isMobile && !mobileSidebarOpen && (
                    <Box sx={{ position: 'absolute', top: 10, right: 10, zIndex: 100 }}>
                        <IconButton
                            onClick={() => setMobileSidebarOpen(true)}
                            className="glass-panel"
                            aria-label="Open article list"
                        >
                            <MenuIcon />
                        </IconButton>
                    </Box>
                )}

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
                                    placeholder="מה השתנה בגרסה זו? (למשл: עדכון כתובות השרתים)"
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
                                                >
                                                    <DownloadIcon />
                                                </IconButton>
                                                <Tooltip title="היסטוריית גרסאות">
                                                    <IconButton
                                                        onClick={handleOpenHistory}
                                                        sx={{ border: 1, borderColor: 'divider' }}
                                                        aria-label="Version history"
                                                    >
                                                        <HistoryIcon />
                                                    </IconButton>
                                                </Tooltip>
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
                            </motion.div>
                        </Box>
                    ) : (
                        <Box display="flex" flexDirection="column" alignItems="center" justifyContent="center" height="100%" gap={2}>
                            <motion.div animate={{ rotate: [0, 10, -10, 0] }} transition={{ repeat: Infinity, duration: 4 }}>
                                <DescriptionIcon sx={{ fontSize: 100, color: 'action.disabled' }} />
                            </motion.div>
                            <Typography variant="h6" color="textSecondary">בחר מאמר לצפייה או צור חדש</Typography>
                            <Button variant="outlined" startIcon={<AddIcon />} onClick={handleCreateNew}>צור מאמר ראשון</Button>
                        </Box>
                    )}
                </Box>
            </MotionBox>

            {/* Menus */}
            < Menu anchorEl={importAnchorEl} open={Boolean(importAnchorEl)} onClose={() => setImportAnchorEl(null)}>
                <MenuItem onClick={() => handleImportFile('word')}><DescriptionIcon sx={{ mr: 1, fontSize: 18 }} /> ייבוא מ-Word (.docx)</MenuItem>
                <MenuItem onClick={() => handleImportFile('pdf')}><PictureAsPdfIcon sx={{ mr: 1, fontSize: 18 }} /> ייבוא מ-PDF (.pdf)</MenuItem>
            </Menu >

            <Menu anchorEl={exportAnchorEl} open={Boolean(exportAnchorEl)} onClose={() => setExportAnchorEl(null)}>
                <MenuItem onClick={() => handleExportFile('word')}><DescriptionIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא ל-Word (.docx)</MenuItem>
                <MenuItem onClick={() => handleExportFile('pdf')}><PictureAsPdfIcon sx={{ mr: 1, fontSize: 18 }} /> ייצוא ל-PDF (.pdf)</MenuItem>
                <Divider />
                <MenuItem onClick={() => {
                    setExportAnchorEl(null);
                    setBatchExportDialogOpen(true);
                }}>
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
                        >
                            ייצא ל-Word (ZIP)
                        </Button>
                        <Button
                            variant="outlined"
                            fullWidth
                            startIcon={<PictureAsPdfIcon />}
                            disabled={selectedForBatch.length === 0}
                            onClick={() => handleBatchExportConfirm('pdf')}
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
                    <IconButton onClick={() => setVersionDialogOpen(false)}><CloseIcon /></IconButton>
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
                                        disabled={isRestoring}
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
                                <Typography color="textSecondary">בחר גרסה מהрשימה כדי לצפות בפרטים או להשוות שינויים</Typography>
                            </Box>
                        )}
                    </Box>
                </Box>
            </Dialog>
        </Box >
    );
};

// Add this useEffect inside the component (need to find the right place, so sticking to replace approach might be tricky for insertion, using view first to be safe, but I will try to use the hook I see typically at top)
