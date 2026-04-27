import React, { useState, useEffect } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions, Button,
    Box, Typography, FormControl, InputLabel, Select, MenuItem,
    List, ListItem, ListItemText, Collapse, ToggleButtonGroup, ToggleButton,
    TextField, IconButton, Tooltip, Switch, FormControlLabel
} from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import { useSnackbar } from 'notistack';
import { api, UserGroup } from '../api/client';
import { useAuth } from '../contexts/AuthContext';

interface RbacManagementModalProps {
    open: boolean;
    onClose: () => void;
}

const MODULES = [
    { id: 'management', label: 'ניהול' },
    { id: 'users', label: 'משתמשים' },
    { id: 'open_ticket', label: 'פתיחת קריאה' },
    { id: 'domain_tracking', label: 'מעקב דומיינים' },
    { id: 'internal_kms', label: 'בסיס ידע פנימי (KMS)' },
    {
        id: 'portfolio', label: 'תיק לקוח', children: [
            { id: 'portfolio.home', label: 'בית' },
            { id: 'portfolio.employees', label: 'עובדים' },
            { id: 'portfolio.kb', label: 'מאגר מידע' },
            { id: 'portfolio.rmm', label: 'RMM' },
            { id: 'portfolio.network_map', label: 'מפת רשת' },
            { id: 'portfolio.diagram', label: 'דיאגרמה' },
        ]
    }
];

// Helper to find module recursively
const findModule = (id: string, modules = MODULES): any => {
    for (const m of modules) {
        if (m.id === id) return m;
        if (m.children) {
            const found = findModule(id, m.children);
            if (found) return found;
        }
    }
    return null;
};

// Helper to deeply set a value in an object (e.g. "portfolio.employees" -> obj.portfolio.employees)
const setDeepValue = (obj: any, path: string, value: string) => {
    if (value === 'inherit') {
        const parts = path.split('.');
        let current = obj;
        for (let i = 0; i < parts.length - 1; i++) {
            if (!current[parts[i]]) return obj;
            current = current[parts[i]];
        }
        delete current[parts[parts.length - 1]];
        return { ...obj };
    }

    const parts = path.split('.');
    let current = obj;
    for (let i = 0; i < parts.length - 1; i++) {
        if (!current[parts[i]] || typeof current[parts[i]] !== 'object') {
            current[parts[i]] = {};
        }
        current = current[parts[i]];
    }
    const finalKey = parts[parts.length - 1];
    
    // Check if it's a parent module
    const mod = findModule(path);
    const isParent = mod && mod.children;

    if (isParent) {
        if (!current[finalKey] || typeof current[finalKey] !== 'object') {
            current[finalKey] = {};
        }
        current[finalKey]['_access'] = value;
    } else {
        current[finalKey] = value;
    }
    return { ...obj };
};

// Helper to deep get
const getDeepValue = (obj: any, path: string): string => {
    const parts = path.split('.');
    let current = obj;
    for (let i = 0; i < parts.length; i++) {
        if (!current || typeof current !== 'object') return 'inherit';
        current = current[parts[i]];
    }
    
    const mod = findModule(path);
    const isParent = mod && mod.children;

    if (isParent) {
        return (current && typeof current === 'object' ? current['_access'] : current) || 'inherit';
    }
    return current || 'inherit';
};

