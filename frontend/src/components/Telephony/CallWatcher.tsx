/**
 * The card of a call (docs/asterisc/INTEGRATION_PLAN.md stage 6, owner 2026-11-08: «when answered, in a new tab, the company's «בית»; ask the
 * permission the first time»). One tab of the browser (Web Locks — the others wait their turn) listens to a server-sent-events stream and asks the server
 * when it says a call changed (every 3 seconds when the stream is down, every 30 s as a safety net); when MY call is
 * ANSWERED by my number it opens `/portfolio/<company>/home` in a new tab (mode «auto»), or shows a card with a button («button»), or does
 * nothing («off»). A blocked pop-up becomes a card with the button (a click is allowed to open a tab), and a desktop notification is offered once.
 */
import React, { useEffect, useRef } from 'react';
import { Button } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { useSettings } from '../../contexts/SettingsContext';
import { checkAnyPermission, checkPermission } from '../PermissionGuard';
import type { TpCall } from '../../types/telephony';

const SEEN_KEY = 'pbx_seen_calls';
const ASKED_KEY = 'pbx_notif_asked';
const FRESH_MS = 45_000;                 // a call answered longer ago than this does not open anything (the page was just loaded in the middle of it)
const POLL_MS = 3000;                    // without the stream
const SAFETY_MS = 30_000;                // with the stream (docs/asterisc/INTEGRATION_PLAN.md stage 7: SSE instead of polling)
const STREAM_RETRY_MS = 20_000;

const readSeen = (): string[] => { try { return JSON.parse(localStorage.getItem(SEEN_KEY) || '[]'); } catch { return []; } };
const remember = (id: string) => { try { localStorage.setItem(SEEN_KEY, JSON.stringify([id, ...readSeen()].slice(0, 60))); } catch { /* private mode: the card may show twice */ } };

export const callTarget = (c: TpCall): string | null => (c.company_id && c.company_link ? `/portfolio/${c.company_id}/home` : null);
export const callTitle = (c: TpCall): string => {
    const who = c.employee_name || (c.match === 'many' ? 'כמה אנשים עם המספר הזה' : c.match === 'anonymous' ? 'מספר חסוי' : c.external_number || 'מספר לא מוכר');
    return `${c.direction === 'out' ? 'שיחה יוצאת' : 'שיחה'}: ${who}${c.company_name ? ` · ${c.company_name}` : ''}`;
};

