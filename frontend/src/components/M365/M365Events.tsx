/**
 * Security events (docs/m365/SECURITY.md): suspicious sign-ins, risky users, Defender alerts, admin roles added,
 * mail rules forwarding outside, risky app consents, notable changes. One tenant or all of them; filters by severity,
 * kind and period. A row opens its details.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Alert, Box, Chip, Dialog, DialogContent, DialogTitle, MenuItem, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, ToggleButton,
    ToggleButtonGroup, Typography,
} from '@mui/material';
import { api } from '../../api/client';
import type { M365Event } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { SevChip } from './m365Insight';
import { countryName, dt, flag } from './m365Util';

const GROUPS: [string, string, string[]][] = [
    ['', 'הכול', []],
    ['signin', 'כניסות', ['signin_foreign', 'signin_travel', 'signin_failed', 'signin_spray', 'signin_legacy', 'signin_risky', 'risk_detection', 'risky_user']],
    ['mail', 'דואר', ['mail_forward', 'mail_hide_rule']],
    ['defender', 'Defender', ['defender_alert']],
    ['admin', 'ניהול ושינויים', ['admin_added', 'audit', 'app_consent']],
];
const DETAIL_HE: Record<string, string> = {
    country: 'מדינה', city: 'עיר', ip: 'כתובת IP', app: 'אפליקציה', client: 'סוג לקוח', time: 'זמן', count: 'מספר', reason: 'סיבה', users: 'משתמשים',
    role: 'תפקיד', actor: 'בוצע ע״י', activity: 'פעולה', result: 'תוצאה', rule: 'כלל', to: 'יעד', status: 'מצב', category: 'קטגוריה', source: 'מקור',
    url: 'קישור', description: 'תיאור', level: 'רמת סיכון', state: 'מצב', detail: 'פירוט', type: 'סוג', previous_country: 'מדינה קודמת',
    publisher: 'מפרסם', verified: 'מפרסם מאומת', scopes: 'הרשאות', risk: 'סיכונים',
};

export const M365Events: React.FC<{ tenant?: number; days?: number; compact?: boolean }> = ({ tenant, days: d0 = 30, compact }) => {
    const [rows, setRows] = useState<M365Event[] | null>(null);
    const [error, setError] = useState('');
    const [group, setGroup] = useState('');
    const [sev, setSev] = useState('high,medium,low,info');
    const [days, setDays] = useState(d0);
    const [open, setOpen] = useState<M365Event | null>(null);
    useEffect(() => {
        api.m365Events({ tenant, days, severity: sev }).then(setRows).catch(e => setError(apiErrorText(e, 'שגיאה')));
    }, [tenant, days, sev]);
    const shown = useMemo(() => {
        const kinds = GROUPS.find(g => g[0] === group)?.[2] || [];
        return (rows || []).filter(r => !kinds.length || kinds.includes(r.kind));
    }, [rows, group]);
    if (error) return <Alert severity="error">{error}</Alert>;
    return (
        <Box data-testid="m365-events">
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1 }}>
                <ToggleButtonGroup size="small" exclusive value={group} onChange={(_, v) => v !== null && setGroup(v)}>
                    {GROUPS.map(([k, l, kinds]) => <ToggleButton key={k} value={k}>{l}{rows ? ` (${rows.filter(r => !kinds.length || kinds.includes(r.kind)).length})` : ''}</ToggleButton>)}
                </ToggleButtonGroup>
                <TextField select size="small" value={sev} onChange={e => setSev(e.target.value)} sx={{ width: 150 }}>
                    <MenuItem value="high">גבוה בלבד</MenuItem><MenuItem value="high,medium">בינוני ומעלה</MenuItem><MenuItem value="high,medium,low,info">הכול</MenuItem>
                </TextField>
                <TextField select size="small" value={days} onChange={e => setDays(Number(e.target.value))} sx={{ width: 120 }}>
                    {[1, 7, 30, 90, 180].map(n => <MenuItem key={n} value={n}>{n === 1 ? 'יממה' : `${n} ימים`}</MenuItem>)}
                </TextField>
            </Box>
            {rows && !shown.length ? <Alert severity="success">לא נמצאו אירועים בתקופה הזו 👍</Alert> : (
                <Paper variant="outlined" sx={{ borderRadius: 2, maxHeight: compact ? 420 : 'calc(100vh - 360px)', overflow: 'auto' }}>
                    <Table size="small" stickyHeader>
                        <TableHead><TableRow>
                            <TableCell>מתי</TableCell><TableCell>חומרה</TableCell>{!tenant && <TableCell>חברה</TableCell>}<TableCell>סוג</TableCell>
                            <TableCell sx={{ minWidth: 280 }}>מה קרה</TableCell><TableCell>מאיפה</TableCell>
                        </TableRow></TableHead>
                        <TableBody>
                            {shown.map(e => {
                                const c = e.details.country as string | undefined;
                                return (
                                    <TableRow key={e.id} hover sx={{ cursor: 'pointer' }} onClick={() => setOpen(e)}>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(e.occurred_at || e.first_seen)}</TableCell>
                                        <TableCell><SevChip s={e.severity} /></TableCell>
                                        {!tenant && <TableCell>{e.company}</TableCell>}
                                        <TableCell><Chip size="small" variant="outlined" label={e.kind_he} sx={{ height: 22 }} /></TableCell>
                                        <TableCell>{e.title}</TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{c ? `${flag(c)} ${countryName(c)}` : ''}{e.details.ip ? <Typography variant="caption" color="text.secondary" display="block" dir="ltr">{String(e.details.ip)}</Typography> : null}</TableCell>
                                    </TableRow>
                                );
                            })}
                        </TableBody>
                    </Table>
                </Paper>
            )}
            <Dialog open={!!open} onClose={() => setOpen(null)} maxWidth="sm" fullWidth>
                {open && <>
                    <DialogTitle sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><SevChip s={open.severity} />{open.kind_he}</DialogTitle>
                    <DialogContent dividers>
                        <Typography fontWeight={600} gutterBottom>{open.title}</Typography>
                        <Table size="small"><TableBody>
                            {open.user && <TableRow><TableCell>משתמש</TableCell><TableCell dir="ltr">{open.user}</TableCell></TableRow>}
                            {!tenant && <TableRow><TableCell>חברה</TableCell><TableCell>{open.company}</TableCell></TableRow>}
                            <TableRow><TableCell>זמן</TableCell><TableCell>{dt(open.occurred_at)}</TableCell></TableRow>
                            <TableRow><TableCell>זוהה לראשונה / לאחרונה</TableCell><TableCell>{dt(open.first_seen)} · {dt(open.last_seen)}</TableCell></TableRow>
                            {Object.entries(open.details).map(([k, v]) => (
                                <TableRow key={k}><TableCell>{DETAIL_HE[k] || k}</TableCell>
                                    <TableCell dir={k === 'description' ? 'auto' : 'ltr'} sx={{ wordBreak: 'break-word' }}>
                                        {k === 'url' ? <a href={String(v)} target="_blank" rel="noreferrer">פתיחה ב-Defender</a>
                                            : k === 'country' ? `${flag(String(v))} ${countryName(String(v))}` : Array.isArray(v) ? v.join(', ') : typeof v === 'boolean' ? (v ? 'כן' : 'לא') : String(v)}
                                    </TableCell></TableRow>
                            ))}
                        </TableBody></Table>
                    </DialogContent>
                </>}
            </Dialog>
        </Box>
    );
};
