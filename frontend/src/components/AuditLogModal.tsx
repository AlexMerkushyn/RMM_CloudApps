import React, { useEffect, useState } from 'react';
import {
    Dialog, DialogTitle, DialogContent, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, Paper, Typography, Box,
    TextField, MenuItem, Select, FormControl, InputLabel, CircularProgress,
    Chip, Button, DialogActions, Tooltip
} from '@mui/material';
import { useAuth } from '../contexts/AuthContext';
import { api, AuditLog } from '../api/client';
import { format } from 'date-fns';
import SecurityIcon from '@mui/icons-material/Security';
import SearchIcon from '@mui/icons-material/Search';

interface AuditLogModalProps {
    open: boolean;
    onClose: () => void;
}

const AuditLogModal: React.FC<AuditLogModalProps> = ({ open, onClose }) => {
    const [logs, setLogs] = useState<AuditLog[]>([]);
    const [loading, setLoading] = useState(false);
    const [filterStatus, setFilterStatus] = useState<string>('all');
    const [filterUser, setFilterUser] = useState<string>('');
    const [cleanupDays, setCleanupDays] = useState<number>(180);
    const [cleaning, setCleaning] = useState(false);
    // Only Creator may delete audit history, and never the last 90 days (backend: routers/audit.py)
    const { user } = useAuth();
    const canCleanup = !!user?.is_superuser;
    const MIN_RETENTION_DAYS = 90;

    const fetchLogs = async () => {
        setLoading(true);
        try {
            const params: any = { limit: 200 };
            if (filterStatus !== 'all') params.status = parseInt(filterStatus);
            if (filterUser) params.user_name = filterUser;
            
            const data = await api.getAuditLogs(params);
            setLogs(data);
        } catch (error) {
            console.error('Failed to fetch audit logs', error);
        } finally {
            setLoading(false);
        }
    };

    const handleCleanup = async () => {
        if (!window.confirm(`האם אתה בטוח שברצונך למחוק את כל הלוגים הישנים מ-${cleanupDays} ימים?`)) {
            return;
        }
        setCleaning(true);
        try {
            const result = await api.cleanupAuditLogs(cleanupDays);
            alert(`בוצע בהצלחה. נמחקו ${result.deleted_count} רשומות.`);
            fetchLogs();
        } catch (error) {
            console.error('Failed to cleanup audit logs', error);
            alert('הפעולה נכשלה');
        } finally {
            setCleaning(false);
        }
    };

    useEffect(() => {
        if (open) {
            fetchLogs();
        }
    }, [open, filterStatus, filterUser]);

    const getStatusColor = (status: number) => {
        if (status === 200) return 'success';
        if (status === 403 || status === 401) return 'error';
        return 'warning';
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth>
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <SecurityIcon color="primary" />
                <Typography variant="h6">יומן ביקורת (Audit Logs)</Typography>
            </DialogTitle>
            <DialogContent dividers>
                <Box mb={3} display="flex" gap={2}>
                    <TextField
                        size="small"
                        label="חפש לפי שם משתמש"
                        value={filterUser}
                        onChange={(e) => setFilterUser(e.target.value)}
                        placeholder="שם משתמש..."
                        InputProps={{
                            startAdornment: <SearchIcon fontSize="small" sx={{ mr: 1, color: 'action.active' }} />,
                        }}
                    />
                    <FormControl size="small" sx={{ minWidth: 150 }}>
                        <InputLabel>סטטוס</InputLabel>
                        <Select
                            value={filterStatus}
                            label="סטטוס"
                            onChange={(e) => setFilterStatus(e.target.value)}
                        >
                            <MenuItem value="all">כל הסטטוסים</MenuItem>
                            <MenuItem value="200">200 OK</MenuItem>
                            <MenuItem value="403">403 Forbidden</MenuItem>
                            <MenuItem value="401">401 Unauthorized</MenuItem>
                        </Select>
                    </FormControl>
                    <Button variant="outlined" onClick={fetchLogs} disabled={loading}>
                        רענן
                    </Button>
                    <Box sx={{ flexGrow: 1 }} />
                    {canCleanup && (
                    <Box display="flex" gap={1} alignItems="center" sx={{ border: '1px dashed #ccc', p: 1, borderRadius: 1 }}>
                        <TextField
                            size="small"
                            type="number"
                            label="ימים לשמור"
                            value={cleanupDays}
                            inputProps={{ min: MIN_RETENTION_DAYS }}
                            helperText={`מינימום ${MIN_RETENTION_DAYS}`}
                            onChange={(e) => setCleanupDays(parseInt(e.target.value))}
                            sx={{ width: 100 }}
                        />
                        <Button 
                            variant="contained" 
                            color="error" 
                            size="small"
                            onClick={handleCleanup} 
                            disabled={cleaning || isNaN(cleanupDays) || cleanupDays < MIN_RETENTION_DAYS}
                        >
                            {cleaning ? 'מנקה...' : 'ניקוי לוגים'}
                        </Button>
                    </Box>
                    )}
                </Box>

                {loading ? (
                    <Box display="flex" justifyContent="center" p={5}>
                        <CircularProgress />
                    </Box>
                ) : (
                    <TableContainer component={Paper} sx={{ maxHeight: 500 }}>
                        <Table stickyHeader size="small">
                            <TableHead>
                                <TableRow>
                                    <TableCell>זמן</TableCell>
                                    <TableCell>משתמש</TableCell>
                                    <TableCell>פעולה</TableCell>
                                    <TableCell>מודול</TableCell>
                                    <TableCell>סטטוס</TableCell>
                                    <TableCell>IP</TableCell>
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {logs.map((log) => (
                                    <TableRow 
                                        key={log.id} 
                                        sx={log.status >= 400 ? { backgroundColor: 'rgba(211, 47, 47, 0.04)' } : {}}
                                    >
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                            {format(new Date(log.timestamp), 'dd/MM/yyyy HH:mm:ss')}
                                        </TableCell>
                                        <TableCell>
                                            <Typography variant="body2" fontWeight="bold">
                                                {log.user_name || 'מערכת / אנונימי'}
                                            </Typography>
                                        </TableCell>
                                        <TableCell sx={{ maxWidth: 250, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                            {log.details ? (
                                                <Tooltip title={<pre style={{ margin: 0, direction: 'ltr', whiteSpace: 'pre-wrap' }}>{JSON.stringify(log.details, null, 2)}</pre>}>
                                                    <span style={{ textDecoration: 'underline dotted' }}>{log.action}</span>
                                                </Tooltip>
                                            ) : log.action}
                                        </TableCell>
                                        <TableCell>
                                            <Chip label={log.module || '-'} size="small" variant="outlined" />
                                        </TableCell>
                                        <TableCell>
                                            <Chip 
                                                label={log.status} 
                                                color={getStatusColor(log.status)} 
                                                size="small" 
                                            />
                                        </TableCell>
                                        <TableCell sx={{ color: 'text.secondary' }}>
                                            {log.ip_address}
                                        </TableCell>
                                    </TableRow>
                                ))}
                                {logs.length === 0 && (
                                    <TableRow>
                                        <TableCell colSpan={6} align="center" sx={{ py: 3 }}>
                                            לא נמצאו רשומות
                                        </TableCell>
                                    </TableRow>
                                )}
                            </TableBody>
                        </Table>
                    </TableContainer>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>סגור</Button>
            </DialogActions>
        </Dialog>
    );
};

export default AuditLogModal;
