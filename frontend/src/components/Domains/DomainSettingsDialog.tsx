import React, { useEffect, useState } from 'react';
import {
    Alert, Paper, Box, Button, Checkbox, Chip, DialogActions, DialogContent, DialogTitle, FormControlLabel,
    Radio, RadioGroup, Stack, Switch, Tab, Tabs, TextField, Typography,
} from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { DomainSettings, DomainSettingsUpdate, KeylessSource } from '../../types/domain';
import { apiErrorText } from '../../utils/passwords';
import { NOTIFY_TYPE_HE } from './domainFormat';
import { PanelOrDialog } from '../Admin/PanelOrDialog';

interface Props {
    open: boolean;
    canWrite: boolean;
    onClose: () => void;
    inline?: boolean;   // a tab of «ניהול» → «מודולים» → «מעקב דומיינים»
}

/** Module settings: SMTP (own or system), notification days and types, template, keyless data sources. */
export default function DomainSettingsDialog({ open, canWrite, onClose, inline }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const [tab, setTab] = useState(0);
    const [settings, setSettings] = useState<DomainSettings | null>(null);
    const [form, setForm] = useState<DomainSettingsUpdate>({});
    const [password, setPassword] = useState<string | undefined>(undefined);
    const [daysText, setDaysText] = useState('');
    const [excludeText, setExcludeText] = useState('');
    const [keyless, setKeyless] = useState<KeylessSource[]>([]);
    const [saving, setSaving] = useState(false);

    useEffect(() => {
        if (!open) return;
        setTab(0);
        setPassword(undefined);
        Promise.all([api.getDomainSettings(), api.getDomainIntegrations()])
            .then(([s, integrations]) => {
                setSettings(s);
                setForm({
                    smtp_source: s.smtp_source, smtp_host: s.smtp_host, smtp_port: s.smtp_port, smtp_username: s.smtp_username,
                    sender_email: s.sender_email, email_template: s.email_template, notify_types: { ...s.notify_types },
                    sources: { ...s.sources }, digest_enabled: s.digest_enabled ?? true, digest_hour: s.digest_hour ?? 8,
                    auto_add: s.auto_add ?? true,
                });
                setDaysText(s.notify_days_before.join(', '));
                setExcludeText((s.auto_exclude || []).join('\n'));
                setKeyless(integrations.keyless);
            })
            .catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הגדרות'), { variant: 'error' }));
    }, [open, enqueueSnackbar]);

    const set = <K extends keyof DomainSettingsUpdate>(key: K, value: DomainSettingsUpdate[K]) => setForm(f => ({ ...f, [key]: value }));

    const parseDays = (): number[] | null => {
        const parts = daysText.split(/[,\s]+/).filter(Boolean).map(Number);
        if (parts.some(n => !Number.isInteger(n) || n < 0 || n > 365)) return null;
        return parts;
    };

    const save = async () => {
        const days = parseDays();
        if (!days) {
            enqueueSnackbar('ימי התראה: מספרים שלמים בין 0 ל-365, מופרדים בפסיק', { variant: 'warning' });
            return;
        }
        setSaving(true);
        try {
            const payload: DomainSettingsUpdate = { ...form, notify_days_before: days,
                auto_exclude: excludeText.split(/[\s,;]+/).map(x => x.trim().toLowerCase()).filter(Boolean) };
            if (password !== undefined) payload.smtp_password = password;
            await api.updateDomainSettings(payload);
            enqueueSnackbar('ההגדרות נשמרו', { variant: 'success' });
            onClose();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת הגדרות'), { variant: 'error' });
        } finally {
            setSaving(false);
        }
    };

    const testSmtp = async () => {
        try {
            const r = await api.testDomainSmtp();
            enqueueSnackbar(r.message || 'מייל בדיקה נשלח', { variant: 'success' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשליחת מייל בדיקה'), { variant: 'error' });
        }
    };

    const ro = !canWrite;
    return (
        <PanelOrDialog inline={inline} open={open} onClose={onClose} maxWidth="md" fullWidth>
            {!inline && <DialogTitle>הגדרות מעקב דומיינים</DialogTitle>}
            <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ px: 3, borderBottom: 1, borderColor: 'divider' }}>
                <Tab label="שליחת דואר" />
                <Tab label="התראות" />
                <Tab label="מקורות מידע" />
                <Tab label="הוספה מדפי הבית" data-testid="dom-auto-tab" />
            </Tabs>
            <DialogContent sx={{ minHeight: 420 }}>
                {!settings ? null : tab === 0 ? (
                    <Stack spacing={2} sx={{ mt: 1 }}>
                        <RadioGroup row value={form.smtp_source || 'module'} onChange={e => set('smtp_source', e.target.value as 'module' | 'system')}>
                            <FormControlLabel value="module" control={<Radio disabled={ro} />} label="שרת SMTP של המודול" />
                            <FormControlLabel value="system" control={<Radio disabled={ro} />}
                                label={`SMTP המערכתי${settings.system_smtp_configured ? '' : ' (לא מוגדר)'}`} />
                        </RadioGroup>
                        {form.smtp_source === 'system' ? (
                            <Alert severity={settings.system_smtp_configured ? 'info' : 'warning'}>
                                {settings.system_smtp_configured
                                    ? 'ההתראות יישלחו דרך הגדרות ה-SMTP הגלובליות (ניהול → SMTP).'
                                    : 'SMTP גלובלי לא מוגדר — יש להגדיר אותו בניהול → SMTP.'}
                            </Alert>
                        ) : (
                            <>
                                <Box sx={{ display: 'flex', gap: 2 }}>
                                    <TextField label="SMTP Host" fullWidth disabled={ro} value={form.smtp_host || ''}
                                        onChange={e => set('smtp_host', e.target.value)} inputProps={{ dir: 'ltr' }} />
                                    <TextField label="Port" type="number" sx={{ width: 140 }} disabled={ro} value={form.smtp_port ?? ''}
                                        onChange={e => set('smtp_port', e.target.value ? parseInt(e.target.value, 10) : null)}
                                        helperText="465 = SSL, 587 = STARTTLS" />
                                </Box>
                                <TextField label="שם משתמש" disabled={ro} value={form.smtp_username || ''}
                                    onChange={e => set('smtp_username', e.target.value)} inputProps={{ dir: 'ltr' }} />
                                <TextField label="סיסמה" type="password" disabled={ro} value={password ?? ''}
                                    placeholder={settings.has_password ? '•••••••• (שמורה — השאר ריק כדי לא לשנות)' : ''}
                                    onChange={e => setPassword(e.target.value)} inputProps={{ dir: 'ltr' }}
                                    helperText="הסיסמה נשמרת מוצפנת ואינה מוצגת" />
                                {settings.has_password && canWrite && (
                                    <Box><Button size="small" color="error" onClick={() => setPassword('')}>מחק סיסמה שמורה</Button></Box>
                                )}
                                <TextField label="כתובת השולח" disabled={ro} value={form.sender_email || ''}
                                    onChange={e => set('sender_email', e.target.value)} inputProps={{ dir: 'ltr' }} />
                            </>
                        )}
                        {canWrite && <Box><Button variant="outlined" onClick={testSmtp}>שלח אליי מייל בדיקה (לפי ההגדרות השמורות)</Button></Box>}
                    </Stack>
                ) : tab === 1 ? (
                    <Stack spacing={2} sx={{ mt: 1 }}>
                        <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }} data-testid="dom-digest">
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                <FormControlLabel control={<Switch disabled={ro} checked={!!form.digest_enabled} onChange={e => set('digest_enabled', e.target.checked)} />}
                                    label={<b>סיכום יומי במקום מייל לכל אירוע</b>} />
                                <TextField select size="small" label="שעת שליחה" disabled={ro || !form.digest_enabled} value={form.digest_hour ?? 8}
                                    onChange={e => set('digest_hour', Number(e.target.value))} sx={{ width: 140 }} SelectProps={{ native: true }}
                                    inputProps={{ 'data-testid': 'dom-digest-hour' }}>
                                    {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{`${String(h).padStart(2, '0')}:00`}</option>)}
                                </TextField>
                                {canWrite && <Button size="small" onClick={async () => {
                                    try { const r = await api.sendDomainDigest(); enqueueSnackbar(`הסיכום נשלח (${r.items} פריטים) אל ${r.to.join(', ')}`, { variant: 'success' }); }
                                    catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'warning' }); }
                                }}>שליחת סיכום עכשיו</Button>}
                            </Box>
                            <Typography variant="caption" color="text.secondary" component="div">
                                {form.digest_enabled
                                    ? `מייל אחד ביום ב-${String(form.digest_hour ?? 8).padStart(2, '0')}:00 (שעון ישראל): מה דורש טיפול, מה עומד לפוג ומה השתנה מאז הסיכום הקודם — לפי הנושאים שמסומנים למטה. מיילים נפרדים לכל אירוע לא נשלחים.${settings.digest_last_at ? ` נשלח לאחרונה: ${new Date(settings.digest_last_at + 'Z').toLocaleString('he-IL')}.` : ''}`
                                    : 'כבוי: מייל נפרד לכל אירוע — תפוגה (לפי הימים למטה), תעודה לא תקינה, שינויים אחרי כל בדיקה מלאה.'}
                            </Typography>
                        </Paper>
                        <TextField label="ימים לפני תפוגה לשליחת התראה" disabled={ro} value={daysText}
                            onChange={e => setDaysText(e.target.value)} inputProps={{ dir: 'ltr' }}
                            helperText="לדוגמה: 30, 14, 7, 2, 1. אחרי שפג התוקף — התראה ביום התפוגה ואחר כך פעם בשבוע (עד 8 שבועות)." />
                        <Typography variant="subtitle2">על מה לשלוח התראה</Typography>
                        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
                            {Object.keys(NOTIFY_TYPE_HE).map(k => (
                                <FormControlLabel key={k} label={NOTIFY_TYPE_HE[k]} control={
                                    <Checkbox disabled={ro} checked={!!form.notify_types?.[k]}
                                        onChange={e => set('notify_types', { ...(form.notify_types || {}), [k]: e.target.checked })} />} />
                            ))}
                        </Box>
                        <Typography variant="caption" color="text.secondary">
                            התראות על שינויים נשלחות אחרי בדיקה מלאה (כל לילה או ידנית), התראות תפוגה — מהבדיקה המהירה כל 5 שעות.
                        </Typography>
                        <TextField label="תבנית HTML למייל (ריק = ברירת מחדל)" multiline minRows={6} maxRows={14} disabled={ro}
                            value={form.email_template || ''} onChange={e => set('email_template', e.target.value)}
                            inputProps={{ dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 12 } }}
                            helperText="משתנים: {{domain}} {{expiry_type}} {{ssl_expiry}} {{domain_expiry}} {{days_left}} {{color}} {{details}}" />
                        {canWrite && (
                            <Box><Button size="small" onClick={() => set('email_template', settings.default_template.trim())}>טען את תבנית ברירת המחדל לעריכה</Button></Box>
                        )}
                    </Stack>
                ) : tab === 3 ? (
                    <Stack spacing={2} sx={{ mt: 1 }} data-testid="dom-auto">
                        <FormControlLabel control={<Switch disabled={ro} checked={form.auto_add ?? true} onChange={e => set('auto_add', e.target.checked)} data-testid="dom-auto-add" />}
                            label={<b>להוסיף למעקב אוטומטית את הדומיינים מדפי הבית של החברות</b>} />
                        <Typography variant="body2" color="text.secondary">
                            כל דומיין שמופיע ב«בית» של חברה — בשדה ששמו מכיל «דומיין» (מולא ידנית או אוטומטית מ-Microsoft 365 / AD) או בשדה אתר — ועדיין לא במעקב,
                            נוסף לבד (בדיקה כל שעה, ומיד אחרי שמירת דף הבית), משויך לחברה שבדף שלה הוא מופיע, ונבדק. הודעה על דומיינים שנוספו מופיעה בפעמון.
                            שמות בלי סיומת אינטרנט (כמו corp.local) לא נוספים אף פעם.
                        </Typography>
                        <TextField label="לא להוסיף אוטומטית" multiline minRows={6} maxRows={14} disabled={ro} value={excludeText} onChange={e => setExcludeText(e.target.value)}
                            inputProps={{ dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 13 }, 'data-testid': 'dom-auto-exclude' }}
                            helperText="אחד בכל שורה. example.com — הדומיין וכל תתי-הדומיינים שלו; ‎.local — כל שם שמסתיים כך. דומיין שנוסף אוטומטית ונמחק מהמעקב נכנס לכאן לבד, כדי שלא יחזור." />
                    </Stack>
                ) : (
                    <Stack spacing={1} sx={{ mt: 1 }}>
                        <Alert severity="info">
                            מקורות ציבוריים שלא דורשים מפתח. כולם פעילים כברירת מחדל; אפשר לכבות מקור שלא רוצים לשלוח אליו את שמות הדומיינים.
                            שירותים עם מפתח — בכפתור "אינטגרציות".
                        </Alert>
                        {keyless.map(s => (
                            <Box key={s.key} sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', py: 0.5, borderBottom: 1, borderColor: 'divider' }}>
                                <Box>
                                    <Typography variant="body2" fontWeight={600}>{s.label}</Typography>
                                    <Typography variant="caption" color="text.secondary">{s.description}</Typography>
                                </Box>
                                <Switch disabled={ro} checked={form.sources?.[s.key] ?? true}
                                    onChange={e => set('sources', { ...(form.sources || {}), [s.key]: e.target.checked })} />
                            </Box>
                        ))}
                        {form.sources && Object.values(form.sources).every(v => !v) && (
                            <Chip color="warning" label="כל המקורות כבויים — הבדיקה תכלול DNS בסיסי בלבד" />
                        )}
                    </Stack>
                )}
            </DialogContent>
            <DialogActions>
                {!inline && <Button onClick={onClose}>{canWrite ? 'ביטול' : 'סגור'}</Button>}
                {canWrite && <Button onClick={save} variant="contained" disabled={saving || !settings}>שמור</Button>}
            </DialogActions>
        </PanelOrDialog>
    );
}
