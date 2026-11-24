/**
 * The queue's side panel of a ticket. Opens from the RIGHT (owner 2026-11-22). On a wide screen it is `docked`: a column beside the
 * queue that narrows the table instead of covering it (owner 2026-11-22, the «Service Calls v2» design); narrower — a drawer. Owner 2026-11-22: it works like the card of the
 * «Service Calls v2» design — and «דף מלא» still opens the full ticket page (/service-calls/ticket/:docno).
 * A fixed header (number, VIP, state, Priority, «דף מלא», close; the subject and a meta line), then a scrolling body:
 *   1. the work zone — the SLA bars, the main buttons with «עוד», the writes to Priority;
 *   2. «פרטי הקריאה» folded (the details, labels / followers, the special routes, devices, calls, «עדכון ללקוח», Claude);
 *   3. the tabs «התכתבות» / «פנימי» / «זמנים» / «ציר זמן» (their row stays on top while scrolling).
 * The same parts as the page (SvcTicketView.tsx) — the same API, the same server checks. The card reads itself again (`useSvcTicket`:
 * every 15 s, every 3 s while a write waits) and «רענון מ-Priority» reads this ticket from Priority (owner 2026-11-23).
 * `PeekDrawer`: the same panel as a drawer over another page — «יציאות לשטח», «היציאה שלי», «מעבדה», «הצעות מחיר» and «היום שלי» open
 * a ticket beside them instead of leaving for the queue (owner 2026-11-23).
 */
import React, { useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, Collapse, Drawer, IconButton, Tooltip, Typography } from '@mui/material';
import { Close as CloseIcon, ExpandLess as LessIcon, ExpandMore as ExpandIcon, OpenInFull as OpenIcon } from '@mui/icons-material';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { SlaBars } from './SvcSla';
import { RoutePanels } from './SvcRoutes';
import { CallsBlock } from './SvcCalls';
import { DevicesBlock } from './SvcDevices';
import { FollowBar } from './SvcTeam';
import { LabelsBar } from './SvcLabels';
import { AssistPanel } from './SvcAssist';
import { NoticePanel } from './SvcNotice';
import { PriorityRefreshButton, TicketBadges, TicketDetailsGrid, TicketMeta, TicketTabs, TicketWork } from './SvcTicketView';
import { useSvcTicket } from './useSvcTicket';
import { SVC } from './svcStyle';

