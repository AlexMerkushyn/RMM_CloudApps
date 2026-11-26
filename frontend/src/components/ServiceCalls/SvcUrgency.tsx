/**
 * «דחיפות» of a ticket (owner 2026-11-25): the queue's column and the card's chip. The level is computed by the server
 * (services/service_calls/urgency.py — SLA, VIP, the waiting time; or set by hand); the screen only shows it. Who has
 * «קביעת דחיפות» (`service_calls.urgency`) clicks it and chooses a level or «אוטומטית».
 */
import React, { useState } from 'react';
import { Box, ButtonBase, Divider, ListItemIcon, ListItemText, Menu, MenuItem, Tooltip } from '@mui/material';
import { Check as CheckIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcUrgency } from '../../types/serviceCalls';
import { SVC } from './svcStyle';

/** owner 2026-11-26: «רגילה» green, «גבוהה» brown, «בהול» red (the server's urgency.LEVELS — keep equal) */
const URGENCY_COLOR: Record<number, string> = { 1: SVC.ok, 2: SVC.brown, 3: SVC.bad };
const LABEL: Record<number, string> = { 1: 'רגילה', 2: 'גבוהה', 3: 'בהול' };

const tip = (u: SvcUrgency): string => {
    const why = u.why.length ? u.why.join(' · ') : 'אין סיבה להעלות — נפתחה לא מזמן, ה-SLA בזמן';
    return u.manual
        ? `נקבעה ידנית${u.by ? ` ע״י ${u.by}` : ''}: ${u.label}. בחישוב האוטומטי: ${LABEL[u.auto]} (${why})`
        : `אוטומטית: ${why}`;
};

export const UrgencyChip: React.FC<{ docno: string; u: SvcUrgency | null | undefined; can: boolean; onChanged: () => void; compact?: boolean }> = ({ docno, u, can, onChanged, compact }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [busy, setBusy] = useState(false);
    if (!u) return null;
    const color = URGENCY_COLOR[u.level];
    const set = async (level: number | null) => {
        setAnchor(null);
        setBusy(true);
        try { await api.svcUrgency(docno, level); onChanged(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    const body = (
        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, fontSize: 13, color: 'text.primary', whiteSpace: 'nowrap' }}>
            <Box component="span" sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: color, flexShrink: 0, ...(u.manual ? { outline: `2px solid ${color}`, outlineOffset: 2 } : {}) }} />
            {!compact && <span>{u.label}</span>}
        </Box>
    );
    return (
        <>
            <Tooltip describeChild title={tip(u) + (can ? ' — לחיצה: שינוי' : '')}>
                {can
                    ? <ButtonBase disabled={busy} onClick={e => { e.stopPropagation(); setAnchor(e.currentTarget); }} data-testid="svc-urgency" data-level={u.level} aria-label={`דחיפות: ${u.label}`}
                        sx={{ borderRadius: '12px', px: 0.75, py: 0.25, '&:hover': { bgcolor: SVC.sky } }}>{body}</ButtonBase>
                    : <Box component="span" data-testid="svc-urgency" data-level={u.level} aria-label={`דחיפות: ${u.label}`}>{body}</Box>}
            </Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} onClick={e => e.stopPropagation()}>
                <MenuItem onClick={() => set(null)} data-testid="svc-urgency-auto">
                    <ListItemIcon>{!u.manual && <CheckIcon fontSize="small" />}</ListItemIcon>
                    <ListItemText primary="אוטומטית" secondary={`לפי SLA, VIP וזמן ההמתנה — עכשיו ${LABEL[u.auto]}`} />
                </MenuItem>
                <Divider />
                {[3, 2, 1].map(l => (
                    <MenuItem key={l} onClick={() => set(l)} data-testid={`svc-urgency-${l}`}>
                        <ListItemIcon>{u.manual && u.level === l ? <CheckIcon fontSize="small" /> : <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: URGENCY_COLOR[l], ml: 0.75 }} />}</ListItemIcon>
                        <ListItemText primary={LABEL[l]} />
                    </MenuItem>
                ))}
            </Menu>
        </>
    );
};
