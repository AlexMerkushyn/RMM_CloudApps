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
import { Alert, Box, Button, Chip, CircularProgress, Link, Paper, Tab, Tabs, Tooltip, Typography } from '@mui/material';
import { ArrowForward as BackIcon, Refresh as RefreshIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcTicketCard } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { TimeTab } from '../components/ServiceCalls/SvcTime';
import { RouteButtons, RoutePanels } from '../components/ServiceCalls/SvcRoutes';
import { TaskList } from '../components/ServiceCalls/SvcTasks';
import { SlaChip, SlaPanel } from '../components/ServiceCalls/SvcSla';
import { CallsBlock, DialButton } from '../components/ServiceCalls/SvcCalls';
import { DevicesBlock } from '../components/ServiceCalls/SvcDevices';
import { KmsButton } from '../components/ServiceCalls/SvcKnowledge';
import { IncidentBanner } from '../components/ServiceCalls/SvcIncidents';
import { FollowBar, MentionList, NoteComposer } from '../components/ServiceCalls/SvcTeam';
import { LabelsBar } from '../components/ServiceCalls/SvcLabels';
import { FileList, UploadButton } from '../components/ServiceCalls/SvcFiles';
import { INTERNAL_ACCEPT } from '../components/ServiceCalls/svcFileTypes';
import { Composer, MessageList, OutboxList, TicketActions } from '../components/ServiceCalls/SvcTicketParts';
import { dt } from '../components/ServiceCalls/svcTicketUtil';
import { AssistPanel, DraftButton } from '../components/ServiceCalls/SvcAssist';
import { NoticePanel } from '../components/ServiceCalls/SvcNotice';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { StateChip } from '../components/ServiceCalls/SvcStateChip';
import { GridField } from '../components/ServiceCalls/SvcTicketPeek';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

const Section: React.FC<{ title?: string; children: React.ReactNode; testId?: string; sx?: object }> = ({ title, children, testId, sx }) => (
    <Paper variant="outlined" sx={{ ...cardSx, p: { xs: 1.5, md: 2 }, mb: 2, ...sx }} data-testid={testId}>
        {title && <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1.25 }}>{title}</Typography>}
        {children}
    </Paper>
);

const eventNote = (data: Record<string, unknown>) => [
    'before' in data || 'after' in data ? `${String(data.before ?? '—')} ← ${String(data.after ?? '—')}` : '',
    ...['reason', 'code', 'error', 'note', 'name'].map(k => (typeof data[k] === 'string' ? (data[k] as string) : '')),
].filter(Boolean).join(' · ');

