/** The trash of a zone of «מאגר מידע פנימי»: deleted articles stay 30 days (tasks/kms_tasks.py), restore or delete for good. */
import React, { useCallback, useEffect, useState } from 'react';
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, List, ListItem, ListItemText, Tooltip, Typography } from '@mui/material';
import { DeleteForever as DeleteForeverIcon, RestoreFromTrash as RestoreIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import { KIND_LABEL, type KmsArticleShort, type KmsZone } from '../../../types/kms';
import { apiErrorText } from '../../../utils/passwords';

const DAYS = 30;
const left = (deleted?: string | null) => (deleted ? Math.max(0, DAYS - Math.floor((Date.now() - new Date(deleted).getTime()) / 86400000)) : DAYS);

export function KmsTrashDialog({ open, zone, onClose }: { open: boolean; zone: KmsZone; onClose: (changed: boolean) => void }) {
    const [items, setItems] = useState<KmsArticleShort[]>([]);
    const [changed, setChanged] = useState(false);
    const { enqueueSnackbar } = useSnackbar();
    const load = useCallback(() => api.getKmsTrash(zone).then(setItems).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת סל המחזור'), { variant: 'error' })), [zone, enqueueSnackbar]);
    useEffect(() => { if (open) load(); }, [open, load]);
    const act = async (fn: () => Promise<unknown>, msg: string) => {
        try { await fn(); enqueueSnackbar(msg, { variant: 'success' }); setChanged(true); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Dialog open={open} onClose={() => { onClose(changed); setChanged(false); }} maxWidth="sm" fullWidth data-testid="kms-trash">
            <DialogTitle>סל המחזור — {zone === 'personal' ? 'האזור האישי שלי' : 'האזור הכללי'}</DialogTitle>
            <DialogContent dividers>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>מאמרים שנמחקו נשמרים כאן {DAYS} ימים ואז נמחקים לצמיתות.</Typography>
                {!items.length ? <Typography color="text.secondary" align="center" sx={{ py: 3 }}>סל המחזור ריק</Typography> : (
                    <List>
                        {items.map(it => (
                            <ListItem key={it.id} divider secondaryAction={<Box>
                                <Tooltip title="שחזור"><IconButton color="primary" onClick={() => act(() => api.restoreKmsTrash(it.id), 'המאמר שוחזר')} aria-label="שחזור"><RestoreIcon /></IconButton></Tooltip>
                                <Tooltip title="מחיקה לצמיתות"><IconButton color="error" aria-label="מחיקה לצמיתות"
                                    onClick={() => window.confirm(`למחוק לצמיתות את «${it.title}»? אי אפשר לבטל.`) && act(() => api.deleteKmsTrash(it.id), 'נמחק לצמיתות')}><DeleteForeverIcon /></IconButton></Tooltip>
                            </Box>}>
                                <ListItemText primary={`${it.title} · ${KIND_LABEL[it.kind] || ''}`}
                                    secondary={`נמחק ${it.deleted_at ? new Date(it.deleted_at).toLocaleString('he-IL') : ''} · יימחק לצמיתות בעוד ${left(it.deleted_at)} ימים`} />
                            </ListItem>
                        ))}
                    </List>
                )}
            </DialogContent>
            <DialogActions><Button onClick={() => { onClose(changed); setChanged(false); }}>סגירה</Button></DialogActions>
        </Dialog>
    );
}
