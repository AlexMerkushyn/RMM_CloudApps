/**
 * «קריאות שירות» — the ticket page (/service-calls/ticket/:docno, CONCEPT.md §9 / §11; owner 2026-11-21: the side card in the queue is
 * a summary, the work is done here). Redesign 2026-11-22 after the owner's Claude Design handoff «Service Calls v2»: the header (number,
 * VIP, state, Priority status, SLA, subject and a meta line); the main column — the work zone (main buttons, «⋯ עוד» for the rest, one
 * status line of the writes to Priority), the special routes and the tabs (correspondence with the full text under it, internal, times,
 * timeline); the side column — the details, labels / «מועד יעד», followers, SLA, «עדכון ללקוח», Claude, calls, devices.
 * Everything comes from GET /service-calls/tickets/{docno} — the same card the server checks for every action.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink, useParams } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, Paper, Typography } from '@mui/material';
import { ArrowForward as BackIcon, Refresh as RefreshIcon } from '@mui/icons-material';
import { api } from '../api/client';
import type { SvcTicketCard } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { RoutePanels } from '../components/ServiceCalls/SvcRoutes';
import { SlaPanel } from '../components/ServiceCalls/SvcSla';
import { CallsBlock } from '../components/ServiceCalls/SvcCalls';
import { DevicesBlock } from '../components/ServiceCalls/SvcDevices';
import { FollowBar } from '../components/ServiceCalls/SvcTeam';
import { LabelsBar } from '../components/ServiceCalls/SvcLabels';
import { AssistPanel } from '../components/ServiceCalls/SvcAssist';
import { NoticePanel } from '../components/ServiceCalls/SvcNotice';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { TicketBadges, TicketDetailsGrid, TicketMeta, TicketTabs, TicketWork } from '../components/ServiceCalls/SvcTicketView';
import { cardSx } from '../components/ServiceCalls/svcStyle';

const Section: React.FC<{ title?: string; children: React.ReactNode; testId?: string; sx?: object }> = ({ title, children, testId, sx }) => (
    <Paper variant="outlined" sx={{ ...cardSx, p: { xs: 1.5, md: 2 }, mb: 2, ...sx }} data-testid={testId}>
        {title && <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1.25 }}>{title}</Typography>}
        {children}
    </Paper>
);

const ServiceCallPage: React.FC = () => {
    const { docno = '' } = useParams();
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [tick, setTick] = useState(0);
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) { setT(r); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno, tick]);
    const reload = () => setTick(x => x + 1);
    const onCard = (c: SvcTicketCard) => setT(c);
    const ready = t && t.docno === docno;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-card">
            <SvcModuleNav />
            {err ? <Alert severity="error">{err}</Alert> : !ready ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <>
                <Section sx={{ p: { xs: 1.75, md: 2.5 } }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <Button component={RouterLink} to="/service-calls" size="small" color="inherit" startIcon={<BackIcon />} data-testid="svc-back" sx={{ color: 'text.secondary', mr: -0.5 }}>לתור</Button>
                        <TicketBadges t={t} sla prefix="קריאה " />
                        <Box sx={{ flex: 1 }} />
                        <Button size="small" color="inherit" startIcon={<RefreshIcon />} onClick={reload} sx={{ color: 'text.secondary' }}>רענון</Button>
                    </Box>
                    <Typography component="h2" sx={{ fontSize: 22, fontWeight: 600, mt: 1, lineHeight: 1.35 }}>{t.details || '—'}</Typography>
                    <TicketMeta t={t} onReload={reload} full />
                </Section>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 2fr) minmax(320px, 1fr)' }, alignItems: 'start' }}>
                    <Box sx={{ minWidth: 0 }}>
                        {(t.can_work || t.outbox.length > 0 || t.incident) && <Section testId="svc-work"><TicketWork t={t} onCard={onCard} reload={reload} /></Section>}
                        <RoutePanels t={t} reload={reload} />
                        <Paper variant="outlined" sx={{ ...cardSx, mb: 2, overflow: 'clip' }}>
                            <TicketTabs t={t} onCard={onCard} reload={reload} />
                        </Paper>
                    </Box>
                    <Box sx={{ minWidth: 0 }}>
                        <Section title="פרטי הקריאה" testId="svc-details"><TicketDetailsGrid t={t} /></Section>
                        <Section title="תוויות ומעקב">
                            <LabelsBar t={t} canWrite={canWrite} onCard={onCard} />
                            <FollowBar t={t} onCard={onCard} />
                        </Section>
                        <SlaPanel t={t} onCard={onCard} />
                        <NoticePanel t={t} onCard={onCard} />
                        <AssistPanel t={t} />
                        <CallsBlock t={t} onCard={onCard} />
                        <DevicesBlock t={t} onCard={onCard} />
                    </Box>
                </Box>
            </>}
        </Box>
    );
};

export default ServiceCallPage;
