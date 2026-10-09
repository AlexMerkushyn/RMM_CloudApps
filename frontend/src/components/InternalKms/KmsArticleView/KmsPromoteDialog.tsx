/**
 * «הצעה לאזור הכללי»: the owner of a personal article asks to move it to the organization's general zone; a user with
 * «אישור העברה לאזור הכללי» (kms.approve) decides (backend POST /kms/articles/{id}/promote).
 */
import React, { useEffect, useState } from 'react';
import { Alert, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import { useAuth } from '../../../contexts/AuthContext';
import { checkPermission } from '../../PermissionGuard';
import type { KmsFolder } from '../../../types/kms';
import { apiErrorText } from '../../../utils/passwords';

export function KmsPromoteDialog({ articleId, title, open, onClose }: { articleId: string; title: string; open: boolean; onClose: (sent: boolean) => void }) {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canSeeGeneral = checkPermission(user, 'kms.general', 'read');
    const [folders, setFolders] = useState<KmsFolder[]>([]);
    const [folder, setFolder] = useState('');
    const [note, setNote] = useState('');
    const [keep, setKeep] = useState(true);
    const [busy, setBusy] = useState(false);
    useEffect(() => { if (open && canSeeGeneral) api.getKmsFolders('general').then(setFolders).catch(() => setFolders([])); }, [open, canSeeGeneral]);
    const send = async () => {
        setBusy(true);
        try {
            await api.requestKmsPromotion(articleId, { note: note.trim() || undefined, target_folder_id: folder || null, keep_copy: keep });
            enqueueSnackbar('הבקשה נשלחה לאישור', { variant: 'success' });
            onClose(true);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שליחת הבקשה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    return (
        <Dialog open={open} onClose={() => onClose(false)} maxWidth="sm" fullWidth data-testid="kms-promote-dialog">
            <DialogTitle>הצעה לאזור הכללי</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }}>
                <Typography variant="body2">«{title}» יישלח לאישור. אחרי האישור ייווצר עותק באזור הכללי, וכל מי שיש לו גישה לאזור הכללי יראה אותו (את/ה תופיע/י כמחבר/ת).</Typography>
                {canSeeGeneral && (
                    <TextField select label="תיקייה מוצעת באזור הכללי" value={folder} onChange={e => setFolder(e.target.value)} helperText="המאשר יכול לבחור אחרת">
                        <MenuItem value="">בלי הצעה</MenuItem>
                        {folders.map(f => <MenuItem key={f.id} value={f.id}>{f.name}</MenuItem>)}
                    </TextField>
                )}
                <TextField label="הערה למאשר" multiline minRows={2} value={note} onChange={e => setNote(e.target.value)} placeholder="למה זה שימושי לכולם, למי זה מיועד" />
                <FormControlLabel control={<Checkbox checked={keep} onChange={e => setKeep(e.target.checked)} />}
                    label="להשאיר גם עותק באזור האישי שלי" />
                {!keep && <Alert severity="info" sx={{ py: 0 }}>אחרי האישור המאמר האישי יעבור לסל המחזור שלך (אפשר לשחזר 30 יום).</Alert>}
            </DialogContent>
            <DialogActions>
                <Button onClick={() => onClose(false)}>ביטול</Button>
                <Button variant="contained" onClick={send} disabled={busy} data-testid="kms-promote-send">שליחה לאישור</Button>
            </DialogActions>
        </Dialog>
    );
}
