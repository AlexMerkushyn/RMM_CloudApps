/**
 * «משימות» — the task's window (owner 2026-11-28, 2nd round; backend task_more.detail, GET /service-calls/tasks/{id}). 3rd round (owner
 * 2026-11-28 «проработай дизайн… задачи и подзадачи должны быть визуально понятно»): two parts like a card of the module —
 *  - the main part: whose part it is (a sub-task — «‹ main task» on top, a click opens it), the title, the description, the checklist,
 *    the sub-tasks under a line with a quick «תת-משימה», files, «תגובות והיסטוריה» (comments + who changed what — kept forever);
 *  - the side: the properties, each changed in place — «למי» (two clicks), «עמודה», «עד מתי», «תזכורת» (an exact date and time), «עדיפות»,
 *    the ticket, the company, the kind, who made it — and the actions («טופל» / «עריכה» / «ביטול» / «פתיחה מחדש»).
 * Each part shows only while it is on in the module's settings (`features`). Opened from the tasks page (a title, the bell's `?open=<id>`),
 * the board, the ticket card and «היום שלי»; a sub-task / the main task opens in the same window (`onOpenTask`, or by itself).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, ButtonBase, CircularProgress, Dialog, DialogContent, Divider, FormControlLabel, IconButton, MenuItem, Switch, TextField,
    ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    AttachFile as FileIcon, Block as CancelIcon, Close as CloseIcon, EditOutlined as EditIcon, Launch as LinkIcon, Replay as ReopenIcon, Send as SendIcon,
    TaskAlt as DoneIcon, AlarmAdd as AlarmAddIcon, ChevronLeft as ChevronIcon, SubdirectoryArrowLeft as SubIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcDueMode, SvcTask, SvcTaskCheck, SvcTaskDetail, SvcTaskStatus } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { CancelDialog, ChecklistEditor, ResolveDialog, TaskFormDialog, TaskRow } from './SvcTaskParts';
import { AssigneeButton, DueLabel, DuePicker, MiniProgress, ReminderDialog, ReminderPill, SubTree } from './SvcTaskUi';
import { DocLink, TextLink } from './SvcDocLink';
import { Pill } from './SvcBoardUi';
import { BOARD } from './svcBoards';
import { STATUS_DOT, dt, kindTone, when } from './svcTasks';
import { localInput } from './svcTicketUtil';
import { SVC } from './svcStyle';

const size = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))}KB` : `${(n / 1024 / 1024).toFixed(1)}MB`);

const Part: React.FC<{ title: string; actions?: React.ReactNode; children: React.ReactNode; testid?: string; extra?: React.ReactNode }> = ({ title, actions, children, testid, extra }) => (
    <Box sx={{ mt: 2.5 }} data-testid={testid}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.75 }}>
            <Typography sx={{ fontSize: 14, fontWeight: 700, color: BOARD.ink }}>{title}</Typography>
            {extra}
            <Box sx={{ flex: 1 }} />
            {actions}
        </Box>
        {children}
    </Box>
);

/** a line of the side: the label above, the value (often changed in place) under it */
const Prop: React.FC<{ label: string; children: React.ReactNode; testid?: string }> = ({ label, children, testid }) => (
    <Box sx={{ py: 1, borderBottom: 1, borderColor: SVC.rowLine }} data-testid={testid}>
        <Typography sx={{ fontSize: 11.5, fontWeight: 600, color: SVC.hint, mb: 0.375 }}>{label}</Typography>
        <Box sx={{ fontSize: 13.5, color: BOARD.ink }}>{children}</Box>
    </Box>
);

