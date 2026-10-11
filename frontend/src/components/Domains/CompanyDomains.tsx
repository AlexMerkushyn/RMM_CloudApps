/**
 * «תיק לקוח» → «דומיינים» (portfolio.domains or domains:read): the domains linked to this company — level and score,
 * the main issue, certificate and registration, DMARC. domains:write adds a domain straight to the company.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, Card, CardActionArea, CardContent, CircularProgress, TextField, Typography } from '@mui/material';
import { Add as AddIcon } from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { Domain } from '../../types/domain';
import { apiErrorText } from '../../utils/passwords';
import { DaysChip, DmarcChip, LevelChip } from './domainUi';

export const CompanyDomains: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { user } = useAuth();
    const navigate = useNavigate();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'domains', 'write');
    const canOpen = checkPermission(user, 'domains', 'read');
    const [list, setList] = useState<Domain[] | null>(null);
    const [add, setAdd] = useState('');
    const load = useCallback(() => api.getCompanyDomains(companyId).then(setList).catch(e => { setList([]); enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }), [companyId, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    if (!list) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const addDomains = async () => {
        const urls = add.split(/[\s,;]+/).filter(Boolean);
        if (!urls.length) return;
        try {
            const r = await api.createDomains(urls);
            for (const d of r.created) await api.setDomainCompany(d.id, companyId);
            enqueueSnackbar(`נוספו ${r.created.length}${r.skipped.length ? ` · דולגו ${r.skipped.length} (כבר במעקב — אפשר לשייך מהרשימה)` : ''}`, { variant: 'success' });
            setAdd('');
            load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    return (
        <Box data-testid="company-domains">
            {canWrite && (
                <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                    <TextField size="small" label="הוספת דומיין ללקוח" placeholder="example.co.il" value={add} onChange={e => setAdd(e.target.value)}
                        onKeyDown={e => e.key === 'Enter' && addDomains()} inputProps={{ dir: 'ltr' }} sx={{ minWidth: 260 }} />
                    <Button variant="outlined" startIcon={<AddIcon />} onClick={addDomains} disabled={!add.trim()}>הוספה</Button>
                </Box>
            )}
            {!list.length ? <Alert severity="info">אין דומיינים משויכים ללקוח הזה. משייכים מ«מעקב דומיינים» (הפורטל גם מציע שיוך לפי Microsoft 365 ומיילי העובדים).</Alert> : (
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))' }}>
                    {list.map(d => (
                        <Card key={d.id} variant="outlined" sx={{ borderRadius: 3 }}>
                            <CardActionArea disabled={!canOpen} onClick={() => navigate(`/domains/${d.id}`)}>
                                <CardContent>
                                    <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, alignItems: 'center' }}>
                                        <Typography variant="subtitle1" fontWeight={700} dir="ltr" noWrap>{d.url}</Typography>
                                        <LevelChip health={d.health} score={d.score} />
                                    </Box>
                                    {d.top_issue && <Typography variant="body2" sx={{ mt: 1 }}>{d.top_issue}</Typography>}
                                    <Box sx={{ display: 'flex', gap: 1, mt: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                        <Typography variant="caption" color="text.secondary">SSL</Typography>
                                        <DaysChip date={d.ssl_expiry_date} help="ssl" empty={d.ssl_status === 'none' ? 'דואר בלבד' : '—'} />
                                        <Typography variant="caption" color="text.secondary">רישום</Typography>
                                        <DaysChip date={d.domain_expiry_date} help="registration" />
                                        <DmarcChip dmarc={d.summary?.dmarc} mail={d.summary?.mail} />
                                    </Box>
                                </CardContent>
                            </CardActionArea>
                        </Card>
                    ))}
                </Box>
            )}
        </Box>
    );
};

export default CompanyDomains;
