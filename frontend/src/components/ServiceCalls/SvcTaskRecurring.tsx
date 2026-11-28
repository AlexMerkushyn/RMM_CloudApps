/**
 * «משימות קבועות» of «משימות» (owner 2026-11-28; backend services/service_calls/task_recurring.py, routers/service_calls_tasks.py
 * `/recurring`): a task that comes back by itself every day / week / month at the chosen hour — the list (what, how often, whose, the
 * next time, the checklist) with «פעילה» and «עריכה», and the form of a new / edited one. A recurring task is never deleted — «פעילה»
 * off stops it. Every save answers with the whole list.
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, FormControlLabel, MenuItem, Paper, Switch, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, ChecklistRtl as CheckIcon, EditOutlined as EditIcon, PriorityHigh as HighIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTaskCheck, SvcTaskRecurrence, SvcTaskRecurrenceIn, SvcTaskRecurrences } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SvcActionDialog } from './SvcActionDialog';
import { ChecklistEditor } from './SvcTaskParts';
import { SVC, cardSx } from './svcStyle';

type Every = 'day' | 'week' | 'month';
type Person = { id: string; name: string; access: boolean };

const EVERY: Record<Every, string> = { day: 'כל יום', week: 'כל שבוע', month: 'כל חודש' };
const DAYS = ['א׳', 'ב׳', 'ג׳', 'ד׳', 'ה׳', 'ו׳', 'ש׳'];
const TONE = '#2E7D32';
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

/** what the API takes, from a row as it is (the checklist goes as its items' texts) */
const toIn = (r: SvcTaskRecurrence): SvcTaskRecurrenceIn => ({
    title: r.title, description: r.description, assignee_id: r.assignee_id, company_id: r.company_id, priority: r.priority, every: r.every,
    weekdays: r.weekdays, month_day: r.month_day, at_time: r.at_time, due_hours: r.due_hours, checklist: r.checklist.map(c => c.text), active: r.active,
});

