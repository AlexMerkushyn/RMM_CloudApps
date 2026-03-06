import React, { memo } from 'react';
import { Handle, Position } from '@xyflow/react';
import { Box, Typography, Paper, Tooltip, Chip } from '@mui/material';
import ComputerIcon from '@mui/icons-material/Computer';
import RouterIcon from '@mui/icons-material/Router';
import PrintIcon from '@mui/icons-material/Print';
import StorageIcon from '@mui/icons-material/Storage';
import NetworkWifiIcon from '@mui/icons-material/NetworkWifi';
import DeviceUnknownIcon from '@mui/icons-material/DeviceUnknown';
import DnsIcon from '@mui/icons-material/Dns';
import SecurityIcon from '@mui/icons-material/Security';
import StarIcon from '@mui/icons-material/Star';

// Map device types to Material UI icons
const iconMap: Record<string, React.ReactElement> = {
    Router: <RouterIcon fontSize="medium" color="primary" />,
    Switch: <DnsIcon fontSize="medium" color="secondary" />,
    PC: <ComputerIcon fontSize="medium" color="action" />,
    Server: <StorageIcon fontSize="medium" color="success" />,
    VM: <StorageIcon fontSize="medium" color="info" />,
    Firewall: <SecurityIcon fontSize="medium" color="error" />,
    Printer: <PrintIcon fontSize="medium" color="warning" />,
    WiFi: <NetworkWifiIcon fontSize="medium" color="info" />,
    Unknown: <DeviceUnknownIcon fontSize="medium" color="disabled" />,
};

// Deterministic color generator based on VLAN string
const stringToColor = (str: string) => {
    if (!str || str.trim() === '') return '#e0e0e0'; // Default gray for no VLAN
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
        hash = str.charCodeAt(i) + ((hash << 5) - hash);
    }
    const h = Math.abs(hash) % 360;
    return `hsl(${h}, 70%, 50%)`;
};

const DeviceNode = ({ data, selected }: { data: any, selected: boolean }) => {
    const icon = iconMap[data.type] || iconMap.Unknown;
    const vlanColor = data.vlanColorOverride || stringToColor(data.vlan);
    const viewMode = data.viewMode || 'logical';
    const isGateway = data.isGateway === true || data.isGateway === 1;

    const renderHandles = () => (
        <>
            <Handle type="target" position={Position.Top} id="target-top" style={{ background: '#555', left: '30%', width: 8, height: 8, border: '2px solid white' }} />
            <Handle type="source" position={Position.Top} id="source-top" style={{ background: '#555', left: '70%', width: 8, height: 8, border: '2px solid white' }} />

            <Handle type="target" position={Position.Bottom} id="target-bottom" style={{ background: '#555', left: '30%', width: 8, height: 8, border: '2px solid white' }} />
            <Handle type="source" position={Position.Bottom} id="source-bottom" style={{ background: '#555', left: '70%', width: 8, height: 8, border: '2px solid white' }} />

            <Handle type="target" position={Position.Left} id="target-left" style={{ background: '#555', top: '30%', width: 8, height: 8, border: '2px solid white' }} />
            <Handle type="source" position={Position.Left} id="source-left" style={{ background: '#555', top: '70%', width: 8, height: 8, border: '2px solid white' }} />

            <Handle type="target" position={Position.Right} id="target-right" style={{ background: '#555', top: '30%', width: 8, height: 8, border: '2px solid white' }} />
            <Handle type="source" position={Position.Right} id="source-right" style={{ background: '#555', top: '70%', width: 8, height: 8, border: '2px solid white' }} />
        </>
    );

    if (viewMode === 'diagram') {
        const IconCmp = (icon.type as any);
        return (
            <>
                {renderHandles()}
                <Box sx={{
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    width: 60,
                    position: 'relative',
                    filter: selected ? 'drop-shadow(0px 0px 8px rgba(33, 150, 243, 0.8))' : 'none',
                    transition: 'all 0.2s ease',
                }}>
                    {isGateway && (
                        <StarIcon sx={{ position: 'absolute', top: -10, right: 10, color: '#FFD700', fontSize: '1.2rem', zIndex: 5, filter: 'drop-shadow(0 0 2px rgba(0,0,0,0.5))' }} />
                    )}
                    <IconCmp sx={{ fontSize: 32, color: vlanColor }} />
                    <Typography variant="caption" sx={{ mt: 0.1, fontSize: '0.6rem', fontWeight: 'bold', textAlign: 'center', backgroundColor: 'rgba(255,255,255,0.8)', px: 0.3, borderRadius: 0.5, maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {data.name}
                    </Typography>
                </Box>
            </>
        );
    }

    return (
        <>
            {renderHandles()}
            <Tooltip title={`IP: ${data.ip}\nMAC: ${data.mac}\nVendor: ${data.vendor}`} arrow placement="top">
                <Paper
                    elevation={selected ? 8 : 2}
                    sx={{
                        position: 'relative',
                        padding: '6px',
                        minWidth: 90,
                        maxWidth: 100,
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        justifyContent: 'center',
                        border: selected ? '2px solid #1976d2' : '1px solid #e0e0e0',
                        borderTop: `3px solid ${vlanColor}`,
                        transition: 'all 0.15s ease-in-out',
                        borderRadius: 1.5,
                        backgroundColor: 'background.paper',
                        cursor: 'pointer',
                        '&:hover': {
                            transform: 'translateY(-2px)',
                            boxShadow: 4,
                        }
                    }}
                >
                    {isGateway && (
                        <StarIcon sx={{ position: 'absolute', top: -10, right: -10, color: '#FFD700', fontSize: '1.2rem', zIndex: 10, filter: 'drop-shadow(0 0 2px rgba(0,0,0,0.5))' }} />
                    )}
                    {data.vlan && (
                        <Chip
                            label={data.vlan}
                            size="small"
                            sx={{
                                position: 'absolute',
                                top: -10,
                                left: -5,
                                backgroundColor: vlanColor,
                                color: '#fff',
                                fontWeight: 'bold',
                                fontSize: '0.6rem',
                                height: 16,
                                '& .MuiChip-label': { px: 0.5 }
                            }}
                        />
                    )}
                    <Box sx={{ mb: 0.5, display: 'flex', justifyContent: 'center' }}>
                        {React.cloneElement(icon as React.ReactElement<any>, { sx: { fontSize: 24 } })}
                    </Box>
                    <Typography variant="caption" align="center" noWrap sx={{ width: '100%', fontWeight: 'bold', fontSize: '0.65rem', lineHeight: 1.1 }}>
                        {data.name}
                    </Typography>
                    <Typography variant="caption" color="textSecondary" align="center" sx={{ fontSize: '0.6rem' }}>
                        {data.ip || 'No IP'}
                    </Typography>
                </Paper>
            </Tooltip>
        </>
    );
};

export default memo(DeviceNode);
