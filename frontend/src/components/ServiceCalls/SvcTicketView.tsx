/**
 * The parts of a ticket shared by the ticket page (pages/ServiceCallPage.tsx) and the queue's side panel (SvcTicketPeek.tsx) —
 * redesign 2026-11-22 after the owner's «Service Calls v2» handoff; owner 2026-11-22: the side panel works like the design's card,
 * and the full page stays one click away. Everything acts through the same API and the same server checks as before.
 * TicketBadges / TicketMeta — the header lines; TicketWork — the main buttons, «עוד», the writes to Priority; TicketDetailsGrid —
 * «פרטי הקריאה»; TicketTabs — «התכתבות» / «פנימי» / «זמנים» / «ציר זמן».
 */
import React, { useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, Link, Tab, Tabs, Tooltip, Typography } from '@mui/material';
import { Star as StarIcon, Sync as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { TimeTab } from './SvcTime';
import { RouteButtons } from './SvcRoutes';
import { TaskList } from './SvcTasks';
import { SlaChip } from './SvcSla';
import { DialButton } from './SvcCalls';
import { KmsButton } from './SvcKnowledge';
import { IncidentBanner } from './SvcIncidents';
import { MentionList, NoteComposer } from './SvcTeam';
import { FileList, PrioFileList, UploadButton } from './SvcFiles';
import { INTERNAL_ACCEPT } from './svcFileTypes';
import { Composer, MessageList, OutboxList, TicketActions } from './SvcTicketParts';
import { DraftButton } from './SvcAssist';
import { StateChip } from './SvcStateChip';
import { dt } from './svcTicketUtil';
import { SVC } from './svcStyle';

export const GridField: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ minWidth: 0 }}>
        <Typography sx={{ fontSize: 12, color: SVC.hint }}>{label}</Typography>
        <Typography component="div" sx={{ fontSize: 13.5, wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

const eventNote = (data: Record<string, unknown>) => [
    'before' in data || 'after' in data ? `${String(data.before ?? '—')} ← ${String(data.after ?? '—')}` : '',
    ...['reason', 'code', 'error', 'note', 'name'].map(k => (typeof data[k] === 'string' ? (data[k] as string) : '')),
].filter(Boolean).join(' · ');

/** number, VIP, state, Priority status and «סוג קריאה» (and SLA on the page) */
export const TicketBadges: React.FC<{ t: SvcTicketCard; sla?: boolean; prefix?: string }> = ({ t, sla, prefix }) => (
    <>
        <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}>{prefix}<bdi dir="ltr">{t.docno}</bdi></Typography>
        {t.vip && <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, px: 0.75, height: 22, borderRadius: '6px', bgcolor: '#FFF4D6', color: '#8A5A00', fontSize: 12, fontWeight: 600 }}><StarIcon sx={{ fontSize: 14 }} />VIP</Box>}
        <StateChip state={t.state} label={t.state_label} />
        <Typography sx={{ fontSize: 12, color: SVC.hint }}>Priority: {t.prio_status || '—'}{t.call_type ? ` · סוג קריאה: ${t.call_type}` : ''}</Typography>
        {sla && <SlaChip sla={t.sla} />}
    </>
);

/** customer (link to the file), contact (link to «עובדים»), phone + «התקשרות» (asks the number / my device — DialButton), opened, owner */
/** «רענון מ-Priority» (owner 2026-11-23): reads this one ticket from Priority now — the API only queues it (2 paid calls, at most once a
 *  minute per ticket); the card then reads itself every few seconds (`useSvcTicket.fast`) and shows what came. */
