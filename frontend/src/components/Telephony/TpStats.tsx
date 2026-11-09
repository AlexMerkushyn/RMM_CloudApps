/**
 * «סטטיסטיקה» — numbers of the PBX calls (docs/asterisc/INTEGRATION_PLAN.md stage 7, ideas F and G): minutes per company, calls per technician, load by hour
 * and weekday, the share of missed calls, the average time to answer. For who sees all calls; computed by the server over the last N days.
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, MenuItem, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { Link } from 'react-router-dom';
import { api } from '../../api/client';
import type { TpStats } from '../../types/telephony';

const DAYS = ['ראשון', 'שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת'];
const wd = (pyWeekday: number) => DAYS[(pyWeekday + 1) % 7];            // python: Mon 0 … Sun 6 → Sunday first
const mins = (s: number) => `${Math.round(s / 60)} ד׳`;

const Tile: React.FC<{ label: string; value: React.ReactNode; id: string }> = ({ label, value, id }) => (
    <Paper variant="outlined" sx={{ p: 1.5, minWidth: 130 }} data-testid={id}>
        <Typography variant="caption" color="text.secondary">{label}</Typography>
        <Typography variant="h5" fontWeight={600}>{value}</Typography>
    </Paper>
);

/** A row of bars: the bar is a plain div (no chart library), the number is always written next to it — colour never carries the meaning alone. */
const Bars: React.FC<{ rows: { label: string; in: number; missed: number; out: number }[] }> = ({ rows }) => {
    const max = Math.max(1, ...rows.map(r => r.in + r.out));
    return (
        <Box sx={{ display: 'grid', gap: 0.5 }}>
            {rows.map(r => (
                <Box key={r.label} sx={{ display: 'grid', gridTemplateColumns: '64px 1fr 110px', alignItems: 'center', gap: 1 }}>
                    <Typography variant="caption">{r.label}</Typography>
                    <Box sx={{ display: 'flex', height: 10, bgcolor: 'action.hover', borderRadius: 1, overflow: 'hidden' }}>
                        <Box sx={{ width: `${((r.in - r.missed) / max) * 100}%`, bgcolor: 'primary.main' }} />
                        <Box sx={{ width: `${(r.missed / max) * 100}%`, bgcolor: 'error.main' }} />
                        <Box sx={{ width: `${(r.out / max) * 100}%`, bgcolor: 'text.disabled' }} />
                    </Box>
                    <Typography variant="caption" color="text.secondary">נכנסות {r.in} · החמצות {r.missed} · יוצאות {r.out}</Typography>
                </Box>
            ))}
        </Box>
    );
};

export const TpStatsPanel: React.FC<{ canCompany: boolean }> = ({ canCompany }) => {
    const [days, setDays] = useState(30);
    const [s, setS] = useState<TpStats | null>(null);
    const [error, setError] = useState('');
    useEffect(() => { setError(''); api.tpStats(days).then(setS).catch(() => setError('לא ניתן לטעון את הסטטיסטיקה')); }, [days]);
    if (!s) return error ? <Alert severity="error">{error}</Alert> : null;
    const t = s.totals;
    const hours = s.hours.filter(h => h.in + h.out > 0).map(h => ({ ...h, label: `${String(h.hour).padStart(2, '0')}:00` }));
    return (
        <Box sx={{ display: 'grid', gap: 2, maxWidth: 980 }}>
            {s.demo && <Alert severity="info">מצב הדגמה — הנתונים הם משיחות מדומות.</Alert>}
            {s.truncated && <Alert severity="warning">הטווח גדול מדי — מוצגות רק השיחות הראשונות. בחרו טווח קצר יותר.</Alert>}
            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                <TextField select size="small" label="טווח" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ minWidth: 140 }} slotProps={{ htmlInput: { 'data-testid': 'tp-stats-days' } }}>
                    {[7, 30, 90, 365].map(d => <MenuItem key={d} value={d}>{d} ימים</MenuItem>)}
                </TextField>
                <Typography variant="body2" color="text.secondary">שיחות פנימיות לא נספרות. שיחה שהועברה להודעת הלילה (שידורית) לא נחשבת החמצה.</Typography>
            </Box>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                <Tile id="tp-stat-in" label="שיחות נכנסות" value={t.in} />
                <Tile id="tp-stat-out" label="שיחות יוצאות" value={t.out} />
                <Tile id="tp-stat-missed" label="לא נענו" value={`${t.missed} (${t.missed_pct}%)`} />
                <Tile id="tp-stat-wait" label="זמן מענה ממוצע" value={t.avg_answer_s === null ? '—' : `${t.avg_answer_s} שנ׳`} />
                <Tile id="tp-stat-talk" label="זמן שיחה" value={mins(t.talk_s)} />
                <Tile id="tp-stat-shidurit" label="הלכו לשידורית" value={t.shidurit} />
            </Box>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1 }}>
                <Typography fontWeight={600}>עומס לפי שעה (שעון ישראל)</Typography>
                <Typography variant="caption" color="text.secondary">כחול — נענו, אדום — לא נענו, אפור — יוצאות</Typography>
                {hours.length ? <Bars rows={hours} /> : <Typography variant="body2" color="text.secondary">אין שיחות בטווח.</Typography>}
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1 }}>
                <Typography fontWeight={600}>לפי יום בשבוע</Typography>
                <Bars rows={s.weekdays.map(d => ({ ...d, label: wd(d.weekday) }))} />
            </Paper>
            <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography fontWeight={600} sx={{ mb: 1 }}>לפי מספר פנימי</Typography>
                <Table size="small">
                    <TableHead><TableRow><TableCell>מספר</TableCell><TableCell>נענו</TableCell><TableCell>יוצאות</TableCell><TableCell>זמן שיחה</TableCell></TableRow></TableHead>
                    <TableBody>
                        {s.by_ext.map(e => <TableRow key={e.ext}><TableCell>{e.ext}</TableCell><TableCell>{e.answered}</TableCell><TableCell>{e.out}</TableCell><TableCell>{mins(e.talk_s)}</TableCell></TableRow>)}
                        {!s.by_ext.length && <TableRow><TableCell colSpan={4}>אין נתונים</TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
            <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography fontWeight={600} sx={{ mb: 1 }}>זמן שיחה לפי חברה (20 הראשונות)</Typography>
                <Table size="small" data-testid="tp-stats-companies">
                    <TableHead><TableRow><TableCell>חברה</TableCell><TableCell>שיחות</TableCell><TableCell>זמן שיחה</TableCell><TableCell>לא נענו</TableCell></TableRow></TableHead>
                    <TableBody>
                        {s.by_company.map(c => (
                            <TableRow key={c.company_id}>
                                <TableCell>{canCompany ? <Link to={`/portfolio/${c.company_id}/home`}>{c.name || '—'}</Link> : (c.name || '—')}</TableCell>
                                <TableCell>{c.calls}</TableCell><TableCell>{mins(c.talk_s)}</TableCell><TableCell>{c.missed}</TableCell>
                            </TableRow>
                        ))}
                        {!s.by_company.length && <TableRow><TableCell colSpan={4}>אין שיחות שזוהו לחברה</TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>
        </Box>
    );
};
