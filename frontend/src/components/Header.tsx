import React from 'react';
import MfaDialog from './Mfa/MfaDialog';
import { AppBar, Badge, Toolbar, Button, Box, Menu, MenuItem, IconButton, Drawer, List, ListItemButton, ListItemText, useMediaQuery, useTheme } from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import { Link, useLocation } from 'react-router-dom';
import { GlobalSearch } from './GlobalSearch';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { checkPermission, checkAnyPermission, MANAGEMENT_KEYS } from './PermissionGuard';
import { ChangePasswordDialog } from './ChangePasswordDialog';
import { useModulesAttention } from './Modules/useModulesAttention';
import AccountCircleIcon from '@mui/icons-material/AccountCircle';

import logo from '../assets/logo.png';

export const Header = () => {
    const location = useLocation();
    const { user, logout, logoutEverywhere } = useAuth();
    const [passwordOpen, setPasswordOpen] = React.useState(false);
    const [mfaOpen, setMfaOpen] = React.useState(false);
    const { isModuleEnabled } = useSettings();
    const hasPortfolioRead = checkPermission(user, 'portfolio', 'read');
    const showSearch = location.pathname.startsWith('/portfolio') && !!user && isModuleEnabled('portfolio') && hasPortfolioRead;

    const theme = useTheme();
    const isPhone = useMediaQuery(theme.breakpoints.down('md'));
    const [navOpen, setNavOpen] = React.useState(false);
    const path = location.pathname;
    // modules that need attention: a badge on «ניהול» (docs/MODULES_HUB.md)
    const attention = useModulesAttention(!!user && checkPermission(user, 'system.modules', 'write'), path.startsWith('/admin/modules') ? path : '');
    const navItems = [
        { to: '/new-ticket', label: 'פתיחת קריאה', active: path === '/new-ticket', show: isModuleEnabled('open_ticket') && checkPermission(user, 'tickets.submit', 'read') },
        { to: '/admin', label: 'ניהול', active: path.startsWith('/admin') || path.startsWith('/companies'), show: !!user && checkAnyPermission(user, MANAGEMENT_KEYS, 'read') },
        { to: '/portfolio', label: 'תיק לקוח', active: path.startsWith('/portfolio'), show: !!user && isModuleEnabled('portfolio') && hasPortfolioRead },
        { to: '/users', label: 'משתמשים', active: path === '/users', show: !!user && checkAnyPermission(user, ['users', 'users.groups', 'users.audit'], 'read') },
        { to: '/domains', label: 'מעקב דומיינים', active: path.startsWith('/domains'), show: !!user && isModuleEnabled('domain_tracking') && checkPermission(user, 'domains', 'read') },
        { to: '/firewall', label: 'פיירוולים', active: path.startsWith('/firewall'), show: !!user && isModuleEnabled('firewall') && checkPermission(user, 'firewall.view', 'read') },
        { to: '/acronis', label: 'Acronis', active: path.startsWith('/acronis'), show: !!user && isModuleEnabled('acronis') && checkPermission(user, 'acronis', 'read') },
        { to: '/m365', label: 'Microsoft 365', active: path.startsWith('/m365'), show: !!user && isModuleEnabled('m365') && checkPermission(user, 'm365', 'read') },
        { to: '/whatsapp', label: 'WhatsApp', active: path.startsWith('/whatsapp'), show: !!user && isModuleEnabled('whatsapp') && checkPermission(user, 'whatsapp', 'read') },
        { to: '/wa-relay', label: 'בוט טכנאים', active: path.startsWith('/wa-relay'), show: !!user && isModuleEnabled('wa_relay') && checkPermission(user, 'wa_relay', 'read') },
        { to: '/mail2priority', label: 'Mail2Priority', active: path.startsWith('/mail2priority'), show: !!user && isModuleEnabled('mail2priority') && checkPermission(user, 'mail2priority', 'read') },
    ].filter(i => i.show);
    const navSx = (active: boolean) => ({
        color: active ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
        fontWeight: active ? 'bold' : 'normal',
        borderBottom: active ? '2px solid #00D4FF' : 'none',
        borderRadius: 0,
        whiteSpace: 'nowrap',
        '&:hover': { color: '#FFFFFF', background: 'rgba(255,255,255,0.1)' },
    });

    // Menu state
    const [anchorEl, setAnchorEl] = React.useState<null | HTMLElement>(null);
    const handleMenu = (event: React.MouseEvent<HTMLElement>) => {
        setAnchorEl(event.currentTarget);
    };
    const handleClose = () => {
        setAnchorEl(null);
    };
    const handleLogout = () => {
        handleClose();
        logout();
    };

    return (
        <AppBar
            position="static"
            sx={{
                background: `
                        linear-gradient(135deg, rgba(30, 58, 95, 0.95) 0%, rgba(0, 168, 232, 0.9) 100%),
                        repeating-linear-gradient(45deg, transparent, transparent 10px, rgba(0, 212, 255, 0.05) 10px, rgba(0, 212, 255, 0.05) 11px),
                        radial-gradient(circle at 50% 50%, rgba(0, 212, 255, 0.1) 0%, transparent 50%)
                    `,
                backgroundSize: '100% 100%, 20px 20px, 100% 100%',
                boxShadow: '0 4px 20px rgba(0, 168, 232, 0.25)',
                borderBottom: '1px solid rgba(0, 212, 255, 0.3)',
                color: '#FFFFFF', // Force white text for header items
            }}
        >
            <Toolbar sx={{ py: 1, minWidth: 0, gap: isPhone ? 0.5 : 0 }}>
                <Box
                    component={Link}
                    to="/"
                    sx={{
                        display: 'flex',
                        alignItems: 'center',
                        textDecoration: 'none',
                        mr: 2,
                        transformOrigin: 'center',
                        transition: 'all 0.3s ease',
                        '&:hover': {
                            transform: 'scale(1.02)',
                            filter: 'drop-shadow(0 0 8px rgba(0, 212, 255, 0.5))'
                        }
                    }}
                >
                    <img
                        src={logo}
                        alt="CloudApps Logo"
                        style={{
                            height: isPhone ? '28px' : '36px',
                            filter: 'brightness(0) invert(1)' // Make logo white
                        }}
                    />
                </Box>

                {/* Navigation: buttons on desktop; on phones the ☰ drawer (the row of buttons used to be wider than the screen) */}
                {isPhone ? (
                    <Box sx={{ flexGrow: 1 }} />
                ) : (
                    <Box sx={{ flexGrow: 1, display: 'flex', gap: 1, alignItems: 'center', minWidth: 0 }}>
                        {navItems.map(item => (
                            <Button key={item.to} component={Link} to={item.to} sx={navSx(item.active)}>
                                {item.to === '/admin' && attention.length > 0
                                    ? <Badge badgeContent={attention.length} color="warning" title={`${attention.length} מודולים דורשים טיפול`} data-testid="admin-attention"
                                        sx={{ '& .MuiBadge-badge': { top: -2, insetInlineEnd: -10 } }}>{item.label}</Badge>
                                    : item.label}
                            </Button>
                        ))}
                        {showSearch && <GlobalSearch />}
                    </Box>
                )}

                {user ? (
                    <Box sx={{ display: 'flex', alignItems: 'center', ml: isPhone ? 0 : 2 }}>
                        {isPhone ? (
                            <IconButton aria-label="account of current user" aria-controls="menu-appbar" aria-haspopup="true"
                                onClick={handleMenu} sx={{ color: '#FFFFFF' }}>
                                <AccountCircleIcon />
                            </IconButton>
                        ) : (
                            <Button
                                size="large"
                                aria-label="account of current user"
                                aria-controls="menu-appbar"
                                aria-haspopup="true"
                                onClick={handleMenu}
                                color="inherit"
                                startIcon={<AccountCircleIcon />}
                                sx={{ color: '#FFFFFF', '&:hover': { background: 'rgba(255,255,255,0.1)' } }}
                            >
                                {user.username}
                            </Button>
                        )}
                        {isPhone && navItems.length > 0 && (
                            <IconButton aria-label="תפריט ניווט" onClick={() => setNavOpen(true)} sx={{ color: '#FFFFFF' }}>
                                <MenuIcon />
                            </IconButton>
                        )}
                        <Menu
                            id="menu-appbar"
                            anchorEl={anchorEl}
                            anchorOrigin={{
                                vertical: 'bottom',
                                horizontal: 'right',
                            }}
                            keepMounted
                            transformOrigin={{
                                vertical: 'top',
                                horizontal: 'right',
                            }}
                            open={Boolean(anchorEl)}
                            onClose={handleClose}
                        >
                            {isModuleEnabled('internal_kms') && (     // the owner's choice (2026-10-09): in the user menu, not the main one
                                <MenuItem onClick={handleClose} component={Link} to="/internal-kms" data-testid="menu-kms">מאגר מידע פנימי</MenuItem>
                            )}
                            {user?.is_superuser && (
                                <MenuItem onClick={handleClose} component={Link} to="/feedback">דיווחים והצעות</MenuItem>
                            )}
                            <MenuItem onClick={() => { handleClose(); setPasswordOpen(true); }}>שינוי סיסמה</MenuItem>
                            <MenuItem onClick={() => { handleClose(); setMfaOpen(true); }}>
                                אימות דו-שלבי{user?.mfa_enabled ? ' ✓' : ''}
                            </MenuItem>
                            <MenuItem onClick={() => { handleClose(); logoutEverywhere(); }}>יציאה מכל המכשירים</MenuItem>
                            <MenuItem onClick={handleLogout}>יציאה</MenuItem>
                        </Menu>
                        <ChangePasswordDialog open={passwordOpen} onClose={() => setPasswordOpen(false)} />
                        <MfaDialog open={mfaOpen} onClose={() => setMfaOpen(false)} />
                    </Box>
                ) : (
                    <Button
                        color="primary"
                        variant="contained"
                        component={Link}
                        to="/login"
                        sx={{
                            background: 'linear-gradient(135deg, #00C853 0%, #B2FF59 100%)',
                            color: '#1A2332',
                            fontWeight: 'bold',
                            '&:hover': {
                                background: 'linear-gradient(135deg, #00E676 0%, #76FF03 100%)',
                            }
                        }}
                    >
                        כניסה
                    </Button>
                )}
            </Toolbar>
            {isPhone && showSearch && (
                <Box sx={{ px: 1.5, pb: 1.25 }}><GlobalSearch /></Box>
            )}
            <Drawer anchor="left" open={navOpen} onClose={() => setNavOpen(false)} PaperProps={{ sx: { width: 'min(80vw, 300px)' } }}>
                <Box sx={{ p: 2, pb: 1, fontWeight: 700 }}>{user?.username}</Box>
                <List>
                    {navItems.map(item => (
                        <ListItemButton key={item.to} component={Link} to={item.to} selected={item.active} onClick={() => setNavOpen(false)}
                            sx={{ mx: 1, borderRadius: 2 }}>
                            <ListItemText primary={item.label} primaryTypographyProps={{ fontWeight: item.active ? 700 : 500 }}
                                secondary={item.to === '/admin' && attention.length > 0 ? `${attention.length} מודולים דורשים טיפול` : undefined} />
                        </ListItemButton>
                    ))}
                </List>
            </Drawer>
        </AppBar >
    );
};
