/**
 * «קריאות שירות» — «מסך טלוויזיה» (CONCEPT.md §13, screen 01; stage 2d; redesign owner 2026-12-05: light and modern, for the big
 * screen in the technicians' room). A read-only office screen without the portal's menus: the numbers (no owner, SLA, the customer
 * answered, open, today), every open ticket — what needs someone first, ten a page, the page turns by itself — the open ones by
 * state, who is on shift, today's trips and the last seven days. Never a contact's name / phone / e-mail / address and never an
 * action; it is meant for a separate portal user with only «מסך טלוויזיה» (service_calls.tv). Refreshes every 30 seconds, keeps
 * the screen awake while open (Wake Lock, where the browser has it), «מסך מלא» hides itself with the mouse.
 * Server: `manager.tv` (routers/service_calls.py GET /tv). The pieces: components/ServiceCalls/SvcTvParts.tsx.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Box, Button } from '@mui/material';
import { Fullscreen as FullIcon, WifiOff as OfflineIcon } from '@mui/icons-material';
import { api } from '../api/client';
import type { SvcTv } from '../types/serviceCalls';
import { Team, Tickets, Tiles, Visits, Week } from '../components/ServiceCalls/SvcTvParts';
import { TV } from '../components/ServiceCalls/svcTvStyle';

const REFRESH_MS = 30000;
const IDLE_MS = 4000;
const DUTY_SOURCE: Record<string, string> = { standing: 'קבוע', backup: 'מחליף', day: '' };

type WakeLock = { release: () => Promise<void> };

const ServiceCallsTvPage: React.FC = () => {
    const [d, setD] = useState<SvcTv | null>(null);
    const [failed, setFailed] = useState(false);
    const [now, setNow] = useState(() => new Date());
    const [idle, setIdle] = useState(false);
    const idleTimer = useRef<number | undefined>(undefined);
    const load = useCallback(() => { api.svcTv().then(x => { setD(x); setFailed(false); }).catch(() => setFailed(true)); }, []);
    useEffect(() => {
        load();
        const a = setInterval(load, REFRESH_MS);
        const b = setInterval(() => setNow(new Date()), 1000);
        return () => { clearInterval(a); clearInterval(b); };
    }, [load]);
    useEffect(() => {          // the screen stays on while the page is open (not every browser has it — then nothing happens)
        let lock: WakeLock | null = null;
        const take = () => {
            const wl = (navigator as unknown as { wakeLock?: { request: (t: string) => Promise<WakeLock> } }).wakeLock;
            if (wl && document.visibilityState === 'visible') wl.request('screen').then(l => { lock = l; }).catch(() => undefined);
        };
        take();
        document.addEventListener('visibilitychange', take);
        return () => { document.removeEventListener('visibilitychange', take); lock?.release().catch(() => undefined); };
    }, []);
    useEffect(() => {          // the mouse cursor and «מסך מלא» hide when nobody moves the mouse
        const wake = () => { setIdle(false); window.clearTimeout(idleTimer.current); idleTimer.current = window.setTimeout(() => setIdle(true), IDLE_MS); };
        wake();
        window.addEventListener('mousemove', wake);
        return () => { window.removeEventListener('mousemove', wake); window.clearTimeout(idleTimer.current); };
    }, []);
    const full = () => { document.documentElement.requestFullscreen?.().catch(() => undefined); };
    const date = now.toLocaleDateString('he-IL', { weekday: 'long', day: 'numeric', month: 'long' });
    const hhmm = now.toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' });
    return (
        <Box data-testid="svc-tv" sx={{
            height: { xs: 'auto', md: '100vh' }, minHeight: '100vh', bgcolor: TV.bg, color: TV.text, overflow: { xs: 'auto', md: 'hidden' },
            fontFamily: 'Rubik, Arial, sans-serif', fontSize: 'clamp(12px, 0.82vw, 34px)', p: '1.2em 1.5em', boxSizing: 'border-box',
            display: 'flex', flexDirection: 'column', gap: '0.9em', cursor: idle ? 'none' : 'default',
        }}>
            {/* header: the name and today's date, the manager of the day, the clock */}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '1.2em', flexWrap: 'wrap' }}>
                <Box sx={{ flex: 1, minWidth: '12em' }}>
                    <Box sx={{ fontSize: '1.9em', fontWeight: 700, lineHeight: 1.1 }}>קריאות שירות</Box>
                    <Box sx={{ fontSize: '1.05em', color: TV.sub }}>{date}</Box>
                </Box>
                <Box data-testid="svc-tv-duty" sx={{ display: 'flex', alignItems: 'center', gap: '0.7em', bgcolor: TV.card, borderRadius: '1em', boxShadow: TV.shadow, px: '1em', py: '0.5em' }}>
                    <Box sx={{ width: '2.3em', height: '2.3em', borderRadius: '50%', bgcolor: d?.duty ? TV.sky : TV.amberBg, color: d?.duty ? TV.blue : TV.amber, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '1.05em' }}>
                        {d?.duty ? d.duty.trim().charAt(0) : '?'}
                    </Box>
                    <Box sx={{ lineHeight: 1.2 }}>
                        <Box sx={{ fontSize: '0.85em', color: TV.sub }}>מנהל תורן{d?.duty_source && DUTY_SOURCE[d.duty_source] ? ` · ${DUTY_SOURCE[d.duty_source]}` : ''}</Box>
                        <Box sx={{ fontSize: '1.2em', fontWeight: 700, color: d?.duty ? TV.text : TV.amber }}>{d?.duty || 'לא הוגדר'}</Box>
                    </Box>
                </Box>
                <Box sx={{ textAlign: 'left', minWidth: '6em' }}>
                    <Box sx={{ fontSize: '2.6em', fontWeight: 700, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}><bdi dir="ltr">{hhmm}</bdi></Box>
                    <Box sx={{ fontSize: '0.85em', color: failed ? TV.red : TV.hint, display: 'flex', alignItems: 'center', gap: '0.3em', justifyContent: 'flex-end' }}>
                        {failed ? <><OfflineIcon sx={{ fontSize: '1.1em' }} />אין חיבור — המצב מ-{d ? new Date(d.at).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '—'}</>
                            : <>עודכן {d ? new Date(d.at).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '…'}</>}
                    </Box>
                </Box>
                {!idle && <Button size="small" variant="outlined" startIcon={<FullIcon />} onClick={full} data-testid="svc-tv-full" sx={{ position: 'fixed', bottom: 12, left: 12, bgcolor: TV.card, zIndex: 2 }}>מסך מלא</Button>}
            </Box>
            {d && <>
                <Tiles d={d} />
                <Box sx={{ flex: 1, minHeight: 0, display: 'grid', gap: '0.9em', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1.9fr) minmax(0, 1fr)' } }}>
                    <Box sx={{ display: 'flex', flexDirection: 'column', minHeight: { xs: '40em', md: 0 } }}><Tickets d={d} /></Box>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: '0.9em', minHeight: 0 }}>
                        <Team d={d} />
                        <Visits d={d} />
                        <Week d={d} />
                    </Box>
                </Box>
            </>}
        </Box>
    );
};

export default ServiceCallsTvPage;
