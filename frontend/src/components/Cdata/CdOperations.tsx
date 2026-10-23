/**
 * «יומן פעולות» (owner 2026-10-23: every action in the module and by whom):
 *  - «כל הפעולות במודול» (CdActivity, cdata.settings) — every request of the module and the system's own steps
 *    (services/cdata/activity.py): who, when, from where, what, on what, details, the result (refusals too);
 *  - «שינויים שנשלחו ל-C-Data» (OpsTable) — every operation the portal sent (cdata_operations): why, what was sent and
 *    what came back (cleaned), done / failed with C-Data's message. Kept forever.
 * Nothing here changes anything.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Box, Chip, Collapse, ToggleButton, ToggleButtonGroup, IconButton, InputAdornment, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { ExpandLess, ExpandMore, Search as SearchIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { CdOperationRow } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { HELP, OP_HELP, OP_STATUS, type CdPerms, dt } from './cdUtil';
import { CdActivity } from './CdActivity';
import { Help, Tip } from './cdParts';

const OpsTable: React.FC<{ reload: number; onOpenSub: (id: number) => void }> = ({ reload, onOpenSub }) => {
    const [rows, setRows] = useState<CdOperationRow[] | null>(null);
    const [q, setQ] = useState('');
    const [status, setStatus] = useState('');
    const [open, setOpen] = useState<number | null>(null);
    useEffect(() => { api.cdOperations(500).then(setRows).catch(() => setRows([])); }, [reload]);
    const shown = useMemo(() => (rows || []).filter(o => (!status || o.status === status)
        && (!q.trim() || `${o.summary} ${o.reason} ${o.user_name} ${o.label} ${o.error || ''}`.toLowerCase().includes(q.trim().toLowerCase()))), [rows, q, status]);
    if (!rows) return null;
    return (
        <Box data-testid="cd-operations">
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="body2" color="text.secondary">{HELP.operationsLog}</Typography><Help text="הסיסמאות ופרטי הבנק לא נשמרים ביומן" />
                <Box sx={{ flex: 1 }} />
                <TextField size="small" placeholder="חיפוש: לקוח, מוצר, משתמש, סיבה…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 280 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                {Object.entries(OP_STATUS).map(([k, v]) => <Chip key={k} size="small" label={`${v.label} (${rows.filter(o => o.status === k).length})`} color={status === k ? v.color : 'default'}
                    variant={status === k ? 'filled' : 'outlined'} onClick={() => setStatus(status === k ? '' : k)} />)}
            </Box>
            {!rows.length && <Typography color="text.secondary">עוד לא בוצעו פעולות מהפורטל ב-C-Data.</Typography>}
            {rows.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 320px)' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow><TableCell /><TableCell>מתי</TableCell><TableCell>מי</TableCell><TableCell>פעולה</TableCell><TableCell>מה</TableCell><TableCell>סיבה</TableCell><TableCell>תוצאה</TableCell></TableRow></TableHead>
                    <TableBody>{shown.map(o => <React.Fragment key={o.id}>
                        <TableRow hover data-testid="cd-op-row">
                            <TableCell padding="checkbox"><IconButton size="small" onClick={() => setOpen(open === o.id ? null : o.id)}>{open === o.id ? <ExpandLess /> : <ExpandMore />}</IconButton></TableCell>
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(o.created_at)}</TableCell><TableCell>{o.user_name}</TableCell>
                            <TableCell><Tip title={OP_HELP[o.kind] || o.method}><span>{o.label}</span></Tip></TableCell>
                            <TableCell dir="auto">{o.target_id && ['quantity', 'end_action', 'update_fields', 'renew_config', 'renew_reset', 'custom_action', 'upgrade', 'terminate', 'retry',
                                'special_deal_set', 'special_deal_delete'].includes(o.kind)
                                ? <Box component="span" sx={{ cursor: 'pointer', '&:hover': { textDecoration: 'underline' } }} onClick={() => onOpenSub(o.target_id!)}>{o.summary}</Box> : o.summary}</TableCell>
                            <TableCell dir="auto">{o.reason}</TableCell>
                            <TableCell><Tip title={o.error || (o.finished_at ? `הסתיים ${dt(o.finished_at)}` : '')}><Chip size="small" label={OP_STATUS[o.status]?.label || o.status} color={OP_STATUS[o.status]?.color} /></Tip></TableCell>
                        </TableRow>
                        <TableRow><TableCell colSpan={7} sx={{ p: 0, border: open === o.id ? undefined : 0 }}><Collapse in={open === o.id} unmountOnExit>
                            <Box sx={{ p: 1.5, display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                                {o.error && <Typography color="error" variant="body2" sx={{ gridColumn: '1 / -1' }} dir="auto">{o.error}</Typography>}
                                <Box><Typography variant="caption" color="text.secondary">נשלח ל-C-Data ({o.method})</Typography>
                                    <Box component="pre" dir="ltr" sx={{ m: 0, p: 1, bgcolor: 'action.hover', borderRadius: 1, fontSize: 12, overflow: 'auto', maxHeight: 260 }}>{JSON.stringify(o.request, null, 2)}</Box></Box>
                                <Box><Typography variant="caption" color="text.secondary">התשובה</Typography>
                                    <Box component="pre" dir="ltr" sx={{ m: 0, p: 1, bgcolor: 'action.hover', borderRadius: 1, fontSize: 12, overflow: 'auto', maxHeight: 260 }}>{JSON.stringify(o.response ?? null, null, 2)}</Box></Box>
                            </Box>
                        </Collapse></TableCell></TableRow>
                    </React.Fragment>)}</TableBody>
                </Table>
            </Paper>}
        </Box>
    );
};

export const CdOperations: React.FC<{ reload: number; perms: CdPerms; onOpenSub: (id: number) => void }> = ({ reload, perms, onOpenSub }) => {
    const [view, setView] = useState<'all' | 'ops'>(perms.settings ? 'all' : 'ops');
    return <Box>
        {perms.settings && <ToggleButtonGroup size="small" exclusive value={view} onChange={(_e, v) => v && setView(v)} sx={{ mb: 1.5 }}>
            <ToggleButton value="all" data-testid="cd-log-all"><Tip title={HELP.activity}><span>כל הפעולות במודול</span></Tip></ToggleButton>
            <ToggleButton value="ops" data-testid="cd-log-ops"><Tip title={HELP.operationsLog}><span>שינויים שנשלחו ל-C-Data</span></Tip></ToggleButton>
        </ToggleButtonGroup>}
        {view === 'all' && perms.settings ? <CdActivity reload={reload} /> : <OpsTable reload={reload} onOpenSub={onOpenSub} />}
    </Box>;
};
