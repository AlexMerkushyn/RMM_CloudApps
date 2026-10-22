/**
 * «לקוחות»: our customers in C-Data and their link to a portal company (one-to-one, like Acronis / ScreenConnect — a
 * person links; the portal only suggests: the same Microsoft tenant → «ודאי», a shared domain → «סביר», a similar name →
 * «לבדוק»). A click on a name opens the customer drawer.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Chip, InputAdornment, LinearProgress, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Check as AcceptIcon, PersonAdd as AddIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { CdCustomerRow } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { apiErrorText } from '../../utils/passwords';
import { COMPANY_FIELDS, CONFIDENCE, HELP, type CdPerms, money } from './cdUtil';
import { SimpleFormDialog, Tip, TipButton } from './cdParts';
import { CdOpDialog, type CdOpRequest } from './CdOpDialog';

interface Co { id: string; name: string }
type Filter = 'all' | 'unlinked' | 'suggested' | 'credit';

export const CdCustomers: React.FC<{ reload: number; perms: CdPerms; onOpen: (id: number) => void; onChanged: () => void }> = ({ reload, perms, onOpen, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<CdCustomerRow[] | null>(null);
    const [companies, setCompanies] = useState<Co[]>([]);
    const [q, setQ] = useState('');
    const [filter, setFilter] = useState<Filter>('all');
    const [removed, setRemoved] = useState(false);
    const [busy, setBusy] = useState<number | 'all' | null>(null);
    const [create, setCreate] = useState(false);
    const [op, setOp] = useState<CdOpRequest | null>(null);
    const canLink = perms.settingsWrite;
    const fetchData = useCallback(() => api.cdCustomers(removed).then(setRows).catch(e => { setRows([]); enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }); }),
        [removed, enqueueSnackbar]);
    useEffect(() => { fetchData(); }, [fetchData, reload]);
    useEffect(() => {
        if (canLink) api.getCompanies().then(cs => setCompanies(cs.map(c => ({ id: c.id, name: c.name })).sort((a, b) => a.name.localeCompare(b.name, 'he')))).catch(() => undefined);
    }, [canLink]);
    const linked = useMemo(() => new Set((rows || []).filter(r => r.company_id).map(r => r.company_id as string)), [rows]);
    const used = (r: CdCustomerRow) => (r.credit?.HasCreditLimit && r.credit.Limit ? (r.credit.Limit - (r.credit.RemainingCreditLimit ?? 0)) / r.credit.Limit * 100 : null);
    const counts = useMemo(() => ({
        all: rows?.length || 0, unlinked: (rows || []).filter(r => !r.company_id).length, suggested: (rows || []).filter(r => !r.company_id && r.suggestion).length,
        credit: (rows || []).filter(r => (used(r) ?? 0) >= 80).length,
    }), [rows]);
    const shown = useMemo(() => (rows || []).filter(r => {
        const t = q.trim().toLowerCase();
        const okQ = !t || [r.name, r.vat_id, r.email, r.city, r.company, r.tenant_id, String(r.account_id), ...(r.domains || [])].some(x => (x || '').toLowerCase().includes(t));
        const okF = filter === 'all' || (filter === 'unlinked' ? !r.company_id : filter === 'suggested' ? !r.company_id && !!r.suggestion : (used(r) ?? 0) >= 80);
        return okQ && okF;
    }), [rows, q, filter]);
    const link = async (r: CdCustomerRow, companyId: string | null) => {
        setBusy(r.account_id);
        try { if (companyId) await api.cdLink(r.account_id, companyId); else await api.cdUnlink(r.account_id); await fetchData(); onChanged(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השיוך נכשל'), { variant: 'error' }); } finally { setBusy(null); }
    };
    const acceptHigh = async () => {
        const n = (rows || []).filter(r => !r.company_id && r.suggestion?.confidence === 'high').length;
        if (!window.confirm(`לשייך ${n} לקוחות לפי אותו tenant של Microsoft 365? אפשר לבטל כל שיוך אחר כך.`)) return;
        setBusy('all');
        try { const r = await api.cdAcceptLinks({ confidence: 'high' }); enqueueSnackbar(`שויכו ${r.linked} לקוחות`, { variant: 'success' }); await fetchData(); onChanged(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השיוך נכשל'), { variant: 'error' }); } finally { setBusy(null); }
    };
    if (!rows) return <LinearProgress />;
    const high = rows.filter(r => !r.company_id && r.suggestion?.confidence === 'high').length;
    const chips: { key: Filter; label: string; help: string }[] = [
        { key: 'all', label: 'הכול', help: 'כל הלקוחות' },
        { key: 'unlinked', label: 'לא משויכים', help: 'לקוחות שעוד לא חוברו לחברה בפורטל' },
        { key: 'suggested', label: 'עם הצעה', help: 'לא משויכים, והפורטל מצא חברה מתאימה' },
        { key: 'credit', label: 'אשראי 80%+', help: 'ניצלו 80% או יותר ממסגרת האשראי' },
    ];
    return (
        <Box data-testid="cd-customers">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                שייכו כל לקוח ב-C-Data לחברה שלו בפורטל — אז המנויים, החשבוניות וההשוואה מול Microsoft 365 מופיעים ב«תיק לקוח» ← «רישיונות».
                הפורטל רק מציע; משייך רק אדם. לקוח אחד ↔ חברה אחת.
            </Typography>
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <TextField size="small" placeholder="חיפוש: שם, ח.פ, דומיין, tenant…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 280 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'cd-cust-search' }} />
                {chips.map(c => <Tip key={c.key} title={c.help}><Chip size="small" label={`${c.label} (${counts[c.key]})`} color={filter === c.key ? 'primary' : 'default'}
                    variant={filter === c.key ? 'filled' : 'outlined'} onClick={() => setFilter(c.key)} data-testid={`cd-cust-filter-${c.key}`} /></Tip>)}
                <Tip title="גם לקוחות שנסגרו / נעלמו מ-C-Data"><Chip size="small" label="כולל שהוסרו" color={removed ? 'primary' : 'default'} variant={removed ? 'filled' : 'outlined'}
                    onClick={() => setRemoved(!removed)} /></Tip>
                <Box sx={{ flex: 1 }} />
                {canLink && high > 0 && <TipButton help={HELP.acceptHigh} size="small" startIcon={<AcceptIcon />} onClick={acceptHigh} disabled={busy !== null}
                    data-testid="cd-accept-high">אישור {high} הצעות ודאיות</TipButton>}
                {perms.customers && <TipButton help={HELP.customerCreate} size="small" variant="outlined" startIcon={<AddIcon />} onClick={() => setCreate(true)}
                    data-testid="cd-customer-create">לקוח חדש ב-C-Data</TipButton>}
            </Box>
            {!rows.length && <Alert severity="info">עוד אין לקוחות — הריצו סנכרון (למעלה) אחרי הגדרת החיבור.</Alert>}
            {rows.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 'calc(100vh - 360px)' }}>
                <Table size="small" stickyHeader>
                    <TableHead><TableRow>
                        <TableCell>לקוח ב-C-Data</TableCell><TableCell width={110}>רישיונות</TableCell><TableCell width={120}>בחודש</TableCell>
                        <TableCell width={130}><Tooltip title="ניצול מסגרת האשראי ב-C-Data"><span>אשראי</span></Tooltip></TableCell><TableCell width={380}>חברה בפורטל</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {shown.map(r => {
                            const u = used(r);
                            return (
                                <TableRow key={r.account_id} hover data-testid="cd-customer-row" sx={{ opacity: r.removed_at ? 0.55 : 1 }}>
                                    <TableCell>
                                        <Tip title="פתיחת כרטיס הלקוח: פרטים, מנויים, חשבוניות, משתמשים ומחלקות">
                                            <Box component="span" sx={{ fontWeight: 700, cursor: 'pointer', '&:hover': { textDecoration: 'underline' } }} onClick={() => onOpen(r.account_id)} dir="auto">{r.name}</Box>
                                        </Tip>
                                        <Typography variant="caption" color="text.secondary" display="block" dir="auto">
                                            {[r.vat_id && `ח.פ ${r.vat_id}`, r.city, (r.domains || []).slice(0, 3).join(', '), `#${r.account_id}`].filter(Boolean).join(' · ')}
                                        </Typography>
                                        {!r.tenant_id && <Chip size="small" variant="outlined" sx={{ height: 18, mt: 0.25 }} label="בלי tenant" title="אין ללקוח tenant של Microsoft ב-C-Data" />}
                                    </TableCell>
                                    <TableCell>{r.licences} <Typography component="span" variant="caption" color="text.secondary">({r.subscriptions})</Typography></TableCell>
                                    <TableCell>{money(r.monthly_sales, r.currency, 0)}</TableCell>
                                    <TableCell>{u === null ? <Typography variant="caption" color="text.secondary">בלי מסגרת</Typography>
                                        : <Tooltip title={`נותרו ${money(r.credit.RemainingCreditLimit, r.credit.Currency, 0)} מתוך ${money(r.credit.Limit, r.credit.Currency, 0)}`}>
                                            <Box><LinearProgress variant="determinate" value={Math.min(100, Math.max(0, u))} color={u >= 90 ? 'error' : u >= 70 ? 'warning' : 'primary'} sx={{ height: 6, borderRadius: 3 }} />
                                                <Typography variant="caption">{Math.round(u)}%</Typography></Box></Tooltip>}</TableCell>
                                    <TableCell>
                                        {!canLink ? (r.company || <Typography variant="caption" color="text.secondary">לא משויך</Typography>)
                                            : r.company_id ? <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                                                <Typography variant="body2" fontWeight={600}>{r.company}</Typography>
                                                <TipButton help={HELP.unlink} size="small" color="error" disabled={busy === r.account_id} data-testid="cd-unlink"
                                                    onClick={() => window.confirm(`לבטל את השיוך של «${r.name}» ל«${r.company}»?`) && link(r, null)}>ביטול השיוך</TipButton>
                                            </Box>
                                            : <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                                                <Autocomplete size="small" sx={{ flex: 1, minWidth: 180 }} options={companies} disabled={busy === r.account_id}
                                                    getOptionLabel={c => c.name + (linked.has(c.id) ? ' (כבר משויכת)' : '')} getOptionDisabled={c => linked.has(c.id)}
                                                    value={null} isOptionEqualToValue={(a, b) => a.id === b.id} onChange={(_e, v) => v && link(r, v.id)}
                                                    renderInput={p => <TextField {...p} placeholder="בחירת חברה…" />} />
                                                {r.suggestion && <Tip title={`${r.suggestion.reason} (${CONFIDENCE[r.suggestion.confidence].label}) — לחצו לשיוך`}>
                                                    <Chip size="small" color={CONFIDENCE[r.suggestion.confidence].color} variant="outlined" icon={<AcceptIcon />} label={r.suggestion.company}
                                                        onClick={() => link(r, r.suggestion!.company_id)} data-testid="cd-accept-suggestion" /></Tip>}
                                            </Box>}
                                    </TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </Paper>}
            <SimpleFormDialog open={create} title="לקוח חדש ב-C-Data" help={HELP.customerCreate} fields={[...COMPANY_FIELDS,
                { key: 'create_admin_user', label: 'ליצור משתמש מנהל בחנות C-Data', type: 'bool', help: 'C-Data תפתח ללקוח משתמש מנהל בחנות שלה' }]}
                onClose={() => setCreate(false)} onSubmit={v => {
                    const { create_admin_user, ...company } = v;
                    setCreate(false);
                    setOp({ kind: 'customer_create', payload: { company: Object.fromEntries(Object.entries(company).filter(([, x]) => x !== '')), create_admin_user } });
                }} />
            <CdOpDialog op={op} onClose={() => setOp(null)} onDone={r => { if (r.status === 'done') { fetchData(); onChanged(); } }} />
        </Box>
    );
};
