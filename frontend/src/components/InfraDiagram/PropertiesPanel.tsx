import React, { useCallback } from 'react';
import {
    Box, Typography, TextField, Select, MenuItem, FormControl,
    InputLabel, Button, Divider, Paper, IconButton, Tooltip
} from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import CloseIcon from '@mui/icons-material/Close';
import { Node } from '@xyflow/react';
import { useDiagramStore } from '../../store/diagramStore';

const DEVICE_TYPES = [
    // Basic
    { value: 'basic_rect', label: 'מלבן' },
    { value: 'basic_circle', label: 'מעגל' },
    { value: 'basic_triangle', label: 'משולש' },
    { value: 'basic_cloud', label: 'ענן בסיסי' },
    { value: 'basic_document', label: 'מסמך' },
    { value: 'basic_note', label: 'הערה' },
    { value: 'basic_text', label: 'טקסט' },
    // Arrows
    { value: 'arrow_right', label: 'חץ ימינה' },
    { value: 'arrow_left', label: 'חץ שמאלה' },
    { value: 'arrow_up', label: 'חץ למעלה' },
    { value: 'arrow_down', label: 'חץ למטה' },
    { value: 'arrow_double', label: 'דו-כיווני' },
    { value: 'arrow_sync', label: 'סנכרון' },
    { value: 'arrow_curve', label: 'חץ עוקף' },
    // Flowchart
    { value: 'flow_process', label: 'תהליך' },
    { value: 'flow_data', label: 'נתונים' },
    { value: 'flow_predefined', label: 'תהליך מוגדר' },
    { value: 'flow_term', label: 'התחלה/סיום' },
    { value: 'flow_tree', label: 'עץ החלטות' },
    // Servers
    { value: 'server', label: 'שרת פיזי' },
    { value: 'vm', label: 'שרת וירטואלי (VM)' },
    { value: 'dns', label: 'DNS' },
    { value: 'webserver', label: 'שרת Web' },
    { value: 'database', label: 'בסיס נתונים (App)' },
    { value: 'ad', label: 'Active Directory' },
    { value: 'cpu', label: 'מעבד / CPU' },
    // Network
    { value: 'router', label: 'ראוטר' },
    { value: 'switch', label: 'סוויץ׳' },
    { value: 'l3switch', label: 'L3 סוויץ׳ / Core' },
    { value: 'hub', label: 'האב (Hub)' },
    { value: 'wifi', label: 'Wi-Fi / AP' },
    { value: 'loadbalancer', label: 'Load Balancer' },
    { value: 'gateway', label: 'גשר/Gateway' },
    // Security
    { value: 'firewall', label: 'חומת אש (FW)' },
    { value: 'vpn', label: 'VPN / מנהרה' },
    { value: 'encryption', label: 'הצפנה' },
    { value: 'iam', label: 'זהות/IAM' },
    { value: 'vpnkey', label: 'מפתח אבטחה' },
    { value: 'biometric', label: 'ביומטרי' },
    { value: 'camera', label: 'מצלמת אבטחה' },
    // Endpoints
    { value: 'workstation', label: 'מחשב נייח' },
    { value: 'laptop', label: 'מחשב נייד' },
    { value: 'monitor', label: 'מסך' },
    { value: 'tablet', label: 'טאבלט' },
    { value: 'mobile', label: 'סמארטפון' },
    { value: 'phone', label: 'טלפון IP' },
    { value: 'printer', label: 'מדפסת' },
    // Cloud
    { value: 'cloud', label: 'ענן (Public)' },
    { value: 'private_cloud', label: 'ענן (Private)' },
    { value: 'container', label: 'קונטיינר (Docker)' },
    { value: 'extension', label: 'מודול (Add-on)' },
    // Storage
    { value: 'storage', label: 'NAS / SAN' },
    { value: 'external_storage', label: 'כונן חיצוני' },
    { value: 'backup', label: 'שרת גיבוי' },
    // DevOps
    { value: 'api', label: 'API Gateway' },
    { value: 'webhook', label: 'Webhook' },
    { value: 'code', label: 'קוד מקור' },
    { value: 'terminal', label: 'טרמינל / CLI' },
    // Org
    { value: 'vlan_group', label: 'קבוצה במפה' },
    { value: 'user', label: 'משתמש' },
    { value: 'group', label: 'קבוצה' },
    { value: 'building', label: 'משרד/בניין' },
    { value: 'settings', label: 'הגדרות' },
    // Misc
    { value: 'other', label: 'אחר' },
];

const COLOR_PRESETS = [
    '#ffffff', '#e3f2fd', '#e8f5e9', '#fff3e0',
    '#fce4ec', '#f3e5f5', '#e0f7fa', '#fffde7',
];

interface PropertiesPanelProps {
    node: Node | null;
    onClose: () => void;
    readOnly?: boolean;
}

