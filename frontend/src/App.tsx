import React from 'react';
import './App.css';
import './styles/animations.css';
import { Header } from './components/Header';
import { Footer } from './components/Footer';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Box, CircularProgress, ThemeProvider } from '@mui/material';
import { SnackbarProvider } from 'notistack';
import { LoginPage } from './pages/LoginPage';
import FeedbackButton from './components/Feedback/FeedbackButton';
import { CallWatcher } from './components/Telephony/CallWatcher';
import { SvcAssignWatcher } from './components/ServiceCalls/SvcAssignWatcher';
import { SvcReminderWatcher } from './components/ServiceCalls/SvcReminderWatcher';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { SettingsProvider } from './contexts/SettingsContext';
import { RequireAuth, HomeRedirect } from './components/RequireAuth';
import { MANAGEMENT_KEYS } from './components/PermissionGuard';
import rtlPlugin from 'stylis-plugin-rtl';
import { CacheProvider } from '@emotion/react';
import createCache from '@emotion/cache';
import { prefixer } from 'stylis';
import { theme } from './theme';

// Pages load on demand (the single bundle was ~3.6 MB; LoginPage stays in it for the first screen)
const AdminPage = React.lazy(() => import('./pages/AdminPage'));
const DomainsPage = React.lazy(() => import('./pages/DomainsPage'));
const DomainDetailPage = React.lazy(() => import('./pages/DomainDetailPage'));
const FeedbackPage = React.lazy(() => import('./pages/FeedbackPage'));
const DuoCallbackPage = React.lazy(() => import('./pages/DuoCallbackPage'));
const Mail2PriorityPage = React.lazy(() => import('./pages/Mail2PriorityPage'));
const WhatsAppPage = React.lazy(() => import('./pages/WhatsAppPage'));
const WaRelayPage = React.lazy(() => import('./pages/WaRelayPage'));
const FirewallPage = React.lazy(() => import('./pages/FirewallPage'));
const AcronisPage = React.lazy(() => import('./pages/AcronisPage'));
const ScreenConnectPage = React.lazy(() => import('./pages/ScreenConnectPage'));
const TelephonyPage = React.lazy(() => import('./pages/TelephonyPage'));
const ServiceCallsPage = React.lazy(() => import('./pages/ServiceCallsPage'));
const ServiceCallsBoardsPage = React.lazy(() => import('./pages/ServiceCallsBoardsPage'));
const ServiceCallsDashboardPage = React.lazy(() => import('./pages/ServiceCallsDashboardPage'));
const ServiceCallsMyDayPage = React.lazy(() => import('./pages/ServiceCallsMyDayPage'));
const ServiceCallsTasksPage = React.lazy(() => import('./pages/ServiceCallsTasksPage'));
const ServiceCallsAgreementsPage = React.lazy(() => import('./pages/ServiceCallsAgreementsPage'));
const ServiceCallsReportsPage = React.lazy(() => import('./pages/ServiceCallsReportsPage'));
const ServiceCallPage = React.lazy(() => import('./pages/ServiceCallPage'));
const SurveyPage = React.lazy(() => import('./pages/SurveyPage'));
const ServiceCallsTvPage = React.lazy(() => import('./pages/ServiceCallsTvPage'));
const CdataPage = React.lazy(() => import('./pages/CdataPage'));
const M365Page = React.lazy(() => import('./pages/M365Page'));
const M365ConsentPage = React.lazy(() => import('./pages/M365ConsentPage'));
const EmployeesPage = React.lazy(() => import('./pages/EmployeesPage').then(m => ({ default: m.EmployeesPage })));
const UsersPage = React.lazy(() => import('./pages/UsersPage').then(m => ({ default: m.UsersPage })));
const PortfolioPage = React.lazy(() => import('./pages/PortfolioPage').then(m => ({ default: m.PortfolioPage })));
const DocumentsPage = React.lazy(() => import('./pages/DocumentsPage').then(m => ({ default: m.DocumentsPage })));
const InternalKmsPage = React.lazy(() => import('./pages/InternalKmsPage').then(m => ({ default: m.InternalKmsPage })));
const HelpPortal = React.lazy(() => import('./pages/HelpPortal'));

// Create rtl cache
const cacheRtl = createCache({
  key: 'muirtl',
  stylisPlugins: [prefixer, rtlPlugin],
});

import { ChangePasswordDialog } from './components/ChangePasswordDialog';

const ForceChangeHandler = () => {
  const { user } = useAuth();
  return <ChangePasswordDialog open={!!user?.force_password_change} forced />;
};