export const PriorityRefreshButton: React.FC<{ docno: string; onQueued: () => void }> = ({ docno, onQueued }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    return (
        <Tooltip title="קורא את הקריאה מ-Priority עכשיו (הסטטוס, «סוג קריאה», הטכנאי וההודעות) — פעם בדקה לכל היותר">
            <span>
                <Button size="small" variant="outlined" color="inherit" disabled={busy} startIcon={<SyncIcon sx={{ fontSize: 16 }} />} data-testid="svc-prio-refresh"
                    sx={{ height: 30, color: 'text.secondary' }}
                    onClick={async () => {
                        setBusy(true);
                        try { await api.svcRefresh(docno); enqueueSnackbar('הקריאה נקראת מ-Priority — הכרטיס יתעדכן בעוד כמה שניות', { variant: 'info' }); onQueued(); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'הרענון נכשל'), { variant: 'warning' }); }
                        finally { setBusy(false); }
                    }}>רענון מ-Priority</Button>
            </span>
        </Tooltip>
    );
};

export const TicketMeta: React.FC<{ t: SvcTicketCard; onReload: () => void; full?: boolean }> = ({ t, onReload, full }) => (
    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 0.75, fontSize: 13.5, color: 'text.secondary' }}>
        <span>לקוח: {t.company_id && t.company ? <Link component={RouterLink} to={`/portfolio/${t.company_id}`}>{t.company}</Link> : (t.company || t.cust_des || '—')}</span>
        {(t.employee || t.contact_name) && <span>· {t.employee && t.company_id
            ? <><Link component={RouterLink} to={`/portfolio/${t.company_id}/employees`}>{t.employee.name}</Link>{t.contact_name && t.contact_name !== t.employee.name ? ` (${t.contact_name})` : ''}</>
            : t.contact_name}</span>}
        {t.contact_phone && <span>· <bdi dir="ltr">{t.contact_phone}</bdi> <DialButton t={t} onDone={onReload} /></span>}
        {full && <span>· נפתחה {dt(t.started_at)}</span>}
        {full && t.owner && <span>· מטפל: {t.owner}</span>}
        {!t.company && <Chip size="small" label="לקוח לא מקושר" sx={{ height: 20 }} />}
        {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" sx={{ height: 20 }} />}
    </Box>
);

/** the work zone: the incident, the main buttons with «עוד» (routes, KMS), the writes to Priority */
export const TicketWork: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void }> = ({ t, onCard, reload }) => (
    <>
        <IncidentBanner t={t} />
        <TicketActions t={t} onCard={onCard} reload={reload} extra={<>
            {t.kms_on && t.can_work && <KmsButton t={t} onSaved={reload} />}
            <Box sx={{ flexBasis: '100%' }}><RouteButtons t={t} onCard={onCard} /></Box>
        </>} />
        <OutboxList t={t} onCard={onCard} />
    </>
);

export const TicketDetailsGrid: React.FC<{ t: SvcTicketCard; owner?: boolean }> = ({ t, owner }) => (
    <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5 }}>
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

