import { WorkProcedures } from '../components/WorkProcedures/WorkProcedures';
import React, { useEffect, useState, useMemo } from 'react';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { PortfolioAcronis } from '../components/Acronis/AcrMonitor';
import { FwCompanyView } from '../components/Firewall/FwCompanyView';
import { ScCompanyView } from '../components/ScreenConnect/ScCompanyView';
import { CdCompanyView } from '../components/Cdata/CdCompanyView';
import { SvcCompanyAgreementTab, SvcCompanyTab } from '../components/ServiceCalls/SvcCompany';
import { CompanyDomains } from '../components/Domains/CompanyDomains';
import { M365CompanyView } from '../components/M365/M365CompanyView';
import { AdCompanyView } from '../components/AD/AdCompanyView';
import { Box, List, ListItemButton, ListItemText, Typography, Paper, Divider, Tabs, Tab, Button, Dialog, DialogTitle, DialogContent, TextField, DialogActions, IconButton, Collapse, MenuItem, Select, FormControl, InputLabel, Menu, ListItemIcon, Alert } from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import AddBusinessIcon from '@mui/icons-material/AddBusiness';
import UploadFileIcon from '@mui/icons-material/UploadFile';
import PushPinIcon from '@mui/icons-material/PushPin';
import PushPinOutlinedIcon from '@mui/icons-material/PushPinOutlined';
import BusinessIcon from '@mui/icons-material/Business';
import Tooltip from '@mui/material/Tooltip';
import { useSnackbar } from 'notistack';
import { CompanyImportDialog } from '../components/Admin/CompanyImportDialog';
import { apiErrorText } from '../utils/passwords';
import { api, Company } from '../api/client';
import { EmployeesPage } from './EmployeesPage';
import { KnowledgeBasePage } from './KnowledgeBasePage';
import { CompanyHome } from './CompanyHome';
import { portfolioText } from '../components/PortfolioHome/homeUtil';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { ReactFlowProvider } from '@xyflow/react';
import TopologyMap from '../components/Topology/TopologyMap';
import { DiagramList } from '../components/InfraDiagram/DiagramList';
import { DiagramWorkspace } from '../components/InfraDiagram/DiagramWorkspace';
import { DiagramListItem } from '../types/diagram';
import { AssignmentTurnedIn as ProceduresTabIcon } from '@mui/icons-material';
import { PermissionGuard, checkPermission, checkAnyPermission } from '../components/PermissionGuard';

