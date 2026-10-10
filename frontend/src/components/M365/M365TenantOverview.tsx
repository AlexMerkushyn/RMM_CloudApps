/**
 * «סקירה» of one customer's Microsoft 365 (docs/m365/SECURITY.md): the health score and what lowers it, security
 * (Secure Score, 2FA, suspicious events, Defender, risky users), licences (usage, the nearest renewals), the main
 * numbers, every finding with what to do, trends, the organization's details, Microsoft service issues and links.
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, Divider, LinearProgress, Link as MuiLink, Typography } from '@mui/material';
import { OpenInNew } from '@mui/icons-material';
import { api } from '../../api/client';
import type { M365Insight, M365Sku, M365Tenant } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { DueChip, Kpi, UsageBar } from './m365Common';
import { FindingsList, HealthRing, Needs, Section, Sparkline } from './m365Insight';
import { SEV, ago, date, scoreColor } from './m365Util';

const ADMIN_LINKS: [string, string][] = [
    ['מרכז הניהול של Microsoft 365', 'https://admin.microsoft.com/'], ['Entra ID', 'https://entra.microsoft.com/'],
    ['Microsoft Defender', 'https://security.microsoft.com/'], ['Exchange', 'https://admin.exchange.microsoft.com/'],
    ['Intune', 'https://intune.microsoft.com/'], ['Teams', 'https://admin.teams.microsoft.com/'],
];

const Line: React.FC<{ label: string; value: React.ReactNode; tone?: string; onClick?: () => void }> = ({ label, value, tone, onClick }) => (
    <Box onClick={onClick} sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, py: 0.6, borderBottom: 1, borderColor: 'divider', cursor: onClick ? 'pointer' : 'default',
        '&:hover': onClick ? { bgcolor: 'action.hover' } : undefined, '&:last-of-type': { borderBottom: 0 } }}>
        <Typography variant="body2" color="text.secondary">{label}</Typography>
        <Typography variant="body2" fontWeight={700} color={tone}>{value}</Typography>
    </Box>
);

export const M365TenantOverview: React.FC<{ tenant: M365Tenant; onTab: (t: string) => void }> = ({ tenant, onTab }) => {
    const [d, setD] = useState<M365Insight | null>(null);
    const [skus, setSkus] = useState<M365Sku[]>([]);
    const [error, setError] = useState('');
    useEffect(() => {
        api.m365Insights(tenant.id).then(setD).catch(e => setError(apiErrorText(e, 'שגיאה')));
        api.m365Licenses(tenant.id).then(setSkus).catch(() => undefined);
    }, [tenant.id, tenant.last_sync_at]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!d) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    if (!tenant.last_sync_at) return <Alert severity="info">הסנכרון הראשון רץ ברקע — הסקירה תופיע בעוד רגע.</Alert>;
    const s = d.summary as Record<string, number | null | undefined> & typeof d.summary;
    const sec = d.security || {};
    const caps = d.capabilities || {};
    const ss = sec.secure_score;
    const hist = d.history || [];
    const findings = d.findings || [];
    const enabled = s.enabled || 0;
    const mfaPct = s.mfa_known && enabled ? Math.round((100 * (enabled - (s.mfa_missing || 0))) / enabled) : null;
    const renewals = skus.flatMap(k => k.subscriptions.filter(x => x.date && ['Enabled', 'Warning'].includes(x.status)).map(x => ({ ...x, product: k.name })))
        .sort((a, b) => (a.date || '').localeCompare(b.date || '')).slice(0, 5);
    const org = (d.organization || {}) as Record<string, unknown>;
    const issues = sec.service_issues || [];
    const series = (k: string) => hist.map(h => h[k] as number | null);
    const days = hist.map(h => date(h.day));

    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="m365-tenant-overview">
            {(d.missing_permissions || []).length > 0 && (
                <Alert severity="warning">
                    הלקוח עוד לא אישר חלק מההרשאות ({(d.missing_permissions || []).join(', ')}) — חלקי אבטחה לא ייקראו. לחצו «חיבור מחדש» ואשרו באישור מנהל.
                </Alert>
            )}
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr', xl: '1.1fr 1fr 1fr' } }}>
                <Section title="מצב כללי">
                    <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
                        <HealthRing health={d.health} size={104} />
                        <Box sx={{ flex: 1 }}>
                            <Typography variant="body2" sx={{ mb: 1 }}>{findings.length ? `${findings.length} ממצאים — הקריטיים והגבוהים מורידים את הציון הכי הרבה.` : 'לא נמצאו בעיות.'}</Typography>
                            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                                {(['critical', 'high', 'medium', 'low'] as const).map(k => (d.health?.counts?.[k] ? <Chip key={k} size="small" color={SEV[k].color}
                                    variant={k === 'critical' || k === 'high' ? 'filled' : 'outlined'} label={`${SEV[k].label}: ${d.health.counts[k]}`} /> : null))}
                            </Box>
                        </Box>
                    </Box>
                    <Box sx={{ mt: 1.5 }}><Typography variant="caption" color="text.secondary">ציון לאורך זמן</Typography><Sparkline values={series('health')} labels={days} color="#2e7d32" testid="m365-trend-health" /></Box>
                </Section>
                <Section title="אבטחה" actions={<Button size="small" onClick={() => onTab('security')}>לפרטים</Button>}>
                    {ss ? (
                        <Box sx={{ mb: 1 }}>
                            <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
                                <Typography variant="body2">Secure Score</Typography>
                                <Typography variant="body2" fontWeight={700} color={scoreColor(ss.pct)}>{ss.pct}% <Typography component="span" variant="caption" color="text.secondary">({ss.score}/{ss.max}{ss.avg_all ? ` · ממוצע ${ss.avg_all}` : ''})</Typography></Typography>
                            </Box>
                            <LinearProgress variant="determinate" value={ss.pct} sx={{ height: 8, borderRadius: 4, '& .MuiLinearProgress-bar': { bgcolor: scoreColor(ss.pct) } }} />
                        </Box>
                    ) : caps.secure_score === false ? <Box sx={{ mb: 1 }}><Needs part="secure_score">אין Secure Score.</Needs></Box> : null}
                    <Line label="משתמשים עם 2FA" value={mfaPct == null ? 'לא ידוע' : `${mfaPct}%`} tone={mfaPct != null && mfaPct < 90 ? 'error.main' : 'success.main'} onClick={() => onTab('security')} />
                    <Line label="מנהלים בלי 2FA" value={s.admins_no_mfa ?? 0} tone={s.admins_no_mfa ? 'error.main' : undefined} onClick={() => onTab('security')} />
                    <Line label="אירועים חשודים (7 ימים)" value={caps.sign_ins === false && !s.events_7d ? 'אין נתון' : `${s.events_7d ?? 0}${s.events_high_7d ? ` · ${s.events_high_7d} גבוהים` : ''}`}
                        tone={s.events_high_7d ? 'error.main' : undefined} onClick={() => onTab('security')} />
                    <Line label="כניסות מחו״ל / כושלות" value={caps.sign_ins ? `${s.signins_foreign ?? 0} / ${s.signins_failed ?? 0}` : 'אין נתון (P1)'} onClick={() => onTab('security')} />
                    <Line label="משתמשים בסיכון" value={caps.risky_users ? s.risky_users ?? 0 : '—'} tone={s.risky_users ? 'error.main' : undefined} />
                    <Line label="התראות Defender פתוחות" value={caps.defender ? s.defender_open ?? 0 : '—'} tone={s.defender_open ? 'error.main' : undefined} />
                    <Line label="העברת דואר החוצה" value={caps.mail_rules ? s.forward_rules ?? 0 : '—'} tone={s.forward_rules ? 'error.main' : undefined} />
                </Section>
                <Section title="רישיונות ומנויים" actions={<Button size="small" onClick={() => onTab('licenses')}>לפרטים</Button>}>
                    <UsageBar used={s.licenses_used || 0} total={s.licenses_total || 0} label={`${s.licenses_used || 0} בשימוש מתוך ${s.licenses_total || 0}`} />
                    <Box sx={{ mt: 1 }}>
                        <Line label="רישיונות פנויים (בתשלום)" value={s.licenses_free ?? 0} tone={s.licenses_free ? 'warning.dark' : undefined} />
                        <Line label="חסומים שמחזיקים רישיון" value={s.disabled_licensed ?? 0} tone={s.disabled_licensed ? 'warning.dark' : undefined} />
                        {(s.in_grace || s.expired) ? <Line label="בתקופת חסד / מושעים" value={`${s.in_grace || 0} / ${s.expired || 0}`} tone="error.main" /> : null}
                    </Box>
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>החידושים הקרובים</Typography>
                    {renewals.length ? renewals.map(r => (
                        <Box key={r.id} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.4 }}>
                            <Typography variant="body2" sx={{ flex: 1 }} noWrap title={r.product}>{r.product} <Typography component="span" variant="caption" color="text.secondary">· {r.total}{r.trial ? ' · ניסיון' : ''}</Typography></Typography>
                            <DueChip date={r.date} status={r.status} trial={r.trial} />
                        </Box>
                    )) : <Typography variant="body2" color="text.secondary">אין נתוני מנויים</Typography>}
                </Section>
            </Box>

            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)', xl: 'repeat(8, 1fr)' } }}>
                <Kpi label="משתמשים פעילים" value={s.enabled ?? 0} sub={`${s.unlicensed || 0} ללא רישיון · ${s.guests || 0} אורחים`} onClick={() => onTab('users')} />
                <Kpi label="תיבות משותפות / חדרים" value={`${s.shared || 0} / ${s.rooms || 0}`} onClick={() => onTab('users')} />
                <Kpi label="מנהלים" value={s.admins ?? 0} sub={s.admins_no_mfa ? `${s.admins_no_mfa} בלי 2FA` : 'כולם עם 2FA'} tone={s.admins_no_mfa ? 'error.main' : undefined} onClick={() => onTab('security')} />
                <Kpi label="לא פעילים 30 יום" value={s.inactive_30 ?? '—'} sub="עם רישיון" tone={s.inactive_30 ? 'warning.dark' : undefined} onClick={() => onTab('users')} />
                <Kpi label="תיבות מעל 90%" value={s.mailbox_near_quota ?? 0} tone={s.mailbox_near_quota ? 'warning.dark' : undefined} onClick={() => onTab('users')} />
                <Kpi label="מכשירים" value={caps.devices ? s.devices ?? 0 : '—'} sub={caps.devices ? `${s.devices_noncompliant || 0} לא תואמים` : 'אין Intune / הרשאה'} onClick={caps.devices ? () => onTab('devices') : undefined} />
                <Kpi label="אפליקציות לא מאומתות" value={caps.app_consents ? s.risky_apps ?? 0 : '—'} sub="עם גישה לדואר / קבצים" tone={s.risky_apps ? 'warning.dark' : undefined} onClick={() => onTab('security')} />
                <Kpi label="נמחקו מהטננט" value={s.deleted ?? 0} sub="נשמרים בפורטל" />
            </Box>

            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '2fr 1fr' }, alignItems: 'start' }}>
                <Section title={`ממצאים והמלצות (${findings.length})`}>
                    <FindingsList findings={findings} />
                </Section>
                <Box sx={{ display: 'grid', gap: 2 }}>
                    <Section title="מגמות (120 ימים)">
                        {hist.length < 2 ? <Typography variant="body2" color="text.secondary">המגמות נבנות מהסנכרון היומי — יופיעו אחרי כמה ימים.</Typography> : (
                            <Box sx={{ display: 'grid', gap: 1 }}>
                                {([['mfa_pct', 'משתמשים עם 2FA', '%', '#0ca30c'], ['secure_pct', 'Secure Score', '%', '#1565c0'], ['enabled', 'משתמשים פעילים', '', '#5c6bc0'],
                                    ['licenses_used', 'רישיונות בשימוש', '', '#8e24aa'], ['events_7d', 'אירועים חשודים (7 ימים)', '', '#d03b3b']] as const).map(([k, l, suf, c]) => {
                                    const v = series(k);
                                    const last = [...v].reverse().find(x => typeof x === 'number');
                                    return (
                                        <Box key={k}>
                                            <Box sx={{ display: 'flex', justifyContent: 'space-between' }}><Typography variant="caption">{l}</Typography><Typography variant="caption" fontWeight={700}>{last ?? '—'}{last != null ? suf : ''}</Typography></Box>
                                            <Sparkline values={v} labels={days} color={c} suffix={suf} height={34} />
                                        </Box>
                                    );
                                })}
                            </Box>
                        )}
                    </Section>
                    {issues.length > 0 && (
                        <Section title={`תקלות פתוחות אצל Microsoft (${issues.length})`}>
                            {issues.slice(0, 6).map(i => (
                                <Box key={i.id} sx={{ py: 0.5 }}>
                                    <Typography variant="body2" fontWeight={600}>{i.service}: {i.title}</Typography>
                                    <Typography variant="caption" color="text.secondary">{i.classification === 'incident' ? 'תקלה' : 'הודעה'} · {ago(i.start)}</Typography>
                                </Box>
                            ))}
                        </Section>
                    )}
                    <Section title="הארגון">
                        <Line label="Tenant ID" value={<span dir="ltr" style={{ fontSize: 12 }}>{d.tenant_id}</span>} />
                        {org.street || org.city ? <Line label="כתובת" value={[org.street, org.city, org.country].filter(Boolean).join(', ')} /> : null}
                        {(org.phones as string[] | undefined)?.length ? <Line label="טלפון" value={<span dir="ltr">{(org.phones as string[]).join(', ')}</span>} /> : null}
                        {(org.technical_mails as string[] | undefined)?.length ? <Line label="איש קשר טכני" value={<span dir="ltr">{(org.technical_mails as string[]).join(', ')}</span>} /> : null}
                        <Line label="סנכרון מ-AD מקומי" value={org.on_prem_sync ? `כן · ${org.on_prem_last_sync ? ago(String(org.on_prem_last_sync)) : ''}` : 'לא (ענן בלבד)'} />
                        {org.created ? <Line label="הטננט נוצר" value={date(String(org.created))} /> : null}
                        <Line label="מדינות שכניסה מהן לא חשודה" value={(d.allowed_countries || sec.signins?.allowed || ['IL']).join(', ')} />
                        <Divider sx={{ my: 1 }} />
                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                            {ADMIN_LINKS.map(([l, u]) => <MuiLink key={u} href={u} target="_blank" rel="noreferrer" variant="caption" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, mx: 0.5 }}>{l}<OpenInNew sx={{ fontSize: 12 }} /></MuiLink>)}
                        </Box>
                    </Section>
                </Box>
            </Box>
        </Box>
    );
};