/** «מרכז הידע» (/help) is a portal of its own — opened in a new window, without the portal's menus (pages/HelpPortal.tsx) */
const HelpGate: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { pathname } = useLocation();
  if (pathname.startsWith('/survey/')) {
    // the customer's satisfaction survey of «קריאות שירות» — public (the link's token is the key), no sign-in, no menus (pages/SurveyPage.tsx)
    return (
      <React.Suspense fallback={<Box display="flex" justifyContent="center" mt={6}><CircularProgress /></Box>}>
        <Routes><Route path="/survey/:token" element={<SurveyPage />} /></Routes>
      </React.Suspense>
    );
  }
  if (pathname === '/service-calls/tv') {
    // «מסך טלוויזיה» of «קריאות שירות» — a full screen of its own, without the portal's menus (pages/ServiceCallsTvPage.tsx)
    return (
      <React.Suspense fallback={<Box display="flex" justifyContent="center" mt={6}><CircularProgress /></Box>}>
        <Routes><Route path="/service-calls/tv" element={<RequireAuth permission={['service_calls.tv', 'service_calls.work']} module="service_calls"><ServiceCallsTvPage /></RequireAuth>} /></Routes>
      </React.Suspense>
    );
  }
  if (pathname !== '/help' && !pathname.startsWith('/help/')) return <>{children}</>;
  return (
    <>
      <ForceChangeHandler />
      <React.Suspense fallback={<Box display="flex" justifyContent="center" mt={6}><CircularProgress /></Box>}>
        <Routes><Route path="/help/*" element={<RequireAuth><HelpPortal /></RequireAuth>} /></Routes>
      </React.Suspense>
    </>
  );
};

