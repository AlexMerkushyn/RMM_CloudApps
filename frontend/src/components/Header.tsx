import React from 'react';
import { AppBar, Toolbar, Typography, Button, Box, Menu, MenuItem } from '@mui/material';
import { Link, useLocation } from 'react-router-dom';
import { GlobalSearch } from './GlobalSearch';
import { useAuth } from '../contexts/AuthContext';
import AccountCircleIcon from '@mui/icons-material/AccountCircle';

import logo from '../assets/logo.png';

export const Header = () => {
    const location = useLocation();
    const { user, logout } = useAuth();
    const showSearch = location.pathname.startsWith('/portfolio') && !!user;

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
        <AppBar position="static">
            <Toolbar>
                <Typography variant="h6" component="div" sx={{ flexGrow: 1, display: 'flex', alignItems: 'center' }}>
                    <Link to="/" style={{ display: 'flex', alignItems: 'center', marginRight: '16px' }}>
                        <img src={logo} alt="Service Desk" style={{ height: '40px' }} />
                    </Link>
                    {showSearch && <GlobalSearch />}
                </Typography>

                <Button color="inherit" component={Link} to="/new-ticket">פתיחת קריאה</Button>

                {user ? (
                    <>
                        {user.role !== 'helpdesk' && (
                            <Button color="inherit" component={Link} to="/companies">ניהול</Button>
                        )}
                        <Button color="inherit" component={Link} to="/portfolio">תיק לקוח</Button>
                        {user.role === 'admin' && (
                            <Button color="inherit" component={Link} to="/users">משתמשים</Button>
                        )}
                        <Box sx={{ display: 'flex', alignItems: 'center', mr: 2 }}>
                            <Button
                                size="large"
                                aria-label="account of current user"
                                aria-controls="menu-appbar"
                                aria-haspopup="true"
                                onClick={handleMenu}
                                color="inherit"
                                startIcon={<AccountCircleIcon />}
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
                                <MenuItem disabled>{user.full_name || user.username}</MenuItem>
                                <MenuItem onClick={handleLogout}>יציאה</MenuItem>
                            </Menu>
                        </Box>
                    </>
                ) : (
                    <Button color="inherit" component={Link} to="/login">כניסה</Button>
                )}
            </Toolbar>
        </AppBar>
    );
};