/** the date changed in place: «עד תאריך» / «מועד קבוע מראש» (saved at once) and the date (saved when the field is left) */
const DueField: React.FC<{ d: SvcTaskDetail; disabled: boolean; onSave: (v: string | null, mode: SvcDueMode) => void }> = ({ d, disabled, onSave }) => {
    const base = d.due_at ? localInput(new Date(d.due_at)) : '';
    const mode: SvcDueMode = d.due_mode || 'by';
    const [draft, setDraft] = useState<string | null>(null);
    const v = draft ?? base;
    return (
        <DuePicker value={v} mode={mode} compact disabled={disabled} testid="svc-task-detail-due"
            onChange={(nv, m) => { if (m !== mode) { if (nv) onSave(new Date(nv).toISOString(), m); } else setDraft(nv); }}
            onBlur={() => { if (draft !== null && draft !== base) onSave(draft ? new Date(draft).toISOString() : null, mode); setDraft(null); }} />
    );
};

export const TaskDetailDialog: React.FC<{ id: number; onClose: () => void; onChanged?: (k: SvcTask) => void; closeCodes: Record<string, string>;
    statuses?: Record<SvcTaskStatus, string>; onOpenTicket?: (docno: string) => void; onOpenTask?: (id: number) => void }> = (
    { id, onClose, onChanged, closeCodes, statuses, onOpenTicket, onOpenTask }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [own, setOwn] = useState<number | null>(null);         // a sub-task / main task opened here when the caller does not route it
    const cur = onOpenTask ? id : own ?? id;
    const [d, setD] = useState<SvcTaskDetail | null>(null);
    const [err, setErr] = useState('');
    const [dlg, setDlg] = useState<'' | 'resolve' | 'cancel' | 'edit' | 'sub' | 'remind'>('');
    const [text, setText] = useState('');
    const [history, setHistory] = useState(true);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => {
        api.svcTask(cur).then(x => { setD(x); setErr(''); }).catch(e => setErr(apiErrorText(e, 'לא ניתן לטעון את המשימה')));
    }, [cur]);
    useEffect(() => { load(); }, [load]);
    const go = (x: number) => { if (onOpenTask) onOpenTask(x); else setOwn(x); };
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
    const can = !!d?.can && open;
    const notes = (d?.notes || []).filter(n => history || n.kind === 'comment');
    const shown = d && d.id === cur ? d : null;
    const subsDone = d ? d.subtasks - d.subtasks_open : 0;
    return (
        <Dialog open onClose={onClose} maxWidth="lg" fullWidth data-testid="svc-task-detail" PaperProps={{ sx: { borderRadius: 3, height: { md: '86vh' } } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2.5, py: 1.25, borderBottom: 1, borderColor: SVC.border }}>
                <Typography sx={{ fontSize: 13, color: SVC.hint, display: 'flex', alignItems: 'center', gap: 0.5, flex: 1, minWidth: 0 }} noWrap component="div">
                    משימות
                    {shown?.parent && <><ChevronIcon sx={{ fontSize: 16 }} />
                        <TextLink onClick={() => go(shown.parent!.id)} testid="svc-task-detail-parent" sx={{ fontSize: 13, maxWidth: 380, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {shown.parent.title}</TextLink></>}
                    <ChevronIcon sx={{ fontSize: 16 }} />
                    <Box component="span" sx={{ color: BOARD.ink }}>{shown?.parent ? 'תת-משימה' : 'משימה'} #{cur}</Box>
                </Typography>
                <IconButton aria-label="סגירה" onClick={onClose} size="small" data-testid="svc-task-detail-close"><CloseIcon /></IconButton>
            </Box>
            <DialogContent sx={{ p: 0, display: 'flex', flexDirection: { xs: 'column', md: 'row' }, overflow: { md: 'hidden' } }}>
                {err && <Alert severity="error" sx={{ m: 2 }}>{err}</Alert>}
                {!shown && !err && <Box sx={{ flex: 1, textAlign: 'center', py: 6 }}><CircularProgress /></Box>}
                {shown && d && <>
                    {/* the main part */}
                    <Box sx={{ flex: 1, minWidth: 0, overflowY: { md: 'auto' }, px: { xs: 2, md: 3 }, py: 2.5 }}>
                        {d.parent && <ButtonBase onClick={() => go(d.parent!.id)} data-testid="svc-task-detail-parent-card"
                            sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mb: 1.25, px: 1.25, py: 0.75, borderRadius: '10px', bgcolor: SVC.elevated, border: 1, borderColor: SVC.border,
                                width: '100%', justifyContent: 'flex-start', '&:hover': { borderColor: '#B3E5FC' } }}>
                            <SubIcon sx={{ fontSize: 16, color: SVC.hint, transform: 'scaleX(-1)' }} />
                            <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>תת-משימה של</Typography>
                            <Typography noWrap sx={{ fontSize: 13, fontWeight: 600, color: BOARD.ink }}>{d.parent.title}</Typography>
                        </ButtonBase>}
                        <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                            <Typography component="h2" sx={{ flex: 1, fontSize: 20, fontWeight: 700, lineHeight: 1.3, color: BOARD.ink, textDecoration: d.outcome === 'cancelled' ? 'line-through' : 'none' }}
                                data-testid="svc-task-detail-title">{d.title}</Typography>
                        </Box>
                        <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center', mt: 1 }}>
                            {d.outcome ? <Pill tone={d.outcome === 'done' ? 'green' : 'grey'}>{d.outcome_label}</Pill>
                                : <Pill tone="blue">{statuses?.[d.status] || 'פתוחה'}</Pill>}
                            {d.priority === 'high' && open && <Pill tone="red">עדיפות גבוהה</Pill>}
                            {d.due_at && d.due_mode === 'at' && open && <DueLabel due={d.due_at} mode="at" late={d.late} />}
                            {d.late && d.due_mode !== 'at' && <Pill tone="red">באיחור</Pill>}
                            {d.escalated_at && open && <Pill tone="red">הוסלמה {dt(d.escalated_at)}</Pill>}
                            {d.required && open && <Pill tone="amber">חובה לפני סגירת הקריאה</Pill>}
                            {d.reminder && open && <ReminderPill r={d.reminder} onClick={can && f?.reminders !== false ? () => setDlg('remind') : undefined} />}
                        </Box>
                        {d.done_at && <Typography sx={{ fontSize: 13, mt: 1, color: BOARD.sub }}>
                            {d.outcome_label} {d.done_by ? `ע״י ${d.done_by}` : ''} · {dt(d.done_at)}{d.resolution ? ` — ${d.resolution}` : ''}</Typography>}
                        {d.description ? <Typography sx={{ fontSize: 14, whiteSpace: 'pre-wrap', mt: 1.5, p: 1.5, bgcolor: SVC.elevated, borderRadius: 2, border: 1, borderColor: SVC.rowLine }}
                            data-testid="svc-task-detail-desc">{d.description}</Typography>
                            : can && <ButtonBase onClick={() => setDlg('edit')} sx={{ mt: 1.5, fontSize: 13, color: SVC.hint, px: 1.5, py: 1, borderRadius: 2, border: '1px dashed #CFD8DC',
                                width: '100%', justifyContent: 'flex-start' }}>הוספת תיאור…</ButtonBase>}

                        {f?.checklists && (d.checklist.length > 0 || can) && <Part title="רשימת תיוג" testid="svc-task-detail-checklist"
                            extra={d.checklist.length > 0 ? <MiniProgress done={d.checklist_done} total={d.checklist.length} /> : undefined}>
                            <ChecklistEditor items={d.checklist} tick disabled={!can || busy}
                                onChange={(items: SvcTaskCheck[]) => { setD({ ...d, checklist: items, checklist_done: items.filter(i => i.done).length }); run(() => api.svcTaskEdit(d.id, { checklist: items })); }} />
                        </Part>}

                        {f?.subtasks && !d.parent_id && (d.subtasks_list.length > 0 || open) && <Part title="תת-משימות" testid="svc-task-detail-subs"
                            extra={d.subtasks ? <MiniProgress done={subsDone} total={d.subtasks} /> : undefined}
                            actions={can ? <Button size="small" startIcon={<SubIcon sx={{ transform: 'scaleX(-1)' }} />} onClick={() => setDlg('sub')} data-testid="svc-task-sub-new">תת-משימה עם פרטים</Button> : undefined}>
                            {d.subtasks_list.length === 0 && !can && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>אין תת-משימות.</Typography>}
                            <Box sx={{ border: 1, borderColor: SVC.rowLine, borderRadius: 2, py: 0.5, bgcolor: '#fff' }}>
                                <Typography sx={{ fontSize: 12.5, color: SVC.hint, px: 1.5, py: 0.5, display: 'flex', alignItems: 'center', gap: 0.5 }}>
                                    <Box component="span" sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: open ? STATUS_DOT[d.status] : '#B0BEC5' }} />{d.title}</Typography>
                                <SubTree indent={14}>
                                    {d.subtasks_list.map(s => <TaskRow key={s.id} k={s} sub dense closeCodes={closeCodes} onChanged={() => load()} onOpen={go} features={f} showParent={false} />)}
                                    {can && <SubQuickAdd parentId={d.id} onAdded={() => load()} />}
                                </SubTree>
                            </Box>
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

                        <Divider sx={{ mt: 2.5 }} />
                        <Part title={f?.comments ? 'תגובות והיסטוריה' : 'היסטוריה'} testid="svc-task-detail-notes"
                            actions={f?.comments ? <FormControlLabel sx={{ m: 0 }} control={<Switch size="small" checked={history} onChange={e => setHistory(e.target.checked)} />}
                                label={<Typography sx={{ fontSize: 12.5 }}>גם מי שינה מה</Typography>} /> : undefined}>
                            {f?.comments && <Box sx={{ display: 'flex', gap: 1, mb: 1.5, alignItems: 'flex-end' }}>
                                <TextField size="small" fullWidth multiline maxRows={6} placeholder="תגובה…" value={text} onChange={e => setText(e.target.value)}
                                    inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-comment-text' }} />
                                <Button variant="contained" size="small" endIcon={<SendIcon sx={{ transform: 'scaleX(-1)' }} />} disabled={!text.trim() || busy} data-testid="svc-task-comment-send"
                                    onClick={async () => { if (await run(() => api.svcTaskComment(d.id, text.trim()))) setText(''); }}>שליחה</Button>
                            </Box>}
                            {notes.length === 0 && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{f?.comments ? 'אין תגובות עדיין.' : 'אין שינויים.'}</Typography>}
                            <Box sx={{ position: 'relative', paddingInlineStart: '16px', '&::before': notes.length ? { content: '""', position: 'absolute', insetInlineStart: 4, top: 6, bottom: 6, borderInlineStart: `2px solid ${SVC.rowLine}` } : undefined }}>
                                {[...notes].reverse().map(n => n.kind === 'comment' ? (
                                    <Box key={n.id} sx={{ position: 'relative', my: 1, p: 1.25, borderRadius: 2, bgcolor: n.mine ? SVC.sky : SVC.elevated, border: 1, borderColor: SVC.rowLine,
                                        '&::before': { content: '""', position: 'absolute', insetInlineStart: -16, top: 14, width: 8, height: 8, borderRadius: '50%', bgcolor: '#4FC3F7' } }} data-testid="svc-task-comment">
                                        <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{n.by} · {when(n.at)}</Typography>
                                        <Typography sx={{ fontSize: 14, whiteSpace: 'pre-wrap' }}>{n.text}</Typography>
                                    </Box>
                                ) : (
                                    <Typography key={n.id} sx={{ position: 'relative', fontSize: 12.5, color: 'text.secondary', my: 0.75,
                                        '&::before': { content: '""', position: 'absolute', insetInlineStart: -15, top: 6, width: 6, height: 6, borderRadius: '50%', bgcolor: '#CFD8DC' } }} data-testid="svc-task-change">
                                        <b>{n.by || 'המערכת'}</b> — {n.text} · {when(n.at)}
                                    </Typography>
                                ))}
                            </Box>
                        </Part>
                    </Box>

                    {/* the side: properties changed in place, the actions */}
                    <Box sx={{ width: { md: 300 }, flexShrink: 0, bgcolor: SVC.elevated, borderInlineStart: { md: 1 }, borderTop: { xs: 1, md: 0 }, borderColor: SVC.border,
                        overflowY: { md: 'auto' }, px: 2, py: 2 }} data-testid="svc-task-detail-side">
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                            {can && <Button variant="contained" color="success" startIcon={<DoneIcon />} onClick={() => setDlg('resolve')} data-testid="svc-task-detail-resolve" sx={{ flex: 1 }}>טופל</Button>}
                            {can && <Tooltip title="עריכה"><IconButton onClick={() => setDlg('edit')} sx={{ border: 1, borderColor: SVC.border, bgcolor: '#fff' }} aria-label="עריכה" data-testid="svc-task-detail-edit"><EditIcon fontSize="small" /></IconButton></Tooltip>}
                            {can && <Tooltip title="ביטול המשימה (נשמרת בארכיון)"><IconButton onClick={() => setDlg('cancel')} sx={{ border: 1, borderColor: SVC.border, bgcolor: '#fff' }} aria-label="ביטול המשימה"><CancelIcon fontSize="small" /></IconButton></Tooltip>}
                            {!open && d.can && <Button variant="outlined" startIcon={<ReopenIcon />} onClick={() => run(() => api.svcTaskReopen(d.id), 'המשימה נפתחה מחדש')} sx={{ flex: 1 }} data-testid="svc-task-detail-reopen">פתיחה מחדש</Button>}
                        </Box>
                        <Prop label="למי" testid="svc-task-detail-who">
                            <AssigneeButton k={d} can={d.can} onChanged={changed} testid="svc-task-detail-assignee" />
                        </Prop>
                        {open && f?.kanban && statuses && <Prop label="עמודה">
                            <TextField select size="small" fullWidth value={d.status} disabled={!can || busy} onChange={e => run(() => api.svcTaskEdit(d.id, { status: e.target.value }))}
                                inputProps={{ 'data-testid': 'svc-task-detail-status' }} sx={{ '& .MuiInputBase-root': { height: 34, fontSize: 13, bgcolor: '#fff' } }}>
                                {(Object.entries(statuses) as [SvcTaskStatus, string][]).map(([k, l]) => <MenuItem key={k} value={k}>
                                    <Box component="span" sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: STATUS_DOT[k], display: 'inline-block', marginInlineEnd: '8px' }} />{l}</MenuItem>)}
                            </TextField>
                        </Prop>}
                        <Prop label={d.due_mode === 'at' ? 'מועד קבוע מראש' : 'עד מתי'}>
                            {open ? <DueField key={`${d.due_at || ''}${d.due_mode}`} d={d} disabled={!can || busy}
                                onSave={(v, m) => run(() => api.svcTaskEdit(d.id, { due_at: v, due_mode: m }), v ? 'המועד נשמר' : 'המועד הוסר')} />
                                : <span>{d.due_at ? dt(d.due_at) : '—'}</span>}
                        </Prop>
                        {f?.reminders !== false && open && <Prop label="תזכורת (חלון קופץ)" testid="svc-task-detail-reminder">
                            {d.reminder ? <ReminderPill r={d.reminder} onClick={can ? () => setDlg('remind') : undefined} />
                                : can ? <Button size="small" startIcon={<AlarmAddIcon />} onClick={() => setDlg('remind')} data-testid="svc-task-detail-remind" sx={{ px: 0.5 }}>בתאריך ובשעה…</Button>
                                    : <span>—</span>}
                        </Prop>}
                        <Prop label="עדיפות">
                            <ToggleButtonGroup size="small" exclusive value={d.priority} disabled={!can || busy} onChange={(_, v) => { if (v) run(() => api.svcTaskEdit(d.id, { priority: v })); }}
                                sx={{ bgcolor: '#fff', '& .MuiToggleButton-root': { py: 0.25, px: 1.5, fontSize: 12.5 } }} data-testid="svc-task-detail-priority">
                                <ToggleButton value="normal">רגילה</ToggleButton><ToggleButton value="high" sx={{ '&.Mui-selected': { color: SVC.bad } }}>גבוהה</ToggleButton>
                            </ToggleButtonGroup>
                        </Prop>
                        {d.ticket && <Prop label="קריאה">
                            {onOpenTicket ? <DocLink docno={d.ticket.docno} onOpen={x => { onClose(); onOpenTicket(x); }} testid="svc-task-detail-ticket" /> : <bdi dir="ltr">{d.ticket.docno}</bdi>}
                            <Typography component="span" sx={{ fontSize: 12.5, color: BOARD.sub }}> · {d.ticket.state_label}</Typography>
                            {d.ticket.details && <Typography sx={{ fontSize: 12.5, color: BOARD.sub }}>{d.ticket.details.slice(0, 120)}</Typography>}
                        </Prop>}
                        {(d.company || d.ticket?.company) && <Prop label="חברה">{d.company || d.ticket?.company}</Prop>}
                        <Prop label="סוג"><Pill tone={kindTone(d.kind)}>{d.kind_label}</Pill></Prop>
                        <Prop label="נוצרה">{d.created_by || '—'} · {dt(d.created_at)}</Prop>
                        {d.link && <Box sx={{ pt: 1.5 }}><Button size="small" component={RouterLink} to={d.link.to} endIcon={<LinkIcon />} data-testid="svc-task-detail-link">{d.link.label}</Button></Box>}
                    </Box>
                </>}
            </DialogContent>
            {d && dlg === 'resolve' && <ResolveDialog k={d} closeCodes={closeCodes} onClose={() => setDlg('')} onDone={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'cancel' && <CancelDialog k={d} onClose={() => setDlg('')} onDone={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'edit' && <TaskFormDialog task={d} onClose={() => setDlg('')} onSaved={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'remind' && <ReminderDialog k={d} waitLabel={statuses?.waiting} onClose={() => setDlg('')} onSaved={x => { setDlg(''); changed(x); }} />}
            {d && dlg === 'sub' && <TaskFormDialog parentId={d.id} parentTitle={d.title} checklists={!!f?.checklists} templates={false}
                onClose={() => setDlg('')} onSaved={() => { setDlg(''); load(); }} />}
        </Dialog>
    );
};

/** a sub-task typed right under the list — a title and Enter */
const SubQuickAdd: React.FC<{ parentId: number; onAdded: () => void }> = ({ parentId, onAdded }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [text, setText] = useState('');
    const [busy, setBusy] = useState(false);
    const add = async () => {
        if (!text.trim()) return;
        setBusy(true);
        try { await api.svcTaskCreate({ title: text.trim(), parent_id: parentId }); setText(''); onAdded(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'התת-משימה לא נוצרה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, paddingInlineEnd: '12px' }}>
            <TextField size="small" fullWidth placeholder="+ תת-משימה — כותבים ו-Enter" value={text} disabled={busy} onChange={e => setText(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); add(); } }} inputProps={{ maxLength: 300, 'data-testid': 'svc-task-sub-inline' }}
                sx={{ '& .MuiInputBase-root': { height: 32, fontSize: 13.5 }, '& fieldset': { borderStyle: 'dashed' } }} />
            {text.trim() && <Button size="small" variant="contained" disabled={busy} onClick={add} data-testid="svc-task-sub-inline-add">הוספה</Button>}
        </Box>
    );
};
