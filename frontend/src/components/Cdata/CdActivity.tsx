/**
 * «יומן פעולות» ← «כל הפעולות במודול»: everything done in the C-Data module and by whom (GET /cdata/activity,
 * services/cdata/activity.py) — every screen, live read, preview, change, export, setting, link, review, refusal, and
 * the system's own sync / e-mails. Filters by kind, person, text, period, «נדחו». Reading only.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Box, Chip, InputAdornment, MenuItem, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { CdActivityList } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { ACTIVITY_KIND, HELP, dt } from './cdUtil';
import { Help, Tip } from './cdParts';

const DAYS = [{ v: 1, label: 'היום' }, { v: 7, label: '7 ימים' }, { v: 30, label: '30 יום' }, { v: 90, label: '3 חודשים' }, { v: 365, label: 'שנה' }];

const result = (status: number | null) => {
    if (!status || status < 400) return { label: 'בוצע', color: 'success' as const };
    if (status === 401 || status === 403) return { label: 'נדחה — אין הרשאה', color: 'error' as const };
    if (status === 429) return { label: 'נדחה — מגבלה', color: 'warning' as const };
    if (status < 500) return { label: 'נדחה', color: 'warning' as const };
    return { label: 'שגיאה', color: 'error' as const };
};

export const CdActivity: React.FC<{ reload: number }> = ({ reload }) => {
    const [data, setData] = useState<CdActivityList | null>(null);
    const [category, setCategory] = useState('');
    const [user, setUser] = useState('');
    const [days, setDays] = useState(7);
    const [failed, setFailed] = useState(false);
    const [q, setQ] = useState('');
    const [sent, setSent] = useState('');
    // the search goes to the server after a short pause (the log can hold a year)
    useEffect(() => { const t = window.setTimeout(() => setSent(q.trim()), 400); return () => window.clearTimeout(t); }, [q]);
    useEffect(() => {
        api.cdActivity({ days, ...(category ? { category } : {}), ...(user ? { user } : {}), ...(failed ? { failed } : {}), ...(sent ? { q: sent } : {}) })
            .then(setData).catch(() => setData({ items: [], counts: {}, users: [], failed: 0, categories: {} }));
    }, [reload, days, category, user, failed, sent]);
    const total = useMemo(() => Object.values(data?.counts || {}).reduce((a, b) => a + b, 0), [data]);
    if (!data) return null;
    return (
        <Box data-testid="cd-activity">
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="body2" color="text.secondary">כל מה שנעשה במודול, ומי עשה</Typography><Help text={HELP.activity} />
                <Box sx={{ flex: 1 }} />
                <TextField size="small" placeholder="חיפוש: פעולה, לקוח, מנוי, פרטים, IP…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 260 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'cd-activity-search' }} />
                <TextField select size="small" label="מי" value={user} onChange={e => setUser(e.target.value)} sx={{ width: 190 }} data-testid="cd-activity-user"
                    SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
                    <MenuItem value="">כולם</MenuItem>
                    {data.users.map(u => <MenuItem key={u.name} value={u.name}>{u.name} ({u.count})</MenuItem>)}
                </TextField>
                <TextField select size="small" label="תקופה" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 120 }}>
                    {DAYS.map(d => <MenuItem key={d.v} value={d.v}>{d.label}</MenuItem>)}
                </TextField>
            </Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Chip size="small" label={`הכול (${total})`} color={!category ? 'primary' : 'default'} variant={!category ? 'filled' : 'outlined'} onClick={() => setCategory('')} />
                {Object.entries(data.categories).filter(([k]) => data.counts[k]).map(([k, label]) => <Tip key={k} title={ACTIVITY_KIND[k]?.help || label}>
                    <Chip size="small" label={`${label} (${data.counts[k]})`} color={category === k ? ACTIVITY_KIND[k]?.color || 'primary' : 'default'}
                        variant={category === k ? 'filled' : 'outlined'} onClick={() => setCategory(category === k ? '' : k)} data-testid={`cd-activity-kind-${k}`} />
                </Tip>)}
                <Tip title="רק מה שנדחה (אין הרשאה, מתג הבטיחות כבוי, מגבלה) או נכשל">
                    <Chip size="small" label={`נדחו / נכשלו (${data.failed})`} color={failed ? 'error' : 'default'} variant={failed ? 'filled' : 'outlined'} onClick={() => setFailed(!failed)} />
                </Tip>
            </Box>
            {!data.items.length && <Typography color="text.secondary">אין פעולות בתקופה ובסינון האלה.</Typography>}
            {data.items.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 380px)' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>מי</TableCell><TableCell>סוג</TableCell><TableCell>פעולה</TableCell><TableCell>על מה</TableCell>
                        <TableCell>פרטים</TableCell><TableCell>תוצאה</TableCell><TableCell><Tip title="הכתובת שממנה נעשתה הפעולה"><span>IP</span></Tip></TableCell></TableRow></TableHead>
                    <TableBody>{data.items.map(a => {
                        const r = result(a.status);
                        return <TableRow key={a.id} hover data-testid="cd-activity-row">
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(a.at)}</TableCell>
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{a.user_name}</TableCell>
                            <TableCell><Tip title={ACTIVITY_KIND[a.category]?.help || ''}><Chip size="small" variant="outlined" color={ACTIVITY_KIND[a.category]?.color || 'default'}
                                label={data.categories[a.category] || a.category} /></Tip></TableCell>
                            <TableCell dir="auto">{a.action}</TableCell>
                            <TableCell dir="auto">{a.target || ''}</TableCell>
                            <TableCell dir="auto" sx={{ maxWidth: 420, wordBreak: 'break-word' }}><Typography variant="body2" color="text.secondary">{a.detail || ''}</Typography></TableCell>
                            <TableCell><Tip title={`HTTP ${a.status ?? '—'}${a.duration_ms !== null ? ` · ${a.duration_ms} ms` : ''}`}><Chip size="small" label={r.label} color={r.color} /></Tip></TableCell>
                            <TableCell dir="ltr" sx={{ whiteSpace: 'nowrap' }}>{a.ip || ''}</TableCell>
                        </TableRow>;
                    })}</TableBody>
                </Table>
            </Paper>}
            {data.items.length >= 2000 && <Typography variant="caption" color="text.secondary">מוצגות 2000 הפעולות האחרונות — צמצמו בסינון או בתקופה.</Typography>}
        </Box>
    );
};
