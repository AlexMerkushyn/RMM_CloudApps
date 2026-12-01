/**
 * «שובצה אליך קריאה» (owner 2026-11-22): who got a ticket from the manager's «שיבוץ ל…» sees a pop-up — the ticket, who assigned it and
 * the note — with «פתיחת הקריאה». Asked every 30 seconds (and when the tab comes back) from our DB only (`GET /service-calls/assigned/mine`,
 * the last 12 hours, still his); each assignment is shown once per browser (localStorage, shared by the tabs). The bell keeps it for a day.
 * While the tab is hidden and the browser allows notifications, a desktop notification is shown too (never asks for the permission here).
 * The manager of the day also gets here the tickets the portal returned from «ממתינה» to the pool (owner 2026-12-01, `returned` on the
 * item) — more than GROUP_FROM at once become one pop-up with the number and «לתור».
 */
import React, { useEffect, useRef } from 'react';
import { Box, Button, Typography } from '@mui/material';
import { useNavigate } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkPermission } from '../PermissionGuard';
import type { SvcAssigned } from '../../types/serviceCalls';

const EVERY = 30_000;
const GROUP_FROM = 4;
const seenKey = (uid: string | number) => `svc.assigned.seen.${uid}`;
const readSeen = (uid: string | number): number[] => { try { return JSON.parse(localStorage.getItem(seenKey(uid)) || '[]'); } catch { return []; } };
const remember = (uid: string | number, id: number) => { try { localStorage.setItem(seenKey(uid), JSON.stringify([id, ...readSeen(uid)].slice(0, 50))); } catch { /* private mode: may show twice */ } };

export const SvcAssignWatcher: React.FC = () => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const { enqueueSnackbar, closeSnackbar } = useSnackbar();
    const navigate = useNavigate();
    const on = !!user && isModuleEnabled('service_calls') && checkPermission(user, 'service_calls.work', 'read');
    const show = useRef<(a: SvcAssigned) => void>(() => undefined);
    const showGroup = useRef<(items: SvcAssigned[]) => void>(() => undefined);

    useEffect(() => { showGroup.current = (items) => {
        enqueueSnackbar(
            <Box data-testid="svc-returned-group" sx={{ minWidth: 0 }}>
                <Typography sx={{ fontWeight: 700, fontSize: 14.5 }}>{items.length} קריאות חזרו מ«ממתינה» לתור</Typography>
                <Typography sx={{ fontSize: 13.5 }}>היו בהמתנה יותר מהזמן שבהגדרות — מחכות עכשיו ב«ממתינה להקצאה» עם הסימון «הייתה בהמתנה».</Typography>
            </Box>, {
                variant: 'warning', persist: true, preventDuplicate: true, key: `svc-returned-${items[0].id}`, anchorOrigin: { vertical: 'top', horizontal: 'center' },
                action: key => (
                    <>
                        <Button color="inherit" size="small" title="פותח את התור על «ממתינה להקצאה»" onClick={() => { navigate('/service-calls'); closeSnackbar(key); }}>לתור</Button>
                        <Button color="inherit" size="small" onClick={() => closeSnackbar(key)}>סגירה</Button>
                    </>
                ),
            });
    }; }, [enqueueSnackbar, closeSnackbar, navigate]);

    useEffect(() => { show.current = (a) => {
        const open = () => navigate(`/service-calls?t=${encodeURIComponent(a.docno)}`);
        const back = a.returned;
        const title = back ? 'חזרה לתור מ«ממתינה»' : a.helper ? 'צורפת כטכנאי נוסף לקריאה' : 'שובצה אליך קריאה';
        enqueueSnackbar(
            <Box data-testid="svc-assigned-popup" sx={{ minWidth: 0 }}>
                <Typography sx={{ fontWeight: 700, fontSize: 14.5 }}>{a.vip ? '★ ' : ''}{title} <bdi dir="ltr">{a.docno}</bdi></Typography>
                <Typography sx={{ fontSize: 13.5 }}>{[a.company, a.details].filter(Boolean).join(' · ')}</Typography>
                {back && <Typography sx={{ fontSize: 13.5, mt: 0.25 }} data-testid="svc-returned-line">
                    {[`יותר מ-${back.hours} שעות בהמתנה`, back.reason_label, back.owner && `הייתה אצל ${back.owner}`].filter(Boolean).join(' · ')} — מחכה לשיבוץ</Typography>}
                {a.note && <Typography sx={{ fontSize: 13.5, mt: 0.25 }}>הערה: {a.note}</Typography>}
                {a.by && <Typography sx={{ fontSize: 12.5, opacity: 0.85 }}>שיבץ: {a.by}</Typography>}
            </Box>, {
                variant: back ? 'warning' : 'info', persist: true, preventDuplicate: true, key: `svc-assigned-${a.id}`, anchorOrigin: { vertical: 'top', horizontal: 'center' },
                action: key => (
                    <>
                        <Button color="inherit" size="small" data-testid="svc-assigned-open" title="פותח את הקריאה בחלון בצד של התור" onClick={() => { open(); closeSnackbar(key); }}>פתיחת הקריאה</Button>
                        <Button color="inherit" size="small" title="סוגר את ההודעה — היא לא תופיע שוב, ונשארת בפעמון יממה" onClick={() => closeSnackbar(key)}>סגירה</Button>
                    </>
                ),
            });
        try {
            if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
                const n = new Notification(`${title} ${a.docno}`, { body: [a.company, a.details, a.note ? `הערה: ${a.note}` : ''].filter(Boolean).join(' · '), tag: `svc-assigned-${a.id}` });
                n.onclick = () => { window.focus(); open(); n.close(); };
            }
        } catch { /* no notifications */ }
    }; }, [enqueueSnackbar, closeSnackbar, navigate]);

    const uid = user?.id;
    useEffect(() => {
        if (!on || uid === undefined) return undefined;
        let alive = true;
        const check = async () => {
            if (document.hidden && !('Notification' in window && Notification.permission === 'granted')) return;
            try {
                const { items } = await api.svcAssignedMine();
                if (!alive) return;
                const back = items.filter(a => a.returned && !readSeen(uid).includes(a.id));
                if (back.length >= GROUP_FROM) {                    // many returned at once: one pop-up
                    back.forEach(a => remember(uid, a.id));
                    showGroup.current(back);
                }
                for (const a of [...items].reverse()) {                 // oldest first
                    if (readSeen(uid).includes(a.id)) continue;     // read again right before showing: another tab may have shown it
                    remember(uid, a.id);
                    show.current(a);
                }
            } catch { /* quiet: the bell still has it */ }
        };
        check();
        const h = window.setInterval(check, EVERY);
        const onVisible = () => { if (!document.hidden) check(); };
        document.addEventListener('visibilitychange', onVisible);
        return () => { alive = false; window.clearInterval(h); document.removeEventListener('visibilitychange', onVisible); };
    }, [on, uid]);
    return null;
};
