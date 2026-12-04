/**
 * The parts of a ticket shared by the ticket page (pages/ServiceCallPage.tsx) and the queue's side panel (SvcTicketPeek.tsx) —
 * redesign 2026-11-22 after the owner's «Service Calls v2» handoff, and 2026-11-24 after «Service Calls v3» (design_handoff_service_calls/
 * README.md): fewer hover hints, the Priority status moved from the header to «פרטי הקריאה», the work zone with the route card and «עוד» as
 * a menu, the tabs «התכתבות» / «פנימי» / «קשור» / «זמנים» / «ציר זמן» without their own writing boxes (one `TicketComposer` for both).
 * Everything acts through the same API and the same server checks as before.
 * Owner 2026-11-28: the page's meta line shows every phone of the contact and «נהלי החברה» (hover → the procedures by level); the side
 * panel has the tab «נהלי חברה» after «זמנים» (`procTab`).
 */
import React, { useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, Dialog, DialogContent, DialogTitle, IconButton, Link, Tab, Tabs, Tooltip, Typography } from '@mui/material';
import { Close as CloseIcon, Star as StarIcon, Sync as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { TimeTab } from './SvcTime';
import { RouteCard, RoutePanels } from './SvcRoutes';
import { TaskList } from './SvcTasks';
import { SlaChip } from './SvcSla';
import { CallsBlock, DialButton } from './SvcCalls';
import { ContactMachines, DevicesBlock } from './SvcDevices';
import { ProceduresLink, ProceduresTab } from './SvcProcedures';
import { IncidentBanner } from './SvcIncidents';
import { MentionList } from './SvcTeam';
import { NoticePanel } from './SvcNotice';
import { AssistPanel } from './SvcAssist';
import { FileList, PrioFileList, UploadButton } from './SvcFiles';
import { INTERNAL_ACCEPT } from './svcFileTypes';
import { MessageList, OutboxList, PrioOpenNote } from './SvcTicketParts';
import { UrgencyChip } from './SvcUrgency';
import { TicketActions } from './SvcTicketActions';
import { StateChip, WaitReturnedMark } from './SvcStateChip';
import { dt } from './svcTicketUtil';
import type { TicketTab } from './useSvcTicket';
import { SVC } from './svcStyle';

/** a label over a value */
export const GridField: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ minWidth: 0 }}>
        <Typography sx={{ fontSize: 12, color: SVC.hint }}>{label}</Typography>
        <Typography component="div" sx={{ fontSize: 13.5, wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

const eventNote = (data: Record<string, unknown>) => [
    'before' in data || 'after' in data ? `${String(data.before ?? '—')} ← ${String(data.after ?? '—')}` : '',
    ...['reason', 'code', 'error', 'note', 'name'].map(k => (typeof data[k] === 'string' ? (data[k] as string) : '')),
    typeof data.dup_of === 'string' ? `כפולה של ${data.dup_of}` : '',
].filter(Boolean).join(' · ');

/** why a ticket is VIP (svc_tickets.vip_source) */
const VIP_WHY: Record<string, string> = { priority: 'סומנה VIP ב-Priority', company: 'לחברה הסכם שירות VIP', contact: 'איש הקשר מסומן VIP ב«עובדים»' };

/** number, VIP and state (and SLA on the page); the Priority status is a field of «פרטי הקריאה» (owner 2026-11-24) */
export const TicketBadges: React.FC<{ t: SvcTicketCard; sla?: boolean; prefix?: string }> = ({ t, sla, prefix }) => (
    <>
        <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}>{prefix}<bdi dir="ltr">{t.docno}</bdi></Typography>
        {t.vip && <Tooltip describeChild title={`קריאת VIP — תמיד ראשונה בתור${VIP_WHY[t.vip_source || ''] ? ` · ${VIP_WHY[t.vip_source || '']}` : ''}`}>
            <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, px: 0.75, height: 22, borderRadius: '6px', bgcolor: '#FFF4D6', color: '#8A5A00', fontSize: 12, fontWeight: 600 }}><StarIcon sx={{ fontSize: 14 }} />VIP</Box>
        </Tooltip>}
        <StateChip state={t.state} label={t.state_label} />
        <WaitReturnedMark mark={t.wait_returned} />
        {sla && <SlaChip sla={t.sla} />}
    </>
);

/** «רענון מ-Priority» (owner 2026-11-23): reads this one ticket from Priority now — the API only queues it (2 paid calls, at most once a
 *  minute per ticket); the card then reads itself every few seconds (`useSvcTicket.fast`). `icon` — the side panel's 32px icon button. */
