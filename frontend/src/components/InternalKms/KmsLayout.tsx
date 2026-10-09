/**
 * One zone of «מאגר מידע פנימי» (docs/INTERNAL_KMS.md): the shared tree sidebar (components/KnowledgeBase/KbSidebar.tsx,
 * the same as in the company KB) and, beside it, the zone's start page (KmsHome), an article (KmsArticleView) or the
 * editor. Personal zone: every user, own items only; general: kms.general (write for changes). Both zones have a trash.
 * `?open=<id>` opens an article (links copied from the sidebar, e-mails). On a phone the sidebar is a drawer.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
    Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Drawer, Paper, TextField, Typography, useMediaQuery, useTheme,
} from '@mui/material';
import { DeleteSweep as TrashIcon, ListAlt as ListIcon, Outbox as RequestsIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type KBItemOrderUpdate, type KnowledgeArticle, type KnowledgeFolder } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { KbSidebar, type KbReveal } from '../KnowledgeBase/KbSidebar';
import { apiErrorText } from '../../utils/passwords';
import type { KmsArticle, KmsArticleShort, KmsFolder, KmsZone } from '../../types/kms';
import { KmsArticleEditor } from './KmsArticleEditor/KmsArticleEditor';
import { KmsArticleView } from './KmsArticleView/KmsArticleView';
import { KmsTrashDialog } from './KmsTrash/KmsTrashDialog';
import { KmsHome } from './KmsHome';
import { KmsPromotions } from './KmsPromotions';

// the shared sidebar speaks the company KB types; the KMS rows have the same tree fields
const asKbArticles = (a: KmsArticleShort[]) => a as unknown as KnowledgeArticle[];
const asKbFolders = (f: KmsFolder[]) => f as unknown as KnowledgeFolder[];

interface Props {
    zone: KmsZone;
    onCountsChanged: () => void;
    onOpen: (id: string, zone: KmsZone) => void;
}

export function KmsLayout({ zone, onCountsChanged, onOpen }: Props) {
    const { user } = useAuth();
    const location = useLocation();
    const theme = useTheme();
    const narrow = useMediaQuery(theme.breakpoints.down('md'));
    const { enqueueSnackbar } = useSnackbar();
    const canEdit = zone === 'personal' || checkPermission(user, 'kms.general', 'write');

    const [folders, setFolders] = useState<KmsFolder[]>([]);
    const [articles, setArticles] = useState<KmsArticleShort[]>([]);
    const [favorites, setFavorites] = useState<KmsArticleShort[]>([]);
    const [toConfirm, setToConfirm] = useState<KmsArticleShort[]>([]);
    const [loading, setLoading] = useState(true);
    const [reveal, setReveal] = useState<KbReveal | null>(null);
    const [folderId, setFolderId] = useState<string | null>(null);
    const [articleId, setArticleId] = useState<string | null>(null);
    const [editing, setEditing] = useState(false);
    const [trash, setTrash] = useState(false);
    const [mine, setMine] = useState(false);
    const [drawer, setDrawer] = useState(false);
    const [viewKey, setViewKey] = useState(0);
    const [folderDialog, setFolderDialog] = useState<{ folder: KmsFolder | null; parentId: string | null } | null>(null);
    const [folderName, setFolderName] = useState('');

    const loadTree = useCallback(async () => {
        try {
            const [tree, favs, confirm] = await Promise.all([api.getKmsTree(zone), api.getKmsFavorites(), zone === 'general' ? api.getKmsMyConfirmations() : Promise.resolve([])]);
            setFolders(tree.folders); setArticles(tree.articles); setFavorites(favs); setToConfirm(confirm);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת המאגר'), { variant: 'error' });
        } finally { setLoading(false); }
    }, [zone, enqueueSnackbar]);

    useEffect(() => { setLoading(true); setArticleId(null); setFolderId(null); setEditing(false); loadTree(); }, [zone, loadTree]);
    const refresh = () => { loadTree(); onCountsChanged(); };

    useEffect(() => {            // ?open=<id>
        const open = new URLSearchParams(location.search).get('open');
        if (open) { setArticleId(open); setEditing(false); }
    }, [location.search]);

    const select = (id: string) => { setArticleId(id); setEditing(false); setDrawer(false); };
    const create = (fid: string | null) => { setFolderId(fid); setArticleId(null); setEditing(true); setDrawer(false); };

    const saveFolder = async () => {
        if (!folderDialog || !folderName.trim()) return;
        try {
            if (folderDialog.folder) await api.updateKmsFolder(folderDialog.folder.id, { name: folderName.trim() });
            else {
                const created = await api.createKmsFolder({ name: folderName.trim(), zone, parent_id: folderDialog.parentId });
                setReveal(r => ({ id: created.id, type: 'folder', n: (r?.n ?? 0) + 1 }));
            }
            setFolderDialog(null);
            loadTree();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת התיקייה'), { variant: 'error' }); }
    };
    const deleteFolder = async (folder: KnowledgeFolder) => {
        const own = articles.filter(a => a.folder_id === folder.id).length;
        const subs = folders.filter(f => f.parent_id === folder.id).length;
        const parts = [own ? `${own} המאמרים שבתיקייה יעברו לסל המחזור (אפשר לשחזר 30 יום).` : 'אין מאמרים ישירות בתיקייה.',
            subs ? `${subs} תיקיות המשנה יעברו לתיקייה שמעליה, עם המאמרים שלהן.` : ''].filter(Boolean);
        if (!window.confirm(`למחוק את התיקייה «${folder.name}»?\n${parts.join('\n')}`)) return;
        try {
            await api.deleteKmsFolder(folder.id);
            enqueueSnackbar('התיקייה נמחקה', { variant: 'success' });
            if (folderId === folder.id) setFolderId(null);
            refresh();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקת התיקייה'), { variant: 'error' }); }
    };
    /** the one delete flow (sidebar and article view): to the trash of the zone */
    const deleteArticle = async (a: { id: string; title: string }) => {
        if (!window.confirm(`להעביר את «${a.title}» לסל המחזור? אפשר לשחזר 30 יום.`)) return;
        try {
            await api.deleteKmsArticle(a.id);
            enqueueSnackbar('הועבר לסל המחזור', { variant: 'success' });
            if (articleId === a.id) setArticleId(null);
            refresh();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקה'), { variant: 'error' }); }
    };
    const reorder = async (updates: KBItemOrderUpdate[], message?: string) => {
        const byId = new Map(updates.map(u => [u.id, u]));
        setFolders(prev => prev.map(f => { const u = byId.get(f.id); return u && u.item_type === 'folder' ? { ...f, order: u.order, parent_id: u.parent_id, is_pinned: !!u.is_pinned } : f; }));
        setArticles(prev => prev.map(a => { const u = byId.get(a.id); return u && u.item_type === 'article' ? { ...a, order: u.order, folder_id: u.parent_id, is_pinned: !!u.is_pinned } : a; }));
        try { await api.reorderKmsItems(zone, updates); if (message) enqueueSnackbar(message, { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הסדר'), { variant: 'error' }); }
        finally { loadTree(); }
    };
    const setFolderColor = async (folder: KnowledgeFolder, color: string | null) => {
        setFolders(prev => prev.map(f => f.id === folder.id ? { ...f, color } : f));
        try { await api.updateKmsFolder(folder.id, { color }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הצבע'), { variant: 'error' }); loadTree(); }
    };

    const more = [
        ...(canEdit ? [{ key: 'trash', label: 'סל המחזור', icon: <TrashIcon fontSize="small" />, onClick: () => setTrash(true) }] : []),
        ...(zone === 'personal' ? [{ key: 'mine', label: 'הבקשות שלי לאזור הכללי', icon: <RequestsIcon fontSize="small" />, onClick: () => setMine(true) }] : []),
    ];
    const sidebar = (
        <KbSidebar
            scopeId={`kms-${zone}-${zone === 'personal' ? user?.id ?? '' : 'all'}`}
            title={zone === 'personal' ? 'הידע האישי שלי' : 'הידע הכללי'}
            folders={asKbFolders(folders)}
            articles={asKbArticles(articles)}
            loading={loading}
            selectedArticleId={editing && !articleId ? null : articleId}
            canEdit={canEdit}
            reveal={reveal}
            search={async (q) => asKbArticles(await api.searchKmsArticles(zone, q))}
            articleLink={(a) => `/internal-kms?zone=${zone}&open=${a.id}`}
            onSelectArticle={(a) => select(a.id)}
            onActivateFolder={(f) => { setFolderId(f.id); setArticleId(null); setEditing(false); }}
            onCreateArticle={create}
            onCreateFolder={(parentId) => { setFolderName(''); setFolderDialog({ folder: null, parentId }); }}
            onRenameFolder={(f) => { setFolderName(f.name); setFolderDialog({ folder: f as unknown as KmsFolder, parentId: f.parent_id ?? null }); }}
            onDeleteFolder={deleteFolder}
            onDeleteArticle={deleteArticle}
            onReorder={reorder}
            onSetFolderColor={setFolderColor}
            onHide={narrow ? () => setDrawer(false) : undefined}
            hideLabel="סגירה"
            moreItems={more.length ? more : undefined}
        />
    );

    return (
        <Box sx={{ display: 'flex', gap: 2, flex: 1, minHeight: 0 }}>
            {narrow ? (
                <Drawer anchor="right" open={drawer} onClose={() => setDrawer(false)} PaperProps={{ sx: { width: '88vw', maxWidth: 360 } }}>{sidebar}</Drawer>
            ) : (
                <Paper sx={{ width: 320, flexShrink: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden', borderRadius: 3 }} aria-label="רשימת המאמרים">{sidebar}</Paper>
            )}
            <Paper sx={{ flex: 1, p: { xs: 1.5, md: 2.5 }, overflowY: 'auto', borderRadius: 3, minWidth: 0 }}>
                {narrow && <Button startIcon={<ListIcon />} onClick={() => setDrawer(true)} sx={{ mb: 1 }} data-testid="kms-open-list">רשימת המאמרים</Button>}
                {editing ? (
                    <KmsArticleEditor zone={zone} articleId={articleId} folderId={folderId} folders={folders}
                        onSave={(saved) => {
                            setEditing(false);
                            if (saved?.id) { setArticleId(saved.id); setReveal(r => ({ id: saved.id, type: 'article', n: (r?.n ?? 0) + 1 })); }
                            setViewKey(k => k + 1);
                            refresh();
                        }}
                        onCancel={() => setEditing(false)} />
                ) : articleId ? (
                    <KmsArticleView key={`${articleId}-${viewKey}`} articleId={articleId} onEdit={() => setEditing(true)}
                        onDelete={(a: KmsArticle) => deleteArticle(a)} onOpen={onOpen} onChanged={refresh} />
                ) : (
                    <KmsHome zone={zone} articles={articles} folders={folders} folderId={folderId} favorites={favorites} toConfirm={toConfirm}
                        canEdit={canEdit} onSelect={select} onCreate={() => create(folderId)} onClearFolder={() => setFolderId(null)} />
                )}
            </Paper>

            <Dialog open={!!folderDialog} onClose={() => setFolderDialog(null)} maxWidth="xs" fullWidth PaperProps={{ sx: { borderRadius: 3 } }}>
                <DialogTitle sx={{ fontWeight: 700 }}>{folderDialog?.folder ? 'שינוי שם התיקייה' : 'תיקייה חדשה'}</DialogTitle>
                <DialogContent>
                    {folderDialog && !folderDialog.folder && folderDialog.parentId && (
                        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>בתוך: {folders.find(f => f.id === folderDialog.parentId)?.name}</Typography>
                    )}
                    <TextField autoFocus margin="dense" label="שם התיקייה" fullWidth value={folderName}
                        onChange={(e) => setFolderName(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') saveFolder(); }} />
                </DialogContent>
                <DialogActions sx={{ p: 2, pt: 0 }}>
                    <Button onClick={() => setFolderDialog(null)}>ביטול</Button>
                    <Button onClick={saveFolder} variant="contained" disabled={!folderName.trim()}>שמירה</Button>
                </DialogActions>
            </Dialog>
            <KmsTrashDialog open={trash} zone={zone} onClose={(changed) => { setTrash(false); if (changed) refresh(); }} />
            <Dialog open={mine} onClose={() => setMine(false)} maxWidth="md" fullWidth>
                <DialogTitle>הבקשות שלי להעברה לאזור הכללי</DialogTitle>
                <DialogContent dividers><KmsPromotions mine onOpen={(id, z) => { setMine(false); onOpen(id, z); }} /></DialogContent>
                <DialogActions><Button onClick={() => { setMine(false); refresh(); }}>סגירה</Button></DialogActions>
            </Dialog>
        </Box>
    );
}
