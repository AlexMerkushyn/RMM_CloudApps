import React, { useEffect, useState } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions,
    TextField, Button, Typography, Box, Alert
} from '@mui/material';
import { api } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { apiErrorText, PASSWORD_HINT, PASSWORD_MIN_LENGTH } from '../utils/passwords';

interface Props {
    open: boolean;
    /** Forced change after an admin reset / first login: cannot be dismissed */
    forced?: boolean;
    onClose?: () => void;
}

/**
 * Change your own password (the only way a user changes a password; Creator resets others from
 * the users page). The backend ends all other sessions and returns a fresh token for this one.
 */
export const ChangePasswordDialog: React.FC<Props> = ({ open, forced = false, onClose }) => {
    const [oldPassword, setOldPassword] = useState('');
    const [newPassword, setNewPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(false);
    const { enqueueSnackbar } = useSnackbar();
    const { applyToken, logout } = useAuth();

    useEffect(() => {
        if (open) {
            setOldPassword(''); setNewPassword(''); setConfirmPassword(''); setError(null);
        }
    }, [open]);

    const handleSubmit = async () => {
        if (newPassword !== confirmPassword) {
            setError('הסיסמאות אינן תואמות');
            return;
        }
        if (newPassword.length < PASSWORD_MIN_LENGTH) {
            setError(`הסיסמה חייבת להכיל לפחות ${PASSWORD_MIN_LENGTH} תווים`);
            return;
        }
        setLoading(true);
        setError(null);
        try {
            const res = await api.changePassword({ old_password: oldPassword, new_password: newPassword });
            await applyToken(res.access_token);
            enqueueSnackbar('הסיסמה שונתה בהצלחה. חיבורים במכשירים אחרים נותקו', { variant: 'success' });
            onClose?.();
        } catch (err) {
            setError(apiErrorText(err, 'שינוי הסיסמה נכשל'));
        } finally {
            setLoading(false);
        }
    };

    return (
        <Dialog
            open={open}
            maxWidth="xs"
            fullWidth
            disableEscapeKeyDown={forced}
            onClose={forced ? undefined : onClose}
        >
            <DialogTitle>{forced ? 'החלפת סיסמה חובה' : 'שינוי סיסמה'}</DialogTitle>
            <DialogContent>
                <Box display="flex" flexDirection="column" gap={2} mt={1}>
                    {forced && (
                        <Typography variant="body2" color="textSecondary">
                            הסיסמה שלך היא סיסמה זמנית. יש להחליף אותה לפני המשך העבודה.
                        </Typography>
                    )}
                    {error && <Alert severity="error">{error}</Alert>}
                    <TextField
                        label={forced ? 'סיסמה זמנית (נוכחית)' : 'סיסמה נוכחית'}
                        type="password"
                        fullWidth
                        value={oldPassword}
                        onChange={(e) => setOldPassword(e.target.value)}
                        autoFocus
                        autoComplete="current-password"
                    />
                    <TextField
                        label="סיסמה חדשה"
                        type="password"
                        fullWidth
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        helperText={PASSWORD_HINT}
                        autoComplete="new-password"
                    />
                    <TextField
                        label="אימות סיסמה חדשה"
                        type="password"
                        fullWidth
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        autoComplete="new-password"
                    />
                </Box>
            </DialogContent>
            <DialogActions>
                {forced ? (
                    <Button onClick={logout}>יציאה</Button>
                ) : (
                    <Button onClick={onClose}>ביטול</Button>
                )}
                <Button
                    onClick={handleSubmit}
                    variant="contained"
                    color="primary"
                    disabled={loading || !oldPassword || !newPassword || !confirmPassword}
                >
                    {loading ? 'שומר...' : 'שמור סיסמה חדשה'}
                </Button>
            </DialogActions>
        </Dialog>
    );
};