export const TaskRecurringView: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcTaskRecurrences | null>(null);
    const [err, setErr] = useState('');
    const [form, setForm] = useState<SvcTaskRecurrence | 'new' | null>(null);
    const [busy, setBusy] = useState<number | null>(null);
    useEffect(() => {
        api.svcTaskRecurring().then(setData).catch(e => setErr(apiErrorText(e, 'לא ניתן לטעון את המשימות הקבועות')));
    }, []);
    const setActive = async (r: SvcTaskRecurrence, active: boolean) => {
        setBusy(r.id);
        try {
            setData(await api.svcTaskRecurringSave({ ...toIn(r), active }, r.id));
            enqueueSnackbar(active ? 'המשימה הקבועה פעילה' : 'המשימה הקבועה מושהית', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(null); }
    };
    if (err) return <Alert severity="error">{err}</Alert>;
    if (!data) return <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><CircularProgress /></Box>;
    const days = data.days?.length === 7 ? data.days : DAYS;
    return (
        <Box data-testid="svc-rec">
            {!data.enabled && <Alert severity="info" sx={{ mb: 1.5 }}>משימות קבועות כבויות בהגדרות המודול (לשונית «משימות»).</Alert>}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5, flexWrap: 'wrap' }}>
                <Typography sx={{ flex: 1, minWidth: 220, fontSize: 13.5, color: 'text.secondary' }}>
                    משימה שחוזרת לבד — כל יום, כל שבוע או כל חודש, בשעה שנקבעה, עם האחראי ורשימת התיוג שלה.
                </Typography>
                {data.can_create && <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => setForm('new')} data-testid="svc-rec-new">
                    משימה קבועה חדשה</Button>}
            </Box>
            <Paper variant="outlined" sx={{ ...cardSx, overflow: 'hidden' }}>
                {data.items.length === 0 && <Typography sx={{ p: 2, fontSize: 13.5, color: 'text.secondary' }}>אין עדיין משימות קבועות.</Typography>}
                {data.items.map((r, i) => (
                    <Box key={r.id} data-testid="svc-rec-row" data-active={r.active ? '1' : '0'} sx={{ display: 'flex', gap: 1.25, alignItems: 'flex-start', py: 1.1, px: 1.5,
                        borderInlineStart: `3px solid ${r.active ? TONE : SVC.border}`, borderTop: i ? `1px solid ${SVC.rowLine}` : 0, opacity: r.active ? 1 : 0.6 }}>
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                                {r.priority === 'high' && <Tooltip title="עדיפות גבוהה"><HighIcon sx={{ fontSize: 17, color: 'error.main' }} /></Tooltip>}
                                <Typography sx={{ fontSize: 14, fontWeight: 600 }} data-testid="svc-rec-title-text">{r.title}</Typography>
                                <Chip size="small" label={r.describe} sx={{ height: 20, fontSize: 11.5, color: r.active ? TONE : 'text.secondary', bgcolor: 'transparent',
                                    border: `1px solid ${r.active ? TONE : SVC.hint}` }} data-testid="svc-rec-describe" />
                                {!!r.checklist.length && <Tooltip title="רשימת תיוג — כמה פריטים"><Chip size="small" icon={<CheckIcon sx={{ fontSize: 14 }} />} label={r.checklist.length}
                                    variant="outlined" sx={{ height: 20, fontSize: 11.5 }} /></Tooltip>}
                            </Box>
                            {r.description && <Typography sx={{ fontSize: 13, color: 'text.secondary', whiteSpace: 'pre-wrap', mt: 0.25, display: '-webkit-box', WebkitLineClamp: 2,
                                WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{r.description}</Typography>}
                            <Typography component="div" sx={{ fontSize: 12.5, color: 'text.secondary', mt: 0.25, display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'baseline' }}>
                                <span>{r.assignee || 'המנהל התורן'}</span>
                                {r.company && <span>· {r.company}</span>}
                                {r.active ? <span data-testid="svc-rec-next">· הבאה: {r.next_at ? dt(r.next_at) : '—'}</span>
                                    : <Box component="span" sx={{ color: 'warning.dark' }} data-testid="svc-rec-next">· מושהית</Box>}
                                {r.due_hours > 0 && <span>· מועד: {r.due_hours} שעות אחרי שנוצרה</span>}
                                {r.created_by && <span>· נוצרה ע״י {r.created_by}</span>}
                            </Typography>
                        </Box>
                        {r.can && <>
                            <FormControlLabel sx={{ m: 0, flexShrink: 0 }} label={<Typography sx={{ fontSize: 13 }}>פעילה</Typography>}
                                control={<Switch size="small" checked={r.active} disabled={busy === r.id} onChange={e => setActive(r, e.target.checked)} data-testid="svc-rec-active"
                                    inputProps={{ 'aria-label': `פעילה — ${r.title}` }} />} />
                            <Button size="small" startIcon={<EditIcon />} onClick={() => setForm(r)} data-testid="svc-rec-edit" sx={{ flexShrink: 0 }}>עריכה</Button>
                        </>}
                    </Box>
                ))}
            </Paper>
            <Typography sx={{ fontSize: 12, color: SVC.hint, mt: 1 }}>המשימות נוצרות לבד בשעה שנקבעה; אף פעם לא נמחקות — «פעילה» כבוי עוצר אותן.</Typography>
            {form && <RecurringForm row={form === 'new' ? undefined : form} days={days} onClose={() => setForm(null)}
                onSaved={x => { setForm(null); setData(x); }} />}
        </Box>
    );
};

