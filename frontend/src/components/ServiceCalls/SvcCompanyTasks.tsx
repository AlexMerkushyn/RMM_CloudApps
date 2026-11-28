/**
 * «תיק לקוח» → «קריאות שירות» → «משימות» (owner 2026-11-28, 2nd round; backend GET /service-calls/tasks/company/{id} —
 * portfolio.service_calls or service_calls.work, the module's switch «משימות בתיק לקוח»): the company's open tasks (of its tickets, made
 * for it, and the other modules' problems) and the last archived ones; «משימה חדשה לחברה» for who works on tickets.
 * Nothing shows when the part is off or there is no right.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Box, Button, Collapse, Paper, Typography } from '@mui/material';
import { Add as AddIcon, ExpandMore as MoreIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { SvcCompanyTasks } from '../../types/serviceCalls';
import { TaskFormDialog, TaskRow, TaskTree } from './SvcTaskParts';
import { TaskDetailDialog } from './SvcTaskDetail';
import { SVC } from './svcStyle';

export const CompanyTasks: React.FC<{ companyId: string }> = ({ companyId }) => {
    const [d, setD] = useState<SvcCompanyTasks | null>(null);
    const [off, setOff] = useState(false);
    const [arch, setArch] = useState(false);
    const [form, setForm] = useState(false);
    const [open, setOpen] = useState<number | null>(null);
    const load = useCallback(() => {
        api.svcCompanyTasks(companyId).then(x => { setD(x); setOff(false); }).catch(() => setOff(true));
    }, [companyId]);
    useEffect(() => { load(); }, [load]);
    if (off || !d) return null;
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, mb: 2 }} data-testid="svc-company-tasks">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, p: 1.5 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>משימות ({d.open.length} פתוחות)</Typography>
                {d.can_create && <Button size="small" variant="outlined" startIcon={<AddIcon />} onClick={() => setForm(true)} data-testid="svc-company-task-new">משימה חדשה לחברה</Button>}
            </Box>
            {d.open.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ px: 1.5, pb: 1.5 }}>אין משימות פתוחות.</Typography>}
            {d.open.filter(k => !(k.parent_id && d.open.find(p => p.id === k.parent_id)?.children?.length)).map(k => <Box key={k.id} sx={{ borderTop: 1, borderColor: SVC.rowLine }}>
                <TaskTree k={k} closeCodes={d.close_codes} onChanged={load} onSubAdded={load} onOpen={setOpen} />
            </Box>)}
            {d.archive.length > 0 && <>
                <Button size="small" color="inherit" onClick={() => setArch(!arch)} endIcon={<MoreIcon sx={{ transform: arch ? 'rotate(180deg)' : 'none' }} />}
                    sx={{ m: 1 }} data-testid="svc-company-tasks-archive">ארכיון ({d.archive.length})</Button>
                <Collapse in={arch}>
                    {d.archive.map(k => <Box key={k.id} sx={{ borderTop: 1, borderColor: SVC.rowLine }}>
                        <TaskRow k={k} closeCodes={d.close_codes} onChanged={load} onOpen={setOpen} />
                    </Box>)}
                </Collapse>
            </>}
            {form && <TaskFormDialog companyId={companyId} onClose={() => setForm(false)} onSaved={() => { setForm(false); load(); }} />}
            {open && <TaskDetailDialog id={open} closeCodes={d.close_codes} onClose={() => setOpen(null)} onChanged={load} onOpenTask={setOpen} />}
        </Paper>
    );
};
