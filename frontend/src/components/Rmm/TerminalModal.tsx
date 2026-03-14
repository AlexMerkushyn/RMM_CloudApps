import React, { useEffect, useRef, useState } from 'react';
import { Dialog, DialogTitle, DialogContent, IconButton, Box } from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import { Terminal } from 'xterm';
import { FitAddon } from 'xterm-addon-fit';
import 'xterm/css/xterm.css';

interface TerminalModalProps {
    open: boolean;
    onClose: () => void;
    deviceId: string;
    deviceName: string;
}

export const TerminalModal: React.FC<TerminalModalProps> = ({ open, onClose, deviceId, deviceName }) => {
    const terminalRef = useRef<HTMLDivElement>(null);
    const termInstance = useRef<Terminal | null>(null);
    const fitAddon = useRef<FitAddon | null>(null);
    const ws = useRef<WebSocket | null>(null);
    const [connected, setConnected] = useState(false);

    useEffect(() => {
        if (!open || !deviceId || !terminalRef.current) return;

        // Initialize xterm.js
        const term = new Terminal({
            cursorBlink: true,
            theme: {
                background: '#1e1e1e',
            },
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

        // Connect WebSocket
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        // In dev, assuming API is on same host or proxied
        const wsUrl = `${protocol}//${window.location.host}/api/ws/rmm/${deviceId}/terminal`;
        
        const socket = new WebSocket(wsUrl);
        ws.current = socket;

        socket.onopen = () => {
            setConnected(true);
            term.writeln('\r\nConnected.\r\n');
        };

        socket.onmessage = (event) => {
            term.write(event.data);
        };

        socket.onclose = () => {
            setConnected(false);
            term.writeln('\r\nConnection closed.\r\n');
        };

        socket.onerror = (error) => {
            term.writeln('\r\nWebSocket error occurred.\r\n');
            console.error('Terminal WS error:', error);
        };

        // Handle terminal input -> send to websocket
        term.onData((data) => {
            if (socket.readyState === WebSocket.OPEN) {
                socket.send(data);
            }
        });

        // Handle resize
        const handleResize = () => {
            if (fitAddon.current) {
                fitAddon.current.fit();
            }
        };
        window.addEventListener('resize', handleResize);

        return () => {
            window.removeEventListener('resize', handleResize);
            if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
                socket.close();
            }
            term.dispose();
            termInstance.current = null;
            fitAddon.current = null;
            ws.current = null;
        };
    }, [open, deviceId, deviceName]);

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
                <Box>Terminal - {deviceName} {connected ? '(מחובר)' : '(מנותק)'}</Box>
                <IconButton
                    aria-label="close"
                    onClick={onClose}
                    sx={{ color: 'grey.500' }}
                >
                    <CloseIcon />
                </IconButton>
            </DialogTitle>
            <DialogContent dividers sx={{ p: 0, flex: 1, overflow: 'hidden', bgcolor: '#1e1e1e' }}>
                <Box 
                    ref={terminalRef} 
                    sx={{ 
                        width: '100%', 
                        height: '100%',
                        '.xterm': { padding: '10px' }
                    }} 
                />
            </DialogContent>
        </Dialog>
    );
};
