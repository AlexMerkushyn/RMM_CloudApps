/**
 * On a company's «עובדים»: the Priority sync of this company (state, «בדיקה», «סנכרון עכשיו») and the employees waiting
 * for deletion (cancel). ?deletions=1 (the link in the Creator e-mail) opens the waiting list.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Alert, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Tooltip, Typography } from '@mui/material';
import { PlayArrow as RunIcon, Search as CheckIcon, SyncAlt as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { PsCompanyState, PsRun } from '../../types/prioritySync';
import { apiErrorText } from '../../utils/passwords';
import { DeletionsTable } from '../Admin/PrioritySyncSection';
import { RunRows } from './RunRows';
import { STATUS } from './psLabels';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');

export const EmployeesSyncBar: React.FC<{ companyId: string; labels: Record<string, string>; reloadKey: number; onChanged: () => void }> = ({ companyId, labels, reloadKey, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [params] = useSearchParams();
    const [s, setS] = useState<PsCompanyState | null>(null);
    const [showDel, setShowDel] = useState(params.get('deletions') === '1');
    const [check, setCheck] = useState<PsRun | null | 'busy'>(null);
    const load = useCallback(() => api.psCompanyState(companyId).then(setS).catch(() => setS(null)), [companyId]);
    useEffect(() => { load(); }, [load, reloadKey]);
    if (!s) return null;
    const hasSync = !!s.custname && (s.enabled || s.can_check);
    if (!hasSync && !s.pending.length) return null;
    const doCheck = async () => {
        setCheck('busy');
        try { setCheck(await api.psCheck(companyId)); } catch (e) { setCheck(null); enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' }); }
    };
    const run = async () => {
        if (!window.confirm(`לסנכרן עכשיו עם Priority (לקוח ${s.custname})? השינויים נכתבים גם ל-Priority.`)) return;
        try {
            await api.psRun(companyId);
            enqueueSnackbar('הסנכרון התחיל ברקע — הרשימה תתעדכן בעוד רגע', { variant: 'success' });
            setTimeout(() => { load(); onChanged(); }, 10000);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    const last = s.last_run;
    return (
        <Paper variant="outlined" sx={{ p: 1.25, mb: 1.5, borderRadius: 2 }} data-testid="emp-sync-bar">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <SyncIcon color={s.sync_on && s.enabled ? 'primary' : 'disabled'} fontSize="small" />
                <Typography variant="body2" fontWeight={600}>Priority {s.custname ? `· ${s.custname}` : ''}</Typography>
                <Chip size="small" variant="outlined" label={!s.sync_on ? 'הסנכרון כבוי' : s.enabled ? `אוטומטי כל ${s.interval_hours} שעות` : 'לא מסונכרנת אוטומטית'} />
                {last && <Tooltip title={last.error || ''}><Chip size="small" color={STATUS[last.status]?.color} label={`אחרון: ${dt(last.finished_at || last.started_at)} · ${STATUS[last.status]?.label || last.status}`} /></Tooltip>}
                {s.next_run_at && <Typography variant="caption" color="text.secondary">הבא: {dt(s.next_run_at)}</Typography>}
                <Box sx={{ flex: 1 }} />
                {s.pending.length > 0 && <Button size="small" color="warning" onClick={() => setShowDel(v => !v)} data-testid="emp-sync-pending">
                    {s.pending.length} ממתינים למחיקה</Button>}
                {s.can_check && s.custname && <Button size="small" startIcon={<CheckIcon />} onClick={doCheck} data-testid="emp-sync-check">בדיקה</Button>}
                {s.can_run && s.custname && s.sync_on && <Button size="small" variant="outlined" startIcon={<RunIcon />} onClick={run}>סנכרון עכשיו</Button>}
            </Box>
            <Collapse in={showDel && s.pending.length > 0} unmountOnExit>
                <Alert severity="warning" sx={{ mt: 1 }}>
                    עובדים אלה יימחקו מהפורטל ו{s.delete.mode === 'delete' ? 'מ-Priority' : 'יסומנו «לא פעיל» ב-Priority'} במועד שבטבלה. {s.can_cancel ? 'אפשר לבטל עד אז.' : 'ביטול — רק בעלי הרשאת «ביטול מחיקה ממתינה» (או Creator).'}
                </Alert>
                <DeletionsTable rows={s.pending} canCancel={s.can_cancel} showCompany={false} onChanged={() => { load(); onChanged(); }} />
            </Collapse>
            {check && (
                <Dialog open onClose={() => setCheck(null)} maxWidth="lg" fullWidth>
                    <DialogTitle>בדיקה מול Priority — מה ישתנה</DialogTitle>
                    <DialogContent dividers>{check === 'busy' ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <RunRows run={check} labels={labels} />}</DialogContent>
                    <DialogActions><Button onClick={() => setCheck(null)}>סגירה</Button></DialogActions>
                </Dialog>
            )}
        </Paper>
    );
};
