/**
 * The shared header of every «קריאות שירות» page (redesign 2026-11-22): the module's name, how fresh the copy from Priority is, «בעבודה עכשיו», the TV
 * screen and the settings gear, and one row of tabs instead of the buttons each page had. A page passes only its own extras (`actions`).
 * The tabs keep the old link test ids (svc-myday-link …), so the e2e and the help keep working.
 */
import React from 'react';
import { Link as RouterLink, useLocation } from 'react-router-dom';
import { Box, Button, IconButton, Tab, Tabs, Tooltip, Typography } from '@mui/material';
import { Settings as SettingsIcon, Tv as TvIcon } from '@mui/icons-material';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { TeamPresenceButton } from './SvcPresence';
import { ago } from './svcTicketUtil';
import { SVC } from './svcStyle';

const TABS: { to: string; label: string; testid: string; perm?: string; hint: string }[] = [
    { to: '/service-calls', label: 'תור הקריאות', testid: 'svc-queue-link', hint: 'הקריאות מ-Priority בתור אחד — לקיחה, סינון ופעולות על כמה קריאות' },
    { to: '/service-calls/my-day', label: 'היום שלי', testid: 'svc-myday-link', hint: 'היום שלך: העברות שממתינות לך, הזמן שנרשם, הקריאות, המשימות והיציאות שלך' },
    { to: '/service-calls/dashboard', label: 'לוח המנהל', testid: 'svc-dashboard-link', hint: 'תמונת מצב של הצוות והתור: המנהל התורן, נוכחות, עומס, חריגות ותקלות כלליות' },
    { to: '/service-calls/boards', label: 'יציאות, מעבדה והצעות', testid: 'svc-boards-link', hint: 'הלוחות של הגעה ללקוח, מכשירים במעבדה והצעות מחיר' },
    { to: '/service-calls/agreements', label: 'הסכמי שירות', testid: 'svc-agreements-link', perm: 'service_calls.agreements', hint: 'הסכמי השירות והתוכניות — מהם באים יעדי ה-SLA של כל חברה' },
    { to: '/service-calls/reports', label: 'דוחות', testid: 'svc-reports-link', perm: 'service_calls.reports', hint: 'דוחות על הקריאות, מהעותק של הפורטל' },
];

export const SvcModuleNav: React.FC<{ sync?: { synced_at: string | null; sync_ok: boolean | null } | null; actions?: React.ReactNode }> = ({ sync, actions }) => {
    const { user } = useAuth();
    const { pathname } = useLocation();
    const tabs = TABS.filter(x => !x.perm || checkPermission(user, x.perm, 'read'));
    const current = tabs.slice().reverse().find(x => x.to !== '/service-calls' && pathname.startsWith(x.to))?.to || '/service-calls';
    const canSettings = checkPermission(user, 'service_calls.settings', 'read');
    const canWork = checkPermission(user, 'service_calls.work', 'read');
    const canTv = checkPermission(user, 'service_calls.tv', 'read') || canWork;
    return (
        <Box sx={{ mx: { xs: -1.5, md: -3 }, mt: { xs: -1.5, md: -3 }, mb: 2, px: { xs: 1.5, md: 3 }, pt: 1.75, bgcolor: 'background.paper', borderBottom: 1, borderColor: SVC.border }}
            data-testid="svc-nav">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                <Typography component="h1" sx={{ fontSize: 22, fontWeight: 700 }}>קריאות שירות</Typography>
                {sync && (
                    <Tooltip describeChild title={sync.sync_ok === false ? 'הקריאה האחרונה של הקריאות מ-Priority נכשלה — מה שמוצג אולי לא עדכני' : 'מתי הפורטל קרא לאחרונה את הקריאות מ-Priority (בשעות העבודה — פעם בדקה)'}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }} data-testid="svc-freshness">
                        <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: sync.sync_ok === false ? 'error.main' : 'success.main' }} />
                        <Typography sx={{ fontSize: 12.5, color: sync.sync_ok === false ? 'error.dark' : 'text.secondary' }}>
                            {sync.sync_ok === false ? 'הסנכרון האחרון נכשל' : `עודכן מ-Priority ${ago(sync.synced_at)}`}
                        </Typography>
                    </Box>
                    </Tooltip>
                )}
                <Box sx={{ flex: 1 }} />
                {canWork && <TeamPresenceButton />}
                {actions}
                {canTv && <Tooltip describeChild title="מסך טלוויזיה — תמונת מצב של התור למסך במשרד, נפתח בלשונית חדשה (בלי פרטי אנשי קשר)">
                    <Button component={RouterLink} to="/service-calls/tv" target="_blank" size="small" color="inherit" startIcon={<TvIcon />}>מסך טלוויזיה</Button>
                </Tooltip>}
                {canSettings && <Tooltip describeChild title="הגדרות המודול — ב«ניהול» ← «מודולים ואינטגרציות» ← «קריאות שירות»"><IconButton component={RouterLink} to="/admin/modules/service_calls" size="small" aria-label="הגדרות" data-testid="module-settings-link"><SettingsIcon fontSize="small" /></IconButton></Tooltip>}
            </Box>
            <Tabs value={current} variant="scrollable" allowScrollButtonsMobile sx={{
                minHeight: 40, mt: 0.5,
                '& .MuiTab-root': { minHeight: 40, px: 1.5, fontSize: 14, color: '#546E7A', fontWeight: 500 },
                '& .MuiTab-root.Mui-selected': { color: 'primary.dark', fontWeight: 600 },
                '& .MuiTabs-indicator': { height: 2, bgcolor: 'primary.main' },
            }}>
                {tabs.map(x => <Tab key={x.to} value={x.to} label={<Tooltip describeChild title={x.hint}><span>{x.label}</span></Tooltip>} component={RouterLink} to={x.to} data-testid={x.testid} />)}
            </Tabs>
        </Box>
    );
};
