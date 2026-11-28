/**
 * «קריאות שירות» — tasks inside a ticket (Т15, stage 2c) on the «עבודה פנימית» tab. A required open task blocks «נסגרה».
 * Owner 2026-11-28 («משימות»): the same tasks are on the tasks page; the ones the portal made (e.g. «ממתינה» with its description) show
 * their kind; nothing is deleted — the ✕ is «ביטול» (the archive keeps it), and a closed one shows how it ended.
 * 2nd round (owner 2026-11-28): «משימה» gives the task right away to anyone of the portal (with a description and priority), and an open
 * task's «למי» can be changed in place (the module's setting «משימה למישהו מכרטיס הקריאה», `task_features.card_assign`); a task's
 * title opens its window (checklist, comments, files).
 */
import React, { useState } from 'react';
import { Autocomplete, Box, Button, Checkbox, Chip, FormControlLabel, IconButton, MenuItem, TextField, Typography, Tooltip } from '@mui/material';
import { Block as CancelIcon, PersonAddAlt as AssignIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { ChecklistButton } from './SvcKits';
import { TaskDetailDialog } from './SvcTaskDetail';
import { TextLink } from './SvcDocLink';

type Person = { id: string; name: string; access?: boolean };

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

export const TaskList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    const [people, setPeople] = useState<Person[]>([]);
    const [f, setF] = useState({ title: '', assignee_id: '', due_at: '', required: false, description: '', priority: 'normal' });
    const [assigning, setAssigning] = useState<number | null>(null);
    const [detail, setDetail] = useState<number | null>(null);
    const anyone = t.task_features?.card_assign !== false;
    const loadPeople = async () => {
        if (people.length) return;
        try { setPeople(anyone ? await api.svcTaskPeople() : await api.svcPeople()); } catch { /* empty */ }
    };
    const who = people.find(p => p.id === f.assignee_id) || null;
    const run = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); return true; } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
    };
    return (
        <Box sx={{ mb: 2 }} data-testid="svc-tasks">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>משימות</Typography>
                <ChecklistButton t={t} onCard={onCard} />
                {t.can_work && <Tooltip describeChild title="משימה — מוסיפים לקריאה משימה: מה לעשות, למי ועד מתי; משימת חובה חוסמת את «נסגרה»"><Button size="small" onClick={async () => { setOpen(!open); await loadPeople(); }} data-testid="svc-task-open-form">משימה</Button></Tooltip>}
            </Box>
            {open && (
                <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: '1fr 1fr', mb: 1 }}>
                    <TextField size="small" label="מה לעשות" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} sx={{ gridColumn: '1 / -1' }} inputProps={{ 'data-testid': 'svc-task-title' }} />
                    <Autocomplete size="small" options={people} value={who} getOptionLabel={p => p.name} isOptionEqualToValue={(a, b) => a.id === b.id}
                        onChange={(_, v) => setF({ ...f, assignee_id: v?.id || '' })}
                        renderOption={(props, p) => <li {...props} key={p.id}>{p.name}{p.access === false && <Typography component="span" sx={{ fontSize: 12, color: 'text.secondary' }}>&nbsp;· בלי «קריאות שירות»</Typography>}</li>}
                        renderInput={p => <TextField {...p} label={anyone ? 'למי (כל משתמש בפורטל)' : 'למי'} inputProps={{ ...p.inputProps, 'data-testid': 'svc-task-who' }} />} />
                    <TextField size="small" type="datetime-local" label="עד" value={f.due_at} onChange={e => setF({ ...f, due_at: e.target.value })} InputLabelProps={{ shrink: true }} />
                    {anyone && <TextField size="small" label="תיאור (לא חובה)" multiline maxRows={5} value={f.description} onChange={e => setF({ ...f, description: e.target.value })}
                        sx={{ gridColumn: '1 / -1' }} inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-desc-input' }} />}
                    {anyone && <TextField select size="small" label="עדיפות" value={f.priority} onChange={e => setF({ ...f, priority: e.target.value })}>
                        <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem></TextField>}
                    <FormControlLabel title="אי אפשר לסגור את הקריאה כל עוד המשימה פתוחה (המנהל התורן — רק עם סיבה)" control={<Checkbox checked={f.required} onChange={e => setF({ ...f, required: e.target.checked })} />} label="חובה לפני סגירה" />
                    <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
                        <Tooltip describeChild title="הוספת המשימה לקריאה"><span><Button size="small" variant="contained" disabled={!f.title.trim()} data-testid="svc-task-add" onClick={async () => {
                            if (await run(() => api.svcTaskAdd(t.docno, { title: f.title, assignee_id: f.assignee_id || undefined, due_at: f.due_at ? new Date(f.due_at).toISOString() : undefined,
                                required: f.required, description: f.description.trim() || undefined, priority: f.priority }))) {
                                setF({ title: '', assignee_id: '', due_at: '', required: false, description: '', priority: 'normal' }); setOpen(false);
                            }
                        }}>הוספה</Button></span></Tooltip>
                    </Box>
                </Box>
            )}
            {t.tasks.length === 0 && !open && <Typography variant="body2" color="text.secondary">אין משימות.</Typography>}
            {t.tasks.map(k => (
                <Box key={k.id} sx={{ display: 'flex', alignItems: 'center', gap: 0.5, py: 0.25 }}>
                    <Checkbox size="small" checked={!!k.done_at} disabled={!t.can_work} onChange={e => run(() => api.svcTaskDone(k.id, e.target.checked))} inputProps={{ 'aria-label': k.title }} title={k.done_at ? 'בוצעה — לחיצה מחזירה לפתוחה' : 'סימון המשימה כבוצעה'} />
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography variant="body2" sx={{ textDecoration: k.done_at ? 'line-through' : 'none' }}>
                            <TextLink onClick={() => setDetail(k.id)} testid="svc-task-card-open" sx={{ color: 'text.primary', textAlign: 'start' }}>{k.title}</TextLink>
                            {k.priority === 'high' && !k.done_at && <Chip size="small" color="error" variant="outlined" label="גבוהה" sx={{ height: 18, ml: 0.75, fontSize: 11 }} />}
                            {!!k.checklist_total && <Chip size="small" variant="outlined" label={`${k.checklist_done}/${k.checklist_total}`} sx={{ height: 18, ml: 0.75, fontSize: 11 }} />}
                            {k.kind && !['ticket', 'manual'].includes(k.kind) && <Chip size="small" variant="outlined" label={k.kind_label} sx={{ height: 18, ml: 0.75, fontSize: 11 }} />}</Typography>
                        {k.description && !k.done_at && <Typography variant="caption" component="div" color="text.secondary" sx={{ whiteSpace: 'pre-wrap' }}>{k.description}</Typography>}
                        <Typography variant="caption" color={k.late ? 'error' : 'text.secondary'} title={k.late ? 'למי, עד מתי — הזמן של המשימה עבר' : 'למי, עד מתי ומי ביצע'}>
                            {[k.assignee && `${k.assignee}${k.assignee_how === 'owner' ? ' (מטפל הקריאה)' : k.assignee_how === 'manager' ? ' (המנהל התורן)' : ''}`, k.due_at && `עד ${dt(k.due_at)}`,
                                k.done_at && `${k.outcome_label || 'טופל'}${k.done_by ? ` ע״י ${k.done_by}` : ''}${k.resolution ? ` — ${k.resolution}` : ''}`].filter(Boolean).join(' · ')}
                        </Typography>
                    </Box>
                    {k.required && !k.done_at && <Tooltip describeChild title="משימת חובה — כל עוד היא פתוחה אי אפשר לסגור את הקריאה"><Chip size="small" color="warning" label="חובה" /></Tooltip>}
                    {t.can_work && !k.done_at && anyone && <Tooltip describeChild title="למי — להעביר את המשימה למשתמש אחר בפורטל">
                        <IconButton size="small" aria-label={`למי ${k.title}`} data-testid="svc-task-assign" onClick={async () => { await loadPeople(); setAssigning(assigning === k.id ? null : k.id); }}>
                            <AssignIcon fontSize="small" /></IconButton></Tooltip>}
                    {t.can_work && !k.done_at && <Tooltip describeChild title="ביטול המשימה — לא נמחקת, עוברת לארכיון «משימות»"><IconButton size="small" aria-label={`ביטול ${k.title}`} onClick={() => run(() => api.svcTaskDelete(k.id))}><CancelIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            ))}
            {assigning && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 0.5 }} data-testid="svc-task-assign-box">
                <Autocomplete size="small" sx={{ flex: 1 }} options={people} getOptionLabel={p => p.name} openOnFocus
                    value={people.find(p => p.id === t.tasks.find(x => x.id === assigning)?.assigned_id) || null}
                    onChange={async (_, v) => {
                        try {
                            await api.svcTaskEdit(assigning, { assignee_id: v?.id || null });
                            enqueueSnackbar(v ? `המשימה נמסרה ל${v.name}` : 'הוסר האחראי', { variant: 'success' });
                            setAssigning(null);
                            onCard(await api.svcTicket(t.docno));
                        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההעברה נכשלה'), { variant: 'error' }); }
                    }}
                    renderInput={p => <TextField {...p} autoFocus label={`למי: ${t.tasks.find(x => x.id === assigning)?.title || ''}`} inputProps={{ ...p.inputProps, 'data-testid': 'svc-task-assign-who' }} />} />
                <Button size="small" color="inherit" onClick={() => setAssigning(null)}>ביטול</Button>
            </Box>}
            {detail && <TaskDetailDialog id={detail} closeCodes={t.close_codes || {}} onClose={() => setDetail(null)} onChanged={async () => { try { onCard(await api.svcTicket(t.docno)); } catch { /* empty */ } }} />}
        </Box>
    );
};
