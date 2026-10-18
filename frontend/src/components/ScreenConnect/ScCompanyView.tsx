/**
 * «תיק לקוח» → «מחשבים»: the computers of the ScreenConnect groups linked to this company (all of them, connected or not),
 * and — with the right to link — choosing which ScreenConnect groups are this company's (the portal only suggests).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Autocomplete, Box, Chip, Paper, TextField, Tooltip, Typography } from '@mui/material';
import { Add as AddIcon, Computer as PcIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { ScCompany } from '../../types/screenconnect';
import { apiErrorText } from '../../utils/passwords';
import { ScMachinesGrid } from './ScMachinesGrid';
import { ago, siteOf } from './scUtil';

export const ScCompanyView: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<ScCompany | null>(null);
    const [busy, setBusy] = useState(false);
    const [site, setSite] = useState<string | null>(null);      // null = every site; '' = computers without a Site
    const fetchData = useCallback(async () => {
        try { setD(await api.scCompany(companyId)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את המחשבים'), { variant: 'error' }); }
    }, [companyId, enqueueSnackbar]);
    useEffect(() => { fetchData(); }, [fetchData]);
    const link = async (key: string, on: boolean) => {
        setBusy(true);
        try { await api.scLinkGroup(key, on ? companyId : null); await fetchData(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השיוך נכשל'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const sites = useMemo(() => {
        const c = new Map<string, number>();
        (d?.machines || []).forEach(m => c.set(siteOf(m), (c.get(siteOf(m)) || 0) + 1));
        return [...c.entries()].sort((a, b) => (a[0] === '' ? 1 : b[0] === '' ? -1 : b[1] - a[1]));
    }, [d]);
    const rows = useMemo(() => (d?.machines || []).filter(m => site === null || siteOf(m) === site), [d, site]);
    if (!d) return null;
    const mine = new Set(d.groups.map(g => g.group_key));
    const options = d.available.filter(g => !mine.has(g.group_key))
        .sort((a, b) => Number(d.suggested.includes(b.group_key)) - Number(d.suggested.includes(a.group_key)) || Number(!!a.company_id) - Number(!!b.company_id) || b.machines - a.machines);
    return (
        <Box data-testid="sc-company">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
                <PcIcon color="primary" />
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>מחשבים (ScreenConnect)</Typography>
                {d.last_full_at && <Typography variant="caption" color="text.secondary">עודכן {ago(d.last_full_at)}</Typography>}
            </Box>
            {!d.configured && <Alert severity="info" sx={{ mb: 2 }}>החיבור ל-ScreenConnect עוד לא הוגדר («ניהול» ← «מודולים ואינטגרציות» ← ScreenConnect).</Alert>}
            <Paper variant="outlined" sx={{ borderRadius: 2, p: 1.5, mb: 2 }}>
                <Typography variant="body2" fontWeight={600} sx={{ mb: 1 }}>קבוצות ב-ScreenConnect של החברה</Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    {!d.groups.length && <Typography variant="body2" color="text.secondary">עוד לא שויכה קבוצה.</Typography>}
                    {d.groups.map(g => <Chip key={g.group_key} label={<bdi dir="ltr">{`${g.label} · ${g.machines}`}</bdi>} color="primary" variant="outlined"
                        onDelete={d.can_link && !busy ? () => { if (window.confirm(`לבטל את השיוך של «${g.label}» לחברה?`)) link(g.group_key, false); } : undefined} />)}
                    {d.can_link && d.suggested.filter(k => !mine.has(k)).map(k => {
                        const g = d.available.find(x => x.group_key === k);
                        return g && <Tooltip key={k} title="הצעה לפי שם החברה — לחצו לשיוך"><Chip icon={<AddIcon />} color="success" variant="outlined" disabled={busy}
                            label={<bdi dir="ltr">{`${g.label} · ${g.machines}`}</bdi>} onClick={() => link(k, true)} data-testid="sc-company-suggestion" /></Tooltip>;
                    })}
                    {d.can_link && <Autocomplete size="small" sx={{ minWidth: 300 }} options={options} value={null} disabled={busy}
                        getOptionLabel={g => g.label} isOptionEqualToValue={(a, b) => a.group_key === b.group_key}
                        renderOption={(props, g) => <li {...props} key={g.group_key}><Box>
                            <bdi dir="ltr">{g.label}</bdi> <Typography component="span" variant="caption" color="text.secondary">· {g.machines} מחשבים
                                {g.company ? ` · משויכת ל«${g.company}»` : ''}{d.suggested.includes(g.group_key) ? ' · מוצעת' : ''}</Typography>
                            {g.spellings.length > 1 && <Typography variant="caption" color="text.secondary" display="block" dir="ltr">{g.spellings.join(' · ')}</Typography>}
                        </Box></li>}
                        onChange={(_e, g) => { if (g && (!g.company || window.confirm(`הקבוצה משויכת ל«${g.company}». להעביר אותה לחברה הזו?`))) link(g.group_key, true); }}
                        renderInput={p => <TextField {...p} placeholder="שיוך קבוצה מ-ScreenConnect…" inputProps={{ ...p.inputProps, 'data-testid': 'sc-company-link' }} />} />}
                </Box>
            </Paper>
            {sites.some(([s]) => s) && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mb: 1.5 }} data-testid="sc-company-sites">
                <Typography variant="body2" fontWeight={600}>אתרים (Site):</Typography>
                <Chip label={`הכול (${d.machines.length})`} color={site === null ? 'primary' : 'default'} variant={site === null ? 'filled' : 'outlined'} onClick={() => setSite(null)} />
                {sites.map(([s, n]) => <Chip key={s || '∅'} label={<bdi dir="auto">{`${s || 'בלי אתר'} (${n})`}</bdi>} color={site === s ? 'primary' : 'default'}
                    variant={site === s ? 'filled' : 'outlined'} onClick={() => setSite(s)} data-testid="sc-site-chip" />)}
            </Box>}
            {d.groups.length > 0 && <ScMachinesGrid rows={rows} showCompany={false} height="calc(100vh - 420px)" onChanged={fetchData} />}
        </Box>
    );
};
