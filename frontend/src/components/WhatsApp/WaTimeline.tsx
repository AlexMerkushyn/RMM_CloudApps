/**
 * The life of one request as a chat: customer messages (right), bot answers (left, green, with delivery marks),
 * and between them the system / Priority steps and errors. Used by the conversation drawer and the simulator.
 */
import React from 'react';
import { Box, Chip, Tooltip, Typography } from '@mui/material';
import {
    ErrorOutline as ErrorIcon, Settings as SystemIcon, Storage as PriorityIcon,
} from '@mui/icons-material';
import type { WaEvent } from '../../types/whatsapp';
import { DELIVERY_MARK, fmtClock, kindLabel } from './waCommon';

const bubble = (mine: boolean) => ({
    maxWidth: '78%', px: 1.5, py: 1, borderRadius: 2.5, whiteSpace: 'pre-wrap' as const, wordBreak: 'break-word' as const,
    fontSize: 14, lineHeight: 1.55, boxShadow: '0 1px 1px rgba(0,0,0,.08)',
    bgcolor: mine ? '#ffffff' : '#d9fdd3', borderStartStartRadius: mine ? 4 : undefined, borderStartEndRadius: mine ? undefined : 4,
});

export const WaTimeline: React.FC<{ events: WaEvent[]; labels?: Record<string, string>; showSystem?: boolean }> = ({ events, labels = {}, showSystem = true }) => (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, p: 1.5, bgcolor: '#efeae2', borderRadius: 2, minHeight: 120 }}
        data-testid="wa-timeline">
        {events.length === 0 && <Typography variant="body2" color="text.secondary" textAlign="center" py={3}>אין עדיין אירועים</Typography>}
        {events.map(e => {
            if (e.direction === 'in' || e.direction === 'out') {
                const mine = e.direction === 'in';
                return (
                    <Box key={e.id} sx={{ display: 'flex', justifyContent: mine ? 'flex-start' : 'flex-end' }} data-testid={`wa-msg-${e.direction}`}>
                        <Box sx={bubble(mine)}>
                            {!mine && <Typography variant="caption" color="success.dark" fontWeight={700} display="block">{kindLabel(e.kind, labels)}</Typography>}
                            {e.text || <i>({e.kind})</i>}
                            <Typography variant="caption" color="text.secondary" display="block" sx={{ textAlign: 'end', mt: 0.25 }}>
                                {fmtClock(e.created_at)}{!mine && e.delivery ? ` · ${DELIVERY_MARK[e.delivery] || e.delivery}` : ''}
                            </Typography>
                        </Box>
                    </Box>
                );
            }
            if (!showSystem && e.ok) return null;
            const icon = !e.ok || e.direction === 'error' ? <ErrorIcon fontSize="small" color="error" />
                : e.direction === 'priority' ? <PriorityIcon fontSize="small" color="primary" /> : <SystemIcon fontSize="small" color="action" />;
            return (
                <Box key={e.id} sx={{ display: 'flex', justifyContent: 'center' }}>
                    <Tooltip title={e.details ? <pre dir="ltr" style={{ margin: 0, fontSize: 11, whiteSpace: 'pre-wrap' }}>{JSON.stringify(e.details, null, 2)}</pre> : ''}>
                        <Box sx={{
                            display: 'flex', alignItems: 'center', gap: 0.75, px: 1.25, py: 0.5, borderRadius: 2, maxWidth: '92%',
                            bgcolor: !e.ok || e.direction === 'error' ? '#fdecea' : e.direction === 'priority' ? '#e8f0fe' : 'rgba(255,255,255,.75)',
                            fontSize: 12.5,
                        }} data-testid={`wa-sys-${e.direction}`}>
                            {icon}
                            <Chip size="small" label={kindLabel(e.kind, labels)} variant="outlined" sx={{ height: 20, fontSize: 11 }} />
                            <span>{e.text}</span>
                            <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{fmtClock(e.created_at)}</Typography>
                        </Box>
                    </Tooltip>
                </Box>
            );
        })}
    </Box>
);
