import React, { useMemo, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, Collapse, IconButton, Link, Paper, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { alpha } from '@mui/material/styles';
import { ContentCopy as CopyIcon, Download as DownloadIcon, ExpandLess, ExpandMore, ExpandMore as ExpandMoreIcon, NotificationsOff as MutedIcon, Tune as ActIcon, LightbulbOutlined as TipIcon } from '@mui/icons-material';
import { FindingActions } from './findingActions';
import { useSnackbar } from 'notistack';
import { Help } from './domainHelp';
import type { DnsRecord, Finding, IpInfo, ScanReport, Severity } from '../../types/domain';
import { ExpiryCell, Ltr, SeverityIcon, SourceChips } from './domainUi';
import { downloadCsv, fmtDate, SOURCE_STATUS_HE, SSL_STATUS_HE } from './domainFormat';

/** Tab contents of the domain page; each takes the scan report (backend domain_intel/scanner.py). */

const ORDER: Record<Severity, number> = { fail: 0, warn: 1, info: 2, ok: 3 };
const SOURCE_LABEL: Record<string, string> = {
    crtsh: 'crt.sh', certspotter: 'Cert Spotter', hackertarget: 'HackerTarget', wordlist: 'מילון שמות', axfr: 'AXFR',
    internetdb: 'Shodan InternetDB', cymru: 'Team Cymru', dnsbl: 'DNSBL', smtp: 'בדיקת SMTP', cloudflare: 'Cloudflare',
    securitytrails: 'SecurityTrails', virustotal: 'VirusTotal', otx: 'AlienVault OTX', safebrowsing: 'Safe Browsing',
    abuseipdb: 'AbuseIPDB',
};

export const Section: React.FC<{ title: React.ReactNode; children: React.ReactNode; action?: React.ReactNode }> = ({ title, children, action }) => (
    <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', mb: 1.5, gap: 1 }}>
            <Typography variant="subtitle1" fontWeight={700} component="div" sx={{ flexGrow: 1 }}>{title}</Typography>
            {action}
        </Box>
        {children}
    </Paper>
);

export const KV: React.FC<{ rows: [string, React.ReactNode][] }> = ({ rows }) => (
    <Table size="small">
        <TableBody>
            {rows.filter(([, v]) => v !== undefined).map(([k, v]) => (
                <TableRow key={k}>
                    <TableCell sx={{ width: 220, color: 'text.secondary', verticalAlign: 'top', borderBottomStyle: 'dashed' }}>{k}</TableCell>
                    <TableCell sx={{ borderBottomStyle: 'dashed' }}>{v === null || v === '' ? '—' : v}</TableCell>
                </TableRow>
            ))}
        </TableBody>
    </Table>
);

const Yes: React.FC<{ ok: boolean | null | undefined; yes?: string; no?: string; invert?: boolean }> = ({ ok, yes = 'כן', no = 'לא', invert }) => {
    if (ok === null || ok === undefined) return <Chip size="small" variant="outlined" label="לא ידוע" />;
    const good = invert ? !ok : ok;
    return <Chip size="small" color={good ? 'success' : 'error'} label={ok ? yes : no} />;
};

const TIER_COLOR = { action: 'error', improve: 'warning', info: 'info', ok: 'success', accepted: 'default' } as const;
const TIER_HE = { action: 'דורש טיפול', improve: 'מומלץ לשפר', info: 'מידע', ok: 'תקין', accepted: 'מקובל' } as const;
const OV_HE = { accepted: 'מקובל', level: 'רמה שונתה', mute: 'לא נשלח במייל' } as const;
const tierOf = (f: Finding) => f.tier || (f.severity === 'fail' ? 'action' : f.severity === 'warn' ? 'improve' : f.severity);

/** The ready fix of a finding (backend domain_intel/fixes.py): the record to copy. */
const FixBox: React.FC<{ fix: NonNullable<Finding['fix']> }> = ({ fix }) => {
    const { enqueueSnackbar } = useSnackbar();
    const copy = (v: string) => navigator.clipboard?.writeText(v).then(() => enqueueSnackbar('הועתק', { variant: 'success' }), () => undefined);
    return (
        <Box sx={{ mt: 0.75, p: 1, borderRadius: 1, bgcolor: 'action.hover', border: 1, borderColor: 'divider' }} data-testid="dom-fix">
            <Help k="fix"><Typography variant="caption" fontWeight={700} sx={{ cursor: 'help' }}>
                {fix.type === 'dns' ? `תיקון מוכן — רשומת ${fix.rtype}` : 'תיקון מוכן — כותרת בשרת'}</Typography></Help>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'auto 1fr auto', gap: 0.5, alignItems: 'center', mt: 0.5 }}>
                <Typography variant="caption" color="text.secondary">{fix.type === 'dns' ? 'שם' : 'כותרת'}</Typography>
                <Typography variant="body2" dir="ltr" sx={{ fontFamily: 'monospace', textAlign: 'left', wordBreak: 'break-all' }}>{fix.name}</Typography>
                <Tooltip title="העתקה"><IconButton size="small" onClick={() => copy(fix.name)}><CopyIcon sx={{ fontSize: 16 }} /></IconButton></Tooltip>
                <Typography variant="caption" color="text.secondary">ערך</Typography>
                <Typography variant="body2" dir="ltr" sx={{ fontFamily: 'monospace', textAlign: 'left', wordBreak: 'break-all' }}>{fix.value}</Typography>
                <Tooltip title="העתקה"><IconButton size="small" onClick={() => copy(fix.value)}><CopyIcon sx={{ fontSize: 16 }} /></IconButton></Tooltip>
            </Box>
            {fix.note && <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.25 }}>{fix.note}</Typography>}
        </Box>
    );
};

