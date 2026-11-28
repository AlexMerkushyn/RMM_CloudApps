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
    Alert, Autocomplete, Box, Button, ButtonBase, Checkbox, Chip, FormControlLabel, IconButton, ListItemIcon, ListItemText, Menu, MenuItem, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Block as CancelIcon, Close as CloseIcon, EditOutlined as EditIcon, MoreVert as MoreIcon, PriorityHigh as HighIcon, Replay as ReopenIcon, TaskAlt as DoneIcon,
    ChecklistRtl as CheckIcon, AccountTree as SubIcon, Launch as LinkIcon, TrendingUp as EscIcon, Add as AddIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type SvcTaskIn } from '../../api/client';
import type { SvcTask, SvcTaskCheck, SvcTaskTemplate } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SvcActionDialog } from './SvcActionDialog';
import { DocLink } from './SvcDocLink';
import { localInput } from './svcTicketUtil';
import { SVC } from './svcStyle';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
const HOW: Record<string, string> = { owner: 'מטפל הקריאה', manager: 'המנהל התורן' };
/** the kinds the portal makes by itself — their colour in the row */
const KIND_TONE: Record<string, string> = { manual: '#546E7A', ticket: '#546E7A', call: '#00838F', wait: '#8D6E63', replied: '#C62828', sla: '#C62828',
    outbox: '#C62828', survey: '#AD1457', due: '#EF6C00', visit_late: '#EF6C00', quote_late: '#EF6C00', quote_noanswer: '#EF6C00', lab_part: '#6A1B9A',
    lab_stuck: '#6A1B9A', mention: '#1565C0', transfer: '#1565C0', vip: '#F9A825', recurring: '#2E7D32', acronis_fail: '#C62828', acronis_stale: '#EF6C00',
    fw_offline: '#C62828', fw_firmware: '#1565C0', fw_vuln: '#C62828', domain_expiry: '#EF6C00', ssl_expiry: '#EF6C00', m365_alert: '#AD1457', missed: '#00838F' };

