import React, { useState, useEffect } from 'react';
import { Box, Typography, Button, List, ListItem, ListItemText, ListItemIcon, IconButton, CircularProgress } from '@mui/material';
import AttachFileIcon from '@mui/icons-material/AttachFile';
import DeleteIcon from '@mui/icons-material/Delete';
import DownloadIcon from '@mui/icons-material/Download';
import { api } from '../../../api/client';
import { useSnackbar } from 'notistack';
import { PermissionGuard } from '../../PermissionGuard';

interface Props {
    articleId: string;
    zone: 'personal' | 'general';
}

export function KmsAttachmentsList({ articleId, zone }: Props) {
    const [attachments, setAttachments] = useState<any[]>([]);
    const [uploading, setUploading] = useState(false);
    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        fetchAttachments();
    }, [articleId]);

    const fetchAttachments = async () => {
        try {
            const data = await api.getKmsAttachments(articleId);
            setAttachments(data);
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת קבצים מצורפים', { variant: 'error' });
        }
    };

    const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
        if (!e.target.files || e.target.files.length === 0) return;
        setUploading(true);
        try {
            await api.uploadKmsAttachment(articleId, e.target.files[0]);
            enqueueSnackbar('הקובץ הועלה בהצלחה', { variant: 'success' });
            fetchAttachments();
        } catch (err) {
            enqueueSnackbar('שגיאה בהעלאת קובץ', { variant: 'error' });
        } finally {
            setUploading(false);
            if (e.target) e.target.value = '';
        }
    };

    const handleDelete = async (id: string) => {
        if (!window.confirm('למחוק קובץ זה?')) return;
        try {
            await api.deleteKmsAttachment(id);
            enqueueSnackbar('הקובץ נמחק', { variant: 'success' });
            fetchAttachments();
        } catch (err) {
            enqueueSnackbar('שגיאה במחיקת קובץ', { variant: 'error' });
        }
    };

    const handleDownload = async (id: string, filename: string) => {
        try {
            const blob = await api.downloadKmsAttachment(id);
            const url = window.URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = filename;
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
        } catch (err) {
            enqueueSnackbar('שגיאה בהורדת קובץ', { variant: 'error' });
        }
    };

    return (
        <Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
                <Typography variant="h6">קבצים מצורפים ({attachments.length})</Typography>
                
                {zone === 'general' ? (
                    <PermissionGuard module="kms.general">
                        <Button variant="outlined" component="label" disabled={uploading}>
                            {uploading ? <CircularProgress size={20} /> : 'הוסף קובץ'}
                            <input type="file" hidden onChange={handleUpload} />
                        </Button>
                    </PermissionGuard>
                ) : (
                    <Button variant="outlined" component="label" disabled={uploading}>
                        {uploading ? <CircularProgress size={20} /> : 'הוסף קובץ'}
                        <input type="file" hidden onChange={handleUpload} />
                    </Button>
                )}
            </Box>

            <List dense>
                {attachments.map(att => (
                    <ListItem key={att.id}>
                        <ListItemIcon>
                            <AttachFileIcon />
                        </ListItemIcon>
                        <ListItemText 
                            primary={att.filename} 
                            secondary={`${(att.file_size / 1024).toFixed(1)} KB | ${new Date(att.uploaded_at).toLocaleString('he-IL')}`} 
                        />
                        <IconButton size="small" onClick={() => handleDownload(att.id, att.filename)}>
                            <DownloadIcon fontSize="small" />
                        </IconButton>
                        {zone === 'general' ? (
                            <PermissionGuard module="kms.general">
                                <IconButton size="small" color="error" onClick={() => handleDelete(att.id)}>
                                    <DeleteIcon fontSize="small" />
                                </IconButton>
                            </PermissionGuard>
                        ) : (
                            <IconButton size="small" color="error" onClick={() => handleDelete(att.id)}>
                                <DeleteIcon fontSize="small" />
                            </IconButton>
                        )}
                    </ListItem>
                ))}
            </List>
        </Box>
    );
}
