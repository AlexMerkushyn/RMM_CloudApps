import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Box, Button, TextField, Typography, Paper, Grid, FormControlLabel, Checkbox } from '@mui/material';
import { api, SmtpConfig } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';

export const SmtpSettingsPage = () => {
    const { id } = useParams<{ id: string }>();
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const isAdmin = checkPermission(user, 'system.smtp', 'write');

    const [config, setConfig] = useState<Partial<SmtpConfig>>({
        host: '', port: 587, username: '', sender_email: '', recipients: '', use_tls: true, verify_certs: true, password: '' // password field for input
    } as any);

    useEffect(() => {
        if (id) {
            api.getSmtp(id).then(setConfig).catch(() => console.log("No config yet"));
        } else {
            // Global mode
            api.getGlobalSmtp().then(setConfig).catch(() => console.log("No global config yet"));
        }
    }, [id]);

    const handleSave = async () => {
        try {
            if (id) {
                await api.saveSmtp(id, config);
            } else {
                await api.saveGlobalSmtp(config);
            }
            enqueueSnackbar("הגדרות נשמרו בהצלחה", { variant: 'success' });
            navigate('/companies');
        } catch (e) {
            enqueueSnackbar("שגיאה בשמירת הגדרות", { variant: 'error' });
        }
    };

    const handleTest = async () => {
        try {
            enqueueSnackbar("בודק חיבור...", { variant: 'info' });
            if (id) {
                await api.testSmtp(id, config);
            } else {
                await api.testGlobalSmtp(config);
            }
            enqueueSnackbar("החיבור תקין - מייל נשלח בהצלחה", { variant: 'success' });
        } catch (e: any) {
            const msg = e.response?.data?.detail || "שגיאה בחיבור";
            enqueueSnackbar("כישלון בחיבור: " + msg, { variant: 'error' });
        }
    };

    return (
        <Box p={3} maxWidth={600} mx="auto">
            <Typography variant="h4" mb={3}>{id ? "הגדרות SMTP" : "הגדרות SMTP כלליות (ברירת מחדל)"}</Typography>
            <Paper sx={{ p: 3 }}>
                <Grid container spacing={2}>
                    <Grid size={8}>
                        <TextField fullWidth label="שרת" value={config.host} onChange={e => setConfig({ ...config, host: e.target.value })} disabled={!isAdmin} />
                    </Grid>
                    <Grid size={4}>
                        <TextField fullWidth label="פורט" type="number" value={config.port} onChange={e => setConfig({ ...config, port: parseInt(e.target.value) })} disabled={!isAdmin} />
                    </Grid>
                    <Grid size={12}>
                        <TextField fullWidth label="שם משתמש" value={config.username} onChange={e => setConfig({ ...config, username: e.target.value })} disabled={!isAdmin} />
                    </Grid>
                    <Grid size={12}>
                        <TextField fullWidth type="password" label={config.is_password_set ? "סיסמה (מוגדרת, השאר ריק כדי לשמור)" : "סיסמה"}
                            onChange={e => setConfig({ ...config, password: e.target.value } as any)}
                            disabled={!isAdmin}
                        />
                    </Grid>
                    <Grid size={12}>
                        <TextField fullWidth label="אימייל שולח" value={config.sender_email} onChange={e => setConfig({ ...config, sender_email: e.target.value })} disabled={!isAdmin} />
                    </Grid>
                    <Grid size={12}>
                        <TextField fullWidth label="נמענים (מופרדים בפסיק)" value={config.recipients} onChange={e => setConfig({ ...config, recipients: e.target.value })} disabled={!isAdmin} />
                    </Grid>
                    <Grid size={12}>
                        <FormControlLabel
                            control={<Checkbox checked={config.verify_certs !== false} onChange={e => setConfig({ ...config, verify_certs: e.target.checked })} disabled={!isAdmin} />}
                            label="אמת תעודת SSL (מומלץ)"
                        />
                    </Grid>
                    <Grid size={12}>
                        <Box display="flex" gap={2}>
                            {isAdmin && (
                                <Button variant="contained" onClick={handleSave}>שמור הגדרות</Button>
                            )}
                            <Button variant="outlined" type="button" onClick={handleTest}>בדיקת חיבור</Button>
                        </Box>
                    </Grid>
                </Grid>
            </Paper>
        </Box>
    );
};