export const FindingsList: React.FC<{ findings: Finding[]; hideOk?: boolean }> = ({ findings, hideOk }) => {
    const actions = React.useContext(FindingActions);
    const order = { action: 0, improve: 1, info: 2, ok: 3, accepted: 4 } as const;
    const items = [...findings].filter(f => !hideOk || f.severity !== 'ok').sort((a, b) => order[tierOf(a)] - order[tierOf(b)] || ORDER[a.severity] - ORDER[b.severity]);
    if (!items.length) return <Typography variant="body2" color="text.secondary">אין ממצאים בקטגוריה זו.</Typography>;
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75 }}>
            {items.map((f, i) => {
                const t = tierOf(f);
                return (
                    <Box key={`${f.id}-${i}`} data-testid={`finding-${t}`} sx={theme => ({ display: 'flex', gap: 1, alignItems: 'flex-start', p: 1, borderRadius: 1,
                        bgcolor: t === 'action' ? alpha(theme.palette.error.main, 0.06) : t === 'improve' ? alpha(theme.palette.warning.main, 0.08) : undefined,
                        border: 1, borderColor: t === 'action' ? 'error.light' : t === 'improve' ? 'warning.light' : 'divider' })}>
                        <Box sx={{ pt: 0.25 }}><SeverityIcon severity={t === 'action' ? 'fail' : t === 'improve' ? 'warn' : t === 'accepted' ? 'info' : f.severity} /></Box>
                        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                            <Typography variant="body2" fontWeight={600}>{f.title}</Typography>
                            {f.detail && <Typography variant="caption" component="div" dir="auto" sx={{ wordBreak: 'break-word', color: 'text.secondary' }}>{f.detail}</Typography>}
                            {f.advice && <Typography variant="caption" component="div" sx={{ mt: 0.25 }}><TipIcon sx={{ fontSize: 14, verticalAlign: 'text-bottom', marginInlineEnd: 0.5 }} />{f.advice}</Typography>}
                            {f.fix && <FixBox fix={f.fix} />}
                        </Box>
                        <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 0.5 }}>
                            {t === 'accepted' ? <Chip size="small" variant="outlined" label="מקובל" />
                                : <Help k={`tier_${t}`}><Chip size="small" variant="outlined" color={TIER_COLOR[t]} label={TIER_HE[t]} sx={{ cursor: 'help' }} /></Help>}
                            {f.override && f.override.mode !== 'accepted' && <Tooltip title={[f.override.note, f.override.by].filter(Boolean).join(' · ')}>
                                <Chip size="small" variant="outlined" icon={f.override.mode === 'mute' ? <MutedIcon /> : undefined} label={OV_HE[f.override.mode]} sx={{ height: 20 }} /></Tooltip>}
                            {f.override?.mode === 'accepted' && (f.override.note || f.override.by) && <Typography variant="caption" color="text.secondary" sx={{ maxWidth: 220, textAlign: 'left' }}>
                                {[f.override.note, f.override.by, f.override.until ? `עד ${new Date(f.override.until).toLocaleDateString('he-IL')}` : ''].filter(Boolean).join(' · ')}</Typography>}
                            {actions && f.fp && f.severity !== 'ok' && <Tooltip title="מקובל / שינוי רמה / לא לשלוח במייל">
                                <IconButton size="small" onClick={() => actions.act(f)} aria-label="פעולות על הממצא" data-testid="finding-act"><ActIcon sx={{ fontSize: 18 }} /></IconButton></Tooltip>}
                        </Box>
                    </Box>
                );
            })}
        </Box>
    );
};

/** The overview's findings: «דורש טיפול» and «מומלץ לשפר» open, «מידע» and «תקין» folded. */
const TieredFindings: React.FC<{ findings: Finding[] }> = ({ findings }) => {
    const [open, setOpen] = React.useState<Record<string, boolean>>({ action: true, improve: true });
    const groups = (['action', 'improve', 'info', 'ok', 'accepted'] as const).map(t => [t, findings.filter(f => tierOf(f) === t)] as const).filter(([, l]) => l.length);
    if (!groups.length) return <Typography variant="body2" color="text.secondary">אין ממצאים.</Typography>;
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }}>
            {groups.map(([t, list]) => (
                <Box key={t} data-testid={`tier-${t}`}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, cursor: 'pointer', mb: 0.75 }} onClick={() => setOpen(o => ({ ...o, [t]: !o[t] }))}>
                        {t === 'accepted' ? <Tooltip title="ממצאים שסומנו «מקובל — כך צריך להיות»: לא נחשבים בציון ולא נשלחים במייל">
                            <Chip size="small" label={`מקובלים (${list.length})`} /></Tooltip>
                            : <Help k={`tier_${t}`}><Chip size="small" color={TIER_COLOR[t]} label={`${TIER_HE[t]} (${list.length})`} /></Help>}
                        {open[t] ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
                    </Box>
                    <Collapse in={!!open[t]}><FindingsList findings={list} /></Collapse>
                </Box>
            ))}
        </Box>
    );
};

const sectionFindings = (r: ScanReport, ...sections: string[]) => r.findings.filter(f => sections.includes(f.section));

const ipLabel = (info?: IpInfo) => info ? [info.as_name, info.country].filter(Boolean).join(' · ') : '';

const IpList: React.FC<{ ips: string[]; report: ScanReport }> = ({ ips, report }) => (
    <Box sx={{ display: 'flex', flexDirection: 'column' }}>
        {ips.map(ip => (
            <Tooltip key={ip} title={[report.ips[ip]?.ptr, ipLabel(report.ips[ip]), report.ips[ip]?.prefix].filter(Boolean).join(' | ')}>
                <Typography variant="body2" component="span"><Ltr mono>{ip}</Ltr>
                    {report.ips[ip]?.as_name && <Typography component="span" variant="caption" color="text.secondary"> — {report.ips[ip].as_name?.split(',')[0]}</Typography>}
                </Typography>
            </Tooltip>
        ))}
    </Box>
);

// --- overview ------------------------------------------------------------------------------------

