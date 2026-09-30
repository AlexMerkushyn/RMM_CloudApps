/**
 * Internal KMS of one zone: the shared tree sidebar (components/KnowledgeBase/KbSidebar.tsx, the same as in
 * the company KB) with folders and articles, and the article view / editor / folder list on the side.
 * Personal zone: every user, own items only. General zone: kms.general (write for changes).
 * `?open=<article id>` opens an article (links copied from the sidebar).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
    Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Paper, TextField, Typography,
} from '@mui/material';
import { DeleteSweep as TrashIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type KBItemOrderUpdate, type KnowledgeArticle, type KnowledgeFolder } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { KbSidebar, type KbReveal } from '../KnowledgeBase/KbSidebar';
import { apiErrorText } from '../../utils/passwords';
import { KmsArticleList } from './KmsArticleList/KmsArticleList';
import { KmsArticleEditor } from './KmsArticleEditor/KmsArticleEditor';
import { KmsArticleView } from './KmsArticleView/KmsArticleView';
import { KmsTrashDialog } from './KmsTrash/KmsTrashDialog';

interface Props {
    zone: 'personal' | 'general';
}

export function KmsLayout({ zone }: Props) {
    const { user } = useAuth();
    const location = useLocation();
    const { enqueueSnackbar } = useSnackbar();
    const canEdit = zone === 'personal' || checkPermission(user, 'kms.general', 'write');

    const [folders, setFolders] = useState<KnowledgeFolder[]>([]);
    const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
    const [loading, setLoading] = useState(true);
    const [reveal, setReveal] = useState<KbReveal | null>(null);
    const [selectedFolderId, setSelectedFolderId] = useState<string | null>(null);
    const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);
    const [isEditing, setIsEditing] = useState<boolean>(false);
    const [isTrashOpen, setIsTrashOpen] = useState(false);
    const [refreshTrigger, setRefreshTrigger] = useState(0);
    const [folderDialog, setFolderDialog] = useState<{ folder: KnowledgeFolder | null; parentId: string | null } | null>(null);
    const [folderName, setFolderName] = useState('');

    const loadTree = useCallback(async () => {
        try {
            const data = await api.getKmsTree(zone);
            setFolders(data.folders);
            setArticles(data.articles);
        } catch {
            enqueueSnackbar('שגיאה בטעינת עץ תיקיות', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [zone, enqueueSnackbar]);

    useEffect(() => {
        setLoading(true);
        setSelectedArticleId(null);
        setSelectedFolderId(null);
        setIsEditing(false);
        loadTree();
    }, [zone, loadTree]);
    const refresh = () => { setRefreshTrigger(n => n + 1); loadTree(); };

    // ?open=<id>
    useEffect(() => {
        const open = new URLSearchParams(location.search).get('open');
        if (open) { setSelectedArticleId(open); setIsEditing(false); }
    }, [location.search]);

    const selectArticle = (id: string) => { setSelectedArticleId(id); setIsEditing(false); };
    const createArticle = (folderId: string | null) => {
        setSelectedFolderId(folderId);
        setSelectedArticleId(null);
        setIsEditing(true);
    };

    const saveFolder = async () => {
        if (!folderDialog || !folderName.trim()) return;
        try {
            if (folderDialog.folder) {
                await api.updateKmsFolder(folderDialog.folder.id, { name: folderName.trim() });
                enqueueSnackbar('התיקייה עודכנה', { variant: 'success' });
            } else {
                const created = await api.createKmsFolder({ name: folderName.trim(), zone, parent_id: folderDialog.parentId });
                enqueueSnackbar('תיקייה חדשה נוצרה', { variant: 'success' });
                setReveal(r => ({ id: created.id, type: 'folder', n: (r?.n ?? 0) + 1 }));
            }
            setFolderDialog(null);
            loadTree();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת תיקייה'), { variant: 'error' });
        }
    };

    const deleteFolder = async (folder: KnowledgeFolder) => {
        const own = articles.filter(a => a.folder_id === folder.id).length;
        const subs = folders.filter(f => f.parent_id === folder.id).length;
        const fate = zone === 'general' ? 'יעברו לסל המחזור' : 'יימחקו לצמיתות';
        const parts = [
            own ? `${own} המאמרים שבתיקייה ${fate}.` : 'אין מאמרים ישירות בתיקייה.',
            subs ? `${subs} תיקיות המשנה יעברו לתיקייה שמעליה, עם המאמרים שלהן.` : '',
        ].filter(Boolean);
        if (!window.confirm(`למחוק את התיקייה «${folder.name}»?\n${parts.join('\n')}`)) return;
        try {
            await api.deleteKmsFolder(folder.id);
            enqueueSnackbar('התיקייה נמחקה', { variant: 'success' });
            if (selectedFolderId === folder.id) setSelectedFolderId(null);
            if (selectedArticleId && articles.find(a => a.id === selectedArticleId)?.folder_id === folder.id) setSelectedArticleId(null);
            refresh();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקת תיקייה'), { variant: 'error' });
        }
    };

    const deleteArticle = async (article: KnowledgeArticle) => {
        const note = zone === 'general' ? ' המאמר יעבור לסל המחזור.' : ' המחיקה סופית.';
        if (!window.confirm(`למחוק את המאמר «${article.title}»?${note}`)) return;
        try {
            await api.deleteKmsArticle(article.id);
            enqueueSnackbar('המאמר נמחק', { variant: 'success' });
            if (selectedArticleId === article.id) setSelectedArticleId(null);
            refresh();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקת מאמר'), { variant: 'error' });
        }
    };

    /** order / parent / pin from the sidebar: applied at once, saved without new versions */
    const reorder = async (updates: KBItemOrderUpdate[], message?: string) => {
        const byId = new Map(updates.map(u => [u.id, u]));
        setFolders(prev => prev.map(f => { const u = byId.get(f.id); return u && u.item_type === 'folder' ? { ...f, order: u.order, parent_id: u.parent_id, is_pinned: !!u.is_pinned } : f; }));
        setArticles(prev => prev.map(a => { const u = byId.get(a.id); return u && u.item_type === 'article' ? { ...a, order: u.order, folder_id: u.parent_id, is_pinned: !!u.is_pinned } : a; }));
        try {
            await api.reorderKmsItems(zone, updates);
            if (message) enqueueSnackbar(message, { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הסדר'), { variant: 'error' });
        } finally {
            loadTree();
        }
    };

    const setFolderColor = async (folder: KnowledgeFolder, color: string | null) => {
        setFolders(prev => prev.map(f => f.id === folder.id ? { ...f, color } : f));
        try {
            await api.updateKmsFolder(folder.id, { color });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הצבע'), { variant: 'error' });
            loadTree();
        }
    };

    return (
        <Box sx={{ display: 'flex', gap: 2, flex: 1, overflow: 'hidden' }}>
            <Paper sx={{ width: 320, flexShrink: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden', borderRadius: 3 }} aria-label="רשימת המאמרים">
                <KbSidebar
                    scopeId={`kms-${zone}-${zone === 'personal' ? user?.id ?? '' : 'all'}`}
                    title={zone === 'personal' ? 'הידע האישי שלי' : 'ידע כללי'}
                    folders={folders}
                    articles={articles}
                    loading={loading}
                    selectedArticleId={isEditing && !selectedArticleId ? null : selectedArticleId}
                    canEdit={canEdit}
                    reveal={reveal}
                    search={(q) => api.searchKmsArticles(zone, q)}
                    articleLink={(a) => `/internal-kms?zone=${zone}&open=${a.id}`}
                    onSelectArticle={(a) => selectArticle(a.id)}
                    onActivateFolder={(f) => { if (!selectedArticleId && !isEditing) setSelectedFolderId(f.id); }}
                    onCreateArticle={createArticle}
                    onCreateFolder={(parentId) => { setFolderName(''); setFolderDialog({ folder: null, parentId }); }}
                    onRenameFolder={(f) => { setFolderName(f.name); setFolderDialog({ folder: f, parentId: f.parent_id ?? null }); }}
                    onDeleteFolder={deleteFolder}
                    onDeleteArticle={deleteArticle}
                    onReorder={reorder}
                    onSetFolderColor={setFolderColor}
                    moreItems={zone === 'general' && canEdit
                        ? [{ key: 'trash', label: 'סל מחזור', icon: <TrashIcon fontSize="small" />, onClick: () => setIsTrashOpen(true) }]
                        : undefined}
                />
            </Paper>

            <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                <Paper sx={{ flex: 1, p: 2, overflowY: 'auto', borderRadius: 3 }}>
                    {isEditing ? (
                        <KmsArticleEditor
                            zone={zone}
                            articleId={selectedArticleId}
                            folderId={selectedFolderId}
                            onSave={(saved) => {
                                setIsEditing(false);
                                if (saved?.id) {
                                    setSelectedArticleId(saved.id);
                                    setReveal(r => ({ id: saved.id, type: 'article', n: (r?.n ?? 0) + 1 }));
                                }
                                refresh();
                            }}
                            onCancel={() => setIsEditing(false)}
                        />
                    ) : selectedArticleId ? (
                        <KmsArticleView
                            key={selectedArticleId}
                            articleId={selectedArticleId}
                            zone={zone}
                            onEdit={() => setIsEditing(true)}
                            onDelete={() => { setSelectedArticleId(null); refresh(); }}
                        />
                    ) : (
                        <>
                            {selectedFolderId && (
                                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                                    <Typography variant="body2" color="text.secondary">
                                        תיקייה: <b>{folders.find(f => f.id === selectedFolderId)?.name}</b>
                                    </Typography>
                                    <Button size="small" onClick={() => setSelectedFolderId(null)}>כל המאמרים</Button>
                                </Box>
                            )}
                            <KmsArticleList
                                zone={zone}
                                folderId={selectedFolderId}
                                refreshTrigger={refreshTrigger}
                                onSelectArticle={selectArticle}
                                onCreateArticle={() => createArticle(selectedFolderId)}
                            />
                        </>
                    )}
                </Paper>
            </Box>

            <Dialog open={!!folderDialog} onClose={() => setFolderDialog(null)} maxWidth="xs" fullWidth PaperProps={{ sx: { borderRadius: 3 } }}>
                <DialogTitle sx={{ fontWeight: 700 }}>{folderDialog?.folder ? 'שינוי שם התיקייה' : 'תיקייה חדשה'}</DialogTitle>
                <DialogContent>
                    {folderDialog && !folderDialog.folder && folderDialog.parentId && (
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                            בתוך: {folders.find(f => f.id === folderDialog.parentId)?.name}
                        </Typography>
                    )}
                    <TextField autoFocus margin="dense" label="שם התיקייה" fullWidth value={folderName}
                        onChange={(e) => setFolderName(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') saveFolder(); }} />
                </DialogContent>
                <DialogActions sx={{ p: 2, pt: 0 }}>
                    <Button onClick={() => setFolderDialog(null)}>ביטול</Button>
                    <Button onClick={saveFolder} variant="contained" disabled={!folderName.trim()}>שמור</Button>
                </DialogActions>
            </Dialog>

            <KmsTrashDialog open={isTrashOpen} onClose={() => { setIsTrashOpen(false); refresh(); }} />
        </Box>
    );
}
