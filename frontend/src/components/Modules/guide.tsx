/**
 * Building blocks of the setup wizards' explanations (docs/MODULES_HUB.md): numbered steps, a value to copy,
 * a tip / warning, a «what you need» checklist. Plain components — the texts live in catalog.tsx.
 */
import React from 'react';
import { Alert, Box, IconButton, Paper, Tooltip, Typography } from '@mui/material';
import { CheckCircleOutline as CheckIcon, ContentCopy as CopyIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';

export const Lead: React.FC<{ children: React.ReactNode }> = ({ children }) => (
    <Typography variant="body1" sx={{ mb: 2, lineHeight: 1.8 }}>{children}</Typography>
);

/** Numbered instructions — each item a short sentence, optionally with a detail line */
export const Steps: React.FC<{ items: (string | { t: React.ReactNode; d?: React.ReactNode })[] }> = ({ items }) => (
    <Box component="ol" sx={{ m: 0, mb: 2, pr: 0, pl: 0, listStyle: 'none', counterReset: 'step', display: 'grid', gap: 1.25 }}>
        {items.map((it, i) => {
            const o = typeof it === 'string' ? { t: it } : it;
            return (
                <Box component="li" key={i} sx={{ display: 'flex', gap: 1.5, alignItems: 'flex-start' }}>
                    <Box sx={{ flex: '0 0 26px', height: 26, borderRadius: '50%', bgcolor: 'primary.main', color: 'primary.contrastText',
                        display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 700, mt: 0.25 }}>{i + 1}</Box>
                    <Box sx={{ minWidth: 0 }}>
                        <Typography variant="body2" sx={{ lineHeight: 1.8 }}>{o.t}</Typography>
                        {o.d && <Typography variant="caption" color="text.secondary" component="div" sx={{ lineHeight: 1.7 }}>{o.d}</Typography>}
                    </Box>
                </Box>
            );
        })}
    </Box>
);

/** A value the admin pastes elsewhere (a redirect URI, a webhook URL…) */
export const CopyValue: React.FC<{ label: string; value: string; testid?: string }> = ({ label, value, testid }) => {
    const { enqueueSnackbar } = useSnackbar();
    return (
        <Paper variant="outlined" sx={{ p: 1, pl: 1.5, mb: 1.5, display: 'flex', alignItems: 'center', gap: 1, borderRadius: 2, bgcolor: 'action.hover' }}>
            <Box sx={{ minWidth: 0, flex: 1 }}>
                <Typography variant="caption" color="text.secondary">{label}</Typography>
                <Typography variant="body2" dir="ltr" sx={{ fontFamily: 'monospace', wordBreak: 'break-all', textAlign: 'left' }} data-testid={testid}>{value || '—'}</Typography>
            </Box>
            <Tooltip title="העתקה">
                <span><IconButton disabled={!value} aria-label={`העתקת ${label}`}
                    onClick={() => navigator.clipboard?.writeText(value).then(() => enqueueSnackbar('הועתק', { variant: 'success' }), () => undefined)}>
                    <CopyIcon fontSize="small" /></IconButton></span>
            </Tooltip>
        </Paper>
    );
};

export const Tip: React.FC<{ children: React.ReactNode; severity?: 'info' | 'warning' | 'success' }> = ({ children, severity = 'info' }) => (
    <Alert severity={severity} sx={{ mb: 2, '& .MuiAlert-message': { lineHeight: 1.7 } }}>{children}</Alert>
);

/** «What you need before you start» */
export const Checklist: React.FC<{ items: string[] }> = ({ items }) => (
    <Box sx={{ display: 'grid', gap: 0.75 }}>
        {items.map(x => (
            <Box key={x} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                <CheckIcon color="success" sx={{ fontSize: 20, mt: 0.25 }} />
                <Typography variant="body2" sx={{ lineHeight: 1.7 }}>{x}</Typography>
            </Box>
        ))}
    </Box>
);
