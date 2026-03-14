import React, { useState, useEffect } from 'react';
import { Box, Typography, Button, Paper, Dialog, DialogTitle, DialogContent, DialogContentText, DialogActions, TextField, IconButton, Tooltip, Chip } from '@mui/material';
import { DataGrid, GridColDef } from '@mui/x-data-grid';
import RefreshIcon from '@mui/icons-material/Refresh';
import DesktopWindowsIcon from '@mui/icons-material/DesktopWindows';
import TerminalIcon from '@mui/icons-material/Terminal';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import GetAppIcon from '@mui/icons-material/GetApp';
import AddIcon from '@mui/icons-material/Add';
import { api } from '../../api/client';
import { useSnackbar } from 'notistack';
import { DeviceModal } from './DeviceModal';

interface RmmDashboardProps {
    companyId: string;
}

export const RmmDashboard: React.FC<RmmDashboardProps> = ({ companyId }) => {
    const [devices, setDevices] = useState<any[]>([]);
    const [loading, setLoading] = useState(false);
    const [tokenDialogOpen, setTokenDialogOpen] = useState(false);
    const [installCommand, setInstallCommand] = useState('');
    const [terminalOpen, setTerminalOpen] = useState(false);
    const [selectedDevice, setSelectedDevice] = useState<{ id: string, name: string } | null>(null);
    const { enqueueSnackbar } = useSnackbar();

    const loadDevices = async () => {
        setLoading(true);
        try {
            const data = await api.getRmmDevices(companyId);
            setDevices(data);
        } catch (error) {
            enqueueSnackbar('שגיאה в טעינת מכשירים', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    };

    const handleDownloadInstaller = () => {
        window.open(`/api/rmm/download-installer/${companyId}`, '_blank');
    };

    useEffect(() => {
        loadDevices();
    }, [companyId]);

    const handleGenerateToken = async () => {
        try {
            const data = await api.generateRmmInstallToken(companyId);
            const serverUrl = window.location.origin.replace('http', 'ws'); // Simplified
            const cmd = `python agent.py --server ${serverUrl} --token ${data.install_token}`;
            setInstallCommand(cmd);
            setTokenDialogOpen(true);
        } catch (error) {
            enqueueSnackbar('שגיאה ביצירת אסימון התקנה', { variant: 'error' });
        }
    };

    const handleCopyCommand = () => {
        navigator.clipboard.writeText(installCommand);
        enqueueSnackbar('הפקודה הועתקה ללוח', { variant: 'success' });
    };

    const columns: GridColDef[] = [
        { field: 'hostname', headerName: 'שם מחשב', flex: 1 },
        { field: 'os_info', headerName: 'מערכת הפעלה', flex: 1 },
        { field: 'ip_address', headerName: 'כתובת IP', width: 150 },
        { 
            field: 'status', 
            headerName: 'סטטוס', 
            width: 130,
            renderCell: (params) => (
                <Chip 
                    label={params.value === 'online' ? 'מחובר' : 'מנותק'} 
                    color={params.value === 'online' ? 'success' : 'default'}
                    size="small"
                />
            )
        },
        { field: 'last_seen', headerName: 'נראה לאחרונה', width: 200 },
        {
            field: 'actions',
            headerName: 'פעולות',
            width: 150,
            sortable: false,
            renderCell: (params) => (
                <Box>
                    <Tooltip title="Terminal">
                        <IconButton size="small" onClick={() => {
                            setSelectedDevice({ id: params.row.id || params.row.device_id, name: params.row.hostname });
                            setTerminalOpen(true);
                        }}>
                            <TerminalIcon fontSize="small" />
                        </IconButton>
                    </Tooltip>
                    <Tooltip title="Remote Desktop">
                        <IconButton size="small">
                            <DesktopWindowsIcon fontSize="small" />
                        </IconButton>
                    </Tooltip>
                </Box>
            )
        }
    ];

    return (
        <Box p={2} height="100%" display="flex" flexDirection="column">
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
                <Typography variant="h5">ניהול מכשירי RMM</Typography>
                <Box sx={{ display: 'flex', gap: 2 }}>
                    <IconButton onClick={loadDevices} sx={{ mr: 1 }}>
                        <RefreshIcon />
                    </IconButton>
                    <Button 
                        variant="outlined" 
                        startIcon={<GetAppIcon />}
                        onClick={handleDownloadInstaller}
                    >
                        הורד אינסטלר מוגדר מראש
                    </Button>
                    <Button 
                        variant="contained" 
                        startIcon={<AddIcon />} 
                        onClick={handleGenerateToken}
                    >
                        הוסף מכשיר חדש
                    </Button>
                </Box>
            </Box>

            <Paper sx={{ flex: 1, width: '100%', overflow: 'hidden' }}>
                <DataGrid
                    rows={devices}
                    columns={columns}
                    loading={loading}
                    disableRowSelectionOnClick
                    hideFooterSelectedRowCount
                    localeText={{
                        noRowsLabel: 'לא נמצאו מכשירים',
                    }}
                    sx={{
                        '& .MuiDataGrid-columnHeaders': {
                            backgroundColor: 'background.default',
                        }
                    }}
                />
            </Paper>

            <Dialog open={tokenDialogOpen} onClose={() => setTokenDialogOpen(false)} maxWidth="md" fullWidth>
                <DialogTitle>התקנת סוכן RMM חדש</DialogTitle>
                <DialogContent>
                    <DialogContentText mb={2}>
                        כדי לחבר מכשיר חדש, יש להריץ את פקודת ההתקנה הבאה ב-Command Prompt (כמנהל) או להוריד את קובץ ההתקנה.
                    </DialogContentText>
                    <Box display="flex" alignItems="center">
                        <TextField
                            fullWidth
                            variant="outlined"
                            size="small"
                            value={installCommand}
                            InputProps={{
                                readOnly: true,
                            }}
                        />
                        <Tooltip title="העתק פקודה">
                            <IconButton onClick={handleCopyCommand} sx={{ ml: 1 }}>
                                <ContentCopyIcon />
                            </IconButton>
                        </Tooltip>
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setTokenDialogOpen(false)}>סגור</Button>
                </DialogActions>
            </Dialog>

            <DeviceModal 
                open={terminalOpen} 
                onClose={() => setTerminalOpen(false)} 
                deviceId={selectedDevice?.id || ''} 
                deviceName={selectedDevice?.name || ''} 
            />
        </Box>
    );
};
