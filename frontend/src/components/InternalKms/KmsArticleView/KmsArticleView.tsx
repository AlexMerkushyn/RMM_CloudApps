import React, { useState, useEffect } from 'react';
import { Box, Typography, Button, Divider, Chip, IconButton, Drawer, List, ListItem, ListItemText, Alert } from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import DeleteIcon from '@mui/icons-material/Delete';
import HistoryIcon from '@mui/icons-material/History';
import { api } from '../../../api/client';
import { useSnackbar } from 'notistack';
import { SmartArticleRenderer } from '../../SmartArticleRenderer';
import { PermissionGuard } from '../../PermissionGuard';
import { KmsAttachmentsList } from './KmsAttachmentsList';

interface Props {
    articleId: string;
    zone: 'personal' | 'general';
    onEdit: () => void;
    onDelete: () => void;
}

export function KmsArticleView({ articleId, zone, onEdit, onDelete }: Props) {
    const [article, setArticle] = useState<any>(null);
    const [historyOpen, setHistoryOpen] = useState(false);
    const [versions, setVersions] = useState<any[]>([]);
    const [myStatus, setMyStatus] = useState<any>(null);
    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        fetchArticle();
        if (zone === 'general') {
            checkComplianceStatus();
        }
    }, [articleId]);

    const fetchArticle = async () => {
        try {
            const data = await api.getKmsArticle(articleId);
            setArticle(data);
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת מאמר', { variant: 'error' });
        }
    };

    const checkComplianceStatus = async () => {
        try {
            const data = await api.getKmsMyStatus(articleId);
            setMyStatus(data);
        } catch (e) {
            // Ignore if no compliance setup
        }
    };

    const fetchVersions = async () => {
        try {
            const data = await api.getKmsArticleVersions(articleId);
            setVersions(data);
            setHistoryOpen(true);
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת היסטוריה', { variant: 'error' });
        }
    };

    const handleRestoreVersion = async (versionId: string) => {
        if (!window.confirm('האם אתה בטוח שברצונך לשחזר גרסה זו? המצב הנוכחי יישמר כגרסה חדשה בהיסטוריה.')) return;
        try {
            await api.restoreKmsArticleVersion(articleId, versionId);
            enqueueSnackbar('המאמר שוחזר', { variant: 'success' });
            setHistoryOpen(false);
            fetchArticle();
        } catch (e) {
            enqueueSnackbar('שגיאה בשחזור גרסה', { variant: 'error' });
        }
    };

    const handleDelete = async () => {
        if (!window.confirm('האם למחוק את המאמר?')) return;
        try {
            await api.deleteKmsArticle(articleId);
            enqueueSnackbar('המאמר נמחק', { variant: 'success' });
            onDelete();
        } catch (e) {
            enqueueSnackbar('שגיאה במחיקת מאמר', { variant: 'error' });
        }
    };

    const handleConfirmRead = async () => {
        try {
            await api.confirmKmsRead(articleId);
            enqueueSnackbar('קריאתך אושרה, תודה', { variant: 'success' });
            setMyStatus({ needs_confirmation: false });
        } catch (e) {
            enqueueSnackbar('שגיאה באישור הקריאה', { variant: 'error' });
        }
    };

    if (!article) return <Box>טוען...</Box>;

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', gap: 2 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <Box>
                    <Typography variant="h4" fontWeight="bold" gutterBottom>{article.title}</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 2 }}>
                        {article.tags?.map((t: string) => <Chip key={t} label={t} size="small" />)}
                    </Box>
                    <Typography variant="caption" color="textSecondary">
                        נוצר ב: {new Date(article.created_at).toLocaleString('he-IL')} 
                        {article.updated_at && ` | עודכן ב: ${new Date(article.updated_at).toLocaleString('he-IL')}`}
                    </Typography>
                </Box>
                
                <Box sx={{ display: 'flex', gap: 1 }}>
                    {zone === 'general' ? (
                        <PermissionGuard module="internal_kms">
                            <Button startIcon={<HistoryIcon />} onClick={fetchVersions} size="small">היסטוריה</Button>
                            <Button startIcon={<EditIcon />} onClick={onEdit} variant="outlined" size="small">ערוך</Button>
                            <Button startIcon={<DeleteIcon />} onClick={handleDelete} color="error" size="small">מחק</Button>
                        </PermissionGuard>
                    ) : (
                        <>
                            <Button startIcon={<EditIcon />} onClick={onEdit} variant="outlined" size="small">ערוך</Button>
                            <Button startIcon={<DeleteIcon />} onClick={handleDelete} color="error" size="small">מחק</Button>
                        </>
                    )}
                </Box>
            </Box>

            <Divider />

            {myStatus?.needs_confirmation && (
                <Alert 
                    severity="warning" 
                    action={<Button color="inherit" size="small" onClick={handleConfirmRead}>קראתי והבנתי</Button>}
                >
                    מאמר זה דורש אישור קריאה. נא לאשר לאחר קריאת ההוראות.
                </Alert>
            )}

            <Box sx={{ flex: 1, overflowY: 'auto', px: 1 }} className="article-content">
                <SmartArticleRenderer content={article.content || ''} />
            </Box>

            <Divider />
            
            <Box sx={{ minHeight: 150 }}>
                <KmsAttachmentsList articleId={articleId} zone={zone} />
            </Box>

            <Drawer anchor="left" open={historyOpen} onClose={() => setHistoryOpen(false)}>
                <Box sx={{ width: 350, p: 2 }}>
                    <Typography variant="h6" gutterBottom>היסטוריית גרסאות</Typography>
                    <List>
                        {versions.map(v => (
                            <ListItem key={v.id} divider sx={{ flexDirection: 'column', alignItems: 'flex-start' }}>
                                <Box sx={{ display: 'flex', justifyContent: 'space-between', width: '100%' }}>
                                    <Typography variant="subtitle2">גרסה v{v.version_number}</Typography>
                                    <Button size="small" onClick={() => handleRestoreVersion(v.id)}>שחזר לגרסה זו</Button>
                                </Box>
                                <Typography variant="caption" color="textSecondary">
                                    {new Date(v.created_at).toLocaleString('he-IL')} ע"י {v.created_by_name}
                                </Typography>
                                {v.change_summary && (
                                    <Typography variant="body2" sx={{ mt: 1 }}>{v.change_summary}</Typography>
                                )}
                            </ListItem>
                        ))}
                    </List>
                </Box>
            </Drawer>
        </Box>
    );
}
