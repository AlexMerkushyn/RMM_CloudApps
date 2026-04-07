import React, { useEffect, useState } from 'react';
import {
    Box, Typography, Paper, Button, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, IconButton, Chip, Dialog,
    DialogTitle, DialogContent, DialogActions, TextField,
    Select, MenuItem, FormControl, InputLabel, Alert, Switch, FormControlLabel
} from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import EditIcon from '@mui/icons-material/Edit';
import AddIcon from '@mui/icons-material/Add';
import { api, User, UserCreate, UserUpdate, UserGroup } from '../api/client';
import { useSnackbar } from 'notistack';
import RbacManagementModal from '../components/RbacManagementModal';
import AuditLogModal from '../components/AuditLogModal';
import { useAuth } from '../contexts/AuthContext';
import HistoryIcon from '@mui/icons-material/History';

export const UsersPage = () => {
    const [users, setUsers] = useState<User[]>([]);
    const [open, setOpen] = useState(false);
    const [editingUser, setEditingUser] = useState<User | null>(null);
    const { enqueueSnackbar } = useSnackbar();
    const { user: currentUser } = useAuth();
    const isCurrentUserCreator = currentUser?.group?.name === 'Creator';
    
    // RBAC logic
    const [rbacOpen, setRbacOpen] = useState(false);
    const [auditOpen, setAuditOpen] = useState(false);
    const [groups, setGroups] = useState<UserGroup[]>([]);

    // Form State
    const [formData, setFormData] = useState<UserCreate>({
        username: '',
        email: '',
        password: '',
        full_name: '',
        is_active: true,
        force_password_change: false
    });

    const fetchUsers = async () => {
        try {
            const data = await api.getUsers();
            setUsers(data);
        } catch (error) {
            console.error('Failed to fetch users', error);
            enqueueSnackbar('Error loading users', { variant: 'error' });
        }
    };

    const fetchGroups = async () => {
        try {
            const data = await api.getGroups();
            setGroups(data);
        } catch (error) {
            console.error('Failed to fetch groups', error);
        }
    };

    useEffect(() => {
        fetchUsers();
        fetchGroups();
    }, []);

    const handleOpen = (user?: User) => {
        if (user) {
            setEditingUser(user);
            setFormData({
                username: user.username,
                email: user.email,
                password: '', // Password empty on edit
                full_name: user.full_name || '',
                group_id: user.group_id || '',
                is_active: user.is_active,
                force_password_change: user.force_password_change
            });
        } else {
            setEditingUser(null);
            setFormData({
                username: '',
                email: '',
                password: '',
                full_name: '',
                group_id: '',
                is_active: true,
                force_password_change: false
            });
        }
        setOpen(true);
    };

    const handleClose = () => setOpen(false);

    const handleSubmit = async () => {
        try {
            if (editingUser) {
                const updateData: UserUpdate = {
                    full_name: formData.full_name,
                    group_id: formData.group_id === '' ? undefined : formData.group_id,
                    is_active: formData.is_active,
                    force_password_change: formData.force_password_change,
                    // Only send password if provided
                    ...(formData.password ? { password: formData.password } : {})
                };
                await api.updateUser(editingUser.id, updateData);
                enqueueSnackbar('User updated', { variant: 'success' });
            } else {
                await api.createUser(formData);
                enqueueSnackbar('User created', { variant: 'success' });
            }
            handleClose();
            fetchUsers();
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'Operation failed', { variant: 'error' });
        }
    };

    const handleDelete = async (id: string) => {
        if (window.confirm('Are you sure you want to delete this user?')) {
            try {
                await api.deleteUser(id);
                enqueueSnackbar('User deleted', { variant: 'success' });
                fetchUsers();
            } catch (error) {
                enqueueSnackbar('Failed to delete user', { variant: 'error' });
            }
        }
    };

    return (
        <React.Fragment>
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={3}>
                <Typography variant="h4">ניהול משתמשים</Typography>
                <Box>
                    {(isCurrentUserCreator || currentUser?.group?.permissions?.users === 'write') && (
                        <Button 
                            variant="outlined" 
                            color="info" 
                            startIcon={<HistoryIcon />} 
                            sx={{ mr: 2 }} 
                            onClick={() => setAuditOpen(true)}
                        >
                            יומן ביקורת
                        </Button>
                    )}
                    <Button variant="outlined" sx={{ mr: 2 }} onClick={() => setRbacOpen(true)}>
                        ניהול קטגוריות
                    </Button>
                    <Button variant="contained" startIcon={<AddIcon />} onClick={() => handleOpen()}>
                        הוסף משתמש
                    </Button>
                </Box>
            </Box>

            <TableContainer component={Paper}>
                <Table>
                    <TableHead>
                        <TableRow>
                            <TableCell>שם משתמש</TableCell>
                            <TableCell>שם מלא</TableCell>
                            <TableCell>אימייל</TableCell>
                            <TableCell>קבוצת הרשאות</TableCell>
                            <TableCell>סטטוס</TableCell>
                            <TableCell>פעולות</TableCell>
                        </TableRow>
                    </TableHead>
                    <TableBody>
                        {users.map((user) => (
                            <TableRow key={user.id}>
                                <TableCell>{user.username}</TableCell>
                                <TableCell>{user.full_name}</TableCell>
                                <TableCell>{user.email}</TableCell>
                                <TableCell>
                                    <Chip
                                        label={user.group ? user.group.name : "ללא קבוצה"}
                                        color={user.group ? 'primary' : 'default'}
                                        size="small"
                                    />
                                </TableCell>
                                <TableCell>
                                    <Chip
                                        label={user.is_active ? 'פעיל' : 'לא פעיל'}
                                        color={user.is_active ? 'success' : 'error'}
                                        size="small"
                                        variant="outlined"
                                    />
                                </TableCell>
                                <TableCell>
                                    {!(user.group?.name === 'Creator' && !isCurrentUserCreator) && (
                                        <>
                                            <IconButton onClick={() => handleOpen(user)}><EditIcon /></IconButton>
                                            <IconButton onClick={() => handleDelete(user.id)} color="error"><DeleteIcon /></IconButton>
                                        </>
                                    )}
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </TableContainer>

            <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
                <DialogTitle>{editingUser ? 'עריכת משתמש' : 'משתמש חדש'}</DialogTitle>
                <DialogContent>
                    <Box display="flex" flexDirection="column" gap={2} mt={1}>
                        <TextField
                            label="שם משתמש"
                            value={formData.username}
                            onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                            disabled={!!editingUser} // Cannot change username
                            fullWidth
                        />
                        <TextField
                            label="שם מלא"
                            value={formData.full_name}
                            onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                            fullWidth
                        />
                        <TextField
                            label="אימייל"
                            value={formData.email}
                            onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                            disabled={!!editingUser}
                            fullWidth
                        />
                        <FormControl fullWidth>
                            <InputLabel>קבוצת הרשאות (RBAC)</InputLabel>
                            <Select
                                value={formData.group_id || ''}
                                label="קבוצת הרשאות (RBAC)"
                                onChange={(e) => setFormData({ ...formData, group_id: e.target.value as string })}
                            >
                                <MenuItem value=""><em>ללא סיווג</em></MenuItem>
                                {groups.filter(g => isCurrentUserCreator || g.name !== 'Creator').map((g) => (
                                    <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>
                                ))}
                            </Select>
                        </FormControl>
                        <TextField
                            label={editingUser ? "סיסמה חדשה (השאר ריק כדי לא לשנות)" : "סיסמה"}
                            type="password"
                            value={formData.password}
                            onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                            fullWidth
                        />
                        <FormControlLabel
                            control={
                                <Switch
                                    checked={formData.is_active}
                                    onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
                                    color="success"
                                />
                            }
                            label={formData.is_active ? "משתמש פעיל" : "משתמש לא פעיל"}
                        />
                        <FormControlLabel
                            control={
                                <Switch
                                    checked={formData.force_password_change}
                                    onChange={(e) => setFormData({ ...formData, force_password_change: e.target.checked })}
                                    color="warning"
                                />
                            }
                            label="דרוש החלפת סיסמה בכניסה הבאה"
                        />
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={handleClose}>ביטול</Button>
                    <Button onClick={handleSubmit} variant="contained">שמור</Button>
                </DialogActions>
            </Dialog>
            <RbacManagementModal open={rbacOpen} onClose={() => { setRbacOpen(false); fetchGroups(); fetchUsers(); }} />
            <AuditLogModal open={auditOpen} onClose={() => setAuditOpen(false)} />
        </React.Fragment>
    );
};