/** a new recurring task (`row` empty) or editing one; the company of an edited one stays as it is */
const RecurringForm: React.FC<{ row?: SvcTaskRecurrence; days: string[]; onClose: () => void; onSaved: (r: SvcTaskRecurrences) => void }> = ({ row, days, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [people, setPeople] = useState<Person[]>([]);
    const [f, setF] = useState({
        title: row?.title || '', description: row?.description || '', assignee_id: row?.assignee_id || '', priority: row?.priority || 'normal',
        every: (row?.every || 'week') as Every, weekdays: row?.weekdays || [0], month_day: row?.month_day ?? 1, at_time: row?.at_time || '08:00',
        due_hours: String(row?.due_hours ?? 8),
    });
    const [checks, setChecks] = useState<SvcTaskCheck[]>(row?.checklist || []);
    const [busy, setBusy] = useState(false);
    useEffect(() => { api.svcTaskPeople().then(setPeople).catch(() => setPeople([])); }, []);
    const who = people.find(p => p.id === f.assignee_id) || null;
    const hours = Number(f.due_hours);
    const hoursOk = f.due_hours.trim() !== '' && Number.isInteger(hours) && hours >= 0 && hours <= 1440;
    const timeOk = /^([01]\d|2[0-3]):[0-5]\d$/.test(f.at_time);
    const daysOk = f.every !== 'week' || f.weekdays.length > 0;
    const save = async () => {
        setBusy(true);
        const body: SvcTaskRecurrenceIn = {
            title: f.title.trim(), description: f.description.trim() || null, assignee_id: f.assignee_id || null, company_id: row?.company_id ?? null,
            priority: f.priority, every: f.every, weekdays: f.every === 'month' ? [] : f.weekdays, month_day: f.every === 'month' ? f.month_day : null,
            at_time: f.at_time, due_hours: hours, checklist: checks.map(c => c.text), active: row ? row.active : true,
        };
        try {
            const x = await api.svcTaskRecurringSave(body, row?.id);
            enqueueSnackbar(row ? 'המשימה הקבועה נשמרה' : 'המשימה הקבועה נוצרה', { variant: 'success' });
            onSaved(x);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <SvcActionDialog open title={row ? 'עריכת משימה קבועה' : 'משימה קבועה חדשה'} confirm={row ? 'שמירה' : 'יצירה'} busy={busy}
            disabled={!f.title.trim() || !daysOk || !timeOk || !hoursOk} testid="svc-rec-form" onClose={onClose} onConfirm={save}>
            <TextField size="small" label="מה לעשות" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} autoFocus required
                inputProps={{ maxLength: 300, 'data-testid': 'svc-rec-title' }} />
            <TextField size="small" label="תיאור" multiline minRows={2} maxRows={8} value={f.description} onChange={e => setF({ ...f, description: e.target.value })}
                inputProps={{ maxLength: 4000, 'data-testid': 'svc-rec-desc' }} />
            <Autocomplete size="small" options={people} value={who} getOptionLabel={p => p.name} isOptionEqualToValue={(a, b) => a.id === b.id}
                onChange={(_, v) => setF({ ...f, assignee_id: v?.id || '' })}
                renderOption={(props, p) => <li {...props} key={p.id}>{p.name}{!p.access && <Typography component="span" sx={{ fontSize: 12, color: 'text.secondary', ml: 1 }}> · בלי «קריאות שירות»</Typography>}</li>}
                renderInput={p => <TextField {...p} label="למי (ריק — המנהל התורן)" inputProps={{ ...p.inputProps, 'data-testid': 'svc-rec-who' }} />} />
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                <TextField select size="small" label="עדיפות" value={f.priority} onChange={e => setF({ ...f, priority: e.target.value as 'normal' | 'high' })}
                    inputProps={{ 'data-testid': 'svc-rec-priority' }}>
                    <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem>
                </TextField>
                <TextField select size="small" label="תדירות" value={f.every} inputProps={{ 'data-testid': 'svc-rec-every' }}
                    onChange={e => {
                        const every = e.target.value as Every;
                        setF({ ...f, every, weekdays: every === 'week' && !f.weekdays.length ? [0] : f.weekdays });
                    }}>
                    {(Object.keys(EVERY) as Every[]).map(k => <MenuItem key={k} value={k}>{EVERY[k]}</MenuItem>)}
                </TextField>
            </Box>
            {f.every !== 'month' && <Box>
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>{f.every === 'week' ? 'באילו ימים' : 'באילו ימים (ריק — כל יום)'}</Typography>
                <ToggleButtonGroup size="small" value={f.weekdays} onChange={(_, v: number[]) => setF({ ...f, weekdays: [...v].sort((a, b) => a - b) })}
                    aria-label="ימים בשבוע" data-testid="svc-rec-days">
                    {days.map((d, i) => <ToggleButton key={i} value={i} sx={{ px: 1.25, py: 0.25, minWidth: 36 }} data-testid={`svc-rec-day-${i}`}>{d}</ToggleButton>)}
                </ToggleButtonGroup>
                {!daysOk && <Typography sx={{ fontSize: 12, color: 'error.main', mt: 0.5 }}>יש לבחור לפחות יום אחד</Typography>}
            </Box>}
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: f.every === 'month' ? '1fr 1fr' : '1fr' }}>
                {f.every === 'month' && <TextField select size="small" label="יום בחודש" value={f.month_day} onChange={e => setF({ ...f, month_day: Number(e.target.value) })}
                    inputProps={{ 'data-testid': 'svc-rec-month-day' }}>
                    {Array.from({ length: 28 }, (_, i) => i + 1).map(n => <MenuItem key={n} value={n}>{n}</MenuItem>)}
                    <MenuItem value={0}>היום האחרון</MenuItem>
                </TextField>}
                <TextField size="small" type="time" label="שעה" value={f.at_time} onChange={e => setF({ ...f, at_time: e.target.value.slice(0, 5) })}
                    InputLabelProps={{ shrink: true }} error={!timeOk} inputProps={{ 'data-testid': 'svc-rec-time' }} />
            </Box>
            <TextField size="small" type="number" label="מועד המשימה — שעות אחרי שנוצרה" value={f.due_hours} onChange={e => setF({ ...f, due_hours: e.target.value })}
                error={!hoursOk} helperText="0 = בלי מועד" inputProps={{ min: 0, max: 1440, step: 1, 'data-testid': 'svc-rec-due' }} />
            <Box>
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>רשימת תיוג (לא חובה)</Typography>
                <ChecklistEditor items={checks} onChange={setChecks} />
            </Box>
        </SvcActionDialog>
    );
};