/** «עוזר קולי» moved into «טלפוניה» (owner 2026-11-15): old links (the bell, mails, bookmarks) keep working — `?call=` / `?tab=` go along. */
const VoiceAiMoved = () => {
    const loc = useLocation();
    const old = new URLSearchParams(loc.search);
    const p = new URLSearchParams({ tab: 'voice' });
    if (old.get('call')) p.set('call', old.get('call') as string);
    if (old.get('tab')) p.set('va', old.get('tab') as string);
    return <Navigate to={`/telephony?${p}`} replace />;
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
               <HelpGate>
                <Header />
                <ForceChangeHandler />
                <Box sx={{ width: '100%', p: 1 }}>
                  <Box mt={1}>
                    <React.Suspense fallback={<Box display="flex" justifyContent="center" mt={6}><CircularProgress /></Box>}>
                    <Routes>
                      <Route path="/login" element={<LoginPage />} />
                      <Route path="/login/duo-callback" element={<DuoCallbackPage />} />
                      <Route path="/" element={<HomeRedirect />} />

                      {/* Management */}
                      {/* «ניהול» — every administrative setting of the portal (docs/ADMIN_MODULE.md); old addresses redirect */}
                      <Route path="/admin" element={<RequireAuth permission={MANAGEMENT_KEYS}><AdminPage /></RequireAuth>} />
                      <Route path="/admin/:section" element={<RequireAuth permission={MANAGEMENT_KEYS}><AdminPage /></RequireAuth>} />
                      <Route path="/admin/:section/:sub" element={<RequireAuth permission={MANAGEMENT_KEYS}><AdminPage /></RequireAuth>} />
                      <Route path="/companies" element={<Navigate to="/admin/companies" replace />} />
                      <Route path="/global-smtp" element={<Navigate to="/admin/mail" replace />} />
                      <Route path="/companies/:id/smtp" element={<Navigate to="/admin/mail" replace />} />
                      <Route path="/ssl" element={<Navigate to="/admin/ssl" replace />} />
                      <Route path="/companies/:id/employees" element={<RequireAuth permission="portfolio.employees" module="employees"><EmployeesPage /></RequireAuth>} />
                      <Route path="/users" element={<RequireAuth permission={['users', 'users.groups', 'users.audit']}><UsersPage /></RequireAuth>} />

                      {/* Portfolio (each tab checks its own permission inside PortfolioPage) */}
                      <Route path="/portfolio" element={<RequireAuth permission="portfolio" module="portfolio"><PortfolioPage /></RequireAuth>} />
                      {/* a bare company link (the ticket's side panel, «עוזר קולי») lands on the company's first tab — it was a blank page (owner 2026-11-26) */}
                      <Route path="/portfolio/:id" element={<RequireAuth permission="portfolio" module="portfolio"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/home" element={<RequireAuth permission="portfolio" module="portfolio"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/procedures" element={<RequireAuth permission="portfolio.work_procedures"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/employees" element={<RequireAuth permission="portfolio.employees" module="employees"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/kb" element={<RequireAuth permission="portfolio.kb" module="kb"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/topology" element={<RequireAuth permission="portfolio.network_map" module="network_map"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/diagram" element={<RequireAuth permission="portfolio.diagram" module="diagram"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/acronis" element={<RequireAuth permission="portfolio.acronis" module="acronis"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/domains" element={<RequireAuth permission={['portfolio.domains', 'domains']} module="domain_tracking"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/firewall" element={<RequireAuth permission="portfolio.firewall" module="firewall"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/m365" element={<RequireAuth permission="portfolio.m365" module="m365"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/ad" element={<RequireAuth permission="portfolio.ad" module="ad"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/computers" element={<RequireAuth permission={['portfolio.screenconnect', 'screenconnect.view']} module="screenconnect"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/licenses" element={<RequireAuth permission={['portfolio.licenses', 'cdata.view']} module="cdata"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/service-calls" element={<RequireAuth permission={['portfolio.service_calls', 'service_calls.work']} module="service_calls"><PortfolioPage /></RequireAuth>} />
                      <Route path="/portfolio/:id/agreement" element={<RequireAuth permission={['portfolio.service_calls', 'service_calls.agreements']} module="service_calls"><PortfolioPage /></RequireAuth>} />

                      <Route path="/domains" element={<RequireAuth permission="domains" module="domain_tracking"><DomainsPage /></RequireAuth>} />
                      <Route path="/mail2priority/*" element={<RequireAuth permission="mail2priority" module="mail2priority"><Mail2PriorityPage /></RequireAuth>} />
                      <Route path="/whatsapp/*" element={<RequireAuth permission="whatsapp" module="whatsapp"><WhatsAppPage /></RequireAuth>} />
                      <Route path="/wa-relay/*" element={<RequireAuth permission="wa_relay" module="wa_relay"><WaRelayPage /></RequireAuth>} />
                      <Route path="/firewall/*" element={<RequireAuth permission="firewall" module="firewall"><FirewallPage /></RequireAuth>} />
                      <Route path="/acronis/*" element={<RequireAuth permission="acronis" module="acronis"><AcronisPage /></RequireAuth>} />
                      <Route path="/service-calls" element={<RequireAuth permission="service_calls.work" module="service_calls"><ServiceCallsPage /></RequireAuth>} />
                      <Route path="/service-calls/ticket/:docno" element={<RequireAuth permission="service_calls.work" module="service_calls"><ServiceCallPage /></RequireAuth>} />
                      <Route path="/service-calls/boards" element={<RequireAuth permission="service_calls.work" module="service_calls"><ServiceCallsBoardsPage /></RequireAuth>} />
                      <Route path="/service-calls/dashboard" element={<RequireAuth permission="service_calls.work" module="service_calls"><ServiceCallsDashboardPage /></RequireAuth>} />
                      {/* «משימות» (owner 2026-11-28): every signed-in user — a task may go to anyone; the page scopes itself */}
                      <Route path="/service-calls/tasks" element={<RequireAuth module="service_calls"><ServiceCallsTasksPage /></RequireAuth>} />
                      <Route path="/service-calls/my-day" element={<RequireAuth permission="service_calls.work" module="service_calls"><ServiceCallsMyDayPage /></RequireAuth>} />
                      <Route path="/service-calls/agreements" element={<RequireAuth permission="service_calls.agreements" module="service_calls"><ServiceCallsAgreementsPage /></RequireAuth>} />
                      <Route path="/service-calls/reports" element={<RequireAuth permission="service_calls.reports" module="service_calls"><ServiceCallsReportsPage /></RequireAuth>} />
                      <Route path="/telephony" element={<RequireAuth permission={['voice_ai.calls', 'voice_ai.settings', 'telephony.view', 'telephony.settings', 'telephony.phones', 'telephony.assign', 'telephony.template', 'telephony.restrictions', 'telephony.provision_own', 'telephony.provision_any', 'telephony.calls_own', 'telephony.calls_all']} module="telephony"><TelephonyPage /></RequireAuth>} />
                      <Route path="/voice-ai" element={<VoiceAiMoved />} />
                      <Route path="/screenconnect/*" element={<RequireAuth permission={['screenconnect.view', 'screenconnect.settings']} module="screenconnect"><ScreenConnectPage /></RequireAuth>} />
                      <Route path="/cdata/*" element={<RequireAuth permission={['cdata.view', 'cdata.settings']} module="cdata"><CdataPage /></RequireAuth>} />
                      <Route path="/m365/consent" element={<RequireAuth permission={['m365.settings', 'portfolio.m365']} level="write" module="m365"><M365ConsentPage /></RequireAuth>} />
                      <Route path="/m365/*" element={<RequireAuth permission="m365" module="m365"><M365Page /></RequireAuth>} />
                      <Route path="/domains/:id" element={<RequireAuth permission="domains" module="domain_tracking"><DomainDetailPage /></RequireAuth>} />
                      {/* KMS personal zone is open to every user; the general zone checks kms.general inside */}
                      <Route path="/documents" element={<RequireAuth permission="documents" module="documents"><DocumentsPage /></RequireAuth>} />
                      <Route path="/internal-kms" element={<RequireAuth module="internal_kms"><InternalKmsPage /></RequireAuth>} />
                      <Route path="/feedback" element={<RequireAuth superuser><FeedbackPage /></RequireAuth>} />
                    </Routes>
                    </React.Suspense>
                  </Box>
                </Box>
                <Footer />
                <FeedbackButton />
                <CallWatcher />
                <SvcAssignWatcher />
                <SvcReminderWatcher />
               </HelpGate>
              </SettingsProvider>
            </AuthProvider>
          </BrowserRouter>
        </SnackbarProvider>
      </ThemeProvider>
    </CacheProvider>
  );
}

export default App;
