/**
 * The dialogs of «עובדים» around Priority / M365 / AD (owner 2026-10-19, backend routers/employees.py):
 * - SuggestionsDialog — «הצעות קישור»: rows that look like the same person (why: the same e-mail / phone / name); each opens
 *   the comparison (MergeDialog) or is rejected («לא אותו אדם»).
 * - ConflictDialog — one employee's contradictions with Priority (the portal's value vs Priority's, with the explanation) and
 *   values Priority refused; a person chooses which stays.
 * - HiddenDialog — «מוסתרים»: deleted people, kept so no sync brings them back; restore / forget for good.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Table, TableBody, TableCell,
    TableHead, TableRow, Typography,
} from '@mui/material';
import { CallMerge as MergeIcon, DeleteForever as ForgetIcon, PersonOff as NotSameIcon, Restore as RestoreIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type EmpHistoryRow, type EmpSide, type EmpSuggestion, type Employee } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { fieldValue, formatValue, type EmpSettings } from './employeeFields';
import { MergeDialog, type MergeTarget } from './MergeDialog';

const Person: React.FC<{ p: EmpSide }> = ({ p }) => (
    <Box>
        <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center', flexWrap: 'wrap' }}>
            <Typography variant="body2" fontWeight={700}>{p.name}</Typography>
            <Chip size="small" label={p.label} variant="outlined" sx={{ height: 18 }} />
            {p.inactive && <Chip size="small" label="לא פעיל" color="error" variant="outlined" sx={{ height: 18 }} />}
        </Box>
        <Typography variant="caption" color="text.secondary" component="div" dir="ltr" sx={{ textAlign: 'right' }}>{[p.email, p.phone].filter(Boolean).join(' · ')}</Typography>
        {p.position && <Typography variant="caption" color="text.secondary">{p.position}</Typography>}
    </Box>
);

export const SuggestionsDialog: React.FC<{ companyId: string; open: boolean; onClose: () => void; onChanged: () => void; canDecide: boolean }> = ({ companyId, open, onClose, onChanged, canDecide }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<EmpSuggestion[] | null>(null);
    const [target, setTarget] = useState<MergeTarget | null>(null);
    const load = useCallback(() => api.employeeSuggestions(companyId).then(setRows).catch(e => { setRows([]); enqueueSnackbar(apiErrorText(e, 'הטעינה נכשלה'), { variant: 'error' }); }),
        [companyId, enqueueSnackbar]);
    useEffect(() => { if (open) load(); }, [open, load]);
    const reject = async (s: EmpSuggestion) => {
        try {
            const r = await api.suggestionReject(companyId, s.id);
            enqueueSnackbar(r.created ? 'סומן «לא אותו אדם» — איש הקשר נוסף כעובד נפרד' : 'סומן «לא אותו אדם» — ההצעה לא תחזור', { variant: 'success' });
            load(); onChanged();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    if (!open) return null;
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth data-testid="suggestions-dialog">
            <DialogTitle>הצעות קישור</DialogTitle>
            <DialogContent dividers>
                <Alert severity="info" sx={{ mb: 1.5 }}>
                    הפורטל לא מחבר ולא מאחד אנשים לבד. כשעובד ממקור אחד (Priority, Microsoft 365, Active Directory, Excel) נראה כמו עובד אחר —
                    לפי מייל, אחר כך טלפון, אחר כך שם — הוא מוצג כאן. פתחו «השוואה ואיחוד» כדי לראות כל שדה ולבחור, או «לא אותו אדם».
                </Alert>
                {!rows ? <Box textAlign="center" py={4}><CircularProgress /></Box> : !rows.length ? <Typography color="text.secondary">אין הצעות פתוחות</Typography> : rows.map(s => (
                    <Paper key={s.id} variant="outlined" sx={{ p: 1.5, mb: 1, borderRadius: 2 }} data-testid="suggestion-row">
                        <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Box sx={{ flex: 1, minWidth: 180 }}><Person p={s.employee} /></Box>
                            <MergeIcon color="action" />
                            <Box sx={{ flex: 1, minWidth: 180 }}><Person p={s.other} /></Box>
                        </Box>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1, flexWrap: 'wrap' }}>
                            <Chip size="small" color="warning" variant="outlined" label={s.why} />
                            <Box sx={{ flex: 1 }} />
                            {canDecide && <>
                                <Button size="small" startIcon={<NotSameIcon />} onClick={() => reject(s)}>לא אותו אדם</Button>
                                <Button size="small" variant="contained" startIcon={<MergeIcon />} onClick={() => setTarget({ kind: 'suggestion', id: s.id })}
                                    data-testid="suggestion-open">השוואה ואיחוד</Button>
                            </>}
                        </Box>
                    </Paper>
                ))}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
            <MergeDialog companyId={companyId} target={target} onClose={() => setTarget(null)} onDone={() => { setTarget(null); load(); onChanged(); }} />
        </Dialog>
    );
};

const SRC: Record<string, string> = { m365: 'Microsoft 365', ad: 'Active Directory', excel: 'ייבוא Excel', manual: 'עריכה בפורטל', merge: 'איחוד', priority: 'Priority' };

export const ConflictDialog: React.FC<{ companyId: string; employee: Employee | null; settings: EmpSettings; onClose: () => void; onChanged: () => void }> = ({ companyId, employee, settings, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    if (!employee) return null;
    const byCol = Object.fromEntries(settings.fields.filter(f => f.priority).map(f => [f.priority as string, f]));
    const items = Object.entries(employee.proposed || {}).filter(([, p]) => !p.dismissed && (p.conflict || p.refused));
    const decide = async (col: string, keep: 'portal' | 'priority') => {
        setBusy(true);
        try {
            await api.resolveEmployeeConflict(companyId, employee.id, col, keep);
            enqueueSnackbar(keep === 'portal' ? 'נבחר ערך הפורטל — יישלח ל-Priority בלחיצה על «שליחה ל-Priority»' : 'נשאר הערך של Priority', { variant: 'success' });
            onChanged();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth data-testid="conflict-dialog">
            <DialogTitle>סתירות מול Priority — {employee.full_name}</DialogTitle>
            <DialogContent dividers>
                {!items.length ? <Typography color="text.secondary">אין סתירות פתוחות</Typography> : (
                    <Table size="small">
                        <TableHead><TableRow><TableCell>שדה</TableCell><TableCell>בפורטל</TableCell><TableCell>ב-Priority</TableCell><TableCell>הסבר</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>{items.map(([col, p]) => {
                            const f = byCol[col];
                            const show = (v: unknown) => (f ? formatValue(f, v) : String(v ?? '')) || '(ריק)';
                            return (
                                <TableRow key={col} sx={{ verticalAlign: 'top' }}>
                                    <TableCell sx={{ fontWeight: 600 }}>{f?.label || col}</TableCell>
                                    <TableCell><bdi>{show(p.new)}</bdi><Typography variant="caption" display="block" color="text.secondary">{SRC[p.src] || p.src}</Typography></TableCell>
                                    <TableCell><bdi>{p.conflict ? show(p.conflict.priority) : f ? show(fieldValue(employee, f)) : ''}</bdi></TableCell>
                                    <TableCell sx={{ fontSize: 12, maxWidth: 300 }}>{p.conflict?.why || (p.refused && <>Priority לא מקבלת את הערך: <i>{p.refused}</i>. תקנו את הערך או השאירו את של Priority.</>)}</TableCell>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                        {p.conflict && <Button size="small" disabled={busy} onClick={() => decide(col, 'portal')} data-testid={`conflict-portal-${col}`}>להשאיר את הפורטל</Button>}
                                        <Button size="small" disabled={busy} onClick={() => decide(col, 'priority')} data-testid={`conflict-priority-${col}`}>להשאיר את Priority</Button>
                                    </TableCell>
                                </TableRow>
                            );
                        })}</TableBody>
                    </Table>
                )}
                <Alert severity="info" sx={{ mt: 1.5 }}>«להשאיר את הפורטל» — הערך יישלח ל-Priority בלחיצה הבאה על «שליחה ל-Priority». «להשאיר את Priority» — השינוי בפורטל מבוטל ולא יוצע שוב.</Alert>
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};

const REASON: Record<string, string> = { deleted: 'נמחק', merged: 'אוחד' };

export const HiddenDialog: React.FC<{ companyId: string; open: boolean; canEdit: boolean; onClose: () => void; onChanged: () => void }> = ({ companyId, open, canEdit, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<Employee[] | null>(null);
    const load = useCallback(() => api.getEmployees(companyId, 'hidden').then(setRows).catch(() => setRows([])), [companyId]);
    useEffect(() => { if (open) load(); }, [open, load]);
    const restore = async (e: Employee) => {
        try { await api.restoreEmployee(companyId, e.id); enqueueSnackbar(`«${e.full_name}» שוחזר ל«עובדים»`, { variant: 'success' }); load(); onChanged(); }
        catch (err) { enqueueSnackbar(apiErrorText(err, 'השחזור נכשל'), { variant: 'error' }); }
    };
    const forget = async (e: Employee) => {
        const from = e.source === 'm365' ? 'Microsoft 365' : e.source === 'ad' ? 'Active Directory' : e.priority_linked ? 'Priority' : '';
        if (!window.confirm(`למחוק לצמיתות את «${e.full_name}»?${from ? ` הפורטל ישכח אותו — אם הוא עדיין קיים ב-${from}, הסנכרון יביא אותו שוב.` : ''}`)) return;
        try { await api.deleteEmployeePermanently(companyId, e.id); load(); onChanged(); }
        catch (err) { enqueueSnackbar(apiErrorText(err, 'המחיקה נכשלה'), { variant: 'error' }); }
    };
    if (!open) return null;
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth data-testid="hidden-dialog">
            <DialogTitle>עובדים מוסתרים</DialogTitle>
            <DialogContent dividers>
                <Alert severity="info" sx={{ mb: 1.5 }}>עובד שנמחק מוסתר לתמיד: הסנכרון עם Microsoft 365 / Active Directory / Priority לא יחזיר אותו. כאן אפשר לשחזר אותו.</Alert>
                {!rows ? <Box textAlign="center" py={4}><CircularProgress /></Box> : !rows.length ? <Typography color="text.secondary">אין עובדים מוסתרים</Typography> : (
                    <Table size="small">
                        <TableHead><TableRow><TableCell>עובד</TableCell><TableCell>מקור</TableCell><TableCell>הוסתר</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>{rows.map(e => (
                            <TableRow key={e.id} data-testid="hidden-row">
                                <TableCell><b>{e.full_name}</b><Typography variant="caption" display="block" color="text.secondary" dir="ltr" sx={{ textAlign: 'right' }}>{e.email || ''}</Typography></TableCell>
                                <TableCell>{SRC[e.source || ''] || 'ידני'}{e.priority_linked ? ' · Priority' : ''}</TableCell>
                                <TableCell>{REASON[e.hidden_reason || ''] || e.hidden_reason || ''} · {e.hidden_at ? new Date(e.hidden_at).toLocaleDateString('he-IL') : ''}{e.hidden_by ? ` · ${e.hidden_by}` : ''}</TableCell>
                                <TableCell sx={{ whiteSpace: 'nowrap' }}>{canEdit && <>
                                    <Button size="small" startIcon={<RestoreIcon />} onClick={() => restore(e)} data-testid="hidden-restore">שחזור</Button>
                                    <Button size="small" color="error" startIcon={<ForgetIcon />} onClick={() => forget(e)}>מחיקה לצמיתות</Button>
                                </>}</TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                )}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};

const H_SOURCE: Record<string, string> = { manual: 'בפורטל', excel: 'Excel', m365: 'Microsoft 365', ad: 'Active Directory', priority: 'Priority', merge: 'איחוד', system: 'מערכת' };
const H_ACTION: Record<string, string> = {
    create: 'נוצר', update: 'עודכן', status: 'סטטוס', pull: 'התקבל מ-Priority', push: 'נשלח ל-Priority', create_contact: 'נוצר איש קשר ב-Priority',
    conflict: 'סתירה', error: 'שגיאה', merge: 'איחוד', hide: 'הוסתר', restore: 'שוחזר', link: 'קישור', password: 'סיסמה', decision: 'החלטה', proposal: 'שינוי ממתין', mail: 'מייל', device: 'מחשב',
};
const H_COLOR: Record<string, 'default' | 'success' | 'info' | 'warning' | 'error'> = { error: 'error', conflict: 'warning', push: 'success', create_contact: 'success', pull: 'info', hide: 'warning' };

/** «היסטוריה» of one employee (owner 2026-10-20): what changed, when, by whom, from where — newest first */
export const HistoryDialog: React.FC<{ companyId: string; employee: Employee | null; onClose: () => void }> = ({ companyId, employee, onClose }) => {
    const [rows, setRows] = useState<EmpHistoryRow[] | null>(null);
    useEffect(() => {
        if (!employee) return;
        let alive = true;
        api.employeeHistory(companyId, employee.id).then(r => alive && setRows(r)).catch(() => alive && setRows([]));
        return () => { alive = false; setRows(null); };
    }, [companyId, employee]);
    if (!employee) return null;
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth data-testid="history-dialog">
            <DialogTitle>היסטוריה — {employee.full_name}</DialogTitle>
            <DialogContent dividers>
                {!rows ? <Box textAlign="center" py={4}><CircularProgress /></Box> : !rows.length
                    ? <Typography color="text.secondary">אין עדיין רשומות (ההיסטוריה נשמרת מ-20/10/2026)</Typography> : (
                    <Table size="small">
                        <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>מה</TableCell><TableCell>מאיפה / מי</TableCell><TableCell>פרטים</TableCell></TableRow></TableHead>
                        <TableBody>{rows.map(r => (
                            <TableRow key={r.id} sx={{ verticalAlign: 'top' }} data-testid="history-row">
                                <TableCell sx={{ whiteSpace: 'nowrap', fontSize: 12 }}>{r.at ? new Date(r.at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : ''}</TableCell>
                                <TableCell><Chip size="small" variant="outlined" color={H_COLOR[r.action] || 'default'} label={H_ACTION[r.action] || r.action} /></TableCell>
                                <TableCell sx={{ fontSize: 12 }}>{H_SOURCE[r.source] || r.source}{r.actor ? ` · ${r.actor}` : ''}</TableCell>
                                <TableCell sx={{ fontSize: 12 }}>
                                    {r.note && <div>{r.note}</div>}
                                    {r.changes.map((c, i) => <div key={i}><b>{c.label}:</b> {c.old ? <><s style={{ opacity: 0.6 }}><bdi>{c.old}</bdi></s> ← </> : null}<bdi>{c.new || '(ריק)'}</bdi></div>)}
                                </TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                )}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};
