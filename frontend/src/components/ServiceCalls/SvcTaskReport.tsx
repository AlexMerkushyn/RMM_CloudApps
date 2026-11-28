/**
 * «דוחות» of «משימות» (owner 2026-11-28; backend services/service_calls/task_reports.py, routers/service_calls_tasks.py `/report` —
 * `service_calls.reports` or the manager of the day): for the chosen period — how many tasks were made / handled, on time, the average
 * time to «טופל», what is open and late now; by whose they are and by kind. Read only, from the portal's own tasks.
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, CircularProgress, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material';
import { api } from '../../api/client';
import type { SvcTaskReport } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { SVC, cardSx } from './svcStyle';

const PERIODS: Record<number, string> = { 7: 'שבוע', 30: '30 יום', 90: 'רבעון', 365: 'שנה' };
const DEFAULT_DAYS = 30;

/** a number of the report: LTR inside the RTL table, «—» when there is none */
const Num: React.FC<{ v: number | null | undefined; suffix?: string; bad?: boolean }> = ({ v, suffix = '', bad }) => (
    <Box component="span" sx={{ color: bad && v ? SVC.bad : undefined, fontWeight: bad && v ? 600 : undefined }}>
        {v === null || v === undefined ? '—' : <bdi dir="ltr">{v}{suffix}</bdi>}
    </Box>
);

const Tile: React.FC<{ label: string; v: number | null; suffix?: string; bad?: boolean; testid: string }> = ({ label, v, suffix, bad, testid }) => (
    <Paper variant="outlined" sx={{ ...cardSx, px: 2, py: 1.25, minWidth: 130, flex: '1 1 130px', borderColor: bad && v ? SVC.bad : SVC.border }} data-testid={testid}>
        <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{label}</Typography>
        <Typography sx={{ fontSize: 22, fontWeight: 700, color: bad && v ? SVC.bad : 'text.primary' }}>
            {v === null ? '—' : <bdi dir="ltr">{v}{suffix}</bdi>}
        </Typography>
    </Paper>
);

const headSx = { fontWeight: 600, whiteSpace: 'nowrap', bgcolor: SVC.elevated } as const;

