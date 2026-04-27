import React, { useEffect, useState } from 'react';
import { Box, Typography, Button, TextField, InputAdornment, List, ListItem, ListItemText, Paper, Chip } from '@mui/material';
import SearchIcon from '@mui/icons-material/Search';
import AddIcon from '@mui/icons-material/Add';
import DescriptionIcon from '@mui/icons-material/Description';
import { api } from '../../../api/client';
import { useSnackbar } from 'notistack';
import { PermissionGuard } from '../../PermissionGuard';

interface Props {
    zone: 'personal' | 'general';
    folderId: string | null;
    refreshTrigger: number;
    onSelectArticle: (id: string) => void;
    onCreateArticle: () => void;
}

export function KmsArticleList({ zone, folderId, refreshTrigger, onSelectArticle, onCreateArticle }: Props) {
    const [articles, setArticles] = useState<any[]>([]);
    const [searchQuery, setSearchQuery] = useState('');
    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        if (searchQuery.trim().length > 2) {
            const delayDebounceFn = setTimeout(() => {
                fetchSearchResults();
            }, 500);
            return () => clearTimeout(delayDebounceFn);
        } else if (searchQuery.trim().length === 0) {
            fetchArticles();
        }
    }, [zone, folderId, refreshTrigger, searchQuery]);

    const fetchArticles = async () => {
        try {
            const data = await api.getKmsTree(zone);
            // filter by folderId if search query is empty
            const filtered = folderId 
                ? data.articles.filter((a: any) => a.folder_id === folderId)
                : data.articles;
            setArticles(filtered);
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת מאמרים', { variant: 'error' });
        }
    };

    const fetchSearchResults = async () => {
        try {
            const results = await api.searchKmsArticles(zone, searchQuery);
            // When searching, we might ignore folderId or filter by it. Let's ignore it to search entire zone.
            setArticles(results);
        } catch (e) {
            enqueueSnackbar('שגיאה בחיפוש מאמרים', { variant: 'error' });
        }
    };

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
                <TextField
                    size="small"
                    placeholder="חיפוש מאמרים..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    InputProps={{
                        startAdornment: (
                            <InputAdornment position="start">
                                <SearchIcon fontSize="small" />
                            </InputAdornment>
                        ),
                    }}
                    sx={{ width: 300 }}
                />
                
                {zone === 'general' ? (
                    <PermissionGuard module="internal_kms">
                        <Button variant="contained" startIcon={<AddIcon />} onClick={onCreateArticle}>
                            מאמר חדש
                        </Button>
                    </PermissionGuard>
                ) : (
                    <Button variant="contained" startIcon={<AddIcon />} onClick={onCreateArticle}>
                        מאמר חדש
                    </Button>
                )}
            </Box>

            <Box sx={{ flex: 1, overflowY: 'auto' }}>
                {articles.length === 0 ? (
                    <Typography color="textSecondary" align="center" sx={{ mt: 4 }}>
                        לא נמצאו מאמרים.
                    </Typography>
                ) : (
                    <List>
                        {articles.map((article) => (
                            <Paper key={article.id} variant="outlined" sx={{ mb: 1, cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }}>
                                <ListItem onClick={() => onSelectArticle(article.id)}>
                                    <Box sx={{ mr: 2, color: 'primary.main' }}>
                                        <DescriptionIcon />
                                    </Box>
                                    <ListItemText 
                                        primary={article.title}
                                        secondary={`עודכן ב-${new Date(article.updated_at || article.created_at).toLocaleDateString('he-IL')}`}
                                    />
                                    {article.requires_read_confirmation && (
                                        <Chip label="דורש אישור קריאה" color="warning" size="small" variant="outlined" sx={{ ml: 2 }} />
                                    )}
                                    {article.tags && article.tags.map((tag: string) => (
                                        <Chip key={tag} label={tag} size="small" sx={{ ml: 0.5 }} />
                                    ))}
                                </ListItem>
                            </Paper>
                        ))}
                    </List>
                )}
            </Box>
        </Box>
    );
}
