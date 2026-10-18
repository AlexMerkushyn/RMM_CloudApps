/**
 * On a company's «עובדים»: the Priority sync of this company (state, «בדיקה», «סנכרן עכשיו מ-Priority») and the employees
 * waiting for deletion (cancel). ?deletions=1 (the link in the Creator e-mail) opens the waiting list.
 * Both buttons only READ from Priority (owner 2026-10-18): «בדיקה» shows what would change, «סנכרן עכשיו מ-Priority» writes
 * Priority's data to the portal — what the portal has and did not send is replaced, so with such changes on the page the
 * run first does «בדיקה» and asks (one more read). Sending to Priority is «סנכרון ... ל-Priority» on the page.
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
import { CustomerPicker } from './CustomerPicker';
import { PriorityPush } from '../M365/PriorityPush';
import { STATUS } from './psLabels';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');

export const EmployeesSyncBar: React.FC<{ companyId: string; labels: Record<string, string>; reloadKey: number; onChanged: () => void; pendingCount?: number; canApprove?: boolean;
    unsent?: number }> = ({ companyId, labels, reloadKey, onChanged, pendingCount = 0, canApprove = false, unsent = 0 }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [params] = useSearchParams();
    const [s, setS] = useState<PsCompanyState | null>(null);
    const [showDel, setShowDel] = useState(params.get('deletions') === '1');
    const [check, setCheck] = useState<PsRun | null | 'busy'>(null);
    const [running, setRunning] = useState(false);
    const [approve, setApprove] = useState(false);
    const [confirm, setConfirm] = useState<PsRun | null>(null);     // «סנכרן עכשיו מ-Priority» would replace unsent data
    const load = useCallback(() => api.psCompanyState(companyId).then(setS).catch(() => setS(null)), [companyId]);
    useEffect(() => { load(); }, [load, reloadKey]);
    if (!s) return null;
    if (!s.custname && !s.pending.length) {
        // not linked to a Priority customer: say so (the bar used to vanish — «nothing happens») and let it be linked here
        if (!s.can_check && !s.can_run) return null;
        return (
            <Paper variant="outlined" sx={{ p: 1.25, mb: 1.5, borderRadius: 2, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }} data-testid="emp-sync-bar">
                <SyncIcon color="disabled" fontSize="small" />
                <Typography variant="body2">החברה לא משויכת ללקוח ב-Priority — אין סנכרון עובדים.</Typography>
                {s.can_run && <CustomerPicker value={null} width={300} label="שיוך ללקוח ב-Priority" onChange={async v => {
                    if (!v) return;
                    try { await api.psSetCustname(companyId, v.custname); enqueueSnackbar(`שויך ל-${v.custname} · ${v.custdes}`, { variant: 'success' }); load(); }
                    catch (e) { enqueueSnackbar(apiErrorText(e, 'השיוך נכשל'), { variant: 'error' }); }
                }} />}
            </Paper>
        );
    }
    const doCheck = async () => {
        setCheck('busy');
        try { setCheck(await api.psCheck(companyId)); } catch (e) { setCheck(null); enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' }); }
    };
    // «סנכרן עכשיו מ-Priority»: with unsent changes on the page — «בדיקה» first and a warning of what is replaced
    const askRun = async () => {
        if (unsent > 0) {
            setCheck('busy');
            try {
                const r = await api.psCheck(companyId);
                setCheck(null);
                if (r.counts?.lost) { setConfirm(r); return; }
            } catch (e) { setCheck(null); enqueueSnackbar(apiErrorText(e, 'הבדיקה נכשלה'), { variant: 'error' }); return; }
        }
        if (!window.confirm(`לסנכרן עכשיו מ-Priority (לקוח ${s.custname})? הנתונים בפורטל יתעדכנו לפי Priority. ל-Priority לא נשלח דבר.`)) return;
        run();
    };
    // the run is in the background: show it running and wait for its result (the state's last run changes)
    const run = async () => {
        setConfirm(null);
        const before = s.last_run?.id ?? 0;
        try { await api.psRun(companyId); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); return; }
        setRunning(true);
        const started = Date.now();
        while (Date.now() - started < 180000) {
            await new Promise(r => setTimeout(r, 3000));
            const st = await api.psCompanyState(companyId).catch(() => null);
            if (st?.last_run && st.last_run.id !== before && st.last_run.status !== 'running') {
                setS(st);
                const c = st.last_run.counts || {};
                const msg = st.last_run.status === 'error' ? `הסנכרון נכשל: ${st.last_run.error}`
                    : `הסנכרון מ-Priority הסתיים: ${c.pulled || 0} עובדים עודכנו בפורטל, ${c.created_portal || 0} עובדים חדשים${c.lost ? `, אצל ${c.lost} הוחלף מידע שלא נשלח` : ''}${c.errors ? `, ${c.errors} שגיאות` : ''}`;
                enqueueSnackbar(msg, { variant: st.last_run.status === 'ok' ? 'success' : st.last_run.status === 'error' ? 'error' : 'warning', autoHideDuration: 10000 });
                setRunning(false);
                onChanged();
                return;
            }
        }
        setRunning(false);
        enqueueSnackbar('הסנכרון עדיין רץ ברקע — התוצאה תופיע ביומן', { variant: 'info' });
        load();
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
                {pendingCount > 0 && s.custname && canApprove && <Button size="small" variant="contained" color="warning" onClick={() => setApprove(true)} data-testid="emp-sync-approve">
                    {pendingCount} ממתינים לאישור ל-Priority</Button>}
                {s.pending.length > 0 && <Button size="small" color="warning" onClick={() => setShowDel(v => !v)} data-testid="emp-sync-pending">
                    {s.pending.length} ממתינים למחיקה</Button>}
                {s.can_check && s.custname && <Tooltip title="מה ישתנה בפורטל בסנכרון מ-Priority — בלי לשנות דבר"><Button size="small" startIcon={<CheckIcon />} onClick={doCheck} data-testid="emp-sync-check">בדיקה</Button></Tooltip>}
                {s.can_run && s.custname && s.sync_on && <Tooltip title="מעדכן את העובדים בפורטל לפי Priority. ל-Priority לא נשלח דבר"><span><Button size="small" variant="outlined" disabled={running || check === 'busy'} data-testid="emp-sync-run"
                    startIcon={running ? <CircularProgress size={14} /> : <RunIcon />} onClick={askRun}>{running ? 'מסנכרן…' : 'סנכרן עכשיו מ-Priority'}</Button></span></Tooltip>}
                {s.can_run && s.custname && !s.sync_on && <Tooltip title="הסנכרון כבוי בהגדרות (ניהול ← סנכרון עובדים ↔ Priority)"><span><Button size="small" disabled startIcon={<RunIcon />}>סנכרן עכשיו מ-Priority</Button></span></Tooltip>}
            </Box>
            <Collapse in={showDel && s.pending.length > 0} unmountOnExit>
                <Alert severity="warning" sx={{ mt: 1 }}>
                    עובדים אלה יימחקו מהפורטל ו{s.delete.mode === 'delete' ? 'מ-Priority' : 'יסומנו «לא פעיל» ב-Priority'} במועד שבטבלה. {s.can_cancel ? 'אפשר לבטל עד אז.' : 'ביטול — רק בעלי הרשאת «ביטול מחיקה ממתינה» (או Creator).'}
                </Alert>
                <DeletionsTable rows={s.pending} canCancel={s.can_cancel} showCompany={false} onChanged={() => { load(); onChanged(); }} />
            </Collapse>
            {approve && (
                <Dialog open onClose={() => { setApprove(false); onChanged(); }} maxWidth="lg" fullWidth>
                    <DialogTitle>אישור לעובדים — מה שהגיע מ-Microsoft 365 / Active Directory</DialogTitle>
                    <DialogContent dividers><PriorityPush companyId={companyId} canWrite={canApprove} generic /></DialogContent>
                    <DialogActions><Button onClick={() => { setApprove(false); onChanged(); load(); }}>סגירה</Button></DialogActions>
                </Dialog>
            )}
            {confirm && (
                <Dialog open onClose={() => setConfirm(null)} maxWidth="lg" fullWidth>
                    <DialogTitle>מידע שלא נשלח ל-Priority יוחלף</DialogTitle>
                    <DialogContent dividers>
                        <Alert severity="warning" sx={{ mb: 1.5 }}>
                            בעובדים האלה יש בפורטל שינויים שעוד לא נשלחו ל-Priority. הסנכרון מ-Priority יחליף אותם בנתוני Priority.
                            כדי לשמור אותם — סגרו את החלון ולחצו קודם «סנכרון ... ל-Priority».
                        </Alert>
                        <RunRows run={{ ...confirm, rows: (confirm.rows || []).filter(r => (r.lost || []).length) }} labels={labels} />
                    </DialogContent>
                    <DialogActions>
                        <Button onClick={() => setConfirm(null)}>ביטול</Button>
                        <Button color="warning" variant="contained" onClick={run} data-testid="emp-sync-run-confirm">להחליף בנתוני Priority ולסנכרן</Button>
                    </DialogActions>
                </Dialog>
            )}
            {check && (
                <Dialog open onClose={() => setCheck(null)} maxWidth="lg" fullWidth>
                    <DialogTitle>בדיקה — מה ישתנה בפורטל בסנכרון מ-Priority</DialogTitle>
                    <DialogContent dividers>{check === 'busy' ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <RunRows run={check} labels={labels} />}</DialogContent>
                    <DialogActions><Button onClick={() => setCheck(null)}>סגירה</Button></DialogActions>
                </Dialog>
            )}
        </Paper>
    );
};
