/**
 * «משימות» — the parts shared by the tasks page (pages/ServiceCallsTasksPage.tsx) and «היום שלי» (owner 2026-11-28; backend
 * services/service_calls/tasks.py, routers/service_calls_tasks.py): a task row (kind, title, description, ticket, company, whose,
 * until when) with «טופל» and «עוד» (עריכה / ביטול; in the archive — «פתיחה מחדש»), and the dialogs: a new / edited task, «טופל»
 * (what was done; with a ticket — «לסגור גם את הקריאה» with «איך נסגרה», the normal close of the ticket) and «ביטול» (why).
 * A task is never deleted — «ביטול» keeps it in the archive.
 * 2nd round (owner 2026-11-28): the row shows the checklist / sub-tasks / «הוסלמה» / the other module's link, opens the task's window
 * (`onOpen`), can be ticked for «פעולה על כמה משימות» (`checked` / `onCheck`); the form takes a template, a checklist, a company, a parent.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Button, ButtonBase, Checkbox, FormControlLabel, IconButton, ListItemIcon, ListItemText, Menu, MenuItem, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    Block as CancelIcon, Close as CloseIcon, EditOutlined as EditIcon, MoreVert as MoreIcon, PriorityHigh as HighIcon, Replay as ReopenIcon,
    ChecklistRtl as CheckIcon, SubdirectoryArrowLeft as SubIcon, Launch as LinkIcon, Add as AddIcon, AlarmOutlined as AlarmIcon,
    ChevronLeft as ChevronIcon, Check as CheckOnlyIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type SvcTaskIn } from '../../api/client';
import type { SvcDueMode, SvcTask, SvcTaskCheck, SvcTaskFeatures, SvcTaskTemplate } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { useAuth } from '../../contexts/AuthContext';
import { SvcActionDialog } from './SvcActionDialog';
import { DocLink, TextLink } from './SvcDocLink';
import { Pill } from './SvcBoardUi';
import { AssigneeButton, CoAssignees, DueLabel, DuePicker, MiniProgress, PersonChip, ReminderDialog, ReminderPill, SubTree } from './SvcTaskUi';
import { BOARD } from './svcBoards';
import { STATUS_DOT, type TaskPerson, dt, kindTone, showKind, when } from './svcTasks';
import { localInput } from './svcTicketUtil';
import { SVC } from './svcStyle';

/** one task: `onOpenTicket` opens the ticket's side panel; `onChanged` gets the updated task. 3rd round (owner 2026-11-28): one clear line —
 *  the column's dot, the title, what it is about (kind / ticket / company / checklist / reminder / until when) under it, whose it is as an
 *  avatar that is changed in two clicks, «טופל» and «עוד». `sub` — a row under its main task (TaskTree); `toggle` — the main task's
 *  «תת-משימות» opener; a sub-task shown alone says whose part it is («חלק מ«…»»). */
