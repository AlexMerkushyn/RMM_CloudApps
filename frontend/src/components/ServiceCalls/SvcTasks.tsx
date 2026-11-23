/**
 * «קריאות שירות» — tasks inside a ticket (Т15, stage 2c) on the «עבודה פנימית» tab. A required open task blocks «נסגרה».
 */
import React, { useState } from 'react';
import { Box, Button, Checkbox, Chip, FormControlLabel, IconButton, MenuItem, TextField, Typography, Tooltip } from '@mui/material';
import { DeleteOutline as DeleteIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { ChecklistButton } from './SvcKits';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

export const TaskList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [f, setF] = useState({ title: '', assignee_id: '', due_at: '', required: false });
    const run = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); return true; } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
    };
    return (
        <Box sx={{ mb: 2 }} data-testid="svc-tasks">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }}>משימות</Typography>
                <ChecklistButton t={t} onCard={onCard} />
                {t.can_work && <Tooltip describeChild title="משימה — מוסיפים לקריאה משימה: מה לעשות, למי ועד מתי; משימת חובה חוסמת את «נסגרה»"><Button size="small" onClick={async () => { setOpen(!open); if (!people.length) { try { setPeople(await api.svcPeople()); } catch { /* empty */ } } }}>משימה</Button></Tooltip>}
            </Box>
            {open && (
                <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: '1fr 1fr', mb: 1 }}>
                    <TextField size="small" label="מה לעשות" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} sx={{ gridColumn: '1 / -1' }} inputProps={{ 'data-testid': 'svc-task-title' }} />
                    <TextField select size="small" label="למי" value={f.assignee_id} onChange={e => setF({ ...f, assignee_id: e.target.value })}>
                        <MenuItem value="">—</MenuItem>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField size="small" type="datetime-local" label="עד" value={f.due_at} onChange={e => setF({ ...f, due_at: e.target.value })} InputLabelProps={{ shrink: true }} />
                    <FormControlLabel title="אי אפשר לסגור את הקריאה כל עוד המשימה פתוחה (המנהל התורן — רק עם סיבה)" control={<Checkbox checked={f.required} onChange={e => setF({ ...f, required: e.target.checked })} />} label="חובה לפני סגירה" />
                    <Box sx={{ display: 'flex', justifyContent: 'flex-end' }}>
                        <Tooltip describeChild title="הוספת המשימה לקריאה"><span><Button size="small" variant="contained" disabled={!f.title.trim()} data-testid="svc-task-add" onClick={async () => {
                            if (await run(() => api.svcTaskAdd(t.docno, { title: f.title, assignee_id: f.assignee_id || undefined, due_at: f.due_at ? new Date(f.due_at).toISOString() : undefined, required: f.required }))) {
                                setF({ title: '', assignee_id: '', due_at: '', required: false }); setOpen(false);
                            }
                        }}>הוספה</Button></span></Tooltip>
                    </Box>
                </Box>
            )}
            {t.tasks.length === 0 && !open && <Typography variant="body2" color="text.secondary">אין משימות.</Typography>}
            {t.tasks.map(k => (
                <Box key={k.id} sx={{ display: 'flex', alignItems: 'center', gap: 0.5, py: 0.25 }}>
                    <Checkbox size="small" checked={!!k.done_at} disabled={!t.can_work} onChange={e => run(() => api.svcTaskDone(k.id, e.target.checked))} inputProps={{ 'aria-label': k.title }} title={k.done_at ? 'בוצעה — לחיצה מחזירה לפתוחה' : 'סימון המשימה כבוצעה'} />
                    <Box sx={{ flex: 1 }}>
                        <Typography variant="body2" sx={{ textDecoration: k.done_at ? 'line-through' : 'none' }}>{k.title}</Typography>
                        <Typography variant="caption" color={k.late ? 'error' : 'text.secondary'} title={k.late ? 'למי, עד מתי — הזמן של המשימה עבר' : 'למי, עד מתי ומי ביצע'}>
                            {[k.assignee, k.due_at && `עד ${dt(k.due_at)}`, k.done_at && `בוצע ע״י ${k.done_by}`].filter(Boolean).join(' · ')}
                        </Typography>
                    </Box>
                    {k.required && !k.done_at && <Tooltip describeChild title="משימת חובה — כל עוד היא פתוחה אי אפשר לסגור את הקריאה"><Chip size="small" color="warning" label="חובה" /></Tooltip>}
                    {t.can_work && <Tooltip describeChild title="מחיקת המשימה"><IconButton size="small" aria-label={`מחיקת ${k.title}`} onClick={() => run(() => api.svcTaskDelete(k.id))}><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            ))}
        </Box>
    );
};
