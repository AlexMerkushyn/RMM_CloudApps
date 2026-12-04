/**
 * The side panel of a ticket. Opens on the RIGHT (owner 2026-11-22; under the RTL theme the drawer is `anchor="left"`). On a wide screen it is
 * `docked` — a column beside the page that narrows it instead of covering it; narrower — a drawer.
 * Owner 2026-11-24, the «Service Calls v3» handoff (design_handoff_service_calls/README.md §2, §5, §6):
 *   header (fixed) — the number, VIP, state and the icon buttons («תזכורת ביומן Outlook», «העתקת קישור לקריאה» — owner 2026-12-04,
 *   «רענון מ-Priority», «דף מלא», close); the subject; customer · contact · phone + dial;
 *   body (scrolls) — the work zone (SLA, hand-over, the route card, the main buttons with «עוד», the writes to Priority), «פרטי הקריאה» folded
 *   (the details with the Priority status, labels, followers), the tabs «התכתבות» / «פנימי» / «קשור» / «זמנים» / «ציר זמן»;
 *   footer (fixed) — one writing box, «תשובה ללקוח» / «הערה פנימית» (`TicketComposer`); after sending, the matching tab and the end of the list.
 * The same parts as the page (SvcTicketView.tsx) — the same API, the same server checks. The card reads itself again (`useSvcTicket`).
 * `PeekDrawer` — the panel as a drawer over another page; `PeekLayout` — docked beside a page from 1200px, the drawer below (the dashboard,
 * «היום שלי»: one way to open a ticket everywhere, owner 2026-11-24).
 */
import React, { useEffect, useRef, useState } from 'react';
import { Link as RouterLink, useLocation } from 'react-router-dom';
import { Alert, Box, CircularProgress, Collapse, Drawer, IconButton, Paper, Tooltip, Typography, useMediaQuery, useTheme } from '@mui/material';
import { Close as CloseIcon, ExpandLess as LessIcon, ExpandMore as ExpandIcon, OpenInFull as OpenIcon } from '@mui/icons-material';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { SlaBars } from './SvcSla';
import { FollowBar } from './SvcTeam';
import { LabelsBar } from './SvcLabels';
import { PriorityRefreshButton, TicketBadges, TicketDetailsGrid, TicketMeta, TicketTabs, TicketWork } from './SvcTicketView';
import { CalendarReminder, CopyTicketLink } from './SvcTicketShare';
import { TicketComposer } from './SvcComposer';
import { useSvcTicket, useTabAndMode } from './useSvcTicket';
import { dt } from './svcTicketUtil';
import { SVC, cardSx } from './svcStyle';

const ICON = { width: 32, height: 32 } as const;

