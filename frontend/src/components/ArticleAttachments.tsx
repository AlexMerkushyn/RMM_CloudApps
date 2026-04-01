import React, { useState, useEffect, useCallback } from 'react';
import {
    Box,
    Paper,
    Typography,
    IconButton,
    Button,
    List,
    ListItem,
    ListItemIcon,
    ListItemText,
    ListItemSecondaryAction,
    CircularProgress,
    Alert,
} from '@mui/material';
import {
    AttachFile as AttachFileIcon,
    CloudUpload as UploadIcon,
    Delete as DeleteIcon,
    Download as DownloadIcon,
    InsertDriveFile as FileIcon,
    PictureAsPdf as PdfIcon,
    Description as DocIcon,
    TableChart as ExcelIcon,
    Image as ImageIcon,
} from '@mui/icons-material';
import { api, ArticleAttachment } from '../api/client';
import { useSnackbar } from 'notistack';

interface Props {
    articleId: string;
    readOnly?: boolean;
}

const getFileIcon = (mimeType: string) => {
    if (mimeType.includes('pdf')) return <PdfIcon />;
    if (mimeType.includes('word') || mimeType.includes('document')) return <DocIcon />;
    if (mimeType.includes('excel') || mimeType.includes('spreadsheet')) return <ExcelIcon />;
    if (mimeType.includes('image')) return <ImageIcon />;
    return <FileIcon />;
};

const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

export const ArticleAttachments: React.FC<Props> = ({ articleId, readOnly = false }) => {
    const [attachments, setAttachments] = useState<ArticleAttachment[]>([]);
    const [loading, setLoading] = useState(false);
    const [uploading, setUploading] = useState(false);
    const { enqueueSnackbar } = useSnackbar();

    const loadAttachments = useCallback(async () => {
        if (!articleId) return;

        setLoading(true);
        try {
            const data = await api.getAttachments(articleId);
            setAttachments(data);
        } catch (error: any) {
            enqueueSnackbar('שגיאה בטעינת קבצים מצורפים', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [articleId, enqueueSnackbar]);

    useEffect(() => {
        loadAttachments();
    }, [loadAttachments]);

    const handleUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
        const files = event.target.files;
        if (!files || files.length === 0) return;

        const file = files[0];

        // Check file size (600 MB limit)
        if (file.size > 600 * 1024 * 1024) {
            enqueueSnackbar('הקובץ גדול מדי. מקסימום 600 MB', { variant: 'error' });
            return;
        }

        setUploading(true);
        try {
            await api.uploadAttachment(articleId, file);
            enqueueSnackbar('הקובץ הועלה בהצלחה', { variant: 'success' });
            loadAttachments();
        } catch (error: any) {
            let detail = error.response?.data?.detail || error.message || 'שגיאה לא ידועה';
            if (typeof detail === 'object') {
                detail = JSON.stringify(detail);
            }
            enqueueSnackbar(`שגיאה בהעלאת הקובץ: ${detail}`, { variant: 'error' });
            console.error('Upload error details:', error.response?.data);
        } finally {
            setUploading(false);
            // Reset input
            event.target.value = '';
        }
    };

    const handleDownload = async (attachment: ArticleAttachment) => {
        try {
            const blob = await api.downloadAttachment(attachment.id);
            const url = window.URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = attachment.filename;
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            window.URL.revokeObjectURL(url);
        } catch (error: any) {
            enqueueSnackbar('שגיאה בהורדת הקובץ', { variant: 'error' });
        }
    };

    const handleDelete = async (attachmentId: string) => {
        if (!window.confirm('האם אתה בטוח שברצונך למחוק קובץ זה?')) return;

        try {
            await api.deleteAttachment(attachmentId);
            enqueueSnackbar('הקובץ נמחק', { variant: 'success' });
            loadAttachments();
        } catch (error: any) {
            enqueueSnackbar('שגיאה במחיקת הקובץ', { variant: 'error' });
        }
    };

    return (
        <Box>
            <Paper sx={{ p: 2, mb: 2 }}>
                <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
                    <Typography variant="h6" display="flex" alignItems="center" gap={1}>
                        <AttachFileIcon />
                        קבצים מצורפים
                    </Typography>
                    {!readOnly && (
                        <Button
                            variant="contained"
                            component="label"
                            startIcon={uploading ? <CircularProgress size={20} /> : <UploadIcon />}
                            disabled={uploading}
                        >
                            העלה קובץ
                            <input
                                type="file"
                                hidden
                                onChange={handleUpload}
                                disabled={uploading}
                            />
                        </Button>
                    )}
                </Box>

                {loading ? (
                    <Box display="flex" justifyContent="center" p={3}>
                        <CircularProgress />
                    </Box>
                ) : attachments.length === 0 ? (
                    <Alert severity="info">אין קבצים מצורפים לכתבה זו</Alert>
                ) : (
                    <List>
                        {attachments.map((attachment) => (
                            <ListItem
                                key={attachment.id}
                                sx={{
                                    border: '1px solid',
                                    borderColor: 'divider',
                                    borderRadius: 1,
                                    mb: 1,
                                    '&:hover': { bgcolor: 'action.hover' }
                                }}
                            >
                                <ListItemIcon>
                                    {getFileIcon(attachment.mime_type)}
                                </ListItemIcon>
                                <ListItemText
                                    primary={attachment.filename}
                                    secondary={`${formatFileSize(attachment.file_size)} • ${new Date(attachment.uploaded_at).toLocaleString('he-IL')}`}
                                />
                                <ListItemSecondaryAction>
                                    <IconButton
                                        edge="end"
                                        className="allow-read"
                                        onClick={() => handleDownload(attachment)}
                                        sx={{ mr: 1 }}
                                    >
                                        <DownloadIcon />
                                    </IconButton>
                                    {!readOnly && (
                                        <IconButton
                                            edge="end"
                                            onClick={() => handleDelete(attachment.id)}
                                            color="error"
                                        >
                                            <DeleteIcon />
                                        </IconButton>
                                    )}
                                </ListItemSecondaryAction>
                            </ListItem>
                        ))}
                    </List>
                )}

                <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: 'block' }}>
                    גודל מקסימלי לקובץ: 600 MB
                </Typography>
            </Paper>
        </Box>
    );
};
