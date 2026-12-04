/**
 * «משימות» — the small parts every task screen shares (owner 2026-11-28, 3rd round: «важно что бы визуально было легко и понятно
 * возможность назначить техника на задачу в пару кликов», «назначить задачу… именно в определённое число и время»):
 *  - `AssigneeButton` — whose the task is, as an avatar + name; one click opens the people (search, «אליי» first, «בלי אחראי»),
 *    the second click gives the task. Nobody — a dashed «שיוך» that asks for it.
 *  - `ReminderDialog` / `ReminderPill` — «תזכורת» at an exact date and time (quick times, a note, «ממתינה» until then).
 *  - `SubTree` — the sub-tasks under their main task, joined by a line, so it is plain which task they belong to.
 *  - `MiniProgress` — «2/5» with a thin bar (checklist, sub-tasks).
 */
import React, { useMemo, useRef, useState } from 'react';
import {
    Box, Button, ButtonBase, Checkbox, Chip, Divider, FormControlLabel, InputAdornment, ListItemButton, Popover, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    AlarmOutlined as AlarmIcon, PersonAddAlt1 as AddPersonIcon, PersonOff as NobodyIcon, Search as SearchIcon, ScheduleOutlined as ScheduleIcon, PushPinOutlined as PinIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import type { SvcDueMode, SvcReminderRef, SvcTask } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SvcActionDialog } from './SvcActionDialog';
import { Avatar } from './SvcBoardUi';
import { BOARD } from './svcBoards';
import { HOW, type TaskPerson, reminderPresets, taskPeople, when } from './svcTasks';
import { localInput } from './svcTicketUtil';
import { SVC } from './svcStyle';

type Assignable = { id: number; title?: string; assignee: string | null; assigned_id?: string | null; assignee_how?: string; done_at?: string | null };

/** the people of the portal under a button: search (Enter — the first), «אליי» first, «בלי אחראי» when someone is chosen */
const PeoplePopover: React.FC<{ anchor: HTMLElement | null; onClose: () => void; onPick: (p: TaskPerson | null) => void; current?: string | null; title: string; busy?: boolean }> = (
    { anchor, onClose, onPick, current, title, busy }) => {
    const { user } = useAuth();
    const [people, setPeople] = useState<TaskPerson[] | null>(null);
    const [q, setQ] = useState('');
    const input = useRef<HTMLInputElement>(null);
    const list = useMemo(() => {
        const all = people || [];
        const s = q.trim().toLowerCase();
        const hit = s ? all.filter(p => p.name.toLowerCase().includes(s)) : all;
        const me = hit.find(p => p.id === user?.id);
        return me ? [me, ...hit.filter(p => p !== me)] : hit;
    }, [people, q, user?.id]);
    return (
        <Popover open={!!anchor} anchorEl={anchor} onClose={onClose} onClick={e => e.stopPropagation()}
            anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }} transformOrigin={{ vertical: 'top', horizontal: 'left' }}
            TransitionProps={{ onEnter: () => { setQ(''); if (!people) taskPeople().then(setPeople).catch(() => setPeople([])); }, onEntered: () => input.current?.focus() }}
            slotProps={{ paper: { sx: { width: 270, borderRadius: '10px', boxShadow: '0 8px 24px rgba(0,168,232,.16)', mt: 0.5 } } }}>
            <Box sx={{ p: 1 }} data-testid="svc-assign-pop">
                <Typography sx={{ fontSize: 12, color: SVC.hint, px: 0.5, pb: 0.5 }} noWrap>{title}</Typography>
                <TextField size="small" fullWidth placeholder="חיפוש שם" value={q} onChange={e => setQ(e.target.value)} inputRef={input}
                    onKeyDown={e => { if (e.key === 'Enter' && list[0] && !busy) { e.preventDefault(); onPick(list[0]); } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon sx={{ fontSize: 18 }} /></InputAdornment> }}
                    inputProps={{ 'data-testid': 'svc-assign-search', 'aria-label': 'חיפוש שם' }} />
            </Box>
            <Box sx={{ maxHeight: 290, overflowY: 'auto', pb: 0.5 }}>
                {!people && <Typography sx={{ fontSize: 13, color: SVC.hint, px: 2, py: 1 }}>טוען…</Typography>}
                {people && !list.length && <Typography sx={{ fontSize: 13, color: SVC.hint, px: 2, py: 1 }}>אין התאמה</Typography>}
                {list.map(p => (
                    <ListItemButton key={p.id} dense disabled={busy} selected={p.id === current} onClick={() => onPick(p)} data-testid="svc-assign-person" data-id={p.id}
                        sx={{ gap: 1, py: 0.5, mx: 0.5, borderRadius: '8px' }}>
                        <Avatar name={p.name} size={24} />
                        <Box sx={{ minWidth: 0, flex: 1 }}>
                            <Typography noWrap sx={{ fontSize: 13.5, fontWeight: p.id === user?.id ? 600 : 400 }}>{p.id === user?.id ? `אליי (${p.name})` : p.name}</Typography>
                            {!p.access && <Typography sx={{ fontSize: 11, color: SVC.hint }}>בלי «קריאות שירות» — יראה רק את המשימות שלו</Typography>}
                        </Box>
                    </ListItemButton>
                ))}
            </Box>
            {current && <>
                <Divider />
                <ListItemButton dense disabled={busy} onClick={() => onPick(null)} data-testid="svc-assign-nobody" sx={{ gap: 1, py: 0.75 }}>
                    <NobodyIcon sx={{ fontSize: 18, color: SVC.hint }} /><Typography sx={{ fontSize: 13 }}>בלי אחראי</Typography>
                </ListItemButton>
            </>}
        </Popover>
    );
};