export const TaskRow: React.FC<{ k: SvcTask; onOpenTicket?: (docno: string) => void; onChanged: (k: SvcTask) => void; closeCodes: Record<string, string>;
    selected?: boolean; dense?: boolean; onOpen?: (id: number) => void; checked?: boolean; onCheck?: (v: boolean) => void; statusLabel?: string;
    sub?: boolean; toggle?: React.ReactNode; features?: Partial<SvcTaskFeatures>; waitLabel?: string; onAddSub?: () => void; showParent?: boolean }> = (
    { k, onOpenTicket, onChanged, closeCodes, selected, dense, onOpen, checked, onCheck, statusLabel, sub, toggle, features, waitLabel, onAddSub, showParent = true }) => {
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    const [dlg, setDlg] = useState<'' | 'resolve' | 'cancel' | 'edit' | 'remind'>('');
    const { enqueueSnackbar } = useSnackbar();
    const open = !k.done_at;
    const reminders = features?.reminders !== false;
    const reopen = async () => {
        setMenu(null);
        try { onChanged(await api.svcTaskReopen(k.id)); enqueueSnackbar('המשימה נפתחה מחדש', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const titleSx = { fontSize: sub ? 13.5 : 14, fontWeight: 600, color: BOARD.ink, textDecoration: k.outcome === 'cancelled' ? 'line-through' : 'none', lineHeight: 1.35 };
    const company = k.company || k.ticket?.company;
    return (
        <Box data-testid="svc-task-row" data-kind={k.kind} data-id={k.id} data-sub={sub ? '1' : undefined}
            onClick={onOpen ? e => {
                // the whole row opens the task's window — not a click on a button / link / field, nor inside a dialog opened from the row (a portal)
                const el = e.target as HTMLElement;
                if (!e.currentTarget.contains(el) || el.closest('button, a, input, textarea, label, [role=button], [role=checkbox]')) return;
                onOpen(k.id);
            } : undefined}
            sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', cursor: onOpen ? 'pointer' : 'default', py: dense ? 0.75 : sub ? 0.75 : 1.1, px: sub ? 1 : dense ? 0 : 1.5, position: 'relative',
                borderInlineStart: dense ? 0 : `3px solid ${open && k.priority === 'high' ? SVC.bad : 'transparent'}`,
                bgcolor: selected ? SVC.sky : sub ? '#FAFCFE' : 'transparent', opacity: open ? 1 : 0.8, borderRadius: sub ? '8px' : 0,
                transition: 'background-color .15s', '&:hover': { bgcolor: selected ? SVC.sky : sub ? '#F3F8FC' : SVC.elevated } }}>
            {onCheck && <Checkbox size="small" checked={!!checked} onChange={e => onCheck(e.target.checked)} sx={{ p: 0.25, mt: 0.1 }}
                inputProps={{ 'aria-label': `בחירת ${k.title}` }} data-testid="svc-task-check" />}
            <Tooltip title={open ? (statusLabel || 'פתוחה') : k.outcome_label || 'בארכיון'}>
                <Box sx={{ mt: 0.75, width: 9, height: 9, borderRadius: '50%', flexShrink: 0, bgcolor: open ? STATUS_DOT[k.status] || STATUS_DOT.new : k.outcome === 'done' ? '#00C853' : '#B0BEC5' }} />
            </Tooltip>
            <Box sx={{ flex: 1, minWidth: 0 }}>
                {showParent && !sub && k.parent && <Typography component="div" sx={{ fontSize: 12, color: SVC.hint, display: 'flex', alignItems: 'center', gap: 0.5, mb: 0.125 }} data-testid="svc-task-parent">
                    <SubIcon sx={{ fontSize: 13, transform: 'scaleX(-1)' }} />חלק מ«{onOpen ? <TextLink onClick={() => onOpen(k.parent!.id)} sx={{ fontSize: 12 }}>{k.parent.title}</TextLink> : k.parent.title}»
                </Typography>}
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                    {k.priority === 'high' && open && <Tooltip title="עדיפות גבוהה"><HighIcon sx={{ fontSize: 16, color: 'error.main', mx: -0.25 }} /></Tooltip>}
                    {onOpen ? <ButtonBase onClick={() => onOpen(k.id)} data-testid="svc-task-open" sx={{ textAlign: 'start', borderRadius: 1, '&:hover .t': { textDecoration: 'underline' } }}>
                        <Typography className="t" sx={titleSx} data-testid="svc-task-title">{k.title}</Typography>
                    </ButtonBase> : <Typography sx={titleSx} data-testid="svc-task-title">{k.title}</Typography>}
                    {statusLabel && open && !sub && <Pill tone="grey" testid="svc-task-status">{statusLabel}</Pill>}
                    {k.required && open && <Pill tone="amber">חובה</Pill>}
                    {k.escalated_at && open && <Tooltip title={`הוסלמה ${dt(k.escalated_at)} — עבר המועד`}><span><Pill tone="red">הוסלמה</Pill></span></Tooltip>}
                    {k.outcome && <Pill tone={k.outcome === 'done' ? 'green' : 'grey'}>{k.outcome_label}</Pill>}
                </Box>
                <Box sx={{ fontSize: 12.5, color: BOARD.sub, mt: 0.375, display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', rowGap: 0.5 }}>
                    {showKind(k.kind) && <Pill tone={kindTone(k.kind)}>{k.kind_label}</Pill>}
                    {k.ticket && !sub && <span>{onOpenTicket ? <DocLink docno={k.ticket.docno} onOpen={onOpenTicket} testid="svc-task-ticket" /> : <bdi dir="ltr">{k.ticket.docno}</bdi>}
                        {k.ticket.closed ? ' · נסגרה' : ''}</span>}
                    {company && !sub && <Typography component="span" noWrap sx={{ fontSize: 12.5, maxWidth: 220 }}>{company}</Typography>}
                    {!!k.checklist?.length && <MiniProgress done={k.checklist_done} total={k.checklist.length} label="רשימת תיוג — בוצעו / הכול" icon={<CheckIcon sx={{ fontSize: 14 }} />} />}
                    {toggle}
                    {k.reminder && open && <ReminderPill r={k.reminder} onClick={k.can && reminders ? () => setDlg('remind') : undefined} />}
                    {k.due_at && open && <DueLabel due={k.due_at} mode={k.due_mode} late={k.late} />}
                    {k.done_at && <span>{k.done_by ? `${k.done_by} · ` : ''}{dt(k.done_at)}{k.resolution ? ` — ${k.resolution}` : ''}</span>}
                    {k.link && <Box component={RouterLink} to={k.link.to} sx={{ color: 'primary.main', display: 'inline-flex', alignItems: 'center', gap: 0.25 }} data-testid="svc-task-link">
                        {k.link.label}<LinkIcon sx={{ fontSize: 13 }} /></Box>}
                    {!dense && !sub && open && <Typography component="span" sx={{ fontSize: 12, color: SVC.hint }}>{k.created_by ? `${k.created_by} · ` : ''}{when(k.created_at)}</Typography>}
                </Box>
                {k.description && !dense && !sub && open && <Typography sx={{ fontSize: 13, color: 'text.secondary', whiteSpace: 'pre-wrap', mt: 0.375, display: '-webkit-box', WebkitLineClamp: 2,
                    WebkitBoxOrient: 'vertical', overflow: 'hidden' }} data-testid="svc-task-desc">{k.description}</Typography>}
            </Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, flexShrink: 0, mt: 0.125 }}>
                <AssigneeButton k={k} can={k.can} onChanged={onChanged} compact={dense} />
                {(k.co_assignees || []).length > 0 && <Tooltip title={`עוד אחראים: ${(k.co_assignees || []).map(c => c.name).join(', ')}`}>
                    <Typography component="span" sx={{ fontSize: 12, color: SVC.hint, whiteSpace: 'nowrap' }} data-testid="svc-task-co-count">+{(k.co_assignees || []).length}</Typography></Tooltip>}
                {open && k.can && sub && <Tooltip title="טופל"><IconButton size="small" onClick={() => setDlg('resolve')} data-testid="svc-task-resolve" aria-label={`טופל — ${k.title}`}
                    sx={{ width: 28, height: 28, borderRadius: '8px', border: '1px solid #A5D6A7', color: 'success.main', bgcolor: '#fff' }}><CheckOnlyIcon sx={{ fontSize: 17 }} /></IconButton></Tooltip>}
                {open && k.can && !sub && <Tooltip title="טופל — לארכיון (אפשר לסגור איתה גם את הקריאה)"><Button size="small" variant="outlined" color="success" startIcon={<CheckOnlyIcon />}
                    onClick={() => setDlg('resolve')} data-testid="svc-task-resolve" sx={{ whiteSpace: 'nowrap', minWidth: 0, px: 1, height: 28 }}>טופל</Button></Tooltip>}
                {k.can && <IconButton size="small" aria-label="עוד" onClick={e => setMenu(e.currentTarget)} data-testid="svc-task-more"><MoreIcon fontSize="small" /></IconButton>}
            </Box>
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
                {open && <MenuItem onClick={() => { setMenu(null); setDlg('edit'); }} data-testid="svc-task-edit"><ListItemIcon><EditIcon fontSize="small" /></ListItemIcon><ListItemText>עריכה</ListItemText></MenuItem>}
                {open && reminders && <MenuItem onClick={() => { setMenu(null); setDlg('remind'); }} data-testid="svc-task-remind"><ListItemIcon><AlarmIcon fontSize="small" /></ListItemIcon>
                    <ListItemText>{k.reminder ? 'שינוי התזכורת' : 'תזכורת בתאריך ובשעה…'}</ListItemText></MenuItem>}
                {open && onAddSub && <MenuItem onClick={() => { setMenu(null); onAddSub(); }} data-testid="svc-task-add-sub"><ListItemIcon><AddIcon fontSize="small" /></ListItemIcon><ListItemText>תת-משימה</ListItemText></MenuItem>}
                {open && <MenuItem onClick={() => { setMenu(null); setDlg('cancel'); }} data-testid="svc-task-cancel"><ListItemIcon><CancelIcon fontSize="small" /></ListItemIcon><ListItemText>ביטול המשימה</ListItemText></MenuItem>}
                {!open && <MenuItem onClick={reopen} data-testid="svc-task-reopen"><ListItemIcon><ReopenIcon fontSize="small" /></ListItemIcon><ListItemText>פתיחה מחדש</ListItemText></MenuItem>}
            </Menu>
            {dlg === 'resolve' && <ResolveDialog k={k} closeCodes={closeCodes} onClose={() => setDlg('')} onDone={x => { setDlg(''); onChanged(x); }} />}
            {dlg === 'cancel' && <CancelDialog k={k} onClose={() => setDlg('')} onDone={x => { setDlg(''); onChanged(x); }} />}
            {dlg === 'edit' && <TaskFormDialog task={k} onClose={() => setDlg('')} onSaved={x => { setDlg(''); onChanged(x); }} />}
            {dlg === 'remind' && <ReminderDialog k={k} waitLabel={waitLabel} onClose={() => setDlg('')} onSaved={x => { setDlg(''); onChanged(x); }} />}
        </Box>
    );
};

/** «תת-משימה» typed right under the main task — a title and Enter (whose / until when — later, in the row) */
const QuickSub: React.FC<{ parent: SvcTask; onAdded: (k: SvcTask) => void; autoOpen?: boolean; onDone?: () => void }> = ({ parent, onAdded, autoOpen, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [edit, setEdit] = useState(!!autoOpen);
    const [text, setText] = useState('');
    const [busy, setBusy] = useState(false);
    const add = async () => {
        const t = text.trim();
        if (!t) return;
        setBusy(true);
        try { onAdded(await api.svcTaskCreate({ title: t, parent_id: parent.id })); setText(''); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'התת-משימה לא נוצרה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    if (!edit) return (
        <ButtonBase onClick={() => setEdit(true)} data-testid="svc-task-sub-quick" sx={{ fontSize: 12.5, color: 'primary.main', gap: 0.5, py: 0.5, px: 0.75, borderRadius: '8px', '&:hover': { bgcolor: SVC.sky } }}>
            <AddIcon sx={{ fontSize: 16 }} />תת-משימה</ButtonBase>
    );
    return (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, paddingInlineEnd: '12px' }}>
            <TextField size="small" autoFocus fullWidth placeholder="מה לעשות — Enter להוספה, Esc לסגירה" value={text} disabled={busy} onChange={e => setText(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); add(); } if (e.key === 'Escape') { setEdit(false); onDone?.(); } }}
                onBlur={() => { if (!text.trim()) { setEdit(false); onDone?.(); } }}
                inputProps={{ maxLength: 300, 'data-testid': 'svc-task-sub-quick-input' }} sx={{ '& .MuiInputBase-root': { height: 32, fontSize: 13.5, bgcolor: '#fff' } }} />
            <Button size="small" variant="contained" disabled={busy || !text.trim()} onClick={add} data-testid="svc-task-sub-quick-add">הוספה</Button>
        </Box>
    );
};

