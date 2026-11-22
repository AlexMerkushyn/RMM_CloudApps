/** A ticket's state as a chip — one colour per state (svcStyle.STATE_STYLE). */
import React from 'react';
import { Box } from '@mui/material';
import { STATE_STYLE } from './svcStyle';

export const StateChip: React.FC<{ state: string; label: string; size?: 'small' | 'medium' }> = ({ state, label, size = 'small' }) => {
    const s = STATE_STYLE[state] || STATE_STYLE.waiting;
    return (
        <Box component="span" data-state={state} sx={{
            display: 'inline-flex', alignItems: 'center', height: size === 'small' ? 22 : 26, px: 1, borderRadius: '6px', whiteSpace: 'nowrap',
            bgcolor: s.bg, color: s.fg, fontSize: size === 'small' ? 12 : 13, fontWeight: 500, lineHeight: 1,
        }}>{label}</Box>
    );
};
