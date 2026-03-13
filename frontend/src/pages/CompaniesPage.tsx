import React, { useEffect, useState } from 'react';
import { DataGrid, GridColDef, GridActionsCellItem } from '@mui/x-data-grid';
import { Box, Button, Dialog, DialogTitle, DialogContent, TextField, DialogActions, Typography, IconButton } from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import SettingsIcon from '@mui/icons-material/Settings';
import ViewListIcon from '@mui/icons-material/ViewList';
import DeleteIcon from '@mui/icons-material/Delete';
import { api, Company } from '../api/client';
import { useNavigate } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { BackupRestoreDialog } from '../components/BackupRestoreDialog';

export const CompaniesPage = () => {
    const [companies, setCompanies] = useState<Company[]>([]);
    const [open, setOpen] = useState(false);
    const [backupOpen, setBackupOpen] = useState(false);
    const [newCompany, setNewCompany] = useState({ name: '', slug: '' });
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const isAdmin = user?.role === 'ADMIN';
    const isTech = user?.role === 'TECHNICIAN';
    const canCreateDelete = isAdmin;
    const canEdit = isAdmin || isTech;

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
            setNewCompany({ name: '', slug: '' });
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
    const [editCompany, setEditCompany] = useState({ name: '', slug: '' });

    const handleEditClick = (company: Company) => {
        setEditId(company.id);
        setEditCompany({ name: company.name, slug: company.slug });
    };

    const handleUpdate = async () => {
        if (editId) {
            try {
                await api.updateCompany(editId, editCompany);
                setEditId(null);
                setEditCompany({ name: '', slug: '' });
                load();
                enqueueSnackbar("החברה עודכנה בהצלחה", { variant: 'success' });
            } catch (e) {
                enqueueSnackbar("שגיאה בעדכון חברה", { variant: 'error' });
            }
        }
    };

    const columns: GridColDef[] = [
        { field: 'name', headerName: 'שם חברה', flex: 1 },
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
                    <IconButton onClick={() => navigate(`/companies/${params.id}/smtp`)} color="primary"><SettingsIcon /></IconButton>
                    <IconButton onClick={() => navigate(`/companies/${params.id}/form`)} color="primary"><ViewListIcon /></IconButton>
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
                    {isAdmin && (
                        <>
                            <Button variant="outlined" color="secondary" onClick={() => setBackupOpen(true)}>גיבוי ושחזור</Button>
                            <Button variant="outlined" onClick={() => navigate('/global-smtp')}>הגדרות SMTP כלליות</Button>
                            <Button 
                                variant="outlined" 
                                color="primary" 
                                onClick={() => document.getElementById('excel-import-input')?.click()}
                            >
                                יבוא מאקסל
                            </Button>
                        </>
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

            <Dialog open={open} onClose={() => setOpen(false)}>
                <DialogTitle>חברה חדשה</DialogTitle>
                <DialogContent>
                    <TextField autoFocus margin="dense" label="שם חברה" fullWidth value={newCompany.name} onChange={e => setNewCompany({ ...newCompany, name: e.target.value })} />
                    <TextField margin="dense" label="מזהה (Slug)" fullWidth value={newCompany.slug} onChange={e => setNewCompany({ ...newCompany, slug: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setOpen(false)}>ביטול</Button>
                    <Button onClick={handleCreate}>צור</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!editId} onClose={() => setEditId(null)}>
                <DialogTitle>ערוך חברה</DialogTitle>
                <DialogContent>
                    <TextField autoFocus margin="dense" label="שם חברה" fullWidth value={editCompany.name} onChange={e => setEditCompany({ ...editCompany, name: e.target.value })} />
                    <TextField margin="dense" label="מזהה (Slug)" fullWidth value={editCompany.slug} onChange={e => setEditCompany({ ...editCompany, slug: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEditId(null)}>ביטול</Button>
                    <Button onClick={handleUpdate}>עדכן</Button>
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

            {isAdmin && (
                <BackupRestoreDialog open={backupOpen} onClose={() => setBackupOpen(false)} />
            )}
        </Box>
    );
};
