/**
 * «תיק לקוח» → «קריאות שירות» and «הסכם שירות» (CONCEPT.md §11 / §14, stage 3b) — one company only.
 * Backend: GET /service-calls/company/{id} (portfolio.service_calls or service_calls.work); a contact's name only for who may see
 * contacts; the ticket opens in the queue only for service_calls.work. The agreement is edited only with service_calls.agreements.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import {
    Alert, Box, Chip, CircularProgress, LinearProgress, Paper, Table, TableBody, TableCell, TableHead, TableRow, TablePagination,
    ToggleButton, ToggleButtonGroup, Typography, Tooltip } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcAgreementRow, SvcCompanyView } from '../../types/serviceCalls';
import { SlaChip, SvcAgreementsPanel } from './SvcSla';
import { CompanyTasks } from './SvcCompanyTasks';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const hours = (m: number) => (Math.round((m / 60) * 10) / 10).toLocaleString('he-IL');
const fmtMin = (m: number | null) => (m == null ? null : m < 60 ? `${m} דק׳` : `${hours(m)} ש׳`);

const useCompany = (companyId: string, active: boolean | undefined, page: number) => {
    const [d, setD] = useState<SvcCompanyView | null>(null);
    const [err, setErr] = useState('');
    useEffect(() => {
        let alive = true;
        api.svcCompany(companyId, { active, page, page_size: 25 }).then(x => { if (alive) { setD(x); setErr(''); } })
            .catch(e => { if (alive) setErr(apiErrorText(e, 'לא ניתן לטעון את הקריאות')); });
        return () => { alive = false; };
    }, [companyId, active, page]);
    return { d, err };
};

const Tile: React.FC<{ label: string; value: React.ReactNode; color?: string; hint?: string }> = ({ label, value, color, hint }) => (
    <Paper variant="outlined" title={hint} sx={{ p: 1.5, borderRadius: 2, minWidth: 130, flex: '1 1 130px' }}>
        <Typography variant="h5" fontWeight={700} color={color}>{value}</Typography>
        <Typography variant="body2" color="text.secondary">{label}</Typography>
    </Paper>
);

const AgreementSummary: React.FC<{ a: SvcAgreementRow | null }> = ({ a }) => {
    if (!a) return <Typography variant="body2" color="text.secondary">אין הסכם שירות בתוקף — הקריאות מקבלות את מדיניות ברירת המחדל.</Typography>;
    const n = a.terms.targets.normal;
    return (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
            <Typography fontWeight={600}>{a.title || a.plan || 'הסכם שירות'}</Typography>
            {a.vip && <Tooltip describeChild title="«החברה VIP» — כל קריאה פתוחה של החברה מסומנת VIP"><Chip size="small" color="warning" icon={<StarIcon />} label="VIP" /></Tooltip>}
            <Tooltip describeChild title="התקופה שבה ההסכם בתוקף"><Chip size="small" variant="outlined" label={`בתוקף מ-${a.valid_from}${a.valid_to ? ` עד ${a.valid_to}` : ''}`} /></Tooltip>
            {a.terms.hours === '24x7' && <Tooltip describeChild title="היעדים נספרים 24/7, לא רק בשעות העבודה"><Chip size="small" variant="outlined" label="24/7" /></Tooltip>}
            {n.response_min && <Tooltip describeChild title="יעד התגובה הראשונה לקריאה בדחיפות «רגיל»"><Chip size="small" variant="outlined" label={`תגובה (רגיל): ${fmtMin(n.response_min)}`} /></Tooltip>}
            {n.resolve_min && <Tooltip describeChild title="יעד הפתרון לקריאה בדחיפות «רגיל»"><Chip size="small" variant="outlined" label={`פתרון (רגיל): ${fmtMin(n.resolve_min)}`} /></Tooltip>}
        </Box>
    );
};

/** «קריאות שירות» of the company: tiles, SLA over 90 days, worked time vs the bank, the tickets */
export const SvcCompanyTab: React.FC<{ companyId: string }> = ({ companyId }) => {
    const [active, setActive] = useState<boolean | undefined>(true);
    const [page, setPage] = useState(0);
    const { d, err } = useCompany(companyId, active, page);
    if (err) return <Alert severity="error">{err}</Alert>;
    if (!d) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const bankMin = d.time.bank_hours ? d.time.bank_hours * 60 : null;
    const slaRows = Object.entries(d.sla_90d).filter(([, v]) => v.met + v.late > 0);
    return (
        <Box data-testid="svc-company">
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mb: 2 }}>
                <Tile label="פתוחות" value={d.tiles.open} hint="הקריאות הפתוחות של החברה" />
                <Tile label="VIP פתוחות" value={d.tiles.vip_open} hint="קריאות VIP פתוחות של החברה" />
                <Tile label="בחריגה מ-SLA" value={d.tiles.breached_open} color={d.tiles.breached_open ? 'error.main' : undefined} hint="קריאות פתוחות שכבר עברו את יעד ה-SLA" />
                <Tile label="נסגרו ב-30 יום" value={d.tiles.closed_30d} hint="קריאות של החברה שנסגרו ב-30 הימים האחרונים" />
            </Box>
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 2 }}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, flex: '1 1 300px' }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }} title="לכל יעד: כמה קריאות עמדו בו בזמן וכמה באיחור, מקריאות שהיעד שלהן הסתיים ב-90 הימים האחרונים">עמידה ביעדים — 90 יום</Typography>
                    {slaRows.length === 0 && <Typography variant="body2" color="text.secondary">אין עדיין קריאות עם יעד שהסתיים.</Typography>}
                    {slaRows.map(([k, v]) => {
                        const pct = Math.round((v.met * 100) / (v.met + v.late));
                        return (
                            <Box key={k} sx={{ mb: 1 }}>
                                <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
                                    <Typography variant="body2" fontWeight={600}>{v.label}</Typography>
                                    <Typography variant="body2">{pct}% · {v.met} בזמן, {v.late} באיחור</Typography>
                                </Box>
                                <LinearProgress variant="determinate" value={pct} color={pct >= 90 ? 'success' : pct >= 70 ? 'warning' : 'error'} sx={{ height: 6, borderRadius: 3 }} aria-label={`${v.label} ${pct}%`} />
                            </Box>
                        );
                    })}
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, flex: '1 1 300px' }} data-testid="svc-company-time">
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }} title="הזמן שנרשם בקריאות של החברה בתקופה הנוכחית, מול בנק השעות שבהסכם (באדום — כשעוברים אותו)">זמן עבודה ב{d.time.period_label} הנוכחי</Typography>
                    <Typography variant="h5" fontWeight={700}>{hours(d.time.worked_min)} שעות</Typography>
                    {bankMin ? <>
                        <LinearProgress variant="determinate" value={Math.min(100, (d.time.worked_min * 100) / bankMin)} color={d.time.worked_min > bankMin ? 'error' : 'primary'} sx={{ height: 6, borderRadius: 3, my: 1 }} aria-label="בנק שעות" />
                        <Typography variant="body2" color={d.time.worked_min > bankMin ? 'error' : 'text.secondary'}>
                            מתוך בנק של {d.time.bank_hours} שעות{d.time.worked_min > bankMin ? ` — חריגה של ${hours(d.time.worked_min - bankMin)} שעות` : ''}
                        </Typography>
                    </> : <Typography variant="body2" color="text.secondary">אין בנק שעות בהסכם.</Typography>}
                    <Typography variant="caption" color="text.secondary">מ-{d.time.since} · לפי הזמן שנרשם בקריאות</Typography>
                </Paper>
            </Box>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }} title="תקציר של הסכם השירות שבתוקף — ממנו באים יעדי ה-SLA של הקריאות">הסכם שירות</Typography>
                <AgreementSummary a={d.agreement} />
            </Paper>
            <Paper variant="outlined" sx={{ borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, p: 1.5, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>הקריאות</Typography>
                    <ToggleButtonGroup size="small" exclusive value={active === undefined ? 'all' : active ? 'open' : 'closed'}
                        onChange={(_, v) => { if (!v) return; setPage(0); setActive(v === 'all' ? undefined : v === 'open'); }}>
                        <ToggleButton value="open" title="רק הקריאות הפתוחות">פתוחות</ToggleButton>
                        <ToggleButton value="closed" title="רק הקריאות שנסגרו או בוטלו">סגורות</ToggleButton>
                        <ToggleButton value="all" title="כל הקריאות של החברה">הכול</ToggleButton>
                    </ToggleButtonGroup>
                </Box>
                <Box sx={{ overflowX: 'auto' }}>
                    <Table size="small" data-testid="svc-company-rows">
                        <TableHead><TableRow>
                            <TableCell title="מספר הקריאה ב-Priority">מספר</TableCell><TableCell>נושא</TableCell><TableCell title="המצב בפורטל">מצב</TableCell><TableCell title="מי שהקריאה אצלו">אצל</TableCell>
                            <TableCell title="היעד הפתוח הגרוע ביותר">SLA</TableCell><TableCell title="מתי הקריאה נפתחה ב-Priority">נפתחה</TableCell>{d.rows.some(r => r.contact_name) && <TableCell>איש קשר</TableCell>}
                        </TableRow></TableHead>
                        <TableBody>
                            {d.rows.length === 0 && <TableRow><TableCell colSpan={7}><Typography variant="body2" color="text.secondary">אין קריאות.</Typography></TableCell></TableRow>}
                            {d.rows.map(r => (
                                <TableRow key={r.docno} hover>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                        {r.vip && <Tooltip describeChild title="קריאת VIP"><StarIcon color="warning" sx={{ fontSize: 16, verticalAlign: 'middle', mr: 0.5 }} /></Tooltip>}
                                        {d.can_open ? <RouterLink to={`/service-calls?t=${r.docno}`} title="פתיחת הקריאה בתור"><bdi dir="ltr">{r.docno}</bdi></RouterLink> : <bdi dir="ltr">{r.docno}</bdi>}
                                    </TableCell>
                                    <TableCell>{r.details || '—'}</TableCell>
                                    <TableCell><Chip size="small" variant="outlined" label={r.state_label} /></TableCell>
                                    <TableCell>{r.owner || '—'}</TableCell>
                                    <TableCell><SlaChip sla={r.sla} /></TableCell>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(r.started_at)}</TableCell>
                                    {d.rows.some(x => x.contact_name) && <TableCell>{r.contact_name || '—'}</TableCell>}
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Box>
                <TablePagination component="div" count={d.total} page={page} rowsPerPage={25} rowsPerPageOptions={[25]} onPageChange={(_, p) => setPage(p)}
                    labelDisplayedRows={({ from, to, count }) => `${from}–${to} מתוך ${count}`} />
            </Paper>
            <Box sx={{ mt: 2 }}><CompanyTasks companyId={companyId} /></Box>
        </Box>
    );
};

/** «הסכם שירות» of the company: the editor for service_calls.agreements, otherwise the summary and the list (read only) */
export const SvcCompanyAgreementTab: React.FC<{ companyId: string }> = ({ companyId }) => {
    const { d, err } = useCompany(companyId, true, 0);
    if (err) return <Alert severity="error">{err}</Alert>;
    if (!d) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    if (d.can_agreements) return <SvcAgreementsPanel companyId={companyId} />;
    return (
        <Box data-testid="svc-company-agreement">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>ההסכם בתוקף</Typography>
                <AgreementSummary a={d.agreement} />
                {d.agreement && <>
                    {d.agreement.terms.bank_hours && <Typography variant="body2" sx={{ mt: 1 }}>בנק שעות: {d.agreement.terms.bank_hours} ל{d.time.period_label}</Typography>}
                    {d.agreement.terms.services && <Typography variant="body2" sx={{ mt: 1, whiteSpace: 'pre-wrap' }}>שירותים כלולים: {d.agreement.terms.services}</Typography>}
                </>}
            </Paper>
            {d.agreements.length > 1 && <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>כל ההסכמים</Typography>
                {d.agreements.map(a => (
                    <Typography key={a.id} variant="body2">{a.title || a.plan || 'הסכם'} · {a.valid_from} – {a.valid_to || '…'} · {a.status_label}</Typography>
                ))}
            </Paper>}
        </Box>
    );
};
