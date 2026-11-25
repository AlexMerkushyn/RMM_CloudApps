/**
 * «קריאות שירות» — the boards of the special routes «יציאות, מעבדה והצעות» (CONCEPT.md §6, stage 2a). Backend: routers/service_calls.py
 * (`/field`, `/field/plan`, `/field/my`, `/visits/*`, `/lab`, `/quotes`, `/routes/back` and the tickets' `/onsite|quote|lab`).
 * Owner 2026-11-23/24 (the logic): each board its own permission (`service_calls.field` / `.lab` / `.quotes`, the manager of the day
 * too); a ticket is on one board at a time and moves from every stage to every stage; several go back to the queue; what was typed is
 * editable; who is chosen to go out gets the ticket (the server) and uploads the signed delivery note.
 * The look — the owner's «Service Calls Boards» handoff (2026-11-24, design_handoff_service_calls/README.md §12, `Service Calls Boards.dc.html`):
 * one toolbar (a segmented control of the four boards with their counts, the search, a one-line hint), the boards fill the height and
 * each column scrolls on its own, and one side panel docked on the right from 1200px (a drawer below): a record of a board
 * (`?r=visit:12`, `RouteSidePanel`) or, from its «פתיחת הקריאה» / a ticket number, the ticket itself (`?t=`, `TicketPeek`).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Box, CircularProgress, Drawer, InputAdornment, Paper, TextField, Typography, useMediaQuery, useTheme } from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { TicketPeek } from '../components/ServiceCalls/SvcTicketPeek';
import { BoardSeg } from '../components/ServiceCalls/SvcBoardUi';
import { FieldBoard } from '../components/ServiceCalls/SvcBoardField';
import { MyBoard } from '../components/ServiceCalls/SvcBoardMy';
import { LabBoard, QuotesBoard } from '../components/ServiceCalls/SvcBoardKanban';
import { RouteSidePanel } from '../components/ServiceCalls/SvcBoardPanel';
import { type BoardTab, type RouteSel, parseSel, useBoards } from '../components/ServiceCalls/svcBoards';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

const LABEL: Record<BoardTab, string> = { field: 'יציאות לשטח', my: 'היציאה שלי', lab: 'מעבדה', quotes: 'הצעות מחיר' };
const HINT: Record<BoardTab, string> = {
    field: 'מסמנים ביקורים לפי הסדר ← בוחרים טכנאי ← «תכנון»', my: '', lab: 'מכשיר שלא זז 7 ימים — באדום', quotes: 'הצעה שאושרה עוברת למעבדה לבד',
};
const SEARCH: Record<BoardTab, string> = { field: 'חיפוש: כתובת, עיר, לקוח, מספר', my: '', lab: 'חיפוש: מכשיר, לקוח, מספר', quotes: 'חיפוש: לקוח, תיאור, מספר' };
const Loading = () => <Box textAlign="center" py={4}><CircularProgress /></Box>;

const ServiceCallsBoardsPage: React.FC = () => {
    const { user } = useAuth();
    const theme = useTheme();
    const docked = useMediaQuery(theme.breakpoints.up('lg'));
    const [params, setParams] = useSearchParams();
    // each board its own permission (owner 2026-11-23/24); «שיבוץ וניהול» sees them too (the server also lets the manager of the day)
    const lead = checkPermission(user, 'service_calls.assign', 'write');
    const may: Record<BoardTab, boolean> = {
        field: lead || checkPermission(user, 'service_calls.field', 'read'), my: true,
        lab: lead || checkPermission(user, 'service_calls.lab', 'read'), quotes: lead || checkPermission(user, 'service_calls.quotes', 'read'),
    };
    const asked = (params.get('tab') || (may.field ? 'field' : 'my')) as BoardTab;
    const tab: BoardTab = may[asked] ? asked : 'my';
    const t = params.get('t');
    const sel = parseSel(params.get('r'));
    const [q, setQ] = useState('');
    const [day, setDay] = useState('');           // '' = the server's today (Israel), not the browser's
    const [pick, setPick] = useState<number[]>([]);
    const [tech, setTech] = useState(user?.id || '');
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [here, setHere] = useState<Record<string, boolean>>({});
    const [myDay, setMyDay] = useState('');       // «היציאה שלי»'s own date ('' = today), apart from the planning date
    const b = useBoards(may, day, myDay);
    useEffect(() => {
        api.svcPeople().then(setPeople).catch(() => undefined);
        api.svcPresence().then(r => setHere(Object.fromEntries(r.team.map(p => [p.user_id, p.on_shift])))).catch(() => undefined);
    }, []);
    const go = useCallback((next: Record<string, string | null>) => {
        setParams(prev => {
            const p = new URLSearchParams(prev);
            Object.entries(next).forEach(([k, v]) => (v ? p.set(k, v) : p.delete(k)));
            return p;
        });
    }, [setParams]);
    const openSel = (s: RouteSel) => go({ r: `${s.kind}:${s.id}`, t: null });
    const openTicket = (docno: string) => go({ t: docno });
    const closeT = useCallback(() => go({ t: null }), [go]);
    const closeR = useCallback(() => go({ r: null }), [go]);
    const open = !!(t || sel);
    useEffect(() => {      // Esc: the ticket first (back to the record), then the record — not while a dialog / menu is open
        if (!open || !docked) return undefined;
        const h = (e: KeyboardEvent) => {
            if (e.key !== 'Escape' || document.querySelector('.MuiModal-root:not(.MuiModal-hidden)')) return;
            if (t) closeT(); else closeR();
        };
        window.addEventListener('keydown', h);
        return () => window.removeEventListener('keydown', h);
    }, [open, t, docked, closeT, closeR]);
    const counts: Record<BoardTab, number | undefined> = { field: b.field?.pool.length, my: b.my?.visits.filter(v => v.status !== 'cancelled').length, lab: b.lab?.jobs.length, quotes: b.quotes?.quotes.length };
    const tabs = (Object.keys(LABEL) as BoardTab[]).filter(k => may[k]).map(k => ({ key: k, label: LABEL[k], count: counts[k] }));
    const techName = people.find(p => p.id === tech)?.name || '';
    const panel = t ? <TicketPeek docked={docked} docno={t} onClose={closeT} onChanged={b.reload} />
        : sel ? <RouteSidePanel sel={sel} field={b.field} my={b.my} lab={b.lab} quotes={b.quotes} pick={pick} setPick={setPick} techName={techName}
            onClose={closeR} onTicket={openTicket} reload={b.reload} /> : null;
    const board = tab === 'field' ? (b.field ? <FieldBoard data={b.field} q={q} day={day} setDay={setDay} pick={pick} setPick={setPick} tech={tech} setTech={setTech}
        people={people} here={here} sel={sel} onOpen={openSel} onTicket={openTicket} reload={b.reload} /> : <Loading />)
        : tab === 'my' ? (b.my ? <MyBoard data={b.my} day={myDay} setDay={setMyDay} reload={b.reload} onTicket={openTicket} /> : <Loading />)
            : tab === 'lab' ? (b.lab ? <LabBoard data={b.lab} q={q} sel={sel} onOpen={openSel} onTicket={openTicket} reload={b.reload} /> : <Loading />)
                : (b.quotes ? <QuotesBoard data={b.quotes} q={q} sel={sel} onOpen={openSel} onTicket={openTicket} reload={b.reload} /> : <Loading />);
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-boards">
            <SvcModuleNav />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', mb: 2 }}>
                <BoardSeg tabs={tabs} value={tab} onChange={k => { setQ(''); go({ tab: k, t: null, r: null }); }} />
                {tab !== 'my' && <TextField size="small" value={q} onChange={e => setQ(e.target.value)} placeholder={SEARCH[tab]} inputProps={{ 'aria-label': 'חיפוש', 'data-testid': 'svc-board-search' }}
                    sx={{ width: { xs: '100%', sm: 300 }, '& .MuiOutlinedInput-root': { borderRadius: '10px', bgcolor: '#fff' } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />}
                <Box sx={{ flex: 1 }} />
                {HINT[tab] && <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>{HINT[tab]}</Typography>}
            </Box>
            <Box sx={{ display: 'flex', gap: 2, height: { md: 'calc(100vh - 290px)' }, minHeight: { md: 520 } }}>
                {panel && docked && (
                    <Paper variant="outlined" sx={{ ...cardSx, width: t ? { lg: 500, xl: 540 } : 440, flexShrink: 0, height: '100%', overflow: 'hidden' }} data-testid="svc-peek-dock">
                        {panel}
                    </Paper>
                )}
                <Box sx={{ flex: 1, minWidth: 0, minHeight: 0 }}>{board}</Box>
            </Box>
            {!docked && (
                <Drawer anchor="left" open={!!panel} onClose={() => (t ? closeT() : closeR())} slotProps={{ paper: { sx: { width: { xs: '100vw', sm: t ? 540 : 460 }, boxShadow: '0 8px 24px rgba(0,168,232,.16)' } } }} data-testid="svc-peek-drawer">
                    {panel}
                </Drawer>
            )}
        </Box>
    );
};

export default ServiceCallsBoardsPage;
