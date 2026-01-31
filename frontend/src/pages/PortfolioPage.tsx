import React, { useEffect, useState } from 'react';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { Box, List, ListItemButton, ListItemText, Typography, Paper, Divider, Tabs, Tab, Button, Dialog, DialogTitle, DialogContent, TextField, DialogActions, IconButton } from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import { api, Company } from '../api/client';
import { EmployeesPage } from './EmployeesPage';
import { KnowledgeBasePage } from './KnowledgeBasePage';
import { CompanyHome } from './CompanyHome';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { useAuth } from '../contexts/AuthContext';

export const PortfolioPage = () => {
    const { id } = useParams<{ id: string }>();
    const navigate = useNavigate();
    const location = useLocation();
    const { user } = useAuth();
    const canCreate = user?.role === 'admin';

    const [companies, setCompanies] = useState<Company[]>([]);
    const [createOpen, setCreateOpen] = useState(false);
    const [newCompany, setNewCompany] = useState({ name: '', slug: '' });

    const loadCompanies = () => api.getCompanies().then(setCompanies).catch(console.error);

    useEffect(() => {
        loadCompanies();
    }, []);

    const handleCreate = async () => {
        try {
            await api.createCompany({ ...newCompany, is_active: true });
            setCreateOpen(false);
            setNewCompany({ name: '', slug: '' });
            loadCompanies();
        } catch (e) {
            console.error(e);
        }
    };

    const currentTab = location.pathname.includes('/kb') ? 2 : location.pathname.includes('/employees') ? 1 : 0;

    const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
        if (!id) return;
        if (newValue === 0) navigate(`/portfolio/${id}/home`);
        else if (newValue === 1) navigate(`/portfolio/${id}/employees`);
        else navigate(`/portfolio/${id}/kb`);
    };


    const [sidebarOpen, setSidebarOpen] = useState(true);

    // Auto-collapse sidebar when switching to Knowledge Base or Employees
    useEffect(() => {
        if (location.pathname.includes('/kb') || location.pathname.includes('/employees') || location.pathname.includes('/home')) {
            setSidebarOpen(false);
        } else {
            setSidebarOpen(true);
        }
    }, [location.pathname]);

    // ...

    // Update link in list
    // onClick={() => navigate(`/portfolio/${c.id}/employees`)} -> onClick={() => navigate(`/portfolio/${c.id}/home`)}


    const handleToggleSidebar = () => setSidebarOpen(!sidebarOpen);

    return (
        <Box display="flex" height="calc(100vh - 64px)">
            {/* Sidebar (Company List) */}
            <Paper elevation={2} sx={{
                width: sidebarOpen ? 250 : 60,
                transition: 'width 0.3s',
                flexShrink: 0,
                overflow: 'hidden',
                display: 'flex',
                flexDirection: 'column',
                borderRadius: 0
            }}>

                {/* Collapsed State Icon */}
                {!sidebarOpen && (
                    <Box display="flex" justifyContent="center" p={1}>
                        <IconButton onClick={handleToggleSidebar}>
                            <MenuIcon />
                        </IconButton>
                    </Box>
                )}

                {/* Expanded Content */}
                <Box sx={{ opacity: sidebarOpen ? 1 : 0, transition: 'opacity 0.2s', visibility: sidebarOpen ? 'visible' : 'hidden', height: sidebarOpen ? 'auto' : 0 }}>
                    <Box p={2} display="flex" justifyContent="space-between" alignItems="center">
                        <Box>
                            <Typography variant="h6">תיק לקוח</Typography>
                            <Typography variant="caption" color="textSecondary">בחר חברה לצפייה</Typography>
                        </Box>
                        <IconButton size="small" onClick={handleToggleSidebar}>
                            <ChevronRightIcon />
                        </IconButton>
                    </Box>
                    <Divider />
                    <Box p={1}>
                        {canCreate && (
                            <Button
                                fullWidth
                                variant="contained"
                                size="small"
                                onClick={() => setCreateOpen(true)}
                            >
                                + הוסף חברה
                            </Button>
                        )}
                    </Box>
                    <Divider />
                </Box>

                {sidebarOpen && (
                    <List sx={{ overflow: 'auto', flex: 1 }}>
                        {companies.map((c) => (
                            <ListItemButton
                                key={c.id}
                                selected={c.id === id}
                                onClick={() => navigate(`/portfolio/${c.id}/home`)}
                            // Actually user might want to switch company while in KB. 
                            // Let's keep logic simple: clicking a company navigates to employees usually, 
                            // but if we are in KB we might want to stay in KB? 
                            // The original code was `onClick={() => navigate(/portfolio/${c.id}/employees)}`
                            // Let's respect current tab if possible? 
                            // For now keep original behavior or update? 
                            // Original was explicitly /employees. Let's keep it but ideally we should preserve view.
                            // Actually if sidebar is expanded, user selects company, maybe they expect to see employees.
                            // Let's keep /employees for now as seen in original code.
                            >
                                <ListItemText primary={c.name} />
                            </ListItemButton>
                        ))}
                    </List>
                )}
            </Paper>

            {/* Main Content */}
            <Box flex={1} display="flex" flexDirection="column" overflow="hidden">
                {id ? (
                    <>
                        <Box sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
                            <Tabs value={currentTab} onChange={handleTabChange} aria-label="portfolio tabs">
                                <Tab label="בית" />
                                <Tab label="עובדים" />
                                <Tab label="בסיס ידע" />
                            </Tabs>
                        </Box>
                        <Box flex={1} overflow="auto" p={0}>
                            <ErrorBoundary>
                                {currentTab === 0 && <CompanyHome company={companies.find(c => c.id === id)} onUpdate={loadCompanies} />}
                                {currentTab === 1 && <EmployeesPage company={companies.find(c => c.id === id)} onCompanyUpdate={loadCompanies} />}
                                {currentTab === 2 && <KnowledgeBasePage company={companies.find(c => c.id === id)} />}
                            </ErrorBoundary>
                        </Box>

                    </>
                ) : (
                    <Box display="flex" alignItems="center" justifyContent="center" height="100%">
                        <Typography variant="h5" color="textSecondary">אנא בחר חברה מהרשימה</Typography>
                    </Box>
                )}
            </Box>

            <Dialog open={createOpen} onClose={() => setCreateOpen(false)}>
                <DialogTitle>חברה חדשה</DialogTitle>
                <DialogContent>
                    <TextField autoFocus margin="dense" label="שם חברה" fullWidth value={newCompany.name} onChange={e => setNewCompany({ ...newCompany, name: e.target.value })} />
                    <TextField margin="dense" label="מזהה (Slug)" fullWidth value={newCompany.slug} onChange={e => setNewCompany({ ...newCompany, slug: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setCreateOpen(false)}>ביטול</Button>
                    <Button onClick={handleCreate}>צור</Button>
                </DialogActions>
            </Dialog>
        </Box >
    );
};
