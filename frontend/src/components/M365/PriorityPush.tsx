/**
 * «שליחה ל-Priority» of one company (backend services/m365/priority_push.py): the comparison of its employees with the
 * contacts of its Priority customer — create / update (old → new per field) / mark inactive — rows ticked by default,
 * a person approves and sends. Contacts only in Priority are listed; the history shows every push (approved and the
 * nightly automatic deactivation).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Link, Paper, Table,
    TableBody, TableCell, TableHead, TableRow, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { CloudUpload as SendIcon, ExpandMore as MoreIcon, Refresh as RefreshIcon, WarningAmber as WarnIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M365Plan, M365PushRun } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { ACTION, MATCH, dt } from './m365Util';

type Show = 'todo' | 'all' | 'create' | 'update' | 'deactivate';
const DO = ['create', 'update', 'deactivate', 'add_local'];

/** generic: the approval of what Microsoft 365 or Active Directory brought (routers/priority_sync.py /company/{id}/approval…) */
export const PriorityPush: React.FC<{ companyId: string; canWrite: boolean; generic?: boolean; source?: 'm365' | 'ad' }> = ({ companyId, canWrite, generic, source }) => {
    const loadPlan = useCallback((id: string) => (generic ? api.psApprovalPlan(id, source) : api.m365Plan(id)), [generic, source]);
    const loadRuns = generic ? api.psApprovals : api.m365PushRuns;
    const doPush = generic ? api.psApprove : api.m365Push;
    const { enqueueSnackbar } = useSnackbar();
    const [plan, setPlan] = useState<M365Plan | null>(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [chosen, setChosen] = useState<Set<string>>(new Set());
    const [show, setShow] = useState<Show>('todo');
    const [confirm, setConfirm] = useState(false);
    const [busy, setBusy] = useState(false);
    const [runs, setRuns] = useState<M365PushRun[]>([]);
    const [onlyOpen, setOnlyOpen] = useState(false);
    const fetchAll = useCallback(() => Promise.all([
        loadPlan(companyId).then(p => {
            setPlan(p); setError('');
            // new people are NOT ticked: each one is chosen on purpose (service accounts come too); updates of people
            // already in Priority are (owner 2026-10-13)
            setChosen(new Set(p.rows.filter(r => r.action === 'update' || r.action === 'deactivate').map(r => r.employee_id)));
        }).catch(e => { setError(apiErrorText(e, 'ההשוואה עם Priority נכשלה')); setPlan(null); }),
        loadRuns(companyId).then(setRuns).catch(() => undefined),
    ]), [companyId, loadPlan, loadRuns]);
    useEffect(() => { fetchAll(); }, [fetchAll]);
    const load = () => { setLoading(true); return fetchAll().finally(() => setLoading(false)); };
    const actionable = useMemo(() => (plan?.rows || []).filter(r => DO.includes(r.action)), [plan]);
    const shown = useMemo(() => (plan?.rows || []).filter(r => (show === 'all' ? r.action !== 'none' : show === 'todo' ? actionable.includes(r) : r.action === show)), [plan, show, actionable]);
    const picked = actionable.filter(r => chosen.has(r.employee_id));
    const count = (a: string) => picked.filter(r => r.action === a).length;
    const send = async () => {
        setBusy(true);
        try {
            const r = await doPush(companyId, picked.map(x => x.employee_id));
            const c = r.counts;
            if (plan?.local) { enqueueSnackbar(`נוספו ל«עובדים»: ${c.add_local || 0}`, { variant: 'success' }); setConfirm(false); await load(); setBusy(false); return; }
            enqueueSnackbar(`נשלח ל-Priority: ${c.create || 0} חדשים, ${c.update || 0} עודכנו, ${c.deactivate || 0} סומנו כלא פעילים${c.error ? ` · ${c.error} שגיאות` : ''}`,
                { variant: c.error ? 'warning' : 'success', autoHideDuration: 9000 });
            setConfirm(false);
            await load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error', autoHideDuration: 10000 }); }
        setBusy(false);
    };
    if (!plan && !error) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (error) {
        return (
            <Alert severity="warning" action={<Button onClick={load} startIcon={<RefreshIcon />}>שוב</Button>}>
                {error}
                {error.includes('דף הבית') && <> — <Link component={RouterLink} to={`/portfolio/${companyId}/home`}>לדף הבית של החברה</Link></>}
            </Alert>
        );
    }
    if (!plan) return null;
    return (
        <Box data-testid="m365-priority">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
                    <Box sx={{ flex: 1, minWidth: 240 }}>
                        {plan.local ? <>
                            <Typography variant="subtitle1" fontWeight={700}>לחברה אין לקוח ב-Priority</Typography>
                            <Typography variant="body2" color="text.secondary">
                                העובדים ש{source === 'ad' ? 'הגיעו מ-Active Directory' : source === 'm365' ? 'הגיעו מ-Microsoft 365' : 'הגיעו מ-Microsoft 365 / Active Directory'} ממתינים כאן. אישור מוסיף אותם ל«עובדים» של החברה.
                                כשיוגדר לחברה מספר לקוח ב-Priority, הסנכרון ייקח משם.
                            </Typography>
                        </> : <>
                            <Typography variant="subtitle1" fontWeight={700}>לקוח ב-Priority: <bdi>{plan.custname}</bdi> — {plan.customer?.custdes}</Typography>
                            <Typography variant="body2" color="text.secondary">
                                העובדים ש{source === 'ad' ? 'הגיעו מ-Active Directory' : source === 'm365' ? 'הגיעו מ-Microsoft 365' : 'הגיעו מ-Microsoft 365 / Active Directory'} ממתינים כאן ולא מופיעים ב«עובדים».
                                אחרי אישור («שליחה») הם נוצרים ב-Priority ומופיעים ב«עובדים» — הרשימה הראשית של החברה. שינויים בעובדים קיימים נשלחים אחרי אישור באותו אופן.
                            </Typography>
                        </>}
                    </Box>
                    <Button startIcon={loading ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={load} disabled={loading}>רענון</Button>
                    {canWrite && <Button variant="contained" color="success" startIcon={<SendIcon />} disabled={!picked.length || busy} onClick={() => setConfirm(true)}
                        data-testid="m365-push">{plan.local ? `הוספה ל«עובדים» (${picked.length})` : `שליחה ל-Priority (${picked.length})`}</Button>}
                </Box>
                {plan.demo && <Alert severity="info" sx={{ mt: 1.5 }}>טננט הדגמה — אפשר לראות את ההשוואה, אבל נתוני הדגמה לא נשלחים ל-Priority אמיתי.</Alert>}
                {plan.mock && <Alert severity="info" sx={{ mt: 1.5 }}>Priority במצב MOCK — לא נשלח דבר באמת.</Alert>}
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5 }}>
                    {(plan.local ? ['add_local'] as const : ['create', 'update', 'deactivate', 'unchanged'] as const).map(a => (
                        <Chip key={a} label={`${ACTION[a].label}: ${plan.counts[a] || 0}`} color={ACTION[a].color} variant={plan.counts[a] ? 'filled' : 'outlined'} />
                    ))}
                    {plan.only_in_priority.length > 0 && <Chip label={`רק ב-Priority: ${plan.only_in_priority.length}`} variant="outlined" onClick={() => setOnlyOpen(!onlyOpen)} />}
                </Box>
            </Paper>

            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                <ToggleButtonGroup size="small" exclusive value={show} onChange={(_, v) => v && setShow(v)}>
                    <ToggleButton value="todo">לשליחה ({actionable.length})</ToggleButton><ToggleButton value="create">חדשים</ToggleButton>
                    <ToggleButton value="update">עדכונים</ToggleButton><ToggleButton value="deactivate">לא פעילים</ToggleButton><ToggleButton value="all">הכול</ToggleButton>
                </ToggleButtonGroup>
                {canWrite && <>
                    <Button size="small" onClick={() => setChosen(new Set(actionable.map(r => r.employee_id)))}>סימון הכול</Button>
                    <Button size="small" onClick={() => setChosen(new Set([...chosen, ...shown.filter(r => DO.includes(r.action)).map(r => r.employee_id)]))}>סימון המוצגים</Button>
                    <Button size="small" onClick={() => setChosen(new Set())}>ניקוי</Button>
                </>}
            </Box>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow>
                        {canWrite && <TableCell padding="checkbox" />}
                        <TableCell>עובד</TableCell><TableCell>פעולה</TableCell><TableCell>זוהה לפי</TableCell><TableCell>מה ישתנה ב-Priority</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {shown.map(r => {
                            const can = DO.includes(r.action);
                            return (
                                <TableRow key={r.employee_id} hover sx={{ opacity: r.action === 'unchanged' ? 0.6 : 1, verticalAlign: 'top' }}>
                                    {canWrite && <TableCell padding="checkbox">{can && <Checkbox size="small" checked={chosen.has(r.employee_id)} inputProps={{ 'aria-label': `שליחת ${r.name}` }}
                                        onChange={e => { const n = new Set(chosen); if (e.target.checked) n.add(r.employee_id); else n.delete(r.employee_id); setChosen(n); }} />}</TableCell>}
                                    <TableCell>
                                        <Typography variant="body2" fontWeight={600}>{r.name}</Typography>
                                        <Typography variant="caption" color="text.secondary" dir="ltr">{r.email}</Typography>
                                        {r.source === 'm365' && <Chip size="small" label="M365" variant="outlined" sx={{ height: 18, mr: 0.5 }} />}
                                        {r.source === 'ad' && <Chip size="small" label="AD" variant="outlined" sx={{ height: 18, mr: 0.5 }} />}
                                    </TableCell>
                                    <TableCell><Chip size="small" label={ACTION[r.action].label} color={ACTION[r.action].color} variant={r.action === 'unchanged' ? 'outlined' : 'filled'} /></TableCell>
                                    <TableCell>{r.match ? MATCH[r.match] : '—'}{r.key && <Typography variant="caption" color="text.secondary" display="block">{r.key.NAME}</Typography>}</TableCell>
                                    <TableCell>
                                        {r.changes.map(c => (
                                            <Typography key={c.field} variant="caption" component="div">
                                                <b>{c.label}:</b> {c.old ? <><s style={{ opacity: 0.6 }}>{c.old}</s> ← </> : null}<bdi>{c.new || '(ריק)'}</bdi>
                                            </Typography>
                                        ))}
                                        {r.warnings.map(w => <Typography key={w} variant="caption" color="warning.dark" component="div"><WarnIcon sx={{ fontSize: 13, verticalAlign: 'middle' }} /> {w}</Typography>)}
                                    </TableCell>
                                </TableRow>
                            );
                        })}
                        {!shown.length && <TableRow><TableCell colSpan={5}><Typography variant="body2" color="text.secondary" sx={{ py: 2, textAlign: 'center' }}>אין שורות — Priority מעודכן 👍</Typography></TableCell></TableRow>}
                    </TableBody>
                </Table>
            </Paper>

            <Collapse in={onlyOpen}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mt: 2 }}>
                    <Typography variant="subtitle2" gutterBottom>אנשי קשר שקיימים רק ב-Priority (לא נוגעים בהם)</Typography>
                    <Table size="small"><TableBody>{plan.only_in_priority.map((c, i) => (
                        <TableRow key={i}><TableCell>{c.NAME}</TableCell><TableCell dir="ltr">{c.EMAIL || '—'}</TableCell><TableCell dir="ltr">{c.CELLPHONE || '—'}</TableCell>
                            <TableCell>{c.inactive ? 'לא פעיל' : ''}</TableCell></TableRow>
                    ))}</TableBody></Table>
                </Paper>
            </Collapse>

            {runs.length > 0 && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mt: 2 }}>
                    <Typography variant="subtitle2" gutterBottom>היסטוריית שליחות</Typography>
                    <Table size="small"><TableBody>{runs.map(r => <RunRow key={r.id} r={r} />)}</TableBody></Table>
                </Paper>
            )}

            <Dialog open={confirm} onClose={() => !busy && setConfirm(false)} maxWidth="xs" fullWidth>
                <DialogTitle>{plan.local ? 'הוספה ל«עובדים»' : `שליחה ל-Priority — ${plan.custname}`}</DialogTitle>
                <DialogContent>
                    {plan.local ? <Typography variant="body2">{count('add_local')} עובדים יתווספו ל«עובדים» של החברה.</Typography> : <>
                        <Typography variant="body2" gutterBottom>יישלחו ל-Priority:</Typography>
                        <Typography variant="body2">• {count('create')} אנשי קשר חדשים</Typography>
                        <Typography variant="body2">• {count('update')} עדכונים</Typography>
                        <Typography variant="body2">• {count('deactivate')} סימונים כלא פעיל</Typography>
                        <Alert severity="info" sx={{ mt: 1.5 }}>נשלחים רק השדות שבהגדרות. סיסמת האתר, הדגלים והסטטוס ב-Priority לא משתנים, ואיש קשר לא נמחק אף פעם.</Alert>
                    </>}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setConfirm(false)} disabled={busy}>ביטול</Button>
                    <Button variant="contained" color="success" onClick={send} disabled={busy} data-testid="m365-push-confirm"
                        startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <SendIcon />}>{plan.local ? 'הוספה' : 'שליחה'}</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};

