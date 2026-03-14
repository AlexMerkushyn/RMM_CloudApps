import React, { useEffect, useState, useMemo } from 'react';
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
import { ReactFlowProvider } from '@xyflow/react';
import TopologyMap from '../components/Topology/TopologyMap';
import { DiagramList } from '../components/InfraDiagram/DiagramList';
import InfraDiagramEditor from '../components/InfraDiagram/InfraDiagramEditor';
import { DiagramListItem } from '../types/diagram';
import { RmmDashboard } from '../components/Rmm/RmmDashboard';

export const PortfolioPage = () => {
    const { id } = useParams<{ id: string }>();
    const navigate = useNavigate();
    const location = useLocation();
    const { user } = useAuth();
    const canCreate = user?.role === 'ADMIN';

    const [companies, setCompanies] = useState<Company[]>([]);
    const [companySearch, setCompanySearch] = useState('');
    const [createOpen, setCreateOpen] = useState(false);
    const [newCompany, setNewCompany] = useState({ name: '', slug: '' });

    // Topology key to force refresh
    const [topologyKey, setTopologyKey] = useState(0);

    // Diagram editor state
    const [activeDiagram, setActiveDiagram] = useState<DiagramListItem | null>(null);
    const [diagramListKey, setDiagramListKey] = useState(0);

    const loadCompanies = () => api.getCompanies().then(setCompanies).catch(console.error);

    const filteredCompanies = useMemo(() => {
        const query = companySearch.toLowerCase().trim();
        if (!query) return companies;

        return companies.filter(c => {
            // Search in name
            if (c.name.toLowerCase().includes(query)) return true;

            // Search in portfolio data
            const pd = c.portfolio_data;
            if (pd) {
                const searchInBlock = (block?: { label: string; value: string }[]) => {
                    if (!block) return false;
                    return block.some(item => 
                        item.label.toLowerCase().includes(query) || 
                        item.value.toLowerCase().includes(query)
                    );
                };

                if (searchInBlock(pd.general)) return true;
                if (searchInBlock(pd.services_location)) return true;
                if (searchInBlock(pd.used_services)) return true;
            }

            return false;
        });
    }, [companies, companySearch]);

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

    let currentTab = 0;
    if (location.pathname.includes('/employees')) currentTab = 1;
    else if (location.pathname.includes('/kb')) currentTab = 2;
    else if (location.pathname.includes('/rmm')) currentTab = 3;
    else if (location.pathname.includes('/topology')) currentTab = 4;
    else if (location.pathname.includes('/diagram')) currentTab = 5;

    const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
        if (!id) return;
        if (newValue === 0) navigate(`/portfolio/${id}/home`);
        else if (newValue === 1) navigate(`/portfolio/${id}/employees`);
        else if (newValue === 2) navigate(`/portfolio/${id}/kb`);
        else if (newValue === 3) navigate(`/portfolio/${id}/rmm`);
        else if (newValue === 4) navigate(`/portfolio/${id}/topology`);
        else {
            // Reset diagram view when switching to diagram tab
            setActiveDiagram(null);
            setDiagramListKey(k => k + 1);
            navigate(`/portfolio/${id}/diagram`);
        }
    };

    const handleTopologyUploadSuccess = () => {
        setTopologyKey(prev => prev + 1); // Cause Map to remount and fetch
    };

    const [sidebarOpen, setSidebarOpen] = useState(true);

    // Auto-collapse sidebar when switching to Knowledge Base or Employees
    useEffect(() => {
        if (location.pathname.includes('/kb') || location.pathname.includes('/employees') || location.pathname.includes('/home') || location.pathname.includes('/topology') || location.pathname.includes('/diagram') || location.pathname.includes('/rmm')) {
            setSidebarOpen(false);
        } else {
            setSidebarOpen(true);
        }
    }, [location.pathname]);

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
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography variant="h6" noWrap>תיק לקוח</Typography>
                            <TextField
                                fullWidth
                                size="small"
                                placeholder="חיפוש חברה..."
                                variant="standard"
                                value={companySearch}
                                onChange={(e) => setCompanySearch(e.target.value)}
                                sx={{
                                    mt: 0.5,
                                    '& .MuiInput-placeholder': { fontSize: '0.8rem' },
                                    '& .MuiInput-input': { fontSize: '0.9rem' }
                                }}
                            />
                        </Box>
                        <IconButton size="small" onClick={handleToggleSidebar} sx={{ ml: 1 }}>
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
                        {filteredCompanies.map((c) => (
                            <ListItemButton
                                key={c.id}
                                selected={c.id === id}
                                onClick={() => navigate(`/portfolio/${c.id}/home`)}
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
                                <Tab label="מאגר מידע" />
                                <Tab label="RMM" />
                                <Tab label="מפת רשת" />
                                <Tab label="דיאגרמה" onClick={() => {
                                    if (currentTab === 5) {
                                        setActiveDiagram(null);
                                        setDiagramListKey(k => k + 1);
                                        navigate(`/portfolio/${id}/diagram`);
                                    }
                                }} />
                            </Tabs>
                        </Box>
                        <Box flex={1} overflow="auto" p={0}>
                            <ErrorBoundary>
                                {currentTab === 0 && <CompanyHome company={companies.find(c => c.id === id)} onUpdate={loadCompanies} />}
                                {currentTab === 1 && <EmployeesPage company={companies.find(c => c.id === id)} onCompanyUpdate={loadCompanies} />}
                                {currentTab === 2 && <KnowledgeBasePage company={companies.find(c => c.id === id)} />}
                                {currentTab === 3 && <RmmDashboard companyId={id} />}
                                {currentTab === 4 && (
                                    <Box flex={1} height="100%">
                                        <ReactFlowProvider>
                                            <TopologyMap key={topologyKey} companyId={id} />
                                        </ReactFlowProvider>
                                    </Box>
                                )}
                                {currentTab === 5 && (
                                    <Box flex={1} height="100%" display="flex" flexDirection="column" overflow="auto">
                                        {activeDiagram ? (
                                            <ReactFlowProvider>
                                                <InfraDiagramEditor
                                                    diagramId={activeDiagram.id}
                                                    diagramName={activeDiagram.name}
                                                />
                                            </ReactFlowProvider>
                                        ) : (
                                            <DiagramList
                                                key={diagramListKey}
                                                companyId={id}
                                                onOpen={(d) => setActiveDiagram(d)}
                                            />
                                        )}
                                    </Box>
                                )}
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
