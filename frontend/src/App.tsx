import React from 'react';
import './App.css';
import './styles/animations.css';
import { Header } from './components/Header';
import { Footer } from './components/Footer';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { Box, ThemeProvider } from '@mui/material';
import { SnackbarProvider } from 'notistack';
import { CompaniesPage } from './pages/CompaniesPage';
import { SmtpSettingsPage } from './pages/SmtpSettingsPage';
import { FormBuilderPage } from './pages/FormBuilderPage';
import { EmployeesPage } from './pages/EmployeesPage';
import { UsersPage } from './pages/UsersPage';
import { PortfolioPage } from './pages/PortfolioPage';
import { TicketSubmissionPage } from './pages/TicketSubmissionPage';
import { LoginPage } from './pages/LoginPage';
import DomainsPage from './pages/DomainsPage';
import { InternalKmsPage } from './pages/InternalKmsPage';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { SettingsProvider } from './contexts/SettingsContext';
import { RequireAuth } from './components/RequireAuth';
import rtlPlugin from 'stylis-plugin-rtl';
import { CacheProvider } from '@emotion/react';
import createCache from '@emotion/cache';
import { prefixer } from 'stylis';
import { theme } from './theme';

// Create rtl cache
const cacheRtl = createCache({
  key: 'muirtl',
  stylisPlugins: [prefixer, rtlPlugin],
});

import { ForcePasswordChangeModal } from './components/ForcePasswordChangeModal';

const ForceChangeHandler = () => {
  const { user, refreshUser } = useAuth();
  return (
    <ForcePasswordChangeModal 
      open={!!user?.force_password_change} 
      onSuccess={refreshUser} 
    />
  );
};

function App() {
  React.useLayoutEffect(() => {
    document.dir = 'rtl';
  }, []);

  return (
    <CacheProvider value={cacheRtl}>
      <ThemeProvider theme={theme}>
        <SnackbarProvider maxSnack={3} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}>
          <BrowserRouter>
            <AuthProvider>
              <SettingsProvider>
                <Header />
                <ForceChangeHandler />
                <Box sx={{ width: '100%', p: 1 }}>
                  <Box mt={1}>
                    <Routes>
                      {/* Public Routes */}
                      <Route path="/login" element={<LoginPage />} />
                      <Route path="/" element={<TicketSubmissionPage />} />
                      <Route path="/new-ticket" element={<TicketSubmissionPage />} />

                      {/* Protected Routes */}
                      <Route path="/companies" element={<RequireAuth><CompaniesPage /></RequireAuth>} />
                      <Route path="/global-smtp" element={<RequireAuth><SmtpSettingsPage /></RequireAuth>} />
                      <Route path="/companies/:id/smtp" element={<RequireAuth><SmtpSettingsPage /></RequireAuth>} />
                      <Route path="/companies/:id/form" element={<RequireAuth><FormBuilderPage /></RequireAuth>} />
                      <Route path="/companies/:id/employees" element={<RequireAuth><EmployeesPage /></RequireAuth>} />
                      <Route path="/users" element={<RequireAuth><UsersPage /></RequireAuth>} />

                      {/* Portfolio Module - Protected */}
                      <Route path="/portfolio" element={<RequireAuth><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/home" element={<RequireAuth><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/employees" element={<RequireAuth><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/kb" element={<RequireAuth><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/rmm" element={<RequireAuth><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/topology" element={<RequireAuth><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/diagram" element={<RequireAuth><PortfolioPage /></RequireAuth>} />

                      {/* Domain Monitoring Module - Protected */}
                      <Route path="/domains" element={<RequireAuth><DomainsPage /></RequireAuth>} />
                      <Route path="/internal-kms" element={<RequireAuth><InternalKmsPage /></RequireAuth>} />
                    </Routes>
                  </Box>
                </Box>
                <Footer />
              </SettingsProvider>
            </AuthProvider>
          </BrowserRouter>
        </SnackbarProvider>
      </ThemeProvider>
    </CacheProvider>
  );
}

export default App;
