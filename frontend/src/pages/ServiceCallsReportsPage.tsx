/**
 * «דוחות» of «קריאות שירות» (CONCEPT.md §14, stage 3c) — permission service_calls.reports. Every number comes from the server
 * (services/service_calls/reports.py, our copy only) and opens the tickets behind it (the same definition); CSV export of the
 * tickets and of the worked time (cells made safe on the server, contacts only for who may see them).
 */
import React, { useEffect, useMemo, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Autocomplete, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Table, TableBody,
    TableCell, TableHead, TableRow, TextField, Typography, useTheme, Tooltip } from '@mui/material';
import { Download as DownloadIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { apiErrorText } from '../utils/passwords';
import type { SvcReport, SvcReportQuery, SvcReportRow } from '../types/serviceCalls';
import { SlaChip } from '../components/ServiceCalls/SvcSla';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';

const ilDate = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jerusalem' }).format(d);
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const hrs = (m: number) => `${(Math.round((m / 60) * 10) / 10).toLocaleString('he-IL')} ש׳`;
const wmin = (m: number | null) => (m == null ? '—' : m < 60 ? `${m} דק׳` : hrs(m));
type Drill = { metric: string; key?: string; title: string };

const Tile: React.FC<{ label: string; value: React.ReactNode; onClick?: () => void; testid?: string; hint?: string }> = ({ label, value, onClick, testid, hint }) => (
    <Tooltip describeChild title={hint ? `${hint}${onClick ? ' — לחיצה מציגה את הקריאות' : ''}` : ''}>
        <Paper variant="outlined" onClick={onClick} data-testid={testid}
            sx={{ p: 1.5, borderRadius: 2, minWidth: 130, flex: '1 1 130px', cursor: onClick ? 'pointer' : 'default', '&:hover': onClick ? { borderColor: 'primary.main' } : {} }}>
            <Typography variant="h5" fontWeight={700}>{value}</Typography>
            <Typography variant="body2" color="text.secondary">{label}</Typography>
        </Paper>
    </Tooltip>
);

const Section: React.FC<{ title: string; children: React.ReactNode; testid?: string; hint?: string }> = ({ title, children, testid, hint }) => (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, flex: '1 1 340px', minWidth: 0 }} data-testid={testid}>
        <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }} title={hint}>{title}</Typography>
        {children}
    </Paper>
);

/** received / closed per day (per week beyond two months): two thin series, a legend, the numbers on hover */
const DayBars: React.FC<{ rows: SvcReport['by_day'] }> = ({ rows }) => {
    const theme = useTheme();
    const [hover, setHover] = useState<number | null>(null);
    const data = useMemo(() => {
        if (rows.length <= 62) return rows.map(r => ({ label: r.day.slice(5).split('-').reverse().join('/'), received: r.received, closed: r.closed }));
        const out: { label: string; received: number; closed: number }[] = [];
        rows.forEach((r, i) => {
            if (i % 7 === 0) out.push({ label: `שבוע ${r.day.slice(5).split('-').reverse().join('/')}`, received: 0, closed: 0 });
            out[out.length - 1].received += r.received;
            out[out.length - 1].closed += r.closed;
        });
        return out;
    }, [rows]);
    const max = Math.max(1, ...data.map(d => Math.max(d.received, d.closed)));
    const H = 160, W = Math.max(320, data.length * 18), slot = W / data.length, bw = Math.max(2, Math.min(10, slot / 2 - 2));
    const colors = { received: theme.palette.primary.main, closed: theme.palette.success.main };
    const h = hover != null ? data[hover] : null;
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 2, mb: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                {(['received', 'closed'] as const).map(k => (
                    <Box key={k} title={k === 'received' ? 'קריאות שנפתחו ב-Priority באותו יום' : 'קריאות שנסגרו באותו יום'} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                        <Box sx={{ width: 10, height: 10, borderRadius: 0.5, bgcolor: colors[k] }} />
                        <Typography variant="caption">{k === 'received' ? 'נפתחו' : 'נסגרו'}</Typography>
                    </Box>
                ))}
                <Typography variant="caption" color="text.secondary" sx={{ ml: 'auto' }}>{h ? `${h.label}: נפתחו ${h.received}, נסגרו ${h.closed}` : ' '}</Typography>
            </Box>
            <Box sx={{ overflowX: 'auto' }}>
                <svg width={W} height={H + 18} role="img" aria-label="נפתחו ונסגרו לפי יום" onMouseLeave={() => setHover(null)} style={{ display: 'block' }}>
                    <line x1={0} x2={W} y1={H} y2={H} stroke={theme.palette.divider} />
                    {data.map((d, i) => {
                        const x = i * slot + slot / 2;
                        const bar = (v: number, dx: number, c: string) => v > 0 && (
                            <rect x={x + dx} y={H - (v / max) * (H - 8)} width={bw} height={(v / max) * (H - 8)} rx={2} fill={c} />
                        );
                        return (
                            <g key={i} onMouseEnter={() => setHover(i)} opacity={hover == null || hover === i ? 1 : 0.55}>
                                <rect x={i * slot} y={0} width={slot} height={H} fill="transparent" />
                                {bar(d.received, -bw - 1, colors.received)}
                                {bar(d.closed, 1, colors.closed)}
                                {(data.length <= 16 || i % Math.ceil(data.length / 12) === 0) &&
                                    <text x={x} y={H + 13} fontSize={10} textAnchor="middle" fill={theme.palette.text.secondary}>{d.label.replace('שבוע ', '')}</text>}
                            </g>
                        );
                    })}
                </svg>
            </Box>
        </Box>
    );
};

