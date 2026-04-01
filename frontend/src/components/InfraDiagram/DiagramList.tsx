import React, { useEffect, useState, useCallback } from 'react';
import {
    Box, Typography, Button, Dialog, DialogTitle, DialogContent, DialogActions,
    TextField, IconButton, Chip, CircularProgress, Tooltip, Grid, Card, CardContent, CardActions, CardActionArea
} from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import EditIcon from '@mui/icons-material/Edit';
import DeleteIcon from '@mui/icons-material/Delete';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import CloudQueueIcon from '@mui/icons-material/CloudQueue';
import DnsIcon from '@mui/icons-material/Dns';
import StorageIcon from '@mui/icons-material/Storage';
import SettingsEthernetIcon from '@mui/icons-material/SettingsEthernet';

import { api } from '../../api/client';
import { useSnackbar } from 'notistack';
import { DiagramListItem } from '../../types/diagram';
import { PermissionGuard, checkPermission } from '../PermissionGuard';
import { useAuth } from '../../contexts/AuthContext';

interface DiagramListProps {
    companyId: string;
    onOpen: (diagram: DiagramListItem) => void;
}

// Background gradients for placeholder previews
const PREVIEW_GRADIENTS = [
    ['#4facfe', '#00f2fe'],
    ['#43e97b', '#38f9d7'],
    ['#fa709a', '#fee140'],
    ['#667eea', '#764ba2'],
    ['#89f7fe', '#66a6ff'],
    ['#ff0844', '#ffb199'],
];

// Icons for placeholder previews
const PREVIEW_ICONS = [
    AccountTreeIcon,
    CloudQueueIcon,
    DnsIcon,
    StorageIcon,
    SettingsEthernetIcon
];