/** the face of whose it is: an avatar + name, or a dashed «שיוך» */
const Face: React.FC<{ name: string | null; active: boolean; compact?: boolean; how?: string; empty?: string }> = ({ name, active, compact, how, empty = 'שיוך' }) => (
    <>
        {name ? <Avatar name={name} size={compact ? 24 : 22} /> : (
            <Box component="span" sx={{ width: compact ? 24 : 22, height: compact ? 24 : 22, borderRadius: '50%', border: '1.5px dashed', borderColor: active ? '#FFB300' : '#B0BEC5',
                color: active ? '#B26A00' : SVC.hint, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                <AddPersonIcon sx={{ fontSize: compact ? 15 : 14 }} /></Box>
        )}
        {!compact && <Typography noWrap component="span" sx={{ fontSize: 12.5, fontWeight: name ? 500 : 600, color: name ? BOARD.ink : active ? '#B26A00' : SVC.hint }}>
            {name ? (how ? `${name} · ${HOW[how]}` : name) : active ? empty : 'בלי אחראי'}</Typography>}
    </>
);

const faceSx = (name: string | null, active: boolean, compact?: boolean) => ({
    display: 'inline-flex', alignItems: 'center', gap: 0.75, borderRadius: '14px', px: compact ? 0 : 0.75, py: compact ? 0 : 0.25, maxWidth: compact ? 'none' : 260,
    border: compact ? 0 : '1px solid', borderColor: name ? SVC.border : active ? '#FFE082' : SVC.border, bgcolor: compact ? 'transparent' : name ? '#fff' : active ? '#FFFBEF' : 'transparent',
    cursor: active ? 'pointer' : 'default', transition: 'border-color .15s, background-color .15s',
    '&:hover': active ? { borderColor: '#4FC3F7', bgcolor: compact ? 'transparent' : SVC.sky } : undefined,
});

/** whose the task is — one click: the people; the second: given. `compact` — the avatar only (a board card, a dense row) */
export const AssigneeButton: React.FC<{ k: Assignable; can: boolean; onChanged: (k: SvcTask) => void; compact?: boolean; testid?: string }> = (
    { k, can, onChanged, compact, testid = 'svc-task-assignee' }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [busy, setBusy] = useState(false);
    const active = can && !k.done_at;
    const give = async (p: TaskPerson | null) => {
        setBusy(true);
        try {
            const x = await api.svcTaskEdit(k.id, { assignee_id: p?.id || null });
            setAnchor(null);
            enqueueSnackbar(p ? `המשימה נמסרה ${p.id === user?.id ? 'אליך' : `ל${p.name}`}` : 'הוסר האחראי', { variant: 'success' });
            onChanged(x);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההעברה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const label = k.assignee ? `${k.assignee}${k.assignee_how ? ` (${HOW[k.assignee_how]})` : ''}` : 'בלי אחראי';
    return (
        <>
            <Tooltip title={active ? `${label} — לחיצה: למי המשימה` : label} disableInteractive>
                <ButtonBase disabled={!active} onClick={e => { e.stopPropagation(); setAnchor(e.currentTarget); }} data-testid={testid} data-assignee={k.assigned_id || ''}
                    aria-label={active ? `למי: ${label} — לחיצה לשינוי` : `למי: ${label}`} aria-haspopup="dialog" sx={faceSx(k.assignee, active, compact)}>
                    <Face name={k.assignee} active={active} compact={compact} how={k.assignee_how} />
                </ButtonBase>
            </Tooltip>
            <PeoplePopover anchor={anchor} onClose={() => setAnchor(null)} onPick={give} current={k.assigned_id} busy={busy} title={k.title ? `למי: ${k.title}` : 'למי המשימה'} />
        </>
    );
};

/** choosing whose a task will be before it is made (the ticket card's quick add) */
export const PersonChip: React.FC<{ value: TaskPerson | null; onChange: (p: TaskPerson | null) => void; testid?: string; empty?: string }> = ({ value, onChange, testid = 'svc-task-new-who', empty = 'למי' }) => {
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    return (
        <>
            <Tooltip title={value ? `למי: ${value.name} — לחיצה לשינוי` : 'למי המשימה (לא חובה)'} disableInteractive>
                <ButtonBase onClick={e => setAnchor(e.currentTarget)} data-testid={testid} aria-haspopup="dialog" sx={faceSx(value?.name || null, true)}>
                    <Face name={value?.name || null} active empty={empty} />
                </ButtonBase>
            </Tooltip>
            <PeoplePopover anchor={anchor} onClose={() => setAnchor(null)} onPick={p => { onChange(p); setAnchor(null); }} current={value?.id} title="למי המשימה" />
        </>
    );
};

/** «עוד אחראים» (owner 2026-12-04): more people the task is also theirs — chips with ✕ and «+ עוד אחראי» (the same people list).
 *  Without `onChange` it only shows them. The main one (`main`) is never offered here. */
export const CoAssignees: React.FC<{ value: { id: string; name: string | null }[]; main?: string | null; onChange?: (v: { id: string; name: string | null }[]) => void;
    busy?: boolean; testid?: string }> = ({ value, main, onChange, busy, testid = 'svc-task-co' }) => {
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    if (!onChange && !value.length) return null;
    return (
        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }} data-testid={testid}>
            {value.map(p => <Chip key={p.id} size="small" avatar={<Box component="span" sx={{ display: 'inline-flex' }}><Avatar name={p.name || '?'} size={20} /></Box>}
                label={p.name || '…'} onDelete={onChange && !busy ? () => onChange(value.filter(x => x.id !== p.id)) : undefined} data-testid="svc-task-co-person" />)}
            {onChange && <Button size="small" disabled={busy} onClick={e => setAnchor(e.currentTarget)} data-testid={`${testid}-add`} sx={{ borderRadius: '14px', height: 28 }}>+ עוד אחראי</Button>}
            {onChange && <PeoplePopover anchor={anchor} onClose={() => setAnchor(null)} title="עוד אחראי למשימה"
                onPick={p => { setAnchor(null); if (p && p.id !== main && !value.some(x => x.id === p.id)) onChange([...value, { id: p.id, name: p.name }]); }} />}
        </Box>
    );
};

/** «⏰ מחר 09:00» — the reminder still to come; a click (when allowed) changes it */
export const ReminderPill: React.FC<{ r: SvcReminderRef; onClick?: () => void }> = ({ r, onClick }) => (
    <Tooltip title={`תזכורת: חלון קופץ ב-${new Date(r.at).toLocaleString('he-IL', { dateStyle: 'full', timeStyle: 'short' })}${r.note ? ` — ${r.note}` : ''}`}>
        <Box component={onClick ? ButtonBase : 'span'} onClick={onClick ? (e: React.MouseEvent) => { e.stopPropagation(); onClick(); } : undefined} data-testid="svc-task-reminder"
            sx={{ height: 20, px: 0.75, gap: 0.375, borderRadius: '10px', bgcolor: '#EDE7F6', color: '#5E35B1', fontSize: 12, fontWeight: 500, display: 'inline-flex', alignItems: 'center',
                whiteSpace: 'nowrap', fontFamily: 'inherit', cursor: onClick ? 'pointer' : 'default' }}>
            <AlarmIcon sx={{ fontSize: 14 }} />{when(r.at)}
        </Box>
    </Tooltip>
);

/** «תזכורת» of a task: an exact date and time (quick times), a note, «ממתינה» until then; with a reminder — «הסרת התזכורת» */
export const ReminderDialog: React.FC<{ k: { id: number; title: string; reminder?: SvcReminderRef | null; status?: string }; waitLabel?: string; onClose: () => void;
    onSaved: (k: SvcTask) => void }> = ({ k, waitLabel = 'ממתינה', onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const cur = k.reminder;
    const presets = useMemo(reminderPresets, []);
    const [at, setAt] = useState(cur ? localInput(new Date(cur.at)) : presets[3]?.value || presets[0].value);
    const [note, setNote] = useState(cur?.note || '');
    const [wait, setWait] = useState(true);
    const [busy, setBusy] = useState(false);
    const past = !at || new Date(at).getTime() < Date.now() - 60_000;
    const run = async (fn: () => Promise<SvcTask>, ok: string) => {
        setBusy(true);
        try { onSaved(await fn()); enqueueSnackbar(ok, { variant: 'success' }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const date = at.slice(0, 10), time = at.slice(11, 16);
    return (
        <SvcActionDialog open title={cur ? 'שינוי התזכורת' : 'תזכורת בתאריך ובשעה'} confirm="קביעת התזכורת" busy={busy} disabled={past} testid="svc-reminder-dialog"
            description={`«${k.title}» — בדיוק בזמן הזה יקפוץ חלון בכל הלשוניות הפתוחות של הפורטל: אצל מי שהמשימה אצלו, ואם אין אחראי — אצל כל מי שעובד על קריאות. החלון נסגר רק ב«אישור».`}
            onClose={onClose} onConfirm={() => run(() => api.svcTaskReminderSet(k.id, { at: new Date(at).toISOString(), note: note.trim(), wait }), `תזכורת נקבעה ל${when(new Date(at).toISOString())}`)}>
            <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
                {presets.map(p => (
                    <ButtonBase key={p.label} onClick={() => setAt(p.value)} data-testid="svc-reminder-preset" aria-pressed={at === p.value}
                        sx={{ height: 28, px: 1.5, borderRadius: '14px', fontSize: 12.5, fontWeight: 500, border: '1px solid', borderColor: at === p.value ? '#5E35B1' : '#D1C4E9',
                            bgcolor: at === p.value ? '#5E35B1' : '#F7F4FC', color: at === p.value ? '#fff' : '#5E35B1' }}>{p.label}</ButtonBase>
                ))}
            </Box>
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                <TextField size="small" type="date" label="תאריך" value={date} onChange={e => setAt(`${e.target.value}T${time || '09:00'}`)} InputLabelProps={{ shrink: true }}
                    inputProps={{ 'data-testid': 'svc-reminder-date' }} />
                <TextField size="small" type="time" label="שעה" value={time} onChange={e => setAt(`${date}T${e.target.value}`)} InputLabelProps={{ shrink: true }}
                    inputProps={{ 'data-testid': 'svc-reminder-time', step: 300 }} />
            </Box>
            {past && <Typography sx={{ fontSize: 12.5, color: 'error.main' }}>המועד כבר עבר — בוחרים זמן עתידי.</Typography>}
            <TextField size="small" label="מה להזכיר (לא חובה)" value={note} onChange={e => setNote(e.target.value)} multiline maxRows={4}
                inputProps={{ maxLength: 1000, 'data-testid': 'svc-reminder-note' }} />
            <FormControlLabel control={<Checkbox checked={wait} onChange={e => setWait(e.target.checked)} data-testid="svc-reminder-wait" />}
                label={`עד אז המשימה ב«${waitLabel}» (וחוזרת לעמודה שלה כשהזמן מגיע)`} />
            {cur && <Box><Button size="small" color="error" disabled={busy} data-testid="svc-reminder-clear"
                onClick={() => run(() => api.svcTaskReminderClear(k.id), 'התזכורת הוסרה')}>הסרת התזכורת</Button></Box>}
        </SvcActionDialog>
    );
};

/** «2/5» with a thin bar */
export const MiniProgress: React.FC<{ done: number; total: number; label?: string; icon?: React.ReactNode }> = ({ done, total, label, icon }) => (
    <Tooltip title={label || ''} disableHoverListener={!label}>
        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, color: done === total ? SVC.ok : BOARD.sub, fontSize: 12 }}>
            {icon}
            <Box component="span" sx={{ width: 34, height: 4, borderRadius: 2, bgcolor: '#E3E8EE', overflow: 'hidden', display: 'inline-block' }}>
                <Box component="span" sx={{ display: 'block', height: '100%', width: `${total ? (done / total) * 100 : 0}%`, bgcolor: done === total ? '#00C853' : '#4FC3F7' }} />
            </Box>
            {done}/{total}
        </Box>
    </Tooltip>
);

/** the sub-tasks under their main task: indented, joined to it by a line (└) — `children` are the rows */
export const SubTree: React.FC<{ children: React.ReactNode; testid?: string; indent?: number }> = ({ children, testid = 'svc-task-subtree', indent = 40 }) => {
    const rows = React.Children.toArray(children);
    return (
    <Box data-testid={testid} role="group" sx={{ position: 'relative', marginInlineStart: `${indent}px` }}>
        {rows.map((c, i) => (
            <Box key={i} sx={{
                position: 'relative', paddingInlineStart: '12px',
                '&::before': { content: '""', position: 'absolute', insetInlineStart: 0, top: 0, bottom: i === rows.length - 1 ? 'calc(100% - 22px)' : 0, borderInlineStart: '2px solid #CFD8DC' },
                '&::after': { content: '""', position: 'absolute', insetInlineStart: 0, top: 21, width: 10, borderTop: '2px solid #CFD8DC' },
            }}>{c}</Box>
        ))}
    </Box>
    );
};

/** «עד תאריך» / «מועד קבוע מראש» (owner 2026-11-28): the two ways of a task's date — done by it, or done AT it exactly (e.g. restart the
 *  terminal server on 10.12 at 18:30; it pops up for whose it is at that moment). `value` — a datetime-local string. */
export const DuePicker: React.FC<{ value: string; mode: SvcDueMode; onChange: (value: string, mode: SvcDueMode) => void; onBlur?: () => void; disabled?: boolean;
    compact?: boolean; testid?: string; popup?: boolean }> = ({ value, mode, onChange, onBlur, disabled, compact, testid = 'svc-task-due', popup = true }) => (
    <Box data-testid={testid} sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, minWidth: 0 }}>
        <ToggleButtonGroup size="small" exclusive fullWidth value={mode} disabled={disabled} onChange={(_, v: SvcDueMode | null) => { if (v) onChange(value, v); }}
            sx={{ bgcolor: '#fff', '& .MuiToggleButton-root': { py: 0.25, fontSize: 12.5, gap: 0.5, textTransform: 'none' }, '& .Mui-selected[value=at]': { color: '#5E35B1', bgcolor: '#EDE7F6' } }}>
            <ToggleButton value="by" data-testid={`${testid}-by`}><ScheduleIcon sx={{ fontSize: 15 }} />עד תאריך</ToggleButton>
            <ToggleButton value="at" data-testid={`${testid}-at`}><PinIcon sx={{ fontSize: 15 }} />מועד קבוע מראש</ToggleButton>
        </ToggleButtonGroup>
        <TextField size="small" type="datetime-local" fullWidth value={value} disabled={disabled} label={compact ? undefined : mode === 'at' ? 'בתאריך ובשעה' : 'עד מתי (לא חובה)'}
            onChange={e => onChange(e.target.value, mode)} onBlur={onBlur} InputLabelProps={{ shrink: true }}
            inputProps={{ 'data-testid': `${testid}-input`, 'aria-label': mode === 'at' ? 'בתאריך ובשעה' : 'עד מתי' }}
            sx={compact ? { '& .MuiInputBase-root': { height: 34, fontSize: 13, bgcolor: '#fff' } } : undefined} />
        {mode === 'at' && !compact && <Typography sx={{ fontSize: 12, color: '#5E35B1' }}>
            {value ? 'מבצעים בדיוק בזמן הזה, לא לפניו ולא «עד».' : 'בוחרים תאריך ושעה.'}{popup && value ? ' בזמן הזה יקפוץ חלון אצל מי שהמשימה אצלו.' : ''}</Typography>}
    </Box>
);

/** a task's date on a row / card: «עד היום 18:00» or, for «מועד קבוע מראש», a purple «📌 ב-10.12 18:30» */
export const DueLabel: React.FC<{ due: string; mode?: SvcDueMode; late?: boolean; short?: boolean }> = ({ due, mode, late, short }) => (mode === 'at' ? (
    <Tooltip title={`מועד קבוע מראש — לבצע ב-${new Date(due).toLocaleString('he-IL', { dateStyle: 'full', timeStyle: 'short' })}`}>
        <Box component="span" data-testid="svc-task-due" data-mode="at" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, height: 20, px: 0.75, borderRadius: '10px',
            bgcolor: late ? '#FFEBEE' : '#EDE7F6', color: late ? 'error.main' : '#5E35B1', fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap' }}>
            <PinIcon sx={{ fontSize: 13 }} />{late ? 'עבר המועד · ' : short ? '' : 'ב-'}{when(due)}
        </Box>
    </Tooltip>
) : (
    <Box component="span" data-testid="svc-task-due" data-mode="by" sx={{ color: late ? 'error.main' : undefined, fontWeight: late ? 600 : 400, display: 'inline-flex', alignItems: 'center', gap: 0.25, whiteSpace: 'nowrap' }}>
        <ScheduleIcon sx={{ fontSize: 14 }} />{late ? 'באיחור · ' : short ? '' : 'עד '}{when(due)}
    </Box>
));
