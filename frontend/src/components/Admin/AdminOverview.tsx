/** «ניהול» → «סקירה»: the state of every administrative setting, each card opens its section. */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Card, CardActionArea, CardContent, Chip, CircularProgress, Typography } from '@mui/material';
import { api, type SystemOverview } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { AdminSection } from '../../pages/AdminPage';

const DAYS = ['ב׳', 'ג׳', 'ד׳', 'ה׳', 'ו׳', 'ש׳', 'א׳'];
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const daysLeft = (v: string | null | undefined, now: number) => (v ? Math.floor((new Date(v + 'Z').getTime() - now) / 86400000) : null);

type Tone = 'success' | 'warning' | 'error' | 'default';

const StatusCard: React.FC<{ title: string; value: React.ReactNode; detail?: React.ReactNode; tone?: Tone; status?: string; onClick?: () => void }> =
    ({ title, value, detail, tone = 'default', status, onClick }) => {
        const body = (
            <CardContent>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                    <Typography variant="subtitle2" color="text.secondary" sx={{ flex: 1 }}>{title}</Typography>
                    {status && <Chip size="small" label={status} color={tone === 'default' ? undefined : tone} variant={tone === 'default' ? 'outlined' : 'filled'} />}
                </Box>
                <Typography variant="h6" fontWeight={700} sx={{ wordBreak: 'break-word' }}>{value}</Typography>
                {detail && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{detail}</Typography>}
            </CardContent>
        );
        return (
            <Card variant="outlined" sx={{ borderRadius: 3, height: '100%' }}>
                {onClick ? <CardActionArea onClick={onClick} sx={{ height: '100%', alignItems: 'flex-start', display: 'flex', flexDirection: 'column' }}>{body}</CardActionArea> : body}
            </Card>
        );
    };

export const AdminOverview: React.FC<{ sections: AdminSection[]; onOpen: (key: string) => void }> = ({ sections, onOpen }) => {
    const [data, setData] = useState<SystemOverview | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [now] = useState(() => Date.now());
    const has = (k: string) => sections.some(s => s.key === k);
    const open = (k: string) => (has(k) ? () => onOpen(k) : undefined);

    useEffect(() => {
        api.getSystemOverview().then(setData).catch(e => setError(apiErrorText(e, 'שגיאה בטעינת הסקירה')));
    }, []);

    if (error) return <Alert severity="error">{error}</Alert>;
    if (!data) return <Box textAlign="center" py={6}><CircularProgress /></Box>;

    const tlsLeft = daysLeft(data.tls.not_after, now);
    const lastBackup = data.backup.last;
    const backupAge = lastBackup ? Math.floor((now - new Date(lastBackup.created_at).getTime()) / 86400000) : null;
    const warnings: string[] = [];
    if (!data.smtp.configured) warnings.push('שרת הדואר היוצא של המערכת לא הוגדר — מיילים למשתמשים, קודי כניסה והתראות לא יישלחו.');
    if (!data.redis) warnings.push('Redis לא זמין — משימות רקע (גיבויים, סריקות) והתחברות דו-שלבית לא יעבדו.');
    if (data.is_superuser && !data.tls.https) warnings.push('הפורטל עובד ללא HTTPS.');
    if (data.is_superuser && tlsLeft !== null && tlsLeft < 14) warnings.push(`תעודת ה-SSL פגה בעוד ${tlsLeft} ימים.`);

    return (
        <Box>
            {warnings.map(w => <Alert key={w} severity="warning" sx={{ mb: 1.5 }}>{w}</Alert>)}
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(3, 1fr)', xl: 'repeat(4, 1fr)' } }}>
                <StatusCard title="גרסת הפורטל" value={<bdi>v{data.version}</bdi>}
                    detail={data.portal_url ? <bdi dir="ltr">{data.portal_url}</bdi> : 'כתובת הפורטל לא הוגדרה (נלקחת מהדפדפן)'} />
                <StatusCard title="חברות" value={data.companies.total} onClick={open('companies')}
                    detail={data.companies.inactive ? `${data.companies.inactive} לא פעילות` : 'כולן פעילות'} />
                <StatusCard title="דואר יוצא (SMTP)" onClick={open('mail')}
                    value={data.smtp.configured ? <bdi dir="ltr">{data.smtp.host}</bdi> : 'לא מוגדר'}
                    detail={data.smtp.sender ? <>שולח: <bdi dir="ltr">{data.smtp.sender}</bdi></> : undefined}
                    status={data.smtp.configured ? 'מוגדר' : 'חסר'} tone={data.smtp.configured ? 'success' : 'error'} />
                <StatusCard title="גיבוי" onClick={open('backup')}
                    value={lastBackup ? dt(lastBackup.created_at) : 'אין גיבויים'}
                    detail={data.backup.auto ? `אוטומטי: ${data.backup.day === 7 ? 'כל יום' : `יום ${DAYS[data.backup.day] ?? ''}`} בשעה ${data.backup.hour}:00 (UTC)` : 'גיבוי אוטומטי כבוי'}
                    status={backupAge === null ? 'אין' : backupAge > 8 ? 'ישן' : 'תקין'}
                    tone={backupAge === null ? 'error' : backupAge > 8 ? 'warning' : 'success'} />
                <StatusCard title="משתמשים פעילים" value={data.users.active} detail={`${data.users.mfa} עם אימות דו-שלבי`} />
                {data.is_superuser && (
                    <StatusCard title="תעודת SSL" onClick={open('ssl')}
                        value={data.tls.https ? (data.tls.domains?.[0] ? <bdi dir="ltr">{data.tls.domains[0]}</bdi> : 'HTTPS פעיל') : 'HTTP בלבד'}
                        detail={data.tls.not_after ? `בתוקף עד ${new Date(data.tls.not_after + 'Z').toLocaleDateString('he-IL')}` : undefined}
                        status={!data.tls.https ? 'כבוי' : tlsLeft !== null && tlsLeft < 14 ? `${tlsLeft} ימים` : 'פעיל'}
                        tone={!data.tls.https ? 'warning' : tlsLeft !== null && tlsLeft < 14 ? 'error' : 'success'} />
                )}
                {data.is_superuser && (
                    <StatusCard title="אימות דו-שלבי (Duo)" onClick={open('security')} value={data.duo.enabled ? 'פעיל' : 'כבוי'}
                        status={data.duo.enabled ? 'פעיל' : 'כבוי'} tone={data.duo.enabled ? 'success' : 'warning'} />
                )}
                {data.is_superuser && data.remote && (
                    <StatusCard title="גישה מרחוק (Cloudflare)" onClick={open('remote')}
                        value={data.remote.enabled ? (data.remote.tunnel_url ? <bdi dir="ltr">{data.remote.tunnel_url.replace(/^https:\/\//, '')}</bdi> : 'פעילה') : 'כבויה'}
                        detail={data.remote.enabled ? `כניסה אוטומטית: ${data.remote.sso_enabled ? 'פעילה' : 'כבויה'}` : 'רק כניסה ישירה'}
                        status={data.remote.enabled ? 'פעיל' : 'כבוי'} tone={data.remote.enabled ? 'success' : 'default'} />
                )}
                <StatusCard title="שירותי רקע (Redis)" value={data.redis ? 'זמין' : 'לא זמין'}
                    status={data.redis ? 'תקין' : 'תקלה'} tone={data.redis ? 'success' : 'error'} />
            </Box>
        </Box>
    );
};
