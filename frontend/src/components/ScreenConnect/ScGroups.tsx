/**
 * ScreenConnect groups (CustomProperty1 — the spellings of one customer are one group) → portal companies. Only a
 * person links a group (like an Acronis customer or an M365 tenant); the portal suggests by the company's name / slug.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Chip, InputAdornment, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Check as AcceptIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { ScGroup } from '../../types/screenconnect';
import { apiErrorText } from '../../utils/passwords';

interface Co { id: string; name: string }

export const ScGroups: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [groups, setGroups] = useState<ScGroup[] | null>(null);
    const [companies, setCompanies] = useState<Co[]>([]);
    const [q, setQ] = useState('');
    const [onlyOpen, setOnlyOpen] = useState(false);
    const [busy, setBusy] = useState('');
    const fetchData = useCallback(async () => {
        try { setGroups(await api.scGroups()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקבוצות'), { variant: 'error' }); setGroups([]); }
    }, [enqueueSnackbar]);
    useEffect(() => {
        fetchData();
        if (canWrite) api.getCompanies().then(cs => setCompanies(cs.map(c => ({ id: c.id, name: c.name })).sort((a, b) => a.name.localeCompare(b.name, 'he')))).catch(() => undefined);
    }, [fetchData, canWrite]);
    const link = async (g: ScGroup, companyId: string | null) => {
        setBusy(g.group_key);
        try { await api.scLinkGroup(g.group_key, companyId); await fetchData(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השיוך נכשל'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const rows = useMemo(() => (groups || []).filter(g => (!onlyOpen || (!g.company_id && g.group_key))
        && (!q.trim() || `${g.label} ${g.spellings.join(' ')} ${g.company || ''}`.toLowerCase().includes(q.trim().toLowerCase()))), [groups, q, onlyOpen]);
    if (!groups) return null;
    const open = groups.filter(g => g.group_key && !g.company_id);
    const linkedCompanies = new Set(groups.filter(g => g.company_id).map(g => g.company_id as string));
    const suggested = open.filter(g => g.suggestion && !linkedCompanies.has(g.suggestion.company_id));
    return (
        <Box data-testid="sc-groups">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                הקבוצה היא השדה CustomProperty1 של המחשב ב-ScreenConnect. כתיבות שונות של אותו שם (גדולות / קטנות, «_», «-», רווח) הן קבוצה אחת.
                שייכו כל קבוצה לחברה בפורטל — המחשבים שלה יופיעו ב«תיק לקוח» של החברה. הפורטל רק מציע; משייך רק אדם.
            </Typography>
            {!groups.length && <Alert severity="info">עוד אין מחשבים. אחרי הסנכרון הראשון יופיעו כאן הקבוצות.</Alert>}
            {groups.length > 0 && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <TextField size="small" placeholder="חיפוש קבוצה או חברה…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: 280 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <Chip label={`לא משויכות (${open.length})`} color={onlyOpen ? 'primary' : 'default'} variant={onlyOpen ? 'filled' : 'outlined'} onClick={() => setOnlyOpen(!onlyOpen)} />
                <Typography variant="body2" color="text.secondary">{groups.filter(g => g.company_id).length} מתוך {groups.filter(g => g.group_key).length} קבוצות משויכות
                    {suggested.length > 0 && ` · ${suggested.length} הצעות`}</Typography>
            </Box>}
            {groups.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 360px)' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow>
                        <TableCell>קבוצה ב-ScreenConnect</TableCell><TableCell width={110}>מחשבים</TableCell><TableCell width={360}>חברה בפורטל</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {rows.map(g => (
                            <TableRow key={g.group_key || '∅'} hover data-testid="sc-group-row">
                                <TableCell>
                                    <b dir="ltr">{g.group_key ? g.label : 'ללא קבוצה'}</b>
                                    {g.spellings.length > 1 && <Typography variant="caption" color="text.secondary" display="block" dir="ltr" sx={{ textAlign: 'start' }}>{g.spellings.join(' · ')}</Typography>}
                                    {(g.sites.length > 0 || (g.tags || []).length > 0) && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }} data-testid="sc-group-sites">
                                        {g.sites.map(([s, n]) => <Chip key={`s${s}`} size="small" variant="outlined" sx={{ height: 20 }} label={<bdi dir="auto">{`${s} · ${n}`}</bdi>} />)}
                                        {(g.tags || []).map(([s, n]) => <Chip key={`t${s}`} size="small" variant="outlined" color="secondary" sx={{ height: 20 }}
                                            label={<bdi dir="auto">{`Tag: ${s} · ${n}`}</bdi>} />)}
                                        {g.no_site > 0 && <Chip size="small" sx={{ height: 20 }} label={`בלי אתר · ${g.no_site}`} />}
                                    </Box>}
                                </TableCell>
                                <TableCell>{g.machines} <Typography component="span" variant="caption" color="text.secondary">({g.online} מחוברים)</Typography></TableCell>
                                <TableCell>
                                    {!g.group_key ? <Typography variant="caption" color="text.secondary">מחשבים בלי CustomProperty1 — יש למלא אותו ב-ScreenConnect</Typography>
                                        : !canWrite ? (g.company || <Typography variant="caption" color="text.secondary">לא משויכת</Typography>)
                                        : g.company_id ? <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                                            {/* one group ↔ one company (owner 2026-10-21): another one only after cancelling this link */}
                                            <Typography variant="body2" fontWeight={600}>{g.company}</Typography>
                                            <Button size="small" color="error" disabled={busy === g.group_key} data-testid="sc-unlink"
                                                onClick={() => window.confirm(`לבטל את שיוך הקבוצה ל«${g.company}»?`) && link(g, null)}>ביטול השיוך</Button>
                                        </Box>
                                        : <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                                            <Autocomplete size="small" sx={{ flex: 1, minWidth: 200 }} options={companies} disabled={busy === g.group_key}
                                                getOptionLabel={c => c.name + (linkedCompanies.has(c.id) ? ' (כבר משויכת לקבוצה)' : '')} getOptionDisabled={c => linkedCompanies.has(c.id)}
                                                value={null} isOptionEqualToValue={(a, b) => a.id === b.id}
                                                onChange={(_e, v) => v && link(g, v.id)}
                                                renderInput={p => <TextField {...p} placeholder="בחירת חברה…" />} />
                                            {!g.company_id && g.suggestion && <Tooltip title={`הצעה לפי ${g.suggestion.score === 100 ? 'שם זהה' : g.suggestion.score === 80 ? 'קבוצה דומה שכבר משויכת' : 'שם דומה'} — לחצו לאישור`}>
                                                <Chip size="small" color="success" variant="outlined" icon={<AcceptIcon />} label={g.suggestion.company}
                                                    onClick={() => link(g, g.suggestion!.company_id)} data-testid="sc-accept-suggestion" /></Tooltip>}
                                        </Box>}
                                    {g.linked_by && <Typography variant="caption" color="text.secondary" display="block">שויך ע״י {g.linked_by}</Typography>}
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Paper>}
            {canWrite && suggested.length > 1 && <Button sx={{ mt: 1 }} size="small" disabled={!!busy} onClick={async () => {
                if (!window.confirm(`לאשר ${suggested.length} הצעות? אפשר לבטל כל שיוך אחר כך.`)) return;
                for (const g of suggested) await link(g, g.suggestion!.company_id);
            }}>אישור כל ההצעות ({suggested.length})</Button>}
        </Box>
    );
};
