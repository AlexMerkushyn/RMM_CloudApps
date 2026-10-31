/**
 * «ספריית מסמכים» (docs/DOCUMENTS.md): the shared tree sidebar (components/KnowledgeBase/KbSidebar.tsx, the list on the right)
 * and, beside it, the open document (DocView) or its editor (DocEditor). Upload: «ייבוא» in the sidebar menu, the button on the
 * start page, or dragging files onto the list. `?open=<id>` opens a document.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
    Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Drawer, LinearProgress, Paper, TextField, Typography, useMediaQuery, useTheme,
} from '@mui/material';
import { ListAlt as ListIcon, UploadFile as UploadIcon, NoteAdd as AddIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type KBItemOrderUpdate, type KnowledgeArticle, type KnowledgeFolder } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { KbSidebar, type KbReveal } from '../KnowledgeBase/KbSidebar';
import type { DroppedFile } from '../KnowledgeBase/kbImport';
import { apiErrorText } from '../../utils/passwords';
import type { DocFolderRow, DocFull, DocShort } from '../../types/documents';
import { DocEditor } from './DocEditor';
import { DocView } from './DocView';

// the shared sidebar speaks the KB types; the rows have the same tree fields
const asKbArticles = (a: DocShort[]) => a as unknown as KnowledgeArticle[];
const asKbFolders = (f: DocFolderRow[]) => f as unknown as KnowledgeFolder[];

export function DocLayout() {
    const { user } = useAuth();
    const location = useLocation();
    const theme = useTheme();
    const narrow = useMediaQuery(theme.breakpoints.down('md'));
    const { enqueueSnackbar } = useSnackbar();
    const canEdit = checkPermission(user, 'documents', 'write');
    const [folders, setFolders] = useState<DocFolderRow[]>([]);
    const [docs, setDocs] = useState<DocShort[]>([]);
    const [loading, setLoading] = useState(true);
    const [reveal, setReveal] = useState<KbReveal | null>(null);
    const [docId, setDocId] = useState<string | null>(null);
    const [folderId, setFolderId] = useState<string | null>(null);
    const [editing, setEditing] = useState<DocFull | 'new' | null>(null);
    const [drawer, setDrawer] = useState(false);
    const [folderDialog, setFolderDialog] = useState<{ folder: DocFolderRow | null; parentId: string | null } | null>(null);
    const [folderName, setFolderName] = useState('');
    const [upload, setUpload] = useState<{ done: number; total: number; errors: string[] } | null>(null);
    const pick = useRef<HTMLInputElement>(null);
    const pickFolder = useRef<string | null>(null);

    const load = useCallback(async () => {
        try { const t = await api.docTree(); setFolders(t.folders); setDocs(t.articles); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הספרייה'), { variant: 'error' }); }
        finally { setLoading(false); }
    }, [enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { const o = new URLSearchParams(location.search).get('open'); if (o) { setDocId(o); setEditing(null); } }, [location.search]);

    const select = (id: string) => { setDocId(id); setEditing(null); setDrawer(false); };
    const create = (fid: string | null) => { setFolderId(fid); setDocId(null); setEditing('new'); setDrawer(false); };

    const uploadFiles = async (files: File[], fid: string | null) => {
        if (!files.length) return;
        setUpload({ done: 0, total: files.length, errors: [] });
        let last: string | null = null; const errors: string[] = [];
        for (let i = 0; i < files.length; i++) {
            try { const r = await api.docUpload(files[i], fid); last = r.id; }
            catch (e) { errors.push(`${files[i].name}: ${apiErrorText(e, 'ההעלאה נכשלה')}`); }
            setUpload({ done: i + 1, total: files.length, errors: [...errors] });
        }
        await load();
        if (last) { setDocId(last); setEditing(null); setReveal(r => ({ id: last as string, type: 'article', n: (r?.n ?? 0) + 1 })); }
        if (!errors.length) { enqueueSnackbar(files.length > 1 ? `${files.length} קבצים הועלו` : 'הקובץ הועלה', { variant: 'success' }); setUpload(null); }
    };

    const saveFolder = async () => {
        if (!folderDialog || !folderName.trim()) return;
        try {
            if (folderDialog.folder) await api.docFolderUpdate(folderDialog.folder.id, { name: folderName.trim() });
            else { const f = await api.docFolderCreate({ name: folderName.trim(), parent_id: folderDialog.parentId }); setReveal(r => ({ id: f.id, type: 'folder', n: (r?.n ?? 0) + 1 })); }
            setFolderDialog(null); load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת התיקייה'), { variant: 'error' }); }
    };
    const deleteFolder = async (f: KnowledgeFolder) => {
        const own = docs.filter(a => a.folder_id === f.id).length, subs = folders.filter(x => x.parent_id === f.id).length;
        if (!window.confirm(`למחוק את התיקייה «${f.name}»?\n${own || subs ? 'המסמכים ותיקיות המשנה שבה יעברו לתיקייה שמעליה — לא יימחקו.' : 'התיקייה ריקה.'}`)) return;
        try { await api.docFolderDelete(f.id); enqueueSnackbar('התיקייה נמחקה', { variant: 'success' }); load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקת התיקייה'), { variant: 'error' }); }
    };
    const deleteDoc = async (d: { id: string; title: string }) => {
        if (!window.confirm(`למחוק את «${d.title}»? זה סופי — המסמך והקובץ המקורי יימחקו.`)) return;
        try { await api.docDelete(d.id); enqueueSnackbar('המסמך נמחק', { variant: 'success' }); if (docId === d.id) setDocId(null); load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקה'), { variant: 'error' }); }
    };
    const reorder = async (updates: KBItemOrderUpdate[], message?: string) => {
        const by = new Map(updates.map(u => [u.id, u]));
        setFolders(p => p.map(f => { const u = by.get(f.id); return u && u.item_type === 'folder' ? { ...f, order: u.order, parent_id: u.parent_id ?? null, is_pinned: !!u.is_pinned } : f; }));
        setDocs(p => p.map(a => { const u = by.get(a.id); return u && u.item_type === 'article' ? { ...a, order: u.order, folder_id: u.parent_id ?? null, is_pinned: !!u.is_pinned } : a; }));
        try { await api.docReorder(updates); if (message) enqueueSnackbar(message, { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הסדר'), { variant: 'error' }); }
        finally { load(); }
    };
    const setColor = async (f: KnowledgeFolder, color: string | null) => {
        setFolders(p => p.map(x => x.id === f.id ? { ...x, color } : x));
        try { await api.docFolderUpdate(f.id, { color }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הצבע'), { variant: 'error' }); load(); }
    };
    const startImport = (fid: string | null) => { pickFolder.current = fid; pick.current?.click(); };

    const sidebar = (
        <KbSidebar scopeId="documents" title="ספריית מסמכים" folders={asKbFolders(folders)} articles={asKbArticles(docs)} loading={loading}
            selectedArticleId={editing === 'new' ? null : docId} canEdit={canEdit} reveal={reveal}
            search={async q => asKbArticles(await api.docSearch(q))}
            articleLink={a => `/documents?open=${a.id}`}
            onSelectArticle={a => select(a.id)}
            onActivateFolder={f => { setFolderId(f.id); setDocId(null); setEditing(null); }}
            onCreateArticle={create}
            onCreateFolder={parentId => { setFolderName(''); setFolderDialog({ folder: null, parentId }); }}
            onRenameFolder={f => { setFolderName(f.name); setFolderDialog({ folder: f as unknown as DocFolderRow, parentId: f.parent_id ?? null }); }}
            onDeleteFolder={deleteFolder} onDeleteArticle={deleteDoc} onImport={startImport}
            onDropFiles={(files: DroppedFile[], fid) => uploadFiles(files.map(f => f.file), fid)}
            onReorder={reorder} onSetFolderColor={setColor}
            onHide={narrow ? () => setDrawer(false) : undefined} hideLabel="סגירה" />
    );

    return (
        <Box sx={{ display: 'flex', gap: 2, flex: 1, minHeight: 0 }}>
            {narrow
                ? <Drawer anchor="right" open={drawer} onClose={() => setDrawer(false)} PaperProps={{ sx: { width: '88vw', maxWidth: 360 } }}>{sidebar}</Drawer>
                : <Paper sx={{ width: 320, flexShrink: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden', borderRadius: 3 }} aria-label="רשימת המסמכים">{sidebar}</Paper>}
            <Paper sx={{ flex: 1, p: { xs: 1.5, md: 2.5 }, overflowY: 'auto', borderRadius: 3, minWidth: 0 }}>
                {narrow && <Button startIcon={<ListIcon />} onClick={() => setDrawer(true)} sx={{ mb: 1 }}>רשימת המסמכים</Button>}
                {upload && (
                    <Box sx={{ mb: 2 }} data-testid="doc-upload-progress">
                        {upload.done < upload.total && <><Typography variant="body2">מעלה… {upload.done}/{upload.total}</Typography><LinearProgress variant="determinate" value={(upload.done / upload.total) * 100} /></>}
                        {upload.errors.length > 0 && <Alert severity="error" onClose={() => setUpload(null)} sx={{ mt: 1 }}>{upload.errors.map(e => <div key={e}>{e}</div>)}</Alert>}
                    </Box>
                )}
                {editing ? (
                    <DocEditor doc={editing === 'new' ? null : editing} folderId={folderId}
                        onSaved={saved => { setEditing(null); setDocId(saved.id); setReveal(r => ({ id: saved.id, type: 'article', n: (r?.n ?? 0) + 1 })); load(); }}
                        onCancel={() => setEditing(null)} />
                ) : docId ? (
                    <DocView key={docId} docId={docId} canEdit={canEdit} onEdit={d => setEditing(d)} onDelete={deleteDoc} onChanged={load} />
                ) : (
                    <Box sx={{ textAlign: 'center', py: 6 }} data-testid="doc-start">
                        <Typography variant="h6" gutterBottom>{docs.length ? 'בחרו מסמך מהרשימה' : 'הספרייה עדיין ריקה'}</Typography>
                        <Typography color="text.secondary" sx={{ mb: 2 }}>מסמכים שמועלים לכאן (Word, PDF, Excel, טקסט, תמונות) נשמרים, אפשר לערוך את הטקסט שלהם ולצרף אותם למיילים בפורטל.</Typography>
                        {canEdit && <Box sx={{ display: 'flex', gap: 1, justifyContent: 'center', flexWrap: 'wrap' }}>
                            <Button variant="contained" startIcon={<UploadIcon />} onClick={() => startImport(folderId)} data-testid="doc-upload-btn">העלאת קבצים</Button>
                            <Button startIcon={<AddIcon />} onClick={() => create(folderId)} data-testid="doc-new-btn">מסמך חדש</Button>
                        </Box>}
                    </Box>
                )}
            </Paper>
            <input ref={pick} type="file" multiple hidden data-testid="doc-file-input" onChange={e => { const f = Array.from(e.target.files || []); e.target.value = ''; uploadFiles(f, pickFolder.current); }} />
            <Dialog open={!!folderDialog} onClose={() => setFolderDialog(null)} maxWidth="xs" fullWidth PaperProps={{ sx: { borderRadius: 3 } }}>
                <DialogTitle sx={{ fontWeight: 700 }}>{folderDialog?.folder ? 'שינוי שם התיקייה' : 'תיקייה חדשה'}</DialogTitle>
                <DialogContent>
                    <TextField autoFocus margin="dense" label="שם התיקייה" fullWidth value={folderName} onChange={e => setFolderName(e.target.value)}
                        onKeyDown={e => { if (e.key === 'Enter') saveFolder(); }} inputProps={{ 'data-testid': 'doc-folder-name' }} />
                </DialogContent>
                <DialogActions sx={{ p: 2, pt: 0 }}>
                    <Button onClick={() => setFolderDialog(null)}>ביטול</Button>
                    <Button onClick={saveFolder} variant="contained" disabled={!folderName.trim()} data-testid="doc-folder-save">שמירה</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
}