/** a main task with its sub-tasks under it (joined by a line, folded / unfolded with «תת-משימות N/M»); a quick «תת-משימה» at the end */
export const TaskTree: React.FC<React.ComponentProps<typeof TaskRow> & { onSubAdded?: () => void }> = props => {
    const { k, onSubAdded, features, ...rest } = props;
    const kids = k.children || [];
    const openKids = kids.filter(c => !c.done_at).length;
    const [show, setShow] = useState<boolean | null>(null);
    const [adding, setAdding] = useState(false);
    const unfolded = show ?? (openKids > 0 || adding);
    const canSub = features?.subtasks !== false && !k.parent_id && !k.done_at && k.can;
    const toggle = kids.length ? (
        <ButtonBase onClick={() => setShow(!unfolded)} data-testid="svc-task-subs-toggle" aria-expanded={unfolded}
            sx={{ gap: 0.25, borderRadius: '10px', px: 0.5, py: 0.125, color: BOARD.sub, fontSize: 12, '&:hover': { bgcolor: SVC.sky } }}>
            <ChevronIcon sx={{ fontSize: 16, transform: unfolded ? 'rotate(-90deg)' : 'none', transition: 'transform .15s' }} />
            <MiniProgress done={kids.length - openKids} total={kids.length} label="תת-משימות — בוצעו / הכול" icon={<SubIcon sx={{ fontSize: 14 }} />} />
        </ButtonBase>
    ) : undefined;
    return (
        <Box data-testid="svc-task-tree" data-id={k.id}>
            <TaskRow {...rest} k={k} features={features} toggle={toggle} onAddSub={canSub ? () => { setAdding(true); setShow(true); } : undefined} />
            {unfolded && (kids.length > 0 || adding) && <Box sx={{ pb: 1, paddingInlineEnd: '8px' }}>
                <SubTree>
                    {kids.map(c => <TaskRow key={c.id} {...rest} k={c} sub features={features} selected={false} checked={undefined} onCheck={undefined} />)}
                    {canSub && <QuickSub parent={k} autoOpen={adding} onDone={() => setAdding(false)} onAdded={() => { setAdding(false); onSubAdded?.(); }} />}
                </SubTree>
            </Box>}
        </Box>
    );
};

