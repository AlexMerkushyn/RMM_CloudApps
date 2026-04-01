import React, { useState } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions,
    TextField, Button, Typography, Box, Alert
} from '@mui/material';
import { api } from '../api/client';
import { useSnackbar } from 'notistack';

interface Props {
    open: boolean;
    onSuccess: () => void;
}

export const ForcePasswordChangeModal: React.FC<Props> = ({ open, onSuccess }) => {
    const [oldPassword, setOldPassword] = useState('');
    const [newPassword, setNewPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(false);
    const { enqueueSnackbar } = useSnackbar();

    const handleSubmit = async () => {
        if (newPassword !== confirmPassword) {
            setError('הסיסמאות אינן תואמות');
            return;
        }
        if (newPassword.length < 6) {
            setError('הסיסמה חייבת להכיל לפחות 6 תווים');
            return;
        }

        setLoading(true);
        setError(null);
        try {
            await api.changePassword({
                old_password: oldPassword,
                new_password: newPassword
            });
            enqueueSnackbar('הסיסמה שונתה בהצלחה', { variant: 'success' });
            onSuccess();
        } catch (err: any) {
            setError(err.response?.data?.detail || 'שינוי הסיסמה נכשל');
        } finally {
            setLoading(false);
        }
    };

    return (
        <Dialog 
            open={open} 
            maxWidth="xs" 
            fullWidth 
            disableEscapeKeyDown
            onClose={(event, reason) => {
                if (reason !== 'backdropClick') {
                    // Prevent closing by clicking outside or pressing escape
                }
            }}
        >
            <DialogTitle>החלפת סיסמה חובה</DialogTitle>
            <DialogContent>
                <Box display="flex" flexDirection="column" gap={2} mt={1}>
                    <Typography variant="body2" color="textSecondary">
                        מנהל המערכת הגדיר שעליך להחליף את הסיסמה לפני המשך העבודה.
                    </Typography>
                    
                    {error && <Alert severity="error">{error}</Alert>}

                    <TextField
                        label="סיסמה נוכחית"
                        type="password"
                        fullWidth
                        value={oldPassword}
                        onChange={(e) => setOldPassword(e.target.value)}
                        autoFocus
                    />
                    <TextField
                        label="סיסמה חדשה"
                        type="password"
                        fullWidth
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                    />
                    <TextField
                        label="אימות סיסמה חדשה"
                        type="password"
                        fullWidth
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                    />
                </Box>
            </DialogContent>
            <DialogActions>
                <Button 
                    onClick={handleSubmit} 
                    variant="contained" 
                    color="primary" 
                    fullWidth
                    disabled={loading || !oldPassword || !newPassword || !confirmPassword}
                >
                    {loading ? 'שומר...' : 'שמור סיסמה חדשה'}
                </Button>
            </DialogActions>
        </Dialog>
    );
};
