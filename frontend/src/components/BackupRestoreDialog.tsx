import React, { useState, useEffect, useCallback } from 'react';
import {
    DialogTitle, DialogContent, DialogActions, Button,
    TextField, Typography, Box, CircularProgress,
    Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Paper,
    IconButton, Divider, Alert, Tooltip
} from '@mui/material';
import RestoreIcon from '@mui/icons-material/Restore';
import BackupIcon from '@mui/icons-material/Backup';
import DeleteIcon from '@mui/icons-material/Delete';
import FolderOpenIcon from '@mui/icons-material/FolderOpen';
import { 
    Switch, FormControlLabel, Select, MenuItem, FormControl, InputLabel
} from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { FolderBrowserDialog } from './FolderBrowserDialog';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from './PermissionGuard';
import { PanelOrDialog } from './Admin/PanelOrDialog';

export const BackupRestoreDialog = ({ open, onClose, inline }: { open: boolean, onClose: () => void, inline?: boolean }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    // Restore replaces the whole database and the directory decides where the server writes: Creator only
    const isSuperuser = !!user?.is_superuser;
    const canWrite = checkPermission(user, 'system.backup', 'write');

    const [backupPath, setBackupPath] = useState('');
    const [autoBackupEnabled, setAutoBackupEnabled] = useState(false);
    const [autoBackupDay, setAutoBackupDay] = useState(7);
    const [autoBackupHour, setAutoBackupHour] = useState(3);
    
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
            setAutoBackupEnabled(settings.auto_backup_enabled);
            setAutoBackupDay(settings.auto_backup_day);
            setAutoBackupHour(settings.auto_backup_hour);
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
            await api.updateBackupSettings({ 
                backup_path: backupPath,
                auto_backup_enabled: autoBackupEnabled,
                auto_backup_day: autoBackupDay,
                auto_backup_hour: autoBackupHour
            });
            enqueueSnackbar("הגדרות גיבוי עודכנו בהצלחה", { variant: 'success' });
            loadBackups(); // Reload list from new path
        } catch (e) {
            enqueueSnackbar("שגיאה בעדכון הגדרות", { variant: 'error' });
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

    const handleDelete = async (filename: string) => {
        if (!window.confirm(`האם אתה בטוח שברצונך למחוק את הגיבוי ${filename}?`)) {
            return;
        }
        try {
            await api.deleteBackup(filename);
            enqueueSnackbar("הגיבוי נמחק בהצלחה", { variant: 'success' });
            loadBackups();
        } catch (e) {
            enqueueSnackbar("שגיאה במחיקת הגיבוי", { variant: 'error' });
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
        <PanelOrDialog inline={inline} open={open} onClose={activeTaskId ? undefined : onClose} maxWidth="md" fullWidth dir="rtl">
            <DialogTitle>גיבוי ושחזור נתונים</DialogTitle>
            <DialogContent>
                <Box mb={4} mt={2}>
                    <Typography variant="h6" gutterBottom>הגדרות גיבוי</Typography>
                    <Box display="flex" gap={2} alignItems="flex-start">
                        <TextField
                            label="נתיв שמירת גיבוי (מקומי/כונן רשת בתוך ה-Container)"
                            value={backupPath}
                            onChange={e => setBackupPath(e.target.value)}
                            fullWidth
                            size="small"
                            helperText="לדוגמה: /app/data/backups או נתיב רשת שמופה ב-Docker"
                            disabled={loadingPath || !!activeTaskId || !isSuperuser}
                        />
                        <Tooltip title={isSuperuser ? "עיון בתיקיות השרת" : "רק Creator יכול לשנות את נתיב הגיבוי"}>
                            <span>
                                <IconButton
                                    onClick={() => setFolderBrowserOpen(true)}
                                    disabled={loadingPath || !!activeTaskId || !isSuperuser}
                                    color="primary"
                                >
                                    <FolderOpenIcon />
                                </IconButton>
                            </span>
                        </Tooltip>
                        <Button variant="outlined" onClick={handleSavePath} disabled={loadingPath || !!activeTaskId || !canWrite}>
                            שמור הגדרות
                        </Button>
                    </Box>

                    <Box mt={2} display="flex" gap={3} alignItems="center" flexWrap="wrap">
                        <FormControlLabel
                            control={
                                <Switch 
                                    checked={autoBackupEnabled} 
                                    onChange={e => setAutoBackupEnabled(e.target.checked)} 
                                    color="primary" 
                                />
                            }
                            label="גיבוי אוטומטי"
                        />
                        
                        <FormControl size="small" sx={{ minWidth: 150 }} disabled={!autoBackupEnabled}>
                            <InputLabel>יום בשבוע</InputLabel>
                            <Select
                                value={autoBackupDay}
                                label="יום בשבוע"
                                onChange={e => setAutoBackupDay(Number(e.target.value))}
                            >
                                <MenuItem value={7}>כל יום</MenuItem>
                                <MenuItem value={0}>יום שני</MenuItem>
                                <MenuItem value={1}>יום שלישי</MenuItem>
                                <MenuItem value={2}>יום רביעי</MenuItem>
                                <MenuItem value={3}>יום חמישי</MenuItem>
                                <MenuItem value={4}>יום שישי</MenuItem>
                                <MenuItem value={5}>יום שבת</MenuItem>
                                <MenuItem value={6}>יום ראשון</MenuItem>
                            </Select>
                        </FormControl>

                        <FormControl size="small" sx={{ minWidth: 100 }} disabled={!autoBackupEnabled}>
                            <InputLabel>שעה (UTC)</InputLabel>
                            <Select
                                value={autoBackupHour}
                                label="שעה (UTC)"
                                onChange={e => setAutoBackupHour(Number(e.target.value))}
                            >
                                {Array.from({ length: 24 }).map((_, i) => (
                                    <MenuItem key={i} value={i}>{String(i).padStart(2, '0')}:00</MenuItem>
                                ))}
                            </Select>
                        </FormControl>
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
                        disabled={!!activeTaskId || loadingPath || !canWrite}
                    >
                        צור גיבוי עכשיו
                    </Button>
                </Box>

                <Divider sx={{ my: 3 }} />

                <Box mb={2}>
                    <Typography variant="h6" gutterBottom>{isSuperuser ? 'שחזור מגיבוי' : 'גיבויים קיימים'}</Typography>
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
                                                <Box display="flex" gap={1}>
                                                    {isSuperuser && (
                                                        <Button
                                                            size="small"
                                                            color="primary"
                                                            variant="outlined"
                                                            startIcon={<RestoreIcon />}
                                                            onClick={() => handleRestore(b.filename)}
                                                            disabled={!!activeTaskId}
                                                        >
                                                            שחזור
                                                        </Button>
                                                    )}
                                                    <IconButton
                                                        size="small"
                                                        color="error"
                                                        onClick={() => handleDelete(b.filename)}
                                                        disabled={!!activeTaskId || !canWrite}
                                                    >
                                                        <DeleteIcon />
                                                    </IconButton>
                                                </Box>
                                            </TableCell>
                                        </TableRow>
                                    ))
                                )}
                            </TableBody>
                        </Table>
                    </TableContainer>
                </Box>

            </DialogContent>
            {!inline && (
                <DialogActions>
                    <Button onClick={onClose} disabled={!!activeTaskId}>סגור</Button>
                </DialogActions>
            )}

            <FolderBrowserDialog
                open={folderBrowserOpen}
                onClose={() => setFolderBrowserOpen(false)}
                onSelect={(path) => setBackupPath(path)}
                initialPath={backupPath}
            />
        </PanelOrDialog>
    );
};