/** one task: `onOpenTicket` opens the ticket's side panel; `onChanged` gets the updated task */
export const TaskRow: React.FC<{ k: SvcTask; onOpenTicket?: (docno: string) => void; onChanged: (k: SvcTask) => void; closeCodes: Record<string, string>;
    selected?: boolean; dense?: boolean; onOpen?: (id: number) => void; checked?: boolean; onCheck?: (v: boolean) => void; statusLabel?: string }> = (
    { k, onOpenTicket, onChanged, closeCodes, selected, dense, onOpen, checked, onCheck, statusLabel }) => {
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    const [dlg, setDlg] = useState<'' | 'resolve' | 'cancel' | 'edit'>('');
    const { enqueueSnackbar } = useSnackbar();
    const tone = KIND_TONE[k.kind] || '#546E7A';
    const reopen = async () => {
        setMenu(null);
        try { onChanged(await api.svcTaskReopen(k.id)); enqueueSnackbar('המשימה נפתחה מחדש', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Box data-testid="svc-task-row" data-kind={k.kind} sx={{ display: 'flex', gap: 1.25, alignItems: 'flex-start', py: dense ? 0.75 : 1.1, px: dense ? 0 : 1.5,
            borderInlineStart: dense ? 0 : `3px solid ${k.done_at ? SVC.border : tone}`, bgcolor: selected ? SVC.sky : 'transparent', opacity: k.done_at ? 0.85 : 1 }}>
            {onCheck && <Checkbox size="small" checked={!!checked} onChange={e => onCheck(e.target.checked)} sx={{ p: 0.25, mt: 0.1 }}
                inputProps={{ 'aria-label': `בחירת ${k.title}` }} data-testid="svc-task-check" />}
            <Box sx={{ flex: 1, minWidth: 0 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                    {k.priority === 'high' && !k.done_at && <Tooltip title="עדיפות גבוהה"><HighIcon sx={{ fontSize: 17, color: 'error.main' }} /></Tooltip>}
                    {onOpen ? <ButtonBase onClick={() => onOpen(k.id)} data-testid="svc-task-open" sx={{ textAlign: 'start', borderRadius: 1, '&:hover .t': { textDecoration: 'underline' } }}>
                        <Typography className="t" sx={{ fontSize: 14, fontWeight: 600, textDecoration: k.outcome === 'cancelled' ? 'line-through' : 'none' }} data-testid="svc-task-title">{k.title}</Typography>
                    </ButtonBase>
                        : <Typography sx={{ fontSize: 14, fontWeight: 600, textDecoration: k.outcome === 'cancelled' ? 'line-through' : 'none' }} data-testid="svc-task-title">{k.title}</Typography>}
                    <Chip size="small" label={k.kind_label} sx={{ height: 20, fontSize: 11.5, color: tone, bgcolor: 'transparent', border: `1px solid ${tone}` }} />
                    {statusLabel && !k.done_at && <Chip size="small" label={statusLabel} variant="outlined" sx={{ height: 20, fontSize: 11.5 }} data-testid="svc-task-status" />}
                    {!!k.checklist?.length && <Tooltip title="רשימת תיוג — כמה פריטים בוצעו"><Chip size="small" icon={<CheckIcon sx={{ fontSize: 14 }} />} label={`${k.checklist_done}/${k.checklist.length}`}
                        variant="outlined" sx={{ height: 20, fontSize: 11.5 }} /></Tooltip>}
                    {!!k.subtasks && <Tooltip title="תת-משימות — פתוחות / הכול"><Chip size="small" icon={<SubIcon sx={{ fontSize: 14 }} />} label={`${k.subtasks_open}/${k.subtasks}`}
                        variant="outlined" sx={{ height: 20, fontSize: 11.5 }} /></Tooltip>}
                    {k.escalated_at && !k.done_at && <Tooltip title={`הוסלמה ${dt(k.escalated_at)} — עבר המועד`}><Chip size="small" color="error" icon={<EscIcon sx={{ fontSize: 14 }} />} label="הוסלמה" sx={{ height: 20, fontSize: 11.5 }} /></Tooltip>}
                    {k.required && !k.done_at && <Chip size="small" color="warning" label="חובה" sx={{ height: 20 }} />}
                    {k.outcome && <Chip size="small" label={k.outcome_label} color={k.outcome === 'done' ? 'success' : 'default'} variant="outlined" sx={{ height: 20 }} />}
                </Box>
                {k.description && <Typography sx={{ fontSize: 13, color: 'text.secondary', whiteSpace: 'pre-wrap', mt: 0.25, display: '-webkit-box', WebkitLineClamp: 3,
                    WebkitBoxOrient: 'vertical', overflow: 'hidden' }} data-testid="svc-task-desc">{k.description}</Typography>}
                <Typography component="div" sx={{ fontSize: 12.5, color: 'text.secondary', mt: 0.25, display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'baseline' }}>
                    {k.ticket && <span>{onOpenTicket ? <DocLink docno={k.ticket.docno} onOpen={onOpenTicket} testid="svc-task-ticket" /> : <bdi dir="ltr">{k.ticket.docno}</bdi>}
                        {k.ticket.details ? ` ${k.ticket.details.slice(0, 60)}` : ''}{k.ticket.closed ? ' · נסגרה' : ''}</span>}
                    {(k.company || k.ticket?.company) && <span>· {k.company || k.ticket?.company}</span>}
                    <span>· {k.assignee ? <>{k.assignee}{k.assignee_how ? ` (${HOW[k.assignee_how]})` : ''}</> : <Box component="span" sx={{ color: 'warning.dark' }}>בלי אחראי</Box>}</span>
                    {k.due_at && <Box component="span" sx={{ color: k.late ? 'error.main' : undefined, fontWeight: k.late ? 600 : 400 }}>· עד {dt(k.due_at)}{k.late ? ' — באיחור' : ''}</Box>}
                    {!dense && <span>· {k.created_by ? `נוצרה ע״י ${k.created_by}` : 'נוצרה'} {dt(k.created_at)}</span>}
                    {k.done_at && <span>· {k.outcome_label} {k.done_by ? `ע״י ${k.done_by}` : ''} {dt(k.done_at)}{k.resolution ? ` — ${k.resolution}` : ''}</span>}
                    {k.link && <span>· <Box component={RouterLink} to={k.link.to} sx={{ color: 'primary.main', display: 'inline-flex', alignItems: 'center', gap: 0.25 }} data-testid="svc-task-link">
                        {k.link.label}<LinkIcon sx={{ fontSize: 13 }} /></Box></span>}
                </Typography>
            </Box>
            {!k.done_at && k.can && <Button size="small" variant="outlined" color="success" startIcon={<DoneIcon />} onClick={() => setDlg('resolve')} data-testid="svc-task-resolve"
                sx={{ flexShrink: 0, whiteSpace: 'nowrap' }}>טופל</Button>}
            {k.can && <IconButton size="small" aria-label="עוד" onClick={e => setMenu(e.currentTarget)} data-testid="svc-task-more"><MoreIcon fontSize="small" /></IconButton>}
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
                {!k.done_at && <MenuItem onClick={() => { setMenu(null); setDlg('edit'); }} data-testid="svc-task-edit"><ListItemIcon><EditIcon fontSize="small" /></ListItemIcon><ListItemText>עריכה</ListItemText></MenuItem>}
                {!k.done_at && <MenuItem onClick={() => { setMenu(null); setDlg('cancel'); }} data-testid="svc-task-cancel"><ListItemIcon><CancelIcon fontSize="small" /></ListItemIcon><ListItemText>ביטול המשימה</ListItemText></MenuItem>}
                {k.done_at && <MenuItem onClick={reopen} data-testid="svc-task-reopen"><ListItemIcon><ReopenIcon fontSize="small" /></ListItemIcon><ListItemText>פתיחה מחדש</ListItemText></MenuItem>}
            </Menu>
            {dlg === 'resolve' && <ResolveDialog k={k} closeCodes={closeCodes} onClose={() => setDlg('')} onDone={x => { setDlg(''); onChanged(x); }} />}
            {dlg === 'cancel' && <CancelDialog k={k} onClose={() => setDlg('')} onDone={x => { setDlg(''); onChanged(x); }} />}
            {dlg === 'edit' && <TaskFormDialog task={k} onClose={() => setDlg('')} onSaved={x => { setDlg(''); onChanged(x); }} />}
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
                {close && <TextField select size="small" label="איך נסגרה" value={code} onChange={e => setCode(e.target.value)} inputProps={{ 'data-testid': 'svc-task-close-code' }}>
                    {Object.entries(closeCodes).map(([c, l]) => <MenuItem key={c} value={c}>{l}</MenuItem>)}
                </TextField>}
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
    templates?: boolean; onClose: () => void; onSaved: (k: SvcTask) => void }> = ({ task, docno, companyId, parentId, parentTitle, checklists = true, templates = true, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [people, setPeople] = useState<Person[]>([]);
    const [tpls, setTpls] = useState<SvcTaskTemplate[]>([]);
    const [f, setF] = useState({ title: task?.title || '', description: task?.description || '', assignee_id: task?.assigned_id || '',
        due_at: task?.due_at ? localInput(new Date(task.due_at)) : '', priority: task?.priority || 'normal', docno: docno || '' });
    const [checks, setChecks] = useState<SvcTaskCheck[]>([]);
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
            due_at: f.due_at ? new Date(f.due_at).toISOString() : null, priority: f.priority };
        try {
            const k = task ? await api.svcTaskEdit(task.id, body)
                : await api.svcTaskCreate({ ...body, docno: f.docno.trim() || undefined, company_id: companyId, parent_id: parentId ?? null,
                    checklist: checks.length ? checks.map(c => c.text) : undefined });
            enqueueSnackbar(task ? 'המשימה נשמרה' : 'המשימה נוצרה', { variant: 'success' });
            onSaved(k);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <SvcActionDialog open title={task ? 'עריכת משימה' : parentId ? 'תת-משימה חדשה' : 'משימה חדשה'} confirm={task ? 'שמירה' : 'יצירת המשימה'} busy={busy} disabled={!f.title.trim()}
            testid="svc-task-form" onClose={onClose} onConfirm={save} description={parentTitle ? `תחת «${parentTitle}»` : undefined}>
            {!task && tpls.length > 0 && <TextField select size="small" label="מתבנית (לא חובה)" value="" onChange={e => applyTpl(e.target.value)} inputProps={{ 'data-testid': 'svc-task-form-tpl' }}>
                {tpls.map(x => <MenuItem key={x.id} value={String(x.id)}>{x.name}</MenuItem>)}
            </TextField>}
            <TextField size="small" label="מה לעשות" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} autoFocus required inputProps={{ maxLength: 300, 'data-testid': 'svc-task-form-title' }} />
            <TextField size="small" label="תיאור" multiline minRows={2} maxRows={8} value={f.description} onChange={e => setF({ ...f, description: e.target.value })} inputProps={{ maxLength: 4000, 'data-testid': 'svc-task-form-desc' }} />
            <Autocomplete size="small" options={people} value={who} getOptionLabel={p => p.name} isOptionEqualToValue={(a, b) => a.id === b.id}
                onChange={(_, v) => setF({ ...f, assignee_id: v?.id || '' })}
                renderOption={(props, p) => <li {...props} key={p.id}>{p.name}{!p.access && <Typography component="span" sx={{ fontSize: 12, color: 'text.secondary', ml: 1 }}> · בלי «קריאות שירות»</Typography>}</li>}
                renderInput={p => <TextField {...p} label="למי (ריק — בלי אחראי)" inputProps={{ ...p.inputProps, 'data-testid': 'svc-task-form-who' }} />} />
            {who && !who.access && <Alert severity="info" sx={{ py: 0 }}>ל{who.name} אין גישה ל«קריאות שירות» — הוא יראה את המשימה בפעמון ובדף «משימות» (רק את שלו).</Alert>}
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: '1fr 1fr' }}>
                <TextField size="small" type="datetime-local" label="עד מתי (לא חובה)" value={f.due_at} onChange={e => setF({ ...f, due_at: e.target.value })} InputLabelProps={{ shrink: true }}
                    inputProps={{ 'data-testid': 'svc-task-form-due' }} />
                <TextField select size="small" label="עדיפות" value={f.priority} onChange={e => setF({ ...f, priority: e.target.value as 'normal' | 'high' })}>
                    <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem>
                </TextField>
            </Box>
            {!task && !companyId && !parentId && <TextField size="small" label="מספר קריאה (לא חובה)" value={f.docno} onChange={e => setF({ ...f, docno: e.target.value })}
                inputProps={{ dir: 'ltr', maxLength: 16, 'data-testid': 'svc-task-form-docno' }} helperText="המשימה תופיע גם בכרטיס הקריאה, ו«טופל» יוכל לסגור אותה" />}
            {!task && checklists && <Box>
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>רשימת תיוג (לא חובה)</Typography>
                <ChecklistEditor items={checks} onChange={setChecks} />
            </Box>}
        </SvcActionDialog>
    );
};
