/**
 * «שובצה אליך קריאה» (owner 2026-11-22): who got a ticket from the manager's «שיבוץ ל…» sees a pop-up — the ticket, who assigned it and
 * the note — with «פתיחת הקריאה». Asked every 30 seconds (and when the tab comes back) from our DB only (`GET /service-calls/assigned/mine`,
 * the last 12 hours, still his); each assignment is shown once per browser (localStorage, shared by the tabs). The bell keeps it for a day.
 * While the tab is hidden and the browser allows notifications, a desktop notification is shown too (never asks for the permission here).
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

    useEffect(() => { show.current = (a) => {
        const open = () => navigate(`/service-calls?t=${encodeURIComponent(a.docno)}`);
        enqueueSnackbar(
            <Box data-testid="svc-assigned-popup" sx={{ minWidth: 0 }}>
                <Typography sx={{ fontWeight: 700, fontSize: 14.5 }}>{a.vip ? '★ ' : ''}{a.helper ? 'צורפת כטכנאי נוסף לקריאה' : 'שובצה אליך קריאה'} <bdi dir="ltr">{a.docno}</bdi></Typography>
                <Typography sx={{ fontSize: 13.5 }}>{[a.company, a.details].filter(Boolean).join(' · ')}</Typography>
                {a.note && <Typography sx={{ fontSize: 13.5, mt: 0.25 }}>הערה: {a.note}</Typography>}
                {a.by && <Typography sx={{ fontSize: 12.5, opacity: 0.85 }}>שיבץ: {a.by}</Typography>}
            </Box>, {
                variant: 'info', persist: true, preventDuplicate: true, key: `svc-assigned-${a.id}`, anchorOrigin: { vertical: 'top', horizontal: 'center' },
                action: key => (
                    <>
                        <Button color="inherit" size="small" data-testid="svc-assigned-open" title="פותח את הקריאה בחלון בצד של התור" onClick={() => { open(); closeSnackbar(key); }}>פתיחת הקריאה</Button>
                        <Button color="inherit" size="small" title="סוגר את ההודעה — היא לא תופיע שוב, ונשארת בפעמון יממה" onClick={() => closeSnackbar(key)}>סגירה</Button>
                    </>
                ),
            });
        try {
            if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
                const n = new Notification(`שובצה אליך קריאה ${a.docno}`, { body: [a.company, a.details, a.note ? `הערה: ${a.note}` : ''].filter(Boolean).join(' · '), tag: `svc-assigned-${a.id}` });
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
