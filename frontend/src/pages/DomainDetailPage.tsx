import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, IconButton, Link, Paper, Tab, Table, TableBody,
    TableCell, TableHead, TableRow, Tabs, Tooltip, Typography,
} from '@mui/material';
import {
    ArrowForward as BackIcon, Download as ExportIcon, Email as EmailIcon, ManageSearch as ScanIcon, OpenInNew as OpenIcon, Refresh as RefreshIcon,
} from '@mui/icons-material';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { Domain, DomainChange, NotificationLog, ScanDetail, ScanSummary } from '../types/domain';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { apiErrorText } from '../utils/passwords';
import { ExpiryCell, LevelChip, Ltr } from '../components/Domains/domainUi';
import { CompanyLink } from '../components/Domains/CompanyLink';
import { Help } from '../components/Domains/domainHelp';
import { CHANGE_CATEGORY_HE, CHANGE_KIND_HE, fmtAgo, fmtDateTime, NOTIFICATION_KIND_HE, SSL_STATUS_HE } from '../components/Domains/domainFormat';
import {
    DnsTab, MailTab, NameserversTab, OverviewTab, RegistrationTab, SecurityTab, Section, WebTab,
} from '../components/Domains/ReportTabs';
import { FindingActions } from '../components/Domains/findingActions';
import { OverrideDialog } from '../components/Domains/OverrideDialog';
import type { Finding, OverrideMode } from '../types/domain';
import { Dialog, DialogActions, DialogContent, DialogTitle, TextField } from '@mui/material';
import { NotificationsOff as MutedIcon } from '@mui/icons-material';

const TABS = [
    { key: 'overview', label: 'סקירה' },
    { key: 'registration', label: 'רישום ובעלים' },
    { key: 'dns', label: 'רשומות DNS' },
    { key: 'mail', label: 'דואר' },
    { key: 'web', label: 'SSL ואתר' },
    { key: 'nameservers', label: 'שרתי שמות' },
    { key: 'security', label: 'אבטחה' },
    { key: 'history', label: 'היסטוריה' },
] as const;
type TabKey = typeof TABS[number]['key'];