export const DiagramList: React.FC<DiagramListProps> = ({ companyId, onOpen }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [diagrams, setDiagrams] = useState<DiagramListItem[]>([]);
    const [loading, setLoading] = useState(true);
    const [createOpen, setCreateOpen] = useState(false);
    const [newName, setNewName] = useState('');
    const [deleteTarget, setDeleteTarget] = useState<string | null>(null);

    const { user } = useAuth();
    const canEdit = checkPermission(user, 'portfolio.diagram', 'write');

    const loadDiagrams = useCallback(async () => {
        setLoading(true);
        try {
            const data = await api.getDiagrams(companyId);
            setDiagrams(data);
        } catch {
            enqueueSnackbar('שגיאה בטעינת דיאגרמות', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [companyId, enqueueSnackbar]);

    useEffect(() => {
        loadDiagrams();
    }, [loadDiagrams]);

    const handleCreate = async () => {
        if (!newName.trim()) return;
        try {
            const diagram = await api.createDiagram({ name: newName.trim(), company_id: companyId });
            enqueueSnackbar('הדיאגרמה נוצרה', { variant: 'success' });
            setCreateOpen(false);
            setNewName('');
            onOpen(diagram as DiagramListItem);
        } catch {
            enqueueSnackbar('שגיאה ביצירת דיאגרמה', { variant: 'error' });
        }
    };

    const handleDelete = async (id: string) => {
        try {
            await api.deleteDiagram(id);
            enqueueSnackbar('הדיאגרמה נמחקה', { variant: 'success' });
            setDeleteTarget(null);
            loadDiagrams();
        } catch {
            enqueueSnackbar('שגיאה במחיקה', { variant: 'error' });
        }
    };

    const formatDate = (iso: string) => new Date(iso).toLocaleDateString('he-IL', {
        day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'
    });

    return (
        <Box sx={{ p: 4, width: '100%', mb: 4, dir: 'rtl' }}>
            {/* Header */}
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={4}>
                <Box display="flex" alignItems="center" gap={2}>
                    <Box sx={{ width: 40, height: 40, borderRadius: 2, bgcolor: 'primary.light', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'primary.contrastText' }}>
                        <AccountTreeIcon />
                    </Box>
                    <Typography variant="h5" fontWeight={700} color="text.primary">
                        דיאגרמות תשתית IT
                    </Typography>
                </Box>
            </Box>

            {loading ? (
                <Box display="flex" justifyContent="center" alignItems="center" minHeight="50vh">
                    <CircularProgress size={60} thickness={4} />
                </Box>
            ) : (
                <Box sx={{ display: 'flex', flexWrap: 'wrap', margin: -1.5 }}>
                    {/* Create New Diagram Card */}
                    <Box sx={{ width: { xs: '100%', sm: '50%', md: '33.333%', lg: '25%' }, p: 1.5 }}>
                        <Card 
                            elevation={0}
                            onClick={() => {
                                if (!canEdit) return;
                                setNewName(''); 
                                setCreateOpen(true); 
                            }}
                            sx={{
                                height: 280,
                                border: '2px dashed',
                                borderColor: 'divider',
                                display: 'flex',
                                flexDirection: 'column',
                                alignItems: 'center',
                                justifyContent: 'center',
                                cursor: canEdit ? 'pointer' : 'default',
                                bgcolor: 'transparent',
                                transition: 'all 0.2s',
                                opacity: canEdit ? 1 : 0.6,
                                filter: canEdit ? 'none' : 'grayscale(1)',
                                '&:hover': canEdit ? {
                                    bgcolor: 'action.hover',
                                    borderColor: 'primary.main',
                                    '& .plus-icon': { transform: 'scale(1.2)', color: 'primary.main' }
                                } : {}
                            }}
                        >
                            <Box className="plus-icon" sx={{ width: 64, height: 64, borderRadius: '50%', bgcolor: 'background.paper', display: 'flex', alignItems: 'center', justifyContent: 'center', mb: 2, color: 'text.secondary', transition: 'all 0.2s', boxShadow: 1 }}>
                                <AddIcon fontSize="large" />
                            </Box>
                            <Typography variant="h6" color="text.secondary" fontWeight={600}>
                                {canEdit ? 'צור דיאגרמה חדשה' : 'אין הרשאה ליצירה'}
                            </Typography>
                        </Card>
                    </Box>

                    {/* Existing Diagrams */}
                    {diagrams.map((d, index) => {
                        const gradient = PREVIEW_GRADIENTS[index % PREVIEW_GRADIENTS.length];
                        const PreviewIcon = PREVIEW_ICONS[index % PREVIEW_ICONS.length];

                        return (
                            <Box key={d.id} sx={{ width: { xs: '100%', sm: '50%', md: '33.333%', lg: '25%' }, p: 1.5 }}>
                                <Card 
                                    elevation={2} 
                                    sx={{ 
                                        height: 280, 
                                        display: 'flex', 
                                        flexDirection: 'column',
                                        transition: 'transform 0.2s, box-shadow 0.2s',
                                        borderRadius: 3,
                                        overflow: 'hidden',
                                        '&:hover': { transform: 'translateY(-6px)', boxShadow: 8 }
                                    }}
                                >
                                    <CardActionArea className="allow-read" sx={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'stretch' }} onClick={() => onOpen(d)}>
                                        {/* Fake "Preview" Background */}
                                        <Box sx={{
                                            height: 140,
                                            background: `linear-gradient(135deg, ${gradient[0]} 0%, ${gradient[1]} 100%)`,
                                            display: 'flex', alignItems: 'center', justifyContent: 'center',
                                            position: 'relative', overflow: 'hidden'
                                        }}>
                                            <PreviewIcon sx={{ fontSize: 72, color: 'white', opacity: 0.8 }} />
                                            {/* Decorative abstract elements */}
                                            <Box sx={{ position: 'absolute', top: 15, right: 15, width: 8, height: 8, borderRadius: '50%', bgcolor: 'white', opacity: 0.6 }} />
                                            <Box sx={{ position: 'absolute', bottom: 25, left: 20, width: 12, height: 12, borderRadius: '50%', bgcolor: 'white', opacity: 0.4 }} />
                                            <Box sx={{ position: 'absolute', top: 40, left: '20%', width: 50, height: 3, borderRadius: 2, bgcolor: 'white', opacity: 0.3 }} />
                                        </Box>
                                        
                                        <CardContent sx={{ flex: 1, p: 2 }}>
                                            <Typography variant="h6" fontWeight={700} noWrap gutterBottom>
                                                {d.name}
                                            </Typography>
                                            <Box display="flex" gap={1} alignItems="center">
                                                <Chip label={`עודכן: ${formatDate(d.updated_at)}`} size="small" variant="outlined" sx={{ fontSize: 11, color: 'text.secondary' }} />
                                            </Box>
                                        </CardContent>
                                    </CardActionArea>

                                    <CardActions sx={{ justifyContent: 'space-between', borderTop: '1px solid', borderColor: 'divider', px: 2, py: 1.5, bgcolor: '#fbfbfb' }}>
                                        <Button size="small" className="allow-read" startIcon={<EditIcon />} onClick={() => onOpen(d)} sx={{ fontWeight: 600 }}>
                                            פתח
                                        </Button>
                                        {canEdit && (
                                            <Tooltip title="מחק דיאגרמה">
                                                <IconButton size="small" color="error" onClick={() => setDeleteTarget(d.id)} sx={{ '&:hover': { bgcolor: 'error.lighter' } }}>
                                                    <DeleteIcon fontSize="small" />
                                                </IconButton>
                                            </Tooltip>
                                        )}
                                    </CardActions>
                                </Card>
                            </Box>
                        );
                    })}
                </Box>
            )}

            {/* Create dialog */}
            <Dialog open={createOpen} onClose={() => setCreateOpen(false)} maxWidth="xs" fullWidth dir="rtl">
                <DialogTitle sx={{ fontWeight: 700 }}>דיאגרמה חדשה</DialogTitle>
                <DialogContent>
                    <TextField
                        autoFocus
                        fullWidth
                        label="שם הדיאגרמה"
                        value={newName}
                        onChange={(e) => setNewName(e.target.value)}
                        onKeyDown={(e) => { if (e.key === 'Enter') handleCreate(); }}
                        sx={{ mt: 2 }}
                        placeholder="לדוגמה: תשתית ענן 2026"
                        inputProps={{ dir: 'rtl' }}
                    />
                </DialogContent>
                <DialogActions sx={{ px: 3, pb: 3 }}>
                    <Button onClick={() => setCreateOpen(false)}>ביטול</Button>
                    <Button variant="contained" onClick={handleCreate} disabled={!newName.trim()} sx={{ px: 4 }}>
                        צור
                    </Button>
                </DialogActions>
            </Dialog>

            {/* Confirm delete dialog */}
            <Dialog open={!!deleteTarget} onClose={() => setDeleteTarget(null)} maxWidth="xs" dir="rtl">
                <DialogTitle sx={{ fontWeight: 700, color: 'error.main' }}>למחוק את הדיאגרמה?</DialogTitle>
                <DialogContent>
                    <Typography>פעולה זו למחוק את הדיאגרמה לחלוטין. לא ניתן לבטל פעולה זו.</Typography>
                </DialogContent>
                <DialogActions sx={{ px: 3, pb: 3 }}>
                    <Button onClick={() => setDeleteTarget(null)} color="inherit">ביטול</Button>
                    <Button color="error" variant="contained" onClick={() => deleteTarget && handleDelete(deleteTarget)} sx={{ px: 3 }}>
                        מחק צמיתות
                    </Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
