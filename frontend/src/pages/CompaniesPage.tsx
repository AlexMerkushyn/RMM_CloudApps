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

export const CompaniesPage = () => {
    const [companies, setCompanies] = useState<Company[]>([]);
    const [open, setOpen] = useState(false);
    const [newCompany, setNewCompany] = useState({ name: '', slug: '' });
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();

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

    const columns: GridColDef[] = [
        { field: 'name', headerName: 'שם חברה', flex: 1 },
        { field: 'slug', headerName: 'מזהה (Slug)', width: 150 },
        {
            field: 'actions',
            headerName: 'פעולות',
            width: 180,
            renderCell: (params) => (
                <>
                    <IconButton onClick={() => navigate(`/companies/${params.id}/smtp`)} color="primary"><SettingsIcon /></IconButton>
                    <IconButton onClick={() => navigate(`/companies/${params.id}/form`)} color="primary"><ViewListIcon /></IconButton>
                    <IconButton onClick={() => handleDeleteClick(params.id as string)} color="error"><DeleteIcon /></IconButton>
                </>
            )
        }
    ];

    return (
        <Box p={3}>
            <Box display="flex" justifyContent="space-between" mb={2}>
                <Typography variant="h4">ניהול חברות</Typography>
                <Box gap={2} display="flex">
                    <Button variant="outlined" onClick={() => navigate('/global-smtp')}>הגדרות SMTP כלליות</Button>
                    <Button variant="contained" onClick={() => setOpen(true)}>הוסף חברה</Button>
                </Box>
            </Box>
            <div style={{ height: 600, width: '100%' }}>
                <DataGrid rows={companies} columns={columns} />
            </div>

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
        </Box>
    );
};