export default function RbacManagementModal({ open, onClose }: RbacManagementModalProps) {
    const [groups, setGroups] = useState<UserGroup[]>([]);
    const [selectedGroupId, setSelectedGroupId] = useState<string>('');
    const [permissions, setPermissions] = useState<Record<string, any>>({});
    const [isSystem, setIsSystem] = useState(false);
    
    const [editingName, setEditingName] = useState('');
    const [newGroupName, setNewGroupName] = useState('');
    const [isCreating, setIsCreating] = useState(false);
    
    const [expanded, setExpanded] = useState<Record<string, boolean>>({ portfolio: true });
    
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();

    const fetchGroups = async () => {
        try {
            const data = await api.getGroups();
            setGroups(data);
        } catch (e: any) {
            enqueueSnackbar('Error loading groups', { variant: 'error' });
        }
    };

    useEffect(() => {
        if (open) {
            fetchGroups();
            setIsCreating(false);
            setNewGroupName('');
            setEditingName('');
            setSelectedGroupId('');
            setPermissions({});
        }
    }, [open]);

    const handleGroupChange = (e: any) => {
        const id = e.target.value;
        setSelectedGroupId(id);
        const group = groups.find(g => g.id === id);
        if (group) {
            // Deep clone permissions to avoid direct mutation
            setPermissions(JSON.parse(JSON.stringify(group.permissions || {})));
            setIsSystem(group.is_system || false);
            setEditingName(group.name);
        }
    };

    const handleToggleExpand = (id: string) => {
        setExpanded(prev => ({ ...prev, [id]: !prev[id] }));
    };

    const handlePermissionChange = (moduleId: string, newAccess: string) => {
        if (!newAccess) return;
        setPermissions(prev => {
            const updated = setDeepValue({ ...prev }, moduleId, newAccess);
            // If parent is set to none, we might want to cascade? For now, our checkPermission handles it.
            return updated;
        });
    };

    const handleSave = async () => {
        try {
            if (isCreating) {
                if (!newGroupName.trim()) {
                    enqueueSnackbar('Name required', { variant: 'error' });
                    return;
                }
                await api.createGroup({ name: newGroupName, is_system: false, permissions });
                enqueueSnackbar('Group created', { variant: 'success' });
            } else {
                if (!selectedGroupId) return;
                const updatePayload: any = { permissions };
                if (editingName && editingName.trim() !== '') {
                     updatePayload.name = editingName.trim();
                }
                await api.updateGroup(selectedGroupId, updatePayload);
                enqueueSnackbar('Permissions updated', { variant: 'success' });
            }
            await fetchGroups();
            if (isCreating) {
                setIsCreating(false);
            }
        } catch (e: any) {
            enqueueSnackbar(e.response?.data?.detail || 'Error saving', { variant: 'error' });
        }
    };

    const handleDelete = async () => {
        if (!selectedGroupId || isSystem) return;
        if (window.confirm('Delete this group?')) {
            try {
                await api.deleteGroup(selectedGroupId);
                enqueueSnackbar('Group deleted', { variant: 'success' });
                setSelectedGroupId('');
                setPermissions({});
                fetchGroups();
            } catch (e: any) {
                enqueueSnackbar(e.response?.data?.detail || 'Error deleting group', { variant: 'error' });
            }
        }
    };
    
    const isSelectedCreator = selectedGroupId && groups.find(g => g.id === selectedGroupId)?.name === 'Creator';
    const disableEditing = isSelectedCreator || (selectedGroupId && isSystem && user?.group?.name !== 'Creator');

    const renderModuleRow = (mod: { id: string, label: string, children?: any[] }, depth = 0) => {
        const currentVal = getDeepValue(permissions, mod.id);
        const hasChildren = !!mod.children;
        const disabledUi = disableEditing;

        return (
            <React.Fragment key={mod.id}>
                <ListItem sx={{ pl: depth * 4 + 2, borderBottom: '1px solid #eee' }}>
                    <ListItemText primary={mod.label} sx={{ display: 'flex', alignItems: 'center', gap: 1 }} />
                    <Box display="flex" alignItems="center" gap={2}>
                        <ToggleButtonGroup
                            value={currentVal}
                            exclusive
                            onChange={(e, val) => handlePermissionChange(mod.id, val)}
                            size="small"
                            disabled={disabledUi}
                            sx={{ direction: 'ltr' }}
                        >
                            <ToggleButton value="inherit" sx={{ px: 1, minWidth: 60, fontSize: '0.65rem' }}>Inherit</ToggleButton>
                            <ToggleButton value="none" color="error" sx={{ px: 2 }}>None</ToggleButton>
                            <ToggleButton value="read" color="primary" sx={{ px: 2 }}>Read</ToggleButton>
                            <ToggleButton value="write" color="success" sx={{ px: 2 }}>Write</ToggleButton>
                        </ToggleButtonGroup>
                        {hasChildren && (
                            <IconButton onClick={() => handleToggleExpand(mod.id)} size="small">
                                {expanded[mod.id] ? <ExpandLess /> : <ExpandMore />}
                            </IconButton>
                        )}
                    </Box>
                </ListItem>
                {hasChildren && (
                    <Collapse in={expanded[mod.id]} timeout="auto" unmountOnExit>
                        <List component="div" disablePadding>
                            {mod.children!.map(child => renderModuleRow(child, depth + 1))}
                        </List>
                    </Collapse>
                )}
            </React.Fragment>
        );
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>ניהול קטגוריות והרשאות (RBAC)</DialogTitle>
            <DialogContent dividers>
                <Box display="flex" gap={2} mb={3} alignItems="center">
                    {!isCreating ? (
                        <>
                            <FormControl sx={{ flex: 1, minWidth: 250 }}>
                                <InputLabel>בחר קטגוריה לעריכה</InputLabel>
                                <Select
                                    value={selectedGroupId}
                                    label="בחר קטגוריה לעריכה"
                                    onChange={handleGroupChange}
                                >
                                    {groups.filter(g => (user?.group?.name === 'Creator') || g.name !== 'Creator').map(g => (
                                        <MenuItem key={g.id} value={g.id}>
                                            {g.name} {g.is_system ? '(מערכת)' : ''}
                                        </MenuItem>
                                    ))}
                                </Select>
                            </FormControl>
                            {selectedGroupId && !isSystem && (
                                <TextField
                                    label="שם קבוצה"
                                    size="small"
                                    value={editingName}
                                    onChange={(e) => setEditingName(e.target.value)}
                                    sx={{ minWidth: 200 }}
                                />
                            )}
                            <Button variant="outlined" onClick={() => { setIsCreating(true); setSelectedGroupId(''); setPermissions({}); setEditingName(''); }}>
                                צור קבוצה חדשה
                            </Button>
                            {selectedGroupId && !isSystem && (
                                <Tooltip title="מחק קבוצה"><IconButton color="error" onClick={handleDelete}><DeleteIcon /></IconButton></Tooltip>
                            )}
                        </>
                    ) : (
                        <>
                            <TextField
                                label="שם הקבוצה החדשה"
                                value={newGroupName}
                                onChange={e => setNewGroupName(e.target.value)}
                                style={{ flex: 1 }}
                            />
                            <Button variant="outlined" color="error" onClick={() => { setIsCreating(false); newGroupName && setSelectedGroupId(''); }}>
                                ביטול
                            </Button>
                        </>
                    )}
                </Box>

                <Typography variant="h6" gutterBottom>הרשאות מודולים</Typography>
                {(selectedGroupId || isCreating) ? (
                    <Box border="1px solid #ccc" borderRadius={1} overflow="hidden">
                        <List disablePadding>
                            {MODULES.map(m => renderModuleRow(m, 0))}
                        </List>
                    </Box>
                ) : (
                    <Typography color="textSecondary">אנא בחר קבוצה או צור חדשה כדי לראות את ההרשאות.</Typography>
                )}
                
                {isSelectedCreator && (
                    <Typography color="primary" variant="caption" sx={{ mt: 1, display: 'block', fontWeight: 'bold' }}>
                        קבוצת Creator היא קבוצת מערכת מוגנת עם גישת-על (Superuser). לא ניתן לשנות את הרשאותיה.
                    </Typography>
                )}
                
                {disableEditing && !isSelectedCreator && (
                    <Typography color="error" variant="caption" sx={{ mt: 1, display: 'block' }}>
                        אין לך הרשאות לשנות קבוצת מערכת מוגנת.
                    </Typography>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>סגור</Button>
                <Button onClick={handleSave} variant="contained" disabled={(!selectedGroupId && !isCreating) || disableEditing}>
                    שמור שינויים
                </Button>
            </DialogActions>
        </Dialog>
    );
}
