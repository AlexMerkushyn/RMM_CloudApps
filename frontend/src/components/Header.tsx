import React from 'react';
import MfaDialog from './Mfa/MfaDialog';
import { AppBar, Toolbar, Typography, Button, Box, Menu, MenuItem } from '@mui/material';
import { Link, useLocation } from 'react-router-dom';
import { GlobalSearch } from './GlobalSearch';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { checkPermission, checkAnyPermission, MANAGEMENT_KEYS } from './PermissionGuard';
import { ChangePasswordDialog } from './ChangePasswordDialog';
import AccountCircleIcon from '@mui/icons-material/AccountCircle';
import AddIcon from '@mui/icons-material/Add';

import logo from '../assets/logo.png';

export const Header = () => {
    const location = useLocation();
    const { user, logout, logoutEverywhere } = useAuth();
    const [passwordOpen, setPasswordOpen] = React.useState(false);
    const [mfaOpen, setMfaOpen] = React.useState(false);
    const { isModuleEnabled } = useSettings();
    const hasPortfolioRead = checkPermission(user, 'portfolio', 'read');
    const showSearch = location.pathname.startsWith('/portfolio') && !!user && isModuleEnabled('portfolio') && hasPortfolioRead;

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
            <Toolbar sx={{ py: 1 }}>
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
                            height: '36px',
                            filter: 'brightness(0) invert(1)' // Make logo white
                        }}
                    />
                </Box>

                {/* Navigation Buttons - Updated for Dark Header */}
                <Box sx={{ flexGrow: 1, display: 'flex', gap: 1, alignItems: 'center' }}>
                    {isModuleEnabled('open_ticket') && checkPermission(user, 'tickets.submit', 'read') && (
                        <Button
                            component={Link}
                            to="/new-ticket"
                            sx={{
                                color: location.pathname === '/new-ticket' ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
                                fontWeight: location.pathname === '/new-ticket' ? 'bold' : 'normal',
                                borderBottom: location.pathname === '/new-ticket' ? '2px solid #00D4FF' : 'none',
                                borderRadius: 0,
                                '&:hover': {
                                    color: '#FFFFFF',
                                    background: 'rgba(255,255,255,0.1)'
                                }
                            }}
                        >
                            פתיחת קריאה
                        </Button>
                    )}

                    {user ? (
                        <>
                            {checkAnyPermission(user, MANAGEMENT_KEYS, 'read') && (
                                <Button
                                    component={Link}
                                    to="/companies"
                                    sx={{
                                        color: location.pathname.startsWith('/companies') ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
                                        fontWeight: location.pathname.startsWith('/companies') ? 'bold' : 'normal',
                                        borderBottom: location.pathname.startsWith('/companies') ? '2px solid #00D4FF' : 'none',
                                        borderRadius: 0,
                                        '&:hover': { color: '#FFFFFF', background: 'rgba(255,255,255,0.1)' }
                                    }}
                                >
                                    ניהול
                                </Button>
                            )}
                            {isModuleEnabled('portfolio') && hasPortfolioRead && (
                                <Button
                                    component={Link}
                                    to="/portfolio"
                                    sx={{
                                        color: location.pathname.startsWith('/portfolio') ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
                                        fontWeight: location.pathname.startsWith('/portfolio') ? 'bold' : 'normal',
                                        borderBottom: location.pathname.startsWith('/portfolio') ? '2px solid #00D4FF' : 'none',
                                        borderRadius: 0,
                                        '&:hover': { color: '#FFFFFF', background: 'rgba(255,255,255,0.1)' }
                                    }}
                                >
                                    תיק לקוח
                                </Button>
                            )}
                            {checkAnyPermission(user, ['users', 'users.groups', 'users.audit'], 'read') && (
                                <Button
                                    component={Link}
                                    to="/users"
                                    sx={{
                                        color: location.pathname === '/users' ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
                                        fontWeight: location.pathname === '/users' ? 'bold' : 'normal',
                                        borderBottom: location.pathname === '/users' ? '2px solid #00D4FF' : 'none',
                                        borderRadius: 0,
                                        '&:hover': { color: '#FFFFFF', background: 'rgba(255,255,255,0.1)' }
                                    }}
                                >
                                    משתמשים
                                </Button>
                            )}
                            {user && isModuleEnabled('domain_tracking') && checkPermission(user, 'domains', 'read') && (
                                <Button

                                    component={Link}
                                    to="/domains"
                                    sx={{
                                        color: location.pathname === '/domains' ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
                                        fontWeight: location.pathname === '/domains' ? 'bold' : 'normal',
                                        borderBottom: location.pathname === '/domains' ? '2px solid #00D4FF' : 'none',
                                        borderRadius: 0,
                                        '&:hover': { color: '#FFFFFF', background: 'rgba(255,255,255,0.1)' }
                                    }}
                                >
                                    מעקב דומיינים
                                </Button>
                            )}
                            {user && isModuleEnabled('mail2priority') && checkPermission(user, 'mail2priority', 'read') && (
                                <Button
                                    component={Link}
                                    to="/mail2priority"
                                    sx={{
                                        color: location.pathname.startsWith('/mail2priority') ? '#FFFFFF' : 'rgba(255,255,255,0.9)',
                                        fontWeight: location.pathname.startsWith('/mail2priority') ? 'bold' : 'normal',
                                        borderBottom: location.pathname.startsWith('/mail2priority') ? '2px solid #00D4FF' : 'none',
                                        borderRadius: 0,
                                        '&:hover': { color: '#FFFFFF', background: 'rgba(255,255,255,0.1)' }
                                    }}
                                >
                                    Mail2Priority
                                </Button>
                            )}

                        </>
                    ) : null}
                    {showSearch && <GlobalSearch />}
                </Box>

                {user ? (
                    <Box sx={{ display: 'flex', alignItems: 'center', ml: 2 }}>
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
                            {isModuleEnabled('internal_kms') && (
                                <MenuItem onClick={handleClose} component={Link} to="/internal-kms">
                                    מאגר ידע (KMS)
                                </MenuItem>
                            )}
                            {user?.is_superuser && (
                                <MenuItem onClick={handleClose} component={Link} to="/feedback">דיווחים והצעות</MenuItem>
                            )}
                            {user?.is_superuser && (
                                <MenuItem onClick={handleClose} component={Link} to="/ssl">תעודת SSL של הפורטל</MenuItem>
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
        </AppBar >
    );
};
