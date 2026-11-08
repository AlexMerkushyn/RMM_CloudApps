/**
 * «טלפונים» — the list MAC → internal number (docs/asterisc/INTEGRATION_PLAN.md, stage 2). The portal's list is the truth: every change
 * goes to the PBX first (it rewrites the settings files of the phones) and stays in the portal only when the PBX accepted it.
 * «טלפונים חדשים»: a phone that asked the settings server for a file and is not in the list gets its number in one click.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, Delete as DeleteIcon, Edit as EditIcon, Refresh as RefreshIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpDrift, TpPhone, TpPutResult, TpUnknown } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const ALE_PREFIX = '3c28a6';
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');
const normMac = (v: string) => v.replace(/[^0-9a-fA-F]/g, '').toLowerCase();
const pretty = (m: string) => (m.length === 12 ? m.match(/../g)!.join(':') : m);

interface Form { mac: string; ext: string; model: string; note: string; edit: boolean; assign: boolean }
const EMPTY: Form = { mac: '', ext: '', model: '', note: '', edit: false, assign: false };

export const TpPhones: React.FC<{ canRead: boolean; canWrite: boolean; canAssign: boolean }> = ({ canRead, canWrite, canAssign }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [phones, setPhones] = useState<TpPhone[]>([]);
    const [unknown, setUnknown] = useState<TpUnknown[]>([]);
    const [exts, setExts] = useState<{ ext: string; name: string }[]>([]);
    const [drift, setDrift] = useState<TpDrift | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [form, setForm] = useState<Form | null>(null);
    const load = useCallback(async () => {
        setBusy(true);
        try {
            if (canRead) {
                const d = await api.tpPhones();
                setPhones(d.phones); setUnknown(d.unknown); setExts(d.extensions); setDrift(d.drift); setError(d.pbx_error || '');
            } else {
                const d = await api.tpUnknown();
                setUnknown(d.unknown); setExts(d.extensions); setError(d.pbx_error || '');
            }
        } catch (e) { setError(apiErrorText(e, 'לא ניתן לטעון את רשימת הטלפונים')); } finally { setBusy(false); }
    }, [canRead]);
    useEffect(() => { load(); }, [load]);

    const done = (r: TpPutResult, text: string) => {
        const skipped = r.skipped?.length ? ` · ${r.skipped.length} דולגו` : '';
        enqueueSnackbar(`${text} — ${r.files ?? '?'} קבצי הגדרות${skipped}`, { variant: r.skipped?.length ? 'warning' : 'success' });
        return load();
    };
    const run = async (fn: () => Promise<TpPutResult>, text: string) => {
        setBusy(true);
        try { await done(await fn(), text); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); setBusy(false); }
    };
    const submit = async () => {
        if (!form) return;
        const mac = normMac(form.mac);
        const body = { mac, ext: form.ext, model: form.model || undefined, note: form.note || undefined };
        let confirmNonAle = false;
        if (!form.edit && !mac.startsWith(ALE_PREFIX)) {
            if (!window.confirm('כתובת ה-MAC אינה של ALE (3C:28:A6) — זה לא טלפון M7 מוכר. להוסיף בכל זאת?')) return;
            confirmNonAle = true;
        }
        setForm(null);
        await run(async () => {
            if (form.edit) return api.tpEditPhone(mac, { ext: form.ext, model: form.model || undefined, note: form.note || undefined });
            return form.assign ? api.tpAssignPhone({ ...body, confirm_non_ale: confirmNonAle }) : api.tpAddPhone({ ...body, confirm_non_ale: confirmNonAle });
        }, form.edit ? 'נשמר' : 'הטלפון נוסף');
    };
    const remove = async (p: TpPhone) => {
        if (!window.confirm(`למחוק את הטלפון ${p.mac_text} (מספר ${p.ext}) מהרשימה?\nקובץ ההגדרות שלו יימחק במרכזייה; הטלפון ימשיך לעבוד עם ההגדרות האחרונות עד איתחול או איפוס.`)) return;
        await run(() => api.tpDeletePhone(p.mac), 'הטלפון נמחק');
    };
    const importFromPbx = async () => {
        setBusy(true);
        try { const r = await api.tpImportPhones(); enqueueSnackbar(`יובאו ${r.added} טלפונים מהמרכזייה`, { variant: 'success' }); await load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הייבוא נכשל'), { variant: 'error' }); setBusy(false); }
    };
    const name = (ext: string) => exts.find(e => e.ext === ext)?.name;
    const drifted = !!drift && (drift.only_portal.length > 0 || drift.only_pbx.length > 0 || drift.different.length > 0);
    const sendToPbx = async () => {
        const removing = drift?.only_pbx.length || 0;
        if (!window.confirm('לשלוח למרכזייה את הרשימה של הפורטל? הרשימה במרכזייה תוחלף.')) return;
        await run(() => api.tpSyncPhones('to_pbx', { confirm_removals: removing > 3 && window.confirm(`${removing} טלפונים שקיימים רק במרכזייה יימחקו משם. לאשר?`) }), 'הרשימה נשלחה למרכזייה');
    };
    const takeFromPbx = async () => {
        if (!window.confirm('להחליף את הרשימה בפורטל ברשימה של המרכזייה? מה שקיים רק בפורטל יימחק.')) return;
        await run(() => api.tpSyncPhones('from_pbx', { confirm: true }), 'הרשימה נטענה מהמרכזייה');
    };

    return (
        <Box>
            {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}
            {canRead && drifted && <Alert severity="warning" sx={{ mb: 2 }} data-testid="tp-drift"
                action={canWrite ? <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                    <Button size="small" onClick={sendToPbx} disabled={busy}>שליחת הרשימה של הפורטל למרכזייה</Button>
                    <Button size="small" onClick={takeFromPbx} disabled={busy}>קבלת הרשימה מהמרכזייה</Button>
                </Box> : undefined}>
                הרשימה בפורטל והרשימה במרכזייה שונות:
                {drift!.only_pbx.length > 0 && <div>רק במרכזייה: {drift!.only_pbx.map(pretty).join(', ')}</div>}
                {drift!.only_portal.length > 0 && <div>רק בפורטל: {drift!.only_portal.map(pretty).join(', ')}</div>}
                {drift!.different.map(d => <div key={d.mac}>{pretty(d.mac)}: בפורטל {d.portal}, במרכזייה {d.pbx}</div>)}
            </Alert>}

            {unknown.length > 0 && <Paper variant="outlined" sx={{ p: 2, mb: 2 }} data-testid="tp-unknown">
                <Typography fontWeight={600} sx={{ mb: 1 }}>טלפונים חדשים — ביקשו קובץ הגדרות ואינם ברשימה</Typography>
                {unknown.map(u => (
                    <Box key={u.mac} sx={{ display: 'flex', alignItems: 'center', gap: 1.5, py: 0.5, flexWrap: 'wrap' }}>
                        <Typography dir="ltr" fontFamily="monospace">{u.mac_text}</Typography>
                        {!u.ale && <Chip size="small" color="warning" label="לא ALE" />}
                        <Typography variant="caption" color="text.secondary">{u.requests} בקשות · לאחרונה {when(u.last_seen)}</Typography>
                        <Box sx={{ flexGrow: 1 }} />
                        {canAssign && <Button size="small" variant="outlined" onClick={() => setForm({ ...EMPTY, mac: u.mac_text, assign: true })} data-testid={`tp-assign-${u.mac}`}>הקצאת מספר</Button>}
                    </Box>
                ))}
            </Paper>}

            {canRead && <>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                    <Typography fontWeight={600} sx={{ flexGrow: 1 }}>טלפונים ({phones.length})</Typography>
                    {canWrite && phones.length === 0 && !error && <Button size="small" variant="outlined" onClick={importFromPbx} disabled={busy} data-testid="tp-import">ייבוא מהמרכזייה</Button>}
                    {canWrite && <Button size="small" variant="contained" startIcon={<AddIcon />} onClick={() => setForm({ ...EMPTY })} disabled={busy} data-testid="tp-add">טלפון חדש</Button>}
                    <Button size="small" startIcon={<RefreshIcon />} onClick={load} disabled={busy}>רענון</Button>
                </Box>
                <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>MAC</TableCell><TableCell>מספר פנימי</TableCell><TableCell>דגם</TableCell><TableCell>מיקום / הערה</TableCell><TableCell>איסוף הגדרות אחרון</TableCell><TableCell>רשום</TableCell><TableCell>נרשם לאחרונה</TableCell><TableCell /></TableRow></TableHead>
                        <TableBody>
                            {phones.map(p => (
                                <TableRow key={p.mac} data-testid={`tp-phone-${p.mac}`}>
                                    <TableCell dir="ltr" sx={{ textAlign: 'right', fontFamily: 'monospace' }}>{p.mac_text}{!p.ale && <Chip size="small" color="warning" label="לא ALE" sx={{ ml: 1 }} />}</TableCell>
                                    <TableCell>{p.ext}{name(p.ext) ? ` — ${name(p.ext)}` : ''}</TableCell>
                                    <TableCell>{p.model}</TableCell><TableCell>{p.note}</TableCell>
                                    <TableCell>{when(p.last_fetch)}</TableCell>
                                    <TableCell>{p.registered ? <Chip size="small" color="success" label="רשום" /> : <Chip size="small" variant="outlined" label="לא רשום" />}</TableCell>
                                    <TableCell>{p.registered ? 'עכשיו' : p.last_registered_at ? when(p.last_registered_at) : p.unregistered_since ? `לא רשום מאז ${when(p.unregistered_since)}` : '—'}</TableCell>
                                    <TableCell align="right">{canWrite && <>
                                        <Tooltip title="עריכה"><IconButton size="small" onClick={() => setForm({ mac: p.mac_text, ext: p.ext, model: p.model || '', note: p.note || '', edit: true, assign: false })}><EditIcon fontSize="small" /></IconButton></Tooltip>
                                        <Tooltip title="מחיקה"><IconButton size="small" onClick={() => remove(p)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                                    </>}</TableCell>
                                </TableRow>
                            ))}
                            {!phones.length && <TableRow><TableCell colSpan={8}><Typography variant="body2" color="text.secondary">אין טלפונים ברשימה.</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Paper>
            </>}

            <Dialog open={!!form} onClose={() => setForm(null)} maxWidth="xs" fullWidth>
                <DialogTitle>{form?.edit ? 'עריכת טלפון' : form?.assign ? 'הקצאת מספר לטלפון חדש' : 'טלפון חדש'}</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }}>
                    <TextField label="כתובת MAC" size="small" value={form?.mac || ''} disabled={!!form?.edit || !!form?.assign} onChange={e => setForm(f => f && { ...f, mac: e.target.value })}
                        slotProps={{ htmlInput: { dir: 'ltr', 'data-testid': 'tp-form-mac' } }} helperText="3C:28:A6:… (12 ספרות הקסדצימליות)" />
                    <TextField select label="מספר פנימי" size="small" value={form?.ext || ''} onChange={e => setForm(f => f && { ...f, ext: e.target.value })} slotProps={{ htmlInput: { 'data-testid': 'tp-form-ext' } }}>
                        {exts.map(e => <MenuItem key={e.ext} value={e.ext}>{e.ext} — {e.name}</MenuItem>)}
                    </TextField>
                    {!form?.assign && <TextField label="דגם (לא חובה)" size="small" value={form?.model || ''} onChange={e => setForm(f => f && { ...f, model: e.target.value })} />}
                    <TextField label="מיקום / הערה (לא חובה)" size="small" value={form?.note || ''} onChange={e => setForm(f => f && { ...f, note: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setForm(null)}>ביטול</Button>
                    <Button variant="contained" onClick={submit} disabled={busy || normMac(form?.mac || '').length !== 12 || !form?.ext} data-testid="tp-form-save">שמירה</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