export const PortfolioPage = () => {
    const { id } = useParams<{ id: string }>();
    const navigate = useNavigate();
    const location = useLocation();
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const canCreate = checkPermission(user, 'companies', 'write');

    const [companies, setCompanies] = useState<Company[]>([]);
    const [companySearch, setCompanySearch] = useState('');
    const [createOpen, setCreateOpen] = useState(false);
    const [addMenu, setAddMenu] = useState<HTMLElement | null>(null);   // «הוסף חברה»: one company / Excel import
    const [importOpen, setImportOpen] = useState(false);
    const [createError, setCreateError] = useState('');
    const { enqueueSnackbar } = useSnackbar();
    const [newCompany, setNewCompany] = useState<Partial<Company>>({ name: '', slug: '', parent_id: null });
    const [expanded, setExpanded] = useState<Record<string, boolean>>({});

    // Topology key to force refresh
    const [topologyKey, setTopologyKey] = useState(0);

    // Diagram editor state
    const [activeDiagram, setActiveDiagram] = useState<DiagramListItem | null>(null);
    const [diagramListKey, setDiagramListKey] = useState(0);

    const loadCompanies = () => api.getCompanies().then(setCompanies).catch(console.error);

    const filteredCompanies = useMemo(() => {
        const query = companySearch.toLowerCase().trim();
        // inactive companies («ניהול» → «חברות») stay reachable by link but leave the list
        const listed = companies.filter(c => c.is_active !== false || c.id === id);
        if (!query) return listed;

        return listed.filter(c => {
            // Search in name
            if (c.name.toLowerCase().includes(query)) return true;

            // and in the «דף הבית» data (fields, contacts, texts, tags)
            return portfolioText(c.portfolio_data).includes(query);
        });
    }, [companies, companySearch, id]);

    useEffect(() => {
        loadCompanies();
    }, []);

    const handleCreate = async () => {
        setCreateError('');
        try {
            const c = await api.createCompany({ ...newCompany, slug: newCompany.slug?.trim() || undefined, is_active: true });
            setCreateOpen(false);
            setNewCompany({ name: '', slug: '', parent_id: null });
            await loadCompanies();
            enqueueSnackbar(`החברה «${c.name}» נוספה`, { variant: 'success' });
            navigate(`/portfolio/${c.id}/home`);      // straight to its «דף הבית» to fill the details
        } catch (e) {
            setCreateError(apiErrorText(e, 'יצירת החברה נכשלה'));
        }
    };

    // Define all possible tabs and their routes
    const hasPortfolioRead = checkPermission(user, 'portfolio', 'read');

    const allTabs = [
        { label: 'בית', path: 'home', enabled: checkAnyPermission(user, ['portfolio.home', 'portfolio.notes'], 'read') },
        { label: 'נהלי עבודה', path: 'procedures', enabled: hasPortfolioRead && checkPermission(user, 'portfolio.work_procedures', 'read') },   // owner 2026-10-21
        { label: 'עובדים', path: 'employees', enabled: isModuleEnabled('employees') && hasPortfolioRead && checkPermission(user, 'portfolio.employees', 'read') },
        { label: 'מאגר מידע', path: 'kb', enabled: isModuleEnabled('kb') && hasPortfolioRead && checkPermission(user, 'portfolio.kb', 'read') },
        { label: 'מפת רשת', path: 'topology', enabled: isModuleEnabled('network_map') && hasPortfolioRead && checkPermission(user, 'portfolio.network_map', 'read') },
        { label: 'דיאגרמה', path: 'diagram', enabled: isModuleEnabled('diagram') && hasPortfolioRead && checkPermission(user, 'portfolio.diagram', 'read') },
        { label: 'Acronis', path: 'acronis', enabled: isModuleEnabled('acronis') && checkPermission(user, 'portfolio.acronis', 'read') },
        { label: 'Microsoft 365', path: 'm365', enabled: isModuleEnabled('m365') && checkPermission(user, 'portfolio.m365', 'read') },
        { label: 'דומיינים', path: 'domains', enabled: isModuleEnabled('domain_tracking') && checkAnyPermission(user, ['portfolio.domains', 'domains'], 'read') },
        { label: 'פיירוול', path: 'firewall', enabled: isModuleEnabled('firewall') && checkAnyPermission(user, ['portfolio.firewall', 'firewall.view'], 'read') },
        { label: 'Active Directory', path: 'ad', enabled: isModuleEnabled('ad') && checkPermission(user, 'portfolio.ad', 'read') },
        { label: 'מחשבים', path: 'computers', enabled: isModuleEnabled('screenconnect') && checkAnyPermission(user, ['portfolio.screenconnect', 'screenconnect.view'], 'read') },
        { label: 'רישיונות', path: 'licenses', enabled: isModuleEnabled('cdata') && checkAnyPermission(user, ['portfolio.licenses', 'cdata.view'], 'read') },   // C-Data (2026-10-22)
        { label: 'קריאות שירות', path: 'service-calls', enabled: isModuleEnabled('service_calls') && checkAnyPermission(user, ['portfolio.service_calls', 'service_calls.work'], 'read') },   // stage 3b
        { label: 'הסכם שירות', path: 'agreement', enabled: isModuleEnabled('service_calls') && checkAnyPermission(user, ['portfolio.service_calls', 'service_calls.agreements'], 'read') },
    ];

    const visibleTabs = allTabs.filter(t => t.enabled);
    // Opening a company lands on the first tab the user may see
    const defaultTabPath = visibleTabs[0]?.path || 'home';
    
    // Find current active tab index based on path
    const currentPath = location.pathname.split('/').pop() || 'home';
    // Links to a diagram (from articles) open it directly: /portfolio/<company>/diagram?open=<id>
    const openDiagramId = currentPath === 'diagram' ? new URLSearchParams(location.search).get('open') : null;
    const shownDiagramId = activeDiagram?.id || openDiagramId;
    const currentTabIndex = visibleTabs.findIndex(t => t.path === currentPath);
    // If path not found or module disabled, fallback to home (index 0)
    const effectiveTabIndex = currentTabIndex === -1 ? 0 : currentTabIndex;

    // /portfolio/<id> without a tab (a link from a ticket / a call) → the company's first tab
    const bareCompany = !!id && /^\/portfolio\/[^/]+\/?$/.test(location.pathname);
    useEffect(() => {
        if (bareCompany) navigate(`/portfolio/${id}/${defaultTabPath}${location.search}`, { replace: true });
    }, [bareCompany, id, defaultTabPath, location.search, navigate]);

    const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
        if (!id) return;
        const targetTab = visibleTabs[newValue];
        if (!targetTab) return;

        if (targetTab.path === 'diagram') {
            setActiveDiagram(null);
            setDiagramListKey(k => k + 1);
        }
        navigate(`/portfolio/${id}/${targetTab.path}`);
    };

    const handleTopologyUploadSuccess = () => {
        setTopologyKey(prev => prev + 1); // Cause Map to remount and fetch
    };

    // The company list stays collapsed on every tab of a company (/portfolio/<id>/<tab> — home, KB, Acronis, Microsoft 365,
    // AD… and any future one); it is open by itself only on /portfolio without a company (owner's request 2026-10-09:
    // the Acronis / M365 / AD tabs used to open it because they were missing from a fixed list). Opening / closing it by
    // hand holds until the page changes.
    // A pin keeps it open on every tab and company (owner 2026-10-19) — remembered in this browser.
    const [manual, setManual] = useState<{ path: string; open: boolean } | null>(null);
    const [pinned, setPinned] = useState<boolean>(() => { try { return localStorage.getItem('portfolio.sidebar.pinned') === '1'; } catch { return false; } });
    const togglePin = () => setPinned(p => { try { localStorage.setItem('portfolio.sidebar.pinned', p ? '0' : '1'); } catch { /* private mode */ } return !p; });
    const sidebarOpen = pinned || (manual?.path === location.pathname ? manual.open : !/^\/portfolio\/[^/]+\/[^/]+/.test(location.pathname));
    const handleToggleSidebar = () => { if (pinned) togglePin(); setManual({ path: location.pathname, open: !sidebarOpen }); };
    const current = companies.find(c => c.id === id);
    const parentName = current?.parent_id ? companies.find(c => c.id === current.parent_id)?.name : undefined;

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
                        <IconButton onClick={handleToggleSidebar} aria-label="רשימת החברות">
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
                        <Tooltip title={pinned ? 'ביטול הנעיצה — הרשימה תיסגר בלשוניות של החברה' : 'נעיצה — הרשימה נשארת פתוחה בכל הלשוניות'}>
                            <IconButton size="small" onClick={togglePin} sx={{ ml: 0.5 }} color={pinned ? 'primary' : 'default'} aria-label="נעיצת רשימת החברות" data-testid="portfolio-pin">
                                {pinned ? <PushPinIcon fontSize="small" /> : <PushPinOutlinedIcon fontSize="small" />}
                            </IconButton>
                        </Tooltip>
                        {!pinned && <IconButton size="small" onClick={handleToggleSidebar} sx={{ ml: 0.5 }} aria-label="סגירת הרשימה">
                            <ChevronRightIcon />
                        </IconButton>}
                    </Box>
                    <Divider />
                    <Box p={1}>
                        {canCreate && (
                            <Button
                                fullWidth
                                variant="contained"
                                size="small"
                                onClick={e => setAddMenu(e.currentTarget)}
                                aria-haspopup="menu"
                                data-testid="portfolio-add-company"
                            >
                                + הוסף חברה
                            </Button>
                        )}
                        <Menu open={!!addMenu} anchorEl={addMenu} onClose={() => setAddMenu(null)}>
                            <MenuItem onClick={() => { setAddMenu(null); setCreateError(''); setCreateOpen(true); }}>
                                <ListItemIcon><AddBusinessIcon fontSize="small" /></ListItemIcon>
                                <ListItemText primary="חברה אחת" secondary="שם, מזהה וחברת אם — ואז מילוי דף הבית" />
                            </MenuItem>
                            <MenuItem onClick={() => { setAddMenu(null); setImportOpen(true); }}>
                                <ListItemIcon><UploadFileIcon fontSize="small" /></ListItemIcon>
                                <ListItemText primary="ייבוא מ-Excel" secondary="כל שורה היא חברה, העמודות נכנסות לדף הבית" />
                            </MenuItem>
                        </Menu>
                    </Box>
                    <Divider />
                </Box>

                {sidebarOpen && (
                    <List sx={{ overflow: 'auto', flex: 1 }}>
                        {(() => {
                            if (companySearch.trim()) {
                                return filteredCompanies.map((c) => (
                                    <ListItemButton
                                        key={c.id}
                                        selected={c.id === id}
                                        onClick={() => navigate(`/portfolio/${c.id}/${defaultTabPath}`)}
                                    >
                                        <ListItemText primary={c.name} />
                                    </ListItemButton>
                                ));
                            }

                            // Build Tree
                            const map: Record<string, Company & { children: any[] }> = {};
                            companies.forEach(c => map[c.id] = { ...c, children: [] });
                            const roots: any[] = [];
                            companies.forEach(c => {
                                if (c.parent_id && map[c.parent_id]) {
                                    map[c.parent_id].children.push(map[c.id]);
                                } else {
                                    roots.push(map[c.id]);
                                }
                            });
                            
                            const renderCompanyItem = (c: any, depth: number = 0) => {
                                const hasChildren = c.children.length > 0;
                                const isExpanded = expanded[c.id];

                                return (
                                    <Box key={c.id}>
                                        <ListItemButton
                                            selected={c.id === id}
                                            onClick={() => navigate(`/portfolio/${c.id}/${defaultTabPath}`)}
                                            sx={{ pl: 2 + depth * 2 }}
                                        >
                                            <Box
                                                sx={{ mr: 1, display: 'flex', alignItems: 'center' }}
                                                onClick={(e) => {
                                                    if (hasChildren) {
                                                        e.stopPropagation();
                                                        setExpanded(prev => ({ ...prev, [c.id]: !prev[c.id] }));
                                                    }
                                                }}
                                            >
                                                {hasChildren ? (
                                                    isExpanded ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />
                                                ) : (
                                                    <Box sx={{ width: 20 }} />
                                                )}
                                            </Box>
                                            <ListItemText primary={c.name} />
                                        </ListItemButton>
                                        {hasChildren && (
                                            <Collapse in={isExpanded} timeout="auto" unmountOnExit>
                                                <List component="div" disablePadding>
                                                    {c.children.map((child: any) => renderCompanyItem(child, depth + 1))}
                                                </List>
                                            </Collapse>
                                        )}
                                    </Box>
                                );
                            };

                            return roots.map(root => renderCompanyItem(root));
                        })()}
                    </List>
                )}
            </Paper>

            {/* Main Content */}
            <Box flex={1} display="flex" flexDirection="column" overflow="hidden">
                {id ? (
                    <>
                        <Box sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper', display: 'flex', alignItems: 'center', minWidth: 0 }}>
                            {/* which company this is — on every tab, «בית» too (owner 2026-10-19) */}
                            {current && <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, px: 2, flexShrink: 0, maxWidth: { xs: 160, md: 320 },
                                borderInlineEnd: 1, borderColor: 'divider', alignSelf: 'stretch' }} data-testid="portfolio-company-name">
                                <BusinessIcon color="primary" fontSize="small" />
                                <Box sx={{ minWidth: 0 }}>
                                    {parentName && <Typography variant="caption" color="text.secondary" noWrap display="block" sx={{ lineHeight: 1.1 }}>{parentName}</Typography>}
                                    <Typography fontWeight={700} noWrap title={current.name} sx={{ lineHeight: 1.3 }}>{current.name}</Typography>
                                </Box>
                            </Box>}
                            <Tabs value={effectiveTabIndex} onChange={handleTabChange} aria-label="portfolio tabs" variant="scrollable" scrollButtons="auto" sx={{ minWidth: 0, flex: 1 }}>
                                {visibleTabs.map((tab) => (
                                    <Tab 
                                        key={tab.path} 
                                        label={tab.label} 
                                        {...(tab.path === 'procedures' ? {          // a little apart from the others (owner 2026-10-22)
                                            icon: <ProceduresTabIcon sx={{ fontSize: 17 }} />, iconPosition: 'start' as const, 'data-testid': 'tab-procedures',
                                            sx: { minHeight: 36, my: 0.75, mx: 0.5, borderRadius: 2, color: '#b23a3a', bgcolor: 'rgba(211,47,47,0.07)',
                                                '&.Mui-selected': { color: '#c62828', bgcolor: 'rgba(211,47,47,0.12)' } },
                                        } : {})}
                                        onClick={() => {
                                            if (tab.path === 'diagram') {
                                                setActiveDiagram(null);
                                                setDiagramListKey(k => k + 1);
                                            }
                                        }}
                                    />
                                ))}
                            </Tabs>
                        </Box>
                        <Box flex={1} overflow="auto" p={0}>
                            <ErrorBoundary>
                                {currentPath === 'home' && visibleTabs.some(t => t.path === 'home') && <CompanyHome key={id} companyId={id} onUpdate={loadCompanies} />}
                                {currentPath === 'procedures' && visibleTabs.some(t => t.path === 'procedures') && (
                                    <WorkProcedures key={id} companyId={id} canEdit={checkPermission(user, 'portfolio.work_procedures', 'write')}
                                        canAdd={checkPermission(user, 'portfolio.work_procedures_add', 'write')}
                                        canDelete={checkPermission(user, 'portfolio.work_procedures_delete', 'write')} />
                                )}
                                {currentPath === 'employees' && isModuleEnabled('employees') && (
                                    <PermissionGuard module="portfolio.employees">
                                        <EmployeesPage company={companies.find(c => c.id === id)} onCompanyUpdate={loadCompanies} />
                                    </PermissionGuard>
                                )}
                                {currentPath === 'kb' && isModuleEnabled('kb') && (
                                    <PermissionGuard module="portfolio.kb">
                                        <KnowledgeBasePage company={companies.find(c => c.id === id)} />
                                    </PermissionGuard>
                                )}
                                {currentPath === 'topology' && isModuleEnabled('network_map') && (
                                    <PermissionGuard module="portfolio.network_map">
                                        <Box flex={1} height="100%">
                                            <ReactFlowProvider>
                                                <TopologyMap key={topologyKey} companyId={id} />
                                            </ReactFlowProvider>
                                        </Box>
                                    </PermissionGuard>
                                )}
                                {currentPath === 'acronis' && isModuleEnabled('acronis') && id && <Box flex={1} overflow="auto"><PortfolioAcronis companyId={id} /></Box>}
                                {currentPath === 'm365' && isModuleEnabled('m365') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><M365CompanyView key={id} companyId={id} embedded /></Box>}
                                {currentPath === 'domains' && isModuleEnabled('domain_tracking') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><CompanyDomains key={id} companyId={id} /></Box>}
                                {currentPath === 'firewall' && isModuleEnabled('firewall') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><FwCompanyView key={id} companyId={id} /></Box>}
                                {currentPath === 'ad' && id && <Box flex={1} overflow="auto"><AdCompanyView key={id} companyId={id} /></Box>}
                                {currentPath === 'computers' && isModuleEnabled('screenconnect') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><ScCompanyView key={id} companyId={id} /></Box>}
                                {currentPath === 'licenses' && isModuleEnabled('cdata') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><CdCompanyView key={id} companyId={id} /></Box>}
                                {currentPath === 'service-calls' && isModuleEnabled('service_calls') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><SvcCompanyTab key={id} companyId={id} /></Box>}
                                {currentPath === 'agreement' && isModuleEnabled('service_calls') && id && <Box flex={1} overflow="auto" sx={{ p: { xs: 1, md: 2 } }}><SvcCompanyAgreementTab key={id} companyId={id} /></Box>}
                                {currentPath === 'diagram' && isModuleEnabled('diagram') && (
                                    // DiagramWorkspace / DiagramList handle read-only themselves (draw.io viewer mode)
                                    <Box flex={1} height="100%" display="flex" flexDirection="column" overflow="auto">
                                            {shownDiagramId ? (
                                                <DiagramWorkspace
                                                    key={shownDiagramId}
                                                    diagramId={shownDiagramId}
                                                    companyId={id}
                                                    onBack={() => {
                                                        setActiveDiagram(null);
                                                        setDiagramListKey(k => k + 1);
                                                        if (openDiagramId) navigate(`/portfolio/${id}/diagram`);
                                                    }}
                                                />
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

            <Dialog open={createOpen} onClose={() => setCreateOpen(false)} fullWidth maxWidth="sm">
                <DialogTitle>חברה חדשה</DialogTitle>
                <DialogContent>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                        <TextField autoFocus label="שם חברה" fullWidth value={newCompany.name || ''} onChange={e => setNewCompany({ ...newCompany, name: e.target.value })} />
                        <TextField label="מזהה (Slug)" fullWidth value={newCompany.slug || ''} onChange={e => setNewCompany({ ...newCompany, slug: e.target.value })}
                            helperText="אותיות לטיניות קטנות, ספרות ומקף. ריק — ייווצר אוטומטית" inputProps={{ dir: 'ltr' }} />
                        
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
                        {createError && <Alert severity="error">{createError}</Alert>}
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setCreateOpen(false)}>ביטול</Button>
                    <Button onClick={handleCreate} variant="contained" disabled={!newCompany.name?.trim()}>צור</Button>
                </DialogActions>
            </Dialog>
            <CompanyImportDialog open={importOpen} onClose={() => setImportOpen(false)} onDone={loadCompanies} />
        </Box >
    );
};
