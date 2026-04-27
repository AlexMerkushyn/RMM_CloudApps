import React, { useState, useEffect } from 'react';
import { Dialog, DialogTitle, DialogContent, DialogActions, Button, List, ListItem, ListItemText, IconButton, Typography, Box } from '@mui/material';
import RestoreFromTrashIcon from '@mui/icons-material/RestoreFromTrash';
import DeleteForeverIcon from '@mui/icons-material/DeleteForever';
import { api } from '../../../api/client';
import { useSnackbar } from 'notistack';

interface Props {
    open: boolean;
    onClose: () => void;
}

export function KmsTrashDialog({ open, onClose }: Props) {
    const [trashItems, setTrashItems] = useState<any[]>([]);
    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        if (open) {
            fetchTrash();
        }
    }, [open]);

    const fetchTrash = async () => {
        try {
            const data = await api.getKmsTrash();
            setTrashItems(data);
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת סל המחזור', { variant: 'error' });
        }
    };

    const handleRestore = async (id: string) => {
        try {
            await api.restoreKmsTrash(id);
            enqueueSnackbar('המאמר שוחזר', { variant: 'success' });
            fetchTrash();
        } catch (e) {
            enqueueSnackbar('שגיאה בשחזור', { variant: 'error' });
        }
    };

    const handleHardDelete = async (id: string) => {
        if (!window.confirm('מחיקה זו היא לצמיתות ולא ניתנת לביטול. להמשיך?')) return;
        try {
            await api.deleteKmsTrash(id);
            enqueueSnackbar('המאמר נמחק לצמיתות', { variant: 'success' });
            fetchTrash();
        } catch (e) {
            enqueueSnackbar('שגיאה במחיקה', { variant: 'error' });
        }
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>סל מחזור (אזור כללי)</DialogTitle>
            <DialogContent dividers>
                {trashItems.length === 0 ? (
                    <Typography color="textSecondary" align="center">סל המחזור ריק</Typography>
                ) : (
                    <List>
                        {trashItems.map(item => (
                            <ListItem key={item.id} divider>
                                <ListItemText 
                                    primary={item.title} 
                                    secondary={`נמחק ב-${new Date(item.deleted_at || new Date()).toLocaleString('he-IL')}`} 
                                />
                                <Box>
                                    <IconButton title="שחזר" onClick={() => handleRestore(item.id)} color="primary">
                                        <RestoreFromTrashIcon />
                                    </IconButton>
                                    <IconButton title="מחק לצמיתות" onClick={() => handleHardDelete(item.id)} color="error">
                                        <DeleteForeverIcon />
                                    </IconButton>
                                </Box>
                            </ListItem>
                        ))}
                    </List>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>סגור</Button>
            </DialogActions>
        </Dialog>
    );
}