export const PriorityRefreshButton: React.FC<{ docno: string; onQueued: () => void; icon?: boolean }> = ({ docno, onQueued, icon }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const go = async () => {
        setBusy(true);
        try { await api.svcRefresh(docno); enqueueSnackbar('הקריאה נקראת מ-Priority — הכרטיס יתעדכן בעוד כמה שניות', { variant: 'info' }); onQueued(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הרענון נכשל'), { variant: 'warning' }); }
        finally { setBusy(false); }
    };
    return icon
        ? <Tooltip title="רענון מ-Priority — קורא את הקריאה מ-Priority עכשיו (פעם בדקה לכל היותר)">
            <span><IconButton aria-label="רענון מ-Priority" disabled={busy} onClick={go} data-testid="svc-prio-refresh" sx={{ width: 32, height: 32 }}><SyncIcon sx={{ fontSize: 19 }} /></IconButton></span>
        </Tooltip>
        : <Button size="small" variant="outlined" color="inherit" disabled={busy} startIcon={<SyncIcon sx={{ fontSize: 16 }} />} data-testid="svc-prio-refresh"
            sx={{ height: 30, color: 'text.secondary' }} onClick={go}>רענון מ-Priority</Button>;
};

/** customer (link to the file), contact (link to «עובדים»), phone + «התקשרות» (asks the number / my device — DialButton), opened, owner */
export const TicketMeta: React.FC<{ t: SvcTicketCard; onReload: () => void; full?: boolean }> = ({ t, onReload, full }) => (
    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 0.5, fontSize: 13.5, color: 'text.secondary' }}>
        {t.urgency && <span><UrgencyChip docno={t.docno} u={t.urgency} can={!!t.can_urgency} onChanged={onReload} /></span>}
        <span>{t.company_id && t.company
            ? <Link component={RouterLink} to={`/portfolio/${t.company_id}`} data-testid="svc-company-link">{t.company}</Link>
            : (t.company || t.cust_des || '—')}</span>
        {(t.employee || t.contact_name) && <span>· {t.employee && t.company_id
            ? <><Link component={RouterLink} to={`/portfolio/${t.company_id}/employees?emp=${t.employee.id}`} data-testid="svc-contact-employee">{t.employee.name}</Link>{t.contact_name && t.contact_name !== t.employee.name ? ` (${t.contact_name})` : ''}</>
            : t.contact_name}</span>}
        {full && !!t.contact_phones?.length && <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }} data-testid="svc-contact-phones">·
            {t.contact_phones.map((p, i) => <Box component="span" key={p.which} sx={{ display: 'inline-flex', alignItems: 'baseline', gap: 0.5 }} data-testid="svc-contact-phone-item">
                {i > 0 && <Box component="span" sx={{ color: SVC.hint }}>|</Box>}
                <bdi dir="ltr" data-testid={i === 0 ? 'svc-contact-phone' : undefined}>{p.number}</bdi>
                <Box component="span" sx={{ fontSize: 12, color: SVC.hint }}>{p.label.replace(' (עובדים)', '')}</Box>
            </Box>)}
            <DialButton t={t} onDone={onReload} round /> <ContactMachines t={t} /></Box>}
        {!(full && t.contact_phones?.length) && (t.contact_mobile || t.contact_phone) && <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>· <Tooltip describeChild title={t.contact_mobile ? 'נייד של איש הקשר (מ«עובדים»)' + (t.contact_phone && t.contact_phone !== t.contact_mobile ? ` · בקריאה: ${t.contact_phone}` : '') : 'הטלפון שבקריאה ב-Priority'}>
            <bdi dir="ltr" data-testid="svc-contact-phone">{t.contact_mobile || t.contact_phone}</bdi></Tooltip> <DialButton t={t} onDone={onReload} round /> <ContactMachines t={t} /></Box>}
        {!(t.contact_mobile || t.contact_phone) && !(full && t.contact_phones?.length) && !!t.devices?.employee?.length && <span>· <ContactMachines t={t} /></span>}
        {full && t.procedures_access !== 'no_right' && <span>· <ProceduresLink t={t} /></span>}
        {full && <span>· נפתחה {dt(t.started_at)}</span>}
        {full && t.owner && <span>· מטפל: {t.owner}{t.helpers?.length ? ` + ${t.helpers.map(x => x.name).join(', ')}` : ''}</span>}
        {!t.company && <Tooltip describeChild title="הלקוח ב-Priority לא מקושר לחברה בפורטל («מספר לקוח ב-Priority» ב«דף הבית» שלה)">
            <Chip size="small" label="לקוח לא מקושר" sx={{ height: 20 }} /></Tooltip>}
        {!t.prio_active && <Tooltip describeChild title="הקריאה נסגרה או בוטלה ב-Priority — אין עליה פעולות עבודה בפורטל">
            <Chip size="small" label="לא פעילה ב-Priority" sx={{ height: 20 }} /></Tooltip>}
    </Box>
);