export const TicketPeek: React.FC<{ docno: string; onClose: () => void; onChanged: () => void; docked?: boolean }> = ({ docno, onClose, onChanged, docked }) => {
    const { user } = useAuth();
    const here = useLocation();        // «דף מלא» → its «חזרה» comes back here (owner 2026-11-25)
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const [details, setDetails] = useState(false);
    const body = useRef<HTMLDivElement>(null);
    const { t, err, reload, onCard, fast } = useSvcTicket(docno, onChanged);     // reads itself again (owner 2026-11-23)
    const tm = useTabAndMode(docno, () => setTimeout(() => body.current?.scrollTo({ top: body.current.scrollHeight, behavior: 'smooth' }), 80));
    const ready = t && t.docno === docno;
    return (
        <Box sx={{ width: docked ? '100%' : { xs: '100vw', sm: 540 }, height: '100%', display: 'flex', flexDirection: 'column' }} data-testid="svc-peek" data-docked={docked ? '1' : '0'}>
            <Box sx={{ px: 2, py: 1.5, borderBottom: 1, borderColor: SVC.border, flexShrink: 0 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                    {ready ? <TicketBadges t={t} /> : <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}><bdi dir="ltr">{docno}</bdi></Typography>}
                    <Box sx={{ flex: 1 }} />
                    {ready && <CalendarReminder t={t} icon />}
                    <CopyTicketLink docno={docno} icon />
                    <PriorityRefreshButton docno={docno} onQueued={fast} icon />
                    <Tooltip title="דף מלא"><IconButton component={RouterLink} to={`/service-calls/ticket/${encodeURIComponent(docno)}`} state={{ from: here.pathname + here.search }} aria-label="דף מלא" data-testid="svc-open-page" sx={ICON}><OpenIcon sx={{ fontSize: 18 }} /></IconButton></Tooltip>
                    <Tooltip title="סגירה (Esc)"><IconButton aria-label="סגירה" onClick={onClose} sx={ICON}><CloseIcon sx={{ fontSize: 20 }} /></IconButton></Tooltip>
                </Box>
                {ready && <>
                    <Typography sx={{ fontSize: 18, fontWeight: 600, mt: 0.5, lineHeight: 1.35 }}>{t.details || '—'}</Typography>
                    <TicketMeta t={t} onReload={reload} />
                </>}
            </Box>
            <Box ref={body} sx={{ flex: 1, overflowY: 'auto' }}>
                {err ? <Box sx={{ p: 2 }}><Alert severity="error">{err}</Alert></Box> : !ready ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                    <Box sx={{ px: 2, py: '14px', borderBottom: 1, borderColor: SVC.border }} data-testid="svc-work">
                        <SlaBars t={t} />
                        <TicketWork t={t} onCard={onCard} reload={reload} peek />
                        {!t.can_work && t.state === 'waiting' && t.wait_reason_label && <Typography sx={{ fontSize: 13.5, mt: 1 }}>ממתינה: {t.wait_reason_label}{t.follow_up_at ? ` · עד ${dt(t.follow_up_at)}` : ''}</Typography>}
                        {!t.can_work && t.owner && <Typography sx={{ fontSize: 13.5, color: 'text.secondary', mt: 0.5 }}>בטיפול של {t.owner}</Typography>}
                    </Box>
                    <Box sx={{ borderBottom: 1, borderColor: SVC.border }}>
                        <Box role="button" tabIndex={0} aria-expanded={details} onClick={() => setDetails(!details)} onKeyDown={e => { if (e.key === 'Enter') setDetails(!details); }} data-testid="svc-peek-details"
                            sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2, py: 1.25, cursor: 'pointer', '&:hover': { bgcolor: SVC.elevated } }}>
                            <Typography sx={{ fontSize: 14.5, fontWeight: 600 }}>פרטי הקריאה</Typography>
                            <Typography sx={{ fontSize: 12.5, color: SVC.hint, flex: 1 }}>Priority, חוזה, תוויות</Typography>
                            {details ? <LessIcon fontSize="small" /> : <ExpandIcon fontSize="small" />}
                        </Box>
                        <Collapse in={details} unmountOnExit>
                            <Box sx={{ px: 2, pb: 2 }}>
                                <TicketDetailsGrid t={t} owner />
                                <Box sx={{ mt: 1.5 }}>
                                    <LabelsBar t={t} canWrite={canWrite} onCard={onCard} />
                                    <FollowBar t={t} onCard={onCard} />
                                </Box>
                            </Box>
                        </Collapse>
                    </Box>
                    <TicketTabs t={t} onCard={onCard} reload={reload} pad={{ px: 2 }} tab={tm.tab} onTab={tm.onTab} procTab />
                </>}
            </Box>
            {ready && t.can_work && <Box sx={{ flexShrink: 0 }}><TicketComposer key={t.docno} t={t} mode={tm.mode} onMode={tm.onMode} onCard={onCard} onSent={tm.onSent} footer /></Box>}
        </Box>
    );
};

/** the panel over another page (owner 2026-11-23) — the RTL theme flips the anchor: «left» opens on the right side */
export const PeekDrawer: React.FC<{ docno: string | null; onClose: () => void; onChanged: () => void }> = ({ docno, onClose, onChanged }) => (
    <Drawer anchor="left" open={!!docno} onClose={onClose} slotProps={{ paper: { sx: { boxShadow: '0 8px 24px rgba(0,168,232,.16)' } } }} data-testid="svc-peek-drawer">
        {docno && <TicketPeek docno={docno} onClose={onClose} onChanged={onChanged} />}
    </Drawer>
);

/** a page with the ticket panel docked on its right from 1200px (the page narrows), a drawer below that (owner 2026-11-24) */
export const PeekLayout: React.FC<{ docno: string | null; onClose: () => void; onChanged: () => void; children: React.ReactNode }> = ({ docno, onClose, onChanged, children }) => {
    const theme = useTheme();
    const docked = useMediaQuery(theme.breakpoints.up('lg'));
    useEffect(() => {      // Esc closes the docked panel (not while a dialog / menu of it is open)
        if (!docno || !docked) return undefined;
        const h = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.MuiModal-root:not(.MuiModal-hidden)')) onClose(); };
        window.addEventListener('keydown', h);
        return () => window.removeEventListener('keydown', h);
    }, [docno, docked, onClose]);
    return (
        <>
            <Box sx={{ display: 'flex', gap: 2, alignItems: 'flex-start' }}>
                {docno && docked && (
                    <Paper variant="outlined" sx={{ ...cardSx, width: { lg: 500, xl: 540 }, flexShrink: 0, position: 'sticky', top: 16, height: 'calc(100vh - 120px)', overflow: 'hidden' }} data-testid="svc-peek-dock">
                        <TicketPeek docked docno={docno} onClose={onClose} onChanged={onChanged} />
                    </Paper>
                )}
                <Box sx={{ flex: 1, minWidth: 0 }}>{children}</Box>
            </Box>
            <PeekDrawer docno={docked ? null : docno} onClose={onClose} onChanged={onChanged} />
        </>
    );
};