const ServiceCallPage: React.FC = () => {
    const { docno = '' } = useParams();
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [tick, setTick] = useState(0);
    const [tab, setTab] = useState('chat');
    const [full, setFull] = useState(false);
    const [draft, setDraft] = useState({ text: '', n: 0 });          // «טיוטה עם Claude» → a fresh reply box with the draft
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) { setT(r); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno, tick]);
    const reload = () => setTick(x => x + 1);
    const onCard = (c: SvcTicketCard) => setT(c);
    const send = async (fn: () => Promise<SvcTicketCard>, ok: string) => {
        try { onCard(await fn()); enqueueSnackbar(ok, { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); return false; }
    };
    const internal = t ? t.messages.filter(m => m.kind === 'internal') : [];
    const chat = t ? t.messages.filter(m => m.kind !== 'internal') : [];
    const ready = t && t.docno === docno;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-card">
            <SvcModuleNav />
            {err ? <Alert severity="error">{err}</Alert> : !ready ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <>
                <Section sx={{ p: { xs: 1.75, md: 2.5 } }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <Button component={RouterLink} to="/service-calls" size="small" color="inherit" startIcon={<BackIcon />} data-testid="svc-back" sx={{ color: 'text.secondary', mr: -0.5 }}>לתור</Button>
                        <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}>קריאה <bdi dir="ltr">{docno}</bdi></Typography>
                        {t.vip && <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, px: 0.75, height: 22, borderRadius: '6px', bgcolor: '#FFF4D6', color: '#8A5A00', fontSize: 12, fontWeight: 600 }}><StarIcon sx={{ fontSize: 14 }} />VIP</Box>}
                        <StateChip state={t.state} label={t.state_label} />
                        <Typography sx={{ fontSize: 12, color: SVC.hint }}>Priority: {t.prio_status || '—'}</Typography>
                        <SlaChip sla={t.sla} />
                        <Box sx={{ flex: 1 }} />
                        <Tooltip title="רענון"><Button size="small" color="inherit" startIcon={<RefreshIcon />} onClick={reload} sx={{ color: 'text.secondary' }}>רענון</Button></Tooltip>
                    </Box>
                    <Typography component="h2" sx={{ fontSize: 22, fontWeight: 600, mt: 1, lineHeight: 1.35 }}>{t.details || '—'}</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 0.75, fontSize: 13.5, color: 'text.secondary' }}>
                        <span>{t.company_id && t.company ? <Link component={RouterLink} to={`/portfolio/${t.company_id}`}>{t.company}</Link> : (t.company || t.cust_des || '—')}</span>
                        {(t.employee || t.contact_name) && <span>· {t.employee && t.company_id
                            ? <><Link component={RouterLink} to={`/portfolio/${t.company_id}/employees`}>{t.employee.name}</Link>{t.contact_name && t.contact_name !== t.employee.name ? ` (${t.contact_name})` : ''}</>
                            : t.contact_name}</span>}
                        {t.contact_phone && <span>· <bdi dir="ltr">{t.contact_phone}</bdi> <a href={`tel:${t.contact_phone.replace(/[^\d+]/g, '')}`} data-testid="svc-tel">התקשרות</a> <DialButton t={t} onDone={reload} /></span>}
                        <span>· נפתחה {dt(t.started_at)}</span>
                        {t.owner && <span>· מטפל: {t.owner}</span>}
                        {!t.company && <Chip size="small" label="לקוח לא מקושר" sx={{ height: 20 }} />}
                        {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" sx={{ height: 20 }} />}
                    </Box>
                </Section>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 2fr) minmax(320px, 1fr)' }, alignItems: 'start' }}>
                    <Box sx={{ minWidth: 0 }}>
                        <IncidentBanner t={t} />
                        {(t.can_work || t.outbox.length > 0) && <Section testId="svc-work">
                            <TicketActions t={t} onCard={onCard} reload={reload} extra={<>
                                {t.kms_on && t.can_work && <KmsButton t={t} onSaved={reload} />}
                                <Box sx={{ flexBasis: '100%' }}><RouteButtons t={t} onCard={onCard} /></Box>
                            </>} />
                            <OutboxList t={t} onCard={onCard} />
                        </Section>}
                        <RoutePanels t={t} reload={reload} />
                        <Paper variant="outlined" sx={{ ...cardSx, mb: 2 }}>
                            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" allowScrollButtonsMobile
                                sx={{ px: 1, borderBottom: 1, borderColor: SVC.border, position: 'sticky', top: 0, zIndex: 1, bgcolor: 'background.paper', borderRadius: '12px 12px 0 0',
                                    '& .MuiTab-root': { fontSize: 14, minHeight: 46 }, '& .Mui-selected': { fontWeight: 600 } }}>
                                <Tab value="chat" label={`התכתבות${chat.length ? ` (${chat.length})` : ''}`} />
                                <Tab value="internal" label={`פנימי${internal.length ? ` (${internal.length})` : ''}`} />
                                <Tab value="time" label="זמנים" />
                                <Tab value="timeline" label="ציר זמן" />
                            </Tabs>
                            <Box sx={{ p: { xs: 1.5, md: 2 } }}>
                                {tab === 'chat' && <Box data-testid="svc-chat">
                                    {t.mine && t.prio_active && <DraftButton t={t} onDraft={text => setDraft(d => ({ text, n: d.n + 1 }))} />}
                                    {t.mine && t.prio_active && <Composer key={draft.n} initialText={draft.text} label="תשובה ללקוח…" button="שליחה ללקוח" testid="svc-reply"
                                        confirm="לשלוח ללקוח? התשובה תתווסף לטקסט הקריאה ב-Priority, והלקוח יראה אותה."
                                        templates={t.templates} onSend={text => send(() => api.svcReply(t.docno, text), 'התשובה נשמרה ותישלח ל-Priority')} />}
                                    <MessageList items={chat} empty={t.body_read_at ? 'אין הודעות.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority — הוא ייקרא בבדיקה הבאה.'} />
                                    <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', mt: 1.5 }}>
                                        {t.full_text && <Link component="button" onClick={() => setFull(!full)} sx={{ fontSize: 13 }} data-testid="svc-full-toggle">
                                            {full ? 'הסתרת הטקסט המלא' : 'הצגת הטקסט המלא מ-Priority'}</Link>}
                                        {t.body_read_at && <Typography variant="caption" color="text.secondary">הטקסט נקרא מ-Priority {dt(t.body_read_at)}</Typography>}
                                    </Box>
                                    {full && t.full_text && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', bgcolor: SVC.elevated, p: 1.5, borderRadius: 2, mt: 1 }} data-testid="svc-full">{t.full_text}</Typography>}
                                </Box>}
                                {tab === 'internal' && <Box data-testid="svc-internal">
                                    <TaskList t={t} onCard={onCard} />
                                    <MentionList t={t} onCard={onCard} />
                                    {t.can_work && <NoteComposer t={t} onCard={onCard} />}
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1 }}>
                                        <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>קבצים פנימיים</Typography>
                                        {t.can_work && <UploadButton label="קובץ פנימי" accept={INTERNAL_ACCEPT} testId="svc-file-upload" upload={async f => onCard(await api.svcFileUpload(t.docno, f))} />}
                                    </Box>
                                    <FileList files={t.files} onChanged={reload} />
                                    <MessageList items={internal} empty="אין הערות פנימיות." />
                                </Box>}
                                {tab === 'timeline' && <Box data-testid="svc-timeline">
                                    {t.events.map((e, i) => (
                                        <Box key={i} sx={{ display: 'flex', gap: 1.5 }}>
                                            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', pt: 0.75 }}>
                                                <Box sx={{ width: 9, height: 9, borderRadius: '50%', bgcolor: 'primary.main', flexShrink: 0 }} />
                                                {i < t.events.length - 1 && <Box sx={{ width: '1px', flex: 1, bgcolor: SVC.border, my: 0.5 }} />}
                                            </Box>
                                            <Box sx={{ pb: 1.5, minWidth: 0 }}>
                                                <Typography sx={{ fontSize: 13.5 }}>{e.text}</Typography>
                                                <Typography sx={{ fontSize: 12, color: SVC.hint }}>{dt(e.at)}{eventNote(e.data) ? ` · ${eventNote(e.data)}` : ''}</Typography>
                                            </Box>
                                        </Box>
                                    ))}
                                </Box>}
                                {tab === 'time' && <TimeTab t={t} onCard={c => { onCard(c); window.dispatchEvent(new Event('svc-timer')); }} />}
                            </Box>
                        </Paper>
                    </Box>
                    <Box sx={{ minWidth: 0 }}>
                        <Section title="פרטי הקריאה" testId="svc-details">
                            <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5 }}>
                                <GridField label="מספר לקוח" value={t.custname && <bdi dir="ltr">{t.custname}</bdi>} />
                                <GridField label="נפתחה" value={dt(t.started_at)} />
                                <GridField label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{t.technician_user ? ` (${t.technician_user})` : ''}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
                                <GridField label="סטטוס עודכן" value={dt(t.prio_status_at)} />
                                <GridField label="סוג שירות" value={t.service_type} />
                                <GridField label="חוזה ב-Priority" value={t.contract_no && <bdi dir="ltr">{t.contract_no}</bdi>} />
                                <GridField label="מספר סידורי" value={t.serial_no && <bdi dir="ltr">{t.serial_no}</bdi>} />
                            </Box>
                        </Section>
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
