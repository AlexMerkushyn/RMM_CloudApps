import React, { useEffect, useState, useMemo, useRef } from 'react';
import { useLocation } from 'react-router-dom';
import ReactQuill, { Quill } from 'react-quill-new';
import 'react-quill-new/dist/quill.snow.css';
import { Box, Typography, Button, Paper, List, ListItemButton, ListItemText, Divider, TextField, Chip, IconButton } from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import DeleteIcon from '@mui/icons-material/Delete';
import EditIcon from '@mui/icons-material/Edit';
import SaveIcon from '@mui/icons-material/Save';
import { api, KnowledgeArticle, Company } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';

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

export const KnowledgeBasePage = ({ company }: KnowledgeBasePageProps) => {
    const { enqueueSnackbar } = useSnackbar();
    const location = useLocation();
    const { user } = useAuth();
    const canEdit = user?.role === 'admin' || user?.role === 'technician';

    const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
    const [selectedArticle, setSelectedArticle] = useState<KnowledgeArticle | null>(null);
    const [isEditing, setIsEditing] = useState(false);

    // Editor State
    const [editTitle, setEditTitle] = useState('');
    const [editContent, setEditContent] = useState('');
    const [editTags, setEditTags] = useState<string[]>([]);
    const [newTag, setNewTag] = useState('');

    const quillRef = useRef<ReactQuill>(null);

    useEffect(() => {
        if (company) {
            loadArticles();
        }
    }, [company]);

    // ... (keep useEffects for deep linking and copy buttons)

    // Handle URL query params for deep linking (e.g. from Global Search)
    useEffect(() => {
        const params = new URLSearchParams(location.search);
        const openId = params.get('open');

        if (openId && articles.length > 0) {
            const target = articles.find(a => a.id === openId);
            // Select if found and not already selected
            if (target && target.id !== selectedArticle?.id) {
                setSelectedArticle(target);
                setIsEditing(false);
            }
        }
    }, [location.search, articles, selectedArticle]);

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
                    tags: editTags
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
        } catch (e) {
            console.error(e);
            enqueueSnackbar("שגיאה בשמירה", { variant: 'error' });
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
        keyboard: {
            bindings: QuillBetterTable.keyboardBindings
        },
        toolbar: {
            container: [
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
    }), []);



    return (
        <Box display="flex" height="100%" overflow="hidden">
            {/* Article List Sidebar */}
            <Paper elevation={1} sx={{ width: 300, display: 'flex', flexDirection: 'column', borderRight: 1, borderColor: 'divider', borderRadius: 0 }}>
                <Box p={2} borderBottom={1} borderColor="divider">
                    {canEdit && (
                        <Button variant="contained" startIcon={<AddIcon />} fullWidth onClick={handleCreateNew}>
                            מאמר חדש
                        </Button>
                    )}
                </Box>
                <List sx={{ overflow: 'auto', flex: 1 }}>
                    {articles.map(article => (
                        <ListItemButton
                            key={article.id}
                            selected={selectedArticle?.id === article.id}
                            onClick={() => handleSelectArticle(article)}
                        >
                            <ListItemText
                                primary={article.title}
                                secondary={new Date(article.created_at).toLocaleDateString()}
                                primaryTypographyProps={{ sx: { fontWeight: selectedArticle?.id === article.id ? 'bold' : 'normal' } }}
                            />
                        </ListItemButton>
                    ))}
                    {articles.length === 0 && (
                        <Box p={2} textAlign="center">
                            <Typography variant="body2" color="textSecondary">אין מאמרים</Typography>
                        </Box>
                    )}
                </List>
            </Paper>

            {/* Main Content Area */}
            <Box flex={1} display="flex" flexDirection="column" p={3} overflow="auto">
                {isEditing ? (
                    <Box display="flex" flexDirection="column" gap={2} height="100%">
                        <Box display="flex" alignItems="center" gap={2}>
                            <IconButton onClick={() => setIsEditing(false)}>
                                <ArrowBackIcon />
                            </IconButton>
                            <Typography variant="h6">{selectedArticle ? 'עריכת מאמר' : 'מאמר חדש'}</Typography>
                            <Box flexGrow={1} />
                            {canEdit && (
                                <Button variant="contained" startIcon={<SaveIcon />} onClick={handleSave}>
                                    שמור
                                </Button>
                            )}
                        </Box>

                        <TextField
                            label="כותרת"
                            fullWidth
                            value={editTitle}
                            onChange={e => setEditTitle(e.target.value)}
                        />

                        <Box display="flex" alignItems="center" gap={1}>
                            <TextField
                                label="הוסף תגית"
                                size="small"
                                value={newTag}
                                onChange={e => setNewTag(e.target.value)}
                                onKeyDown={e => {
                                    if (e.key === 'Enter' && newTag) {
                                        setEditTags([...editTags, newTag]);
                                        setNewTag('');
                                    }
                                }}
                            />
                            <Button onClick={() => {
                                if (newTag) {
                                    setEditTags([...editTags, newTag]);
                                    setNewTag('');
                                }
                            }}>הוסף</Button>
                            <Box display="flex" gap={0.5} flexWrap="wrap">
                                {editTags.map((tag, idx) => (
                                    <Chip key={idx} label={tag} onDelete={() => setEditTags(editTags.filter((_, i) => i !== idx))} />
                                ))}
                            </Box>
                        </Box>

                        <Box flex={1} sx={{ '& .quill': { height: '100%', display: 'flex', flexDirection: 'column' }, '& .ql-container': { flex: 1, overflow: 'auto' } }}>
                            <ReactQuill
                                ref={quillRef}
                                theme="snow"
                                value={editContent}
                                onChange={setEditContent}
                                modules={modules}
                                style={{ height: 'calc(100% - 42px)' }}
                            />
                        </Box>
                    </Box>
                ) : selectedArticle ? (
                    <Box>
                        <Box display="flex" alignItems="center" mb={2}>
                            <Typography variant="h4" sx={{ flexGrow: 1 }}>{selectedArticle.title}</Typography>
                            {canEdit && (
                                <>
                                    <Button startIcon={<EditIcon />} onClick={handleEditCurrent}>
                                        ערוך
                                    </Button>
                                    <IconButton color="error" onClick={handleDelete}>
                                        <DeleteIcon />
                                    </IconButton>
                                </>
                            )}
                        </Box>
                        <Box mb={2} display="flex" gap={1}>
                            {selectedArticle.tags?.map((tag, idx) => (
                                <Chip key={idx} label={tag} size="small" />
                            ))}
                        </Box>
                        <Divider sx={{ mb: 2 }} />
                        <div className="article-content" dangerouslySetInnerHTML={{ __html: selectedArticle.content }} />
                    </Box>
                ) : (
                    <Box display="flex" alignItems="center" justifyContent="center" height="100%">
                        <Typography variant="h6" color="textSecondary">בחר מאמר לצפייה או צור חדש</Typography>
                    </Box>
                )}
            </Box>
        </Box>
    );
};

// Add this useEffect inside the component (need to find the right place, so sticking to replace approach might be tricky for insertion, using view first to be safe, but I will try to use the hook I see typically at top)