/** «טופל»: what was done; a ticket that is still open may close with it (the normal close — only its owner, «איך נסגרה») */
export const ResolveDialog: React.FC<{ k: SvcTask; closeCodes: Record<string, string>; onClose: () => void; onDone: (k: SvcTask) => void }> = ({ k, closeCodes, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [note, setNote] = useState('');
    const canClose = !!k.ticket && !k.ticket.closed;
    const [close, setClose] = useState(canClose);
    const [code, setCode] = useState('solved' in closeCodes ? 'solved' : Object.keys(closeCodes)[0] || 'solved');
    const [busy, setBusy] = useState(false);
    const go = async () => {
        setBusy(true);
        try {
            const x = await api.svcTaskResolve(k.id, { note, close_ticket: canClose && close, close_code: code });
            enqueueSnackbar(canClose && close ? `המשימה טופלה והקריאה ${k.ticket!.docno} נסגרה` : 'המשימה טופלה ועברה לארכיון', { variant: 'success' });
            onDone(x);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); } finally { setBusy(false); }
    };
    return (
        <SvcActionDialog open title="טופל" docno={k.ticket?.docno} confirm={canClose && close ? 'טופל וסגירת הקריאה' : 'טופל'} tone="success" busy={busy}
            testid="svc-task-resolve-dialog" description={`«${k.title}» עוברת לארכיון «משימות» — היא לא נמחקת.`} onClose={onClose} onConfirm={go}>
            <TextField size="small" label="מה נעשה (לא חובה)" multiline minRows={2} value={note} onChange={e => setNote(e.target.value)} inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-note' }} />
            {canClose && <>
                <FormControlLabel control={<Checkbox checked={close} onChange={e => setClose(e.target.checked)} data-testid="svc-task-close-ticket" />}
                    label={`לסגור גם את הקריאה ${k.ticket!.docno}`} />
                {close && <Box sx={{ paddingInlineStart: '28px' }} data-testid="svc-task-close-code">
                    <Typography sx={{ fontSize: 12.5, color: BOARD.sub, mb: 0.5 }}>איך נסגרה</Typography>
                    <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
                        {Object.entries(closeCodes).map(([c, l]) => <ButtonBase key={c} onClick={() => setCode(c)} data-testid={`svc-task-close-code-${c}`} aria-pressed={code === c}
                            sx={{ height: 30, px: 1.5, borderRadius: '15px', fontSize: 13, border: '1px solid', borderColor: code === c ? '#4FC3F7' : '#CFD8DC',
                                bgcolor: code === c ? SVC.sky : '#fff', color: code === c ? '#0277BD' : BOARD.ink, fontWeight: code === c ? 600 : 400 }}>{l}</ButtonBase>)}
                    </Box>
                </Box>}
                {close && <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>הסגירה כמו מכרטיס הקריאה: רק מי שהקריאה אצלו, ול-Priority נשלח «סוג קריאה» לפי «איך נסגרה».</Typography>}
            </>}
        </SvcActionDialog>
    );
};

