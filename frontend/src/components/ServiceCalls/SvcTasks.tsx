/**
 * «קריאות שירות» — tasks inside a ticket (Т15, stage 2c) on the «עבודה פנימית» tab. A required open task blocks «נסגרה».
 * Owner 2026-11-28 («משימות»): the same tasks are on the tasks page; the ones the portal made (e.g. «ממתינה» with its description) show
 * their kind; nothing is deleted — the ✕ is «ביטול» (the archive keeps it), and a closed one shows how it ended.
 * 2nd round: a task given right away to anyone of the portal (the module's setting «משימה למישהו מכרטיס הקריאה», `task_features.card_assign`);
 * a task's title opens its window. 3rd round (owner 2026-11-28 «назначить техника на задачу в пару кликов»): one line to add a task —
 * «מה לעשות», whose (an avatar: two clicks) and Enter; «עוד פרטים» for until when / description / priority / «חובה». On each task its owner
 * is an avatar changed in two clicks, «תזכורת» an exact date and time; a sub-task sits under its main task, joined by a line.
 */
import React, { useState } from 'react';
import { Box, Button, Checkbox, FormControlLabel, IconButton, MenuItem, TextField, Typography, Tooltip } from '@mui/material';
import { AlarmAddOutlined as AlarmIcon, Block as CancelIcon, Tune as MoreIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcDueMode, SvcTaskRow, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { ChecklistButton } from './SvcKits';
import { TaskDetailDialog } from './SvcTaskDetail';
import { TextLink } from './SvcDocLink';
import { Pill } from './SvcBoardUi';
import { AssigneeButton, DueLabel, DuePicker, PersonChip, ReminderDialog, ReminderPill, SubTree } from './SvcTaskUi';
import { BOARD } from './svcBoards';
import { type TaskPerson, kindTone, showKind } from './svcTasks';
import { SVC } from './svcStyle';

const EMPTY = { title: '', due_at: '', required: false, description: '', priority: 'normal', due_mode: 'by' as SvcDueMode };

export const TaskList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState(EMPTY);
    const [who, setWho] = useState<TaskPerson | null>(null);
    const [more, setMore] = useState(false);
    const [busy, setBusy] = useState(false);
    const [detail, setDetail] = useState<number | null>(null);
    const [remind, setRemind] = useState<SvcTaskRow | null>(null);
    const anyone = t.task_features?.card_assign !== false;
    const reminders = t.task_features?.reminders !== false;
    const reload = async () => { try { onCard(await api.svcTicket(t.docno)); } catch { /* the next refresh shows it */ } };
    const run = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); return true; } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
    };
    const add = async () => {
        if (!f.title.trim() || busy) return;
        setBusy(true);
        const ok = await run(() => api.svcTaskAdd(t.docno, {
            title: f.title.trim(), assignee_id: who?.id || undefined, due_at: f.due_at ? new Date(f.due_at).toISOString() : undefined, required: f.required,
            description: f.description.trim() || undefined, priority: f.priority, due_mode: f.due_at ? f.due_mode : 'by',
        }));
        setBusy(false);
        if (ok) { setF(EMPTY); setWho(null); setMore(false); enqueueSnackbar(who ? `המשימה נוספה ונמסרה ל${who.name}` : 'המשימה נוספה', { variant: 'success' }); }
    };
    const ids = new Set(t.tasks.map(k => k.id));
    const top = t.tasks.filter(k => !k.parent_id || !ids.has(k.parent_id));
    const kids = (id: number) => t.tasks.filter(k => k.parent_id === id);
    const openCount = t.tasks.filter(k => !k.done_at).length;
    const row = (k: SvcTaskRow, sub = false) => {
        const can = (k.can ?? t.can_work) && !k.done_at;
        return (
            <Box key={k.id} data-testid="svc-card-task" data-id={k.id} sx={{ display: 'flex', alignItems: 'flex-start', gap: 0.75, py: 0.5, px: sub ? 0.75 : 0, borderRadius: sub ? '8px' : 0,
                bgcolor: sub ? '#FAFCFE' : 'transparent' }}>
                <Checkbox size="small" checked={!!k.done_at} disabled={!t.can_work} onChange={e => run(() => api.svcTaskDone(k.id, e.target.checked))} sx={{ p: 0.5 }}
                    inputProps={{ 'aria-label': k.title }} title={k.done_at ? 'בוצעה — לחיצה מחזירה לפתוחה' : 'סימון המשימה כבוצעה'} />
                <Box sx={{ flex: 1, minWidth: 0, pt: 0.375 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                        <TextLink onClick={() => setDetail(k.id)} testid="svc-task-card-open" sx={{ color: BOARD.ink, textAlign: 'start', fontSize: sub ? 13 : 13.5, fontWeight: 600,
                            textDecoration: k.done_at ? 'line-through' : 'none' }}>{k.title}</TextLink>
                        {k.priority === 'high' && !k.done_at && <Pill tone="red">גבוהה</Pill>}
                        {k.required && !k.done_at && <Tooltip describeChild title="משימת חובה — כל עוד היא פתוחה אי אפשר לסגור את הקריאה"><span><Pill tone="amber">חובה</Pill></span></Tooltip>}
                        {showKind(k.kind) && <Pill tone={kindTone(k.kind || '')}>{k.kind_label}</Pill>}
                        {!!k.checklist_total && <Pill tone="grey">{k.checklist_done}/{k.checklist_total}</Pill>}
                        {k.reminder && !k.done_at && <ReminderPill r={k.reminder} onClick={can && reminders ? () => setRemind(k) : undefined} />}
                    </Box>
                    {k.description && !k.done_at && !sub && <Typography variant="caption" component="div" color="text.secondary" sx={{ whiteSpace: 'pre-wrap' }}>{k.description}</Typography>}
                    {k.done_at && <Typography variant="caption" component="div" color="text.secondary">
                        {`${k.outcome_label || 'טופל'}${k.done_by ? ` ע״י ${k.done_by}` : ''}${k.resolution ? ` — ${k.resolution}` : ''}`}</Typography>}
                    {!k.done_at && k.due_at && <Box sx={{ fontSize: 12, color: 'text.secondary', mt: 0.25 }}><DueLabel due={k.due_at} mode={k.due_mode} late={k.late} /></Box>}
                </Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, flexShrink: 0, pt: 0.25 }}>
                    <AssigneeButton k={k} can={can && anyone} compact={sub} onChanged={reload} testid="svc-task-assign" />
                    {can && reminders && !k.reminder && <Tooltip describeChild title="תזכורת בתאריך ובשעה — חלון קופץ בדיוק בזמן הזה">
                        <IconButton size="small" aria-label={`תזכורת ${k.title}`} onClick={() => setRemind(k)} data-testid="svc-card-task-remind"><AlarmIcon fontSize="small" /></IconButton></Tooltip>}
                    {can && <Tooltip describeChild title="ביטול המשימה — לא נמחקת, עוברת לארכיון «משימות»"><IconButton size="small" aria-label={`ביטול ${k.title}`}
                        onClick={() => run(() => api.svcTaskDelete(k.id))}><CancelIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            </Box>
        );
    };
    return (
        <Box sx={{ mb: 2 }} data-testid="svc-tasks">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.75 }}>
                <Typography variant="subtitle2" fontWeight={700}>משימות</Typography>
                {openCount > 0 && <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>{openCount} פתוחות</Typography>}
                <Box sx={{ flex: 1 }} />
                <ChecklistButton t={t} onCard={onCard} />
            </Box>
            {t.can_work && <Box sx={{ border: 1, borderColor: SVC.border, borderRadius: '10px', p: 0.75, mb: 1, bgcolor: '#fff' }} data-testid="svc-task-quick">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                    <TextField size="small" fullWidth placeholder="משימה חדשה — מה לעשות? (Enter)" value={f.title} onChange={e => setF({ ...f, title: e.target.value })}
                        onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); add(); } }}
                        inputProps={{ maxLength: 300, 'data-testid': 'svc-task-title' }} sx={{ '& fieldset': { border: 0 }, '& .MuiInputBase-root': { height: 34, fontSize: 13.5 } }} />
                    {anyone && <PersonChip value={who} onChange={setWho} testid="svc-task-who" />}
                    <Tooltip title="עוד פרטים: עד מתי, תיאור, עדיפות, חובה"><IconButton size="small" onClick={() => setMore(!more)} color={more ? 'primary' : 'default'} aria-label="עוד פרטים"
                        data-testid="svc-task-open-form"><MoreIcon fontSize="small" /></IconButton></Tooltip>
                    <Button size="small" variant="contained" disabled={!f.title.trim() || busy} onClick={add} data-testid="svc-task-add" sx={{ minWidth: 0 }}>הוספה</Button>
                </Box>
                {more && <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: '1fr 1fr', mt: 1, px: 0.5, pb: 0.5 }}>
 <Box sx={{ gridColumn: '1 / -1' }}><DuePicker value={f.due_at} mode={f.due_mode} onChange={(v, m) => setF({ ...f, due_at: v, due_mode: m })} testid="svc-task-quick-due" /></Box>
                    <TextField select size="small" label="עדיפות" value={f.priority} onChange={e => setF({ ...f, priority: e.target.value })}>
                        <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem></TextField>
                    <TextField size="small" label="תיאור (לא חובה)" multiline maxRows={5} value={f.description} onChange={e => setF({ ...f, description: e.target.value })}
                        sx={{ gridColumn: '1 / -1' }} inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-desc-input' }} />
                    <FormControlLabel title="אי אפשר לסגור את הקריאה כל עוד המשימה פתוחה (המנהל התורן — רק עם סיבה)"
                        control={<Checkbox checked={f.required} onChange={e => setF({ ...f, required: e.target.checked })} />} label="חובה לפני סגירה" />
                </Box>}
            </Box>}
            {t.tasks.length === 0 && <Typography variant="body2" color="text.secondary">אין משימות.</Typography>}
            {top.map(k => {
                const subs = kids(k.id);
                return (
                    <Box key={k.id}>
                        {row(k)}
                        {subs.length > 0 && <SubTree indent={14}>{subs.map(c => row(c, true))}</SubTree>}
                    </Box>
                );
            })}
            {detail && <TaskDetailDialog id={detail} closeCodes={t.close_codes || {}} onClose={() => setDetail(null)} onChanged={reload} />}
            {remind && <ReminderDialog k={remind} onClose={() => setRemind(null)} onSaved={() => { setRemind(null); reload(); }} />}
        </Box>
    );
};
