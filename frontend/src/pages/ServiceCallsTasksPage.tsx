/**
 * «משימות» — every task of the portal (owner 2026-11-28; backend services/service_calls/tasks.py, routers/service_calls_tasks.py):
 * the tabs «שלי» / «כל הפתוחות» / «בלי אחראי» / «שיצרתי» / «באיחור» / «ארכיון» with counts, a kind filter, «של» (whose — for who works
 * on tickets), a search; «משימה חדשה» — for any user of the portal. What comes by itself: «ממתינה» with its description, the late records
 * of «יציאות, מעבדה והצעות» and the important notifications (the module's settings → «משימות»). A ticket number opens the ticket's
 * side panel (`?t=`); `?open=<id>` (the bell) marks that task. Who has no «קריאות שירות» right sees only his tasks and the ones he made.
 * 2nd round (owner 2026-11-28): the views «רשימה» / «לוח» (columns by `status`, drag a card) / «משימות קבועות» / «דוחות» (`?view=`), the task's
 * window (a title or `?open=<id>`), «פעולה על כמה משימות» (tick rows → למי / מועד / עדיפות / עמודה / טופל / ביטול — each task through its own
 * checks, the refused ones listed), «המייל היומי שלי» (the user's own switch while the module sends it). Each part only while it is on in the
 * module's settings (`features`).
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
    Alert, Autocomplete, Box, Button, ButtonBase, Checkbox, CircularProgress, FormControlLabel, InputAdornment, Menu, MenuItem, Paper, Switch, Tab, Tabs, TextField, Typography,
} from '@mui/material';
import { Add as AddIcon, DoneAll as DoneAllIcon, ExpandMore as ExpandIcon, Search as SearchIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcDueMode, SvcTask, SvcTaskList, SvcTaskPrefs, SvcTaskScope, SvcTaskStatus } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { PeekLayout } from '../components/ServiceCalls/SvcTicketPeek';
import { TaskFormDialog, TaskTree } from '../components/ServiceCalls/SvcTaskParts';
import { BoardSeg } from '../components/ServiceCalls/SvcBoardUi';
import { BOARD } from '../components/ServiceCalls/svcBoards';
import { taskPeople } from '../components/ServiceCalls/svcTasks';
import { DuePicker } from '../components/ServiceCalls/SvcTaskUi';
import { TaskDetailDialog } from '../components/ServiceCalls/SvcTaskDetail';
import { TaskBoard } from '../components/ServiceCalls/SvcTaskBoard';
import { TaskRecurringView } from '../components/ServiceCalls/SvcTaskRecurring';
import { TaskReportView } from '../components/ServiceCalls/SvcTaskReport';
import { SvcActionDialog } from '../components/ServiceCalls/SvcActionDialog';
import { localInput } from '../components/ServiceCalls/svcTicketUtil';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

const SCOPES: { key: SvcTaskScope; label: string; full?: boolean; dot?: string }[] = [
    { key: 'mine', label: 'שלי', dot: '#0277BD' }, { key: 'open', label: 'כל הפתוחות', full: true, dot: '#4FC3F7' }, { key: 'nobody', label: 'בלי אחראי', full: true, dot: '#FFB300' },
    { key: 'created', label: 'שיצרתי', dot: '#7E57C2' }, { key: 'late', label: 'באיחור', full: true, dot: '#D32F2F' }, { key: 'archive', label: 'ארכיון', dot: '#B0BEC5' },
];

type View = 'list' | 'board' | 'recurring' | 'report';
const BULK: { key: string; label: string }[] = [
    { key: 'assign', label: 'למי…' }, { key: 'due', label: 'מועד…' }, { key: 'priority', label: 'עדיפות…' }, { key: 'status', label: 'עמודה…' },
    { key: 'resolve', label: 'טופל' }, { key: 'cancel', label: 'ביטול' },
];

/** «פעולה על כמה משימות»: one action for the ticked tasks — each through its own checks; the refused ones are listed */
const BulkDialog: React.FC<{ action: string; ids: number[]; statuses: Record<SvcTaskStatus, string>; people: { id: string; name: string }[];
    onClose: () => void; onDone: () => void }> = ({ action, ids, statuses, people, onClose, onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [value, setValue] = useState(action === 'priority' ? 'high' : action === 'status' ? 'doing' : action === 'due' ? localInput(new Date(Date.now() + 86400_000)) : '');
    const [note, setNote] = useState('');
    const [mode, setMode] = useState<SvcDueMode>('by');
    const [busy, setBusy] = useState(false);
    const [refused, setRefused] = useState<{ id: number; title: string; why: string }[] | null>(null);
    const label = BULK.find(b => b.key === action)?.label.replace('…', '') || action;
    const go = async () => {
        setBusy(true);
        try {
            const r = await api.svcTaskBulk({ ids, action, value: action === 'due' ? (value ? new Date(value).toISOString() : null) : value || null, note, mode: action === 'due' && value ? mode : 'by' });
            enqueueSnackbar(`בוצע ל-${r.done.length} משימות${r.refused.length ? `, ${r.refused.length} לא` : ''}`, { variant: r.refused.length ? 'warning' : 'success' });
            if (r.refused.length) setRefused(r.refused); else onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    if (refused) return (
        <SvcActionDialog open title="לא בוצע לכל המשימות" confirm="סגירה" onClose={onDone} onConfirm={onDone} testid="svc-task-bulk-refused">
            {refused.map(r => <Typography key={r.id} sx={{ fontSize: 13.5 }}>«{r.title}» — {r.why}</Typography>)}
        </SvcActionDialog>
    );
    return (
        <SvcActionDialog open title={`${label} — ${ids.length} משימות`} confirm={label} busy={busy} onClose={onClose} onConfirm={go} testid="svc-task-bulk-dialog"
            tone={action === 'resolve' ? 'success' : 'primary'} description="כל משימה עוברת את הבדיקות שלה — מי שאין לו הרשאה למשימה מסוימת, היא תופיע ברשימת «לא בוצע».">
            {action === 'assign' && <Autocomplete size="small" options={people} getOptionLabel={p => p.name} value={people.find(p => p.id === value) || null}
                onChange={(_, v) => setValue(v?.id || '')} renderInput={p => <TextField {...p} label="למי (ריק — בלי אחראי)" />} />}
            {action === 'due' && <DuePicker value={value} mode={mode} onChange={(v, m) => { setValue(v); setMode(m); }} testid="svc-task-bulk-due" />}
            {action === 'priority' && <TextField select size="small" label="עדיפות" value={value} onChange={e => setValue(e.target.value)}>
                <MenuItem value="normal">רגילה</MenuItem><MenuItem value="high">גבוהה</MenuItem></TextField>}
            {action === 'status' && <TextField select size="small" label="עמודה" value={value} onChange={e => setValue(e.target.value)}>
                {(Object.entries(statuses) as [SvcTaskStatus, string][]).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}</TextField>}
            {(action === 'resolve' || action === 'cancel') && <TextField size="small" label={action === 'resolve' ? 'מה נעשה (לא חובה)' : 'למה (לא חובה)'} value={note} onChange={e => setNote(e.target.value)} />}
            {action === 'resolve' && <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>כאן לא נסגרות קריאות — סגירת קריאה עם המשימה רק מ«טופל» של משימה אחת.</Typography>}
        </SvcActionDialog>
    );
};

/** the open tasks by when: late / today / later / no date (the server's order — priority first — inside each group) */
const GROUPS: { key: string; label: string; test: (k: SvcTask, end: number) => boolean; tone?: string }[] = [
    { key: 'late', label: 'באיחור', test: k => k.late, tone: SVC.bad },
    { key: 'today', label: 'להיום', test: (k, end) => !!k.due_at && new Date(k.due_at).getTime() <= end },
    { key: 'later', label: 'בהמשך', test: k => !!k.due_at },
    { key: 'none', label: 'בלי מועד', test: () => true },
];
const groupOf = (items: SvcTask[]) => {
    const end = new Date(); end.setHours(23, 59, 59, 999);
    const out = GROUPS.map(g => ({ ...g, items: [] as SvcTask[] }));
    items.forEach(k => { out.find(g => g.test(k, end.getTime()))!.items.push(k); });
    return out.filter(g => g.items.length);
};

/** «סוג: הכול ⌄» / «של: כולם ⌄» — a compact dropdown button (blue border while set) */
const FilterButton: React.FC<{ label: string; value: string; options: { key: string; label: string }[]; all: string; onChange: (v: string) => void; testid: string }> = (
    { label, value, options, all, onChange, testid }) => {
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const cur = options.find(o => o.key === value);
    return (
        <>
            <ButtonBase onClick={e => setAnchor(e.currentTarget)} data-testid={testid} data-value={value} aria-haspopup="menu"
                sx={{ height: 36, px: 1.25, gap: 0.5, borderRadius: '8px', border: '1px solid', borderColor: value ? '#4FC3F7' : '#CFD8DC', bgcolor: value ? SVC.sky : '#fff',
                    fontSize: 13.5, color: BOARD.ink, whiteSpace: 'nowrap', maxWidth: 240 }}>
                <Box component="span" sx={{ color: SVC.hint }}>{label}:</Box>
                <Box component="span" sx={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis' }}>{cur ? cur.label : all}</Box>
                <ExpandIcon sx={{ fontSize: 18, color: SVC.hint }} />
            </ButtonBase>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} slotProps={{ paper: { sx: { maxHeight: 380, borderRadius: '10px' } } }}>
                <MenuItem selected={!value} onClick={() => { onChange(''); setAnchor(null); }}>{all}</MenuItem>
                {options.map(o => <MenuItem key={o.key} selected={o.key === value} onClick={() => { onChange(o.key); setAnchor(null); }} data-testid={`${testid}-option`}>{o.label}</MenuItem>)}
            </Menu>
        </>
    );
};

const ServiceCallsTasksPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [params, setParams] = useSearchParams();
    const scope = (params.get('scope') as SvcTaskScope) || 'mine';
    const peek = params.get('t');
    const openId = Number(params.get('open')) || null;
    const view = (params.get('view') as View) || 'list';
    const [picked, setPicked] = useState<number[]>([]);
    const [bulk, setBulk] = useState('');
    const [prefs, setPrefs] = useState<SvcTaskPrefs | null>(null);
    const [kind, setKind] = useState('');
    const [who, setWho] = useState('');
    const [q, setQ] = useState('');
    const [query, setQuery] = useState('');
    const [data, setData] = useState<SvcTaskList | null>(null);
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [err, setErr] = useState('');
    const [form, setForm] = useState(false);
    useEffect(() => { const h = window.setTimeout(() => setQuery(q.trim()), 350); return () => window.clearTimeout(h); }, [q]);
    const load = useCallback(() => {
        api.svcTasks({ scope, kind: kind || undefined, assignee: who || undefined, q: query || undefined })
            .then(d => { setData(d); setErr(''); }).catch(e => setErr(apiErrorText(e, 'לא ניתן לטעון את המשימות')));
    }, [scope, kind, who, query]);
    useEffect(() => { load(); const h = window.setInterval(() => { if (!document.hidden) load(); }, 30000); return () => window.clearInterval(h); }, [load]);
    useEffect(() => { if (data?.full && !people.length) taskPeople().then(setPeople).catch(() => undefined); }, [data?.full, people.length]);
    useEffect(() => { api.svcTaskPrefs().then(setPrefs).catch(() => setPrefs(null)); }, []);
    const set = (k: string, v: string | null) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); setParams(p); };
    const changed = (k: SvcTask) => {
        setData(d => d && { ...d, items: d.items.map(x => (x.id === k.id ? { ...k, children: x.children } : x)) });
        window.setTimeout(load, 300);
    };
    const scopes = SCOPES.filter(s => !s.full || data?.full !== false);
    const ft = data?.features;
    const views: { key: View; label: string; on: boolean }[] = [
        { key: 'list', label: 'רשימה', on: true }, { key: 'board', label: 'לוח', on: !!ft?.kanban && !!data?.full },
        { key: 'recurring', label: 'משימות קבועות', on: !!ft?.recurring && !!data?.full }, { key: 'report', label: 'דוחות', on: !!ft?.reports && !!data?.can_report },
    ];
    const cur: View = views.find(v => v.key === view && v.on) ? view : 'list';
    const canBulk = !!ft?.bulk && !!data?.can_create && scope !== 'archive';
    // only the ticked tasks still on the screen (a filter / tab change drops the rest)
    const sel = canBulk && cur === 'list' ? picked.filter(id => data?.items.some(x => x.id === id)) : [];
    const move = async (id: number, st: SvcTaskStatus) => {
        setData(d => d && { ...d, items: d.items.map(x => (x.id === id ? { ...x, status: st } : x)) });
        try { await api.svcTaskEdit(id, { status: st }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההעברה נכשלה'), { variant: 'error' }); }
        load();
    };
    const statuses = data?.statuses || { new: 'חדשה', doing: 'בעבודה', waiting: 'ממתינה' };
    // a sub-task whose main task is on the screen is shown under it (the main task carries its `children`)
    const shown = new Set((data?.items || []).map(x => x.id));
    const top = (data?.items || []).filter(x => !(x.parent_id && shown.has(x.parent_id) && data?.items.find(p => p.id === x.parent_id)?.children?.length));
    const groups = scope === 'archive' ? [{ key: 'all', label: '', items: top, tone: undefined }] : groupOf(top);
    const anyFilter = !!(q || kind || who);
    const row = (k: SvcTask) => (
        <TaskTree key={k.id} k={k} closeCodes={data!.close_codes} onChanged={changed} onSubAdded={load} selected={k.id === openId || (!!peek && k.ticket?.docno === peek)}
            onOpenTicket={data!.full ? d => set('t', d) : undefined} onOpen={id => set('open', String(id))} features={ft} waitLabel={statuses.waiting}
            statusLabel={ft?.kanban && data!.full ? statuses[k.status] : undefined}
            checked={sel.includes(k.id)} onCheck={canBulk ? v => setPicked(p => (v ? [...p, k.id] : p.filter(x => x !== k.id))) : undefined} />
    );
    const body = (
        <Paper variant="outlined" sx={{ ...cardSx, overflow: 'clip' }}>
            <Tabs value={scopes.some(s => s.key === scope) ? scope : 'mine'} onChange={(_, v) => set('scope', v === 'mine' ? null : v)} variant="scrollable" allowScrollButtonsMobile
                sx={{ minHeight: 44, px: 1, borderBottom: 1, borderColor: SVC.border, '& .MuiTab-root': { minHeight: 44, px: 1.5, fontSize: 13.5, color: 'text.secondary' },
                    '& .Mui-selected': { color: 'primary.dark', fontWeight: 600 } }}>
                {scopes.map(s => <Tab key={s.key} value={s.key} data-testid={`svc-tasks-tab-${s.key}`} label={<Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center' }}>
                    {s.dot && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: s.dot }} />}
                    {s.label}
                    {s.key !== 'archive' && data?.counts?.[s.key] != null && <Typography component="span" sx={{ fontSize: 12, color: s.key === 'late' && data.counts[s.key] ? SVC.bad : SVC.hint,
                        fontWeight: s.key === 'late' && data.counts[s.key] ? 600 : 400 }}>{data.counts[s.key]}</Typography>}
                </Box>} />)}
            </Tabs>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', p: 1.5 }}>
                <TextField size="small" placeholder="חיפוש: כותרת, תיאור, מספר קריאה, לקוח" value={q} onChange={e => setQ(e.target.value)}
                    sx={{ flex: 1, minWidth: 220, maxWidth: 420, '& .MuiInputBase-root': { height: 36 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'svc-tasks-search' }} />
                <FilterButton label="סוג" value={kind} all="הכול" onChange={setKind} testid="svc-tasks-kind"
                    options={Object.entries(data?.kinds || {}).map(([k, l]) => ({ key: k, label: l }))} />
                {data?.full && <FilterButton label="של" value={who} all="כולם" onChange={setWho} testid="svc-tasks-who"
                    options={people.map(p => ({ key: p.id, label: p.name }))} />}
                {anyFilter && <Button size="small" color="inherit" onClick={() => { setQ(''); setKind(''); setWho(''); }}>ניקוי</Button>}
                <Box sx={{ flex: 1 }} />
                {canBulk && cur === 'list' && !!data?.items.length && <FormControlLabel sx={{ m: 0 }} label={<Typography sx={{ fontSize: 12.5, color: BOARD.sub }}>בחירת הכול</Typography>}
                    control={<Checkbox size="small" data-testid="svc-task-check-all" checked={sel.length > 0 && sel.length === data.items.length}
                        indeterminate={sel.length > 0 && sel.length < data.items.length} onChange={e => setPicked(e.target.checked ? data.items.map(x => x.id) : [])} />} />}
            </Box>
            {err && <Alert severity="error" sx={{ m: 2 }}>{err}</Alert>}
            {!data && !err && <Box textAlign="center" py={6}><CircularProgress /></Box>}
            {data && !data.items.length && <Box sx={{ py: 6, textAlign: 'center', borderTop: 1, borderColor: SVC.border }} data-testid="svc-tasks-empty">
                <DoneAllIcon sx={{ fontSize: 40, color: '#B3E5FC' }} />
                <Typography sx={{ color: 'text.secondary', mt: 0.5 }}>
                    {anyFilter ? 'אין משימות שמתאימות לסינון.' : scope === 'mine' ? 'אין לך משימות פתוחות.' : scope === 'archive' ? 'הארכיון ריק.' : 'אין משימות.'}</Typography>
            </Box>}
            {sel.length > 0 && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center', px: 1.5, py: 0.75, mx: 1.5, mb: 1, borderRadius: '10px', bgcolor: SVC.sky,
                border: 1, borderColor: '#B3E5FC' }} data-testid="svc-task-bulk-bar">
                <Typography sx={{ fontSize: 13.5, fontWeight: 600, color: '#0277BD' }}>{sel.length} נבחרו</Typography>
                {BULK.filter(b => b.key !== 'status' || ft?.kanban).map(b => <Button key={b.key} size="small" variant={b.key === 'assign' ? 'contained' : 'outlined'} onClick={() => setBulk(b.key)}
                    data-testid={`svc-task-bulk-${b.key}`}>{b.label}</Button>)}
                <Box sx={{ flex: 1 }} />
                <Button size="small" color="inherit" onClick={() => setPicked([])}>ביטול בחירה</Button>
            </Box>}
            {cur === 'board' && data && <TaskBoard items={top} statuses={statuses} onMove={move} onOpen={id => set('open', String(id))} onChanged={changed} selected={openId}
                onOpenTicket={data.full ? d => set('t', d) : undefined} />}
            {cur === 'list' && data && data.items.length > 0 && <Box data-testid="svc-tasks-list" sx={{ borderTop: 1, borderColor: SVC.border }}>
                {groups.map(g => (
                    <Box key={g.key} data-testid={`svc-tasks-group-${g.key}`}>
                        {g.label && <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.5, py: 0.75, bgcolor: SVC.elevated, borderBottom: 1, borderTop: 1, borderColor: SVC.rowLine,
                            position: 'sticky', top: 0, zIndex: 2 }}>
                            <Typography sx={{ fontSize: 12.5, fontWeight: 700, color: g.tone || BOARD.sub }}>{g.label}</Typography>
                            <Typography sx={{ fontSize: 12, color: SVC.hint }}>{g.items.length}</Typography>
                        </Box>}
                        {g.items.map((k, i) => <Box key={k.id} sx={{ borderTop: i ? 1 : 0, borderColor: SVC.rowLine }}>{row(k)}</Box>)}
                    </Box>
                ))}
            </Box>}
            {data && data.items.length >= data.limit && <Typography sx={{ p: 1.5, fontSize: 12.5, color: 'text.secondary' }}>מוצגות {data.limit} הראשונות — אפשר לצמצם בחיפוש או בסוג.</Typography>}
            {data && cur === 'list' && <Typography sx={{ px: 2, py: 1.25, fontSize: 12, color: SVC.hint, borderTop: 1, borderColor: SVC.rowLine }}>
                מתעדכן לבד כל חצי דקה · משימה לא נמחקת — «טופל» ו«ביטול» מעבירים לארכיון</Typography>}
        </Paper>
    );
    const digestSwitch = prefs?.digest_on && prefs.email ? (
        <FormControlLabel sx={{ m: 0 }} label={<Typography sx={{ fontSize: 13 }}>המייל היומי שלי ({String(prefs.digest_hour).padStart(2, '0')}:00)</Typography>}
            control={<Switch size="small" checked={prefs.digest} data-testid="svc-task-digest-mine"
                onChange={async e => { try { setPrefs(await api.svcTaskPrefsSet(e.target.checked)); } catch (er) { enqueueSnackbar(apiErrorText(er, 'השמירה נכשלה'), { variant: 'error' }); } }} />} />
    ) : null;
    const on = views.filter(v => v.on);
    const toolbar = (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', mb: 2 }}>
            {on.length > 1 && <BoardSeg tabs={on.map(v => ({ key: v.key, label: v.label }))} value={cur} onChange={v => set('view', v === 'list' ? null : v)}
                testid="svc-tasks-views" prefix="svc-tasks-view" />}
            <Box sx={{ flex: 1 }} />
            {digestSwitch}
        </Box>
    );
    const main = cur === 'recurring' ? <TaskRecurringView /> : cur === 'report' ? <TaskReportView /> : body;
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-tasks-page">
            {data?.full !== false && <SvcModuleNav actions={data?.can_create ? <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => setForm(true)}
                data-testid="svc-task-new">משימה חדשה</Button> : undefined} />}
            {data?.full === false && <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 2 }}>
                <Typography component="h1" sx={{ fontSize: 22, fontWeight: 700, flex: 1 }}>המשימות שלי</Typography></Box>}
            {toolbar}
            {data?.full ? <PeekLayout docno={peek} onClose={() => set('t', null)} onChanged={load}>{main}</PeekLayout> : main}
            {form && <TaskFormDialog checklists={ft?.checklists !== false} templates={ft?.templates !== false} subtasks={ft?.subtasks !== false} onClose={() => setForm(false)} onSaved={() => { setForm(false); load(); }} />}
            {openId && <TaskDetailDialog id={openId} closeCodes={data?.close_codes || {}} statuses={ft?.kanban ? statuses : undefined} onClose={() => set('open', null)}
                onChanged={changed} onOpenTask={id => set('open', String(id))}
                onOpenTicket={data?.full ? d => { const p = new URLSearchParams(params); p.delete('open'); p.set('t', d); setParams(p); } : undefined} />}
            {bulk && <BulkDialog action={bulk} ids={sel} statuses={statuses} people={people} onClose={() => setBulk('')}
                onDone={() => { setBulk(''); setPicked([]); load(); }} />}
        </Box>
    );
};

export default ServiceCallsTasksPage;
