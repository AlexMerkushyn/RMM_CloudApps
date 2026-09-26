import React, { useState, useEffect } from 'react';
import { Box, Paper, Typography, IconButton, Grid, TextField, Button, Divider, Tooltip } from '@mui/material';
import EditIcon from '@mui/icons-material/Edit';
import SaveIcon from '@mui/icons-material/Save';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import { Company, api } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { NotesBoard } from '../components/NotesBoard';

interface BlockItem {
    label: string;
    value: string;
}

interface PortfolioData {
    general: BlockItem[];
    services_location: BlockItem[];
    used_services: BlockItem[];
}

const getDefaultGeneral = () => [
    { label: 'טלפון', value: '' },
    { label: 'כתובת', value: '' },
    { label: 'אימייל מרכזי', value: '' },
    { label: 'קו אינטרנט', value: '' },
];

const getDefaultLocation = () => [
    { label: 'דואר', value: '' },
    { label: 'שרתים', value: '' },
    { label: 'גיבוי', value: '' },
    { label: 'דומיין', value: '' },
];

const getDefaultServices = () => [
    { label: 'Acronis', value: '' },
    { label: 'Threatlocker', value: '' },
    { label: 'Eset', value: '' },
    { label: 'DUO', value: '' },
    { label: 'Antispam', value: '' },
];

interface Props {
    company: Company;
    onUpdate: () => void;
}

export const CompanyHome = ({ company, onUpdate }: Props) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const [isEditing, setIsEditing] = useState(false);
    const [data, setData] = useState<PortfolioData>({
        general: [],
        services_location: [],
        used_services: []
    });

    useEffect(() => {
        if (!company) return;
        // Initialize data from company or defaults
        const current = company.portfolio_data || {};
        setData({
            general: current.general?.length ? current.general : getDefaultGeneral(),
            services_location: current.services_location?.length ? current.services_location : getDefaultLocation(),
            used_services: current.used_services?.length ? current.used_services : getDefaultServices(),
        });
    }, [company]);

    if (!company) return <Box p={3}><Typography>טוען נתונים...</Typography></Box>;

    const handleSave = async () => {
        try {
            await api.updateCompany(company.id, {
                portfolio_data: data
            });
            enqueueSnackbar('נתונים נשמרו בהצלחה', { variant: 'success' });
            setIsEditing(false);
            onUpdate();
        } catch (e) {
            enqueueSnackbar('שגיאה בשמירה', { variant: 'error' });
            console.error(e);
        }
    };

    const updateItem = (section: keyof PortfolioData, index: number, field: keyof BlockItem, value: string) => {
        const newData = { ...data };
        newData[section][index][field] = value;
        setData(newData);
    };

    const addItem = (section: keyof PortfolioData) => {
        const newData = { ...data };
        newData[section].push({ label: '', value: '' });
        setData(newData);
    };

    const removeItem = (section: keyof PortfolioData, index: number) => {
        const newData = { ...data };
        newData[section].splice(index, 1);
        setData(newData);
    };

    const renderBlock = (title: string, section: keyof PortfolioData) => (
        <Paper sx={{ p: 2, height: '100%', display: 'flex', flexDirection: 'column' }}>
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
                <Typography variant="h6" color="primary">{title}</Typography>
                {isEditing && (
                    <Tooltip title="הוסף שדה">
                        <IconButton size="small" onClick={() => addItem(section)} color="primary">
                            <AddIcon />
                        </IconButton>
                    </Tooltip>
                )}
            </Box>
            <Divider sx={{ mb: 2 }} />
            <Box display="flex" flexDirection="column" gap={2} flex={1}>
                {Array.isArray(data[section]) && data[section].map((item, idx) => (
                    <Box key={idx} display="flex" gap={1} alignItems="center">
                        {isEditing ? (
                            <>
                                <TextField
                                    label="שם השדה"
                                    size="small"
                                    value={item.label}
                                    onChange={(e) => updateItem(section, idx, 'label', e.target.value)}
                                    sx={{ width: '40%' }}
                                />
                                <TextField
                                    label="ערך"
                                    size="small"
                                    value={item.value}
                                    onChange={(e) => updateItem(section, idx, 'value', e.target.value)}
                                    sx={{ flex: 1 }}
                                />
                                <IconButton size="small" color="error" onClick={() => removeItem(section, idx)}>
                                    <DeleteIcon fontSize="small" />
                                </IconButton>
                            </>
                        ) : (
                            <Box display="flex" justifyContent="space-between" width="100%" py={0.5} borderBottom={1} borderColor="divider">
                                <Typography variant="subtitle2" fontWeight="bold">{item.label}:</Typography>
                                <Typography variant="body2">{item.value || '-'}</Typography>
                            </Box>
                        )}
                    </Box>
                ))}
            </Box>
        </Paper>
    );

    return (
        <Box p={1} display="flex" flexDirection="column" height="calc(100vh - 140px)">
            {/* Header */}
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={2} flexShrink={0}>
                <Typography variant="h5">דף הבית - {company.name}</Typography>
                {checkPermission(user, 'portfolio.home', 'write') && (
                    <Button
                        variant="contained"
                        startIcon={isEditing ? <SaveIcon /> : <EditIcon />}
                        onClick={isEditing ? handleSave : () => setIsEditing(true)}
                        color={isEditing ? 'success' : 'primary'}
                    >
                        {isEditing ? 'שמור שינויים' : 'ערוך פרטים'}
                    </Button>
                )}
            </Box>

            {/* Top 3 blocks (company card data: portfolio.home) */}
            {checkPermission(user, 'portfolio.home', 'read') && (
            <Box display="flex" gap={2} mb={2} flexShrink={0} flexWrap={{ xs: 'wrap', md: 'nowrap' }}>
                <Box flex={1} minWidth={{ xs: '100%', md: '30%' }}>
                    {renderBlock('מידע כללי', 'general')}
                </Box>
                <Box flex={1} minWidth={{ xs: '100%', md: '30%' }}>
                    {renderBlock('מיקום שירותים', 'services_location')}
                </Box>
                <Box flex={1} minWidth={{ xs: '100%', md: '30%' }}>
                    {renderBlock('שירותים בשימוש', 'used_services')}
                </Box>
            </Box>
            )}

            {/* Notes Board - занимает оставшееся пространство */}
            {checkPermission(user, 'portfolio.notes', 'read') && (
                <Box flex={1} overflow="hidden">
                    <NotesBoard companyId={company.id} />
                </Box>
            )}
        </Box>
    );
};