const DrillDialog: React.FC<{ drill: Drill | null; q: SvcReportQuery; onClose: () => void }> = ({ drill, q, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<SvcReportRow[] | null>(null);
    const [canOpen, setCanOpen] = useState(false);
    useEffect(() => {
        if (!drill) return undefined;
        let alive = true;
        api.svcReportTickets({ ...q, metric: drill.metric, key: drill.key }).then(r => { if (alive) { setRows(r.rows); setCanOpen(r.can_open); } })
            .catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את הקריאות'), { variant: 'error' }));
        return () => { alive = false; setRows(null); };
    }, [drill, q, enqueueSnackbar]);
    const contacts = (rows || []).some(r => r.contact_name);
    return (
        <Dialog open={!!drill} onClose={onClose} maxWidth="lg" fullWidth>
            <DialogTitle>{drill?.title}{rows ? ` · ${rows.length}` : ''}</DialogTitle>
            <DialogContent data-testid="svc-report-drill">
                {!rows ? <Box textAlign="center" py={4}><CircularProgress /></Box> : rows.length === 0 ? <Typography color="text.secondary">אין קריאות.</Typography> : (
                    <Box sx={{ overflowX: 'auto' }}>
                        <Table size="small">
                            <TableHead><TableRow>
                                <TableCell title="מספר הקריאה ב-Priority">מספר</TableCell><TableCell>לקוח</TableCell><TableCell>נושא</TableCell><TableCell title="המצב בפורטל">מצב</TableCell><TableCell title="מי שהקריאה אצלו בפורטל">אצל</TableCell>
                                <TableCell>נפתחה</TableCell><TableCell>נסגרה</TableCell><TableCell title="היעד הפתוח הגרוע ביותר">SLA</TableCell>{contacts && <TableCell>איש קשר</TableCell>}
                            </TableRow></TableHead>
                            <TableBody>
                                {rows.map(r => (
                                    <TableRow key={r.docno} hover>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{r.vip && <StarIcon color="warning" sx={{ fontSize: 15, verticalAlign: 'middle', mr: 0.5 }} />}
                                            {canOpen ? <RouterLink to={`/service-calls?t=${r.docno}`} title="פתיחת הקריאה בתור"><bdi dir="ltr">{r.docno}</bdi></RouterLink> : <bdi dir="ltr">{r.docno}</bdi>}</TableCell>
                                        <TableCell>{r.company || '—'}</TableCell>
                                        <TableCell>{r.details || '—'}</TableCell>
                                        <TableCell><Chip size="small" variant="outlined" label={r.state_label} /></TableCell>
                                        <TableCell>{r.owner || '—'}</TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(r.started_at)}</TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(r.closed_at)}</TableCell>
                                        <TableCell><SlaChip sla={r.sla} /></TableCell>
                                        {contacts && <TableCell>{r.contact_name || '—'}</TableCell>}
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Box>
                )}
            </DialogContent>
            <DialogActions>
                {drill && <Tooltip describeChild title="הורדת הרשימה הזו כקובץ CSV (נרשם ביומן הפעולות)"><Button startIcon={<DownloadIcon />} onClick={() => api.svcReportExport({ ...q, kind: 'tickets', metric: drill.metric, key: drill.key })
                    .catch(e => enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }))}>ייצוא CSV</Button></Tooltip>}
                {drill && <Tooltip describeChild title="הורדת הרשימה הזו כקובץ Excel (נרשם ביומן הפעולות)"><Button startIcon={<DownloadIcon />} onClick={() => api.svcReportExport({ ...q, kind: 'tickets', metric: drill.metric, key: drill.key, format: 'xlsx' })
                    .catch(e => enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }))}>Excel</Button></Tooltip>}
                <Button onClick={onClose}>סגירה</Button>
            </DialogActions>
        </Dialog>
    );
};

const ServiceCallsReportsPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [from, setFrom] = useState(() => ilDate(new Date(Date.now() - 29 * 86400000)));
    const [to, setTo] = useState(() => ilDate(new Date()));
    const [company, setCompany] = useState<string>('');
    const [owner, setOwner] = useState<string>('');
    const [vip, setVip] = useState(false);
    const [d, setD] = useState<SvcReport | null>(null);
    const [err, setErr] = useState('');
    const [drill, setDrill] = useState<Drill | null>(null);
    const q: SvcReportQuery = useMemo(() => ({ date_from: from, date_to: to, company_id: company || undefined, owner_id: owner || undefined, vip: vip || undefined }), [from, to, company, owner, vip]);
    useEffect(() => {
        let alive = true;
        api.svcReport(q).then(x => { if (alive) { setD(x); setErr(''); } }).catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הדוח')); });
        return () => { alive = false; };
    }, [q]);
    const open = (metric: string, title: string, key?: string) => setDrill({ metric, key, title });
    const exportCsv = (kind: 'tickets' | 'time', format: 'csv' | 'xlsx' = 'csv') => api.svcReportExport({ ...q, kind, metric: 'received', format }).catch(e => enqueueSnackbar(apiErrorText(e, 'הייצוא נכשל'), { variant: 'error' }));
    const pct = (met: number, late: number) => (met + late ? `${Math.round((met * 100) / (met + late))}%` : '—');
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-reports">
            <SvcModuleNav />
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                <Tooltip describeChild title="הורדת הקריאות שנפתחו בתקופה כקובץ CSV (נרשם ביומן הפעולות)"><Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={() => exportCsv('tickets')} data-testid="svc-report-export">קריאות (CSV)</Button></Tooltip>
                <Tooltip describeChild title="הורדת כל רשומות הזמן של התקופה כקובץ CSV (נרשם ביומן הפעולות)"><Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={() => exportCsv('time')}>זמן עבודה (CSV)</Button></Tooltip>
                <Tooltip describeChild title="הורדת הקריאות שנפתחו בתקופה כקובץ Excel (נרשם ביומן הפעולות)"><Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={() => exportCsv('tickets', 'xlsx')} data-testid="svc-report-xlsx">קריאות (Excel)</Button></Tooltip>
                <Tooltip describeChild title="הורדת כל רשומות הזמן של התקופה כקובץ Excel (נרשם ביומן הפעולות)"><Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={() => exportCsv('time', 'xlsx')}>זמן עבודה (Excel)</Button></Tooltip>
            </Box>
            <Paper variant="outlined" sx={{ p: 1.5, mb: 2, borderRadius: 3, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" type="date" label="מתאריך" value={from} onChange={e => e.target.value && setFrom(e.target.value)} InputLabelProps={{ shrink: true }} inputProps={{ 'data-testid': 'svc-report-from' }} />
                <TextField size="small" type="date" label="עד תאריך" value={to} onChange={e => e.target.value && setTo(e.target.value)} InputLabelProps={{ shrink: true }} />
                <Autocomplete size="small" sx={{ minWidth: 220 }} options={d?.choices.companies || []} getOptionLabel={o => o.name}
                    value={(d?.choices.companies || []).find(c => c.id === company) || null} onChange={(_, v) => setCompany(v?.id || '')}
                    renderInput={p => <TextField {...p} label="לקוח" />} />
                <TextField select size="small" label="טכנאי" title="מי שהקריאה אצלו; בזמן עבודה — מי שעבד" value={owner} onChange={e => setOwner(e.target.value)} sx={{ minWidth: 160 }}>
                    <MenuItem value="">כולם</MenuItem>
                    {(d?.choices.technicians || []).map(t => <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>)}
                </TextField>
                <Tooltip describeChild title={vip ? 'רק קריאות VIP — לחיצה מבטלת' : 'רק קריאות VIP'}><Chip icon={<StarIcon />} label="VIP בלבד" color={vip ? 'warning' : 'default'} variant={vip ? 'filled' : 'outlined'} onClick={() => setVip(!vip)} /></Tooltip>
            </Paper>
            {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
            {!d ? (!err && <Box textAlign="center" py={4}><CircularProgress /></Box>) : <>
                <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Tooltip describeChild title="מתי הפורטל קרא לאחרונה את הקריאות מ-Priority — הדוח מחושב מהעותק של הפורטל"><Chip size="small" variant="outlined" label={`עודכן מ-Priority: ${dt(d.freshness.synced_at)}`} /></Tooltip>
                    {d.freshness.partial && <Chip size="small" color="warning" label="נתונים חלקיים" title={`התקופה מתחילה לפני «מעקב מתאריך» או שהסנכרון האחרון נכשל — חלק מהקריאות לא נספרו${d.freshness.monitor_from ? ` (המעקב מ-${d.freshness.monitor_from})` : ' (אין «מעקב מתאריך»)'}`} data-testid="svc-report-partial" />}
                </Box>
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mb: 2 }}>
                    <Tile label="נפתחו" hint="קריאות שתאריך הפתיחה שלהן ב-Priority בתקופה" value={d.totals.received} onClick={() => open('received', 'נפתחו בתקופה')} testid="svc-report-received" />
                    <Tile label="נסגרו" hint="קריאות שנסגרו בתקופה (גם אם נפתחו לפניה)" value={d.totals.closed} onClick={() => open('closed', 'נסגרו בתקופה')} />
                    <Tile label="בוטלו" hint="קריאות שבוטלו בתקופה" value={d.totals.cancelled} onClick={() => open('cancelled', 'בוטלו בתקופה')} />
                    <Tile label="פתוחות עכשיו" hint="קריאות פעילות ב-Priority ולא סגורות, נכון לעכשיו" value={d.totals.open_now} />
                    <Tile label="VIP שנפתחו" hint="קריאות VIP שנפתחו בתקופה" value={d.totals.vip_received} onClick={() => open('vip', 'VIP שנפתחו בתקופה')} />
                    <Tile label="נפתחו מחדש" hint="קריאות שנסגרו ונפתחו מחדש ב-Priority" value={d.totals.reopened} onClick={() => open('reopened', 'נפתחו מחדש ב-Priority')} />
                    <Tile label="תקלה חוזרת במכשיר" hint="קריאות שנפתחו בתקופה, שלמכשיר שקושר אליהן הייתה קריאה אחרת ב-30 הימים שלפניהן" value={d.totals.repeats} onClick={() => open('repeat', 'תקלה חוזרת במכשיר (30 יום)')} testid="svc-report-repeats" />
                </Box>
                <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 2 }}>
                    <Section title="נפתחו ונסגרו" hint="כמה קריאות נפתחו ונסגרו בכל יום (בתקופה ארוכה — בכל שבוע); מעבר עם העכבר מראה את המספרים"><DayBars rows={d.by_day} /></Section>
                    <Section title="ערוצים" testid="svc-report-channels" hint="מאיפה הגיעה כל קריאה שנפתחה בתקופה">
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                            {d.channels.length === 0 && <Typography variant="body2" color="text.secondary">אין קריאות בתקופה.</Typography>}
                            {d.channels.map(c => <Chip key={c.key} label={`${c.label} · ${c.count}`} variant="outlined" title={`קריאות שהגיעו מ«${c.label}» — לחיצה מציגה את הקריאות`} onClick={() => open('channel', `נפתחו — ${c.label}`, c.key)} />)}
                        </Box>
                        <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>לפי הרישומים של הפורטל: בוט WhatsApp, Mail2Priority, העוזר הקולי, שיחה שקושרה לקריאה עד חצי שעה לפני הפתיחה, בוט אחר, אחרת Priority.</Typography>
                    </Section>
                    <Section title="פתוחות עכשיו" testid="svc-report-backlog" hint="הקריאות הפתוחות עכשיו — לפי כמה זמן הן פתוחות ולפי המצב">
                        <Typography variant="body2" fontWeight={600}>לפי גיל</Typography>
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', my: 1 }}>
                            {d.backlog.ages.map(a => <Chip key={a.key} label={`${a.label} · ${a.count}`} title={`פתוחות ${a.label} — לחיצה מציגה את הקריאות`} onClick={() => open('backlog_age', `פתוחות — ${a.label}`, a.key)} variant="outlined" />)}
                        </Box>
                        <Typography variant="body2" fontWeight={600}>לפי מצב</Typography>
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                            {d.backlog.states.map(s => <Chip key={s.key} label={`${s.label} · ${s.count}`} title={`פתוחות במצב «${s.label}» — לחיצה מציגה את הקריאות`} onClick={() => open('backlog_state', `פתוחות — ${s.label}`, s.key)} variant="outlined" />)}
                        </Box>
                    </Section>
                </Box>
                <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 2 }}>
                    <Section title="זמני תגובה ופתרון (שעות עבודה)" hint="בשעות העבודה של הפורטל: מהפתיחה עד התגובה הראשונה / עד הסגירה (בפתרון — בלי ההמתנות שעוצרות את שעון ה-SLA)">
                        <Table size="small">
                            <TableHead><TableRow><TableCell /><TableCell title="חצי מהקריאות היו מהירות מזה">חציון</TableCell><TableCell title="90% מהקריאות היו מהירות מזה">90%</TableCell><TableCell title="כמה קריאות נמדדו">קריאות</TableCell></TableRow></TableHead>
                            <TableBody>
                                <TableRow><TableCell>תגובה ראשונה</TableCell><TableCell>{wmin(d.response.median)}</TableCell><TableCell>{wmin(d.response.p90)}</TableCell><TableCell>{d.response.count}</TableCell></TableRow>
                                <TableRow><TableCell>פתרון</TableCell><TableCell>{wmin(d.resolve.median)}</TableCell><TableCell>{wmin(d.resolve.p90)}</TableCell><TableCell>{d.resolve.count}</TableCell></TableRow>
                            </TableBody>
                        </Table>
                        {d.waits.length > 0 && <>
                            <Typography variant="body2" fontWeight={600} sx={{ mt: 1.5 }} title="כמה זמן הקריאות היו «ממתינה», לפי סיבת ההמתנה">זמן בהמתנה</Typography>
                            {d.waits.map(w => <Typography key={w.key} variant="body2">{w.label}: {hrs(w.minutes)}</Typography>)}
                        </>}
                    </Section>
                    <Section title="עמידה ב-SLA (קריאות שנפתחו בתקופה)" testid="svc-report-sla" hint="לקריאות שנפתחו בתקופה ושהיעד שלהן הסתיים: כמה בזמן וכמה באיחור; «בחריגה עכשיו» — פתוחות שכבר עברו את היעד. לחיצה על מספר מציגה את הקריאות">
                        <Table size="small">
                            <TableHead><TableRow><TableCell>יעד</TableCell><TableCell title="היעד הושג בזמן">בזמן</TableCell><TableCell title="היעד הושג אחרי המועד">באיחור</TableCell><TableCell title="אחוז הקריאות שעמדו ביעד">עמידה</TableCell><TableCell title="קריאות פתוחות שכבר עברו את היעד">בחריגה עכשיו</TableCell></TableRow></TableHead>
                            <TableBody>
                                {Object.entries(d.sla).map(([k, v]) => (
                                    <TableRow key={k}>
                                        <TableCell>{v.label}</TableCell>
                                        <TableCell><Button size="small" disabled={!v.met} onClick={() => open('sla_met', `${v.label} — בזמן`, k)}>{v.met}</Button></TableCell>
                                        <TableCell><Button size="small" color="error" disabled={!v.late} onClick={() => open('sla_late', `${v.label} — באיחור`, k)}>{v.late}</Button></TableCell>
                                        <TableCell>{pct(v.met, v.late)}</TableCell>
                                        <TableCell><Button size="small" color="error" disabled={!v.open_breach} onClick={() => open('sla_open', `${v.label} — בחריגה עכשיו`, k)}>{v.open_breach}</Button></TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Section>
                </Box>
                <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 2 }}>
                    <Section title={`זמן עבודה · ${hrs(d.time.total_min)}`} testid="svc-report-technicians" hint="רשומות הזמן שהתחילו בתקופה, לפי טכנאי — עומס, לא דירוג">
                        <Table size="small">
                            <TableHead><TableRow><TableCell>טכנאי</TableCell><TableCell title="קריאות פתוחות שאצלו עכשיו — לחיצה מציגה אותן">פתוחות אצלו</TableCell><TableCell title="קריאות שנסגרו אצלו בתקופה">נסגרו</TableCell><TableCell title="זמן העבודה שנרשם לו בתקופה">זמן</TableCell></TableRow></TableHead>
                            <TableBody>
                                {d.technicians.map(t => (
                                    <TableRow key={t.user_id}>
                                        <TableCell>{t.name}</TableCell>
                                        <TableCell><Button size="small" disabled={!t.open} onClick={() => open('technician', `פתוחות אצל ${t.name}`, t.user_id)}>{t.open}</Button></TableCell>
                                        <TableCell>{t.closed}</TableCell>
                                        <TableCell>{hrs(t.worked_min)}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                        {d.time.by_kind.length > 0 && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                            {d.time.by_kind.map(k => <Chip key={k.key} size="small" variant="outlined" label={`${k.label}: ${hrs(k.minutes)}`} title="זמן העבודה לפי סוג העבודה" />)}
                        </Box>}
                        <Typography variant="caption" color="text.secondary">זמן העבודה נספר ביום שבו הרשומה התחילה. לא דירוג — עומס.</Typography>
                    </Section>
                    <Section title="לקוחות" hint="כמה קריאות נפתחו לכל לקוח בתקופה וכמה זמן עבודה הושקע בו">
                        <Table size="small">
                            <TableHead><TableRow><TableCell>לקוח</TableCell><TableCell title="קריאות שנפתחו בתקופה — לחיצה מציגה אותן">נפתחו</TableCell><TableCell title="זמן העבודה על הקריאות של הלקוח בתקופה">זמן</TableCell></TableRow></TableHead>
                            <TableBody>
                                {d.companies.map(c => (
                                    <TableRow key={c.company_id || 'none'}>
                                        <TableCell>{c.name}</TableCell>
                                        <TableCell><Button size="small" onClick={() => open('company', `נפתחו — ${c.name}`, c.company_id || 'none')}>{c.received}</Button></TableCell>
                                        <TableCell>{hrs(c.worked_min)}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Section>
                </Box>
                <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
                    <Section title="הגעה ללקוח" hint="ביקורים אצל לקוחות שנוצרו בתקופה">
                        <Typography variant="body2">נוצרו {d.visits.created} · בוצעו {d.visits.done} · «לא בוצע» {d.visits.not_done} · ממתינות {d.visits.waiting}</Typography>
                        <Typography variant="body2">ממוצע עד ההגעה: {d.visits.avg_days_to_arrive ?? '—'} ימים</Typography>
                    </Section>
                    <Section title="מעבדה" hint="מכשירים שהתקבלו למעבדה בתקופה">
                        <Typography variant="body2">התקבלו {d.lab.received} · הוחזרו {d.lab.returned} · עדיין במעבדה {d.lab.in_lab}</Typography>
                        <Typography variant="body2">ממוצע עד «מוכן להחזרה»: {d.lab.avg_days_to_ready ?? '—'} ימים</Typography>
                    </Section>
                    <Section title="הצעות מחיר" hint="הצעות מחיר שנוצרו בתקופה, לפי שלב, והסכומים שאושרו ונדחו">
                        <Typography variant="body2">נוצרו {d.quotes.created} · {Object.entries(d.quotes.by_step).filter(([, n]) => n).map(([k, n]) => `${d.quotes.step_labels[k]} ${n}`).join(' · ') || '—'}</Typography>
                        <Typography variant="body2">אושרו ₪{d.quotes.approved_amount.toLocaleString('he-IL')} · נדחו ₪{d.quotes.declined_amount.toLocaleString('he-IL')}</Typography>
                    </Section>
                    <Section title="העברות" hint="העברות של קריאות בין טכנאים בתקופה, ותוך כמה זמן התקבלו">
                        <Typography variant="body2">הוצעו {d.transfers.created} · התקבלו {d.transfers.accepted} · נדחו {d.transfers.declined}</Typography>
                        <Typography variant="body2">ממוצע עד הקבלה: {d.transfers.avg_min_to_accept ?? '—'} דקות</Typography>
                    </Section>
                </Box>
            </>}
            <DrillDialog drill={drill} q={q} onClose={() => setDrill(null)} />
        </Box>
    );
};

export default ServiceCallsReportsPage;
