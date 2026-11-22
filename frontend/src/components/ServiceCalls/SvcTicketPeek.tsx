/**
 * The queue's side summary of a ticket (owner 2026-11-21: an intermediate step — the main details and «פתיחת דף הקריאה»; the work is
 * done on the ticket page). Opens from the RIGHT (owner 2026-11-22). Look after the «Service Calls v2» handoff: a fixed header (number,
 * VIP, state, Priority status, close), the subject and a meta line, SLA, the main buttons, the details in two columns, the last messages.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Alert, Box, Button, Chip, CircularProgress, IconButton, Link, Typography } from '@mui/material';
import { Close as CloseIcon, OpenInFull as OpenIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SlaChip } from './SvcSla';
import { MessageList } from './SvcTicketParts';
import { StateChip } from './SvcStateChip';
import { dt } from './svcTicketUtil';
import { SVC } from './svcStyle';

const DONE_STATES = ['closed', 'final', 'cancelled'];

export const GridField: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ minWidth: 0 }}>
        <Typography sx={{ fontSize: 12, color: SVC.hint }}>{label}</Typography>
        <Typography component="div" sx={{ fontSize: 13.5, wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

export const TicketPeek: React.FC<{ docno: string; onClose: () => void; onChanged: () => void }> = ({ docno, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) { setT(r); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno]);
    const take = async () => {
        if (!t) return;
        setBusy(true);
        try { setT(await api.svcTake(t.docno, t.version)); onChanged(); enqueueSnackbar('הקריאה אצלך', { variant: 'success' }); window.dispatchEvent(new Event('svc-timer')); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); }
        finally { setBusy(false); }
    };
    const ready = t && t.docno === docno;
    const openTasks = t ? t.tasks.filter(k => !k.done_at) : [];
    const pageUrl = `/service-calls/ticket/${encodeURIComponent(docno)}`;
    return (
        <Box sx={{ width: { xs: '100vw', sm: 480 }, height: '100%', display: 'flex', flexDirection: 'column' }} data-testid="svc-peek">
            <Box sx={{ px: 2.5, pt: 2, pb: 1.5, borderBottom: 1, borderColor: SVC.border }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}><bdi dir="ltr">{docno}</bdi></Typography>
                    {ready && t.vip && <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, px: 0.75, height: 22, borderRadius: '6px', bgcolor: '#FFF4D6', color: '#8A5A00', fontSize: 12, fontWeight: 600 }}><StarIcon sx={{ fontSize: 14 }} />VIP</Box>}
                    {ready && <StateChip state={t.state} label={t.state_label} />}
                    {ready && <Typography sx={{ fontSize: 12, color: SVC.hint }}>Priority: {t.prio_status || '—'}</Typography>}
                    <Box sx={{ flex: 1 }} />
                    <IconButton size="small" aria-label="סגירה" onClick={onClose}><CloseIcon fontSize="small" /></IconButton>
                </Box>
                {ready && <>
                    <Typography sx={{ fontSize: 19, fontWeight: 600, mt: 0.75, lineHeight: 1.35 }}>{t.details || '—'}</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 0.5, fontSize: 13, color: 'text.secondary' }}>
                        <span>לקוח: {t.company_id && t.company ? <Link component={RouterLink} to={`/portfolio/${t.company_id}`}>{t.company}</Link> : (t.company || t.cust_des || '—')}</span>
                        {t.contact_name && <span>· {t.contact_name}</span>}
                        {t.contact_phone && <span>· <bdi dir="ltr">{t.contact_phone}</bdi> <a href={`tel:${t.contact_phone.replace(/[^\d+]/g, '')}`} data-testid="svc-tel">התקשרות</a></span>}
                        {!t.company && <Chip size="small" label="לקוח לא מקושר" sx={{ height: 20 }} />}
                        {!t.prio_active && <Chip size="small" label="לא פעילה ב-Priority" sx={{ height: 20 }} />}
                    </Box>
                </>}
            </Box>
            <Box sx={{ flex: 1, overflowY: 'auto', px: 2.5, py: 2 }}>
                {err ? <Alert severity="error">{err}</Alert> : !ready ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                        <Button component={RouterLink} to={pageUrl} variant="contained" startIcon={<OpenIcon />} sx={{ flex: 1, minWidth: 180 }} data-testid="svc-open-page">פתיחת דף הקריאה</Button>
                        {t.can_work && !t.owner && !t.mine && !DONE_STATES.includes(t.state) && t.prio_active && (
                            <Button variant="outlined" disabled={busy} onClick={take} data-testid="svc-take">קח אליי</Button>
                        )}
                    </Box>
                    {(t.sla || t.tags.length > 0 || t.due_at) && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
                        {t.sla && <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}><Typography sx={{ fontSize: 12, color: SVC.hint }}>SLA</Typography><SlaChip sla={t.sla} /></Box>}
                        {t.tags.map(x => <Chip key={x} size="small" variant="outlined" color="secondary" label={x} />)}
                        {t.due_at && <Chip size="small" variant="outlined" label={`מועד יעד: ${dt(t.due_at)}`} />}
                    </Box>}
                    {t.state === 'waiting' && t.wait_reason_label && <Alert severity="info" sx={{ mb: 1.5, py: 0 }}>ממתינה: {t.wait_reason_label} · עד {dt(t.follow_up_at)}</Alert>}
                    {t.transfer && <Alert severity="info" sx={{ mb: 1.5, py: 0 }}>הועברה ל{t.transfer.to} — ממתינה לקבלה</Alert>}
                    <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5, mb: 2 }}>
                        <GridField label="מטפל" value={t.owner} />
                        <GridField label="טכנאי ב-Priority" value={t.prio_technician && <>{t.prio_technician}{!t.technician_assigned ? ' — לא שובץ' : ''}</>} />
                        <GridField label="נפתחה" value={dt(t.started_at)} />
                        <GridField label="מספר לקוח" value={t.custname && <bdi dir="ltr">{t.custname}</bdi>} />
                        {openTasks.length > 0 && <Box sx={{ gridColumn: '1 / -1' }}><GridField label="משימות פתוחות" value={openTasks.slice(0, 3).map(k => k.title).join(' · ') + (openTasks.length > 3 ? ` (+${openTasks.length - 3})` : '')} /></Box>}
                    </Box>
                    <Typography sx={{ fontSize: 13, fontWeight: 600, color: 'text.secondary', mb: 1 }}>הודעות אחרונות</Typography>
                    <MessageList items={t.messages.filter(m => m.kind !== 'internal').slice(0, 3)} empty={t.body_read_at ? 'אין הודעות.' : 'הטקסט של הקריאה עוד לא נקרא מ-Priority.'} />
                    {t.messages.filter(m => m.kind !== 'internal').length > 3 && <Link component={RouterLink} to={pageUrl} sx={{ display: 'inline-block', mt: 1, fontSize: 13 }}>כל ההתכתבות בדף הקריאה</Link>}
                </>}
            </Box>
        </Box>
    );
};