export const CancelDialog: React.FC<{ k: SvcTask; onClose: () => void; onDone: (k: SvcTask) => void }> = ({ k, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [reason, setReason] = useState('');
    const [busy, setBusy] = useState(false);
    const go = async () => {
        setBusy(true);
        try { onDone(await api.svcTaskCancel(k.id, reason)); enqueueSnackbar('המשימה בוטלה (נשמרת בארכיון)', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <SvcActionDialog open title="ביטול המשימה" docno={k.ticket?.docno} confirm="ביטול המשימה" busy={busy} testid="svc-task-cancel-dialog"
            description="המשימה לא נמחקת — היא עוברת לארכיון כ«בוטלה», עם הסיבה." onClose={onClose} onConfirm={go}>
            <TextField size="small" label="למה (לא חובה)" value={reason} onChange={e => setReason(e.target.value)} inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-cancel-reason' }} />
        </SvcActionDialog>
    );
};

type Person = { id: string; name: string; access: boolean };

/** a checklist being edited (the form, a template, a recurring task, the task's window): add, tick, remove */
export const ChecklistEditor: React.FC<{ items: SvcTaskCheck[]; onChange: (items: SvcTaskCheck[]) => void; tick?: boolean; disabled?: boolean }> = ({ items, onChange, tick, disabled }) => {
    const [text, setText] = useState('');
    const add = () => {
        const t = text.trim();
        if (!t) return;
        onChange([...items, { id: Math.random().toString(36).slice(2, 12), text: t, done: false, by: null, at: null }]);
        setText('');
    };
    return (
        <Box data-testid="svc-task-checklist">
            {items.map((it, i) => (
                <Box key={it.id} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }} data-testid="svc-task-check-item">
                    {tick && <Checkbox size="small" checked={it.done} disabled={disabled} onChange={e => onChange(items.map((x, j) => (j === i ? { ...x, done: e.target.checked } : x)))}
                        inputProps={{ 'aria-label': it.text }} sx={{ p: 0.5 }} />}
                    <Typography sx={{ flex: 1, fontSize: 13.5, textDecoration: it.done ? 'line-through' : 'none', color: it.done ? 'text.secondary' : 'text.primary' }}>{it.text}
                        {it.done && it.by && <Typography component="span" sx={{ fontSize: 11.5, color: 'text.secondary' }}> · {it.by}</Typography>}</Typography>
                    {!disabled && <IconButton size="small" aria-label={`הסרת ${it.text}`} onClick={() => onChange(items.filter((_, j) => j !== i))}><CloseIcon sx={{ fontSize: 16 }} /></IconButton>}
                </Box>
            ))}
            {!disabled && <Box sx={{ display: 'flex', gap: 1, mt: 0.5 }}>
                <TextField size="small" placeholder="פריט ברשימת התיוג" value={text} onChange={e => setText(e.target.value)} sx={{ flex: 1 }}
                    onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); add(); } }} inputProps={{ maxLength: 300, 'data-testid': 'svc-task-check-new' }} />
                <Button size="small" startIcon={<AddIcon />} onClick={add} disabled={!text.trim()} data-testid="svc-task-check-add">הוספה</Button>
            </Box>}
        </Box>
    );
};

