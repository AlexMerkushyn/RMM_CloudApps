import React, { useState, useEffect, useMemo } from 'react';
import {
    Box,
    Button,
    TextField,
    Typography,
    IconButton,
    Card,
    CardContent,
    Chip,
    Dialog,
    DialogTitle,
    DialogContent,
    DialogActions,
    CircularProgress,
    ToggleButtonGroup,
    ToggleButton,
    Tooltip,
    Table,
    TableBody,
    TableCell,
    TableContainer,
    TableHead,
    TableRow,
    Paper,
    Menu,
    MenuItem,
    Fab,
} from '@mui/material';
import {
    Add as AddIcon,
    Delete as DeleteIcon,
    Refresh as RefreshIcon,
    Settings as SettingsIcon,
    Email as EmailIcon,
    ViewModule as GridViewIcon,
    ViewList as ListViewIcon,
    People as PeopleIcon,
    Search as SearchIcon,
    Sort as SortIcon,
    FileUpload as FileUploadIcon,
    Edit as EditIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, Domain, DomainSettings, DomainRecipient } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { format, formatDistanceToNow, differenceInDays } from 'date-fns';
import { he } from 'date-fns/locale';
import { PermissionGuard, checkPermission } from '../components/PermissionGuard';

type ViewMode = 'grid' | 'list';
type SortField = 'url' | 'ssl_expiry' | 'domain_expiry' | 'status';

