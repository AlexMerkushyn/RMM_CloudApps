/**
 * «תיק לקוח» → «מחשבים»: the computers of the ScreenConnect groups linked to this company (all of them, connected or not),
 * in folding sections by Site / Tag. Read-only: groups are linked only on the module page «מחשבים» → «קבוצות וחברות»
 * (owner 2026-10-18) — here the company's groups are only shown, on the title line. `?machine=<session id>` opens that
 * computer's details (the ScreenConnect icon's «פתיחה בדף «מחשבים»», owner 2026-11-28).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Alert, Box, Chip, Typography } from '@mui/material';
import { Computer as PcIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { ScCompany } from '../../types/screenconnect';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';
import { ScMachinesGrid } from './ScMachinesGrid';
import { ago } from './scUtil';

export const ScCompanyView: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const [d, setD] = useState<ScCompany | null>(null);
    const [params] = useSearchParams();
    const openId = params.get('machine');                     // «פתיחה בדף «מחשבים»» (owner 2026-11-28)
    const fetchData = useCallback(() => api.scCompany(companyId).then(setD)
        .catch(e => { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את המחשבים'), { variant: 'error' }); }), [companyId, enqueueSnackbar]);
    useEffect(() => { fetchData(); }, [fetchData]);
    if (!d) return null;
    const canLink = checkPermission(user, 'screenconnect.settings', 'write');
    return (
        <Box data-testid="sc-company">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                <PcIcon color="primary" />
                <Typography variant="h6" fontWeight={700}>מחשבים (ScreenConnect)</Typography>
                {d.groups.length > 0 && <Typography variant="body2" color="text.secondary" sx={{ mx: 1 }}>קבוצות:</Typography>}
                {d.groups.map(g => <Chip key={g.group_key} size="small" variant="outlined" color="primary" label={<bdi dir="ltr">{`${g.label} · ${g.machines}`}</bdi>}
                    data-testid="sc-company-group" />)}
                <Box sx={{ flex: 1 }} />
                {d.last_full_at && <Typography variant="caption" color="text.secondary">עודכן {ago(d.last_full_at)}</Typography>}
            </Box>
            {!d.configured && <Alert severity="info" sx={{ mb: 2 }}>החיבור ל-ScreenConnect עוד לא הוגדר («ניהול» ← «מודולים ואינטגרציות» ← ScreenConnect).</Alert>}
            {d.configured && !d.groups.length && <Alert severity="info" sx={{ mb: 2 }}>
                לחברה עוד לא שויכה קבוצה ב-ScreenConnect. השיוך נעשה בדף «מחשבים» ← «קבוצות וחברות»{canLink ? <> — <Link to="/screenconnect/groups">לשיוך</Link></> : ''}.
            </Alert>}
            {d.groups.length > 0 && <ScMachinesGrid rows={d.machines} showCompany={false} bySite height="calc(100vh - 360px)" onChanged={fetchData}
                exportName={`computers-${companyId.slice(0, 8)}`} openId={openId} />}
        </Box>
    );
};
