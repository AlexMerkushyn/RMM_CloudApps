/**
 * «תזכורת» — the pop-up at an exact date and time (owner 2026-11-28, 3rd round: «по наступлению этого времени должно всплывать окно во
 * всех вкладках портала открытых и техника если он назначен или у всех если не кто не назначен. и только по нажатию אישור окно
 * закрывается»; backend services/service_calls/task_reminders.py).
 *
 * Every open tab of the portal asks `GET /service-calls/tasks/reminders/mine` every minute, when it comes back to the front and when a timer
 * rings — the answer also lists the times of the next hours, so a timer brings the pop-up at the minute itself. The window is modal and
 * has no ✕ / Esc / outside click: it closes only with «אישור» («אישור ופתיחה» — and opens the task / ticket; «לקחת אליי» — a task with
 * nobody becomes mine). The confirmation is kept on the server and told to the other tabs at once (BroadcastChannel), so it closes
 * everywhere. While the tab is hidden and the browser allows notifications, a desktop notification is shown too (never asks here).
 */
import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Box, Button, Dialog, DialogContent, Typography, keyframes } from '@mui/material';
import { AlarmOn as AlarmIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import type { SvcReminderDue } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { Pill } from './SvcBoardUi';
import { BOARD } from './svcBoards';
import { when } from './svcTasks';
import { SVC } from './svcStyle';

const EVERY = 60_000;
const CHANNEL = 'svc-reminders';
const ring = keyframes`0%, 100% { transform: rotate(0); } 10%, 30% { transform: rotate(-14deg); } 20%, 40% { transform: rotate(14deg); } 50% { transform: rotate(0); }`;

export const SvcReminderWatcher: React.FC = () => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const on = !!user && isModuleEnabled('service_calls');
    const [due, setDue] = useState<SvcReminderDue[]>([]);
    const [busy, setBusy] = useState<number | null>(null);
    const told = useRef(new Set<number>());
    const chan = useRef<BroadcastChannel | null>(null);
    const uid = user?.id;

    useEffect(() => {
        if (!on || !uid) return undefined;
        let alive = true;
        let timers: number[] = [];
        const bc = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel(CHANNEL) : null;
        chan.current = bc;
        const check = async () => {
            try {
                const r = await api.svcRemindersMine();
                if (!alive) return;
                setDue(r.due);
                timers.forEach(t => window.clearTimeout(t));
                timers = r.next.map(n => new Date(n.at).getTime() - Date.now() + 800).filter(ms => ms > 0 && ms < 4 * 3600_000)
                    .map(ms => window.setTimeout(check, ms));
                for (const x of r.due) {
                    if (told.current.has(x.id)) continue;
                    told.current.add(x.id);
                    try {
                        if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
                            const n = new Notification(`תזכורת: ${x.task?.title || `קריאה ${x.ticket?.docno}`}`, { body: [x.note, x.ticket?.company].filter(Boolean).join(' · '), tag: `svc-reminder-${x.id}` });
                            n.onclick = () => { window.focus(); n.close(); };
                        }
                    } catch { /* no notifications */ }
                }
            } catch { /* quiet: asked again in a minute */ }
        };
        check();
        const h = window.setInterval(check, EVERY);
        const onVisible = () => { if (!document.hidden) check(); };
        document.addEventListener('visibilitychange', onVisible);
        if (bc) bc.onmessage = (e: MessageEvent) => { const id = e.data?.ack; if (typeof id === 'number') setDue(d => d.filter(x => x.id !== id)); };
        return () => {
            alive = false;
            window.clearInterval(h);
            timers.forEach(t => window.clearTimeout(t));
            document.removeEventListener('visibilitychange', onVisible);
            bc?.close();
            chan.current = null;
        };
    }, [on, uid]);

    const confirm = async (x: SvcReminderDue, opts: { take?: boolean; open?: boolean } = {}) => {
        setBusy(x.id);
        try {
            const r = await api.svcReminderAck(x.id, !!opts.take);
            setDue(d => d.filter(y => y.id !== x.id));
            chan.current?.postMessage({ ack: x.id });
            if (r.taken) enqueueSnackbar('המשימה עכשיו אצלך', { variant: 'success' });
            if (opts.open) navigate(x.open);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'האישור לא נשמר — נסו שוב'), { variant: 'error' }); } finally { setBusy(null); }
    };

    if (!due.length) return null;
    return (
        <Dialog open onClose={() => undefined} disableEscapeKeyDown maxWidth="sm" fullWidth data-testid="svc-reminder-popup" sx={{ zIndex: 2000 }}
            PaperProps={{ sx: { borderRadius: 3, borderTop: '5px solid #7E57C2', boxShadow: '0 16px 48px rgba(30,58,95,.28)' } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, px: 2.5, pt: 2, pb: 1 }}>
                <Box sx={{ width: 40, height: 40, borderRadius: '50%', bgcolor: '#EDE7F6', color: '#5E35B1', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <AlarmIcon sx={{ animation: `${ring} 1.6s ease-in-out infinite`, '@media (prefers-reduced-motion: reduce)': { animation: 'none' } }} />
                </Box>
                <Box sx={{ flex: 1 }}>
                    <Typography component="h2" sx={{ fontSize: 19, fontWeight: 700, color: BOARD.ink }}>{due.length > 1 ? `${due.length} תזכורות` : 'תזכורת'}</Typography>
                    <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>החלון נסגר רק ב«אישור» — גם בשאר הלשוניות</Typography>
                </Box>
            </Box>
            <DialogContent sx={{ pt: 1, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
                {due.map(x => (
                    <Box key={x.id} data-testid="svc-reminder-item" data-id={x.id} sx={{ border: 1, borderColor: '#D1C4E9', borderRadius: '12px', p: 1.75, bgcolor: '#FCFBFE' }}>
                        <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', flexWrap: 'wrap', mb: 0.5 }}>
                            <Typography sx={{ fontSize: 12.5, fontWeight: 600, color: '#5E35B1' }}>{when(x.at)}</Typography>
                            <Pill tone={x.kind === 'task' ? 'blue' : 'navy'}>{x.kind === 'task' ? 'משימה' : 'קריאה ממתינה'}</Pill>
                            {x.fixed && <Pill tone="navy">מועד קבוע מראש — לבצע עכשיו</Pill>}
                            {x.task?.priority === 'high' && <Pill tone="red">עדיפות גבוהה</Pill>}
                            {x.nobody && <Pill tone="amber">אין אחראי — התזכורת לכולם</Pill>}
                        </Box>
                        <Typography sx={{ fontSize: 16, fontWeight: 700, color: BOARD.ink }} data-testid="svc-reminder-title">
                            {x.task ? x.task.title : <>קריאה <bdi dir="ltr">{x.ticket?.docno}</bdi></>}</Typography>
                        {x.ticket && <Typography sx={{ fontSize: 13, color: BOARD.sub }}>
                            {x.task && <><bdi dir="ltr">{x.ticket.docno}</bdi> · </>}{[x.ticket.company, x.ticket.details, x.ticket.state_label].filter(Boolean).join(' · ')}</Typography>}
                        {x.note && <Typography sx={{ fontSize: 14, mt: 1, p: 1, borderRadius: '8px', bgcolor: '#fff', border: 1, borderColor: SVC.rowLine, whiteSpace: 'pre-wrap' }}
                            data-testid="svc-reminder-note">{x.note}</Typography>}
                        {!x.note && x.task?.description && <Typography sx={{ fontSize: 13, mt: 0.75, color: 'text.secondary', whiteSpace: 'pre-wrap' }}>{x.task.description}</Typography>}
                        {x.by && <Typography sx={{ fontSize: 12, color: SVC.hint, mt: 0.75 }}>קבע/ה: {x.by}</Typography>}
                        <Box sx={{ display: 'flex', gap: 1, mt: 1.5, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                            <Button size="small" color="inherit" disabled={busy === x.id} onClick={() => confirm(x, { open: true })} data-testid="svc-reminder-open">
                                אישור ופתיחה</Button>
                            {x.can_take && <Button size="small" variant="outlined" disabled={busy === x.id} onClick={() => confirm(x, { take: true })} data-testid="svc-reminder-take">
                                לקחת אליי</Button>}
                            <Button variant="contained" disabled={busy === x.id} onClick={() => confirm(x)} data-testid="svc-reminder-ok" sx={{ minWidth: 110 }}>
                                אישור</Button>
                        </Box>
                    </Box>
                ))}
            </DialogContent>
        </Dialog>
    );
};
