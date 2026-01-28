import React from 'react';
import { AppBar, Toolbar, Typography, Button } from '@mui/material';
import { Link, useLocation } from 'react-router-dom';
import { GlobalSearch } from './GlobalSearch';

import logo from '../assets/logo.png';

export const Header = () => {
    const location = useLocation();
    const showSearch = location.pathname.startsWith('/portfolio');

    return (
        <AppBar position="static">
            <Toolbar>
                <Typography variant="h6" component="div" sx={{ flexGrow: 1, display: 'flex', alignItems: 'center' }}>
                    <Link to="/" style={{ display: 'flex', alignItems: 'center', marginRight: '16px' }}>
                        <img src={logo} alt="Service Desk" style={{ height: '40px' }} />
                    </Link>
                    {showSearch && <GlobalSearch />}
                </Typography>
                <Button color="inherit" component={Link} to="/companies">ניהול</Button>
                <Button color="inherit" component={Link} to="/portfolio">תיק לקוח</Button>
                <Button color="inherit" component={Link} to="/new-ticket">פתיחת קריאה</Button>
            </Toolbar>
        </AppBar>
    );
};