/** a dialog around one of the blocks the side panel opens from «עוד» */
const BlockDialog: React.FC<{ open: boolean; title: string; onClose: () => void; children: React.ReactNode }> = ({ open, title, onClose, children }) => (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" slotProps={{ paper: { sx: { borderRadius: '12px' } } }}>
        <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1, fontSize: 17, fontWeight: 600 }}>
            <Box sx={{ flex: 1 }}>{title}</Box>
            <IconButton size="small" aria-label="סגירה" onClick={onClose}><CloseIcon fontSize="small" /></IconButton>
        </DialogTitle>
        <DialogContent>{children}</DialogContent>
    </Dialog>
);

/** the work zone: the incident, the hand-over, the route card (side panel), the main buttons with «עוד», the writes to Priority.
 *  `peek` — the side panel: the route records, «עדכון ללקוח» and Claude open from «עוד» in a dialog (the page shows them as blocks). */
export const TicketWork: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void; peek?: boolean }> = ({ t, onCard, reload, peek }) => {
    const [open, setOpen] = useState<'' | 'routes' | 'notice' | 'assist'>('');
    const card = peek ? <RouteCard t={t} onDetails={() => setOpen('routes')} reload={reload} /> : null;
    return (
        <>
            <IncidentBanner t={t} />
            <TicketActions t={t} onCard={onCard} reload={reload} between={card}
                peek={peek ? { routes: () => setOpen('routes'), notice: () => setOpen('notice'), assist: () => setOpen('assist') } : undefined} />
            <PrioOpenNote t={t} onCard={onCard} />
            <OutboxList t={t} onCard={onCard} />
            {peek && <>
                <BlockDialog open={open === 'routes'} title="הגעה ללקוח / מעבדה / הצעת מחיר" onClose={() => setOpen('')}><RoutePanels t={t} reload={reload} /></BlockDialog>
                <BlockDialog open={open === 'notice'} title="עדכון ללקוח" onClose={() => setOpen('')}><NoticePanel t={t} onCard={onCard} /></BlockDialog>
                <BlockDialog open={open === 'assist'} title="Claude" onClose={() => setOpen('')}><AssistPanel t={t} /></BlockDialog>
            </>}
        </>
    );
};

export const TicketDetailsGrid: React.FC<{ t: SvcTicketCard; owner?: boolean }> = ({ t, owner }) => (
    <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5 }} data-testid="svc-details-grid">
        <GridField label="סטטוס ב-Priority" value={t.prio_status} />
        <GridField label="סוג קריאה" value={t.call_type} />
        {owner && <GridField label="מטפל" value={t.owner} />}
        <GridField label="מספר לקוח" value={t.custname && <bdi dir="ltr">{t.custname}</bdi>} />
        <GridField label="נפתחה" value={dt(t.started_at)} />
        <GridField label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{t.technician_user ? ` (${t.technician_user})` : ''}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
        <GridField label="סטטוס עודכן" value={dt(t.prio_status_at)} />
        <GridField label="סוג שירות" value={t.service_type} />
        <GridField label="חוזה ב-Priority" value={t.contract_no && <bdi dir="ltr">{t.contract_no}</bdi>} />
        <GridField label="מספר סידורי" value={t.serial_no && <bdi dir="ltr">{t.serial_no}</bdi>} />
    </Box>
);

/** the five tabs (owner 2026-11-24: «קשור» — devices and calls); the tab row stays on top while the panel / page scrolls. The tab is the
 *  parent's (`tab` / `onTab`) so the writing box under them follows it. */
