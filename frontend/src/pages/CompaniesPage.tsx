import React, { useEffect, useState } from 'react';
import { DataGrid, GridColDef, GridActionsCellItem } from '@mui/x-data-grid';
import { Box, Button, Dialog, DialogTitle, DialogContent, TextField, DialogActions, Typography, IconButton, FormControl, InputLabel, Select, MenuItem } from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import SettingsIcon from '@mui/icons-material/Settings';
import ViewListIcon from '@mui/icons-material/ViewList';
import DeleteIcon from '@mui/icons-material/Delete';
import { api, Company } from '../api/client';
import { useNavigate } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { BackupRestoreDialog } from '../components/BackupRestoreDialog';
import { ModuleManagementModal } from '../components/ModuleManagementModal';

export const CompaniesPage = () => {
    const [companies, setCompanies] = useState<Company[]>([]);
    const [open, setOpen] = useState(false);
    const [backupOpen, setBackupOpen] = useState(false);
    const [modulesOpen, setModulesOpen] = useState(false);
    const [newCompany, setNewCompany] = useState<Partial<Company>>({ name: '', slug: '', parent_id: null });
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canCreateDelete = checkPermission(user, 'companies', 'write');
    const canEdit = canCreateDelete;
    const canSmtp = checkPermission(user, 'system.smtp', 'read');
    const canForms = checkPermission(user, 'tickets.forms', 'write');
    const canBackup = checkPermission(user, 'system.backup', 'read');
    const canModules = checkPermission(user, 'system.modules', 'write');

    const load = async () => {
        try {
            const data = await api.getCompanies();
            setCompanies(data);
        } catch (e) {
            enqueueSnackbar("Failed to load companies", { variant: 'error' });
        }
    };

    useEffect(() => { load(); }, []);

    const handleCreate = async () => {
        try {
            await api.createCompany({ ...newCompany, is_active: true });
            setOpen(false);
            setNewCompany({ name: '', slug: '', parent_id: null });
            load();
            enqueueSnackbar("החברה נוצרה בהצלחה", { variant: 'success' });
        } catch (e) {
            enqueueSnackbar("שגיאה ביצירת חברה", { variant: 'error' });
        }
    };

    const [deleteId, setDeleteId] = useState<string | null>(null);

    const handleDeleteClick = (id: string) => {
        setDeleteId(id);
    };

    const handleDeleteConfirm = async () => {
        if (deleteId) {
            try {
                await api.deleteCompany(deleteId);
                load();
                enqueueSnackbar("החברה נמחקה בהצלחה", { variant: 'success' });
            } catch (e) {
                enqueueSnackbar("שגיאה במחיקת חברה", { variant: 'error' });
            } finally {
                setDeleteId(null);
            }
        }
    };

    const [editId, setEditId] = useState<string | null>(null);
    const [editCompany, setEditCompany] = useState<Partial<Company>>({ name: '', slug: '', parent_id: null });

    const handleEditClick = (company: Company) => {
        setEditId(company.id);
        setEditCompany({ name: company.name, slug: company.slug, parent_id: company.parent_id || null });
    };

    const handleUpdate = async () => {
        if (editId) {
            try {
                await api.updateCompany(editId, editCompany);
                setEditId(null);
                setEditCompany({ name: '', slug: '', parent_id: null });
                load();
                enqueueSnackbar("החברה עודכנה בהצלחה", { variant: 'success' });
            } catch (e) {
                enqueueSnackbar("שגיאה בעדכון חברה", { variant: 'error' });
            }
        }
    };

    const columns: GridColDef[] = [
        { field: 'name', headerName: 'שם חברה', flex: 1 },
        { field: 'parent_id', headerName: 'חברת אם', width: 200, valueGetter: (params) => {
            const parent = companies.find(c => c.id === params);
            return parent ? parent.name : '-';
        }},
        { field: 'slug', headerName: 'מזהה (Slug)', width: 150 },
        {
            field: 'actions',
            headerName: 'פעולות',
            width: 180,
            renderCell: (params) => (
                <>
                    {canEdit && (
                        <IconButton onClick={() => handleEditClick(params.row as Company)} color="primary"><EditIcon /></IconButton>
                    )}
                    {canSmtp && (
                        <IconButton onClick={() => navigate(`/companies/${params.id}/smtp`)} color="primary"><SettingsIcon /></IconButton>
                    )}
                    {canForms && (
                        <IconButton onClick={() => navigate(`/companies/${params.id}/form`)} color="primary"><ViewListIcon /></IconButton>
                    )}
                    {canCreateDelete && (
                        <IconButton onClick={() => handleDeleteClick(params.id as string)} color="error"><DeleteIcon /></IconButton>
                    )}
                </>
            )
        }
    ];

    return (
        <Box p={3}>
            <Box display="flex" justifyContent="space-between" mb={2}>
                <Typography variant="h4">ניהול חברות</Typography>
                <Box gap={2} display="flex">
                    {canBackup && (
                        <Button variant="outlined" color="secondary" onClick={() => setBackupOpen(true)}>גיבוי ושחזור</Button>
                    )}
                    {canSmtp && (
                        <Button variant="outlined" onClick={() => navigate('/global-smtp')}>הגדרות SMTP כלליות</Button>
                    )}
                    {canCreateDelete && (
                        <Button
                            variant="outlined"
                            color="primary"
                            onClick={() => document.getElementById('excel-import-input')?.click()}
                        >
                            יבוא מאקסל
                        </Button>
                    )}
                    {canModules && (
                        <Button
                            variant="outlined"
                            color="info"
                            onClick={() => setModulesOpen(true)}
                        >
                            ניהול מודולים
                        </Button>
                    )}
                    {canCreateDelete && (
                        <Button variant="contained" onClick={() => setOpen(true)}>הוסף חברה</Button>
                    )}
                </Box>
            </Box>
            <div style={{ height: 600, width: '100%' }}>
                <DataGrid rows={companies} columns={columns} />
            </div>

            <input
                type="file"
                id="excel-import-input"
                style={{ display: 'none' }}
                accept=".xlsx, .xls"
                onChange={async (e) => {
                    if (e.target.files && e.target.files[0]) {
                        const file = e.target.files[0];
                        try {
                            const res = await api.importCompaniesExcel(file);
                            enqueueSnackbar(res.message, { variant: 'success' });
                            load();
                        } catch (err: any) {
                            const errorMsg = err.response?.data?.detail || "שגיאה בייבוא מהאקסל";
                            enqueueSnackbar(errorMsg, { variant: 'error', autoHideDuration: 6000 });
                        }
                        e.target.value = '';
                    }
                }}
            />

            <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
                <DialogTitle>חברה חדשה</DialogTitle>
                <DialogContent>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                        <TextField autoFocus label="שם חברה" fullWidth value={newCompany.name || ''} onChange={e => setNewCompany({ ...newCompany, name: e.target.value })} />
                        <TextField label="מזהה (Slug)" fullWidth value={newCompany.slug || ''} onChange={e => setNewCompany({ ...newCompany, slug: e.target.value })} />
                        
                        <FormControl fullWidth>
                            <InputLabel>חברת אם (Parent)</InputLabel>
                            <Select
                                value={newCompany.parent_id || ''}
                                label="חברת אם (Parent)"
                                onChange={(e) => setNewCompany({ ...newCompany, parent_id: e.target.value || null })}
                            >
                                <MenuItem value=""><em>ללא (חברת אם)</em></MenuItem>
                                {companies.map(c => (
                                    <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>
                                ))}
                            </Select>
                        </FormControl>
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setOpen(false)}>ביטול</Button>
                    <Button onClick={handleCreate} variant="contained">צור</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!editId} onClose={() => setEditId(null)} fullWidth maxWidth="sm">
                <DialogTitle>ערוך חברה</DialogTitle>
                <DialogContent>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                        <TextField autoFocus label="שם חברה" fullWidth value={editCompany.name || ''} onChange={e => setEditCompany({ ...editCompany, name: e.target.value })} />
                        <TextField label="מזהה (Slug)" fullWidth value={editCompany.slug || ''} onChange={e => setEditCompany({ ...editCompany, slug: e.target.value })} />
                        
                        <FormControl fullWidth>
                            <InputLabel>חברת אם (Parent)</InputLabel>
                            <Select
                                value={editCompany.parent_id || ''}
                                label="חברת אם (Parent)"
                                onChange={(e) => setEditCompany({ ...editCompany, parent_id: e.target.value || null })}
                            >
                                <MenuItem value=""><em>ללא (חברת אם)</em></MenuItem>
                                {companies.filter(c => c.id !== editId).map(c => (
                                    <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>
                                ))}
                            </Select>
                        </FormControl>
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEditId(null)}>ביטול</Button>
                    <Button onClick={handleUpdate} variant="contained">עדכן</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!deleteId} onClose={() => setDeleteId(null)}>
                <DialogTitle>מחיקת חברה</DialogTitle>
                <DialogContent>
                    <Typography>האם אתה בטוח שברצונך למחוק חברה זו? פעולה זו אינה הפיכה.</Typography>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setDeleteId(null)}>ביטול</Button>
                    <Button onClick={handleDeleteConfirm} color="error" autoFocus>מחק</Button>
                </DialogActions>
            </Dialog>

            {canBackup && (
                <BackupRestoreDialog open={backupOpen} onClose={() => setBackupOpen(false)} />
            )}
            {canModules && (
                <ModuleManagementModal open={modulesOpen} onClose={() => setModulesOpen(false)} />
            )}
        </Box>
    );
};
