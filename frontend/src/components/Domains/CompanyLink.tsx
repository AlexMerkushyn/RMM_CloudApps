/**
 * Which customer a domain belongs to (backend services/domain_companies.py): the company, or the portal's suggestion
 * with its reason (confirm / not this one), or a picker. domains:write changes it.
 */
import React, { useState } from 'react';
import { useCompanies } from './useCompanies';
import { Autocomplete, Box, Button, Chip, TextField, Typography } from '@mui/material';
import { Business as CompanyIcon } from '@mui/icons-material';
import { Link as RouterLink } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { Domain } from '../../types/domain';
import { apiErrorText } from '../../utils/passwords';
import { Help } from './domainHelp';

const CONF_HE = { high: 'בטוח', medium: 'סביר', low: 'חלש' } as const;
export const CompanyLink: React.FC<{ domain: Domain; canWrite: boolean; onChange: (d: Domain) => void }> = ({ domain, canWrite, onChange }) => {
    const { enqueueSnackbar } = useSnackbar();
    const companies = useCompanies();
    const [edit, setEdit] = useState(false);
    const s = domain.company_suggestion;
    const save = async (id: string | null, dismiss = false) => {
        try { onChange(await api.setDomainCompany(domain.id, id, dismiss)); setEdit(false); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    if (edit) return (
        <Autocomplete size="small" sx={{ minWidth: 260 }} options={companies} getOptionLabel={o => o.name} openOnFocus autoFocus
            value={companies.find(c => c.id === domain.company_id) || null} onChange={(_, v) => save(v?.id || null)}
            onBlur={() => setEdit(false)} renderInput={p => <TextField {...p} autoFocus label="לקוח" />} />
    );
    return (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }} data-testid="dom-company">
            <Help k="company"><CompanyIcon fontSize="small" color="action" sx={{ cursor: 'help' }} /></Help>
            {domain.company_id ? <>
                <Typography variant="body2" component={RouterLink} to={`/portfolio/${domain.company_id}/domains`} sx={{ fontWeight: 600 }}>{domain.company}</Typography>
                {/* a domain belongs to one company (owner 2026-10-21): another one only after cancelling the link */}
                {canWrite && <Button size="small" color="error" data-testid="dom-company-unlink"
                    onClick={() => window.confirm(`לבטל את שיוך הדומיין ל«${domain.company}»?`) && save(null)}>ביטול השיוך</Button>}
            </> : s?.company_id && !s.dismissed ? <>
                <Typography variant="body2">שייך ל<b>{s.company}</b>?</Typography>
                <Help k="suggestions" extra={s.reason}><Chip size="small" variant="outlined" color={s.confidence === 'high' ? 'success' : s.confidence === 'medium' ? 'warning' : 'default'}
                    label={`הצעה · ${CONF_HE[s.confidence || 'low']}`} sx={{ cursor: 'help' }} /></Help>
                {canWrite && <>
                    <Button size="small" variant="contained" data-testid="dom-company-accept" onClick={() => save(s.company_id!)}>אישור</Button>
                    <Button size="small" onClick={() => save(null, true)}>לא זה</Button>
                    <Button size="small" onClick={() => setEdit(true)}>לקוח אחר</Button>
                </>}
            </> : <>
                <Typography variant="body2" color="text.secondary">לא משויך ללקוח</Typography>
                {canWrite && <Button size="small" onClick={() => setEdit(true)}>שיוך</Button>}
            </>}
        </Box>
    );
};