/** the four tabs; the tab row stays on top while the panel / page scrolls */
export const TicketTabs: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void; reload: () => void; pad?: object }> = ({ t, onCard, reload, pad }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [tab, setTab] = useState('chat');
    const [full, setFull] = useState(false);
    const [draft, setDraft] = useState({ text: '', n: 0 });          // «טיוטה עם Claude» → a fresh reply box with the draft
    const send = async (fn: () => Promise<SvcTicketCard>, ok: string) => {
        try { onCard(await fn()); enqueueSnackbar(ok, { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); return false; }
    };
    const internal = t.messages.filter(m => m.kind === 'internal');
    const chat = t.messages.filter(m => m.kind !== 'internal');
    return (
        <>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" allowScrollButtonsMobile
                sx={{ px: 1, borderBottom: 1, borderColor: SVC.border, position: 'sticky', top: 0, zIndex: 2, bgcolor: 'background.paper',
                    '& .MuiTab-root': { fontSize: 14, minHeight: 46 }, '& .Mui-selected': { fontWeight: 600 } }}>
                <Tab value="chat" label={`התכתבות${chat.length ? ` (${chat.length})` : ''}`} />
                <Tab value="internal" label={`פנימי${internal.length ? ` (${internal.length})` : ''}`} />
                <Tab value="time" label="זמנים" />
                <Tab value="timeline" label="ציר זמן" />
            </Tabs>
            <Box sx={{ p: { xs: 1.5, md: 2 }, ...pad }}>
                {tab === 'chat' && <Box data-testid="svc-chat">
                    {/* owner 2026-11-22 («Service Calls v2»): a conversation, oldest first, the reply box under it */}
                    <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', mb: 1.25 }}>
                        <Typography sx={{ fontSize: 15, fontWeight: 600 }}>היסטוריית התכתבות</Typography>
                        <Typography sx={{ fontSize: 12.5, color: SVC.hint }} data-testid="svc-chat-count">{chat.length === 1 ? 'הודעה אחת' : `${chat.length} הודעות`}</Typography>
                    </Box>
                    <MessageList chat items={chat} empty={t.body_read_at ? 'אין הודעות.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority — הוא ייקרא בבדיקה הבאה.'} />
                    <PrioFileList docno={t.docno} files={t.prio_files || []} />
                    <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', mt: 1.25 }}>
                        {t.full_text && <Button size="small" variant="text" onClick={() => setFull(!full)} sx={{ fontSize: 13, px: 0.5, minWidth: 0 }} data-testid="svc-full-toggle">
                            {full ? 'הסתרת הטקסט המלא' : 'הצגת הטקסט המלא מ-Priority'}</Button>}
                        {t.body_read_at && <Typography variant="caption" color="text.secondary">הטקסט נקרא מ-Priority {dt(t.body_read_at)}</Typography>}
                    </Box>
                    {full && t.full_text && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', bgcolor: SVC.elevated, p: 1.5, borderRadius: 2, mt: 1 }} data-testid="svc-full">{t.full_text}</Typography>}
                    {t.mine && t.prio_active && <Box sx={{ mt: 2, pt: 1.5, borderTop: 1, borderColor: SVC.border }}>
                        <DraftButton t={t} onDraft={text => setDraft(d => ({ text, n: d.n + 1 }))} />
                        <Composer key={draft.n} initialText={draft.text} label="תשובה ללקוח… (תתווסף לטקסט הקריאה ב-Priority)" button="שליחה ללקוח" testid="svc-reply"
                            confirm="לשלוח ללקוח? התשובה תתווסף לטקסט הקריאה ב-Priority, והלקוח יראה אותה."
                            templates={t.templates} onSend={text => send(() => api.svcReply(t.docno, text), 'התשובה נשמרה ותישלח ל-Priority')} />
                    </Box>}
                </Box>}
                {tab === 'internal' && <Box data-testid="svc-internal">
                    <TaskList t={t} onCard={onCard} />
                    <MentionList t={t} onCard={onCard} />
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1 }}>
                        <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>קבצים פנימיים</Typography>
                        {t.can_work && <UploadButton label="קובץ פנימי" accept={INTERNAL_ACCEPT} testId="svc-file-upload" upload={async f => onCard(await api.svcFileUpload(t.docno, f))} />}
                    </Box>
                    <FileList files={t.files} onChanged={reload} />
                    {/* owner 2026-11-22: the internal notes look like the conversation with the customer — oldest first, the box under it */}
                    <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', mt: 2, mb: 1.25 }}>
                        <Typography sx={{ fontSize: 15, fontWeight: 600 }}>הערות פנימיות</Typography>
                        <Typography sx={{ fontSize: 12.5, color: SVC.hint }} data-testid="svc-internal-count">{internal.length === 1 ? 'הערה אחת' : `${internal.length} הערות`}</Typography>
                    </Box>
                    <MessageList chat items={internal} empty="אין הערות פנימיות." />
                    {t.can_work && <Box sx={{ mt: 2, pt: 1.5, borderTop: 1, borderColor: SVC.border }}><NoteComposer t={t} onCard={onCard} /></Box>}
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
        </>
    );
};
