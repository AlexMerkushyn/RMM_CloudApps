import React, { useEffect, useState } from 'react';
import {
    Box, Button, DialogActions, DialogContent, DialogTitle, IconButton, Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import { Delete as DeleteIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { PanelOrDialog } from '../Admin/PanelOrDialog';
import { api } from '../../api/client';
import type { DomainRecipient } from '../../types/domain';
import { apiErrorText } from '../../utils/passwords';

/** E-mail recipients of the domain notifications; inactive recipients are kept but get nothing. */
export default function RecipientsDialog({ open, canWrite, onClose, inline }: { open: boolean; canWrite: boolean; onClose: () => void; inline?: boolean }) {
    const { enqueueSnackbar } = useSnackbar();
    const [items, setItems] = useState<DomainRecipient[]>([]);
    const [email, setEmail] = useState('');

    const load = () => api.getDomainRecipients().then(setItems)
        .catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת נמענים'), { variant: 'error' }));

    useEffect(() => { if (open) load(); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

    const add = async () => {
        if (!email.trim()) return;
        try {
            await api.createDomainRecipient(email.trim());
            setEmail('');
            load();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בהוספת נמען'), { variant: 'error' });
        }
    };

    const run = async (fn: () => Promise<unknown>, error: string) => {
        try {
            await fn();
            load();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, error), { variant: 'error' });
        }
    };

    return (
        <PanelOrDialog inline={inline} open={open} onClose={onClose} maxWidth="sm" fullWidth>
            {!inline && <DialogTitle>נמעני התראות</DialogTitle>}
            <DialogContent>
                {canWrite && (
                    <Box sx={{ display: 'flex', gap: 1, mt: 1, mb: 2 }}>
                        <TextField size="small" fullWidth placeholder="כתובת מייל" value={email} inputProps={{ dir: 'ltr' }}
                            onChange={e => setEmail(e.target.value)} onKeyDown={e => e.key === 'Enter' && add()} />
                        <Button onClick={add} variant="contained">הוסף</Button>
                    </Box>
                )}
                {items.length === 0 && <Typography color="text.secondary">אין נמענים — התראות לא יישלחו.</Typography>}
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                    {items.map(r => (
                        <Box key={r.id} sx={{ display: 'flex', alignItems: 'center', gap: 1, p: 1, border: 1, borderColor: 'divider', borderRadius: 1 }}>
                            <Typography dir="ltr" sx={{ flexGrow: 1, opacity: r.is_active ? 1 : 0.5, textAlign: 'right' }}>{r.email}</Typography>
                            <Tooltip title={r.is_active ? 'פעיל — לחץ להשהיה' : 'מושהה — לחץ להפעלה'}>
                                <span><Switch size="small" checked={r.is_active} disabled={!canWrite}
                                    onChange={() => run(() => api.toggleDomainRecipient(r.id), 'שגיאה בעדכון נמען')} /></span>
                            </Tooltip>
                            {canWrite && (
                                <IconButton size="small" color="error" onClick={() => run(() => api.deleteDomainRecipient(r.id), 'שגיאה במחיקת נמען')}>
                                    <DeleteIcon fontSize="small" />
                                </IconButton>
                            )}
                        </Box>
                    ))}
                </Box>
            </DialogContent>
            {!inline && <DialogActions><Button onClick={onClose}>סגור</Button></DialogActions>}
        </PanelOrDialog>
    );
}
