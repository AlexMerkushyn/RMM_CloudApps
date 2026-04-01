import React, { useEffect, useState, useRef } from 'react';
import { DataGrid, GridColDef, GridRenderCellParams } from '@mui/x-data-grid';
import {
    Box, Button, Typography, Dialog, DialogTitle, DialogContent, DialogActions,
    TextField, IconButton, Grid, Divider, FormControlLabel, Switch, Chip, Menu, MenuItem
} from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import DeleteIcon from '@mui/icons-material/Delete';
import AddIcon from '@mui/icons-material/Add';
import SettingsIcon from '@mui/icons-material/Settings';
import UploadFileIcon from '@mui/icons-material/UploadFile';
import DownloadIcon from '@mui/icons-material/Download';
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';
import SearchIcon from '@mui/icons-material/Search';
import { Autocomplete, InputAdornment } from '@mui/material';
import { api, Employee, Company } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';

interface EmployeesPageProps {
    company?: Company;
    onCompanyUpdate?: () => void;
}

export const EmployeesPage = ({ company, onCompanyUpdate }: EmployeesPageProps) => {
    const { enqueueSnackbar } = useSnackbar();
    const [employees, setEmployees] = useState<Employee[]>([]);
    const { user } = useAuth();
    const canEdit = checkPermission(user, 'portfolio.employees', 'write');
    const fileInputRef = useRef<HTMLInputElement>(null);

    // Dialogs
    const [openEmployee, setOpenEmployee] = useState(false);
    const [openSettings, setOpenSettings] = useState(false);
    const [exportAnchor, setExportAnchor] = useState<null | HTMLElement>(null);
    const [searchQuery, setSearchQuery] = useState('');

    // Employee Form State
    const [currentEmployee, setCurrentEmployee] = useState<Partial<Employee>>({});
    const [isTerminated, setIsTerminated] = useState(false);
    const [terminationDate, setTerminationDate] = useState<Date | null>(null);

    // Settings State
    const [settingsState, setSettingsState] = useState<{
        labels: Record<string, string>;
        hidden: string[];
        custom_fields: string[];
    }>({ labels: {}, hidden: [], custom_fields: [] });

    // Standard fields definition
    const standardFields = [
        { key: 'full_name', defaultLabel: 'שם מלא' },
        { key: 'email', defaultLabel: 'אימייל' },
        { key: 'work_phone', defaultLabel: 'טלפון עבודה' },
        { key: 'mobile_phone', defaultLabel: 'טלפון נייד' },
        { key: 'position', defaultLabel: 'תפקיד' },
        { key: 'username', defaultLabel: 'שם משתמש' }
    ];

    // Load Employees
    const loadEmployees = async () => {
        if (!company) return;
        try {
            const data = await api.getEmployees(company.id);
            setEmployees(data);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת עובדים", { variant: 'error' });
        }
    };

    const filteredEmployees = React.useMemo(() => {
        if (searchQuery.length < 2) return employees;
        const q = searchQuery.toLowerCase();
        return employees.filter(emp => {
            const searchTargets = [
                emp.full_name,
                emp.email,
                emp.username,
                emp.work_phone,
                emp.mobile_phone,
                emp.position,
                ...Object.values(emp.extra_data || {})
            ].map(v => String(v || '').toLowerCase());
            return searchTargets.some(target => target.includes(q));
        });
    }, [employees, searchQuery]);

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
            setIsTerminated(!!employee.terminated_date);
            setTerminationDate(employee.terminated_date ? new Date(employee.terminated_date) : null);
        } else {
            setCurrentEmployee({});
            setIsTerminated(false);
            setTerminationDate(null);
        }
        setOpenEmployee(true);
    };

    const handleSaveEmployee = async () => {
        if (!company) return;

        // Build payload with terminated_date
        const payload = {
            ...currentEmployee,
            terminated_date: isTerminated && terminationDate ? terminationDate.toISOString() : null
        };

        // Validate: at least one standard field or extra_data must be filled
        const hasStandardField = standardFields.some(f => payload[f.key as keyof typeof payload]);
        const hasExtraData = payload.extra_data && Object.keys(payload.extra_data).length > 0;

        if (!hasStandardField && !hasExtraData) {
            enqueueSnackbar("יש למלא לפחות שדה אחד", { variant: 'warning' });
            return;
        }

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
        } catch (e: any) {
            enqueueSnackbar(e.response?.data?.detail || "שגיאה בשמירה", { variant: 'error' });
        }
    };

    const handleDeleteEmployee = async (employeeId: string) => {
        if (!company || !window.confirm("האם למחוק עובד это?")) return;
        try {
            await api.deleteEmployee(company.id, employeeId);
            enqueueSnackbar("עובד נמחק בהצלחה", { variant: 'success' });
            loadEmployees();
        } catch (e) {
            enqueueSnackbar("שגיאה במחיקה", { variant: 'error' });
        }
    };

    const [selectionModel, setSelectionModel] = useState<any>({ type: 'include', ids: new Set() });

    const handleBulkDelete = async () => {
        let selectedIds: string[] = [];
        if (selectionModel.type === 'exclude') {
            const excludedIds = selectionModel.ids || new Set();
            selectedIds = employees
                .map(e => e.id)
                .filter(id => !excludedIds.has(id));
        } else {
            selectedIds = Array.from(selectionModel.ids || []) as string[];
        }

        if (!company || selectedIds.length === 0) return;
        if (!window.confirm(`האם למחוק ${selectedIds.length} עובדים?`)) return;
        
        try {
            await api.bulkDeleteEmployees(company.id, selectedIds);
            enqueueSnackbar("עובדים נמחקו בהצלחה", { variant: 'success' });
            setSelectionModel({ type: 'include', ids: new Set() });
            loadEmployees();
        } catch (e) {
            enqueueSnackbar("שגיאה במחיקה המונית", { variant: 'error' });
        }
    };

    // --- Import/Export ---
    const handleImportClick = () => {
        fileInputRef.current?.click();
    };

    const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
        if (!company) return;
        const file = event.target.files?.[0];
        if (!file) return;

        try {
            const result = await api.importEmployees(company.id, file);
            enqueueSnackbar(result.message, { variant: 'success' });
            if (result.errors.length > 0) {
                console.error('Import errors:', result.errors);
                enqueueSnackbar(`${result.errors.length} שורות נכשלו בייבוא`, { variant: 'warning' });
            }
            loadEmployees();
        } catch (e: any) {
            enqueueSnackbar(e.response?.data?.detail || "שגיאה בייבוא", { variant: 'error' });
        }

        // Reset file input
        if (fileInputRef.current) {
            fileInputRef.current.value = '';
        }
    };

    const handleExport = async (format: 'excel' | 'csv') => {
        if (!company) return;
        try {
            await api.exportEmployees(company.id, format);
            enqueueSnackbar(`יצוא הושלם בהצלחה (${format.toUpperCase()})`, { variant: 'success' });
        } catch (e) {
            enqueueSnackbar("שגיאה בייצוא", { variant: 'error' });
        }
        setExportAnchor(null);
    };

    // --- Settings Logic ---
    const handleSaveSettings = async () => {
        if (!company) return;
        try {
            await api.updateCompany(company.id, { employee_settings: settingsState });
            enqueueSnackbar("הגדרות נשמרו בהצלחה", { variant: 'success' });
            setOpenSettings(false);
            onCompanyUpdate?.();
        } catch (e) {
            enqueueSnackbar("שגיאה בשמירת הגדרות", { variant: 'error' });
        }
    };

    const toggleHidden = (field: string) => {
        setSettingsState(prev => ({
            ...prev,
            hidden: prev.hidden.includes(field)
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
        const name = prompt("שם השדה המותאם:");
        if (name && !settingsState.custom_fields.includes(name)) {
            setSettingsState(prev => ({
                ...prev,
                custom_fields: [...prev.custom_fields, name]
            }));
        }
    };

    const removeCustomField = (field: string) => {
        setSettingsState(prev => ({
            ...prev,
            custom_fields: prev.custom_fields.filter(f => f !== field)
        }));
    };

    // Helper to get display label
    const getLabel = (key: string, def: string) => settingsState.labels[key] || def;

    // --- Build DataGrid Columns ---
    const columns: GridColDef[] = [
        ...standardFields
            .filter(f => !settingsState.hidden.includes(f.key))
            .map(f => ({
                field: f.key,
                headerName: getLabel(f.key, f.defaultLabel),
                width: 150,
                flex: 1
            })),
        // Custom fields from extra_data
        ...settingsState.custom_fields.map(field => ({
            field: field,
            headerName: getLabel(field, field),
            width: 150,
            flex: 1,
            valueGetter: (_value: any, row: any) => row?.extra_data?.[field] || ''
        })),
        // Status column for terminated employees
        {
            field: 'status',
            headerName: 'סטטוס',
            width: 120,
            renderCell: (params: GridRenderCellParams) => {
                const row = params.row;
                if (!row) return null;
                if (row.terminated_date) {
                    const date = new Date(row.terminated_date).toLocaleDateString('he-IL');
                    return <Chip label={`פוטר - ${date}`} color="error" size="small" />;
                }
                return <Chip label="פעיל" color="success" size="small" />;
            }
        },
        // Actions
        {
            field: 'actions',
            headerName: 'פעולות',
            width: 120,
            sortable: false,
            renderCell: (params: GridRenderCellParams) => (
                <>
                    {canEdit && params.row && (
                        <>
                            <IconButton onClick={() => handleOpenEmployee(params.row as Employee)} color="primary">
                                <EditIcon />
                            </IconButton>
                            <IconButton onClick={() => handleDeleteEmployee(params.row.id)} color="error">
                                <DeleteIcon />
                            </IconButton>
                        </>
                    )}
                </>
            )
        }
    ];

    if (!company) return <Box p={3}><Typography>טוען...</Typography></Box>;

    return (
        <LocalizationProvider dateAdapter={AdapterDateFns}>
            <Box p={3}>
                <Box display="flex" alignItems="center" mb={2} gap={2} flexWrap="wrap">
                    <Typography variant="h5" sx={{ flexGrow: 1, minWidth: '200px' }}>
                        {getLabel('page_title', 'ניהול עובדים')}
                    </Typography>

                    <Autocomplete
                        freeSolo
                        options={searchQuery.length >= 2 ? employees.map(e => e.full_name || e.email || e.username || '') : []}
                        onInputChange={(_, value) => setSearchQuery(value)}
                        renderInput={(params) => (
                            <TextField
                                {...params}
                                label="חיפוש עובד..."
                                size="small"
                                sx={{ width: 250 }}
                                InputProps={{
                                    ...params.InputProps,
                                    startAdornment: (
                                        <InputAdornment position="start">
                                            <SearchIcon color="action" />
                                        </InputAdornment>
                                    ),
                                }}
                            />
                        )}
                    />

                    {canEdit && (
                        <>
                            <Button
                                variant="outlined"
                                startIcon={<UploadFileIcon />}
                                onClick={handleImportClick}
                            >
                                ייבוא מ-Excel
                            </Button>
                            <input
                                ref={fileInputRef}
                                type="file"
                                accept=".xlsx,.xls"
                                style={{ display: 'none' }}
                                onChange={handleFileChange}
                            />
                            <Button
                                variant="outlined"
                                startIcon={<DownloadIcon />}
                                onClick={(e) => setExportAnchor(e.currentTarget)}
                            >
                                ייצוא
                            </Button>
                            <Menu
                                anchorEl={exportAnchor}
                                open={Boolean(exportAnchor)}
                                onClose={() => setExportAnchor(null)}
                            >
                                <MenuItem onClick={() => handleExport('excel')}>ייצוא ל-Excel</MenuItem>
                                <MenuItem onClick={() => handleExport('csv')}>ייצוא ל-CSV</MenuItem>
                            </Menu>
                        </>
                    )}

                    {checkPermission(user, 'portfolio.employees', 'read') && (
                        <Button variant="outlined" startIcon={<SettingsIcon />} onClick={() => setOpenSettings(true)}>
                            הגדרות שדות
                        </Button>
                    )}

                    {canEdit && (
                        <Button 
                            variant="contained" 
                            color="error" 
                            startIcon={<DeleteIcon />} 
                            onClick={handleBulkDelete}
                            disabled={
                                selectionModel.type === 'exclude' 
                                    ? (employees.length - (selectionModel.ids?.size || 0) === 0)
                                    : (!selectionModel.ids || selectionModel.ids.size === 0)
                            }
                        >
                            מחק נבחרים ({
                                selectionModel.type === 'exclude'
                                    ? employees.length - (selectionModel.ids?.size || 0)
                                    : (selectionModel.ids?.size || 0)
                            })
                        </Button>
                    )}

                    {canEdit && (
                        <Button variant="contained" startIcon={<AddIcon />} onClick={() => handleOpenEmployee()}>
                            הוסף עובד
                        </Button>
                    )}
                </Box>

                <div style={{ height: 600, width: '100%' }}>
                    <DataGrid
                        rows={filteredEmployees}
                        columns={columns}
                        checkboxSelection={canEdit}
                        onRowSelectionModelChange={(newSelectionModel: any) => {
                            setSelectionModel(newSelectionModel);
                        }}
                        rowSelectionModel={selectionModel}
                        getRowClassName={(params) =>
                            params.row.terminated_date ? 'terminated-employee' : ''
                        }
                        sx={{
                            '& .terminated-employee': {
                                backgroundColor: '#ffebee',
                                '&:hover': {
                                    backgroundColor: '#ffcdd2',
                                },
                            },
                        }}
                    />
                </div>

                {/* Employee Dialog */}
                <Dialog open={openEmployee} onClose={() => setOpenEmployee(false)} maxWidth="md" fullWidth>
                    <DialogTitle>{currentEmployee.id ? 'עריכת עובד' : 'הוספת עובד'}</DialogTitle>
                    <DialogContent>
                        <Grid container spacing={2} sx={{ mt: 1 }}>
                            {/* Standard Fields */}
                            {standardFields.map(f => (
                                !settingsState.hidden.includes(f.key) && (
                                    <Grid size={6} key={f.key}>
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

                            {/* Auto-display all custom fields */}
                            {settingsState.custom_fields.map(field => (
                                <Grid size={6} key={field}>
                                    <TextField
                                        label={getLabel(field, field)}
                                        fullWidth
                                        value={currentEmployee.extra_data?.[field] || ''}
                                        onChange={e => setCurrentEmployee({
                                            ...currentEmployee,
                                            extra_data: {
                                                ...currentEmployee.extra_data,
                                                [field]: e.target.value
                                            }
                                        })}
                                    />
                                </Grid>
                            ))}

                            {/* Termination Section */}
                            <Grid size={12}>
                                <Divider sx={{ my: 2 }} />
                                <FormControlLabel
                                    control={
                                        <Switch
                                            checked={isTerminated}
                                            onChange={(e) => {
                                                setIsTerminated(e.target.checked);
                                                if (e.target.checked && !terminationDate) {
                                                    setTerminationDate(new Date());
                                                }
                                            }}
                                            color="error"
                                        />
                                    }
                                    label="עובד פוטר/התפטר"
                                />
                            </Grid>

                            {isTerminated && (
                                <Grid size={6}>
                                    <DatePicker
                                        label="תאריך פיטורין"
                                        value={terminationDate}
                                        onChange={(newValue) => setTerminationDate(newValue)}
                                        slotProps={{
                                            textField: {
                                                fullWidth: true,
                                            }
                                        }}
                                    />
                                </Grid>
                            )}
                        </Grid>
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
        </LocalizationProvider>
    );
};
