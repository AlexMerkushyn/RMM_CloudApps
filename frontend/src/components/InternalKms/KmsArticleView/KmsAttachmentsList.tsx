/** Files of an article in «מאגר מידע פנימי» (backend /kms/articles/{id}/attachments): several at once, up to 600 MB each. */
import React, { useCallback, useEffect, useState } from 'react';
import { Box, Button, CircularProgress, IconButton, List, ListItem, ListItemIcon, ListItemText, Tooltip, Typography } from '@mui/material';
import {
    Archive as ArchiveIcon, AttachFile as AttachFileIcon, Code as CodeIcon, Delete as DeleteIcon, Description as DocIcon, Download as DownloadIcon, Image as ImageIcon,
    InstallDesktop as InstallerIcon, PictureAsPdf as PdfIcon, Terminal as ScriptIcon, UploadFile as UploadIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import { apiErrorText } from '../../../utils/passwords';

const MAX = 600 * 1024 * 1024;
/** an icon by the file type — scripts, installers, archives, documents… */
const fileIcon = (name: string) => {
    const ext = (name.split('.').pop() || '').toLowerCase();
    if (['ps1', 'psm1', 'bat', 'cmd', 'sh', 'vbs', 'reg'].includes(ext)) return <ScriptIcon fontSize="small" color="secondary" />;
    if (['msi', 'exe', 'msix', 'pkg', 'deb', 'rpm'].includes(ext)) return <InstallerIcon fontSize="small" color="primary" />;
    if (['zip', '7z', 'rar', 'tar', 'gz', 'iso'].includes(ext)) return <ArchiveIcon fontSize="small" color="warning" />;
    if (ext === 'pdf') return <PdfIcon fontSize="small" color="error" />;
    if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg'].includes(ext)) return <ImageIcon fontSize="small" color="success" />;
    if (['py', 'js', 'ts', 'json', 'xml', 'yml', 'yaml', 'sql', 'cs', 'php', 'html', 'css', 'ini', 'conf', 'txt', 'log'].includes(ext)) return <CodeIcon fontSize="small" />;
    if (['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'rtf', 'csv'].includes(ext)) return <DocIcon fontSize="small" color="info" />;
    return <AttachFileIcon fontSize="small" />;
};
const size = (b: number) => (b > 1024 * 1024 ? `${(b / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

export function KmsAttachmentsList({ articleId, canEdit }: { articleId: string; canEdit: boolean }) {
    const [items, setItems] = useState<Awaited<ReturnType<typeof api.getKmsAttachments>>>([]);
    const [uploading, setUploading] = useState(false);
    const { enqueueSnackbar } = useSnackbar();
    const load = useCallback(() => api.getKmsAttachments(articleId).then(setItems).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הקבצים'), { variant: 'error' })), [articleId, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);

    const upload = async (files: FileList | null) => {
        if (!files?.length) return;
        setUploading(true);
        const failed: string[] = [];
        for (const f of Array.from(files)) {
            if (f.size > MAX) { failed.push(`${f.name}: גדול מ-600MB`); continue; }
            try { await api.uploadKmsAttachment(articleId, f); } catch (e) { failed.push(`${f.name}: ${apiErrorText(e, 'נכשל')}`); }
        }
        setUploading(false);
        if (failed.length) enqueueSnackbar(failed.join(' · '), { variant: 'warning' });
        else enqueueSnackbar(files.length > 1 ? `${files.length} קבצים הועלו` : 'הקובץ הועלה', { variant: 'success' });
        load();
    };
    const download = async (id: string, filename: string) => {
        try {
            const url = URL.createObjectURL(await api.downloadKmsAttachment(id));
            const a = document.createElement('a');
            a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההורדה נכשלה'), { variant: 'error' }); }
    };
    const remove = async (id: string, name: string) => {
        if (!window.confirm(`למחוק את הקובץ «${name}»?`)) return;
        try { await api.deleteKmsAttachment(id); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); }
    };
    if (!items.length && !canEdit) return null;
    return (
        <Box data-testid="kms-attachments">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>קבצים מצורפים ({items.length})</Typography>
                {canEdit && <Button size="small" variant="outlined" component="label" disabled={uploading} startIcon={uploading ? <CircularProgress size={14} /> : <UploadIcon />}>
                    הוספת קבצים<input type="file" hidden multiple onChange={e => { upload(e.target.files); e.target.value = ''; }} />
                </Button>}
            </Box>
            <List dense>
                {items.map(a => (
                    <ListItem key={a.id} secondaryAction={<>
                        <Tooltip title="הורדה"><IconButton size="small" onClick={() => download(a.id, a.filename)} aria-label="הורדה"><DownloadIcon fontSize="small" /></IconButton></Tooltip>
                        {canEdit && <Tooltip title="מחיקה"><IconButton size="small" color="error" onClick={() => remove(a.id, a.filename)} aria-label="מחיקת קובץ"><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                    </>}>
                        <ListItemIcon sx={{ minWidth: 34 }}>{fileIcon(a.filename)}</ListItemIcon>
                        <ListItemText primary={a.filename} secondary={`${size(a.file_size)} · ${new Date(a.uploaded_at).toLocaleString('he-IL')}`} />
                    </ListItem>
                ))}
            </List>
        </Box>
    );
}
