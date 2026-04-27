import React, { useEffect, useState } from 'react';
import { 
    Box, List, ListItem, ListItemButton, ListItemText, ListItemIcon, 
    IconButton, Typography, Button, Collapse, Dialog, 
    DialogTitle, DialogContent, DialogActions, TextField,
    Menu, MenuItem, Divider
} from '@mui/material';
import FolderIcon from '@mui/icons-material/Folder';
import InsertDriveFileIcon from '@mui/icons-material/InsertDriveFile';
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown';
import KeyboardArrowLeftIcon from '@mui/icons-material/KeyboardArrowLeft';
import MoreVertIcon from '@mui/icons-material/MoreVert';
import DeleteIcon from '@mui/icons-material/Delete';
import CreateNewFolderIcon from '@mui/icons-material/CreateNewFolder';
import { api } from '../../../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../../../contexts/AuthContext';
import { PermissionGuard } from '../../PermissionGuard';

interface Props {
    zone: 'personal' | 'general';
    selectedFolderId: string | null;
    onSelectFolder: (id: string | null) => void;
    refreshTrigger: number;
    onRefreshTree: () => void;
    onOpenTrash: () => void;
}

export function KmsSidebar({ zone, selectedFolderId, onSelectFolder, refreshTrigger, onRefreshTree, onOpenTrash }: Props) {
    const [folders, setFolders] = useState<any[]>([]);
    const [expandedFolders, setExpandedFolders] = useState<Set<string>>(new Set());
    
    // Dialogs
    const [isFolderDialogOpen, setIsFolderDialogOpen] = useState(false);
    const [editingFolder, setEditingFolder] = useState<any>(null);
    const [folderName, setFolderName] = useState('');
    
    // Context menu
    const [contextMenu, setContextMenu] = useState<{ mouseX: number; mouseY: number; folder: any } | null>(null);

    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        fetchTree();
    }, [zone, refreshTrigger]);

    const fetchTree = async () => {
        try {
            const data = await api.getKmsTree(zone);
            setFolders(data.folders);
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת עץ תיקיות', { variant: 'error' });
        }
    };

    const toggleFolder = (id: string, e: React.MouseEvent) => {
        e.stopPropagation();
        const next = new Set(expandedFolders);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        setExpandedFolders(next);
    };

    const handleContextMenu = (event: React.MouseEvent, folder: any) => {
        event.preventDefault();
        setContextMenu({
            mouseX: event.clientX + 2,
            mouseY: event.clientY - 6,
            folder,
        });
    };

    const handleCloseContextMenu = () => {
        setContextMenu(null);
    };

    const handleSaveFolder = async () => {
        if (!folderName.trim()) return;
        try {
            if (editingFolder) {
                await api.updateKmsFolder(editingFolder.id, { name: folderName });
                enqueueSnackbar('התיקייה עודכנה', { variant: 'success' });
            } else {
                await api.createKmsFolder({ name: folderName, zone });
                enqueueSnackbar('תיקייה חדשה נוצרה', { variant: 'success' });
            }
            setIsFolderDialogOpen(false);
            onRefreshTree();
        } catch (e) {
            enqueueSnackbar('שגיאה בשמירת תיקייה', { variant: 'error' });
        }
    };

    const handleDeleteFolder = async (id: string) => {
        if (!window.confirm('האם אתה בטוח שברצונך למחוק תיקייה זו? במרחב הכללי, המאמרים יעברו לסל מחזור. במרחב האישי יימחקו לצמיתות.')) return;
        try {
            await api.deleteKmsFolder(id);
            enqueueSnackbar('התיקייה נמחקה', { variant: 'success' });
            if (selectedFolderId === id) onSelectFolder(null);
            onRefreshTree();
        } catch (e) {
            enqueueSnackbar('שגיאה במחיקת תיקייה', { variant: 'error' });
        }
    };

    const renderFolders = (parentId: string | null = null, level = 0) => {
        const children = folders.filter(f => f.parent_id === parentId).sort((a, b) => a.order - b.order);
        if (!children.length) return null;

        return (
            <List component="div" disablePadding>
                {children.map(folder => (
                    <React.Fragment key={folder.id}>
                        <ListItemButton 
                            selected={selectedFolderId === folder.id}
                            onClick={() => onSelectFolder(folder.id)}
                            onContextMenu={(e) => handleContextMenu(e, folder)}
                            sx={{ pl: level * 2 + 2, pr: 1, py: 0.5 }}
                        >
                            <IconButton size="small" onClick={(e) => toggleFolder(folder.id, e)} sx={{ mr: 1, p: 0.5 }}>
                                {expandedFolders.has(folder.id) ? <KeyboardArrowDownIcon fontSize="small" /> : <KeyboardArrowLeftIcon fontSize="small" />}
                            </IconButton>
                            <ListItemIcon sx={{ minWidth: 32 }}>
                                <FolderIcon color="action" fontSize="small" />
                            </ListItemIcon>
                            <ListItemText 
                                primary={folder.name} 
                                primaryTypographyProps={{ variant: 'body2', noWrap: true }} 
                            />
                        </ListItemButton>
                        <Collapse in={expandedFolders.has(folder.id)} timeout="auto" unmountOnExit>
                            {renderFolders(folder.id, level + 1)}
                        </Collapse>
                    </React.Fragment>
                ))}
            </List>
        );
    };

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
            <Box sx={{ p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: 1, borderColor: 'divider' }}>
                <Typography variant="subtitle1" fontWeight="bold">תיקיות</Typography>
                <Box>
                    <IconButton size="small" color="primary" onClick={() => {
                        setEditingFolder(null);
                        setFolderName('');
                        setIsFolderDialogOpen(true);
                    }}>
                        <CreateNewFolderIcon />
                    </IconButton>
                </Box>
            </Box>

            <Box sx={{ flex: 1, overflowY: 'auto' }}>
                <ListItemButton 
                    selected={selectedFolderId === null}
                    onClick={() => onSelectFolder(null)}
                    sx={{ pl: 2, py: 1 }}
                >
                    <ListItemIcon sx={{ minWidth: 32 }}>
                        <InsertDriveFileIcon color="action" fontSize="small" />
                    </ListItemIcon>
                    <ListItemText primary="כל המאמרים" primaryTypographyProps={{ variant: 'body2', fontWeight: 'bold' }} />
                </ListItemButton>
                <Divider />
                {renderFolders(null, 0)}
            </Box>

            {zone === 'general' && (
                <PermissionGuard module="internal_kms">
                    <Box sx={{ p: 2, borderTop: 1, borderColor: 'divider' }}>
                        <Button 
                            variant="outlined" 
                            color="inherit" 
                            fullWidth 
                            startIcon={<DeleteIcon />}
                            onClick={onOpenTrash}
                        >
                            סל מחזור
                        </Button>
                    </Box>
                </PermissionGuard>
            )}

            <Dialog open={isFolderDialogOpen} onClose={() => setIsFolderDialogOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>{editingFolder ? 'עריכת תיקייה' : 'תיקייה חדשה'}</DialogTitle>
                <DialogContent>
                    <TextField
                        autoFocus
                        margin="dense"
                        label="שם התיקייה"
                        fullWidth
                        variant="outlined"
                        value={folderName}
                        onChange={(e) => setFolderName(e.target.value)}
                    />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setIsFolderDialogOpen(false)}>ביטול</Button>
                    <Button onClick={handleSaveFolder} variant="contained">שמור</Button>
                </DialogActions>
            </Dialog>

            <Menu
                open={contextMenu !== null}
                onClose={handleCloseContextMenu}
                anchorReference="anchorPosition"
                anchorPosition={
                    contextMenu !== null
                        ? { top: contextMenu.mouseY, left: contextMenu.mouseX }
                        : undefined
                }
            >
                <MenuItem onClick={() => {
                    setEditingFolder(contextMenu?.folder);
                    setFolderName(contextMenu?.folder.name || '');
                    setIsFolderDialogOpen(true);
                    handleCloseContextMenu();
                }}>
                    שנה שם
                </MenuItem>
                <MenuItem onClick={() => {
                    if (contextMenu?.folder) handleDeleteFolder(contextMenu.folder.id);
                    handleCloseContextMenu();
                }} sx={{ color: 'error.main' }}>
                    מחק תיקייה
                </MenuItem>
            </Menu>
        </Box>
    );
}