export const TicketTabs: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void; pad?: object; tab: TicketTab; onTab: (x: TicketTab) => void; procTab?: boolean }> = ({ t, onCard, reload, pad, tab, onTab, procTab }) => {
    const [full, setFull] = useState(false);
    const internal = t.messages.filter(m => m.kind === 'internal');
    const chat = t.messages.filter(m => m.kind !== 'internal');
    const related = (t.devices?.linked.length || 0) + (t.calls?.linked.length || 0);
    const n = (x: number) => (x ? ` (${x})` : '');
    return (
        <>
            <Tabs value={tab} onChange={(_, v) => onTab(v)} variant="scrollable" allowScrollButtonsMobile
                sx={{ px: 0.5, minHeight: 44, borderBottom: 1, borderColor: SVC.border, position: 'sticky', top: 0, zIndex: 2, bgcolor: 'background.paper',
                    '& .MuiTab-root': { fontSize: 13.5, minHeight: 44, minWidth: 0, px: '9px', py: '11px' }, '& .Mui-selected': { fontWeight: 600 } }}>
                <Tab value="chat" label={`התכתבות${n(chat.length)}`} />
                <Tab value="internal" label={`פנימי${n(internal.length)}`} />
                <Tab value="related" label={`קשור${n(related)}`} data-testid="svc-tab-related" />
                <Tab value="time" label="זמנים" />
                {procTab && <Tab value="procedures" label={`נהלי חברה${n(t.procedures?.length || 0)}`} data-testid="svc-tab-procedures" />}
                <Tab value="timeline" label="ציר זמן" />
            </Tabs>
            <Box sx={{ p: { xs: 1.5, md: 2 }, ...pad }}>
                {tab === 'chat' && <Box data-testid="svc-chat">
                    {/* owner 2026-11-22 («Service Calls v2»): a conversation, oldest first; the writing box is under the tabs (v3) */}
                    <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', mb: 1.25 }}>
                        <Typography sx={{ fontSize: 15, fontWeight: 600 }}>היסטוריית התכתבות</Typography>
                        <Typography sx={{ fontSize: 12.5, color: SVC.hint }} data-testid="svc-chat-count">{chat.length === 1 ? 'הודעה אחת' : `${chat.length} הודעות`}</Typography>
                    </Box>
                    <MessageList chat items={chat} empty={t.body_read_at ? 'עוד אין הודעות בקריאה.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority — הוא ייקרא בבדיקה הבאה.'} />
                    <PrioFileList docno={t.docno} files={t.prio_files || []} />
                    <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', mt: 1.25 }}>
                        {t.full_text && <Button size="small" variant="text" onClick={() => setFull(!full)} sx={{ fontSize: 13, px: 0.5, minWidth: 0 }} data-testid="svc-full-toggle">
                            {full ? 'הסתרת הטקסט המלא' : 'הצגת הטקסט המלא מ-Priority'}</Button>}
                        {t.body_read_at && <Typography variant="caption" color="text.secondary">הטקסט נקרא מ-Priority {dt(t.body_read_at)}</Typography>}
                    </Box>
                    {full && t.full_text && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', bgcolor: SVC.elevated, p: 1.5, borderRadius: 2, mt: 1 }} data-testid="svc-full">{t.full_text}</Typography>}
                </Box>}
                {tab === 'internal' && <Box data-testid="svc-internal">
                    <TaskList t={t} onCard={onCard} />
                    <MentionList t={t} onCard={onCard} />
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1 }}>
                        <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>קבצים פנימיים</Typography>
                        {t.can_work && <UploadButton label="קובץ פנימי" accept={INTERNAL_ACCEPT} testId="svc-file-upload" upload={async f => onCard(await api.svcFileUpload(t.docno, f))} />}
                    </Box>
                    <FileList files={t.files} onChanged={reload} />
                    {/* owner 2026-11-22: the internal notes look like the conversation with the customer — oldest first */}
                    <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', mt: 2, mb: 1.25 }}>
                        <Typography sx={{ fontSize: 15, fontWeight: 600 }}>הערות פנימיות</Typography>
                        <Typography sx={{ fontSize: 12.5, color: SVC.hint }} data-testid="svc-internal-count">{internal.length === 1 ? 'הערה אחת' : `${internal.length} הערות`}</Typography>
                    </Box>
                    <MessageList chat items={internal} empty="עוד אין הערות פנימיות — הן נשארות בפורטל ולא נשלחות ללקוח." />
                </Box>}
                {tab === 'related' && <Box data-testid="svc-related">
                    <DevicesBlock t={t} onCard={onCard} />
                    <CallsBlock t={t} onCard={onCard} />
                    {!t.can_work && !(t.devices?.linked.length) && !(t.devices?.employee?.length) && !(t.calls && (t.calls.linked.length || t.calls.suggested.length)) &&
                        <Typography variant="body2" color="text.secondary">לא קושרו לקריאה מכשירים או שיחות.</Typography>}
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
                {tab === 'procedures' && procTab && <ProceduresTab t={t} />}
                {tab === 'time' && <TimeTab t={t} onCard={c => { onCard(c); window.dispatchEvent(new Event('svc-timer')); }} />}
            </Box>
        </>
    );
};