/** Domain page (/domains/:id): the latest full scan report in tabs, history of scans, changes and e-mails. */
export default function DomainDetailPage() {
    const { id = '' } = useParams();
    const navigate = useNavigate();
    const [params, setParams] = useSearchParams();
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'domains', 'write');

    const [domain, setDomain] = useState<Domain | null>(null);
    const [scan, setScan] = useState<ScanDetail | null>(null);
    const [scans, setScans] = useState<ScanSummary[]>([]);
    const [changes, setChanges] = useState<DomainChange[]>([]);
    const [logs, setLogs] = useState<NotificationLog[]>([]);
    const [allChanges, setAllChanges] = useState(false);
    const [loading, setLoading] = useState(true);
    const [notFound, setNotFound] = useState(false);
    const [checking, setChecking] = useState(false);
    const tab = (TABS.some(t => t.key === params.get('tab')) ? params.get('tab') : 'overview') as TabKey;
    // a person's word on a finding / «ביטול התראה» (owner 2026-10-17) — also opened by the links in the e-mails
    const [ovFinding, setOvFinding] = useState<Finding | null>(null);
    const [ovInitial, setOvInitial] = useState<OverrideMode | undefined>(undefined);
    const [mute, setMute] = useState<{ key: string; text: string } | null>(null);
    const [muteNote, setMuteNote] = useState('');

    const loadAll = useCallback(async () => {
        try {
            const [d, report, list, ch, nl] = await Promise.all([
                api.getDomain(id), api.getDomainReport(id), api.getDomainScans(id), api.getDomainChanges(id), api.getDomainNotifications(id),
            ]);
            setDomain(d);
            setScan(report);
            setScans(list);
            setChanges(ch);
            setLogs(nl);
        } catch (e) {
            if ((e as { response?: { status?: number } })?.response?.status === 404) setNotFound(true);
            else enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הדומיין'), { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [id, enqueueSnackbar]);

    useEffect(() => { setLoading(true); loadAll(); }, [loadAll]);

    // poll while the full scan runs, then reload the report
    const scanning = domain?.scan_status !== undefined && domain.scan_status !== 'idle';
    useEffect(() => {
        if (!scanning) return;
        const t = window.setInterval(async () => {
            try {
                const d = await api.getDomain(id);
                setDomain(d);
                if (d.scan_status === 'idle') {
                    enqueueSnackbar('הבדיקה המלאה הסתיימה', { variant: 'success' });
                    loadAll();
                }
            } catch { /* keep polling */ }
        }, 4000);
        return () => window.clearInterval(t);
    }, [scanning, id, loadAll, enqueueSnackbar]);

    useEffect(() => {
        if (domain) document.title = `${domain.url} — מעקב דומיינים`;
    }, [domain]);

    const setTab = (key: TabKey) => {
        const next = new URLSearchParams(params);
        if (key === 'overview') next.delete('tab'); else next.set('tab', key);
        setParams(next, { replace: true });
    };

    // the links of the e-mails: ?finding=<fp> (a finding), ?mute=ssl_expiry|domain_expiry|chg:… (an e-mail kind), ?changes=1
    const report0 = scan?.result || null;
    useEffect(() => {
        if (!domain || loading) return;
        const fp = params.get('finding'), mk = params.get('mute'), ch = params.get('changes');
        if (!fp && !mk && !ch) return;
        const next = new URLSearchParams(params);
        ['finding', 'mute', 'changes'].forEach(k => next.delete(k));
        if (ch) next.set('tab', 'history');
        if (fp) {
            const f = report0?.findings.find(x => x.fp === fp);
            if (f && canWrite) { setOvInitial('mute'); setOvFinding(f); }
            else enqueueSnackbar(f ? 'אין הרשאה לשנות התראות' : 'הממצא כבר לא קיים בבדיקה האחרונה', { variant: 'info' });
        }
        if (mk) {
            if (!canWrite) enqueueSnackbar('אין הרשאה לשנות התראות', { variant: 'info' });
            else if (mk === 'ssl_expiry' || mk === 'domain_expiry') setMute({ key: mk, text: muteText(mk) });
            else {
                const c = changes.find(x => x.mute_key === mk);
                setMute({ key: mk, text: c ? `לא לשלוח יותר התראות על שינויים ב«${c.subject || CHANGE_CATEGORY_HE[c.category] || c.category}».` : 'לא לשלוח יותר התראות על השינוי הזה.' });
            }
        }
        setParams(next, { replace: true });
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [domain?.id, loading]);

    const muteText = (k: string) => {
        const d = k === 'ssl_expiry' ? domain?.ssl_expiry_date : domain?.domain_expiry_date;
        const what = k === 'ssl_expiry' ? 'תעודת ה-SSL' : 'רישום הדומיין';
        return `לא לשלוח התראות על תוקף ${what}${d ? ` (${new Date(d).toLocaleDateString('he-IL')})` : ''}. כשהתאריך ישתנה (חידוש) — ההתראות יחזרו.`;
    };
    const saveOverride = async (m: OverrideMode | 'none', level: string | null, note: string, until: string | null) => {
        if (!ovFinding?.fp) return;
        try {
            setDomain(await api.setFindingOverride(id, ovFinding.fp, { mode: m, level, note, until }));
            setScan(await api.getDomainReport(id));
            setOvFinding(null);
            enqueueSnackbar(m === 'none' ? 'הסימון בוטל' : 'נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const setMuted = async (key: string, on: boolean, note?: string) => {
        try {
            setDomain(await api.setDomainMailMute(id, key, on, note));
            setMute(null); setMuteNote('');
            enqueueSnackbar(on ? 'ההתראה בוטלה — לא תישלח שוב במייל' : 'ההתראות יישלחו שוב', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    const expiryMuted = (k: 'ssl_expiry' | 'domain_expiry') => {
        const m = domain?.mail_mutes?.[k];
        const d = k === 'ssl_expiry' ? domain?.ssl_expiry_date : domain?.domain_expiry_date;
        return !!(m && d && m.date === d.slice(0, 10));
    };
    const muteLine = (k: 'ssl_expiry' | 'domain_expiry') => {
        const has = k === 'ssl_expiry' ? domain?.ssl_expiry_date : domain?.domain_expiry_date;
        if (!has || !canWrite) return expiryMuted(k) ? <Chip size="small" icon={<MutedIcon />} label="בלי התראות במייל" sx={{ mt: 0.5, height: 20 }} /> : null;
        return expiryMuted(k)
            ? <Box sx={{ mt: 0.5 }}><Tooltip title={domain?.mail_mutes?.[k]?.note || `${domain?.mail_mutes?.[k]?.by || ''}`}><Chip size="small" icon={<MutedIcon />} label="בלי התראות במייל עד חידוש" sx={{ height: 20 }} /></Tooltip>
                <Button size="small" onClick={() => setMuted(k, false)}>החזרה</Button></Box>
            : <Button size="small" sx={{ mt: 0.25, px: 0 }} onClick={() => setMute({ key: k, text: muteText(k) })} data-testid={`mute-${k}`}>ביטול התראות תוקף</Button>;
    };

    const runScan = async () => {
        try {
            setDomain(await api.scanDomain(id));
            enqueueSnackbar('הבדיקה המלאה התחילה — בדרך כלל לוקחת פחות מדקה', { variant: 'info' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בהפעלת בדיקה'), { variant: 'error' });
        }
    };

    const runCheck = async () => {
        setChecking(true);
        try {
            setDomain(await api.checkDomain(id));
            enqueueSnackbar('בדיקה מהירה הושלמה', { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בבדיקה'), { variant: 'error' });
        } finally {
            setChecking(false);
        }
    };

    const notify = async () => {
        try {
            await api.notifyDomain(id);
            enqueueSnackbar('התראה נשלחה', { variant: 'success' });
            setLogs(await api.getDomainNotifications(id));
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשליחת התראה'), { variant: 'error' });
        }
    };

    const openScan = async (scanId: string) => {
        try {
            setScan(await api.getDomainScan(id, scanId));
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הבדיקה'), { variant: 'error' });
        }
    };

    if (loading) return <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px"><CircularProgress /></Box>;
    if (notFound || !domain) {
        return (
            <Box sx={{ p: 3 }}>
                <Alert severity="warning" action={<Button onClick={() => navigate('/domains')}>לרשימה</Button>}>הדומיין לא נמצא.</Alert>
            </Box>
        );
    }

    const report = scan?.result || null;
    const shownChanges = allChanges ? changes : changes.filter(c => c.severity === 'warn');
    const isLatest = !scans.length || scan?.id === scans[0].id;
    const siteHost = report?.primary_host || domain.ssl_host;

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                <Tooltip title="חזרה לרשימה"><IconButton onClick={() => navigate('/domains')}><BackIcon /></IconButton></Tooltip>
                <Typography variant="h4" fontWeight={700} dir="ltr">{domain.url}</Typography>
                <LevelChip health={report?.health ?? domain.health} score={report?.score ?? domain.score} size="medium" />
                {siteHost && (
                    <Tooltip title="פתח את האתר">
                        <IconButton component={Link} href={`https://${siteHost}`} target="_blank" rel="noopener noreferrer"><OpenIcon /></IconButton>
                    </Tooltip>
                )}
                <Box sx={{ flexGrow: 1 }} />
                <Button variant="outlined" startIcon={<ExportIcon />} onClick={() => api.exportDomainsExcel(id, domain.url)
                    .catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בייצוא לאקסל'), { variant: 'error' }))}>ייצוא לאקסל</Button>
                {canWrite && (
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <Button variant="outlined" startIcon={<EmailIcon />} onClick={notify}>שלח התראה</Button>
                        <Button variant="outlined" startIcon={checking ? <CircularProgress size={16} /> : <RefreshIcon />} disabled={checking} onClick={runCheck}>בדיקה מהירה</Button>
                        <Button variant="contained" startIcon={scanning ? <CircularProgress size={16} color="inherit" /> : <ScanIcon />} disabled={scanning} onClick={runScan}>
                            {scanning ? (domain.scan_status === 'queued' ? 'בתור...' : 'בודק...') : 'בדיקה מלאה'}
                        </Button>
                    </Box>
                )}
            </Box>

            <Box sx={{ mb: 1.5, pr: 6 }}><CompanyLink domain={domain} canWrite={canWrite} onChange={setDomain} /></Box>
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' }, gap: 1.5, mb: 2 }}>
                <Paper variant="outlined" sx={{ p: 1.5 }}>
                    <Help k="ssl"><Typography variant="caption" color="text.secondary" sx={{ cursor: 'help' }}>תעודת SSL{domain.ssl_host ? ` (${domain.ssl_host})` : ''}</Typography></Help>
                    <ExpiryCell date={domain.ssl_expiry_date} bad={!!domain.ssl_status && !['valid', 'none'].includes(domain.ssl_status)}
                        note={domain.ssl_status === 'none' ? 'אין אתר (דואר בלבד)' : domain.ssl_status && domain.ssl_status !== 'valid' ? SSL_STATUS_HE[domain.ssl_status] : domain.ssl_issuer} />
                    {muteLine('ssl_expiry')}
                </Paper>
                <Paper variant="outlined" sx={{ p: 1.5 }}>
                    <Help k="registration"><Typography variant="caption" color="text.secondary" sx={{ cursor: 'help' }}>רישום הדומיין</Typography></Help>
                    <ExpiryCell date={domain.domain_expiry_date} note={domain.registrar_name} />
                    {muteLine('domain_expiry')}
                </Paper>
                <Paper variant="outlined" sx={{ p: 1.5 }}>
                    <Help k="last_scan"><Typography variant="caption" color="text.secondary" sx={{ cursor: 'help' }}>בדיקות</Typography></Help>
                    <Typography variant="body2">מהירה: {fmtAgo(domain.last_check_at)} · מלאה: {fmtAgo(domain.last_scan_at)}</Typography>
                    {domain.last_check_status === 'error' && <Typography variant="caption" color="warning.main" component="div">{domain.error_message}</Typography>}
                </Paper>
            </Box>

            {!report && !scanning && (
                <Alert severity="info" sx={{ mb: 2 }} action={canWrite ? <Button onClick={runScan}>הפעל בדיקה מלאה</Button> : undefined}>
                    לדומיין עדיין אין בדיקה מלאה (DNS, דואר, אבטחה, בעלים). הבדיקה רצה אוטומטית כל לילה{canWrite ? ' או בלחיצה על "בדיקה מלאה"' : ''}.
                </Alert>
            )}
            {!report && scanning && <Alert severity="info" icon={<CircularProgress size={18} />} sx={{ mb: 2 }}>הבדיקה המלאה רצה...</Alert>}

            {(report || tab === 'history') && (
                <>
                    <Paper variant="outlined" sx={{ mb: 2 }}>
                        <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
                            {TABS.map(t => {
                                const n = report?.findings.filter(f => f.section === t.key && (f.severity === 'fail' || f.severity === 'warn')).length || 0;
                                return <Tab key={t.key} value={t.key} label={n ? <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>{t.label}<Chip size="small" color="warning" label={n} sx={{ height: 18 }} /></Box> : t.label} />;
                            })}
                        </Tabs>
                    </Paper>
                    {report && !isLatest && tab !== 'history' && (
                        <Alert severity="warning" sx={{ mb: 2 }} action={<Button onClick={() => openScan(scans[0].id)}>לבדיקה האחרונה</Button>}>
                            מוצגת בדיקה ישנה מ-{fmtDateTime(scan?.started_at)}.
                        </Alert>
                    )}
                    {report && tab !== 'history' && (
                        <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 1 }}>
                            בדיקה מ-{fmtDateTime(scan?.started_at)} · {Math.round((report.duration_ms || 0) / 1000)} שניות · {scan?.trigger === 'scheduled' ? 'אוטומטית' : 'ידנית'}
                        </Typography>
                    )}
                    <FindingActions.Provider value={canWrite && isLatest ? { act: f => { setOvInitial(undefined); setOvFinding(f); } } : null}>
                    {report && tab === 'overview' && <OverviewTab report={report} />}
                    {report && tab === 'registration' && <RegistrationTab report={report} />}
                    {report && tab === 'dns' && <DnsTab report={report} />}
                    {report && tab === 'mail' && <MailTab report={report} />}
                    {report && tab === 'web' && <WebTab report={report} />}
                    {report && tab === 'nameservers' && <NameserversTab report={report} />}
                    {report && tab === 'security' && <SecurityTab report={report} />}
                    </FindingActions.Provider>
                    {tab === 'history' && (
                        <>
                            <Section title={<Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                <Help k="changes"><span style={{ cursor: 'help' }}>שינויים שזוהו ({shownChanges.length}{allChanges ? '' : ` חשובים מתוך ${changes.length}`})</span></Help>
                                <Chip size="small" variant={allChanges ? 'outlined' : 'filled'} color="primary" label={allChanges ? 'הצג רק חשובים' : 'הצג הכול'}
                                    onClick={() => setAllChanges(!allChanges)} />
                            </Box>}>
                                {!shownChanges.length ? <Typography variant="body2" color="text.secondary">{changes.length ? 'אין שינויים חשובים — «הצג הכול» לשינויי DNS ושמות.' : 'לא זוהו שינויים בין הבדיקות.'}</Typography> : (
                                    <Table size="small">
                                        <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>מה</TableCell><TableCell>פרטים</TableCell><TableCell>התראה</TableCell></TableRow></TableHead>
                                        <TableBody>
                                            {shownChanges.map(c => (
                                                <TableRow key={c.id}>
                                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtDateTime(c.detected_at)}</TableCell>
                                                    <TableCell><Chip size="small" color={c.severity === 'warn' ? 'warning' : 'default'}
                                                        label={`${CHANGE_CATEGORY_HE[c.category] || c.category} — ${CHANGE_KIND_HE[c.kind]}`} /></TableCell>
                                                    <TableCell sx={{ wordBreak: 'break-all' }}>
                                                        {c.kind === 'changed' ? <>{c.subject}: <Ltr mono>{c.old_value}</Ltr> → <Ltr mono>{c.new_value}</Ltr></> : <Ltr mono>{c.subject}</Ltr>}
                                                    </TableCell>
                                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{c.notified ? <Chip size="small" label="נשלחה" /> : '—'}
                                                        {c.mute_key && domain.mail_mutes?.[c.mute_key]
                                                            ? <Tooltip title="שינויים ברשומה הזו לא נשלחים במייל">{canWrite
                                                                ? <Chip size="small" icon={<MutedIcon />} label="מושתק" onDelete={() => setMuted(c.mute_key!, false)} sx={{ ms: 0.5 }} />
                                                                : <Chip size="small" icon={<MutedIcon />} label="מושתק" sx={{ ms: 0.5 }} />}</Tooltip>
                                                            : canWrite && c.mute_key && <Tooltip title="לא לשלוח יותר התראות על שינויים ברשומה הזו">
                                                                <IconButton size="small" onClick={() => setMute({ key: c.mute_key!, text: `לא לשלוח יותר התראות על שינויים ב«${c.subject || CHANGE_CATEGORY_HE[c.category] || c.category}».` })}>
                                                                    <MutedIcon sx={{ fontSize: 16 }} /></IconButton></Tooltip>}
                                                    </TableCell>
                                                </TableRow>
                                            ))}
                                        </TableBody>
                                    </Table>
                                )}
                            </Section>
                            <Section title={`בדיקות מלאות (${scans.length}, נשמרות 30 אחרונות)`}>
                                {!scans.length ? <Typography variant="body2" color="text.secondary">אין בדיקות.</Typography> : (
                                    <Table size="small">
                                        <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>סוג</TableCell><TableCell>משך</TableCell><TableCell>תוצאה</TableCell><TableCell /></TableRow></TableHead>
                                        <TableBody>
                                            {scans.map(s => (
                                                <TableRow key={s.id} selected={s.id === scan?.id}>
                                                    <TableCell>{fmtDateTime(s.started_at)}</TableCell>
                                                    <TableCell>{s.trigger === 'scheduled' ? 'אוטומטית' : 'ידנית'}</TableCell>
                                                    <TableCell>{s.duration_ms ? `${Math.round(s.duration_ms / 1000)} ש׳` : '—'}</TableCell>
                                                    <TableCell><LevelChip health={s.health} /></TableCell>
                                                    <TableCell><Button size="small" onClick={() => { openScan(s.id); setTab('overview'); }}>הצג</Button></TableCell>
                                                </TableRow>
                                            ))}
                                        </TableBody>
                                    </Table>
                                )}
                            </Section>
                            <Section title={`מיילים שנשלחו (${logs.length})`}>
                                {!logs.length ? <Typography variant="body2" color="text.secondary">לא נשלחו התראות.</Typography> : (
                                    <Table size="small">
                                        <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>סוג</TableCell><TableCell>נמען</TableCell><TableCell>סטטוס</TableCell></TableRow></TableHead>
                                        <TableBody>
                                            {logs.map(l => (
                                                <TableRow key={l.id}>
                                                    <TableCell>{fmtDateTime(l.sent_at)}</TableCell>
                                                    <TableCell>{NOTIFICATION_KIND_HE[l.notification_type || ''] || l.notification_type}</TableCell>
                                                    <TableCell><Ltr>{l.recipient_email}</Ltr></TableCell>
                                                    <TableCell><Chip size="small" color={l.status === 'sent' ? 'success' : 'error'} label={l.status === 'sent' ? 'נשלח' : 'נכשל'} /></TableCell>
                                                </TableRow>
                                            ))}
                                        </TableBody>
                                    </Table>
                                )}
                            </Section>
                        </>
                    )}
                </>
            )}
            <OverrideDialog finding={ovFinding} initial={ovInitial} onClose={() => setOvFinding(null)} onSave={saveOverride} />
            <Dialog open={!!mute} onClose={() => setMute(null)} maxWidth="xs" fullWidth>
                <DialogTitle>ביטול התראה</DialogTitle>
                <DialogContent dividers sx={{ display: 'grid', gap: 1.5 }}>
                    <Typography variant="body2">{mute?.text}</Typography>
                    <TextField size="small" label="הערה (למה)" value={muteNote} onChange={e => setMuteNote(e.target.value)} inputProps={{ maxLength: 500 }}
                        placeholder="למשל: הלקוח לא מחדש את התעודה" />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setMute(null)}>ביטול</Button>
                    <Button variant="contained" onClick={() => mute && setMuted(mute.key, true, muteNote)} data-testid="mute-confirm">לא לשלוח יותר</Button>
                </DialogActions>
            </Dialog>
            {!report && tab !== 'history' && changes.length + logs.length > 0 && (
                <Button onClick={() => setTab('history')}>הצג היסטוריה</Button>
            )}
        </Box>
    );
}
