/**
 * «מרכז הידע» — the portal's Knowledge Base (owner 2026-10-23), a portal of its own at /help: opened from the «?» of
 * the portal's top bar in a new window, without the portal's menus. Its own top bar (search, «רק מה שזמין לי», back to
 * the portal), the tree of sections, and the pages: home, section, article, search. Signed-in users only (App.tsx).
 * Articles: src/help/articles (format src/help/README.md).
 */
import React, { useEffect, useMemo, useState } from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import { AppBar, Box, Drawer, FormControlLabel, IconButton, Switch, Toolbar, Tooltip, Typography, useMediaQuery } from '@mui/material';
import { Menu as MenuIcon, OpenInNew } from '@mui/icons-material';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { checkPermission } from '../components/PermissionGuard';
import logo from '../assets/logo.png';
import { ARTICLES, availableTo, type HelpArticle } from '../help/content';
import { HelpCtx } from '../help/ctx';
import { HelpArticleView } from '../help/HelpArticleView';
import { HelpCategoryPage, HelpHome, HelpNotFound } from '../help/HelpHome';
import { HelpSearchBox } from '../help/HelpSearchBox';
import { HelpSearchPage } from '../help/HelpSearchPage';
import { HelpSidebar } from '../help/HelpSidebar';
import { buildIndex } from '../help/search';

buildIndex(ARTICLES);
const SIDE = 290;

const HelpPortal: React.FC = () => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const phone = useMediaQuery('(max-width:1000px)');
    const [nav, setNav] = useState(false);
    const [onlyMine, setOnlyMineState] = useState(() => { try { return localStorage.getItem('help.onlyMine') === '1'; } catch { return false; } });
    const [labels, setLabels] = useState<Record<string, string>>({});
    useEffect(() => {
        api.getPermissionCatalog().then(cats => setLabels(Object.fromEntries(cats.flatMap(c => c.permissions.map(p => [p.key, p.label]))))).catch(() => undefined);
        document.documentElement.dir = 'rtl';
    }, []);
    const value = useMemo(() => {
        const can = (k: string) => !!user && (user.is_superuser || checkPermission(user, k, 'read'));
        const moduleOn = (m: string) => isModuleEnabled(m);
        const setOnlyMine = (v: boolean) => { setOnlyMineState(v); try { localStorage.setItem('help.onlyMine', v ? '1' : '0'); } catch { /* private mode */ } };
        return { onlyMine, setOnlyMine, can, moduleOn, labels, openNav: () => setNav(true),
            visible: (a: HelpArticle) => !onlyMine || availableTo(a, can, moduleOn) };
    }, [user, isModuleEnabled, onlyMine, labels]);

    return <HelpCtx.Provider value={value}>
        <Box sx={{ minHeight: '100vh', bgcolor: '#f6f9fc' }} data-testid="help-portal">
            <AppBar position="sticky" elevation={0} sx={{ background: 'linear-gradient(135deg, rgba(30,58,95,.97) 0%, rgba(0,168,232,.92) 100%)' }} className="help-no-print">
                <Toolbar sx={{ gap: 1.5, minHeight: { xs: 60, md: 68 } }}>
                    {phone && <IconButton color="inherit" onClick={() => setNav(true)} aria-label="נושאים"><MenuIcon /></IconButton>}
                    <Box component={Link} to="/help" sx={{ display: 'flex', alignItems: 'center', gap: 1.25, color: '#fff', textDecoration: 'none', flexShrink: 0 }}>
                        <img src={logo} alt="" style={{ height: phone ? 24 : 30, filter: 'brightness(0) invert(1)' }} />
                        {!phone && <Box><Typography fontWeight={800} sx={{ lineHeight: 1.1 }}>מרכז הידע</Typography>
                            <Typography variant="caption" sx={{ opacity: 0.85 }}>Knowledge Base · מדריך הפורטל</Typography></Box>}
                    </Box>
                    <Box sx={{ flex: 1, maxWidth: 640, mx: 'auto' }}><HelpSearchBox /></Box>
                    {!phone && <Tooltip title="מסתיר מאמרים על מודולים כבויים או כאלה שאין לכם הרשאה אליהם">
                        <FormControlLabel sx={{ color: '#fff', mr: 0 }} control={<Switch size="small" color="default" checked={onlyMine}
                            onChange={e => value.setOnlyMine(e.target.checked)} data-testid="help-only-mine" />} label={<Typography variant="body2">רק מה שזמין לי</Typography>} />
                    </Tooltip>}
                    <Tooltip title="פתיחת הפורטל בחלון חדש"><IconButton color="inherit" href="/" target="_blank" rel="noopener" aria-label="לפורטל"><OpenInNew /></IconButton></Tooltip>
                </Toolbar>
            </AppBar>
            <Box sx={{ display: 'flex' }}>
                {phone ? <Drawer anchor="right" open={nav} onClose={() => setNav(false)} PaperProps={{ sx: { width: 300 } }}>
                    <HelpSidebar onPick={() => setNav(false)} />
                    <Box sx={{ px: 2, pb: 2 }}><FormControlLabel control={<Switch size="small" checked={onlyMine} onChange={e => value.setOnlyMine(e.target.checked)} />}
                        label="רק מה שזמין לי" /></Box>
                </Drawer> : <Box component="aside" sx={{ width: SIDE, flexShrink: 0, borderInlineEnd: 1, borderColor: 'divider', bgcolor: '#fff', position: 'sticky', top: 68,
                    height: 'calc(100vh - 68px)', overflowY: 'auto' }} className="help-no-print"><HelpSidebar /></Box>}
                <Box component="main" sx={{ flex: 1, minWidth: 0, p: { xs: 1.5, md: 3 } }}>
                    <Routes>
                        <Route index element={<HelpHome />} />
                        <Route path="search" element={<HelpSearchPage />} />
                        <Route path=":cat" element={<HelpCategoryPage />} />
                        <Route path=":cat/:slug" element={<HelpArticleView />} />
                        <Route path="*" element={<HelpNotFound />} />
                    </Routes>
                </Box>
            </Box>
        </Box>
    </HelpCtx.Provider>;
};

export default HelpPortal;