const RunRow: React.FC<{ r: M365PushRun }> = ({ r }) => {
    const [open, setOpen] = useState(false);
    const errors = r.rows.filter(x => x.status === 'error');
    return (
        <>
            <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => setOpen(!open)}>
                <TableCell>{dt(r.at)}</TableCell>
                <TableCell>{r.trigger === 'auto-deactivate' ? 'אוטומטי (עזבו)' : `אושר ע"י ${r.user_name}`}</TableCell>
                <TableCell>{r.counts.create || 0} חדשים · {r.counts.update || 0} עודכנו · {r.counts.deactivate || 0} לא פעילים</TableCell>
                <TableCell>{errors.length ? <Chip size="small" color="error" label={`${errors.length} שגיאות`} /> : <Chip size="small" color="success" variant="outlined" label="הצליח" />}</TableCell>
                <TableCell><MoreIcon fontSize="small" sx={{ transform: open ? 'rotate(180deg)' : 'none' }} /></TableCell>
            </TableRow>
            {open && r.rows.map((x, i) => (
                <TableRow key={i}><TableCell /><TableCell>{x.name}</TableCell><TableCell>{ACTION[x.action]?.label || x.action}</TableCell>
                    <TableCell colSpan={2}><Tooltip title={x.message}><span>{x.status === 'ok' ? 'בוצע' : x.status === 'partial' ? 'חלקי' : 'שגיאה'}{x.message ? ` — ${x.message}` : ''}</span></Tooltip></TableCell></TableRow>
            ))}
        </>
    );
};
