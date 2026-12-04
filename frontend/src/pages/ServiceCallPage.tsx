/**
 * «קריאות שירות» — the ticket page (/service-calls/ticket/:docno, CONCEPT.md §9 / §11; owner 2026-11-21: the side card in the queue is
 * a summary, the work is done here). Redesign 2026-11-22 after the owner's Claude Design handoff «Service Calls v2»: the header (number,
 * VIP, state, Priority status, SLA, subject and a meta line); the main column — the work zone (main buttons, «⋯ עוד» for the rest, one
 * status line of the writes to Priority), the special routes and the tabs (correspondence with the full text under it, internal, times,
 * timeline); the side column — the details, labels / «מועד יעד», followers, SLA, «עדכון ללקוח», Claude, calls, devices.
 * Everything comes from GET /service-calls/tickets/{docno} — the same card the server checks for every action; it reads itself again
 * (`useSvcTicket`, owner 2026-11-23) and «רענון מ-Priority» reads the ticket from Priority now.
 * Owner 2026-11-24 («Service Calls v3»): the Priority status is in «פרטי הקריאה»; devices and calls are the tab «קשור»; one writing box
 * («תשובה ללקוח» / «הערה פנימית», `TicketComposer`) under the tabs — the same as at the bottom of the side panel.
 * Owner 2026-11-28: every phone of the contact and «נהלי החברה» in the meta line; «המחשב של …» (ScreenConnect details) in the side column.
 */
import React from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, Paper, Typography } from '@mui/material';
import { ArrowForward as BackIcon, Refresh as RefreshIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { RoutePanels } from '../components/ServiceCalls/SvcRoutes';
import { SlaPanel } from '../components/ServiceCalls/SvcSla';
import { FollowBar } from '../components/ServiceCalls/SvcTeam';
import { LabelsBar } from '../components/ServiceCalls/SvcLabels';
import { AssistPanel } from '../components/ServiceCalls/SvcAssist';
import { NoticePanel } from '../components/ServiceCalls/SvcNotice';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { PriorityRefreshButton, TicketBadges, TicketDetailsGrid, TicketMeta, TicketTabs, TicketWork } from '../components/ServiceCalls/SvcTicketView';
import { CalendarReminder, CopyTicketLink } from '../components/ServiceCalls/SvcTicketShare';
import { useSvcTicket, useTabAndMode } from '../components/ServiceCalls/useSvcTicket';
import { TicketComposer } from '../components/ServiceCalls/SvcComposer';
import { ContactComputers } from '../components/ServiceCalls/SvcDevices';
import { cardSx } from '../components/ServiceCalls/svcStyle';

const Section: React.FC<{ title?: string; children: React.ReactNode; testId?: string; sx?: object }> = ({ title, children, testId, sx }) => (
    <Paper variant="outlined" sx={{ ...cardSx, p: { xs: 1.5, md: 2 }, mb: 2, ...sx }} data-testid={testId}>
        {title && <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1.25 }}>{title}</Typography>}
        {children}
    </Paper>
);

/** Where «חזרה» goes (owner 2026-11-25: back to where the person was — «היום שלי», the boards, the queue…, never always the queue).
 *  The side panel's «דף מלא» sends `state.from` (the page with its `?t=`); any other way in — the browser's history; a link opened
 *  from outside — the queue. */
const BACK_LABEL: [RegExp, string][] = [
    [/^\/service-calls\/my-day/, 'להיום שלי'], [/^\/service-calls\/boards/, 'ליציאות, מעבדה והצעות'], [/^\/service-calls\/dashboard/, 'ללוח המנהל'],
    [/^\/service-calls\/reports/, 'לדוחות'], [/^\/service-calls\/agreements/, 'להסכמי שירות'], [/^\/service-calls\/?(\?|$)/, 'לתור'],
];
const backLabel = (from: string | undefined): string => (from && BACK_LABEL.find(([re]) => re.test(from))?.[1]) || 'חזרה';

const useBack = (): [string, () => void] => {
    const location = useLocation();
    const navigate = useNavigate();
    const from = (location.state as { from?: string } | null)?.from;
    const inApp = ((window.history.state as { idx?: number } | null)?.idx ?? 0) > 0;
    const go = () => { if (from) navigate(from); else if (inApp) navigate(-1); else navigate('/service-calls'); };
    return [from ? backLabel(from) : inApp ? 'חזרה' : 'לתור', go];
};

const ServiceCallPage: React.FC = () => {
    const { docno = '' } = useParams();
    const [backText, goBack] = useBack();
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const { t, err, reload, onCard, fast } = useSvcTicket(docno);       // reads itself again (owner 2026-11-23)
    const tm = useTabAndMode(docno);
    const ready = t && t.docno === docno;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-card">
            <SvcModuleNav />
            {err ? <Alert severity="error">{err}</Alert> : !ready ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <>
                <Section sx={{ p: { xs: 1.75, md: 2.5 } }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <Button onClick={goBack} size="small" color="inherit" startIcon={<BackIcon />} data-testid="svc-back" sx={{ color: 'text.secondary', mr: -0.5 }}>{backText}</Button>
                        <TicketBadges t={t} sla prefix="קריאה " />
                        <Box sx={{ flex: 1 }} />
                        <Button size="small" color="inherit" startIcon={<RefreshIcon />} onClick={reload} sx={{ color: 'text.secondary' }}>רענון</Button>
                        <PriorityRefreshButton docno={t.docno} onQueued={fast} />
                        <CopyTicketLink docno={t.docno} />
                        <CalendarReminder t={t} />
                    </Box>
                    <Typography component="h2" sx={{ fontSize: 22, fontWeight: 600, mt: 1, lineHeight: 1.35 }}>{t.details || '—'}</Typography>
                    <TicketMeta t={t} onReload={reload} full />
                </Section>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 2fr) minmax(320px, 1fr)' }, alignItems: 'start' }}>
                    <Box sx={{ minWidth: 0 }}>
                        {(t.can_work || t.outbox.length > 0 || t.incident) && <Section testId="svc-work"><TicketWork t={t} onCard={onCard} reload={reload} /></Section>}
                        <RoutePanels t={t} reload={reload} />
                        <Paper variant="outlined" sx={{ ...cardSx, mb: 2, overflow: 'clip' }}>
                            <TicketTabs t={t} onCard={onCard} reload={reload} tab={tm.tab} onTab={tm.onTab} />
                            {t.can_work && <Box sx={{ px: { xs: 1.5, md: 2 }, pb: 2 }}><TicketComposer key={t.docno} t={t} mode={tm.mode} onMode={tm.onMode} onCard={onCard} onSent={tm.onSent} /></Box>}
                        </Paper>
                    </Box>
                    <Box sx={{ minWidth: 0 }}>
                        <Section title="פרטי הקריאה" testId="svc-details"><TicketDetailsGrid t={t} /></Section>
                        <ContactComputers t={t} sx={cardSx} onReload={reload} />
                        <Section title="תוויות ומעקב">
                            <LabelsBar t={t} canWrite={canWrite} onCard={onCard} />
                            <FollowBar t={t} onCard={onCard} />
                        </Section>
                        <SlaPanel t={t} onCard={onCard} />
                        <NoticePanel t={t} onCard={onCard} />
                        <AssistPanel t={t} />
                    </Box>
                </Box>
            </>}
        </Box>
    );
};

export default ServiceCallPage;
