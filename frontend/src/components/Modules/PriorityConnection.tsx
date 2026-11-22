/**
 * «חיבורים משותפים» → «חיבור ל-Priority» (backend routers/priority_connection.py, docs/MODULES_HUB.md, 2026-10-09):
 * the one OData address / API user / password and the MOCK ↔ LIVE switch that Mail2Priority, WhatsApp (shared source)
 * and the employees ↔ Priority sync use. Used on its module page and inside the wizards of the modules that need it.
 * «מי משתמש בחיבור» also shows the paid API calls per module (today / 14 days, `GET /priority-connection/usage`, 2026-11-22).
 */
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Paper, Switch, TextField, Typography,
} from '@mui/material';
import { FactCheck as TestIcon, Save as SaveIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type PriorityConnection as Conn, type PriorityUsageDay } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';

export const PriorityConnectionForm: React.FC<{ onSaved?: () => void }> = ({ onSaved }) => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'system.priority', 'write');
    const [c, setC] = useState<Conn | null>(null);
    const [form, setForm] = useState({ base_url: '', api_user: '', api_pass: '', is_mock_mode: true });
    const [busy, setBusy] = useState(false);
    const [test, setTest] = useState<{ ok: boolean; message: string; details: string[] } | null>(null);
    const [confirmLive, setConfirmLive] = useState(false);
    const [err, setErr] = useState('');
    const [usage, setUsage] = useState<PriorityUsageDay[]>([]);
    const fill = (x: Conn) => { setC(x); setForm({ base_url: x.base_url, api_user: x.api_user, api_pass: '', is_mock_mode: x.is_mock_mode }); };
    useEffect(() => { api.priorityConnection().then(fill).catch(e => setErr(apiErrorText(e, 'טעינת החיבור נכשלה'))); }, []);
    useEffect(() => { api.priorityUsage().then(r => setUsage(r.days)).catch(() => undefined); }, []);
    if (err) return <Alert severity="error">{err}</Alert>;
    if (!c) return <CircularProgress />;

    const save = async (next = form) => {
        setBusy(true);
        try { fill(await api.savePriorityConnection(next)); enqueueSnackbar('החיבור נשמר', { variant: 'success' }); onSaved?.(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    const runTest = async () => {
        setBusy(true);
        setTest(null);
        try { setTest(await api.testPriorityConnection(form)); }
        catch (e) { setTest({ ok: false, message: apiErrorText(e, 'הבדיקה נכשלה'), details: [] }); }
        finally { setBusy(false); }
    };
    const usedOn = c.used_by.filter(u => u.on);
    const today = usage[0]?.modules ?? {};
    const sum14 = (key: string) => usage.reduce((s, d) => s + (d.modules[key] ?? 0), 0);
    const calls = (key: string) => `היום ${today[key] ?? 0} · 14 ימים ${sum14(key)}`;

    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="priority-connection">
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, display: 'grid', gap: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>כתובת ופרטי משתמש API</Typography>
                    <Chip color={c.is_mock_mode ? 'warning' : 'success'} label={c.is_mock_mode ? 'MOCK — שום דבר לא נכתב ב-Priority' : 'LIVE'} sx={{ fontWeight: 700 }} data-testid="priority-mode" />
                </Box>
                <TextField label="כתובת ה-API (OData)" value={form.base_url} disabled={!canWrite} onChange={e => setForm({ ...form, base_url: e.target.value })}
                    placeholder="https://server/odata/Priority/tabula.ini/company/" inputProps={{ dir: 'ltr' }} helperText="מסתיימת בשם החברה ב-Priority ו-/" />
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
                    <TextField label="משתמש API" value={form.api_user} disabled={!canWrite} onChange={e => setForm({ ...form, api_user: e.target.value })} inputProps={{ dir: 'ltr' }} autoComplete="off" />
                    <TextField label="סיסמה" type="password" value={form.api_pass} disabled={!canWrite} onChange={e => setForm({ ...form, api_pass: e.target.value })}
                        placeholder={c.api_pass_set ? '•••••• (שמורה — ריק = ללא שינוי)' : ''} autoComplete="new-password"
                        helperText={c.api_pass_set ? 'שמורה מוצפנת. מקלידים רק כדי להחליף' : 'נשמרת מוצפנת ולא מוצגת שוב'} />
                </Box>
                {test && <Alert severity={test.ok ? 'success' : 'error'} data-testid="priority-test-result">
                    {test.message}{test.details.length > 0 && <Box component="ul" sx={{ m: 0, mt: 0.5, pr: 2 }}>{test.details.map(d => <li key={d}>{d}</li>)}</Box>}
                </Alert>}
                {canWrite && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <Button variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <TestIcon />} disabled={busy || !form.base_url || !form.api_user} onClick={runTest} data-testid="priority-test">בדיקת חיבור</Button>
                    <Button variant="contained" startIcon={<SaveIcon />} disabled={busy} onClick={() => save()} data-testid="priority-save">שמירה</Button>
                </Box>}
                <Typography variant="caption" color="text.secondary">הבדיקה קוראת בלבד (אנשי קשר, לקוחות, קריאות) — לא משנה דבר ב-Priority.</Typography>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>מצב עבודה</Typography>
                <FormControlLabel disabled={!canWrite || busy} control={<Switch checked={!form.is_mock_mode} data-testid="priority-live-switch"
                    onChange={e => e.target.checked ? setConfirmLive(true) : save({ ...form, is_mock_mode: true })} />}
                    label={form.is_mock_mode ? 'MOCK — הדמיה: הקריאות והשינויים רק נרשמים ביומן' : 'LIVE — נפתחות קריאות אמיתיות ונכתבים אנשי קשר ב-Priority'} />
                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    המצב חל על Mail2Priority, סנכרון העובדים, קריאות שירות והעוזר הקולי. ל-WhatsApp יש מצב MOCK משלו בהגדרות שלו.
                </Typography>
            </Paper>

            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>מי משתמש בחיבור</Typography>
                {c.used_by.map(u => (
                    <Box key={u.key} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.75, borderTop: 1, borderColor: 'divider' }}>
                        <Box sx={{ flex: 1 }}><Typography variant="body2" fontWeight={600}>{u.label}</Typography><Typography variant="caption" color="text.secondary">{u.note}</Typography></Box>
                        <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }} data-testid={`priority-calls-${u.key}`}>{calls(u.key)}</Typography>
                        <Chip size="small" label={u.on ? 'משתמש' : 'לא פעיל'} color={u.on ? 'primary' : 'default'} variant={u.on ? 'filled' : 'outlined'} />
                        <Button size="small" component={Link} to={`/admin/modules/${u.key}`}>למודול</Button>
                    </Box>
                ))}
                {usage.length > 0 && <Typography variant="body2" sx={{ pt: 1, borderTop: 1, borderColor: 'divider' }} data-testid="priority-calls-total">
                    קריאות API היום: <b>{usage[0].total}</b>{(today.check ?? 0) > 0 && ` (מהן ${today.check} בדיקות חיבור)`} · ב-14 ימים: <b>{usage.reduce((s, d) => s + d.total, 0)}</b>
                </Typography>}
                <Typography variant="caption" color="text.secondary">ה-API של Priority בתשלום לפי קריאה — כל בקשה שנשלחת נספרת (גם ניסיון חוזר). המודולים חוסכים קריאות (עותק מקומי, קריאה מרוכזת). במצב MOCK לא נשלח דבר ולא נספר.</Typography>
            </Paper>

            <Dialog open={confirmLive} onClose={() => setConfirmLive(false)} maxWidth="xs" fullWidth>
                <DialogTitle>לעבור ל-LIVE?</DialogTitle>
                <DialogContent>
                    <Typography gutterBottom>מעכשיו הפעולות נכתבות ב-Priority באמת:</Typography>
                    <Box component="ul" sx={{ m: 0, pr: 2.5 }}>
                        {usedOn.length ? usedOn.filter(u => u.key !== 'whatsapp').map(u => <Typography component="li" variant="body2" key={u.key}>{u.label} — {u.note}</Typography>)
                            : <Typography component="li" variant="body2">אף מודול לא משתמש בחיבור כרגע</Typography>}
                    </Box>
                    {!c.configured && !form.api_pass && <Alert severity="warning" sx={{ mt: 1 }}>קודם צריך כתובת, משתמש וסיסמה.</Alert>}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setConfirmLive(false)}>ביטול</Button>
                    <Button color="success" variant="contained" data-testid="priority-live-confirm" onClick={() => { setConfirmLive(false); save({ ...form, is_mock_mode: false }); }}>מעבר ל-LIVE</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
