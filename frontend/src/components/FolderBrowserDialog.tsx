import React, { useState, useEffect, useCallback } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions, Button,
    List, ListItem, ListItemIcon, ListItemText, Typography, Box, CircularProgress,
    Breadcrumbs, Link, ListItemButton
} from '@mui/material';
import FolderIcon from '@mui/icons-material/Folder';
import InsertDriveFileIcon from '@mui/icons-material/InsertDriveFile';
import { api } from '../api/client';
import { useSnackbar } from 'notistack';

interface FolderBrowserDialogProps {
    open: boolean;
    onClose: () => void;
    onSelect: (path: string) => void;
    initialPath?: string;
}

export const FolderBrowserDialog: React.FC<FolderBrowserDialogProps> = ({ open, onClose, onSelect, initialPath = '' }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [currentPath, setCurrentPath] = useState(initialPath);
    const [directories, setDirectories] = useState<{ name: string, path: string }[]>([]);
    const [parent, setParent] = useState('');
    const [isRoot, setIsRoot] = useState(false);
    const [loading, setLoading] = useState(false);

    const loadDirectory = async (path: string) => {
        try {
            setLoading(true);
            const res = await api.exploreDirectory(path);
            setCurrentPath(res.current);
            setParent(res.parent);
            setDirectories(res.directories);
            setIsRoot(res.is_root);
        } catch (e: any) {
            enqueueSnackbar(e.response?.data?.detail || "שגיאה בטעינת תיקיה", { variant: 'error' });
            if (path !== '') {
                // If failed, fall back to root
                loadDirectory('');
            }
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        if (open) {
            loadDirectory(initialPath);
        }
    }, [open, initialPath]);

    const handleSelect = () => {
        onSelect(currentPath);
        onClose();
    };

    const breadcrumbs = currentPath.split(/[/\\]/).filter(Boolean);

    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth dir="rtl">
            <DialogTitle>בחר תיקיה</DialogTitle>
            <DialogContent dividers sx={{ minHeight: '300px' }}>
                <Box mb={2}>
                    <Typography variant="body2" color="textSecondary" gutterBottom>
                        מיקום נוכחי:
                    </Typography>
                    <Box sx={{ p: 1, bgcolor: 'background.default', borderRadius: 1, border: '1px solid #ccc' }}>
                        {currentPath || 'מחשב שלי (Root)'}
                    </Box>
                </Box>

                {loading ? (
                    <Box display="flex" justifyContent="center" p={4}>
                        <CircularProgress />
                    </Box>
                ) : (
                    <List sx={{ pt: 0 }}>
                        {!isRoot && parent !== currentPath && (
                            <ListItem disablePadding>
                                <ListItemButton onClick={() => loadDirectory(parent)}>
                                    <ListItemIcon>
                                        <FolderIcon color="primary" />
                                    </ListItemIcon>
                                    <ListItemText primary=".." secondary="תיקיה קודמת" />
                                </ListItemButton>
                            </ListItem>
                        )}
                        {directories.length === 0 && !isRoot && (
                            <ListItem>
                                <ListItemText secondary="תיקיה ריקה" />
                            </ListItem>
                        )}
                        {directories.map((dir) => (
                            <ListItem disablePadding key={dir.path}>
                                <ListItemButton onClick={() => loadDirectory(dir.path)}>
                                    <ListItemIcon>
                                        <FolderIcon color="action" />
                                    </ListItemIcon>
                                    <ListItemText primary={dir.name} />
                                </ListItemButton>
                            </ListItem>
                        ))}
                    </List>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} color="inherit">ביטול</Button>
                <Button onClick={handleSelect} variant="contained" color="primary" disabled={!currentPath || isRoot}>
                    בחר תיקיה זו
                </Button>
            </DialogActions>
        </Dialog>
    );
};
