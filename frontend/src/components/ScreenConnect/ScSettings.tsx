/**
 * ScreenConnect connection — «ניהול» → «מודולים ואינטגרציות» → ScreenConnect (docs/screenconnect/README.md).
 * The portal only reads (four read methods of RESTful API Manager); the secret is stored encrypted and never shown.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, FormControlLabel, Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { FactCheck as TestIcon, Sync as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { ScSettings, ScSyncStatus } from '../../types/screenconnect';
import { apiErrorText } from '../../utils/passwords';
import { ago, dt, syncText } from './scUtil';

const STEP: Record<string, string> = { dns: 'כתובת', tcp: 'חיבור', tls: 'SSL' };
const SOURCE: Record<string, string> = { check: 'בדיקה', full: 'רשימה מלאה', delta: 'שינויים', 'full-manual': 'סנכרון ידני', machine: 'רענון מחשב' };

export const ScSettingsPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<ScSettings | null>(null);
    const [form, setForm] = useState({ enabled: false, base_url: '', connect_ip: '', secret: '', verify_tls: true, host_group: 'All Machines', link_template: '', full_minutes: 60, delta_minutes: 5 });
    const [busy, setBusy] = useState('');
    const [check, setCheck] = useState<{ ok: boolean; text: string; details?: { step: string; ok: boolean; text: string }[] } | null>(null);
    const [status, setStatus] = useState<ScSyncStatus | null>(null);
    const [log, setLog] = useState(false);
    const fetchData = useCallback(async () => {
        try {
            const row = await api.scSettings();
            setS(row);
            setForm({ enabled: row.enabled, base_url: row.base_url || '', connect_ip: row.connect_ip || '', secret: '', verify_tls: row.verify_tls,
                host_group: row.host_group || 'All Machines', link_template: row.link_template || '', full_minutes: row.full_minutes, delta_minutes: row.delta_minutes });
            setStatus(await api.scSyncStatus());
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההגדרות'), { variant: 'error' }); }
    }, [enqueueSnackbar]);
    useEffect(() => { fetchData(); }, [fetchData]);
    if (!s) return null;
    const dirty = form.enabled !== s.enabled || form.base_url !== (s.base_url || '') || form.connect_ip !== (s.connect_ip || '') || !!form.secret
        || form.verify_tls !== s.verify_tls || form.host_group !== s.host_group || form.link_template !== (s.link_template || '') || form.full_minutes !== s.full_minutes || form.delta_minutes !== s.delta_minutes;
    const save = async () => {
        setBusy('save');
        try { await api.scSaveSettings(form); enqueueSnackbar('נשמר', { variant: 'success' }); await fetchData(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const test = async () => {
        setBusy('test');
        setCheck(null);
        try {
            const r = await api.scCheck({ base_url: form.base_url, connect_ip: form.connect_ip, secret: form.secret || undefined, verify_tls: form.verify_tls });
            setCheck(r.ok ? { ok: true, text: `ScreenConnect ענה (${r.duration_ms} ms) — הסוד, ההרחבה והכתובת תקינים` } : { ok: false, text: r.error || 'הבדיקה נכשלה', details: r.details });
            await fetchData();
        } catch (e) { setCheck({ ok: false, text: apiErrorText(e, 'הבדיקה נכשלה') }); } finally { setBusy(''); }
    };
    const syncNow = async () => {
        setBusy('sync');
        try { await api.scSync(); enqueueSnackbar('הסנכרון התחיל — הרשימה תתעדכן בעוד כמה שניות', { variant: 'info' }); setTimeout(fetchData, 6000); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל סנכרון'), { variant: 'error' }); } finally { setBusy(''); }
    };
    const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.type === 'number' ? Number(e.target.value) : e.target.value });
    const last = s.last_sync || {};
    return (
        <Box data-testid="sc-settings">
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                    <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>חיבור לשרת ScreenConnect</Typography>
                    {s.last_check_ok !== null && <Chip color={s.last_check_ok ? 'success' : 'error'} label={s.last_check_ok ? `מחובר · ${dt(s.last_check_at)}` : 'הבדיקה האחרונה נכשלה'} />}
                    <FormControlLabel disabled={!canWrite} control={<Switch checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} />}
                        label={form.enabled ? 'סנכרון אוטומטי פעיל' : 'סנכרון אוטומטי כבוי'} />
                </Box>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <TextField size="small" label="כתובת השרת" value={form.base_url} onChange={set('base_url')} disabled={!canWrite} placeholder="https://9119.co.il"
                        inputProps={{ dir: 'ltr', 'data-testid': 'sc-base-url' }} helperText="השם שהתעודה שלו תקפה (לא IP), בלי נתיב ובלי פורט של הפורטל" />
                    <TextField size="small" label="כתובת IP פנימית (לא חובה)" value={form.connect_ip} onChange={set('connect_ip')} disabled={!canWrite} placeholder="172.18.100.52"
                        inputProps={{ dir: 'ltr' }} helperText="להתחבר ברשת הפנימית; התעודה עדיין נבדקת לפי השם. ריק — לפי ה-DNS / ‎/etc/hosts" />
                    <TextField size="small" type="password" label="RESTfulAuthenticationSecret" value={form.secret} onChange={set('secret')} disabled={!canWrite}
                        inputProps={{ dir: 'ltr', autoComplete: 'new-password', 'data-testid': 'sc-secret' }} placeholder={s.secret_is_set ? '•••••••• (שמור)' : ''}
                        helperText={s.secret_is_set ? 'ריק = להשאיר את השמור. נשמר מוצפן ולא מוצג' : 'הסוד מהגדרות ההרחבה ב-ScreenConnect. נשמר מוצפן ולא מוצג'} />
                    <TextField size="small" label="קבוצה בדף Host (לקישורים)" value={form.host_group} onChange={set('host_group')} disabled={!canWrite}
                        inputProps={{ dir: 'ltr' }} helperText="«התחברות» פותחת את המחשב בקבוצה הזו ב-ScreenConnect" />
                    <TextField size="small" label="קישור «פתיחה ב-ScreenConnect» (תבנית)" value={form.link_template} onChange={set('link_template')} disabled={!canWrite}
                        sx={{ gridColumn: { md: '1 / -1' } }} placeholder={s.link_default} inputProps={{ dir: 'ltr', 'data-testid': 'sc-link-template' }}
                        helperText={<>ריק = {s.link_default}. החלק אחרי # הוא הכתובת שמופיעה בדפדפן כשבוחרים מחשב בדף Host. שדות: {s.link_fields.map(f => `{${f}}`).join(' ')}
                            {' '}(company = CustomProperty1, site = Site, tag = Tag). דוגמה: <bdi dir="ltr">{'/Host#Access/{host_group}/{company}/{session_id}'}</bdi></>} />
                    <TextField size="small" type="number" label="רשימה מלאה כל (דקות)" value={form.full_minutes} onChange={set('full_minutes')} disabled={!canWrite}
                        inputProps={{ min: 0, max: 1440, 'data-testid': 'sc-full-minutes' }} helperText="0 = לא אוטומטית, רק «סנכרון עכשיו». אחרת 15–1440 — כ-10MB לכל הרשימה, לא לקרוא בתדירות גבוהה" />
                    <TextField size="small" type="number" label="שינויים כל (דקות)" value={form.delta_minutes} onChange={set('delta_minutes')} disabled={!canWrite}
                        inputProps={{ min: 0, max: 120, 'data-testid': 'sc-delta-minutes' }} helperText="0 = לא אוטומטית. 1–120 — רק מחשבים שהיה להם אירוע (מחובר / לא מחובר ופרטים עדכניים), מאז הסנכרון האחרון" />
                </Box>
                {!form.full_minutes && !form.delta_minutes && <Alert severity="info" sx={{ mt: 2 }} data-testid="sc-manual-only">
                    שני הערכים 0 — הפורטל לא יקרא מ-ScreenConnect לבד. הרשימה מתעדכנת רק בלחיצה על «סנכרון עכשיו» (כאן או בדף «מחשבים — ScreenConnect»).</Alert>}
                {!form.full_minutes && !!form.delta_minutes && <Alert severity="info" sx={{ mt: 2 }}>
                    רשימה מלאה רק ב«סנכרון עכשיו»; השינויים נקראים כל {form.delta_minutes} דקות מאז הסנכרון האחרון. מחשב שנמחק ב-ScreenConnect מסומן רק אחרי רשימות מלאות.</Alert>}
                <FormControlLabel sx={{ mt: 1 }} disabled={!canWrite} control={<Switch checked={form.verify_tls} onChange={e => setForm({ ...form, verify_tls: e.target.checked })} />}
                    label="לבדוק את תעודת ה-SSL (מומלץ — לא לכבות)" />
                {s.last_error && s.last_check_ok === false && <Alert severity="error" sx={{ mt: 1 }}>{s.last_error}</Alert>}
                {canWrite && <Box sx={{ display: 'flex', gap: 1, mt: 2, flexWrap: 'wrap' }}>
                    <Button variant="contained" onClick={save} disabled={!dirty || !!busy} data-testid="sc-save">שמירה</Button>
                    <Button variant="outlined" startIcon={busy === 'test' ? <CircularProgress size={14} /> : <TestIcon />} onClick={test} disabled={!!busy || !form.base_url} data-testid="sc-check">
                        בדיקת חיבור{dirty ? ' (לפי הטופס)' : ''}</Button>
                    <Button startIcon={busy === 'sync' ? <CircularProgress size={14} /> : <SyncIcon />} onClick={syncNow} disabled={!!busy || !s.secret_is_set || !s.base_url}>סנכרון עכשיו</Button>
                </Box>}
                {check && <Alert severity={check.ok ? 'success' : 'error'} sx={{ mt: 2 }} onClose={() => setCheck(null)} data-testid="sc-check-result">
                    <Typography fontWeight={600}>{check.text}</Typography>
                    {(check.details || []).map(d => <Typography key={d.step} variant="body2" dir="auto">{d.ok ? '✓' : '✗'} {STEP[d.step] || d.step}: {d.text}</Typography>)}
                </Alert>}
            </Paper>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2.5 }}>
                <Typography variant="subtitle1" fontWeight={700}>סנכרון</Typography>
                <Typography variant="body2">אחרון: {syncText(last)}{status?.running ? ' · רץ עכשיו…' : ''}</Typography>
                <Typography variant="body2" color="text.secondary">רשימה מלאה אחרונה: {s.last_full_at ? `${dt(s.last_full_at)} (${ago(s.last_full_at)})` : 'עוד לא'}</Typography>
                {last.ok === false && <Alert severity="error" sx={{ mt: 1 }}>{last.error}</Alert>}
                {last.counts?.guard && <Alert severity="warning" sx={{ mt: 1 }}>
                    הרשימה האחרונה מ-ScreenConnect קצרה בהרבה מהקודמת ({last.counts.total} מחשבים) — לא סימנו מחשבים כמחוקים. אם זה נכון (ניקוי ב-ScreenConnect), הרשימה הבאה באותו גודל תתקבל.
                </Alert>}
                <Button size="small" sx={{ mt: 1 }} onClick={() => setLog(!log)}>{log ? 'הסתרת' : 'הצגת'} יומן הקריאות ל-ScreenConnect</Button>
                <Collapse in={log} unmountOnExit>
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>כל קריאה של הפורטל ל-ScreenConnect (קריאה בלבד). 14 ימים אחרונים.</Typography>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>מתי</TableCell><TableCell>מה</TableCell><TableCell>שיטה</TableCell><TableCell>תוצאה</TableCell><TableCell>מחשבים</TableCell><TableCell>זמן</TableCell><TableCell>מי</TableCell></TableRow></TableHead>
                        <TableBody>
                            {(status?.requests || []).map(r => (
                                <TableRow key={r.id}>
                                    <TableCell>{dt(r.created_at)}</TableCell><TableCell>{SOURCE[r.source || ''] || r.source}</TableCell>
                                    <TableCell dir="ltr">{r.method}</TableCell>
                                    <TableCell>{r.error ? <Typography variant="caption" color="error">{r.status || ''} {r.error}</Typography> : r.status}</TableCell>
                                    <TableCell>{r.items ?? ''}</TableCell><TableCell>{r.duration_ms != null ? `${r.duration_ms} ms` : ''}</TableCell><TableCell>{r.user_name || 'אוטומטי'}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Collapse>
            </Paper>
        </Box>
    );
};
