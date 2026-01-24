import React from 'react';
import { BrowserRouter, Routes, Route, Link } from 'react-router-dom';
import { AppBar, Toolbar, Typography, Button, Box, createTheme, ThemeProvider } from '@mui/material';
import { SnackbarProvider } from 'notistack';
import { CompaniesPage } from './pages/CompaniesPage';
import { SmtpSettingsPage } from './pages/SmtpSettingsPage';
import { FormBuilderPage } from './pages/FormBuilderPage';
import { TicketSubmissionPage } from './pages/TicketSubmissionPage';
import rtlPlugin from 'stylis-plugin-rtl';
import { CacheProvider } from '@emotion/react';
import createCache from '@emotion/cache';
import { prefixer } from 'stylis';

// Create rtl cache
const cacheRtl = createCache({
  key: 'muirtl',
  stylisPlugins: [prefixer, rtlPlugin],
});

const theme = createTheme({
  direction: 'rtl',
  typography: {
    fontFamily: 'Rubik, Arial, sans-serif',
  },
});

function App() {
  React.useLayoutEffect(() => {
    document.dir = 'rtl';
  }, []);

  return (
    <CacheProvider value={cacheRtl}>
      <ThemeProvider theme={theme}>
        <SnackbarProvider maxSnack={3} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}>
          <BrowserRouter>
            <AppBar position="static">
              <Toolbar>
                <Typography variant="h6" component="div" sx={{ flexGrow: 1 }}>
                  <Link to="/" style={{ color: 'white', textDecoration: 'none' }}>Service Desk</Link>
                </Typography>
                <Button color="inherit" component={Link} to="/companies">ניהול</Button>
                <Button color="inherit" component={Link} to="/new-ticket">פתיחת קריאה</Button>
              </Toolbar>
            </AppBar>
            <Box sx={{ width: '100%', p: 3 }}>
              <Box mt={4}>
                <Routes>
                  <Route path="/" element={<TicketSubmissionPage />} />
                  <Route path="/new-ticket" element={<TicketSubmissionPage />} />
                  <Route path="/companies" element={<CompaniesPage />} />
                  <Route path="/global-smtp" element={<SmtpSettingsPage />} />
                  <Route path="/companies/:id/smtp" element={<SmtpSettingsPage />} />
                  <Route path="/companies/:id/form" element={<FormBuilderPage />} />
                </Routes>
              </Box>
            </Box>
          </BrowserRouter>
        </SnackbarProvider>
      </ThemeProvider>
    </CacheProvider>
  );
}

export default App;
