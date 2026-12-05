/**
 * One ticket card that stays current by itself (owner 2026-11-23: after a change or a message the page had to be reloaded by hand).
 * Used by the queue's side panel (SvcTicketPeek) and the ticket page (ServiceCallPage).
 * - every 15 s it reads the card again (our DB only — the API never calls Priority); every 3 s while a write to Priority or a reply
 *   waits in the outbox, and for 30 s after a person's action or «רענון מ-Priority» — so Priority's answer shows up at once;
 * - nothing is read while the browser tab is hidden;
 * - `onChanged` (the queue reloads its rows) only when the state, the owner or the version changed.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { readDraft, saveDraft } from './svcTicketDraft';
import { apiErrorText } from '../../utils/passwords';

export const POLL_MS = 15000;
export const FAST_MS = 3000;
const FAST_FOR_MS = 30000;

const waiting = (t: SvcTicketCard | null) => !!t && (t.outbox.some(o => o.state === 'pending') || t.messages.some(m => m.send_state === 'ממתין'));

export function useSvcTicket(docno: string, onChanged?: () => void) {
    const [t, setT] = useState<SvcTicketCard | null>(null);
    const [err, setErr] = useState('');
    const [tick, setTick] = useState(0);
    const [round, setRound] = useState(0);         // a failed round schedules the next one
    const fastUntil = useRef(0);
    const last = useRef<SvcTicketCard | null>(null);
    const changed = useRef(onChanged);
    useEffect(() => { changed.current = onChanged; }, [onChanged]);
    const take = useCallback((r: SvcTicketCard) => {
        const p = last.current;
        last.current = r;
        setT(r);
        setErr('');
        if (p && p.docno === r.docno && (p.version !== r.version || p.state !== r.state || p.owner_id !== r.owner_id)) changed.current?.();
    }, []);
    useEffect(() => {
        let alive = true;
        api.svcTicket(docno).then(r => { if (alive) take(r); })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאה')); });
        return () => { alive = false; };
    }, [docno, tick, take]);
    useEffect(() => {
        let alive = true;
        const fast = waiting(t) || Date.now() < fastUntil.current;
        const h = window.setTimeout(async () => {
            if (document.hidden) return;                // the visibility handler reads again when the tab comes back
            try { const r = await api.svcTicket(docno); if (alive) take(r); } catch { if (alive) setRound(x => x + 1); }
        }, fast ? FAST_MS : POLL_MS);
        return () => { alive = false; window.clearTimeout(h); };
    }, [docno, t, take, round]);
    // a hidden tab skips its round; coming back reads at once
    useEffect(() => {
        const on = () => { if (!document.hidden) setTick(x => x + 1); };
        document.addEventListener('visibilitychange', on);
        return () => document.removeEventListener('visibilitychange', on);
    }, []);
    const reload = useCallback(() => { fastUntil.current = Date.now() + FAST_FOR_MS; setTick(x => x + 1); changed.current?.(); }, []);
    const onCard = useCallback((c: SvcTicketCard) => { fastUntil.current = Date.now() + FAST_FOR_MS; take(c); changed.current?.(); }, [take]);
    const fast = useCallback(() => { fastUntil.current = Date.now() + FAST_FOR_MS; setTick(x => x + 1); }, []);
    return { t, err, reload, onCard, fast };
}

/** the tab and the writing box follow each other: «התכתבות» ↔ «תשובה ללקוח», «פנימי» ↔ «הערה פנימית» */
export type TicketTab = 'chat' | 'internal' | 'related' | 'time' | 'procedures' | 'timeline';
export type ComposeMode = 'reply' | 'note';

export const useTabAndMode = (docno: string, onSent?: () => void) => {
    // the open tab / writing mode move with the ticket to «דף מלא» and back (owner 2026-12-04, svcTicketDraft.ts)
    const [tab, setTab] = useState<TicketTab>(() => (readDraft(docno).tab as TicketTab) || 'chat');
    const [mode, setMode] = useState<ComposeMode>(() => readDraft(docno).mode || 'reply');
    const [cur, setCur] = useState(docno);
    if (cur !== docno) {            // the side panel switched to another ticket — its own tab / mode
        const d = readDraft(docno);
        setCur(docno); setTab((d.tab as TicketTab) || 'chat'); setMode(d.mode || 'reply');
    }
    useEffect(() => { if (cur === docno) saveDraft(docno, { tab: tab === 'chat' ? undefined : tab, mode: mode === 'reply' ? undefined : mode }); }, [cur, docno, tab, mode]);
    return {
        tab, mode,
        onTab: (x: TicketTab) => { setTab(x); if (x === 'chat') setMode('reply'); if (x === 'internal') setMode('note'); },
        onMode: (m: ComposeMode) => { setMode(m); setTab(m === 'reply' ? 'chat' : 'internal'); },
        onSent: (m: ComposeMode) => { setTab(m === 'reply' ? 'chat' : 'internal'); onSent?.(); },
    };
};