export const CallWatcher: React.FC = () => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const { enqueueSnackbar, closeSnackbar } = useSnackbar();
    const on = !!user && !!user.pbx_extension && isModuleEnabled('telephony') && user.pbx_popup_mode !== 'off'
        && checkAnyPermission(user, ['telephony.calls_own', 'telephony.calls_all'], 'read');
    const svcOn = !!user && isModuleEnabled('service_calls') && checkPermission(user, 'service_calls.work', 'read');   // stage 4a
    const act = useRef<(c: TpCall, mode: string) => void>(() => undefined);

    act.current = (c, mode) => {
        const target = callTarget(c);
        const open = (u: string) => window.open(u, '_blank');
        const card = (hint?: string) => enqueueSnackbar(`${callTitle(c)}${hint ? ` — ${hint}` : ''}`, {
            variant: 'info', persist: true, anchorOrigin: { vertical: 'top', horizontal: 'center' },
            action: key => (
                <>
                    {target && <Button color="inherit" size="small" data-testid="call-open" onClick={() => {
                        open(target);
                        try { if ('Notification' in window && Notification.permission === 'default' && !localStorage.getItem(ASKED_KEY)) { localStorage.setItem(ASKED_KEY, '1'); Notification.requestPermission(); } } catch { /* no notifications */ }
                        closeSnackbar(key);
                    }}>פתח «בית»</Button>}
                    {!target && c.match !== 'one' && <Button color="inherit" size="small" onClick={() => { open('/telephony'); closeSnackbar(key); }}>ליומן השיחות</Button>}
                    {c.match === 'many' && c.candidates.slice(0, 3).map(p => <Button key={p.employee_id} color="inherit" size="small" onClick={() => { open(`/portfolio/${p.company_id}/home`); closeSnackbar(key); }}>{p.full_name}{p.company_name ? ` · ${p.company_name}` : ''}</Button>)}
                    {svcOn && c.direction !== 'internal' && <Button color="inherit" size="small" data-testid="call-svc" onClick={() => { open(`/service-calls?call=${c.id}`); closeSnackbar(key); }}>קריאות פתוחות</Button>}
                    <Button color="inherit" size="small" onClick={() => closeSnackbar(key)}>סגירה</Button>
                </>
            ),
        });
        try {
            if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
                const n = new Notification(callTitle(c), { body: c.external_number || '' });
                n.onclick = () => { window.focus(); if (target) open(target); };
            }
        } catch { /* ignore */ }
        if (mode === 'auto' && target) {
            const w = open(target);
            if (!w) card('הדפדפן חסם פתיחת לשונית — לחצו «פתח» ואשרו חלונות קופצים לאתר הזה');
            else enqueueSnackbar(`${callTitle(c)} — נפתח «בית» של החברה`, { variant: 'info', autoHideDuration: 6000 });
        } else card();
    };

    useEffect(() => {
        if (!on || !user) return undefined;
        let stopped = false;
        let timer: number | undefined;
        let retry: number | undefined;
        let release: (() => void) | undefined;
        let es: EventSource | undefined;
        let streamUp = false;
        let busy = false;
        let pause = 0;
        const check = async () => {
            if (stopped || busy || Date.now() < pause) return;
            busy = true;
            try {
                const live = await api.tpLive();
                if (live.mode === 'off') { pause = Date.now() + 5 * 60_000; }
                else {
                    const now = new Date(live.now).getTime();
                    const seen = readSeen();
                    for (const c of live.items) {
                        if (c.state !== 'answered' || c.ext !== user.pbx_extension || c.direction === 'internal' || seen.includes(c.id)) continue;
                        if (!c.answered_at || now - new Date(c.answered_at).getTime() > FRESH_MS) { remember(c.id); continue; }
                        remember(c.id);
                        act.current(c, live.mode);
                    }
                }
            } catch { pause = Date.now() + 60_000; }                       // the module is off / no connection: look again in a minute
            busy = false;
        };
        // the safety look: every 3 s while there is no stream (the old behaviour), every 30 s while the stream is up (a lost nudge costs at most that)
        const loop = async () => {
            if (stopped) return;
            await check();
            if (!stopped) timer = window.setTimeout(loop, streamUp ? SAFETY_MS : POLL_MS);
        };
        // server-sent events: the server nudges when a call changed; the page then asks /live (nothing about calls travels in the stream). The session cookie goes
        // along; a refusal (401 / 409 / 503) closes it for good, so it is opened again later — meanwhile the 3-second look keeps working.
        const open = () => {
            if (stopped || typeof EventSource === 'undefined') return;
            es = new EventSource('/api/telephony/live/stream', { withCredentials: true });
            es.addEventListener('hello', () => { streamUp = true; void check(); });
            es.addEventListener('tick', () => { void check(); });
            es.onerror = () => {
                streamUp = false;
                if (es && es.readyState === EventSource.CLOSED) { es = undefined; retry = window.setTimeout(open, STREAM_RETRY_MS); }
            };
        };
        const start = () => { timer = window.setTimeout(loop, 500); open(); };
        const locks = (navigator as Navigator & { locks?: { request: (n: string, cb: () => Promise<void>) => Promise<void> } }).locks;
        if (locks) {
            locks.request('pbx-call-watcher', () => new Promise<void>(resolve => { release = resolve; if (!stopped) start(); else resolve(); })).catch(() => undefined);
        } else start();
        return () => { stopped = true; window.clearTimeout(timer); window.clearTimeout(retry); es?.close(); release?.(); };
    }, [on, user?.pbx_extension]);   // eslint-disable-line react-hooks/exhaustive-deps

    return null;
};
