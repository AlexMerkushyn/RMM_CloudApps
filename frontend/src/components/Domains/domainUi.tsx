import React from 'react';
import { Box, Chip, Tooltip, Typography } from '@mui/material';
import {
    CheckCircle as OkIcon, Error as FailIcon, Warning as WarnIcon, Info as InfoIcon,
} from '@mui/icons-material';
import type { Health, Severity } from '../../types/domain';
import { daysLeft, expiryColor, fmtDate, HEALTH_HE, SEVERITY_COLOR, SOURCE_HE } from './domainFormat';
import { Help } from './domainHelp';
import { HELP } from './domainHelpText';

/** Small widgets of the domain monitoring pages (labels and formatters: domainFormat.ts). */

/** Date + days-left chip; `note` replaces the chip when there is no date (e.g. "אין אתר"). */
export const ExpiryCell: React.FC<{ date: string | null; note?: string | null; bad?: boolean }> = ({ date, note, bad }) => {
    const days = daysLeft(date);
    if (!date) {
        return <Typography variant="body2" color="text.secondary">{note || '—'}</Typography>;
    }
    return (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <Typography variant="body2">{fmtDate(date)}</Typography>
            <Chip size="small" color={bad ? 'error' : expiryColor(days)}
                label={days !== null && days < 0 ? `פג לפני ${-days} ימים` : `${days} ימים`} />
            {note && <Typography variant="caption" color={bad ? 'error' : 'text.secondary'}>{note}</Typography>}
        </Box>
    );
};

export const HealthChip: React.FC<{ health: Health | null; counts?: Record<Severity, number> | null; size?: 'small' | 'medium' }> = ({ health, counts, size = 'small' }) => {
    if (!health) return <Chip size={size} label="לא נבדק" variant="outlined" />;
    const color = health === 'ok' ? 'success' : health === 'warn' ? 'warning' : 'error';
    const text = counts
        ? [counts.fail ? `${counts.fail} בעיות` : null, counts.warn ? `${counts.warn} אזהרות` : null].filter(Boolean).join(', ') || 'תקין'
        : HEALTH_HE[health];
    return <Chip size={size} color={color} label={text} />;
};

export const SeverityIcon: React.FC<{ severity: Severity; fontSize?: 'small' | 'inherit' | 'medium' }> = ({ severity, fontSize = 'small' }) => {
    const props = { fontSize, color: SEVERITY_COLOR[severity] } as const;
    switch (severity) {
        case 'ok': return <OkIcon {...props} />;
        case 'fail': return <FailIcon {...props} />;
        case 'warn': return <WarnIcon {...props} />;
        default: return <InfoIcon {...props} />;
    }
};

export const SourceChips: React.FC<{ sources: string[] }> = ({ sources }) => (
    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
        {sources.map(s => <Chip key={s} size="small" variant="outlined" label={SOURCE_HE[s] || s} sx={{ height: 20, fontSize: 11 }} />)}
    </Box>
);

/** Left-to-right text (host names, IPs, records) inside the RTL layout. */
export const Ltr: React.FC<{ children: React.ReactNode; mono?: boolean; title?: string }> = ({ children, mono, title }) => {
    const content = (
        <Box component="span" dir="ltr" sx={{ unicodeBidi: 'isolate', fontFamily: mono ? 'monospace' : undefined, overflowWrap: 'anywhere' }}>
            {children}
        </Box>
    );
    return title ? <Tooltip title={title}>{content}</Tooltip> : content;
};

/** «דורש טיפול / מומלץ לשפר / תקין» + the score, with the explanation on hover (domainHelp.tsx). */
export const LevelChip: React.FC<{ health: Health | null | undefined; score?: number | null; size?: 'small' | 'medium' }> = ({ health, score, size = 'small' }) => {
    const key = !health ? 'level_none' : `level_${health}`;
    const color = !health ? 'default' : health === 'ok' ? 'success' : health === 'warn' ? 'warning' : 'error';
    const label = !health ? 'לא נבדק' : health === 'fail' ? 'דורש טיפול' : health === 'warn' ? 'מומלץ לשפר' : 'תקין';
    return (
        <Help k={key} extra={score !== null && score !== undefined ? `ציון: ${score}/100 — ${HELP.score.d}` : undefined}>
            <Chip size={size} color={color} variant={health ? 'filled' : 'outlined'} sx={{ cursor: 'help', fontWeight: 600 }} data-testid="dom-level"
                label={<span>{label}{score !== null && score !== undefined ? <b style={{ marginInlineStart: 6, opacity: 0.9 }}>{score}</b> : null}</span>} />
        </Help>
    );
};

/** DMARC of the list, with what it means. */
export const DmarcChip: React.FC<{ dmarc?: string; mail?: boolean }> = ({ dmarc, mail }) => {
    if (!dmarc || mail === false && dmarc === 'missing') return null;
    const k = ['none', 'quarantine', 'reject', 'missing'].includes(dmarc) ? `dmarc_${dmarc}` : 'dmarc_none';
    const color = dmarc === 'reject' || dmarc === 'quarantine' ? 'success' : dmarc === 'none' ? 'warning' : 'default';
    const label = dmarc === 'missing' ? 'בלי DMARC' : `DMARC ${dmarc}`;
    return <Help k={k}><Chip size="small" variant="outlined" color={color} label={label} sx={{ height: 20, fontSize: 11, cursor: 'help' }} /></Help>;
};

/** Days left as one chip (the date on hover). */
export const DaysChip: React.FC<{ date: string | null; help: string; bad?: boolean; empty?: string }> = ({ date, help, bad, empty = '—' }) => {
    const days = daysLeft(date);
    if (!date || days === null) return <Help k={help}><Typography variant="body2" color="text.secondary" sx={{ cursor: 'help' }}>{empty}</Typography></Help>;
    return (
        <Help k={help} extra={`תאריך: ${fmtDate(date)}`}>
            <Chip size="small" color={bad ? 'error' : expiryColor(days)} sx={{ cursor: 'help', minWidth: 64 }}
                label={days < 0 ? `פג לפני ${-days}` : days === 0 ? 'היום' : `${days} ימים`} />
        </Help>
    );
};