export const PropertiesPanel: React.FC<PropertiesPanelProps> = ({ node, onClose, readOnly = false }) => {
    const { nodes, setNodes, pushHistory } = useDiagramStore();

    const updateNodeData = useCallback((field: string, value: string) => {
        setNodes(
            nodes.map((n) =>
                n.id === node?.id
                    ? { ...n, data: { ...n.data, [field]: value } }
                    : n
            )
        );
    }, [node?.id, nodes, setNodes]);

    const handleVlanChange = useCallback((newVlan: string) => {
        if (!node) return;
        // Search if other devices already use this VLAN with a specific color
        const existingNode = nodes.find(n => (n.data as any).vlan === newVlan && (n.data as any).vlanColor);
        const resolvedColor = existingNode ? (existingNode.data as any).vlanColor : undefined;

        setNodes(
            nodes.map((n) =>
                n.id === node.id
                    ? { ...n, data: { ...n.data, vlan: newVlan, ...(resolvedColor ? { vlanColor: resolvedColor } : {}) } }
                    : n
            )
        );
    }, [node, nodes, setNodes]);

    const handleVlanColorChange = useCallback((newColor: string) => {
        if (!node || !(node.data as any).vlan) return;
        const targetVlan = (node.data as any).vlan;
        
        pushHistory();
        setNodes(
            nodes.map((n) =>
                (n.data as any).vlan === targetVlan
                    ? { ...n, data: { ...n.data, vlanColor: newColor } }
                    : n
            )
        );
    }, [node, nodes, setNodes, pushHistory]);

    const handleDelete = useCallback(() => {
        if (!node) return;
        pushHistory();
        setNodes(nodes.filter((n) => n.id !== node.id));
        onClose();
    }, [node, nodes, pushHistory, setNodes, onClose]);

    if (!node) {
        return (
            <Paper
                elevation={0}
                sx={{
                    width: 220,
                    minWidth: 220,
                    height: '100%',
                    borderLeft: '1px solid',
                    borderColor: 'divider',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    bgcolor: 'background.paper',
                    p: 2,
                }}
            >
                <Typography variant="caption" color="text.secondary" textAlign="center">
                    בחר רכיב בבד כדי לערוך את מאפייניו
                </Typography>
            </Paper>
        );
    }

    const data = node.data as Record<string, string>;

    return (
        <Paper
            elevation={0}
            sx={{
                width: 220,
                minWidth: 220,
                height: '100%',
                overflowY: 'auto',
                borderLeft: '1px solid',
                borderColor: 'divider',
                display: 'flex',
                flexDirection: 'column',
                bgcolor: 'background.paper',
            }}
        >
            <Box sx={{ p: 1.5, display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid', borderColor: 'divider' }}>
                <Typography variant="caption" fontWeight={700} color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: 0.5 }}>
                    מאפיינים
                </Typography>
                <IconButton size="small" onClick={onClose}>
                    <CloseIcon fontSize="small" />
                </IconButton>
            </Box>

            <Box sx={{ p: 1.5, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                <TextField
                    label="שם"
                    size="small"
                    fullWidth
                    value={data.label || ''}
                    onChange={(e) => updateNodeData('label', e.target.value)}
                    inputProps={{ dir: 'rtl' }}
                    disabled={readOnly}
                />

                <TextField
                    label="כתובת IP"
                    size="small"
                    fullWidth
                    value={data.ip || ''}
                    onChange={(e) => updateNodeData('ip', e.target.value)}
                    placeholder="192.168.1.1"
                    disabled={readOnly}
                />

                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                    <TextField
                        label="VLAN"
                        size="small"
                        fullWidth
                        value={data.vlan || ''}
                        onChange={(e) => handleVlanChange(e.target.value)}
                        placeholder="לדוגמא: VLAN10"
                        disabled={readOnly}
                    />
                    {data.vlan && (
                        <Tooltip title="צבע מזהה ל-VLAN">
                            <Box
                                component="input"
                                type="color"
                                value={data.vlanColor || '#1976d2'}
                                onChange={(e: any) => handleVlanColorChange(e.target.value)}
                                disabled={readOnly}
                                sx={{
                                    width: 36,
                                    height: 38,
                                    padding: 0,
                                    border: '1px solid #ccc',
                                    borderRadius: 1,
                                    cursor: readOnly ? 'default' : 'pointer',
                                    flexShrink: 0,
                                    opacity: readOnly ? 0.6 : 1
                                }}
                            />
                        </Tooltip>
                    )}
                </Box>

                <FormControl size="small" fullWidth>
                    <InputLabel>סוג התקן</InputLabel>
                    <Select
                        value={data.deviceType || ''}
                        label="סוג התקן"
                        onChange={(e) => updateNodeData('deviceType', e.target.value)}
                        disabled={readOnly}
                    >
                        {DEVICE_TYPES.map((t) => (
                            <MenuItem key={t.value} value={t.value}>{t.label}</MenuItem>
                        ))}
                    </Select>
                </FormControl>

                <TextField
                    label="תיאור"
                    size="small"
                    fullWidth
                    multiline
                    rows={3}
                    value={data.description || ''}
                    onChange={(e) => updateNodeData('description', e.target.value)}
                    inputProps={{ dir: 'rtl' }}
                    disabled={readOnly}
                />

                <Divider />

                <Typography variant="caption" color="text.secondary" fontWeight={600}>
                    צבע רקע
                </Typography>
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                    {COLOR_PRESETS.map((color) => (
                        <Tooltip key={color} title={color}>
                            <Box
                                onClick={() => !readOnly && updateNodeData('color', color)}
                                sx={{
                                    width: 24,
                                    height: 24,
                                    borderRadius: 0.75,
                                    bgcolor: color,
                                    border: data.color === color ? '2px solid #1976d2' : '1px solid #bbb',
                                    cursor: readOnly ? 'default' : 'pointer',
                                    '&:hover': { transform: readOnly ? 'none' : 'scale(1.2)' },
                                    transition: 'transform 0.15s',
                                    opacity: readOnly ? 0.6 : 1
                                }}
                            />
                        </Tooltip>
                    ))}
                </Box>
            </Box>

            <Box sx={{ mt: 'auto', p: 1.5, borderTop: '1px solid', borderColor: 'divider' }}>
                <Button
                    fullWidth
                    variant="outlined"
                    color="error"
                    startIcon={<DeleteIcon />}
                    size="small"
                    onClick={handleDelete}
                    disabled={readOnly}
                >
                    מחק רכיב
                </Button>
            </Box>
        </Paper>
    );
};
