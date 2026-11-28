/**
 * «משימות» — every task of the portal (owner 2026-11-28; backend services/service_calls/tasks.py, routers/service_calls_tasks.py):
 * the tabs «שלי» / «כל הפתוחות» / «בלי אחראי» / «שיצרתי» / «באיחור» / «ארכיון» with counts, a kind filter, «של» (whose — for who works
 * on tickets), a search; «משימה חדשה» — for any user of the portal. What comes by itself: «ממתינה» with its description, the late records
 * of «יציאות, מעבדה והצעות» and the important notifications (the module's settings → «משימות»). A ticket number opens the ticket's
 * side panel (`?t=`); `?open=<id>` (the bell) marks that task. Who has no «קריאות שירות» right sees only his tasks and the ones he made.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, InputAdornment, MenuItem, Paper, Tab, Tabs, TextField, Typography } from '@mui/material';
import { Add as AddIcon, Search as SearchIcon } from '@mui/icons-material';
import { api } from '../api/client';
import type { SvcTask, SvcTaskList, SvcTaskScope } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';
import { PeekLayout } from '../components/ServiceCalls/SvcTicketPeek';
import { TaskFormDialog, TaskRow } from '../components/ServiceCalls/SvcTaskParts';
import { SVC, cardSx } from '../components/ServiceCalls/svcStyle';

const SCOPES: { key: SvcTaskScope; label: string; full?: boolean }[] = [
    { key: 'mine', label: 'שלי' }, { key: 'open', label: 'כל הפתוחות', full: true }, { key: 'nobody', label: 'בלי אחראי', full: true },
    { key: 'created', label: 'שיצרתי' }, { key: 'late', label: 'באיחור', full: true }, { key: 'archive', label: 'ארכיון' },
];

const ServiceCallsTasksPage: React.FC = () => {
    const [params, setParams] = useSearchParams();
    const scope = (params.get('scope') as SvcTaskScope) || 'mine';
    const peek = params.get('t');
    const openId = Number(params.get('open')) || null;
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
    useEffect(() => { if (data?.full && !people.length) api.svcTaskPeople().then(setPeople).catch(() => undefined); }, [data?.full, people.length]);
    const set = (k: string, v: string | null) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); setParams(p); };
    const changed = (k: SvcTask) => {
        setData(d => d && { ...d, items: d.items.map(x => (x.id === k.id ? k : x)) });
        window.setTimeout(load, 300);
    };
    const scopes = SCOPES.filter(s => !s.full || data?.full !== false);
    const body = (
        <Paper variant="outlined" sx={{ ...cardSx, overflow: 'hidden' }}>
            <Tabs value={scopes.some(s => s.key === scope) ? scope : 'mine'} onChange={(_, v) => set('scope', v === 'mine' ? null : v)} variant="scrollable" allowScrollButtonsMobile
                sx={{ px: 1, borderBottom: 1, borderColor: SVC.border, '& .MuiTab-root': { minHeight: 46, fontSize: 14 } }}>
                {scopes.map(s => <Tab key={s.key} value={s.key} data-testid={`svc-tasks-tab-${s.key}`}
                    label={`${s.label}${s.key !== 'archive' && data?.counts?.[s.key] != null ? ` (${data.counts[s.key]})` : ''}`} />)}
            </Tabs>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', px: 2, py: 1.5, borderBottom: 1, borderColor: SVC.rowLine }}>
                <TextField size="small" placeholder="חיפוש: כותרת, תיאור, מספר קריאה, לקוח" value={q} onChange={e => setQ(e.target.value)} sx={{ minWidth: 280, flex: 1, maxWidth: 420 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'svc-tasks-search' }} />
                <TextField select size="small" label="סוג" value={kind} onChange={e => setKind(e.target.value)} sx={{ minWidth: 190 }} inputProps={{ 'data-testid': 'svc-tasks-kind' }}>
                    <MenuItem value="">הכול</MenuItem>
                    {Object.entries(data?.kinds || {}).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                </TextField>
                {data?.full && <TextField select size="small" label="של" value={who} onChange={e => setWho(e.target.value)} sx={{ minWidth: 170 }}>
                    <MenuItem value="">כולם</MenuItem>
                    {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                </TextField>}
            </Box>
            {err && <Alert severity="error" sx={{ m: 2 }}>{err}</Alert>}
            {!data && !err && <Box textAlign="center" py={6}><CircularProgress /></Box>}
            {data && !data.items.length && <Typography sx={{ p: 3, color: 'text.secondary', textAlign: 'center' }} data-testid="svc-tasks-empty">
                {scope === 'mine' ? 'אין לך משימות פתוחות.' : scope === 'archive' ? 'הארכיון ריק.' : 'אין משימות.'}</Typography>}
            <Box data-testid="svc-tasks-list">
                {data?.items.map((k, i) => (
                    <Box key={k.id} sx={{ borderTop: i ? 1 : 0, borderColor: SVC.rowLine }}>
                        <TaskRow k={k} closeCodes={data.close_codes} onChanged={changed} selected={k.id === openId || (!!peek && k.ticket?.docno === peek)}
                            onOpenTicket={data.full ? d => set('t', d) : undefined} />
                    </Box>
                ))}
            </Box>
            {data && data.items.length >= data.limit && <Typography sx={{ p: 1.5, fontSize: 12.5, color: 'text.secondary' }}>מוצגות {data.limit} הראשונות — אפשר לצמצם בחיפוש או בסוג.</Typography>}
        </Paper>
    );
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-tasks-page">
            {data?.full !== false && <SvcModuleNav actions={data?.can_create ? <Button variant="contained" startIcon={<AddIcon />} onClick={() => setForm(true)} data-testid="svc-task-new">משימה חדשה</Button> : undefined} />}
            {data?.full === false && <Typography component="h1" sx={{ fontSize: 22, fontWeight: 700, mb: 2 }}>המשימות שלי</Typography>}
            {data?.full ? <PeekLayout docno={peek} onClose={() => set('t', null)} onChanged={load}>{body}</PeekLayout> : body}
            {form && <TaskFormDialog onClose={() => setForm(false)} onSaved={() => { setForm(false); load(); }} />}
        </Box>
    );
};

export default ServiceCallsTasksPage;
