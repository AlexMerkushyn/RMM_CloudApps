import React, { useState, useEffect, useCallback } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions, Button,
    TextField, Typography, Box, CircularProgress,
    Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Paper,
    IconButton, Divider, Alert, Tooltip
} from '@mui/material';
import RestoreIcon from '@mui/icons-material/Restore';
import BackupIcon from '@mui/icons-material/Backup';
import FolderOpenIcon from '@mui/icons-material/FolderOpen';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { FolderBrowserDialog } from './FolderBrowserDialog';

export const BackupRestoreDialog = ({ open, onClose }: { open: boolean, onClose: () => void }) => {
    const { enqueueSnackbar } = useSnackbar();

    const [backupPath, setBackupPath] = useState('');
    const [loadingPath, setLoadingPath] = useState(false);

    const [backups, setBackups] = useState<any[]>([]);
    const [loadingBackups, setLoadingBackups] = useState(false);

    const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
    const [taskType, setTaskType] = useState<'backup' | 'restore' | null>(null);
    const [folderBrowserOpen, setFolderBrowserOpen] = useState(false);

    const loadSettings = async () => {
        try {
            setLoadingPath(true);
            const settings = await api.getBackupSettings();
            setBackupPath(settings.backup_path);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת הגדרות גיבוי", { variant: 'error' });
        } finally {
            setLoadingPath(false);
        }
    };

    const loadBackups = async () => {
        try {
            setLoadingBackups(true);
            const data = await api.listBackups();
            setBackups(data);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת רשימת הגיבויים", { variant: 'error' });
        } finally {
            setLoadingBackups(false);
        }
    };

    useEffect(() => {
        if (open) {
            loadSettings();
            loadBackups();
        }
    }, [open]);

    const handleSavePath = async () => {
        try {
            setLoadingPath(true);
            await api.updateBackupSettings({ backup_path: backupPath });
            enqueueSnackbar("נתיב גיבוי עודכן בהצלחה", { variant: 'success' });
            loadBackups(); // Reload list from new path
        } catch (e) {
            enqueueSnackbar("שגיאה בעדכון נתיב", { variant: 'error' });
        } finally {
            setLoadingPath(false);
        }
    };

    const handleCreateBackup = async () => {
        try {
            const res = await api.createBackup();
            setActiveTaskId(res.task_id);
            setTaskType('backup');
            enqueueSnackbar("הגיבוי התחיל בהצלחה", { variant: 'info' });
        } catch (e) {
            enqueueSnackbar("שגיאה ביצירת הגיבוי", { variant: 'error' });
        }
    };

    const handleRestore = async (filename: string) => {
        if (!window.confirm(`האם אתה בטוח שברצונך לשחזר מגיבוי ${filename}? פעולה זו תחליף את כל הנתונים הנוכחיים ולא ניתן לבטלה.`)) {
            return;
        }
        try {
            const res = await api.restoreBackup(filename);
            setActiveTaskId(res.task_id);
            setTaskType('restore');
            enqueueSnackbar("השחזור התחיל בהצלחה", { variant: 'info' });
        } catch (e) {
            enqueueSnackbar("שגיאה בהתחלת השחזור", { variant: 'error' });
        }
    };

    // Poll task status
    useEffect(() => {
        if (!activeTaskId) return;

        const interval = setInterval(async () => {
            try {
                const res = await api.getBackupStatus(activeTaskId);
                if (res.status === 'SUCCESS') {
                    setActiveTaskId(null);
                    setTaskType(null);
                    if (res.result?.status === 'success') {
                        enqueueSnackbar(taskType === 'backup' ? "הגיבוי הושלם בהצלחה!" : "השחזור הושלם בהצלחה!", { variant: 'success' });
                        loadBackups();
                    } else {
                        enqueueSnackbar(`שגיאה ב${taskType === 'backup' ? 'גיבוי' : 'שחזור'}: ${res.result?.message || 'Unknown error'} `, { variant: 'error' });
                    }
                } else if (res.status === 'FAILURE') {
                    setActiveTaskId(null);
                    setTaskType(null);
                    enqueueSnackbar(`Task failed.`, { variant: 'error' });
                }
            } catch (e) {
                console.error("Polling error", e);
            }
        }, 2000);

        return () => clearInterval(interval);
    }, [activeTaskId, taskType]);

    const formatSize = (bytes: number) => {
        const mb = bytes / (1024 * 1024);
        return `${mb.toFixed(2)} MB`;
    };

    return (
        <Dialog open={open} onClose={activeTaskId ? undefined : onClose} maxWidth="md" fullWidth dir="rtl">
            <DialogTitle>גיבוי ושחזור נתונים</DialogTitle>
            <DialogContent>
                <Box mb={4} mt={2}>
                    <Typography variant="h6" gutterBottom>הגדרות גיבוי</Typography>
                    <Box display="flex" gap={2} alignItems="flex-start">
                        <TextField
                            label="נתיב שמירת גיבוי (מקומי/כונן רשת בתוך ה-Container)"
                            value={backupPath}
                            onChange={e => setBackupPath(e.target.value)}
                            fullWidth
                            size="small"
                            helperText="לדוגמה: /app/data/backups או נתיב רשת שמופה ב-Docker"
                            disabled={loadingPath || !!activeTaskId}
                        />
                        <Tooltip title="עיון בתיקיות השרת">
                            <span>
                                <IconButton
                                    onClick={() => setFolderBrowserOpen(true)}
                                    disabled={loadingPath || !!activeTaskId}
                                    color="primary"
                                >
                                    <FolderOpenIcon />
                                </IconButton>
                            </span>
                        </Tooltip>
                        <Button variant="outlined" onClick={handleSavePath} disabled={loadingPath || !!activeTaskId}>
                            שמור נתיב
                        </Button>
                    </Box>
                </Box>

                <Divider sx={{ my: 3 }} />

                <Box mb={4}>
                    <Typography variant="h6" gutterBottom>יצירת גיבוי</Typography>
                    <Alert severity="info" sx={{ mb: 2 }}>
                        גיבוי ישמר בנתיב שהוגדר לעיל. התהליך עשוי לקחת מספר דקות.
                    </Alert>
                    <Button
                        variant="contained"
                        color="primary"
                        startIcon={activeTaskId && taskType === 'backup' ? <CircularProgress size={20} color="inherit" /> : <BackupIcon />}
                        onClick={handleCreateBackup}
                        disabled={!!activeTaskId || loadingPath}
                    >
                        צור גיבוי עכשיו
                    </Button>
                </Box>

                <Divider sx={{ my: 3 }} />

                <Box mb={2}>
                    <Typography variant="h6" gutterBottom>שחזור מגיבוי</Typography>
                    {activeTaskId && taskType === 'restore' && (
                        <Alert severity="warning" sx={{ mb: 2 }}>
                            מבצע שחזור, אנא המתן... לא לרענן את העמוד.
                            <CircularProgress size={20} sx={{ ml: 2, verticalAlign: 'middle' }} />
                        </Alert>
                    )}
                    <TableContainer component={Paper} variant="outlined">
                        <Table size="small">
                            <TableHead>
                                <TableRow>
                                    <TableCell>שם קובץ</TableCell>
                                    <TableCell>תאריך יצירה</TableCell>
                                    <TableCell>גודל</TableCell>
                                    <TableCell>פעולות</TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {loadingBackups ? (
                                    <TableRow>
                                        <TableCell colSpan={4} align="center"><CircularProgress size={24} /></TableCell>
                                    </TableRow>
                                ) : backups.length === 0 ? (
                                    <TableRow>
                                        <TableCell colSpan={4} align="center">לא נמצאו קבצי גיבוי בנתיב המוגדר</TableCell>
                                    </TableRow>
                                ) : (
                                    backups.map(b => (
                                        <TableRow key={b.filename}>
                                            <TableCell>{b.filename}</TableCell>
                                            <TableCell>{new Date(b.created_at).toLocaleString('he-IL')}</TableCell>
                                            <TableCell>{formatSize(b.size)}</TableCell>
                                            <TableCell>
                                                <Button
                                                    size="small"
                                                    color="error"
                                                    startIcon={<RestoreIcon />}
                                                    onClick={() => handleRestore(b.filename)}
                                                    disabled={!!activeTaskId}
                                                >
                                                    שחזר
                                                </Button>
                                            </TableCell>
                                        </TableRow>
                                    ))
                                )}
                            </TableBody>
                        </Table>
                    </TableContainer>
                </Box>

            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={!!activeTaskId}>סגור</Button>
            </DialogActions>

            <FolderBrowserDialog
                open={folderBrowserOpen}
                onClose={() => setFolderBrowserOpen(false)}
                onSelect={(path) => setBackupPath(path)}
                initialPath={backupPath}
            />
        </Dialog>
    );
};