export default function DomainsPage() {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [domains, setDomains] = useState<Domain[]>([]);
    const [loading, setLoading] = useState(true);
    const [viewMode, setViewMode] = useState<ViewMode>('grid');
    const [searchQuery, setSearchQuery] = useState('');
    const [sortField, setSortField] = useState<SortField>('url');
    const [sortAsc, setSortAsc] = useState(true);

    // Dialogs
    const [addDialogOpen, setAddDialogOpen] = useState(false);
    const [settingsDialogOpen, setSettingsDialogOpen] = useState(false);
    const [recipientsDialogOpen, setRecipientsDialogOpen] = useState(false);
    const [editDomain, setEditDomain] = useState<Domain | null>(null);
    const [editUrl, setEditUrl] = useState('');
    const [newDomains, setNewDomains] = useState('');

    // Settings state
    const [settings, setSettings] = useState<DomainSettings | null>(null);
    const [settingsForm, setSettingsForm] = useState<Partial<DomainSettings>>({});

    // Recipients state
    const [recipients, setRecipients] = useState<DomainRecipient[]>([]);
    const [newRecipient, setNewRecipient] = useState('');

    useEffect(() => {
        loadDomains();
    }, []);

    const loadDomains = async () => {
        try {
            setLoading(true);
            const data = await api.getDomains();
            setDomains(data);
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בטעינת דומיינים', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    };

    const handleAddDomains = async () => {
        const urls = newDomains.split('\n').map(u => u.trim()).filter(Boolean);
        if (urls.length === 0) {
            enqueueSnackbar('אנא הזן לפחות דומיין אחד', { variant: 'warning' });
            return;
        }

        try {
            await api.createDomains(urls);
            enqueueSnackbar(`${urls.length} דומיינים נוספו בהצלחה`, { variant: 'success' });
            setAddDialogOpen(false);
            setNewDomains('');
            loadDomains();
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בהוספת דומיינים', { variant: 'error' });
        }
    };

    const handleDeleteDomain = async (domainId: string) => {
        if (!window.confirm('האם אתה בטוח שברצונך למחוק דומיין זה?')) return;

        try {
            await api.deleteDomain(domainId);
            enqueueSnackbar('דומיין נמחק בהצלחה', { variant: 'success' });
            loadDomains();
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה במחיקת דומיין', { variant: 'error' });
        }
    };

    const handleCheckDomain = async (domainId: string) => {
        try {
            await api.checkDomain(domainId);
            enqueueSnackbar('בדיקה הושלמה', { variant: 'success' });
            loadDomains();
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בבדיקת דומיין', { variant: 'error' });
        }
    };

    const handleNotifyDomain = async (domainId: string) => {
        try {
            await api.notifyDomain(domainId);
            enqueueSnackbar('התראה נשלחה בהצלחה', { variant: 'success' });
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בשליחת התראה', { variant: 'error' });
        }
    };

    const handleEditClick = (domain: Domain) => {
        setEditDomain(domain);
        setEditUrl(domain.url);
    };

    const handleUpdateDomain = async () => {
        if (!editDomain) return;
        if (!editUrl.trim()) {
            enqueueSnackbar('אנא הזן URL', { variant: 'warning' });
            return;
        }

        try {
            await api.updateDomain(editDomain.id, { url: editUrl });
            enqueueSnackbar('דומיין עודכן בהצלחה', { variant: 'success' });
            setEditDomain(null);
            loadDomains();
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בעדכון דומיין', { variant: 'error' });
        }
    };

    const handleImportExcel = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;

        try {
            setLoading(true);
            const response = await api.importDomainsFromExcel(file);
            enqueueSnackbar(response.message, { variant: 'success' });
            loadDomains();
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בייבוא דומיינים', { variant: 'error' });
        } finally {
            setLoading(false);
            // Reset input
            e.target.value = '';
        }
    };

    const handleOpenSettings = async () => {
        try {
            const data = await api.getDomainSettings();
            setSettings(data);
            setSettingsForm(data);
            setSettingsDialogOpen(true);
        } catch (error: any) {
            enqueueSnackbar('שגיאה בטעינת הגדרות', { variant: 'error' });
        }
    };

    const handleSaveSettings = async () => {
        try {
            await api.updateDomainSettings(settingsForm);
            enqueueSnackbar('הגדרות נשמרו בהצלחה', { variant: 'success' });
            setSettingsDialogOpen(false);
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בשמירת הגדרות', { variant: 'error' });
        }
    };

    const handleTestSmtp = async () => {
        try {
            await api.testDomainSmtp();
            enqueueSnackbar('מייל בדיקה נשלח בהצלחה', { variant: 'success' });
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בשליחת מייל בדיקה', { variant: 'error' });
        }
    };

    const handleOpenRecipients = async () => {
        try {
            const data = await api.getDomainRecipients();
            setRecipients(data);
            setRecipientsDialogOpen(true);
        } catch (error: any) {
            enqueueSnackbar('שגיאה בטעינת נמענים', { variant: 'error' });
        }
    };

    const handleAddRecipient = async () => {
        if (!newRecipient.trim()) return;

        try {
            await api.createDomainRecipient(newRecipient);
            enqueueSnackbar('נמען נוסף בהצלחה', { variant: 'success' });
            setNewRecipient('');
            const data = await api.getDomainRecipients();
            setRecipients(data);
        } catch (error: any) {
            enqueueSnackbar(error.response?.data?.detail || 'שגיאה בהוספת נמען', { variant: 'error' });
        }
    };

    const handleDeleteRecipient = async (id: string) => {
        try {
            await api.deleteDomainRecipient(id);
            enqueueSnackbar('נמען נמחק', { variant: 'success' });
            const data = await api.getDomainRecipients();
            setRecipients(data);
        } catch (error: any) {
            enqueueSnackbar('שגיאה במחיקת נמען', { variant: 'error' });
        }
    };

    const getExpiryColor = (expiryDate: string | null) => {
        if (!expiryDate) return 'default';
        const days = differenceInDays(new Date(expiryDate), new Date());
        if (days < 7) return 'error';
        if (days < 30) return 'warning';
        return 'success';
    };

    const getStatusColor = (status: string) => {
        switch (status) {
            case 'success': return 'success';
            case 'error': return 'error';
            case 'pending': return 'default';
            default: return 'default';
        }
    };

    const filteredAndSortedDomains = useMemo(() => {
        let filtered = domains.filter(d =>
            d.url.toLowerCase().includes(searchQuery.toLowerCase()) ||
            (d.registrar_name && d.registrar_name.toLowerCase().includes(searchQuery.toLowerCase()))
        );

        filtered.sort((a, b) => {
            let aVal: any, bVal: any;
            switch (sortField) {
                case 'url':
                    aVal = a.url;
                    bVal = b.url;
                    break;
                case 'ssl_expiry':
                    aVal = a.ssl_expiry_date || '';
                    bVal = b.ssl_expiry_date || '';
                    break;
                case 'domain_expiry':
                    aVal = a.domain_expiry_date || '';
                    bVal = b.domain_expiry_date || '';
                    break;
                case 'status':
                    aVal = a.last_check_status;
                    bVal = b.last_check_status;
                    break;
            }
            if (aVal < bVal) return sortAsc ? -1 : 1;
            if (aVal > bVal) return sortAsc ? 1 : -1;
            return 0;
        });

        return filtered;
    }, [domains, searchQuery, sortField, sortAsc]);

    if (loading) {
        return (
            <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px">
                <CircularProgress />
            </Box>
        );
    }

    return (
        <Box sx={{ p: 3, maxWidth: 1400, mx: 'auto' }}>
            {/* Header */}
            <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
                <Typography variant="h4" sx={{ fontWeight: 600 }}>
                    מעקב דומיינים
                </Typography>
                <Box sx={{ display: 'flex', gap: 1 }}>
                    <PermissionGuard module="domain_tracking">
                        <Button
                            variant="outlined"
                            startIcon={<PeopleIcon />}
                            onClick={handleOpenRecipients}
                        >
                            נמענים
                        </Button>
                        <Button
                            variant="outlined"
                            startIcon={<SettingsIcon />}
                            onClick={handleOpenSettings}
                        >
                            הגדרות
                        </Button>
                        <Button
                            variant="outlined"
                            startIcon={<FileUploadIcon />}
                            component="label"
                        >
                            ייבוא מאקסל
                            <input
                                type="file"
                                hidden
                                accept=".xlsx, .xls"
                                onChange={handleImportExcel}
                            />
                        </Button>
                        <Button
                            variant="contained"
                            startIcon={<AddIcon />}
                            onClick={() => setAddDialogOpen(true)}
                        >
                            הוסף דומיינים
                        </Button>
                    </PermissionGuard>
                </Box>
            </Box>

            {/* Toolbar */}
            <Box sx={{ mb: 3, display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField
                    size="small"
                    placeholder="חיפוש דומיין או רגיסטרר..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    sx={{ flexGrow: 1, minWidth: 200 }}
                    InputProps={{
                        startAdornment: <SearchIcon sx={{ mr: 1, color: 'text.secondary' }} />
                    }}
                />
                <ToggleButtonGroup
                    value={viewMode}
                    exclusive
                    onChange={(_, val) => val && setViewMode(val)}
                    size="small"
                >
                    <ToggleButton value="grid">
                        <GridViewIcon />
                    </ToggleButton>
                    <ToggleButton value="list">
                        <ListViewIcon />
                    </ToggleButton>
                </ToggleButtonGroup>
                <Button
                    size="small"
                    startIcon={<SortIcon />}
                    onClick={() => setSortAsc(!sortAsc)}
                >
                    {sortAsc ? 'עולה' : 'יורד'}
                </Button>
                <IconButton onClick={loadDomains} size="small">
                    <RefreshIcon />
                </IconButton>
            </Box>

            {/* Content */}
            {viewMode === 'grid' ? (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(350px, 1fr))', gap: 2 }}>
                    {filteredAndSortedDomains.map(domain => (
                        <Card key={domain.id} sx={{ position: 'relative' }}>
                            <CardContent>
                                <Typography variant="h6" noWrap sx={{ mb: 2 }}>
                                    {domain.url}
                                </Typography>
                                <Box sx={{ mb: 2 }}>
                                    <Typography variant="body2" color="text.secondary">
                                        SSL: {domain.ssl_expiry_date ? format(new Date(domain.ssl_expiry_date), 'dd/MM/yyyy') : 'N/A'}
                                    </Typography>
                                    <Chip
                                        size="small"
                                        label={domain.ssl_expiry_date ? `${differenceInDays(new Date(domain.ssl_expiry_date), new Date())} ימים` : 'N/A'}
                                        color={getExpiryColor(domain.ssl_expiry_date)}
                                        sx={{ mt: 0.5 }}
                                    />
                                </Box>
                                <Box sx={{ mb: 2 }}>
                                    <Typography variant="body2" color="text.secondary">
                                        דומיין: {domain.domain_expiry_date ? format(new Date(domain.domain_expiry_date), 'dd/MM/yyyy') : 'N/A'}
                                    </Typography>
                                    <Chip
                                        size="small"
                                        label={domain.domain_expiry_date ? `${differenceInDays(new Date(domain.domain_expiry_date), new Date())} ימים` : 'N/A'}
                                        color={getExpiryColor(domain.domain_expiry_date)}
                                        sx={{ mt: 0.5 }}
                                    />
                                </Box>
                                {domain.registrar_name && (
                                    <Typography variant="caption" color="text.secondary">
                                        רגיסטרר: {domain.registrar_name}
                                    </Typography>
                                )}
                                <Box sx={{ display: 'flex', gap: 1, mt: 2 }}>
                                    <Tooltip title="בדוק עכשיו">
                                        <IconButton size="small" onClick={() => handleCheckDomain(domain.id)}>
                                            <RefreshIcon />
                                        </IconButton>
                                    </Tooltip>
                                    <Tooltip title="שלח התראה">
                                        <IconButton size="small" onClick={() => handleNotifyDomain(domain.id)}>
                                            <EmailIcon />
                                        </IconButton>
                                    </Tooltip>
                                    {checkPermission(user, 'domain_tracking', 'write') && (
                                        <Tooltip title="ערוך">
                                            <IconButton size="small" onClick={() => handleEditClick(domain)}>
                                                <EditIcon />
                                            </IconButton>
                                        </Tooltip>
                                    )}
                                    {checkPermission(user, 'domain_tracking', 'write') && (
                                        <Tooltip title="מחק">
                                            <IconButton size="small" onClick={() => handleDeleteDomain(domain.id)} color="error">
                                                <DeleteIcon />
                                            </IconButton>
                                        </Tooltip>
                                    )}
                                </Box>
                            </CardContent>
                        </Card>
                    ))}
                </Box>
            ) : (
                <TableContainer component={Paper}>
                    <Table>
                        <TableHead>
                            <TableRow>
                                <TableCell>URL</TableCell>
                                <TableCell>SSL תוקף</TableCell>
                                <TableCell>תוקף דומיין</TableCell>
                                <TableCell>רגיסטרר</TableCell>
                                <TableCell>סטטוס</TableCell>
                                <TableCell>פעולות</TableCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {filteredAndSortedDomains.map(domain => (
                                <TableRow key={domain.id}>
                                    <TableCell>{domain.url}</TableCell>
                                    <TableCell>
                                        <Chip
                                            size="small"
                                            label={domain.ssl_expiry_date ? format(new Date(domain.ssl_expiry_date), 'dd/MM/yyyy') : 'N/A'}
                                            color={getExpiryColor(domain.ssl_expiry_date)}
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <Chip
                                            size="small"
                                            label={domain.domain_expiry_date ? format(new Date(domain.domain_expiry_date), 'dd/MM/yyyy') : 'N/A'}
                                            color={getExpiryColor(domain.domain_expiry_date)}
                                        />
                                    </TableCell>
                                    <TableCell>{domain.registrar_name || '-'}</TableCell>
                                    <TableCell>
                                        <Chip size="small" label={domain.last_check_status} color={getStatusColor(domain.last_check_status)} />
                                    </TableCell>
                                    <TableCell>
                                        <IconButton size="small" onClick={() => handleCheckDomain(domain.id)}>
                                            <RefreshIcon />
                                        </IconButton>
                                        <IconButton size="small" onClick={() => handleNotifyDomain(domain.id)}>
                                            <EmailIcon />
                                        </IconButton>
                                        {checkPermission(user, 'domain_tracking', 'write') && (
                                            <IconButton size="small" onClick={() => handleEditClick(domain)}>
                                                <EditIcon />
                                            </IconButton>
                                        )}
                                        {checkPermission(user, 'domain_tracking', 'write') && (
                                            <IconButton size="small" onClick={() => handleDeleteDomain(domain.id)} color="error">
                                                <DeleteIcon />
                                            </IconButton>
                                        )}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            )}

            {/* Add Domains Dialog */}
            <Dialog open={addDialogOpen} onClose={() => setAddDialogOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>הוסף דומיינים</DialogTitle>
                <DialogContent>
                    <TextField
                        multiline
                        rows={10}
                        fullWidth
                        placeholder="הזן דומיינים (אחד בכל שורה)&#10;example.com&#10;another-domain.com"
                        value={newDomains}
                        onChange={(e) => setNewDomains(e.target.value)}
                        sx={{ mt: 2 }}
                    />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setAddDialogOpen(false)}>ביטול</Button>
                    <Button onClick={handleAddDomains} variant="contained">הוסף</Button>
                </DialogActions>
            </Dialog>

            {/* Settings Dialog */}
            <Dialog open={settingsDialogOpen} onClose={() => setSettingsDialogOpen(false)} maxWidth="md" fullWidth>
                <DialogTitle>הגדרות SMTP ודוא"ל</DialogTitle>
                <DialogContent>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 2 }}>
                        <TextField
                            label="SMTP Host"
                            disabled={!checkPermission(user, 'domain_tracking', 'write')}
                            value={settingsForm.smtp_host || ''}
                            onChange={(e) => setSettingsForm({ ...settingsForm, smtp_host: e.target.value })}
                        />
                        <TextField
                            label="SMTP Port"
                            type="number"
                            disabled={!checkPermission(user, 'domain_tracking', 'write')}
                            value={settingsForm.smtp_port || ''}
                            onChange={(e) => setSettingsForm({ ...settingsForm, smtp_port: parseInt(e.target.value) })}
                        />
                        <TextField
                            label="SMTP Username"
                            disabled={!checkPermission(user, 'domain_tracking', 'write')}
                            value={settingsForm.smtp_username || ''}
                            onChange={(e) => setSettingsForm({ ...settingsForm, smtp_username: e.target.value })}
                        />
                        <TextField
                            label="SMTP Password"
                            type="password"
                            disabled={!checkPermission(user, 'domain_tracking', 'write')}
                            value={settingsForm.smtp_password || ''}
                            onChange={(e) => setSettingsForm({ ...settingsForm, smtp_password: e.target.value })}
                        />
                        <TextField
                            label="Sender Email"
                            disabled={!checkPermission(user, 'domain_tracking', 'write')}
                            value={settingsForm.sender_email || ''}
                            onChange={(e) => setSettingsForm({ ...settingsForm, sender_email: e.target.value })}
                        />
                        {checkPermission(user, 'domain_tracking', 'write') && (
                            <Button onClick={handleTestSmtp} variant="outlined">
                                שלח מייל בדיקה
                            </Button>
                        )}
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setSettingsDialogOpen(false)}>ביטול</Button>
                    {checkPermission(user, 'domain_tracking', 'write') && (
                        <Button onClick={handleSaveSettings} variant="contained">שמור</Button>
                    )}
                </DialogActions>
            </Dialog>

            {/* Recipients Dialog */}
            <Dialog open={recipientsDialogOpen} onClose={() => setRecipientsDialogOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>ניהול נמענים</DialogTitle>
                <DialogContent>
                    {checkPermission(user, 'domain_tracking', 'write') && (
                        <Box sx={{ display: 'flex', gap: 1, mt: 2, mb: 2 }}>
                            <TextField
                                size="small"
                                fullWidth
                                placeholder="הזן כתובת מייל"
                                value={newRecipient}
                                onChange={(e) => setNewRecipient(e.target.value)}
                            />
                            <Button onClick={handleAddRecipient} variant="contained">הוסף</Button>
                        </Box>
                    )}
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                        {recipients.map(r => (
                            <Box key={r.id} sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', p: 1, border: '1px solid #ddd', borderRadius: 1 }}>
                                <Typography>{r.email}</Typography>
                                {checkPermission(user, 'domain_tracking', 'write') && (
                                    <IconButton size="small" onClick={() => handleDeleteRecipient(r.id)} color="error">
                                        <DeleteIcon />
                                    </IconButton>
                                )}
                            </Box>
                        ))}
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setRecipientsDialogOpen(false)}>סגור</Button>
                </DialogActions>
            </Dialog>

            {/* Edit Domain Dialog */}
            <Dialog open={!!editDomain} onClose={() => setEditDomain(null)} maxWidth="sm" fullWidth>
                <DialogTitle>ערוך דומיין</DialogTitle>
                <DialogContent>
                    <TextField
                        label="URL"
                        fullWidth
                        value={editUrl}
                        onChange={(e) => setEditUrl(e.target.value)}
                        sx={{ mt: 2 }}
                    />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEditDomain(null)}>ביטול</Button>
                    <Button onClick={handleUpdateDomain} variant="contained">עדכן</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
}
