/**
 * «התראות» of Microsoft 365 (docs/m365/SECURITY.md): e-mail alert rules — what to watch (licence renewals, grace,
 * shortage, 2FA, suspicious sign-ins, Defender, mail forwarding, apps, Secure Score, quota, devices, the connection),
 * for which customers and to whom; a preview of what each rule finds now; a test e-mail; the history of sent alerts;
 * the default recipients and the thresholds of the sign-in analysis. Rules are checked after every sync.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel,
    IconButton, ListSubheader, MenuItem, Paper, Radio, RadioGroup, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, DeleteOutline as DeleteIcon, Edit as EditIcon, Send as SendIcon, Visibility as PreviewIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { M365AlertKind, M365AlertPreview, M365AlertRule, M365AlertsPage } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { SevChip } from './m365Insight';
import { dt } from './m365Util';

const emptyRule = (k?: M365AlertKind): M365AlertRule => ({
    name: k?.label || '', kind: k?.kind || '', enabled: true, params: Object.fromEntries((k?.params || []).map(p => [p.key, p.default])), tenants: null, recipients: '', repeat_days: null,
});

const PreviewView: React.FC<{ p: M365AlertPreview | null }> = ({ p }) => {
    if (!p) return null;
    if (!p.tenants.length) return <Alert severity="success" sx={{ mt: 1 }}>כרגע הכלל לא מוצא כלום אצל אף לקוח.</Alert>;
    return (
        <Box sx={{ mt: 1 }} data-testid="m365-alert-preview">
            <Typography variant="body2" sx={{ mb: 1 }}>נמענים: {p.recipients.length ? p.recipients.join(', ') : <b style={{ color: '#c62828' }}>אין — הגדירו נמענים</b>}</Typography>
            {p.tenants.map(t => (
                <Paper key={String(t.tenant_ref)} variant="outlined" sx={{ p: 1.25, mb: 1, borderRadius: 2 }}>
                    <Typography fontWeight={700}>{t.company}{t.demo ? ' (הדגמה — לא נשלח)' : ''} · {t.items.length} פריטים, {t.new.length} חדשים לשליחה</Typography>
                    {t.items.slice(0, 10).map(i => (
                        <Box key={i.key} sx={{ display: 'flex', gap: 1, alignItems: 'baseline', py: 0.25 }}>
                            {i.severity && <SevChip s={i.severity} />}
                            <Typography variant="body2">{i.title}{i.detail ? <Typography component="span" variant="caption" color="text.secondary"> — {i.detail}</Typography> : null}</Typography>
                            {!t.new.some(n => n.key === i.key) && <Chip size="small" label="כבר נשלח" sx={{ height: 18 }} />}
                        </Box>
                    ))}
                    {t.items.length > 10 && <Typography variant="caption" color="text.secondary">ועוד {t.items.length - 10}…</Typography>}
                </Paper>
            ))}
        </Box>
    );
};

const RuleDialog: React.FC<{ page: M365AlertsPage; rule: M365AlertRule | null; onClose: () => void; onSaved: () => void }> = ({ page, rule, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [r, setR] = useState<M365AlertRule>(rule || emptyRule());
    const [busy, setBusy] = useState(false);
    const [preview, setPreview] = useState<M365AlertPreview | null>(null);
    const kind = page.catalog.find(k => k.kind === r.kind);
    const cats = useMemo(() => [...new Set(page.catalog.map(k => k.category_he))], [page.catalog]);
    const save = async () => {
        setBusy(true);
        try {
            if (r.id) await api.m365AlertUpdate(r.id, r); else await api.m365AlertCreate(r);
            enqueueSnackbar('הכלל נשמר', { variant: 'success' });
            onSaved();
            onClose();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{r.id ? 'עריכת התראה' : 'התראה חדשה'}</DialogTitle>
            <DialogContent dividers sx={{ display: 'grid', gap: 2 }}>
                <TextField select label="על מה להתריע" value={r.kind} disabled={!!r.id} data-testid="m365-alert-kind"
                    onChange={e => { const k = page.catalog.find(x => x.kind === e.target.value); setR({ ...emptyRule(k), recipients: r.recipients, tenants: r.tenants }); setPreview(null); }}
                    helperText={kind?.description}>
                    {cats.flatMap(c => [<ListSubheader key={c}>{c}</ListSubheader>,
                        ...page.catalog.filter(k => k.category_he === c).map(k => <MenuItem key={k.kind} value={k.kind}>{k.label}</MenuItem>)])}
                </TextField>
                {kind && <>
                    <TextField label="שם ההתראה (גם נושא המייל)" value={r.name} onChange={e => setR({ ...r, name: e.target.value })} inputProps={{ maxLength: 200 }} />
                    {kind.params.length > 0 && (
                        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr 1fr' } }}>
                            {kind.params.map(p => p.type === 'bool'
                                ? <FormControlLabel key={p.key} control={<Checkbox checked={!!r.params[p.key]} onChange={e => setR({ ...r, params: { ...r.params, [p.key]: e.target.checked } })} />} label={p.label} />
                                : p.type === 'select'
                                    ? <TextField key={p.key} select size="small" label={p.label} value={String(r.params[p.key] ?? p.default)} onChange={e => setR({ ...r, params: { ...r.params, [p.key]: e.target.value } })}>
                                        {(p.options || []).map(([v, l]) => <MenuItem key={v} value={v}>{l}</MenuItem>)}</TextField>
                                    : <TextField key={p.key} size="small" type="number" label={p.label} value={Number(r.params[p.key] ?? p.default)} inputProps={{ min: p.min, max: p.max }}
                                        onChange={e => setR({ ...r, params: { ...r.params, [p.key]: Number(e.target.value) } })} />)}
                        </Box>
                    )}
                    {!kind.global && <Box>
                        <RadioGroup row value={r.tenants === null ? 'all' : 'some'} onChange={e => setR({ ...r, tenants: e.target.value === 'all' ? null : [] })}>
                            <FormControlLabel value="all" control={<Radio size="small" />} label="כל הלקוחות (גם שיחוברו בעתיד)" />
                            <FormControlLabel value="some" control={<Radio size="small" />} label="לקוחות מסוימים" />
                        </RadioGroup>
                        {r.tenants !== null && (
                            <Autocomplete multiple size="small" options={page.tenants} getOptionLabel={o => o.company + (o.demo ? ' (הדגמה)' : '')}
                                value={page.tenants.filter(t => (r.tenants || []).includes(t.id))} onChange={(_, v) => setR({ ...r, tenants: v.map(x => x.id) })}
                                renderInput={p => <TextField {...p} label="לקוחות" />} />
                        )}
                    </Box>}
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr' } }}>
                        <TextField size="small" label="נמענים (ריק = נמעני ברירת המחדל)" value={r.recipients || ''} onChange={e => setR({ ...r, recipients: e.target.value })}
                            placeholder={page.settings.alert_recipients || 'a@x.co.il, b@x.co.il'} inputProps={{ dir: 'ltr' }} helperText="כמה כתובות מופרדות בפסיק" />
                        <TextField size="small" type="number" label="לשלוח שוב את אותו פריט אחרי (ימים)" value={r.repeat_days ?? ''} inputProps={{ min: 0, max: 365 }}
                            onChange={e => setR({ ...r, repeat_days: e.target.value === '' ? null : Number(e.target.value) })}
                            helperText={`ריק = ${kind.repeat ? `${kind.repeat} ימים` : 'פעם אחת בלבד'}; 0 = פעם אחת`} />
                    </Box>
                    <FormControlLabel control={<Switch checked={r.enabled} onChange={e => setR({ ...r, enabled: e.target.checked })} />} label="פעילה" />
                    <Box>
                        <Button startIcon={<PreviewIcon />} onClick={async () => { try { setPreview(await api.m365AlertPreview(r)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); } }}
                            data-testid="m365-alert-preview-btn">מה הכלל מוצא עכשיו?</Button>
                        <PreviewView p={preview} />
                    </Box>
                </>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={busy || !r.kind || !r.name.trim() || (r.tenants !== null && !r.tenants.length)} data-testid="m365-alert-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

export const M365Alerts: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [page, setPage] = useState<M365AlertsPage | null>(null);
    const [edit, setEdit] = useState<M365AlertRule | null | 'new'>(null);
    const [preview, setPreview] = useState<{ name: string; p: M365AlertPreview } | null>(null);
    const [st, setSt] = useState<M365AlertsPage['settings'] | null>(null);
    const [error, setError] = useState('');
    const load = useCallback(() => api.m365Alerts().then(p => { setPage(p); setSt(p.settings); }).catch(e => setError(apiErrorText(e, 'שגיאה'))), []);
    useEffect(() => { load(); }, [load]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!page || !st) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const tenantsOf = (r: M365AlertRule) => (r.tenants === null ? 'כל הלקוחות' : page.tenants.filter(t => r.tenants!.includes(t.id)).map(t => t.company).join(', ') || '—');
    const toggle = async (r: M365AlertRule) => { try { await api.m365AlertUpdate(r.id!, { ...r, enabled: !r.enabled }); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); } };
    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="m365-alerts">
            {!page.smtp_ready && <Alert severity="warning">שרת הדואר של המערכת לא מוגדר (ניהול ← דואר יוצא) — ההתראות לא יישלחו.</Alert>}
            {!st.alert_recipients && <Alert severity="info">אין נמעני ברירת מחדל — כלל בלי נמענים משלו לא ישלח מייל. הגדירו למטה.</Alert>}
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>כללי התראה ({page.rules.length})</Typography>
                    {canWrite && <Button variant="contained" startIcon={<AddIcon />} onClick={() => setEdit('new')} data-testid="m365-alert-new">התראה חדשה</Button>}
                </Box>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                    הכללים נבדקים אחרי כל סנכרון של לקוח (בדרך כלל פעם בלילה, וגם בלחיצה על «סנכרון עכשיו»). כל פריט נשלח פעם אחת — או שוב אחרי מספר הימים שהוגדר.
                </Typography>
                <Box sx={{ overflowX: 'auto' }}>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>פעילה</TableCell><TableCell>התראה</TableCell><TableCell>לקוחות</TableCell><TableCell>נמענים</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>
                            {page.rules.map(r => (
                                <TableRow key={r.id} data-testid="m365-alert-row">
                                    <TableCell><Switch size="small" checked={r.enabled} disabled={!canWrite} onChange={() => toggle(r)} inputProps={{ 'aria-label': `${r.name} פעילה` }} /></TableCell>
                                    <TableCell><Typography variant="body2" fontWeight={600}>{r.name}</Typography><Typography variant="caption" color="text.secondary">{r.label}
                                        {Object.keys(r.params).length ? ` · ${Object.entries(r.params).map(([k, v]) => {
                                            const spec = page.catalog.find(c => c.kind === r.kind)?.params.find(p => p.key === k);
                                            const shown = typeof v === 'boolean' ? (v ? 'כן' : 'לא') : spec?.options?.find(o => o[0] === v)?.[1] ?? String(v);
                                            return `${spec?.label || k}: ${shown}`;
                                        }).join(', ')}` : ''}</Typography></TableCell>
                                    <TableCell>{tenantsOf(r)}</TableCell>
                                    <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{r.recipients || <Typography variant="caption" color="text.secondary">ברירת מחדל</Typography>}</TableCell>
                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                        <Tooltip title="מה הכלל מוצא עכשיו"><IconButton size="small" aria-label="תצוגה מקדימה" onClick={async () => setPreview({ name: r.name, p: await api.m365AlertPreview(r) })}><PreviewIcon fontSize="small" /></IconButton></Tooltip>
                                        {canWrite && <>
                                            <Tooltip title="מייל בדיקה"><IconButton size="small" aria-label="מייל בדיקה" onClick={async () => {
                                                try { const x = await api.m365AlertTest(r.id!); enqueueSnackbar(x.status === 'test' ? `נשלח מייל בדיקה אל ${x.recipients.join(', ')}` : `לא נשלח: ${x.error}`, { variant: x.status === 'test' ? 'success' : 'error' }); load(); }
                                                catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                                            }}><SendIcon fontSize="small" /></IconButton></Tooltip>
                                            <Tooltip title="עריכה"><IconButton size="small" aria-label="עריכה" onClick={() => setEdit(r)}><EditIcon fontSize="small" /></IconButton></Tooltip>
                                            <Tooltip title="מחיקה"><IconButton size="small" aria-label="מחיקה" onClick={async () => { if (window.confirm(`למחוק את «${r.name}»?`)) { await api.m365AlertDelete(r.id!); load(); } }}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                                        </>}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Box>
            </Paper>

            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, alignItems: 'start' }}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>נמענים וזיהוי כניסות חשודות</Typography>
                    <Box sx={{ display: 'grid', gap: 2 }}>
                        <TextField size="small" label="נמעני ברירת מחדל" value={st.alert_recipients} disabled={!canWrite} onChange={e => setSt({ ...st, alert_recipients: e.target.value })}
                            inputProps={{ dir: 'ltr', 'data-testid': 'm365-alert-recipients' }} helperText="כמה כתובות מופרדות בפסיק; כלל עם נמענים משלו שולח רק אליהם" />
                        <Autocomplete multiple freeSolo size="small" options={['IL', 'US', 'GB', 'DE', 'FR', 'NL', 'CY', 'GR', 'IT', 'ES']} value={st.allowed_countries} disabled={!canWrite}
                            onChange={(_, v) => setSt({ ...st, allowed_countries: (v as string[]).map(x => x.trim().toUpperCase()).filter(x => /^[A-Z]{2}$/.test(x)) })}
                            renderInput={p => <TextField {...p} label="מדינות שכניסה מהן לא נחשבת חשודה (קוד בן 2 אותיות)" helperText="בדיקה בפורטל בלבד: כניסה מוצלחת ממדינה אחרת = אירוע חשוד. ב-Microsoft 365 לא משתנה דבר ושום כניסה לא נחסמת. אפשר רשימה אחרת ללקוח מסוים בלשונית «סנכרון ופרטים» שלו" />} />
                        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(2, 1fr)' }}>
                            <TextField size="small" type="number" label="ימי יומן כניסות לבדיקה" value={st.signin_days} disabled={!canWrite} onChange={e => setSt({ ...st, signin_days: Number(e.target.value) })} inputProps={{ min: 1, max: 30 }} />
                            <TextField size="small" type="number" label="כשלונות של משתמש = אירוע" value={st.failed_per_user} disabled={!canWrite} onChange={e => setSt({ ...st, failed_per_user: Number(e.target.value) })} inputProps={{ min: 3, max: 1000 }} />
                            <TextField size="small" type="number" label="משתמשים מאותה כתובת = ניחוש סיסמאות" value={st.spray_users} disabled={!canWrite} onChange={e => setSt({ ...st, spray_users: Number(e.target.value) })} inputProps={{ min: 2, max: 1000 }} />
                            <TextField size="small" type="number" label="«נסיעה בלתי אפשרית» תוך (שעות)" value={st.travel_hours} disabled={!canWrite} onChange={e => setSt({ ...st, travel_hours: Number(e.target.value) })} inputProps={{ min: 1, max: 48 }} />
                        </Box>
                        {canWrite && <Box><Button variant="outlined" data-testid="m365-alert-settings-save" onClick={async () => {
                            try { await api.m365AlertSettings(st); enqueueSnackbar('נשמר — חל מהסנכרון הבא', { variant: 'success' }); load(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
                        }}>שמירה</Button></Box>}
                    </Box>
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>מיילים שנשלחו</Typography>
                    {page.sends.length ? (
                        <Box sx={{ maxHeight: 460, overflow: 'auto' }}>
                            {page.sends.map(x => (
                                <Box key={x.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                                        <Chip size="small" label={x.status === 'sent' ? 'נשלח' : x.status === 'test' ? 'בדיקה' : 'נכשל'} color={x.status === 'error' ? 'error' : x.status === 'test' ? 'default' : 'success'} variant="outlined" sx={{ height: 20 }} />
                                        <Typography variant="body2" fontWeight={600} sx={{ flex: 1 }} noWrap title={x.subject || ''}>{x.subject}</Typography>
                                        <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{dt(x.sent_at)}</Typography>
                                    </Box>
                                    <Typography variant="caption" color="text.secondary" dir="ltr" display="block" sx={{ textAlign: 'start' }}>{x.recipients}</Typography>
                                    {x.error && <Typography variant="caption" color="error">{x.error}</Typography>}
                                </Box>
                            ))}
                        </Box>
                    ) : <Typography variant="body2" color="text.secondary">עוד לא נשלחו התראות</Typography>}
                </Paper>
            </Box>

            {edit && <RuleDialog page={page} rule={edit === 'new' ? null : edit} onClose={() => setEdit(null)} onSaved={load} />}
            <Dialog open={!!preview} onClose={() => setPreview(null)} maxWidth="md" fullWidth>
                <DialogTitle>{preview?.name} — מה נמצא עכשיו</DialogTitle>
                <DialogContent dividers><PreviewView p={preview?.p || null} /><Divider sx={{ my: 1 }} />
                    <Typography variant="caption" color="text.secondary">«חדשים לשליחה» — מה שיישלח בבדיקה הבאה אחרי סנכרון; מה שכבר נשלח לא נשלח שוב עד שיעבור זמן החזרה.</Typography></DialogContent>
                <DialogActions><Button onClick={() => setPreview(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Box>
    );
};