export const OverviewTab: React.FC<{ report: ScanReport }> = ({ report }) => {
    const reg = report.registration;
    const primary = report.tls.find(t => t.host === report.primary_host);
    const sources = Object.entries(report.sources);
    const card = (title: string, body: React.ReactNode, help?: string) => (
        <Paper variant="outlined" sx={{ p: 1.5 }}>
            {help ? <Help k={help}><Typography variant="caption" color="text.secondary" sx={{ cursor: 'help', borderBottom: '1px dotted', borderColor: 'text.disabled' }}>{title}</Typography></Help>
                : <Typography variant="caption" color="text.secondary">{title}</Typography>}
            <Box sx={{ mt: 0.5 }}>{body}</Box>
        </Paper>
    );
    return (
        <>
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(4, 1fr)' }, gap: 1.5, mb: 2 }}>
                {card('רישום הדומיין', reg?.expires ? <ExpiryCell date={reg.expires} /> : <Typography variant="body2">{reg?.error || (reg?.expires_raw === 'N/A' ? 'ללא תאריך תפוגה' : '—')}</Typography>)}
                {card(`תעודת SSL${report.primary_host ? ` (${report.primary_host})` : ''}`, primary?.cert
                    ? <ExpiryCell date={primary.cert.not_after} bad={primary.status !== 'valid'} note={primary.status !== 'valid' ? SSL_STATUS_HE[primary.status] : primary.cert.issuer} />
                    : <Typography variant="body2">{report.primary_host ? SSL_STATUS_HE[primary?.status || ''] || '—' : 'אין אתר (דואר בלבד)'}</Typography>, 'ssl')}
                {card('בעלים', <Typography variant="body2" fontWeight={600}>{reg?.registrant?.name || reg?.registrant?.organization || (reg?.registrant_redacted ? 'מוסתר' : '—')}</Typography>, 'owner')}
                {card('רשם', <Typography variant="body2">{reg?.registrar || '—'}</Typography>, 'registrar')}
                {card('ספק DNS', <Typography variant="body2">{report.dns_provider || '—'} · {report.nameservers?.ns.length ?? 0} שרתים</Typography>, 'dns_provider')}
                {card('דואר', <Typography variant="body2">{report.mail?.providers.join(', ') || (report.mail?.mx.length ? report.mail.mx[0].host : 'אין MX')}</Typography>, 'mail')}
                {card('שמות פעילים באזור', <Typography variant="body2">{report.dns.hosts.length} שמות · {report.dns.records.length} רשומות</Typography>, 'hosts')}
                {card('כתובות IP', <Typography variant="body2">{Object.keys(report.ips).length} כתובות</Typography>, 'ips')}
            </Box>
            <Section title="מה למצוא ולתקן">
                <TieredFindings findings={report.findings} />
            </Section>
            <Section title="מקורות מידע בבדיקה זו">
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    {sources.map(([k, s]) => (
                        <Tooltip key={k} title={s.error || (s.count !== undefined ? `${s.count} תוצאות` : '')}>
                            <Chip size="small" variant={s.status === 'ok' ? 'filled' : 'outlined'}
                                color={s.status === 'ok' ? 'success' : s.status === 'error' ? 'error' : 'default'}
                                label={`${SOURCE_LABEL[k] || k}: ${SOURCE_STATUS_HE[s.status] || s.status}`} />
                        </Tooltip>
                    ))}
                </Box>
                {Object.keys(report.errors).length > 0 && (
                    <Alert severity="warning" sx={{ mt: 1 }}>
                        שלבים שלא הושלמו: {Object.entries(report.errors).map(([k, v]) => `${k}: ${v}`).join('; ')}
                    </Alert>
                )}
            </Section>
        </>
    );
};

// --- registration --------------------------------------------------------------------------------

