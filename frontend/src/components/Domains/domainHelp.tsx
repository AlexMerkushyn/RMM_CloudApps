/**
 * Explanations on hover for every parameter of «מעקב דומיינים» (owner 2026-10-11: «what it is and what this value
 * means»). One place for the texts; `<Help k="...">` wraps a label / chip / value with a tooltip.
 */
import React from 'react';
import { Box, Tooltip, Typography } from '@mui/material';
import { HELP } from './domainHelpText';

/** A label / value with an explanation on hover. */
export const Help: React.FC<{ k: string; children: React.ReactElement; extra?: string }> = ({ k, children, extra }) => {
    const h = HELP[k];
    if (!h) return children;
    return (
        <Tooltip arrow enterDelay={250} title={<Box sx={{ p: 0.25, maxWidth: 320 }}>
            <Typography variant="subtitle2" fontWeight={700}>{h.t}</Typography>
            <Typography variant="body2" sx={{ lineHeight: 1.6 }}>{h.d}</Typography>
            {extra && <Typography variant="caption" component="div" sx={{ mt: 0.5, opacity: 0.85 }}>{extra}</Typography>}
        </Box>}>{children}</Tooltip>
    );
};
