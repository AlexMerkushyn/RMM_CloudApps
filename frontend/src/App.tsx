import React from 'react';
import './App.css';
import { Header } from './components/Header';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { Box, createTheme, ThemeProvider } from '@mui/material';
import { SnackbarProvider } from 'notistack';
import { CompaniesPage } from './pages/CompaniesPage';
import { SmtpSettingsPage } from './pages/SmtpSettingsPage';
import { FormBuilderPage } from './pages/FormBuilderPage';
import { EmployeesPage } from './pages/EmployeesPage';
import { PortfolioPage } from './pages/PortfolioPage';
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
            <Header />
            <Box sx={{ width: '100%', p: 3 }}>
              <Box mt={4}>
                <Routes>
                  <Route path="/" element={<TicketSubmissionPage />} />
                  <Route path="/new-ticket" element={<TicketSubmissionPage />} />
                  <Route path="/companies" element={<CompaniesPage />} />
                  <Route path="/global-smtp" element={<SmtpSettingsPage />} />
                  <Route path="/companies/:id/smtp" element={<SmtpSettingsPage />} />
                  <Route path="/companies/:id/form" element={<FormBuilderPage />} />
                  <Route path="/companies/:id/employees" element={<EmployeesPage />} />

                  {/* Portfolio Module */}
                  <Route path="/portfolio" element={<PortfolioPage />} />
                  <Route path="/portfolio/:id/home" element={<PortfolioPage />} />
                  <Route path="/portfolio/:id/employees" element={<PortfolioPage />} />
                  <Route path="/portfolio/:id/kb" element={<PortfolioPage />} />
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