const toChecks = (items: SvcTaskCheck[]) => items.map(i => ({ ...i, done: false, by: null, at: null }));

/** a new task (`task` empty) or editing one: title, description, any active user of the portal, until when, priority; on create — a
 *  template, a ticket, a checklist; `companyId` («תיק לקוח») / `parentId` (a sub-task) are fixed by where it is made */
export const TaskFormDialog: React.FC<{ task?: SvcTask; docno?: string; companyId?: string; parentId?: number; parentTitle?: string; checklists?: boolean;
    templates?: boolean; subtasks?: boolean; onClose: () => void; onSaved: (k: SvcTask) => void }> = (
    { task, docno, companyId, parentId, parentTitle, checklists = true, templates = true, subtasks: subtasksOn = true, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const [people, setPeople] = useState<Person[]>([]);
    const [tpls, setTpls] = useState<SvcTaskTemplate[]>([]);
    const [f, setF] = useState({ title: task?.title || '', description: task?.description || '', assignee_id: task?.assigned_id || '',
        due_at: task?.due_at ? localInput(new Date(task.due_at)) : '', priority: task?.priority || 'normal', docno: docno || '', due_mode: (task?.due_mode || 'by') as SvcDueMode });
    const [checks, setChecks] = useState<SvcTaskCheck[]>([]);
    // «עוד אחראים» and sub-tasks made with the task, each with its people (owner 2026-12-04)
    const [co, setCo] = useState<{ id: string; name: string | null }[]>(task?.co_assignees || []);
    const [subs, setSubs] = useState<{ key: number; title: string; who: TaskPerson | null; co: { id: string; name: string | null }[] }[]>([]);
    const [busy, setBusy] = useState(false);
    useEffect(() => { api.svcTaskPeople().then(setPeople).catch(() => setPeople([])); }, []);
    useEffect(() => {
        if (task || !templates) return;
        api.svcTaskTemplates().then(r => setTpls(r.enabled ? r.items.filter(x => x.active) : [])).catch(() => setTpls([]));
    }, [task, templates]);
    const who = people.find(p => p.id === f.assignee_id) || null;
    const applyTpl = (id: string) => {
        const x = tpls.find(t => String(t.id) === id);
        if (!x) return;
        setF({ ...f, title: x.title, description: x.description || '', priority: x.priority, assignee_id: x.assignee_id || f.assignee_id,
            due_at: x.due_hours ? localInput(new Date(Date.now() + x.due_hours * 3600_000)) : f.due_at });
        setChecks(toChecks(x.checklist || []));
    };
    const save = async () => {
        setBusy(true);
        const body: SvcTaskIn = { title: f.title, description: f.description || null, assignee_id: f.assignee_id || null,
            due_at: f.due_at ? new Date(f.due_at).toISOString() : null, priority: f.priority, due_mode: f.due_at ? f.due_mode : 'by',
            co_assignee_ids: co.filter(x => x.id !== f.assignee_id).map(x => x.id) };
        try {
            const k = task ? await api.svcTaskEdit(task.id, body)
                : await api.svcTaskCreate({ ...body, docno: f.docno.trim() || undefined, company_id: companyId, parent_id: parentId ?? null,
                    checklist: checks.length ? checks.map(c => c.text) : undefined,
                    subtasks: subs.filter(x => x.title.trim()).map(x => ({ title: x.title.trim(), assignee_id: x.who?.id || null, co_assignee_ids: x.co.map(c => c.id) })) });
            enqueueSnackbar(task ? 'המשימה נשמרה' : 'המשימה נוצרה', { variant: 'success' });
            onSaved(k);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <SvcActionDialog open title={task ? 'עריכת משימה' : parentId ? 'תת-משימה חדשה' : 'משימה חדשה'} confirm={task ? 'שמירה' : 'יצירת המשימה'} busy={busy} disabled={!f.title.trim()}
            testid="svc-task-form" onClose={onClose} onConfirm={save} description={parentTitle ? `תחת «${parentTitle}»` : undefined}>
            {!task && tpls.length > 0 && <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }} data-testid="svc-task-form-tpl">
                <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>מתבנית:</Typography>
                {tpls.map(x => <ButtonBase key={x.id} onClick={() => applyTpl(String(x.id))} data-testid="svc-task-form-tpl-item"
                    sx={{ height: 28, px: 1.25, borderRadius: '14px', border: '1px solid #CFD8DC', fontSize: 12.5, bgcolor: '#fff', '&:hover': { borderColor: '#4FC3F7', bgcolor: SVC.sky } }}>{x.name}</ButtonBase>)}
            </Box>}
            <TextField size="small" label="מה לעשות" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} autoFocus required inputProps={{ maxLength: 300, 'data-testid': 'svc-task-form-title' }} />
            <TextField size="small" label="תיאור" multiline minRows={2} maxRows={8} value={f.description} onChange={e => setF({ ...f, description: e.target.value })} inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-form-desc' }} />
            <Box>
                <Typography sx={{ fontSize: 12.5, color: BOARD.sub, mb: 0.5 }}>למי</Typography>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <PersonChip value={who} onChange={p => setF({ ...f, assignee_id: p?.id || '' })} empty="למי (ריק — בלי אחראי)" testid="svc-task-form-who" />
                    {user && f.assignee_id !== user.id && people.some(p => p.id === user.id) && <Button size="small" variant="outlined" onClick={() => setF({ ...f, assignee_id: user.id })}
                        data-testid="svc-task-form-me" sx={{ whiteSpace: 'nowrap', borderRadius: '14px', height: 30 }}>אליי</Button>}
                </Box>
            </Box>
            <Box>
                <Typography sx={{ fontSize: 12.5, color: BOARD.sub, mb: 0.5 }}>עוד אחראים (לא חובה)</Typography>
                <CoAssignees value={co.filter(x => x.id !== f.assignee_id)} main={f.assignee_id || null} onChange={setCo} testid="svc-task-form-co" />
            </Box>
            {who && !who.access && <Alert severity="info" sx={{ py: 0 }}>ל{who.name} אין גישה ל«קריאות שירות» — הוא יראה את המשימה בפעמון ובדף «משימות» (רק את שלו).</Alert>}
            <DuePicker value={f.due_at} mode={f.due_mode} onChange={(v, m) => setF({ ...f, due_at: v, due_mode: m })} testid="svc-task-form-due" />
            <Box>
                <Typography sx={{ fontSize: 12.5, color: BOARD.sub, mb: 0.5 }}>עדיפות</Typography>
                <ToggleButtonGroup size="small" exclusive fullWidth value={f.priority} onChange={(_, v) => { if (v) setF({ ...f, priority: v }); }} data-testid="svc-task-form-priority"
                    sx={{ maxWidth: 260, '& .MuiToggleButton-root': { py: 0.5 }, '& .Mui-selected': { bgcolor: `${SVC.sky} !important`, color: '#0277BD', fontWeight: 600 } }}>
                    <ToggleButton value="normal">רגילה</ToggleButton><ToggleButton value="high">גבוהה</ToggleButton>
                </ToggleButtonGroup>
            </Box>
            {!task && !companyId && !parentId && <TextField size="small" label="מספר קריאה (לא חובה)" value={f.docno} onChange={e => setF({ ...f, docno: e.target.value })}
                inputProps={{ dir: 'ltr', maxLength: 16, 'data-testid': 'svc-task-form-docno' }} helperText="המשימה תופיע גם בכרטיס הקריאה, ו«טופל» יוכל לסגור אותה" />}
            {!task && !parentId && subtasksOn && <Box data-testid="svc-task-form-subs">
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>תת-משימות (לא חובה)</Typography>
                {subs.map((x, i) => (
                    <Box key={x.key} sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 0.75, pb: 0.75, borderBottom: 1, borderColor: SVC.rowLine }} data-testid="svc-task-form-sub">
                        <TextField size="small" placeholder={`תת-משימה ${i + 1}`} value={x.title} sx={{ flex: 1, minWidth: 180 }}
                            onChange={e => setSubs(subs.map(y => (y.key === x.key ? { ...y, title: e.target.value } : y)))} inputProps={{ maxLength: 300, 'data-testid': 'svc-task-form-sub-title' }} />
                        <PersonChip value={x.who} onChange={p => setSubs(subs.map(y => (y.key === x.key ? { ...y, who: p } : y)))} testid="svc-task-form-sub-who" />
                        <CoAssignees value={x.co.filter(c => c.id !== x.who?.id)} main={x.who?.id || null} testid="svc-task-form-sub-co"
                            onChange={v => setSubs(subs.map(y => (y.key === x.key ? { ...y, co: v } : y)))} />
                        <IconButton size="small" aria-label="הסרת תת-משימה" onClick={() => setSubs(subs.filter(y => y.key !== x.key))}><CloseIcon fontSize="small" /></IconButton>
                    </Box>
                ))}
                <Button size="small" onClick={() => setSubs([...subs, { key: Date.now(), title: '', who: null, co: [] }])} data-testid="svc-task-form-sub-add">+ תת-משימה</Button>
            </Box>}
            {!task && checklists && <Box>
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>רשימת תיוג (לא חובה)</Typography>
                <ChecklistEditor items={checks} onChange={setChecks} />
            </Box>}
        </SvcActionDialog>
    );
};
