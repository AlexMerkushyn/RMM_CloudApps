/**
 * «תבניות משימה» (owner 2026-11-28, 2nd round; backend task_more templates, /service-calls/tasks/templates): a ready task — title,
 * description, priority, due (hours from creation), assignee, checklist — chosen in «משימה חדשה». Edited in the module's settings
 * (tab «משימות») with `service_calls.settings` write; never deleted — «פעילה» off hides it from the form.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Autocomplete, Box, Button, Chip, FormControlLabel, MenuItem, Paper, Switch, TextField, Typography } from '@mui/material';
import { Add as AddIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTaskCheck, SvcTaskTemplate } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SvcActionDialog } from './SvcActionDialog';
import { ChecklistEditor } from './SvcTaskParts';
import { SVC } from './svcStyle';

type Person = { id: string; name: string; access: boolean };
type Form = { name: string; title: string; description: string; priority: 'normal' | 'high'; due_hours: string; assignee_id: string; active: boolean; checklist: SvcTaskCheck[] };

const TemplateForm: React.FC<{ x: SvcTaskTemplate | null; people: Person[]; onClose: () => void; onSaved: () => void }> = ({ x, people, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState<Form>({ name: x?.name || '', title: x?.title || '', description: x?.description || '', priority: x?.priority || 'normal',
        due_hours: String(x?.due_hours ?? 0), assignee_id: x?.assignee_id || '', active: x?.active ?? true, checklist: x?.checklist || [] });
    const [busy, setBusy] = useState(false);
    const hours = Number(f.due_hours);
    const badHours = !Number.isInteger(hours) || hours < 0 || hours > 2160;
    const save = async () => {
        setBusy(true);
        try {
            await api.svcTaskTemplateSave({ name: f.name.trim(), title: f.title.trim(), description: f.description.trim() || null, priority: f.priority, due_hours: hours,
                assignee_id: f.assignee_id || null, active: f.active, checklist: f.checklist.map(c => c.text) }, x?.id);
            enqueueSnackbar('התבנית נשמרה', { variant: 'success' });
            onSaved();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <SvcActionDialog open title={x ? 'עריכת תבנית' : 'תבנית חדשה'} confirm="שמירה" busy={busy} disabled={!f.name.trim() || !f.title.trim() || badHours}
            testid="svc-task-tpl-form" onClose={onClose} onConfirm={save}>
            <TextField size="small" label="שם התבנית" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} autoFocus inputProps={{ maxLength: 120, 'data-testid': 'svc-task-tpl-name' }} />
            <TextField size="small" label="מה לעשות" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} inputProps={{ maxLength: 300, 'data-testid': 'svc-task-tpl-title' }} />
            <TextField size="small" label="תיאור" multiline minRows={2} maxRows={6} value={f.description} onChange={e => setF({ ...f, description: e.target.value })} inputProps={{ maxLength: 4000 }} />
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                <TextField select size="small" label="עדיפות" value={f.priority} onChange={e => setF({ ...f, priority: e.target.value as 'normal' | 'high' })}>
                    <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem>
                </TextField>
                <TextField size="small" type="number" label="מועד — שעות מהיצירה" value={f.due_hours} onChange={e => setF({ ...f, due_hours: e.target.value })} error={badHours}
                    helperText={badHours ? 'בין 0 ל-2160' : '0 — בלי מועד'} inputProps={{ min: 0, max: 2160 }} />
            </Box>
            <Autocomplete size="small" options={people} value={people.find(p => p.id === f.assignee_id) || null} getOptionLabel={p => p.name}
                isOptionEqualToValue={(a, b) => a.id === b.id} onChange={(_, v) => setF({ ...f, assignee_id: v?.id || '' })}
                renderInput={p => <TextField {...p} label="למי (לא חובה)" />} />
            <FormControlLabel control={<Switch checked={f.active} onChange={e => setF({ ...f, active: e.target.checked })} />} label="פעילה — מוצעת ב«משימה חדשה»" />
            <Box>
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>רשימת תיוג</Typography>
                <ChecklistEditor items={f.checklist} onChange={c => setF({ ...f, checklist: c })} />
            </Box>
        </SvcActionDialog>
    );
};

export const TaskTemplatesPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const [items, setItems] = useState<SvcTaskTemplate[] | null>(null);
    const [on, setOn] = useState(true);
    const [err, setErr] = useState('');
    const [people, setPeople] = useState<Person[]>([]);
    const [edit, setEdit] = useState<SvcTaskTemplate | null | 'new'>(null);
    const load = useCallback(() => {
        api.svcTaskTemplates().then(r => { setItems(r.items); setOn(r.enabled); setErr(''); }).catch(e => setErr(apiErrorText(e, 'לא ניתן לטעון את התבניות')));
    }, []);
    useEffect(() => { load(); api.svcTaskPeople().then(setPeople).catch(() => setPeople([])); }, [load]);
    const name = (id: string | null) => people.find(p => p.id === id)?.name;
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }} data-testid="svc-task-templates">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>תבניות משימה</Typography>
                {canWrite && <Button size="small" variant="outlined" startIcon={<AddIcon />} onClick={() => setEdit('new')} data-testid="svc-task-tpl-new">תבנית חדשה</Button>}
            </Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                משימה מוכנה — כותרת, תיאור, רשימת תיוג, מועד ולמי. בוחרים אותה ב«משימה חדשה» וממלאים את השאר. תבנית לא נמחקת — «פעילה» כבוי מסתיר אותה.
            </Typography>
            {!on && <Alert severity="info" sx={{ mb: 1 }}>«תבניות משימה» כבויות ב«חלקי המודול» — הן לא מוצעות בטופס עד שמדליקים.</Alert>}
            {err && <Alert severity="error">{err}</Alert>}
            {items && items.length === 0 && <Typography variant="body2" color="text.secondary">אין תבניות עדיין.</Typography>}
            {items?.map(x => (
                <Box key={x.id} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 1, borderTop: 1, borderColor: SVC.rowLine, opacity: x.active ? 1 : 0.6 }} data-testid="svc-task-tpl-row">
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography sx={{ fontWeight: 600, fontSize: 14 }}>{x.name} {!x.active && <Chip size="small" label="לא פעילה" sx={{ height: 18 }} />}</Typography>
                        <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                            {[x.title, x.due_hours ? `מועד: ${x.due_hours} שעות` : null, x.priority === 'high' ? 'עדיפות גבוהה' : null, name(x.assignee_id) && `למי: ${name(x.assignee_id)}`,
                                x.checklist.length ? `${x.checklist.length} פריטים ברשימה` : null].filter(Boolean).join(' · ')}
                        </Typography>
                    </Box>
                    {canWrite && <Button size="small" onClick={() => setEdit(x)} data-testid="svc-task-tpl-edit">עריכה</Button>}
                </Box>
            ))}
            {edit && <TemplateForm x={edit === 'new' ? null : edit} people={people} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}
        </Paper>
    );
};
