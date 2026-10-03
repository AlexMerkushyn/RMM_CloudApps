/** Trends: protection status per day, backup storage per day (from the daily snapshots) and alerts per day (90-day history). */
import React, { useEffect, useMemo, useState } from 'react';
import { Box, CircularProgress, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { api } from '../../api/client';
import { LineChart, StackedBars, type Series } from './AcrCharts';
import { bytes } from './acrUtil';

// status steps (reserved: good / warning / critical) — always paired with a label in the legend and the tooltip
const STATUS_SERIES: Series[] = [
    { key: 'ok', label: 'תקינים', color: '#0ca30c' },
    { key: 'warning', label: 'אזהרה', color: '#fab219' },
    { key: 'bad', label: 'קריטי / שגיאה', color: '#d03b3b' },
];
const STALE_SERIES: Series[] = [{ key: 'stale', label: 'ללא גיבוי מוצלח (סף)', color: '#d03b3b' }, { key: 'offline', label: 'מנותקים', color: '#2a78d6' }];
const ALERT_SERIES: Series[] = [
    { key: 'critical', label: 'קריטי / שגיאה', color: '#d03b3b' },
    { key: 'warning', label: 'אזהרה', color: '#fab219' },
    { key: 'information', label: 'מידע', color: '#2a78d6' },
];

type Trends = Awaited<ReturnType<typeof api.acrTrends>>;

export const AcrTrends: React.FC<{ customer?: string }> = ({ customer }) => {
    const [days, setDays] = useState(30);
    const [d, setD] = useState<Trends | null>(null);
    useEffect(() => { api.acrTrends(customer, days).then(setD).catch(() => setD({ status: [], alerts: [] })); }, [customer, days]);
    const status = useMemo(() => (d?.status || []).map(s => ({ ...s, bad: s.critical + s.error })), [d]);
    if (!d) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const short = status.length < 2;
    return (
        <Box>
            <Box sx={{ display: 'flex', alignItems: 'center', mb: 1.5, gap: 1 }}>
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
                    {short ? 'היסטוריית המצב נאספת מהיום — צילום אחד אחרי כל סנכרון מלא; הגרפים יתמלאו עם הימים. ההתראות זמינות כבר ל-90 ימים.' : `${status.length} ימים של נתונים`}
                </Typography>
                <TextField select size="small" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 130 }}>
                    {[14, 30, 90, 180, 365].map(x => <MenuItem key={x} value={x}>{x} ימים</MenuItem>)}
                </TextField>
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700}>מצב ההגנה של המכשירים</Typography>
                    <LineChart data={status} series={STATUS_SERIES} empty="עדיין אין צילומי מצב" />
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700}>נפח בגיבוי</Typography>
                    <LineChart data={status} series={[{ key: 'storage', label: 'נפח בגיבוי', color: '#2a78d6' }]} fmt={v => bytes(v)} empty="עדיין אין צילומי מצב" />
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700}>מכשירים בלי גיבוי ומנותקים</Typography>
                    <LineChart data={status} series={STALE_SERIES} empty="עדיין אין צילומי מצב" />
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700}>התראות ביום</Typography>
                    <StackedBars data={d.alerts} series={ALERT_SERIES} empty="אין התראות בתקופה" />
                </Paper>
            </Box>
        </Box>
    );
};