export const TicketPeek: React.FC<{ docno: string; onClose: () => void; onChanged: () => void; docked?: boolean }> = ({ docno, onClose, onChanged, docked }) => {
    const { user } = useAuth();
    const canWrite = checkPermission(user, 'service_calls.work', 'write');
    const [details, setDetails] = useState(false);
    const { t, err, reload, onCard, fast } = useSvcTicket(docno, onChanged);     // reads itself again (owner 2026-11-23)
    const ready = t && t.docno === docno;
    return (
        <Box sx={{ width: docked ? '100%' : { xs: '100vw', sm: 560 }, height: '100%', display: 'flex', flexDirection: 'column' }} data-testid="svc-peek" data-docked={docked ? '1' : '0'}>
            <Box sx={{ px: 2.5, pt: 1.75, pb: 1.5, borderBottom: 1, borderColor: SVC.border, flexShrink: 0 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    {ready ? <TicketBadges t={t} /> : <Typography sx={{ fontFamily: SVC.mono, fontSize: 13, color: 'text.secondary' }}><bdi dir="ltr">{docno}</bdi></Typography>}
                    <Box sx={{ flex: 1 }} />
                    <PriorityRefreshButton docno={docno} onQueued={fast} />
                    <Tooltip describeChild title="דף מלא — פתיחת הקריאה בדף משלה, על כל המסך">
                        <Button component={RouterLink} to={`/service-calls/ticket/${encodeURIComponent(docno)}`} size="small" variant="outlined" startIcon={<OpenIcon sx={{ fontSize: 16 }} />}
                            data-testid="svc-open-page" sx={{ height: 30 }}>דף מלא</Button>
                    </Tooltip>
                    <Tooltip describeChild title="סגירת החלון וחזרה לתור (Esc)"><IconButton size="small" aria-label="סגירה" onClick={onClose}><CloseIcon fontSize="small" /></IconButton></Tooltip>
                </Box>
                {ready && <>
                    <Typography sx={{ fontSize: 19, fontWeight: 600, mt: 0.75, lineHeight: 1.35 }}>{t.details || '—'}</Typography>
                    <TicketMeta t={t} onReload={reload} />
                </>}
            </Box>
            <Box sx={{ flex: 1, overflowY: 'auto' }}>
                {err ? <Box sx={{ p: 2.5 }}><Alert severity="error">{err}</Alert></Box> : !ready ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                    <Box sx={{ px: 2.5, py: 1.75, borderBottom: 1, borderColor: SVC.border }} data-testid="svc-work">
                        <SlaBars t={t} />
                        {t.state === 'waiting' && t.wait_reason_label && !t.can_work && <Typography variant="body2" sx={{ mb: 1 }} title="למה הקריאה ממתינה">ממתינה: {t.wait_reason_label}</Typography>}
                        <TicketWork t={t} onCard={onCard} reload={reload} />
                        {!t.can_work && t.owner && <Typography variant="body2" color="text.secondary" title="הקריאה אצל טכנאי אחר — רק הוא מעביר אותה הלאה">בטיפול של {t.owner}</Typography>}
                    </Box>
                    <Box sx={{ borderBottom: 1, borderColor: SVC.border }}>
                        <Tooltip describeChild title={details ? 'קיפול פרטי הקריאה' : 'פתיחת פרטי הקריאה: הפרטים מ-Priority, תוויות ומעקב, הגעה / מעבדה / הצעת מחיר, ציוד, שיחות ועוד'} placement="top">
                        <Box role="button" tabIndex={0} onClick={() => setDetails(!details)} onKeyDown={e => { if (e.key === 'Enter') setDetails(!details); }} data-testid="svc-peek-details"
                            sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2.5, py: 1.25, cursor: 'pointer', '&:hover': { bgcolor: SVC.elevated } }}>
                            <Typography sx={{ fontSize: 14.5, fontWeight: 600 }}>פרטי הקריאה</Typography>
                            <Typography sx={{ fontSize: 12.5, color: SVC.hint, flex: 1 }}>לקוח, חוזה, מכשיר, תוויות</Typography>
                            {details ? <LessIcon fontSize="small" /> : <ExpandIcon fontSize="small" />}
                        </Box>
                        </Tooltip>
                        <Collapse in={details} unmountOnExit>
                            <Box sx={{ px: 2.5, pb: 2 }}>
                                <TicketDetailsGrid t={t} owner />
                                <Box sx={{ mt: 2 }}>
                                    <LabelsBar t={t} canWrite={canWrite} onCard={onCard} />
                                    <FollowBar t={t} onCard={onCard} />
                                </Box>
                                <Box sx={{ mt: 1.5 }}>
                                    <RoutePanels t={t} reload={reload} />
                                    <DevicesBlock t={t} onCard={onCard} />
                                    <CallsBlock t={t} onCard={onCard} />
                                    <NoticePanel t={t} onCard={onCard} />
                                    <AssistPanel t={t} />
                                </Box>
                            </Box>
                        </Collapse>
                    </Box>
                    <TicketTabs t={t} onCard={onCard} reload={reload} pad={{ px: 2.5 }} />
                </>}
            </Box>
        </Box>
    );
};

/** the panel over another page (owner 2026-11-23) — the RTL theme flips the anchor: «left» opens on the right side */
export const PeekDrawer: React.FC<{ docno: string | null; onClose: () => void; onChanged: () => void }> = ({ docno, onClose, onChanged }) => (
    <Drawer anchor="left" open={!!docno} onClose={onClose} slotProps={{ paper: { sx: { boxShadow: '0 8px 24px rgba(0,168,232,.16)' } } }} data-testid="svc-peek-drawer">
        {docno && <TicketPeek docno={docno} onClose={onClose} onChanged={onChanged} />}
    </Drawer>
);
