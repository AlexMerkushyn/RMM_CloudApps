/**
 * Licenses: per product — bought / used / free, the renewal or end date (from the subscriptions), every subscription and
 * who holds the license. One tenant → cards; all tenants → a table with filters (free licenses, renewals soon).
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Chip, Collapse, IconButton, InputAdornment, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, ToggleButton,
    ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { ExpandMore as MoreIcon, Search as SearchIcon } from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { api } from '../../api/client';
import type { M365Sku } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { DueChip, UsageBar } from './m365Common';
import { date } from './m365Util';

const SkuCard: React.FC<{ s: M365Sku }> = ({ s }) => {
    const [open, setOpen] = useState(false);
    const bad = s.status !== 'Enabled';
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, borderColor: bad ? 'error.light' : undefined }} data-testid="m365-sku">
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography fontWeight={700}>{s.name}</Typography>
                    <Typography variant="caption" color="text.secondary" dir="ltr">{s.part_number}</Typography>
                </Box>
                {s.free ? <Chip size="small" label="חינם" variant="outlined" /> : <Chip size="small" label={s.status_he} color={bad ? 'error' : 'success'} variant={bad ? 'filled' : 'outlined'} />}
            </Box>
            {!s.free && (
                <>
                    <Box sx={{ my: 1.5 }}><UsageBar used={s.used} total={s.enabled} label={`${s.used} בשימוש מתוך ${s.enabled}`} /></Box>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                        {s.available > 0 && <Chip size="small" color="warning" label={`${s.available} פנויים`} />}
                        {s.warning + s.suspended > 0 && <Tooltip title="רישיונות במנוי שפג תוקפו (תקופת חסד) או מושעה"><Chip size="small" color="error" label={`${s.warning + s.suspended} בסיכון`} /></Tooltip>}
                        <Typography variant="caption" color="text.secondary">חידוש / סיום:</Typography>
                        <DueChip date={s.next_date} status={s.subscriptions.some(x => x.status !== 'Enabled') ? 'Warning' : 'Enabled'} />
                    </Box>
                </>
            )}
            <Box sx={{ display: 'flex', alignItems: 'center', mt: 1 }}>
                <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>{s.subscriptions.length} מנויים · {s.holders.length} משתמשים</Typography>
                <IconButton size="small" onClick={() => setOpen(!open)} aria-label="פרטים" sx={{ transform: open ? 'rotate(180deg)' : 'none' }}><MoreIcon fontSize="small" /></IconButton>
            </Box>
            <Collapse in={open} unmountOnExit>
                {s.subscriptions.length > 0 && (
                    <Table size="small" sx={{ mt: 1 }}>
                        <TableHead><TableRow><TableCell>מנוי</TableCell><TableCell>רישיונות</TableCell><TableCell>מצב</TableCell><TableCell>חידוש / סיום</TableCell></TableRow></TableHead>
                        <TableBody>
                            {s.subscriptions.map(x => (
                                <TableRow key={x.id}>
                                    <TableCell>{date(x.created)}{x.trial && <Chip size="small" label="ניסיון" sx={{ mr: 0.5, height: 18 }} />}</TableCell>
                                    <TableCell>{x.total}</TableCell><TableCell>{x.status_he}</TableCell>
                                    <TableCell><DueChip date={x.date} status={x.status} trial={x.trial} /></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                )}
                {s.holders.length > 0 && <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>{s.holders.join(' · ')}</Typography>}
            </Collapse>
        </Paper>
    );
};

export const M365Licenses: React.FC<{ tenant?: number }> = ({ tenant }) => {
    const navigate = useNavigate();
    const [rows, setRows] = useState<M365Sku[] | null>(null);
    const [error, setError] = useState('');
    const [q, setQ] = useState('');
    const [filter, setFilter] = useState<'paid' | 'free_units' | 'soon' | 'all'>('paid');
    useEffect(() => { api.m365Licenses(tenant).then(setRows).catch(e => setError(apiErrorText(e, 'שגיאה'))); }, [tenant]);
    const shown = useMemo(() => (rows || []).filter(s => {
        if (filter !== 'all' && s.free) return false;
        if (filter === 'free_units' && s.available === 0) return false;
        if (filter === 'soon' && !(s.days !== null && s.days <= 45) && s.status === 'Enabled') return false;
        const t = q.trim().toLowerCase();
        return !t || `${s.name} ${s.part_number} ${s.company}`.toLowerCase().includes(t);
    }), [rows, q, filter]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!rows) return null;
    if (!rows.length) return <Alert severity="info">אין עדיין נתוני רישיונות — הם מגיעים בסנכרון.</Alert>;
    const toolbar = (
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }}>
            {!tenant && <TextField size="small" placeholder="חיפוש מוצר או חברה…" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 240 }}
                InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />}
            <ToggleButtonGroup size="small" exclusive value={filter} onChange={(_, v) => v && setFilter(v)}>
                <ToggleButton value="paid">בתשלום</ToggleButton><ToggleButton value="free_units">עם רישיונות פנויים</ToggleButton>
                <ToggleButton value="soon">מתחדשים / מסתיימים בקרוב</ToggleButton><ToggleButton value="all">הכול כולל חינמיים</ToggleButton>
            </ToggleButtonGroup>
        </Box>
    );
    if (tenant) {
        return (
            <Box>
                {toolbar}
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr', xl: 'repeat(3, 1fr)' } }}>
                    {shown.map(s => <SkuCard key={s.sku_id} s={s} />)}
                </Box>
            </Box>
        );
    }
    return (
        <Box>
            {toolbar}
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small" data-testid="m365-licenses">
                    <TableHead><TableRow>
                        <TableCell>חברה</TableCell><TableCell>מוצר</TableCell><TableCell sx={{ width: 220 }}>ניצול</TableCell><TableCell>פנויים</TableCell>
                        <TableCell>מצב</TableCell><TableCell>חידוש / סיום</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {shown.map(s => (
                            <TableRow key={`${s.tenant_ref}-${s.sku_id}`} hover sx={{ cursor: 'pointer' }} onClick={() => navigate(`/m365/companies/${s.company_id}?tab=licenses`)}>
                                <TableCell>{s.company}</TableCell><TableCell>{s.name}</TableCell>
                                <TableCell>{s.free ? '—' : <UsageBar used={s.used} total={s.enabled} />}</TableCell>
                                <TableCell>{s.available > 0 && !s.free ? <Chip size="small" color="warning" label={s.available} /> : s.available}</TableCell>
                                <TableCell>{s.free ? 'חינם' : s.status_he}</TableCell>
                                <TableCell>{s.free ? '—' : <DueChip date={s.next_date} status={s.subscriptions.some(x => x.status !== 'Enabled') ? 'Warning' : 'Enabled'} />}</TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Paper>
        </Box>
    );
};