export const TaskReportView: React.FC = () => {
    const [days, setDays] = useState(DEFAULT_DAYS);
    // the answer is kept with the period it is for — a different period = still loading (no setState inside the effect)
    const [res, setRes] = useState<{ days: number; data?: SvcTaskReport; err?: string } | null>(null);
    useEffect(() => {
        let live = true;
        api.svcTaskReport(days)
            .then(data => { if (live) setRes({ days, data }); })
            .catch(e => { if (live) setRes({ days, err: apiErrorText(e, 'לא ניתן לטעון את הדוח') }); });
        return () => { live = false; };
    }, [days]);
    const current = res && res.days === days ? res : null;
    const data = current?.data;
    const options = data?.options?.length ? data.options : Object.keys(PERIODS).map(Number);
    return (
        <Box data-testid="svc-task-report">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5, flexWrap: 'wrap' }}>
                <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>תקופה</Typography>
                <ToggleButtonGroup size="small" exclusive value={days} onChange={(_, v: number | null) => { if (v) setDays(v); }} aria-label="תקופה"
                    data-testid="svc-task-report-days">
                    {options.map(d => <ToggleButton key={d} value={d} sx={{ px: 1.5, py: 0.25 }} data-testid={`svc-task-report-days-${d}`}>{PERIODS[d] || `${d} יום`}</ToggleButton>)}
                </ToggleButtonGroup>
            </Box>
            {current?.err && <Alert severity="error">{current.err}</Alert>}
            {!current && <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><CircularProgress /></Box>}
            {data && <>
                <Box sx={{ display: 'flex', gap: 1.25, flexWrap: 'wrap', mb: 2 }} data-testid="svc-task-report-total">
                    <Tile label="נוצרו" v={data.total.made} testid="svc-task-report-made" />
                    <Tile label="טופלו" v={data.total.done} testid="svc-task-report-done" />
                    <Tile label="בזמן" v={data.total.on_time_pct} suffix="%" testid="svc-task-report-ontime" />
                    <Tile label="זמן ממוצע לטיפול" v={data.total.avg_hours} suffix="h" testid="svc-task-report-avg" />
                    <Tile label="פתוחות" v={data.total.open} testid="svc-task-report-open" />
                    <Tile label="באיחור עכשיו" v={data.total.late} bad testid="svc-task-report-late" />
                </Box>
                <Typography sx={{ fontSize: 15, fontWeight: 600, mb: 0.75 }}>לפי אחראי</Typography>
                <TableContainer component={Paper} variant="outlined" sx={{ ...cardSx, mb: 2 }}>
                    <Table size="small" data-testid="svc-task-report-people">
                        <TableHead><TableRow>
                            <TableCell sx={headSx}>אחראי</TableCell><TableCell sx={headSx}>פתוחות</TableCell><TableCell sx={headSx}>באיחור</TableCell>
                            <TableCell sx={headSx}>טופלו</TableCell><TableCell sx={headSx}>בזמן</TableCell><TableCell sx={headSx}>זמן ממוצע</TableCell>
                            <TableCell sx={headSx}>בוטלו</TableCell><TableCell sx={headSx}>אוטומטיות</TableCell>
                        </TableRow></TableHead>
                        <TableBody>
                            {data.people.length === 0 && <TableRow><TableCell colSpan={8} sx={{ color: 'text.secondary' }}>אין משימות בתקופה הזאת.</TableCell></TableRow>}
                            {data.people.map(p => (
                                <TableRow key={p.id || '-'} hover>
                                    <TableCell sx={{ fontWeight: 600 }}>{p.name}</TableCell>
                                    <TableCell><Num v={p.open} /></TableCell><TableCell><Num v={p.late} bad /></TableCell>
                                    <TableCell><Num v={p.done} /></TableCell><TableCell><Num v={p.on_time_pct} suffix="%" /></TableCell>
                                    <TableCell><Num v={p.avg_hours} suffix="h" /></TableCell><TableCell><Num v={p.cancelled} /></TableCell>
                                    <TableCell><Num v={p.auto} /></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
                <Typography sx={{ fontSize: 15, fontWeight: 600, mb: 0.75 }}>לפי סוג</Typography>
                <TableContainer component={Paper} variant="outlined" sx={{ ...cardSx, mb: 1.5 }}>
                    <Table size="small" data-testid="svc-task-report-kinds">
                        <TableHead><TableRow>
                            <TableCell sx={headSx}>סוג</TableCell><TableCell sx={headSx}>נוצרו</TableCell><TableCell sx={headSx}>טופלו</TableCell>
                            <TableCell sx={headSx}>אוטומטיות</TableCell><TableCell sx={headSx}>בוטלו</TableCell><TableCell sx={headSx}>פתוחות</TableCell>
                            <TableCell sx={headSx}>באיחור</TableCell>
                        </TableRow></TableHead>
                        <TableBody>
                            {data.kinds.length === 0 && <TableRow><TableCell colSpan={7} sx={{ color: 'text.secondary' }}>אין משימות בתקופה הזאת.</TableCell></TableRow>}
                            {data.kinds.map(k => (
                                <TableRow key={k.kind} hover>
                                    <TableCell sx={{ fontWeight: 600 }}>{k.label}</TableCell>
                                    <TableCell><Num v={k.made} /></TableCell><TableCell><Num v={k.done} /></TableCell>
                                    <TableCell><Num v={k.auto} /></TableCell><TableCell><Num v={k.cancelled} /></TableCell>
                                    <TableCell><Num v={k.open} /></TableCell><TableCell><Num v={k.late} bad /></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            </>}
            <Typography sx={{ fontSize: 12, color: SVC.hint }}>
                מהמשימות בפורטל בלבד. «בזמן» — טופלה לפני המועד שלה (או בלי מועד); «זמן ממוצע» — מהיצירה עד «טופל».
            </Typography>
        </Box>
    );
};
