import React, { useState } from 'react';
import {
    Dialog,
    DialogTitle,
    DialogContent,
    DialogActions,
    TextField,
    Button,
    FormControl,
    InputLabel,
    Select,
    MenuItem,
    Box
} from '@mui/material';
import axios from 'axios';
import { useSnackbar } from 'notistack';

interface AddDeviceModalProps {
    open: boolean;
    onClose: () => void;
    companyId: string;
    onDeviceAdded: (newDevice: any) => void;
}

const AddDeviceModal: React.FC<AddDeviceModalProps> = ({ open, onClose, companyId, onDeviceAdded }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [loading, setLoading] = useState(false);

    const [displayName, setDisplayName] = useState('');
    const [deviceType, setDeviceType] = useState('Unknown');
    const [ipAddress, setIpAddress] = useState('');
    const [macAddress, setMacAddress] = useState('');
    const [vendor, setVendor] = useState('');
    const [vlan, setVlan] = useState('');

    const handleSave = async () => {
        if (!displayName) {
            enqueueSnackbar('Display Name is required', { variant: 'warning' });
            return;
        }

        setLoading(true);
        try {
            const response = await axios.post(`http://localhost:8005/api/topology/device?company_id=${companyId}`, {
                display_name: displayName,
                device_type: deviceType,
                ip_address: ipAddress || null,
                mac_address: macAddress || null,
                vendor: vendor || null,
                vlan: vlan || null,
                position_x: 0,
                position_y: 0
            });
            enqueueSnackbar('Device created successfully', { variant: 'success' });
            onDeviceAdded(response.data);

            // Clean up state
            setDisplayName('');
            setDeviceType('Unknown');
            setIpAddress('');
            setMacAddress('');
            setVendor('');
            setVlan('');

            onClose();
        } catch (error) {
            enqueueSnackbar('Failed to create device', { variant: 'error' });
            console.error(error);
        } finally {
            setLoading(false);
        }
    };

    return (
        <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
            <DialogTitle>Add New Device</DialogTitle>
            <DialogContent>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3, mt: 2 }}>
                    <TextField
                        label="Display Name"
                        value={displayName}
                        onChange={(e) => setDisplayName(e.target.value)}
                        required
                        fullWidth
                    />
                    <FormControl fullWidth>
                        <InputLabel>Device Type</InputLabel>
                        <Select
                            value={deviceType}
                            label="Device Type"
                            onChange={(e) => setDeviceType(e.target.value)}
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
                    />
                    <TextField
                        label="MAC Address"
                        value={macAddress}
                        onChange={(e) => setMacAddress(e.target.value)}
                        fullWidth
                    />
                    <TextField
                        label="Vendor"
                        value={vendor}
                        onChange={(e) => setVendor(e.target.value)}
                        fullWidth
                    />
                    <TextField
                        label="VLAN"
                        value={vlan}
                        onChange={(e) => setVlan(e.target.value)}
                        fullWidth
                        placeholder="e.g. VLAN10"
                    />
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={loading}>Cancel</Button>
                <Button onClick={handleSave} disabled={loading} variant="contained" color="primary">
                    {loading ? 'Saving...' : 'Create Device'}
                </Button>
            </DialogActions>
        </Dialog>
    );
};

export default AddDeviceModal;
