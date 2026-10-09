/**
 * «אבטחה» of one customer (docs/m365/SECURITY.md): Secure Score with the improvement actions, identity & 2FA, sign-ins
 * (countries, failures, password spray, legacy protocols, sign-ins from abroad), the suspicious events, risky users,
 * Microsoft Defender alerts, inbox rules forwarding outside, risky app consents and notable changes. A part the tenant
 * did not allow (permission / P1 / P2 / Defender / Intune) says what it needs.
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, LinearProgress, Paper, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography,
} from '@mui/material';
import { OpenInNew } from '@mui/icons-material';
import { api } from '../../api/client';
import type { M365Insight } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { M365Events } from './M365Events';
import { M365Security } from './M365Security';
import { Needs, Section, SevChip, Sparkline } from './m365Insight';
import { ago, countryName, dt, flag, scoreColor } from './m365Util';

const COST: Record<string, string> = { Low: 'נמוכה', Moderate: 'בינונית', High: 'גבוהה' };
const T: React.FC<{ head: string[]; children: React.ReactNode; max?: number }> = ({ head, children, max = 320 }) => (
    <Paper variant="outlined" sx={{ borderRadius: 2, maxHeight: max, overflow: 'auto' }}>
        <Table size="small" stickyHeader><TableHead><TableRow>{head.map(h => <TableCell key={h}>{h}</TableCell>)}</TableRow></TableHead><TableBody>{children}</TableBody></Table>
    </Paper>
);

export const M365SecurityCenter: React.FC<{ tenant: number }> = ({ tenant }) => {
    const [d, setD] = useState<M365Insight | null>(null);
    const [error, setError] = useState('');
    useEffect(() => { api.m365Insights(tenant).then(setD).catch(e => setError(apiErrorText(e, 'שגיאה'))); }, [tenant]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const sec = d.security || {};
    const caps = d.capabilities || {};
    const ss = sec.secure_score;
    const si = sec.signins;
    const def = sec.defender;
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, alignItems: 'start' }} data-testid="m365-security-center">
            <Section title="Secure Score" span testid="m365-secure-score"
                actions={<Button size="small" href="https://security.microsoft.com/securescore" target="_blank" rel="noreferrer" endIcon={<OpenInNew fontSize="small" />}>ב-Defender</Button>}>
                {!ss ? <Needs part="secure_score">אין Secure Score.</Needs> : (
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '260px 1fr' } }}>
                        <Box>
                            <Typography variant="h3" fontWeight={800} color={scoreColor(ss.pct)}>{ss.pct}%</Typography>
                            <Typography variant="body2" color="text.secondary">{ss.score} מתוך {ss.max} נקודות{ss.avg_all ? ` · ממוצע הארגונים ב-Microsoft: ${ss.avg_all}` : ''}</Typography>
                            <LinearProgress variant="determinate" value={ss.pct} sx={{ height: 8, borderRadius: 4, my: 1, '& .MuiLinearProgress-bar': { bgcolor: scoreColor(ss.pct) } }} />
                            <Sparkline values={ss.history.map(h => h.score)} labels={ss.history.map(h => h.date)} />
                            <Typography variant="caption" color="text.secondary">נכון ל-{ss.date}</Typography>
                        </Box>
                        <Box>
                            <Typography variant="body2" fontWeight={700} gutterBottom>הפעולות שיעלו את הציון הכי הרבה</Typography>
                            {ss.actions.length ? (
                                <T head={['פעולה', 'קטגוריה', 'נקודות', 'מאמץ / השפעה על משתמשים', '']}>
                                    {ss.actions.map(a => (
                                        <TableRow key={a.id}>
                                            <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{a.title}</TableCell>
                                            <TableCell>{a.category}</TableCell>
                                            <TableCell><b>+{a.gain}</b></TableCell>
                                            <TableCell>{COST[a.cost || ''] || a.cost || '—'} / {COST[a.impact || ''] || a.impact || '—'}</TableCell>
                                            <TableCell>{a.url && <Button size="small" href={a.url} target="_blank" rel="noreferrer" sx={{ minWidth: 0 }} aria-label="פתיחה"><OpenInNew fontSize="small" /></Button>}</TableCell>
                                        </TableRow>
                                    ))}
                                </T>
                            ) : <Typography variant="body2" color="text.secondary">כל הפעולות בוצעו 👍</Typography>}
                        </Box>
                    </Box>
                )}
            </Section>

            <Box sx={{ gridColumn: { lg: '1 / -1' } }}><M365Security tenant={tenant} /></Box>

            <Section title={`כניסות ב-${si?.days || 7} הימים האחרונים`} span testid="m365-signins"
                actions={<Button size="small" href="https://entra.microsoft.com/#view/Microsoft_AAD_IAM/SignInEventsV3Blade" target="_blank" rel="noreferrer" endIcon={<OpenInNew fontSize="small" />}>יומן הכניסות</Button>}>
                {!si ? <Needs part="sign_ins">אין יומן כניסות.</Needs> : (
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr', xl: '1.2fr 1fr 1fr' } }}>
                        <Box>
                            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                                <Chip label={`${si.total} כניסות`} /><Chip color="success" variant="outlined" label={`${si.success} הצליחו`} />
                                <Chip color={si.failed ? 'warning' : 'default'} variant="outlined" label={`${si.failed} נכשלו`} />
                                <Chip color={si.foreign_success ? 'error' : 'default'} variant={si.foreign_success ? 'filled' : 'outlined'} label={`${si.foreign_success} מחו״ל`} />
                                <Chip color={si.legacy ? 'warning' : 'default'} variant="outlined" label={`${si.legacy} בפרוטוקול ישן`} />
                            </Box>
                            {si.truncated && <Alert severity="info" sx={{ mb: 1 }}>נקראו רק {si.total} הכניסות האחרונות.</Alert>}
                            <Typography variant="body2" fontWeight={700} gutterBottom>לפי מדינה (מותרות: {si.allowed.join(', ') || '—'})</Typography>
                            <T head={['מדינה', 'הצליחו', 'נכשלו']} max={260}>
                                {si.countries.map(c => (
                                    <TableRow key={c.country} sx={{ bgcolor: !c.allowed && c.success ? 'rgba(208,59,59,.08)' : undefined }}>
                                        <TableCell>{flag(c.country)} {countryName(c.country)} {!c.allowed && c.success ? <Chip size="small" color="error" label="חריג" sx={{ height: 18, ml: 0.5 }} /> : null}</TableCell>
                                        <TableCell>{c.success}</TableCell><TableCell>{c.failed}</TableCell>
                                    </TableRow>
                                ))}
                            </T>
                        </Box>
                        <Box>
                            <Typography variant="body2" fontWeight={700} gutterBottom>כניסות מוצלחות מחו״ל</Typography>
                            {si.foreign.length ? (
                                <T head={['משתמש', 'מאיפה', 'מתי']} max={260}>
                                    {si.foreign.map((f, i) => (
                                        <TableRow key={i}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{f.upn}</TableCell>
                                            <TableCell>{flag(f.country)} {countryName(f.country)}{f.city ? ` · ${f.city}` : ''}<Typography variant="caption" display="block" color="text.secondary" dir="ltr">{f.ip} · {f.app}</Typography></TableCell>
                                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{ago(f.time)}</TableCell></TableRow>
                                    ))}
                                </T>
                            ) : <Typography variant="body2" color="text.secondary">אין 👍</Typography>}
                            {si.legacy_users.length > 0 && <Alert severity="warning" sx={{ mt: 1 }}>פרוטוקולים ישנים (עוקפים 2FA): {si.legacy_users.join(', ')}</Alert>}
                        </Box>
                        <Box>
                            <Typography variant="body2" fontWeight={700} gutterBottom>הכי הרבה כניסות כושלות</Typography>
                            {si.top_failed.length ? (
                                <T head={['משתמש', 'כשלונות']} max={160}>{si.top_failed.map(f => <TableRow key={f.upn}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{f.upn}</TableCell><TableCell>{f.count}</TableCell></TableRow>)}</T>
                            ) : <Typography variant="body2" color="text.secondary">אין</Typography>}
                            {si.spray_ips.length > 0 && <>
                                <Typography variant="body2" fontWeight={700} sx={{ mt: 1.5 }} gutterBottom>כתובות שניסו כמה משתמשים</Typography>
                                <T head={['כתובת IP', 'משתמשים']} max={140}>{si.spray_ips.map(f => <TableRow key={f.ip}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{f.ip}</TableCell><TableCell>{f.users}</TableCell></TableRow>)}</T>
                            </>}
                            <Typography variant="body2" fontWeight={700} sx={{ mt: 1.5 }} gutterBottom>אפליקציות</Typography>
                            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>{si.apps.map(a => <Chip key={a.app} size="small" variant="outlined" label={`${a.app} · ${a.count}`} />)}</Box>
                        </Box>
                    </Box>
                )}
            </Section>

            <Section title="אירועים חשודים" span testid="m365-events-section">
                <M365Events tenant={tenant} days={30} compact />
            </Section>

            <Section title={`משתמשים בסיכון${sec.risky_users ? ` (${sec.risky_users.length})` : ''}`}>
                {!caps.risky_users ? <Needs part="risky_users" /> : sec.risky_users?.length ? (
                    <T head={['משתמש', 'רמה', 'מצב', 'עודכן']}>
                        {sec.risky_users.map(r => <TableRow key={r.upn}><TableCell>{r.name}<Typography variant="caption" display="block" dir="ltr" color="text.secondary">{r.upn}</Typography></TableCell>
                            <TableCell><SevChip s={r.level === 'high' ? 'high' : r.level === 'low' ? 'low' : 'medium'} /> {r.level}</TableCell><TableCell>{r.state}</TableCell><TableCell>{ago(r.updated)}</TableCell></TableRow>)}
                    </T>
                ) : <Alert severity="success">אין משתמשים בסיכון לפי Microsoft</Alert>}
            </Section>

            <Section title={`Microsoft Defender${def ? ` — ${def.open} פתוחות` : ''}`}
                actions={<Button size="small" href="https://security.microsoft.com/alerts" target="_blank" rel="noreferrer" endIcon={<OpenInNew fontSize="small" />}>התראות</Button>}>
                {!def ? <Needs part="defender" /> : def.alerts.length ? (
                    <T head={['התראה', 'חומרה', 'מצב', 'מתי']}>
                        {def.alerts.map(a => <TableRow key={a.id}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{a.url ? <a href={a.url} target="_blank" rel="noreferrer">{a.title}</a> : a.title}
                            {a.users.length ? <Typography variant="caption" display="block" color="text.secondary">{a.users.join(', ')}</Typography> : null}</TableCell>
                            <TableCell><SevChip s={a.severity} /></TableCell><TableCell>{a.status === 'resolved' ? 'טופל' : a.status === 'inProgress' ? 'בטיפול' : 'חדש'}</TableCell>
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{ago(a.created)}</TableCell></TableRow>)}
                    </T>
                ) : <Alert severity="success">אין התראות ב-30 הימים האחרונים</Alert>}
            </Section>

            <Section title="כללי דואר חשודים">
                {caps.mail_rules === false ? <Needs part="mail_rules" /> : sec.mail_rules?.length ? (
                    <T head={['משתמש', 'כלל', 'מה הוא עושה']}>
                        {sec.mail_rules.map((r, i) => <TableRow key={i}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{r.upn}</TableCell><TableCell>{r.rule}</TableCell>
                            <TableCell>{r.kind === 'forward' ? <><Chip size="small" color="error" label="מעביר החוצה" sx={{ height: 20 }} /> <span dir="ltr">{r.to.join(', ')}</span></> : <Chip size="small" color="warning" label="מוחק / מסתיר" sx={{ height: 20 }} />}</TableCell></TableRow>)}
                    </T>
                ) : <Alert severity="success">לא נמצאו כללים שמעבירים דואר החוצה או מסתירים הודעות</Alert>}
            </Section>

            <Section title="אפליקציות עם גישה לדואר / קבצים">
                {caps.app_consents === false ? <Needs part="app_consents" /> : sec.apps?.length ? (
                    <T head={['אפליקציה', 'מפרסם', 'הרשאות', 'למי']}>
                        {sec.apps.map(a => <TableRow key={a.id}><TableCell>{a.name}</TableCell>
                            <TableCell>{a.verified ? <Tooltip title="מפרסם מאומת"><Chip size="small" color="success" variant="outlined" label={a.publisher || 'מאומת'} sx={{ height: 20 }} /></Tooltip>
                                : <Chip size="small" color="warning" label={a.publisher || 'לא מאומת'} sx={{ height: 20 }} />}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'start', fontSize: 12 }}>{a.scopes.join(', ')}</TableCell>
                            <TableCell>{a.all_users ? 'כל הארגון' : `${a.users} משתמשים`}</TableCell></TableRow>)}
                    </T>
                ) : <Alert severity="success">אין אפליקציות צד שלישי עם הרשאות רגישות</Alert>}
            </Section>

            <Section title="שינויים חשובים בהגדרות" span
                actions={<Button size="small" href="https://entra.microsoft.com/#view/Microsoft_AAD_IAM/AuditLogList.ReactView" target="_blank" rel="noreferrer" endIcon={<OpenInNew fontSize="small" />}>יומן ביקורת</Button>}>
                {caps.audit === false ? <Needs part="audit" /> : sec.audit?.length ? (
                    <T head={['מתי', 'חומרה', 'פעולה', 'על מי / מה', 'ע״י']} max={360}>
                        {sec.audit.map((a, i) => <TableRow key={i}><TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(a.date)}</TableCell><TableCell><SevChip s={a.severity} /></TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{a.activity}{a.role ? ` · ${a.role}` : ''}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{a.target}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{a.actor}</TableCell></TableRow>)}
                    </T>
                ) : <Typography variant="body2" color="text.secondary">אין שינויים חשובים בתקופה</Typography>}
            </Section>
        </Box>
    );
};