export const RegistrationTab: React.FC<{ report: ScanReport }> = ({ report }) => {
    const reg = report.registration;
    const cf = report.dns.cloudflare;
    if (!reg) return <Alert severity="warning">נתוני רישום לא נאספו.</Alert>;
    const owner = reg.registrant || {};
    return (
        <>
            <FindingsList findings={sectionFindings(report, 'registration')} hideOk />
            <Box sx={{ mt: 2 }} />
            {reg.error && <Alert severity="warning" sx={{ mb: 2 }}>{reg.error}</Alert>}
            {report.is_subdomain && <Alert severity="info" sx={{ mb: 2 }}>נתוני הרישום של הדומיין הראשי <Ltr>{report.zone}</Ltr>.</Alert>}
            <Section title="בעלים">
                {reg.registrant_redacted && <Alert severity="info" sx={{ mb: 1 }}>פרטי הבעלים מוסתרים במרשם (שירות פרטיות / GDPR). מוצג מה שפורסם.</Alert>}
                <KV rows={[
                    ['שם', owner.name || null],
                    ['ארגון', owner.organization || null],
                    ['דוא"ל', owner.email ? <Ltr>{owner.email}</Ltr> : null],
                    ['טלפון', owner.phone ? <Ltr>{owner.phone}</Ltr> : null],
                    ['כתובת', owner.address || null],
                    ['מדינה', owner.country || null],
                ]} />
                {report.zone.endsWith('.il') && (
                    <Typography variant="caption" color="text.secondary">במרשם ISOC-IL (.il) לא מתפרסמים כתובת וטלפון של הבעלים.</Typography>
                )}
            </Section>
            <Section title="רישום">
                <KV rows={[
                    ['רשם', reg.registrar ? <>{reg.registrar}{reg.registrar_url && <> · <Link href={reg.registrar_url.startsWith('http') ? reg.registrar_url : `https://${reg.registrar_url}`} target="_blank" rel="noopener noreferrer"><Ltr>{reg.registrar_url}</Ltr></Link></>}</> : null],
                    ['מזהה IANA של הרשם', reg.registrar_iana_id || undefined],
                    ['פניות על שימוש לרעה', reg.registrar_abuse_email || reg.registrar_abuse_phone ? <Ltr>{[reg.registrar_abuse_email, reg.registrar_abuse_phone].filter(Boolean).join(' · ')}</Ltr> : undefined],
                    ['תאריך רישום', fmtDate(reg.created)],
                    ['עדכון אחרון', fmtDate(reg.updated)],
                    ['תאריך תפוגה', reg.expires ? <ExpiryCell date={reg.expires} /> : (reg.expires_raw || '—')],
                    ['העברה אחרונה', reg.transferred ? fmtDate(reg.transferred) : undefined],
                    ['סטטוס', reg.statuses?.length ? <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>{reg.statuses.map(s => <Chip key={s} size="small" label={s} />)}</Box> : null],
                    ['שרתי שמות במרשם', reg.nameservers?.length ? <Box>{reg.nameservers.map(n => <div key={n}><Ltr mono>{n}</Ltr></div>)}</Box> : null],
                    ['DNSSEC', reg.dnssec || null],
                    ['מקור הנתונים', reg.source === 'rdap' ? 'RDAP' : reg.source === 'whois' ? `WHOIS (${reg.server})` : null],
                ]} />
            </Section>
            {!!reg.contacts?.length && (
                <Section title="אנשי קשר">
                    <Table size="small">
                        <TableHead><TableRow><TableCell>תפקיד</TableCell><TableCell>שם</TableCell><TableCell>דוא"ל</TableCell><TableCell>טלפון</TableCell></TableRow></TableHead>
                        <TableBody>
                            {reg.contacts.map((c, i) => (
                                <TableRow key={i}>
                                    <TableCell>{({ admin: 'מנהל', administrative: 'מנהל', tech: 'טכני', technical: 'טכני', billing: 'חיוב' } as Record<string, string>)[c.role] || c.role}</TableCell>
                                    <TableCell>{c.name || c.organization || '—'}</TableCell>
                                    <TableCell><Ltr>{c.email || '—'}</Ltr></TableCell>
                                    <TableCell><Ltr>{c.phone || '—'}</Ltr></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Section>
            )}
            {cf && (
                <Section title={`Cloudflare (${cf.account_name})`}>
                    <KV rows={[
                        ['סטטוס האזור', cf.zone.status], ['חבילה', cf.zone.plan], ['חשבון', cf.zone.account],
                        ['שרתי שמות', (cf.zone.name_servers || []).join(', ')], ['DNSSEC', cf.zone.dnssec],
                        ['רשם מקורי', cf.zone.original_registrar], ['DNS מקורי', cf.zone.original_dnshost],
                        ['נוצר', fmtDate(cf.zone.created_on)],
                    ]} />
                </Section>
            )}
            {!!reg.history?.length && (
                <Section title="היסטוריית רישום">
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.25 }}>
                        {reg.history.map((h, i) => <Typography key={i} variant="body2"><Ltr>{h.date}</Ltr> — {h.action}</Typography>)}
                    </Box>
                </Section>
            )}
            {reg.raw && (
                <Accordion variant="outlined">
                    <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography fontWeight={600}>תשובת WHOIS המלאה</Typography></AccordionSummary>
                    <AccordionDetails>
                        <Box component="pre" dir="ltr" sx={{ fontSize: 12, whiteSpace: 'pre-wrap', m: 0, maxHeight: 500, overflow: 'auto' }}>{reg.raw}</Box>
                    </AccordionDetails>
                </Accordion>
            )}
        </>
    );
};

// --- DNS -----------------------------------------------------------------------------------------

export const DnsTab: React.FC<{ report: ScanReport }> = ({ report }) => {
    const [type, setType] = useState<string>('all');
    const [q, setQ] = useState('');
    const dns = report.dns;
    const types = useMemo(() => Array.from(new Set(dns.records.map(r => r.type))), [dns.records]);
    const records = dns.records.filter((r: DnsRecord) => (type === 'all' || r.type === type)
        && (!q || `${r.name} ${r.value}`.toLowerCase().includes(q.toLowerCase())));
    const exportCsv = () => downloadCsv(`${report.domain}-dns.csv`, [
        ['name', 'type', 'value', 'ttl', 'sources', 'proxied'],
        ...dns.records.map(r => [r.name, r.type, r.value, r.ttl, r.sources.join(' '), r.proxied === undefined ? '' : String(r.proxied)]),
    ]);
    return (
        <>
            <FindingsList findings={sectionFindings(report, 'dns')} hideOk />
            <Box sx={{ mt: 2 }} />
            {!dns.cloudflare && (
                <Alert severity="info" sx={{ mb: 2 }}>
                    רשימת השמות נאספה ממקורות ציבוריים ({dns.names_checked ?? '—'} שמות נבדקו): DNS, יומני תעודות, מילון שמות נפוצים ועוד.
                    רשימה מלאה ומדויקת של כל רשומות האזור אפשרית דרך אינטגרציית Cloudflare (או ספק ה-DNS).
                </Alert>
            )}
            <Section title={`שמות פעילים (${dns.hosts.length})`}>
                <TableContainer>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>שם</TableCell><TableCell>כתובות IP</TableCell><TableCell>CNAME</TableCell><TableCell>מקור</TableCell></TableRow></TableHead>
                        <TableBody>
                            {dns.hosts.map(h => (
                                <TableRow key={h.name}>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}><Ltr mono>{h.name}</Ltr>{h.proxied && <Chip size="small" label="Proxy" color="warning" sx={{ mr: 1, height: 18 }} />}</TableCell>
                                    <TableCell><IpList ips={[...h.a, ...h.aaaa]} report={report} /></TableCell>
                                    <TableCell>{h.cname.length ? <Ltr mono>{h.cname.join(' → ')}</Ltr> : '—'}</TableCell>
                                    <TableCell><SourceChips sources={h.sources} /></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            </Section>
            <Section title={`כל הרשומות (${dns.records.length})`} action={<Button size="small" startIcon={<DownloadIcon />} onClick={exportCsv}>CSV</Button>}>
                <Box sx={{ display: 'flex', gap: 1, mb: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Chip label="הכל" color={type === 'all' ? 'primary' : 'default'} onClick={() => setType('all')} />
                    {types.map(t => <Chip key={t} label={`${t} (${dns.records.filter(r => r.type === t).length})`} color={type === t ? 'primary' : 'default'} onClick={() => setType(t)} />)}
                    <TextField size="small" placeholder="חיפוש" value={q} onChange={e => setQ(e.target.value)} sx={{ mr: 'auto', minWidth: 200 }} />
                </Box>
                <TableContainer sx={{ maxHeight: 600 }}>
                    <Table size="small" stickyHeader>
                        <TableHead><TableRow><TableCell>שם</TableCell><TableCell>סוג</TableCell><TableCell>ערך</TableCell><TableCell>TTL</TableCell><TableCell>מקור</TableCell></TableRow></TableHead>
                        <TableBody>
                            {records.map((r, i) => (
                                <TableRow key={`${r.name}-${r.type}-${r.value}-${i}`}>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}><Ltr mono>{r.name}</Ltr></TableCell>
                                    <TableCell><Chip size="small" label={r.type} /></TableCell>
                                    <TableCell sx={{ maxWidth: 520 }}>
                                        <Ltr mono>{r.value}</Ltr>
                                        {(r.type === 'A' || r.type === 'AAAA') && report.ips[r.value]?.as_name && (
                                            <Typography variant="caption" color="text.secondary" component="div">{ipLabel(report.ips[r.value])}</Typography>
                                        )}
                                        {r.proxied && <Chip size="small" label="Proxy" color="warning" sx={{ height: 18 }} />}
                                    </TableCell>
                                    <TableCell>{r.ttl ?? '—'}</TableCell>
                                    <TableCell><SourceChips sources={r.sources} /></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            </Section>
            {dns.stale.length > 0 && (
                <Section title={`שמות שנראו בעבר ואינם קיימים (${dns.stale.length})`}>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                        {dns.stale.map(s => <Box key={s.name} sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><Ltr mono>{s.name}</Ltr><SourceChips sources={s.sources} /></Box>)}
                    </Box>
                </Section>
            )}
            {dns.wildcard.length > 0 && <Alert severity="info" sx={{ mb: 2 }}>באזור מוגדרת רשומת Wildcard שמפנה ל-<Ltr mono>{dns.wildcard.join(', ')}</Ltr></Alert>}
            {report.history.securitytrails?.a_history?.length ? (
                <Section title="היסטוריית כתובות IP (SecurityTrails)">
                    <Table size="small">
                        <TableHead><TableRow><TableCell>כתובות</TableCell><TableCell>ארגון</TableCell><TableCell>מתאריך</TableCell><TableCell>עד תאריך</TableCell></TableRow></TableHead>
                        <TableBody>
                            {report.history.securitytrails.a_history.map((h, i) => (
                                <TableRow key={i}><TableCell><Ltr mono>{h.ips.join(', ')}</Ltr></TableCell><TableCell>{(h.organizations || []).join(', ')}</TableCell>
                                    <TableCell>{h.first_seen}</TableCell><TableCell>{h.last_seen}</TableCell></TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Section>
            ) : null}
            {report.history.otx?.records?.length ? (
                <Section title={`Passive DNS — AlienVault OTX (${report.history.otx.records.length})`}>
                    <TableContainer sx={{ maxHeight: 400 }}>
                        <Table size="small" stickyHeader>
                            <TableHead><TableRow><TableCell>שם</TableCell><TableCell>סוג</TableCell><TableCell>כתובת</TableCell><TableCell>נצפה לראשונה</TableCell><TableCell>לאחרונה</TableCell></TableRow></TableHead>
                            <TableBody>
                                {report.history.otx.records.map((r, i) => (
                                    <TableRow key={i}><TableCell><Ltr mono>{r.hostname}</Ltr></TableCell><TableCell>{r.type}</TableCell>
                                        <TableCell><Ltr mono>{r.address}</Ltr></TableCell><TableCell>{fmtDate(r.first)}</TableCell><TableCell>{fmtDate(r.last)}</TableCell></TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </TableContainer>
                </Section>
            ) : null}
        </>
    );
};

// --- mail ----------------------------------------------------------------------------------------

export const MailTab: React.FC<{ report: ScanReport }> = ({ report }) => {
    const m = report.mail;
    if (!m) return <Alert severity="warning">בדיקת הדואר לא הושלמה.</Alert>;
    const blIps = Object.entries(m.blacklists?.ips || {});
    return (
        <>
            <FindingsList findings={sectionFindings(report, 'mail')} hideOk />
            <Box sx={{ mt: 2 }} />
            <Section title={`שרתי דואר נכנס — MX (${m.mx.length})`}>
                {m.null_mx ? <Typography>הדומיין מוגדר כלא מקבל דואר (Null MX).</Typography> : !m.mx.length ? <Typography>אין רשומות MX.</Typography> : (
                    <Table size="small">
                        <TableHead><TableRow><TableCell>עדיפות</TableCell><TableCell>שרת</TableCell><TableCell>כתובות</TableCell><TableCell>PTR</TableCell><TableCell>ספק</TableCell></TableRow></TableHead>
                        <TableBody>
                            {m.mx.map(x => (
                                <TableRow key={x.host}>
                                    <TableCell>{x.preference}</TableCell>
                                    <TableCell><Ltr mono>{x.host}</Ltr>{x.is_cname && <Chip size="small" color="warning" label="CNAME" sx={{ mr: 1 }} />}</TableCell>
                                    <TableCell>{x.addresses?.length ? <IpList ips={x.addresses} report={report} /> : <Chip size="small" color="error" label="לא קיים" />}</TableCell>
                                    <TableCell>{Object.entries(x.ptr || {}).map(([ip, p]) => (
                                        <div key={ip}><Ltr mono>{p.name || '—'}</Ltr> {p.name && !p.fcrdns && <Chip size="small" label="לא תואם" sx={{ height: 18 }} />}</div>
                                    ))}</TableCell>
                                    <TableCell>{x.provider || '—'}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                )}
            </Section>
            {m.smtp.length > 0 && (
                <Section title="בדיקת SMTP (פורט 25)">
                    <Table size="small">
                        <TableHead><TableRow><TableCell>שרת</TableCell><TableCell>באנר</TableCell><TableCell>STARTTLS</TableCell><TableCell>תעודה</TableCell></TableRow></TableHead>
                        <TableBody>
                            {m.smtp.map(s => (
                                <TableRow key={s.host}>
                                    <TableCell><Ltr mono>{s.host}</Ltr></TableCell>
                                    <TableCell sx={{ maxWidth: 360 }}>{s.error ? <Typography variant="body2" color="error">{s.error}</Typography> : <Ltr mono>{s.banner}</Ltr>}</TableCell>
                                    <TableCell>{s.error ? '—' : <Yes ok={s.starttls} />}</TableCell>
                                    <TableCell>{s.tls?.cert ? <>
                                        <Chip size="small" color={s.tls.status === 'valid' ? 'success' : 'warning'} label={SSL_STATUS_HE[s.tls.status || ''] || s.tls.status} />
                                        <Typography variant="caption" component="div">{s.tls.cert.issuer} · עד {fmtDate(s.tls.cert.not_after)} · {s.tls.protocol}</Typography>
                                    </> : '—'}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Section>
            )}
            <Section title="SPF">
                <KV rows={[
                    ['רשומה', m.spf.record ? <Ltr mono>{m.spf.record}</Ltr> : null],
                    ['מדיניות לשולחים אחרים', m.spf.all || null],
                    ['שאילתות DNS (מקסימום 10)', m.spf.record ? <Chip size="small" color={m.spf.lookups > 10 ? 'error' : m.spf.lookups > 8 ? 'warning' : 'success'} label={m.spf.lookups} /> : null],
                    ['include', m.spf.includes.length ? <Ltr mono>{m.spf.includes.join(', ')}</Ltr> : null],
                    ['שגיאות', m.spf.errors.length ? m.spf.errors.join('; ') : undefined],
                ]} />
                {m.spf.records.length > 1 && <Alert severity="error" sx={{ mt: 1 }}>נמצאו {m.spf.records.length} רשומות SPF: {m.spf.records.join(' | ')}</Alert>}
            </Section>
            <Section title="DMARC">
                <KV rows={[
                    ['רשומה', m.dmarc.record ? <Ltr mono>{m.dmarc.record}</Ltr> : null],
                    ['נמצאה ב-', m.dmarc.record ? <Ltr>_dmarc.{m.dmarc.from}</Ltr> : undefined],
                    ['מדיניות (p)', m.dmarc.tags.p || null],
                    ['מדיניות לתת-דומיינים (sp)', m.dmarc.tags.sp || undefined],
                    ['אחוז (pct)', m.dmarc.tags.pct || undefined],
                    ['דוחות מצטברים (rua)', m.dmarc.tags.rua ? <Ltr mono>{m.dmarc.tags.rua}</Ltr> : undefined],
                    ['דוחות כשל (ruf)', m.dmarc.tags.ruf ? <Ltr mono>{m.dmarc.tags.ruf}</Ltr> : undefined],
                ]} />
            </Section>
            <Section title="DKIM, MTA-STS, TLS-RPT, BIMI">
                <KV rows={[
                    ['DKIM (סלקטורים נפוצים)', m.dkim.length ? <Box>{m.dkim.map(d => (
                        <div key={d.selector}><b dir="ltr">{d.selector}</b>{d.cname.length ? <> → <Ltr mono>{d.cname[0]}</Ltr></> : null}
                            {d.key_bits ? ` · ${d.key_bits} bit` : ''}{d.revoked ? ' · מבוטל' : ''}</div>
                    ))}</Box> : 'לא נמצא'],
                    ['MTA-STS', m.mta_sts.record ? <><Ltr mono>{m.mta_sts.record}</Ltr>{m.mta_sts.policy && <div>mode: <b>{m.mta_sts.policy.mode}</b></div>}{m.mta_sts.error && <Typography color="error" variant="body2">{m.mta_sts.error}</Typography>}</> : null],
                    ['TLS-RPT', m.tls_rpt ? <Ltr mono>{m.tls_rpt}</Ltr> : null],
                    ['BIMI', m.bimi ? <Ltr mono>{m.bimi}</Ltr> : null],
                ]} />
            </Section>
            {(blIps.length > 0 || m.blacklists?.domain?.length > 0) && (
                <Section title="רשימות שחורות (DNSBL)">
                    <Table size="small">
                        <TableHead><TableRow><TableCell>כתובת / דומיין</TableCell><TableCell>תוצאות</TableCell></TableRow></TableHead>
                        <TableBody>
                            {[...blIps, [report.zone, m.blacklists.domain] as [string, typeof m.blacklists.domain]].map(([target, rows]) => (
                                <TableRow key={target}>
                                    <TableCell><Ltr mono>{target}</Ltr></TableCell>
                                    <TableCell><Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>{rows.map(r => (
                                        <Tooltip key={r.list} title={r.codes?.join(', ') || ''}>
                                            <Chip size="small" variant={r.listed ? 'filled' : 'outlined'} color={r.listed ? 'error' : r.listed === null ? 'default' : 'success'}
                                                label={`${r.list}${r.listed ? ' — רשום!' : r.listed === null ? ' — לא ידוע' : ''}`} />
                                        </Tooltip>
                                    ))}</Box></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Section>
            )}
        </>
    );
};

// --- web / TLS -----------------------------------------------------------------------------------

export const WebTab: React.FC<{ report: ScanReport }> = ({ report }) => (
    <>
        <FindingsList findings={sectionFindings(report, 'web')} hideOk />
        <Box sx={{ mt: 2 }} />
        <Section title={`תעודות SSL (${report.tls.length} שמות)`}>
            {!report.tls.length ? <Typography>אין שמות עם כתובת IP לבדיקה.</Typography> : (
                <TableContainer>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>שם</TableCell><TableCell>סטטוס</TableCell><TableCell>תוקף</TableCell><TableCell>מנפיק</TableCell><TableCell>פרטים</TableCell></TableRow></TableHead>
                        <TableBody>
                            {report.tls.map(t => (
                                <TableRow key={t.host}>
                                    <TableCell><Ltr mono>{t.host}</Ltr>{t.host === report.primary_host && <Chip size="small" label="ראשי" sx={{ mr: 1, height: 18 }} />}</TableCell>
                                    <TableCell><Tooltip title={t.error || ''}><Chip size="small" color={t.status === 'valid' ? 'success' : ['unreachable', 'no_tls'].includes(t.status) ? 'default' : 'error'} label={SSL_STATUS_HE[t.status] || t.status} /></Tooltip></TableCell>
                                    <TableCell>{t.cert ? <ExpiryCell date={t.cert.not_after} bad={t.status === 'expired'} /> : '—'}</TableCell>
                                    <TableCell>{t.cert?.issuer || '—'}</TableCell>
                                    <TableCell>
                                        {t.cert && (<>
                                            <Typography variant="caption" component="div">
                                                {t.protocol} · {t.cert.key}{t.cert.key_bits ? ` ${t.cert.key_bits}` : ''} · {t.cert.signature_hash} ·{' '}
                                                <Tooltip title={<span dir="ltr">{t.cert.sans.join(', ')}</span>}>
                                                    <u style={{ cursor: 'help' }}>{t.cert.sans.length} שמות בתעודה</u>
                                                </Tooltip>
                                            </Typography>
                                            {t.status === 'hostname_mismatch' && (
                                                <Typography variant="caption" color="error" component="div">
                                                    התעודה שייכת ל-<Ltr mono>{t.cert.subject}</Ltr> ואינה כוללת את <Ltr mono>{t.host}</Ltr>
                                                </Typography>
                                            )}
                                        </>)}
                                        {t.versions && (
                                            <Box sx={{ display: 'flex', gap: 0.5, mt: 0.5 }}>
                                                {Object.entries(t.versions).map(([v, on]) => (
                                                    <Chip key={v} size="small" sx={{ height: 18, fontSize: 11 }} label={v}
                                                        color={on === null ? 'default' : on ? (v === 'TLSv1.0' || v === 'TLSv1.1' ? 'warning' : 'success') : 'default'}
                                                        variant={on ? 'filled' : 'outlined'} />
                                                ))}
                                            </Box>
                                        )}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            )}
        </Section>
        {report.tls.filter(t => t.cert && t.host === report.primary_host).map(t => (
            <Section key={t.host} title={`פרטי התעודה — ${t.host}`}>
                <KV rows={[
                    ['נושא (CN)', <Ltr mono>{t.cert!.subject}</Ltr>],
                    ['מנפיק', `${t.cert!.issuer || ''}${t.cert!.issuer_cn ? ` (${t.cert!.issuer_cn})` : ''}`],
                    ['בתוקף מ-', fmtDate(t.cert!.not_before)],
                    ['בתוקף עד', <ExpiryCell date={t.cert!.not_after} />],
                    ['שמות בתעודה (SAN)', <Ltr mono>{t.cert!.sans.join(', ')}</Ltr>],
                    ['מספר סידורי', <Ltr mono>{t.cert!.serial}</Ltr>],
                    ['טביעת אצבע SHA-256', <Ltr mono>{t.cert!.sha256}</Ltr>],
                    ['הצפנה', `${t.protocol} · ${t.cipher}`],
                ]} />
            </Section>
        ))}
        {report.web.map(w => (
            <Section key={w.host} title={`אתר — ${w.host}`}>
                <KV rows={[
                    ['HTTP → HTTPS', w.http?.error ? w.http.error : <Yes ok={w.http?.redirects_to_https} yes="מפנה" no={`לא מפנה (${w.http?.status ?? '—'})`} />],
                    ['כתובת סופית', w.https?.final_url ? <Link href={w.https.final_url} target="_blank" rel="noopener noreferrer"><Ltr>{w.https.final_url}</Ltr></Link> : (w.https?.error || null)],
                    ['קוד תשובה', w.https?.status ?? null],
                    ['כותרת הדף', w.https?.title || undefined],
                    ['שרת', w.https?.server ? <Ltr>{w.https.server}{w.https.powered_by ? ` · ${w.https.powered_by}` : ''}</Ltr> : undefined],
                    ...Object.entries(w.https?.headers || {}).map(([k, v]) => [k, v ? <Ltr mono>{v.length > 160 ? `${v.slice(0, 160)}…` : v}</Ltr> : <Chip size="small" variant="outlined" label="חסר" />] as [string, React.ReactNode]),
                ]} />
            </Section>
        ))}
    </>
);

// --- name servers --------------------------------------------------------------------------------

export const NameserversTab: React.FC<{ report: ScanReport }> = ({ report }) => {
    const ns = report.nameservers;
    if (!ns) return <Alert severity="warning">בדיקת שרתי השמות לא הושלמה.</Alert>;
    const axfr = report.dns.axfr;
    return (
        <>
            <FindingsList findings={sectionFindings(report, 'nameservers')} hideOk />
            <Box sx={{ mt: 2 }} />
            <Section title={`שרתי שמות (${ns.ns.length})`}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>שרת</TableCell><TableCell>כתובת</TableCell><TableCell>עונה</TableCell><TableCell>מוסמך</TableCell><TableCell>SOA serial</TableCell><TableCell>רקורסיה פתוחה</TableCell></TableRow></TableHead>
                    <TableBody>
                        {ns.servers.map(s => (
                            <TableRow key={`${s.name}-${s.ip}`}>
                                <TableCell><Ltr mono>{s.name}</Ltr></TableCell>
                                <TableCell><IpList ips={[s.ip]} report={report} /></TableCell>
                                <TableCell><Yes ok={s.responds} /></TableCell>
                                <TableCell><Yes ok={s.authoritative} /></TableCell>
                                <TableCell><Ltr mono>{s.serial ?? '—'}</Ltr></TableCell>
                                <TableCell><Yes ok={s.recursion} invert yes="פתוחה!" no="סגורה" /></TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Section>
            <Section title="האצלה ו-DNSSEC">
                <KV rows={[
                    [`שרתים באזור האב (${ns.parent.zone})`, ns.parent.ns.length ? <Ltr mono>{ns.parent.ns.join(', ')}</Ltr> : (ns.parent.error || '—')],
                    ['SOA serial זהה בכל השרתים', <Yes ok={ns.consistent_serial} />],
                    ['רשתות שונות', ns.subnets],
                    ['DNSSEC', ns.dnssec.signed ? (ns.dnssec.valid ? 'חתום ותקין' : `חתום, לא תקין${ns.dnssec.error ? ` (${ns.dnssec.error})` : ''}`) : 'לא חתום'],
                    ['רשומות DS אצל הרשם', ns.dnssec.ds.length ? <Ltr mono>{ns.dnssec.ds.join(' | ')}</Ltr> : 'אין'],
                    ['מפתחות DNSKEY', ns.dnssec.dnskey || '—'],
                    ['העברת אזור (AXFR)', axfr ? (axfr.open.length ? <Chip size="small" color="error" label={`פתוחה ב-${axfr.open.join(', ')}`} /> : <Chip size="small" color="success" label="חסומה בכל השרתים" />) : 'לא נבדק'],
                ]} />
            </Section>
            {report.dns.apex.SOA?.values?.[0] && (
                <Section title="רשומת SOA"><Ltr mono>{report.dns.apex.SOA.values[0]}</Ltr></Section>
            )}
        </>
    );
};

// --- security ------------------------------------------------------------------------------------

export const SecurityTab: React.FC<{ report: ScanReport }> = ({ report }) => {
    const vt = report.reputation.virustotal;
    const sb = report.reputation.safebrowsing;
    const ips = Object.entries(report.ips);
    return (
        <>
            <FindingsList findings={sectionFindings(report, 'security')} />
            <Box sx={{ mt: 2 }} />
            <Section title="מוניטין">
                <KV rows={[
                    ['VirusTotal', vt ? (vt.found ? <>
                        <Chip size="small" color={vt.stats?.malicious ? 'error' : vt.stats?.suspicious ? 'warning' : 'success'}
                            label={`${vt.stats?.malicious ?? 0} זדוני · ${vt.stats?.suspicious ?? 0} חשוד · ${vt.stats?.harmless ?? 0} נקי`} />
                        {vt.categories?.length ? <Typography variant="caption" component="div">קטגוריות: {vt.categories.join(', ')}</Typography> : null}
                        {vt.link && <Link href={vt.link} target="_blank" rel="noopener noreferrer" variant="caption">פתח ב-VirusTotal</Link>}
                    </> : 'לא נמצא ב-VirusTotal') : 'לא מוגדר (אינטגרציות)'],
                    ['Google Safe Browsing', sb ? (sb.matches.length ? <Chip size="small" color="error" label={sb.matches.map(m => m.type).join(', ')} /> : <Chip size="small" color="success" label="נקי" />) : 'לא מוגדר (אינטגרציות)'],
                ]} />
            </Section>
            <Section title={`כתובות IP (${ips.length})`}>
                <TableContainer>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>כתובת</TableCell><TableCell>PTR</TableCell><TableCell>רשת / ASN</TableCell><TableCell>פורטים פתוחים (Shodan)</TableCell><TableCell>פגיעויות</TableCell>{ips.some(([, i]) => i.abuseipdb) && <TableCell>AbuseIPDB</TableCell>}</TableRow></TableHead>
                        <TableBody>
                            {ips.map(([ip, info]) => (
                                <TableRow key={ip}>
                                    <TableCell><Ltr mono>{ip}</Ltr></TableCell>
                                    <TableCell><Ltr mono>{info.ptr || '—'}</Ltr></TableCell>
                                    <TableCell>
                                        <Typography variant="body2">{info.as_name || '—'}</Typography>
                                        <Typography variant="caption" color="text.secondary">{[info.asn && `AS${info.asn}`, info.prefix, info.country].filter(Boolean).join(' · ')}</Typography>
                                    </TableCell>
                                    <TableCell>
                                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                                            {(info.internetdb?.ports || []).map(p => (
                                                <Chip key={p} size="small" sx={{ height: 20 }} label={p}
                                                    color={info.risky_ports?.some(r => r.startsWith(`${p} `)) ? 'error' : 'default'} />
                                            ))}
                                            {!info.internetdb && <Typography variant="caption" color="text.secondary">אין מידע</Typography>}
                                        </Box>
                                    </TableCell>
                                    <TableCell>
                                        {info.internetdb?.vulns?.length ? (
                                            <Tooltip title={info.internetdb.vulns.join(', ')}><Chip size="small" color="warning" label={`${info.internetdb.vulns.length} CVE`} /></Tooltip>
                                        ) : '—'}
                                    </TableCell>
                                    {ips.some(([, i]) => i.abuseipdb) && <TableCell>{info.abuseipdb ? `${info.abuseipdb.score}% (${info.abuseipdb.reports})` : '—'}</TableCell>}
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
                <Typography variant="caption" color="text.secondary">
                    הפורטים והפגיעויות מ-Shodan InternetDB (סריקה פסיבית של Shodan, ייתכן שאינה עדכנית). השרת שלנו לא סורק פורטים.
                </Typography>
            </Section>
        </>
    );
};
