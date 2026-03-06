import React, { useState, useEffect } from 'react';
import {
    Drawer,
    Box,
    Typography,
    TextField,
    Button,
    FormControl,
    InputLabel,
    Select,
    MenuItem,
    Divider,
    IconButton,
    Checkbox,
    FormControlLabel
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import axios from 'axios';
import { useSnackbar } from 'notistack';

interface DeviceSidebarProps {
    device: any | null;
    open: boolean;
    onClose: () => void;
    onUpdate: (updatedDevice: any, newlySavedColor?: { vlan_name: string, color: string }) => void;
    companyId: string;
    vlanColorsMap: Record<string, string>;
}

const DeviceSidebar: React.FC<DeviceSidebarProps> = ({ device, open, onClose, onUpdate, companyId, vlanColorsMap }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [displayName, setDisplayName] = useState('');
    const [deviceType, setDeviceType] = useState('');
    const [ipAddress, setIpAddress] = useState('');
    const [macAddress, setMacAddress] = useState('');
    const [vendor, setVendor] = useState('');
    const [vlan, setVlan] = useState('');
    const [vlanColor, setVlanColor] = useState('#e0e0e0');
    const [isGateway, setIsGateway] = useState(false);
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        if (device) {
            setDisplayName(device.data?.name || '');
            setDeviceType(device.data?.type || 'Unknown');
            setIpAddress(device.data?.ip || '');
            setMacAddress(device.data?.mac || '');
            setVendor(device.data?.vendor || '');
            setIsGateway(device.data?.isGateway === true || device.data?.isGateway === 1);

            const currentVlan = device.data?.vlan || '';
            setVlan(currentVlan);
            setVlanColor(device.data?.vlanColorOverride || vlanColorsMap[currentVlan] || '#e0e0e0');
        }
    }, [device, vlanColorsMap]);

    // Update color preview if VLAN text changes and matches an existing one
    const handleVlanChange = (newVlan: string) => {
        setVlan(newVlan);
        if (vlanColorsMap[newVlan]) {
            setVlanColor(vlanColorsMap[newVlan]);
        }
    };

    const handleSave = async () => {
        if (!device) return;
        setLoading(true);
        try {
            await axios.patch(`http://localhost:8005/api/topology/device/${device.id}`, {
                display_name: displayName,
                device_type: deviceType,
                ip_address: ipAddress || null,
                mac_address: macAddress || null,
                vendor: vendor || null,
                vlan: vlan || null,
                is_gateway: isGateway
            });

            let savedColor = undefined;
            if (vlan && vlan.trim() !== '') {
                const colorRes = await axios.post(`http://localhost:8005/api/topology/company/${companyId}/vlan-color`, {
                    vlan_name: vlan,
                    color: vlanColor
                });
                savedColor = colorRes.data;
            }

            enqueueSnackbar('Device updated successfully', { variant: 'success' });
            onUpdate(
                {
                    ...device,
                    data: { ...device.data, name: displayName, type: deviceType, ip: ipAddress, mac: macAddress, vendor: vendor, vlan: vlan, vlanColorOverride: vlanColor, isGateway: isGateway }
                },
                savedColor
            );
            onClose();
        } catch (error) {
            enqueueSnackbar('Failed to update device', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    };

    const handleDelete = async () => {
        if (!device || !window.confirm("Are you sure you want to delete this device? This cannot be undone.")) return;
        setLoading(true);
        try {
            await axios.delete(`http://localhost:8005/api/topology/device/${device.id}`);
            enqueueSnackbar('Device deleted', { variant: 'success' });
            onUpdate({ id: device.id, _deleted: true });
            onClose();
        } catch (error) {
            enqueueSnackbar('Failed to delete device', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    };

    if (!device) return null;

    return (
        <Drawer
            anchor="right"
            open={open}
            onClose={onClose}
            variant="temporary"
            sx={{
                width: 350,
                flexShrink: 0,
                '& .MuiDrawer-paper': { width: 350, boxSizing: 'border-box' },
            }}
        >
            <Box sx={{ p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Typography variant="h6">Device Details</Typography>
                <IconButton onClick={onClose}>
                    <CloseIcon />
                </IconButton>
            </Box>
            <Divider />

            <Box sx={{ p: 3, display: 'flex', flexDirection: 'column', gap: 3 }}>
                <TextField
                    label="Display Name"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    fullWidth
                    size="small"
                />

                <FormControl fullWidth size="small">
                    <InputLabel>Device Type</InputLabel>
                    <Select
                        value={deviceType}
                        label="Device Type"
                        onChange={(e) => setDeviceType(e.target.value as string)}
                    >
                        <MenuItem value="Router">Router</MenuItem>
                        <MenuItem value="Switch">Switch</MenuItem>
                        <MenuItem value="PC">PC</MenuItem>
                        <MenuItem value="Server">Server</MenuItem>
                        <MenuItem value="VM">Virtual Machine</MenuItem>
                        <MenuItem value="Firewall">Firewall</MenuItem>
                        <MenuItem value="Printer">Printer</MenuItem>
                        <MenuItem value="WiFi">WiFi AP</MenuItem>
                        <MenuItem value="Unknown">Unknown</MenuItem>
                    </Select>
                </FormControl>

                <TextField
                    label="IP Address"
                    value={ipAddress}
                    onChange={(e) => setIpAddress(e.target.value)}
                    fullWidth
                    size="small"
                />

                <TextField
                    label="MAC Address"
                    value={macAddress}
                    onChange={(e) => setMacAddress(e.target.value)}
                    fullWidth
                    size="small"
                />

                <TextField
                    label="Vendor"
                    value={vendor}
                    onChange={(e) => setVendor(e.target.value)}
                    fullWidth
                    size="small"
                />

                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                    <TextField
                        label="VLAN"
                        value={vlan}
                        onChange={(e) => handleVlanChange(e.target.value)}
                        fullWidth
                        size="small"
                        placeholder="e.g. VLAN10"
                    />
                    {vlan && (
                        <input
                            type="color"
                            value={vlanColor}
                            onChange={(e) => setVlanColor(e.target.value)}
                            style={{
                                width: '40px',
                                height: '40px',
                                padding: '0',
                                border: '1px solid #ccc',
                                borderRadius: '4px',
                                cursor: 'pointer'
                            }}
                            title="Set custom color for this VLAN"
                        />
                    )}
                </Box>

                <FormControlLabel
                    control={
                        <Checkbox
                            checked={isGateway}
                            onChange={(e) => setIsGateway(e.target.checked)}
                        />
                    }
                    label="Gateway Device (Show Star)"
                    sx={{ mt: -1 }}
                />

                <Box sx={{ display: 'flex', gap: 2, mt: 2 }}>
                    <Button
                        variant="contained"
                        color="primary"
                        onClick={handleSave}
                        disabled={loading}
                        fullWidth
                    >
                        {loading ? 'Saving...' : 'Save'}
                    </Button>
                    <Button
                        variant="outlined"
                        color="error"
                        onClick={handleDelete}
                        disabled={loading}
                        fullWidth
                    >
                        Delete
                    </Button>
                </Box>
            </Box>
        </Drawer>
    );
};

export default DeviceSidebar;
