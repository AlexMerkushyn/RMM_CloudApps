import React, { useEffect, useRef, useState } from 'react';
import { Dialog, DialogTitle, DialogContent, IconButton, Box, Tabs, Tab, Button } from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import { Terminal } from 'xterm';
import { FitAddon } from 'xterm-addon-fit';
import 'xterm/css/xterm.css';
import { DataGrid, GridColDef } from '@mui/x-data-grid';

interface DeviceModalProps {
    open: boolean;
    onClose: () => void;
    deviceId: string;
    deviceName: string;
}

interface TabPanelProps {
    children?: React.ReactNode;
    index: number;
    value: number;
}

function CustomTabPanel(props: TabPanelProps) {
    const { children, value, index, ...other } = props;
    return (
        <div
            role="tabpanel"
            hidden={value !== index}
            id={`device-tabpanel-${index}`}
            {...other}
            style={{ height: '100%', display: value === index ? 'flex' : 'none', flexDirection: 'column' }}
        >
            {value === index && (
                <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                    {children}
                </Box>
            )}
        </div>
    );
}

export const DeviceModal: React.FC<DeviceModalProps> = ({ open, onClose, deviceId, deviceName }) => {
    const [tabIndex, setTabIndex] = useState(0);

    // Terminal Refs
    const terminalRef = useRef<HTMLDivElement>(null);
    const termInstance = useRef<Terminal | null>(null);
    const fitAddon = useRef<FitAddon | null>(null);
    const wsTerm = useRef<WebSocket | null>(null);
    const [termConnected, setTermConnected] = useState(false);

    // UI Refs (Software / Patches)
    const wsUI = useRef<WebSocket | null>(null);
    const [software, setSoftware] = useState<any[]>([]);
    const [patches, setPatches] = useState<any[]>([]);
    const [uiConnected, setUiConnected] = useState(false);

    // Terminal Initialization (Only when tabIndex === 0)
    useEffect(() => {
        if (!open || !deviceId || tabIndex !== 0) return;

        if (!termInstance.current && terminalRef.current) {
            const term = new Terminal({
                cursorBlink: true,
                theme: { background: '#1e1e1e' },
                fontFamily: 'Consolas, "Courier New", monospace',
                fontSize: 14,
            });
            const fit = new FitAddon();
            term.loadAddon(fit);
            term.open(terminalRef.current);
            fit.fit();
            
            termInstance.current = term;
            fitAddon.current = fit;
            term.writeln(`Connecting to ${deviceName} terminal...`);

            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const wsUrl = `${protocol}//${window.location.host}/api/ws/rmm/${deviceId}/terminal`;
            const socket = new WebSocket(wsUrl);
            wsTerm.current = socket;

            socket.onopen = () => {
                setTermConnected(true);
                term.writeln('\r\nConnected.\r\n');
            };
            socket.onmessage = (event) => term.write(event.data);
            socket.onclose = () => {
                setTermConnected(false);
                term.writeln('\r\nConnection closed.\r\n');
            };

            term.onData((data) => {
                if (socket.readyState === WebSocket.OPEN) {
                    socket.send(data);
                }
            });

            const handleResize = () => fit.fit();
            window.addEventListener('resize', handleResize);

            return () => {
                window.removeEventListener('resize', handleResize);
                if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
                    socket.close();
                }
                term.dispose();
                termInstance.current = null;
                wsTerm.current = null;
                setTermConnected(false);
            };
        }
    }, [open, deviceId, deviceName, tabIndex]);

    // UI WebSocket Initialization
    useEffect(() => {
        if (!open || !deviceId) return;

        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/api/ws/rmm/${deviceId}/ui`;
        const socket = new WebSocket(wsUrl);
        wsUI.current = socket;

        socket.onopen = () => setUiConnected(true);
        socket.onclose = () => setUiConnected(false);
        socket.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                if (data.type === 'software_inventory') {
                    setSoftware(data.data || []);
                } else if (data.type === 'missing_patches') {
                    setPatches(data.data || []);
                }
            } catch (e) {
                console.error("Failed to parse UI message", e);
            }
        };

        return () => {
            if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
                socket.close();
            }
            wsUI.current = null;
            setUiConnected(false);
        };
    }, [open, deviceId]);

    const requestSoftware = () => {
        if (wsUI.current?.readyState === WebSocket.OPEN) {
            setSoftware([]);
            wsUI.current.send(JSON.stringify({ type: 'get_software' }));
        }
    };

    const requestPatches = () => {
        if (wsUI.current?.readyState === WebSocket.OPEN) {
            setPatches([]);
            wsUI.current.send(JSON.stringify({ type: 'check_updates' }));
        }
    };

    const softwareCols: GridColDef[] = [
        { field: 'name', headerName: 'שם התוכנה', flex: 1 },
        { field: 'version', headerName: 'גרסה', width: 150 },
        { field: 'publisher', headerName: 'מפתח', width: 200 },
        { field: 'install_date', headerName: 'תאריך התקנה', width: 150 },
    ];

    const patchCols: GridColDef[] = [
        { field: 'Title', headerName: 'תיאור', flex: 1 },
        { field: 'KBArticleIDs', headerName: 'KB ID', width: 150 },
        { field: 'IsDownloaded', headerName: 'הורד', width: 100, type: 'boolean' },
    ];

    return (
        <Dialog 
            open={open} 
            onClose={onClose} 
            maxWidth="lg" 
            fullWidth
            PaperProps={{
                sx: { height: '80vh', display: 'flex', flexDirection: 'column', bgcolor: '#1e1e1e', color: 'white' }
            }}
        >
            <DialogTitle sx={{ m: 0, p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid #333' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                    <Box>
                        {deviceName} {uiConnected ? '(מחובר)' : '(מנותק)'}
                    </Box>
                    <Button 
                        size="small" 
                        variant="outlined" 
                        color="primary" 
                        disabled={!uiConnected}
                        onClick={async () => {
                            if (window.confirm('האם אתה בטוח שברצונך לעדכן את הסוכן? הוא יתנתק לכמה שניות.')) {
                                try {
                                    await fetch(`/api/rmm/device/${deviceId}/trigger-update`, { method: 'POST' });
                                    alert('עדכון נשלח לסוכן.');
                                } catch (e) {
                                    alert('שגיאה בשליחת עדכון.');
                                }
                            }
                        }}
                    >
                        עדכן סוכן (Update)
                    </Button>
                </Box>
                <IconButton aria-label="close" onClick={onClose} sx={{ color: 'grey.500' }}>
                    <CloseIcon />
                </IconButton>
            </DialogTitle>
            
            <Tabs value={tabIndex} onChange={(_, nv) => setTabIndex(nv)} sx={{ borderBottom: 1, borderColor: 'divider' }} textColor="inherit" indicatorColor="primary">
                <Tab label={`Terminal ${termConnected ? '🟢' : '🔴'}`} />
                <Tab label="תוכנות (Software)" />
                <Tab label="עדכונים (Patches)" />
            </Tabs>

            <DialogContent dividers sx={{ p: 0, flex: 1, overflow: 'hidden', bgcolor: '#1e1e1e' }}>
                <CustomTabPanel value={tabIndex} index={0}>
                    <Box ref={terminalRef} sx={{ width: '100%', height: '100%', '.xterm': { padding: '10px' } }} />
                </CustomTabPanel>
                
                <CustomTabPanel value={tabIndex} index={1}>
                    <Box sx={{ p: 2, display: 'flex', gap: 2 }}>
                        <Button variant="contained" onClick={requestSoftware} disabled={!uiConnected}>
                            רענן רשימת תוכנות
                        </Button>
                    </Box>
                    <Box sx={{ flex: 1, p: 2, pt: 0, bgcolor: 'background.paper' }}>
                        <DataGrid 
                            rows={software} 
                            columns={softwareCols} 
                            getRowId={(r) => r.name + r.version}
                            disableRowSelectionOnClick
                            density="compact"
                        />
                    </Box>
                </CustomTabPanel>

                <CustomTabPanel value={tabIndex} index={2}>
                    <Box sx={{ p: 2, display: 'flex', gap: 2 }}>
                        <Button variant="contained" onClick={requestPatches} disabled={!uiConnected}>
                            סרוק עדכונים חסרים
                        </Button>
                        <Button variant="contained" color="error" disabled={!uiConnected || patches.length === 0} onClick={() => {
                            if (window.confirm('האם אתה בטוח שברצונך להתקין את כל העדכונים? זה עלול לקחת זמן רב.')) {
                                wsUI.current?.send(JSON.stringify({ type: 'install_updates' }));
                            }
                        }}>
                            התקן הכל
                        </Button>
                    </Box>
                    <Box sx={{ flex: 1, p: 2, pt: 0, bgcolor: 'background.paper' }}>
                        <DataGrid 
                            rows={patches} 
                            columns={patchCols} 
                            getRowId={(r) => r.Title}
                            disableRowSelectionOnClick
                            density="compact"
                        />
                    </Box>
                </CustomTabPanel>
            </DialogContent>
        </Dialog>
    );
};
