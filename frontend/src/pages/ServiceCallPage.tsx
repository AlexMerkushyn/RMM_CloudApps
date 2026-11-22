/**
 * «קריאות שירות» — the ticket page (/service-calls/ticket/:docno, CONCEPT.md §9 / §11; owner 2026-11-21: the side card in the queue is
 * a summary, the work is done here). Main column: the actions, the special routes and the tabs (correspondence, internal work, times,
 * timeline, full text). Side column: the details, labels / «מועד יעד», followers, SLA, calls, devices, the writes to Priority.
 * Everything comes from GET /service-calls/tickets/{docno} — the same card the server checks for every action.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink, useParams } from 'react-router-dom';
import { Alert, Box, Button, Chip, CircularProgress, Paper, Tab, Tabs, Typography } from '@mui/material';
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
import { Composer, Field, MessageList, OutboxList, TicketActions } from '../components/ServiceCalls/SvcTicketParts';
import { STATE_COLOR, dt } from '../components/ServiceCalls/svcTicketUtil';
import { AssistPanel, DraftButton } from '../components/ServiceCalls/SvcAssist';
import { NoticePanel } from '../components/ServiceCalls/SvcNotice';

const Section: React.FC<{ title?: string; children: React.ReactNode; testId?: string }> = ({ title, children, testId }) => (
    <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 1.5, md: 2 }, mb: 2 }} data-testid={testId}>
        {title && <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>{title}</Typography>}
        {children}
    </Paper>
);

const ServiceCallPage: React.FC = () => {
    const { docno = '' } = useParams();
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [tick, setTick] = useState(0);
    const [tab, setTab] = useState('chat');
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
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-card">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                <Button component={RouterLink} to="/service-calls" size="small" startIcon={<BackIcon />} data-testid="svc-back">לתור</Button>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>קריאה <bdi dir="ltr">{docno}</bdi></Typography>
                <Button size="small" color="inherit" startIcon={<RefreshIcon />} onClick={reload}>רענון</Button>
            </Box>
            {err ? <Alert severity="error">{err}</Alert> : !t || t.docno !== docno ? <Box textAlign="center" py={6}><CircularProgress /></Box> : <>
                <Section>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                        <Chip size="small" color={STATE_COLOR[t.state] || 'default'} label={t.state_label} />
                        <Chip size="small" variant="outlined" label={`Priority: ${t.prio_status || '—'}`} />
                        {t.vip && <Chip size="small" color="warning" icon={<StarIcon />} label="VIP" />}
                        {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" />}
                        {t.owner && <Chip size="small" variant="outlined" label={`אצל ${t.owner}`} />}
                        <SlaChip sla={t.sla} />
                    </Box>
                    <Typography variant="h6" fontWeight={600} sx={{ mb: 0.5 }}>{t.details || '—'}</Typography>
                    <Typography variant="body2" color="text.secondary">{[t.company || t.cust_des, t.contact_name, `נפתחה ${dt(t.started_at)}`].filter(Boolean).join(' · ')}</Typography>
                </Section>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 2fr) minmax(320px, 1fr)' }, alignItems: 'start' }}>
                    <Box sx={{ minWidth: 0 }}>
                        <IncidentBanner t={t} />
                        <TicketActions t={t} onCard={onCard} reload={reload} />
                        <RouteButtons t={t} onCard={onCard} />
                        <RoutePanels t={t} reload={reload} />
                        <Section>
                            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" allowScrollButtonsMobile sx={{ mb: 1.5, borderBottom: 1, borderColor: 'divider' }}>
                                <Tab value="chat" label="התכתבות עם הלקוח" />
                                <Tab value="internal" label={`עבודה פנימית${internal.length ? ` (${internal.length})` : ''}`} />
                                <Tab value="time" label="זמנים" />
                                <Tab value="timeline" label="ציר זמן" />
                                <Tab value="full" label="טקסט מלא" />
                            </Tabs>
                            {tab === 'chat' && <Box data-testid="svc-chat">
                                {t.mine && t.prio_active && <DraftButton t={t} onDraft={text => setDraft(d => ({ text, n: d.n + 1 }))} />}
                                {t.mine && t.prio_active && <Composer key={draft.n} initialText={draft.text} label="תשובה ללקוח" button="שליחה ללקוח" testid="svc-reply"
                                    confirm="לשלוח ללקוח? התשובה תתווסף לטקסט הקריאה ב-Priority, והלקוח יראה אותה."
                                    templates={t.templates} onSend={text => send(() => api.svcReply(t.docno, text), 'התשובה נשמרה ותישלח ל-Priority')} />}
                                <MessageList items={t.messages.filter(m => m.kind !== 'internal')} empty={t.body_read_at ? 'אין הודעות.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority — הוא ייקרא בבדיקה הבאה.'} />
                                {t.body_read_at && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>הטקסט נקרא מ-Priority {dt(t.body_read_at)}</Typography>}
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
                            {tab === 'timeline' && t.events.map((e, i) => (
                                <Box key={i} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                                    <Typography variant="body2" fontWeight={500}>{e.text}</Typography>
                                    <Typography variant="caption" color="text.secondary">
                                        {dt(e.at)}{'before' in e.data || 'after' in e.data ? ` · ${String(e.data.before ?? '—')} ← ${String(e.data.after ?? '—')}` : ''}
                                        {typeof e.data.reason === 'string' ? ` · ${e.data.reason}` : ''}{typeof e.data.code === 'string' ? ` · ${e.data.code}` : ''}
                                        {typeof e.data.error === 'string' ? ` · ${e.data.error}` : ''}{typeof e.data.note === 'string' ? ` · ${e.data.note}` : ''}
                                        {typeof e.data.name === 'string' ? ` · ${e.data.name}` : ''}
                                    </Typography>
                                </Box>
                            ))}
                            {tab === 'time' && <TimeTab t={t} onCard={c => { onCard(c); window.dispatchEvent(new Event('svc-timer')); }} />}
                            {tab === 'full' && (t.full_text
                                ? <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', bgcolor: 'action.hover', p: 1.5, borderRadius: 2 }} data-testid="svc-full">{t.full_text}</Typography>
                                : <Typography variant="body2" color="text.secondary">הטקסט עוד לא נקרא מ-Priority.</Typography>)}
                        </Section>
                    </Box>
                    <Box sx={{ minWidth: 0 }}>
                        <Section title="פרטים" testId="svc-details">
                            <Field label="לקוח" value={t.company || <>{t.cust_des} <Chip size="small" variant="outlined" label="לקוח לא מקושר" /></>} />
                            <Field label="מספר לקוח" value={<bdi dir="ltr">{t.custname}</bdi>} />
                            <Field label="איש קשר" value={t.employee && t.company_id
                                ? <><RouterLink to={`/portfolio/${t.company_id}/employees`}>{t.employee.name}</RouterLink>{t.contact_name && t.contact_name !== t.employee.name ? ` (${t.contact_name})` : ''}</>
                                : t.contact_name} />
                            <Field label="טלפון" value={t.contact_phone && <><bdi dir="ltr">{t.contact_phone}</bdi>{' '}<a href={`tel:${t.contact_phone.replace(/[^\d+]/g, '')}`} data-testid="svc-tel">התקשרות</a>{' '}<DialButton t={t} onDone={reload} /></>} />
                            <Field label="נפתחה" value={dt(t.started_at)} />
                            <Field label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{t.technician_user ? ` (${t.technician_user})` : ''}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
                            <Field label="סטטוס עודכן" value={dt(t.prio_status_at)} />
                            <Field label="סוג שירות" value={t.service_type} />
                            <Field label="חוזה ב-Priority" value={t.contract_no && <bdi dir="ltr">{t.contract_no}</bdi>} />
                            <Field label="מספר סידורי" value={t.serial_no && <bdi dir="ltr">{t.serial_no}</bdi>} />
                        </Section>
                        <Section title="תוויות ומעקב">
                            <LabelsBar t={t} canWrite={canWrite} onCard={onCard} />
                            <FollowBar t={t} onCard={onCard} />
                        </Section>
                        <NoticePanel t={t} onCard={onCard} />
                        <AssistPanel t={t} />
                        <SlaPanel t={t} onCard={onCard} />
                        <CallsBlock t={t} onCard={onCard} />
                        <DevicesBlock t={t} onCard={onCard} />
                        {t.kms_on && t.can_work && <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 1 }}><KmsButton t={t} onSaved={reload} /></Box>}
                        <OutboxList t={t} onCard={onCard} />
                    </Box>
                </Box>
            </>}
        </Box>
    );
};

export default ServiceCallPage;
