/**
 * «משימות» — the task's window (owner 2026-11-28, 2nd round; backend task_more.detail, GET /service-calls/tasks/{id}): the task with its
 * actions («טופל» / «עריכה» / «ביטול» / «פתיחה מחדש»), the board's column, the checklist, sub-tasks, files and «תגובות והיסטוריה»
 * (comments + who changed what — both kept forever). Each part shows only while it is on in the module's settings (`features`).
 * Opened from the tasks page (a task's title, the bell's `?open=<id>`), the board and «היום שלי».
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogContent, DialogTitle, Divider, FormControlLabel, IconButton, MenuItem, Switch, TextField, Typography,
} from '@mui/material';
import {
    AttachFile as FileIcon, Block as CancelIcon, Close as CloseIcon, EditOutlined as EditIcon, Launch as LinkIcon, Replay as ReopenIcon, Send as SendIcon,
    TaskAlt as DoneIcon, Add as AddIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTask, SvcTaskCheck, SvcTaskDetail, SvcTaskStatus } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { CancelDialog, ChecklistEditor, ResolveDialog, TaskFormDialog, TaskRow } from './SvcTaskParts';
import { DocLink, TextLink } from './SvcDocLink';
import { SVC } from './svcStyle';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
const HOW: Record<string, string> = { owner: 'מטפל הקריאה', manager: 'המנהל התורן' };
const size = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))}KB` : `${(n / 1024 / 1024).toFixed(1)}MB`);

const Part: React.FC<{ title: string; actions?: React.ReactNode; children: React.ReactNode; testid?: string }> = ({ title, actions, children, testid }) => (
    <Box sx={{ mt: 2 }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.75 }}>
            <Typography sx={{ fontSize: 14, fontWeight: 700, flex: 1 }}>{title}</Typography>
            {actions}
        </Box>
        {children}
    </Box>
);

export const TaskDetailDialog: React.FC<{ id: number; onClose: () => void; onChanged?: (k: SvcTask) => void; closeCodes: Record<string, string>;
    statuses?: Record<SvcTaskStatus, string>; onOpenTicket?: (docno: string) => void }> = ({ id, onClose, onChanged, closeCodes, statuses, onOpenTicket }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<SvcTaskDetail | null>(null);
    const [err, setErr] = useState('');
    const [dlg, setDlg] = useState<'' | 'resolve' | 'cancel' | 'edit' | 'sub'>('');
    const [text, setText] = useState('');
    const [history, setHistory] = useState(true);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => {
        api.svcTask(id).then(x => { setD(x); setErr(''); }).catch(e => setErr(apiErrorText(e, 'לא ניתן לטעון את המשימה')));
    }, [id]);
    useEffect(() => { load(); }, [load]);
    const changed = (k?: SvcTask) => { if (k) onChanged?.(k); load(); };
    const run = async (fn: () => Promise<SvcTaskDetail | SvcTask>, ok?: string) => {
        setBusy(true);
        try {
            const x = await fn();
            if ('notes' in x) setD(x); else changed(x);
            if (ok) enqueueSnackbar(ok, { variant: 'success' });
            return true;
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; } finally { setBusy(false); }
    };
    const f = d?.features;
    const open = !!d && !d.done_at;
    const notes = (d?.notes || []).filter(n => history || n.kind === 'comment');
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth data-testid="svc-task-detail">
            <DialogTitle sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, pb: 1 }}>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                    {d?.parent && <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>תת-משימה של «{d.parent.title}»</Typography>}
                    <Typography component="span" sx={{ fontSize: 18, fontWeight: 700, textDecoration: d?.outcome === 'cancelled' ? 'line-through' : 'none' }}
                        data-testid="svc-task-detail-title">{d?.title || '…'}</Typography>
                </Box>
                <IconButton aria-label="סגירה" onClick={onClose} size="small"><CloseIcon /></IconButton>
            </DialogTitle>
            <DialogContent dividers>
                {err && <Alert severity="error">{err}</Alert>}
                {!d && !err && <Box textAlign="center" py={4}><CircularProgress /></Box>}
                {d && <>
                    <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                        <Chip size="small" label={d.kind_label} variant="outlined" />
                        {d.priority === 'high' && <Chip size="small" color="error" variant="outlined" label="עדיפות גבוהה" />}
                        {d.outcome && <Chip size="small" color={d.outcome === 'done' ? 'success' : 'default'} label={d.outcome_label} />}
                        {d.escalated_at && open && <Chip size="small" color="error" label={`הוסלמה ${dt(d.escalated_at)}`} />}
                        {d.required && open && <Chip size="small" color="warning" label="חובה" />}
                    </Box>
                    <Typography component="div" sx={{ fontSize: 13, color: 'text.secondary', mt: 1, display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'baseline' }}>
                        {d.ticket && <span>קריאה {onOpenTicket ? <DocLink docno={d.ticket.docno} onOpen={x => { onClose(); onOpenTicket(x); }} testid="svc-task-detail-ticket" />
                            : <bdi dir="ltr">{d.ticket.docno}</bdi>} {d.ticket.details?.slice(0, 80)} · {d.ticket.state_label}</span>}
                        {d.company && <span>· {d.company}</span>}
                        <span>· {d.assignee ? `${d.assignee}${d.assignee_how ? ` (${HOW[d.assignee_how]})` : ''}` : 'בלי אחראי'}</span>
                        {d.due_at && <Box component="span" sx={{ color: d.late ? 'error.main' : undefined }}>· עד {dt(d.due_at)}{d.late ? ' — באיחור' : ''}</Box>}
                        <span>· {d.created_by ? `נוצרה ע״י ${d.created_by}` : 'נוצרה'} {dt(d.created_at)}</span>
                        {d.done_at && <span>· {d.outcome_label} {d.done_by ? `ע״י ${d.done_by}` : ''} {dt(d.done_at)}</span>}
                    </Typography>
                    {d.resolution && <Typography sx={{ fontSize: 13, mt: 0.5 }}>{d.done_at ? 'מה נעשה / למה: ' : ''}{d.resolution}</Typography>}
                    {d.description && <Typography sx={{ fontSize: 14, whiteSpace: 'pre-wrap', mt: 1.5, p: 1.25, bgcolor: SVC.sky, borderRadius: 2 }} data-testid="svc-task-detail-desc">{d.description}</Typography>}
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', mt: 1.5 }}>
                        {open && d.can && <Button size="small" variant="contained" color="success" startIcon={<DoneIcon />} onClick={() => setDlg('resolve')} data-testid="svc-task-detail-resolve">טופל</Button>}
                        {open && d.can && <Button size="small" variant="outlined" startIcon={<EditIcon />} onClick={() => setDlg('edit')}>עריכה</Button>}
                        {open && d.can && <Button size="small" color="inherit" startIcon={<CancelIcon />} onClick={() => setDlg('cancel')}>ביטול המשימה</Button>}
                        {!open && d.can && <Button size="small" startIcon={<ReopenIcon />} onClick={() => run(() => api.svcTaskReopen(d.id), 'המשימה נפתחה מחדש')}>פתיחה מחדש</Button>}
                        {open && f?.kanban && statuses && <TextField select size="small" label="עמודה" value={d.status} disabled={!d.can || busy} sx={{ minWidth: 140 }}
                            onChange={e => run(() => api.svcTaskEdit(d.id, { status: e.target.value }))} inputProps={{ 'data-testid': 'svc-task-detail-status' }}>
                            {(Object.entries(statuses) as [SvcTaskStatus, string][]).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                        </TextField>}
                        {d.link && <Button size="small" component={RouterLink} to={d.link.to} endIcon={<LinkIcon />} data-testid="svc-task-detail-link">{d.link.label}</Button>}
                    </Box>

                    {f?.checklists && (d.checklist.length > 0 || (open && d.can)) && <Part title={`רשימת תיוג${d.checklist.length ? ` (${d.checklist_done}/${d.checklist.length})` : ''}`} testid="svc-task-detail-checklist">
                        <ChecklistEditor items={d.checklist} tick disabled={!open || !d.can || busy}
                            onChange={(items: SvcTaskCheck[]) => { setD({ ...d, checklist: items, checklist_done: items.filter(i => i.done).length }); run(() => api.svcTaskEdit(d.id, { checklist: items })); }} />
                    </Part>}

                    {f?.subtasks && !d.parent_id && (d.subtasks_list.length > 0 || open) && <Part title={`תת-משימות${d.subtasks ? ` (${d.subtasks - d.subtasks_open}/${d.subtasks} בוצעו)` : ''}`} testid="svc-task-detail-subs"
                        actions={open ? <Button size="small" startIcon={<AddIcon />} onClick={() => setDlg('sub')} data-testid="svc-task-sub-new">תת-משימה</Button> : undefined}>
                        {d.subtasks_list.length === 0 && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>אין תת-משימות.</Typography>}
                        {d.subtasks_list.map(s => <Box key={s.id} sx={{ borderTop: 1, borderColor: SVC.rowLine }}>
                            <TaskRow k={s} dense closeCodes={closeCodes} onChanged={() => load()} />
                        </Box>)}
                    </Part>}

                    {f?.files && <Part title={`קבצים${d.files.length ? ` (${d.files.length})` : ''}`} testid="svc-task-detail-files"
                        actions={<Button size="small" component="label" startIcon={<FileIcon />} disabled={busy} data-testid="svc-task-file-add">צירוף קובץ
                            <input hidden type="file" data-testid="svc-task-file-input" onChange={e => {
                                const file = e.target.files?.[0];
                                e.target.value = '';
                                if (file) run(() => api.svcTaskFile(d.id, file), 'הקובץ צורף');
                            }} /></Button>}>
                        {d.files.length === 0 && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>אין קבצים.</Typography>}
                        {d.files.map(x => <Box key={x.id} sx={{ display: 'flex', gap: 1, alignItems: 'baseline', fontSize: 13, py: 0.25 }}>
                            <TextLink onClick={() => api.svcFileDownload(x.id, x.name).catch(e => enqueueSnackbar(apiErrorText(e, 'ההורדה נכשלה'), { variant: 'error' }))}
                                testid="svc-task-file"><bdi>{x.name}</bdi></TextLink>
                            <Typography component="span" sx={{ fontSize: 12, color: 'text.secondary' }}>{size(x.size)} · {x.by} · {dt(x.at)}</Typography>
                        </Box>)}
                    </Part>}

                    <Divider sx={{ mt: 2 }} />
                    <Part title={f?.comments ? 'תגובות והיסטוריה' : 'היסטוריה'} testid="svc-task-detail-notes"
                        actions={f?.comments ? <FormControlLabel sx={{ m: 0 }} control={<Switch size="small" checked={history} onChange={e => setHistory(e.target.checked)} />}
                            label={<Typography sx={{ fontSize: 12.5 }}>גם מי שינה מה</Typography>} /> : undefined}>
                        {notes.length === 0 && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{f?.comments ? 'אין תגובות עדיין.' : 'אין שינויים.'}</Typography>}
                        {notes.map(n => n.kind === 'comment' ? (
                            <Box key={n.id} sx={{ my: 0.75, p: 1.25, borderRadius: 2, bgcolor: n.mine ? SVC.sky : '#f8fafc', border: 1, borderColor: SVC.rowLine }} data-testid="svc-task-comment">
                                <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{n.by} · {dt(n.at)}</Typography>
                                <Typography sx={{ fontSize: 14, whiteSpace: 'pre-wrap' }}>{n.text}</Typography>
                            </Box>
                        ) : (
                            <Typography key={n.id} sx={{ fontSize: 12.5, color: 'text.secondary', my: 0.4 }} data-testid="svc-task-change">
                                {dt(n.at)} · {n.by || 'המערכת'} — {n.text}
                            </Typography>
                        ))}
                        {f?.comments && <Box sx={{ display: 'flex', gap: 1, mt: 1, alignItems: 'flex-end' }}>
                            <TextField size="small" fullWidth multiline maxRows={6} placeholder="תגובה…" value={text} onChange={e => setText(e.target.value)}
                                inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-comment-text' }} />
                            <Button variant="contained" size="small" endIcon={<SendIcon />} disabled={!text.trim() || busy} data-testid="svc-task-comment-send"
                                onClick={async () => { if (await run(() => api.svcTaskComment(d.id, text.trim()))) setText(''); }}>שליחה</Button>
                        </Box>}
                    </Part>
                </>}
            </DialogContent>
            {d && dlg === 'resolve' && <ResolveDialog k={d} closeCodes={closeCodes} onClose={() => setDlg('')} onDone={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'cancel' && <CancelDialog k={d} onClose={() => setDlg('')} onDone={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'edit' && <TaskFormDialog task={d} onClose={() => setDlg('')} onSaved={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'sub' && <TaskFormDialog parentId={d.id} parentTitle={d.title} checklists={!!f?.checklists} templates={false}
                onClose={() => setDlg('')} onSaved={() => { setDlg(''); load(); }} />}
        </Dialog>
    );
};
