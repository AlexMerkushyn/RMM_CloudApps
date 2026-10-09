/**
 * Pieces of the Microsoft 365 insight screens (docs/m365/SECURITY.md): the health ring, severity chip, a sparkline,
 * the findings list (what is wrong, why it matters, what to do, who / what, a link to the Microsoft admin page) and the
 * «why is this empty» note of a part the tenant did not allow.
 */
import React, { useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Paper, Table, TableBody, TableCell, TableRow, Tooltip, Typography,
} from '@mui/material';
import { ExpandMore, OpenInNew } from '@mui/icons-material';
import type { M365Finding, M365Health } from '../../types/m365';
import { CATEGORY, NEEDS, SEV, scoreColor } from './m365Util';

export const HealthRing: React.FC<{ health: M365Health | null | undefined; size?: number }> = ({ health, size = 96 }) => {
    if (!health) return <Typography variant="caption" color="text.secondary">אין עדיין נתונים</Typography>;
    return (
        <Tooltip title={`ציון מצב: ${health.score} מתוך 100 (${health.grade}) — מחושב מהממצאים: ${Object.entries(health.counts).filter(([, n]) => n).map(([k, n]) => `${SEV[k]?.label} ${n}`).join(', ') || 'אין'}`}>
            <Box sx={{ position: 'relative', width: size, height: size, flexShrink: 0 }} data-testid="m365-health">
                <CircularProgress variant="determinate" value={100} size={size} thickness={4} sx={{ color: 'action.hover', position: 'absolute' }} />
                <CircularProgress variant="determinate" value={health.score} size={size} thickness={4} sx={{ color: scoreColor(health.score), position: 'absolute' }} />
                <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center' }}>
                    <Box>
                        <Typography fontWeight={800} fontSize={size / 3.4} lineHeight={1} color={scoreColor(health.score)}>{health.score}</Typography>
                        <Typography variant="caption" color="text.secondary">ציון {health.grade}</Typography>
                    </Box>
                </Box>
            </Box>
        </Tooltip>
    );
};

export const SevChip: React.FC<{ s: string; size?: 'small' | 'medium' }> = ({ s, size = 'small' }) => {
    const v = SEV[s] || SEV.info;
    return <Chip size={size} label={v.label} color={v.color} variant={s === 'critical' || s === 'high' ? 'filled' : 'outlined'} sx={{ height: 22, fontWeight: 600 }} />;
};

/** A small trend line (2px, one series, the last value labelled); points with no value are skipped. */
export const Sparkline: React.FC<{ values: (number | null | undefined)[]; labels?: string[]; color?: string; height?: number; suffix?: string; testid?: string }> =
    ({ values, labels = [], color = '#1565c0', height = 42, suffix = '', testid }) => {
        const pts = values.map((v, i) => [i, v] as const).filter((p): p is readonly [number, number] => typeof p[1] === 'number');
        if (pts.length < 2) return <Typography variant="caption" color="text.secondary">אין עדיין היסטוריה</Typography>;
        const w = 200, min = Math.min(...pts.map(p => p[1])), max = Math.max(...pts.map(p => p[1])), span = max - min || 1;
        const x = (i: number) => (i / Math.max(1, values.length - 1)) * (w - 8) + 4;
        const y = (v: number) => height - 6 - ((v - min) / span) * (height - 14);
        const last = pts[pts.length - 1];
        return (
            <Box sx={{ width: '100%' }} data-testid={testid}>
                <svg viewBox={`0 0 ${w} ${height}`} width="100%" height={height} role="img" aria-label={`מגמה: ${pts.map(p => p[1]).join(', ')}`}>
                    <polyline fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" points={pts.map(([i, v]) => `${x(i)},${y(v)}`).join(' ')} />
                    {pts.map(([i, v]) => (
                        <circle key={i} cx={x(i)} cy={y(v)} r={i === last[0] ? 3.5 : 6} fill={i === last[0] ? color : 'transparent'}>
                            <title>{`${labels[i] || ''}: ${v}${suffix}`}</title>
                        </circle>
                    ))}
                </svg>
            </Box>
        );
    };

export const Needs: React.FC<{ part: string; children?: React.ReactNode }> = ({ part, children }) => (
    <Alert severity="info" variant="outlined" sx={{ py: 0 }}>
        <Typography variant="body2">{children || 'אין נתונים לחלק הזה.'} נדרש: {NEEDS[part] || part}.</Typography>
    </Alert>
);

export const FindingsList: React.FC<{ findings: M365Finding[]; empty?: string; dense?: boolean }> = ({ findings, empty = 'לא נמצאו בעיות 👍', dense }) => {
    const [open, setOpen] = useState<string | false>(false);
    if (!findings.length) return <Alert severity="success">{empty}</Alert>;
    return (
        <Box data-testid="m365-findings">
            {findings.map(f => (
                <Accordion key={f.key} disableGutters expanded={open === f.key} onChange={(_, e) => setOpen(e ? f.key : false)} variant="outlined"
                    sx={{ '&:before': { display: 'none' }, mb: 0.75, borderRadius: '12px !important', borderInlineStart: `4px solid ${SEV[f.severity]?.dot}` }}>
                    <AccordionSummary expandIcon={<ExpandMore />} sx={{ minHeight: dense ? 40 : 48, '& .MuiAccordionSummary-content': { my: dense ? 0.5 : 1, alignItems: 'center', gap: 1, flexWrap: 'wrap' } }}>
                        <SevChip s={f.severity} />
                        <Typography fontWeight={600} sx={{ flex: 1, minWidth: 200 }}>{f.title}</Typography>
                        <Chip size="small" variant="outlined" label={CATEGORY[f.category] || f.category} sx={{ height: 20 }} />
                    </AccordionSummary>
                    <AccordionDetails sx={{ pt: 0 }}>
                        {f.detail && <Typography variant="body2" sx={{ mb: 1 }}>{f.detail}</Typography>}
                        {f.advice && <Alert severity="info" icon={false} sx={{ mb: 1, py: 0.25 }}><b>מה לעשות: </b>{f.advice}</Alert>}
                        {f.items.length > 0 && (
                            <Paper variant="outlined" sx={{ maxHeight: 260, overflow: 'auto', borderRadius: 2 }}>
                                <Table size="small"><TableBody>
                                    {f.items.map((i, n) => (
                                        <TableRow key={n}>
                                            <TableCell>{i.name}</TableCell>
                                            <TableCell dir="ltr" sx={{ color: 'text.secondary', textAlign: 'end' }}>{i.upn || ''}</TableCell>
                                            <TableCell sx={{ color: 'text.secondary' }}>{i.extra || ''}</TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody></Table>
                                {f.count > f.items.length && <Typography variant="caption" color="text.secondary" sx={{ p: 1, display: 'block' }}>ועוד {f.count - f.items.length}…</Typography>}
                            </Paper>
                        )}
                        {f.link && <Button size="small" href={f.link} target="_blank" rel="noreferrer" endIcon={<OpenInNew fontSize="small" />} sx={{ mt: 1 }}>פתיחה במרכז הניהול של Microsoft</Button>}
                    </AccordionDetails>
                </Accordion>
            ))}
        </Box>
    );
};

export const Section: React.FC<{ title: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; span?: boolean; testid?: string }> =
    ({ title, actions, children, span, testid }) => (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, gridColumn: span ? { lg: '1 / -1' } : undefined, minWidth: 0 }} data-testid={testid}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.25, flexWrap: 'wrap' }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>{title}</Typography>
                {actions}
            </Box>
            {children}
        </Paper>
    );
