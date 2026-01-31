import React, { useEffect, useState } from 'react';
import { DataGrid, GridColDef, GridRenderCellParams } from '@mui/x-data-grid';
import { Box, Button, Typography, Dialog, DialogTitle, DialogContent, DialogActions, TextField, IconButton, Grid, Divider, FormControlLabel, Switch, Chip } from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import DeleteIcon from '@mui/icons-material/Delete';
import AddIcon from '@mui/icons-material/Add';
import SettingsIcon from '@mui/icons-material/Settings';
import { api, Employee, Company } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';

interface EmployeesPageProps {
    company?: Company;
    onCompanyUpdate?: () => void; // To refresh parent state if settings change
}

export const EmployeesPage = ({ company, onCompanyUpdate }: EmployeesPageProps) => {
    const { enqueueSnackbar } = useSnackbar();
    const [employees, setEmployees] = useState<Employee[]>([]);
    const { user } = useAuth();
    const canEdit = user?.role === 'admin' || user?.role === 'technician';

    // Dialogs
    const [openEmployee, setOpenEmployee] = useState(false);
    const [openSettings, setOpenSettings] = useState(false);

    // Employee Form State
    const [currentEmployee, setCurrentEmployee] = useState<Partial<Employee>>({});
    const [extraDataPairs, setExtraDataPairs] = useState<{ key: string, value: string }[]>([]);

    // Settings State
    const [settingsState, setSettingsState] = useState<{
        labels: Record<string, string>;
        hidden: string[];
        custom_fields: string[];
    }>({ labels: {}, hidden: [], custom_fields: [] });

    // Load Items
    const loadEmployees = async () => {
        if (!company) return;
        try {
            const data = await api.getEmployees(company.id);
            setEmployees(data);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת עובדים", { variant: 'error' });
        }
    };

    useEffect(() => {
        if (company) {
            loadEmployees();
            setSettingsState({
                labels: company.employee_settings?.labels || {},
                hidden: company.employee_settings?.hidden || [],
                custom_fields: company.employee_settings?.custom_fields || []
            });
        }
    }, [company]);

    // --- Employee CRUD ---
    const handleOpenEmployee = (employee?: Employee) => {
        if (employee) {
            setCurrentEmployee(employee);
            const pairs = Object.entries(employee.extra_data || {}).map(([key, value]) => ({ key, value: String(value) }));
            setExtraDataPairs(pairs);
        } else {
            setCurrentEmployee({});
            setExtraDataPairs([]);
        }
        setOpenEmployee(true);
    };

    const handleSaveEmployee = async () => {
        if (!company) return;
        const extra_data: Record<string, any> = {};
        extraDataPairs.forEach(p => { if (p.key) extra_data[p.key] = p.value; });
        const payload = { ...currentEmployee, extra_data };

        try {
            if (payload.id) {
                await api.updateEmployee(company.id, payload.id, payload);
                enqueueSnackbar("עובד עודכן בהצלחה", { variant: 'success' });
            } else {
                await api.createEmployee(company.id, payload);
                enqueueSnackbar("עובד נוצר בהצלחה", { variant: 'success' });
            }
            setOpenEmployee(false);
            loadEmployees();
        } catch (e) {
            enqueueSnackbar("שגיאה בשמירה", { variant: 'error' });
        }
    };

    const handleDeleteEmployee = async (employeeId: string) => {
        if (!company || !window.confirm("האם למחוק עובד זה?")) return;
        try {
            await api.deleteEmployee(company.id, employeeId);
            enqueueSnackbar("עובד נמחק בהצלחה", { variant: 'success' });
            loadEmployees();
        } catch (e) {
            enqueueSnackbar("שגיאה במחיקה", { variant: 'error' });
        }
    };

    // --- Settings Logic ---
    const handleSaveSettings = async () => {
        if (!company) return;
        try {
            const updatedCompany = {
                ...company,
                employee_settings: settingsState
            };
            // Ensure we send only updatable fields if api restricts types, usually partial is fine
            await api.updateCompany(company.id, { employee_settings: settingsState });
            enqueueSnackbar("הגדרות נשמרו", { variant: 'success' });
            setOpenSettings(false);
            if (onCompanyUpdate) onCompanyUpdate();
        } catch (e) {
            enqueueSnackbar("שגיאה בשמירת הגדרות", { variant: 'error' });
        }
    };

    const toggleHidden = (field: string) => {
        const isHidden = settingsState.hidden.includes(field);
        setSettingsState(prev => ({
            ...prev,
            hidden: isHidden
                ? prev.hidden.filter(f => f !== field)
                : [...prev.hidden, field]
        }));
    };

    const updateLabel = (field: string, label: string) => {
        setSettingsState(prev => ({
            ...prev,
            labels: { ...prev.labels, [field]: label }
        }));
    };

    const addCustomField = () => {
        const name = prompt("הכנס שם שדה באנגלית (מפתח):");
        if (name && !settingsState.custom_fields.includes(name)) {
            setSettingsState(prev => ({
                ...prev,
                custom_fields: [...prev.custom_fields, name]
            }));
        }
    };

    const removeCustomField = (field: string) => {
        if (window.confirm("האם להסיר את השדה מהתצוגה?")) {
            setSettingsState(prev => ({
                ...prev,
                custom_fields: prev.custom_fields.filter(f => f !== field)
            }));
        }
    };

    // --- Columns Construction ---
    const standardFields = [
        { key: 'full_name', defaultLabel: 'שם מלא' },
        { key: 'position', defaultLabel: 'תפקיד' },
        { key: 'email', defaultLabel: 'אימייל' },
        { key: 'work_phone', defaultLabel: 'טלפון עבודה' },
        { key: 'mobile_phone', defaultLabel: 'נייד' },
        { key: 'username', defaultLabel: 'שם משתמש' },
    ];

    const getLabel = (key: string, def: string) => settingsState.labels[key] || def;

    const columns: GridColDef[] = [
        // Standard Columns
        ...standardFields
            .filter(f => !settingsState.hidden.includes(f.key))
            .map(f => ({
                field: f.key,
                headerName: getLabel(f.key, f.defaultLabel),
                flex: 1,
                minWidth: 120
            })),

        // Custom Columns
        ...settingsState.custom_fields.map(fieldKey => ({
            field: `custom_${fieldKey}`, // Virtual field for grid unique ID
            headerName: getLabel(fieldKey, fieldKey),
            flex: 1,
            minWidth: 120,
            valueGetter: (value: any, row: Employee) => row?.extra_data?.[fieldKey] || ''
        })),

        // Actions
        {
            field: 'actions',
            headerName: 'פעולות',
            width: 120,
            renderCell: (params: GridRenderCellParams) => (
                <>
                    {canEdit && (
                        <>
                            <IconButton onClick={() => handleOpenEmployee(params.row as Employee)} color="primary"><EditIcon /></IconButton>
                            <IconButton onClick={() => handleDeleteEmployee(params.row.id)} color="error"><DeleteIcon /></IconButton>
                        </>
                    )}
                </>
            )
        }
    ];

    if (!company) return <Box p={3}><Typography>טוען...</Typography></Box>;

    return (
        <Box p={3}>
            <Box display="flex" alignItems="center" mb={2} gap={2}>
                <Typography variant="h5" sx={{ flexGrow: 1 }}>{getLabel('page_title', 'ניהול עובדים')}</Typography>
                {user?.role !== 'helpdesk' && (
                    <Button variant="outlined" startIcon={<SettingsIcon />} onClick={() => setOpenSettings(true)}>
                        הגדרות שדות
                    </Button>
                )}
                {canEdit && (
                    <Button variant="contained" startIcon={<AddIcon />} onClick={() => handleOpenEmployee()}>
                        הוסף עובד
                    </Button>
                )}
            </Box>

            <div style={{ height: 600, width: '100%' }}>
                <DataGrid rows={employees} columns={columns} />
            </div>

            {/* Employee Dialog */}
            <Dialog open={openEmployee} onClose={() => setOpenEmployee(false)} maxWidth="sm" fullWidth>
                <DialogTitle>{currentEmployee.id ? 'עריכת עובד' : 'הוספת עובד'}</DialogTitle>
                <DialogContent>
                    <Grid container spacing={2} sx={{ mt: 1 }}>
                        {standardFields.map(f => (
                            !settingsState.hidden.includes(f.key) && (
                                <Grid size={{ xs: 6 }} key={f.key}>
                                    <TextField
                                        label={getLabel(f.key, f.defaultLabel)}
                                        fullWidth
                                        // @ts-ignore
                                        value={currentEmployee[f.key] || ''}
                                        // @ts-ignore
                                        onChange={e => setCurrentEmployee({ ...currentEmployee, [f.key]: e.target.value })}
                                    />
                                </Grid>
                            )
                        ))}
                    </Grid>

                    <Divider sx={{ my: 2 }}>שדות נוספים</Divider>
                    {/* Standard Extra Data Editing */}
                    {extraDataPairs.map((pair, idx) => (
                        <Box key={idx} display="flex" gap={1} mb={1} alignItems="center">
                            <TextField size="small" label="מפתח" value={pair.key} onChange={e => {
                                const newPairs = [...extraDataPairs];
                                newPairs[idx].key = e.target.value;
                                setExtraDataPairs(newPairs);
                            }} />
                            <TextField size="small" label="ערך" fullWidth value={pair.value} onChange={e => {
                                const newPairs = [...extraDataPairs];
                                newPairs[idx].value = e.target.value;
                                setExtraDataPairs(newPairs);
                            }} />
                            <IconButton onClick={() => {
                                const newPairs = [...extraDataPairs];
                                newPairs.splice(idx, 1);
                                setExtraDataPairs(newPairs);
                            }} color="error" size="small"><DeleteIcon /></IconButton>
                        </Box>
                    ))}
                    <Button startIcon={<AddIcon />} onClick={() => setExtraDataPairs([...extraDataPairs, { key: '', value: '' }])} size="small">
                        הוסף נתון (ידני)
                    </Button>

                    {/* Auto-fill hints for custom fields */}
                    {settingsState.custom_fields.length > 0 && (
                        <Box mt={2}>
                            <Typography variant="caption" color="textSecondary">שדות מוגדרים (לחץ להוספה מהירה):</Typography>
                            <Box display="flex" gap={1} flexWrap="wrap" mt={0.5}>
                                {settingsState.custom_fields.map(field => (
                                    <Chip
                                        key={field}
                                        label={getLabel(field, field)}
                                        onClick={() => {
                                            if (!extraDataPairs.find(p => p.key === field)) {
                                                setExtraDataPairs([...extraDataPairs, { key: field, value: '' }]);
                                            }
                                        }}
                                        size="small"
                                    />
                                ))}
                            </Box>
                        </Box>
                    )}

                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setOpenEmployee(false)}>ביטול</Button>
                    <Button onClick={handleSaveEmployee} variant="contained">שמור</Button>
                </DialogActions>
            </Dialog>

            {/* Settings Dialog */}
            <Dialog open={openSettings} onClose={() => setOpenSettings(false)} maxWidth="sm" fullWidth>
                <DialogTitle>הגדרות שדות ותצוגה</DialogTitle>
                <DialogContent>
                    <Typography variant="subtitle2" sx={{ mt: 2, mb: 1 }}>שדות מערכת (הסתר/שנה שם):</Typography>
                    {standardFields.map(f => (
                        <Box key={f.key} display="flex" alignItems="center" gap={2} mb={1}>
                            <FormControlLabel
                                control={
                                    <Switch
                                        checked={!settingsState.hidden.includes(f.key)}
                                        onChange={() => toggleHidden(f.key)}
                                        size="small"
                                    />
                                }
                                label=""
                            />
                            <Typography variant="body2" sx={{ width: 100 }}>{f.defaultLabel}</Typography>
                            <TextField
                                size="small"
                                placeholder="תווית תצוגה"
                                value={settingsState.labels[f.key] || ''}
                                onChange={e => updateLabel(f.key, e.target.value)}
                                disabled={settingsState.hidden.includes(f.key)}
                            />
                        </Box>
                    ))}

                    <Divider sx={{ my: 2 }} />
                    <Typography variant="subtitle2" sx={{ mb: 1 }}>שדות מותאמים (עמודות נוספות):</Typography>
                    {settingsState.custom_fields.map(field => (
                        <Box key={field} display="flex" alignItems="center" gap={2} mb={1}>
                            <Typography variant="body2" sx={{ width: 140 }}>{field}</Typography>
                            <TextField
                                size="small"
                                placeholder="תווית תצוגה"
                                value={settingsState.labels[field] || ''}
                                onChange={e => updateLabel(field, e.target.value)}
                                fullWidth
                            />
                            <IconButton color="error" size="small" onClick={() => removeCustomField(field)}>
                                <DeleteIcon />
                            </IconButton>
                        </Box>
                    ))}
                    <Button startIcon={<AddIcon />} onClick={addCustomField} variant="outlined" size="small">
                        הוסף עמודה מותאמת
                    </Button>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setOpenSettings(false)}>סגור</Button>
                    <Button onClick={handleSaveSettings} variant="contained">שמור הגדרות</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
