/**
 * «ניהול» → «דואר יוצא» → «דוח גרסה» (backend services/release_mail.py, routers/release_mail.py): the e-mail
 * «what is new» sent once per deployed version through the system SMTP. On / off, recipients (empty = Creator users),
 * every version's preview, a test to me, history.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Paper, Switch,
    Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Visibility as PreviewIcon, Send as SendIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type ReleaseMailOut } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { apiErrorText } from '../../utils/passwords';

const C_HE: Record<string, string> = { features: 'חידושים', improvements: 'שיפורים', fixes: 'תיקונים', security: 'אבטחה' };

export const ReleaseMailSection: React.FC = () => {
    const { user } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const canWrite = checkPermission(user, 'system.smtp', 'write');
    const [d, setD] = useState<ReleaseMailOut | null>(null);
    const [recipients, setRecipients] = useState('');
    const [preview, setPreview] = useState<{ version: string; html: string } | null>(null);
    const [busy, setBusy] = useState('');
    const load = useCallback(() => api.releaseMail().then(x => { setD(x); setRecipients(x.settings.recipients); }).catch(() => undefined), []);
    useEffect(() => { load(); }, [load]);
    if (!d) return null;
    const save = async (enabled: boolean, rec = recipients) => {
        try { const x = await api.saveReleaseMail({ enabled, recipients: rec }); setD(x); enqueueSnackbar('נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); }
    };
    const send = async (version: string, toMe: boolean) => {
        if (!toMe && !window.confirm(`לשלוח את דוח גרסה ${version} לכל הנמענים עכשיו?`)) return;
        setBusy(version + toMe);
        try {
            const r = await api.sendReleaseMail(version, toMe ? [user?.email || ''] : undefined);
            enqueueSnackbar(`נשלח אל ${r.to.join(', ')}`, { variant: 'success' });
            load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error', autoHideDuration: 9000 }); }
        finally { setBusy(''); }
    };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2.5 }} data-testid="mail-release">
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                <Box sx={{ flex: 1, minWidth: 240 }}>
                    <Typography variant="h6" fontWeight={700}>דוח גרסה במייל</Typography>
                    <Typography variant="body2" color="text.secondary">
                        כשעולה גרסה חדשה של הפורטל נשלח מייל אחד בעברית עם כל מה שהיא מביאה — חידושים, שיפורים, תקלות שתוקנו ואבטחה.
                        מעוצב כך שאפשר להעביר אותו כמו שהוא להנהלה ולכל המשתמשים. נשלח פעם אחת לכל גרסה, דרך שרת הדואר של המערכת.
                    </Typography>
                </Box>
                <FormControlLabel control={<Switch checked={d.settings.enabled} disabled={!canWrite} onChange={e => save(e.target.checked)} data-testid="release-enabled" />}
                    label={d.settings.enabled ? 'פעיל' : 'כבוי'} />
            </Box>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', flexWrap: 'wrap', mb: 2 }}>
                <TextField size="small" sx={{ flex: 1, minWidth: 280 }} label="נמענים" value={recipients} disabled={!canWrite} onChange={e => setRecipients(e.target.value)}
                    inputProps={{ dir: 'ltr' }} placeholder={d.default_recipients.join(', ')}
                    helperText={`כמה כתובות מופרדות בפסיק. ריק = משתמשי Creator (${d.default_recipients.join(', ') || 'אין'})`} />
                {canWrite && <Button variant="outlined" onClick={() => save(d.settings.enabled)} disabled={recipients === d.settings.recipients}>שמירה</Button>}
            </Box>
            <Alert severity={d.last_version === d.current ? 'success' : d.has_notes ? 'info' : 'warning'} sx={{ mb: 2 }}>
                הגרסה המותקנת: <b dir="ltr">{d.current}</b>.{' '}
                {d.last_version === d.current ? `הדוח שלה נשלח ${d.last_at ? new Date(d.last_at + 'Z').toLocaleString('he-IL') : ''}.`
                    : !d.has_notes ? 'אין לה עדיין דוח גרסה — לא יישלח מייל.'
                        : d.settings.enabled ? 'הדוח שלה יישלח אוטומטית בדקות הקרובות.' : 'השליחה האוטומטית כבויה בשרת הזה.'}
            </Alert>
            <Table size="small">
                <TableHead><TableRow><TableCell>גרסה</TableCell><TableCell>תאריך</TableCell><TableCell>כותרת</TableCell><TableCell>תוכן</TableCell><TableCell /></TableRow></TableHead>
                <TableBody>{d.versions.map(v => (
                    <TableRow key={v.version}>
                        <TableCell dir="ltr" sx={{ fontWeight: 700 }}>{v.version}</TableCell>
                        <TableCell>{v.date ? new Date(v.date).toLocaleDateString('he-IL') : '—'}</TableCell>
                        <TableCell>{v.title}</TableCell>
                        <TableCell><Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>{Object.entries(v.counts).filter(([, n]) => n).map(([k, n]) => <Chip key={k} size="small" variant="outlined" label={`${n} ${C_HE[k]}`} />)}</Box></TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>
                            <Button size="small" startIcon={<PreviewIcon />} data-testid={`release-preview-${v.version}`}
                                onClick={async () => { try { setPreview({ version: v.version, html: await api.releaseMailPreview(v.version) }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); } }}>תצוגה</Button>
                            {canWrite && <Button size="small" disabled={!!busy || !user?.email} startIcon={busy === v.version + true ? <CircularProgress size={14} /> : <SendIcon />}
                                onClick={() => send(v.version, true)}>בדיקה אליי</Button>}
                            {canWrite && <Button size="small" disabled={!!busy} onClick={() => send(v.version, false)}>לכל הנמענים</Button>}
                        </TableCell>
                    </TableRow>))}
                </TableBody>
            </Table>
            {d.history.length > 0 && <>
                <Typography variant="subtitle2" sx={{ mt: 2 }}>נשלחו</Typography>
                {d.history.slice(0, 8).map((h, i) => (
                    <Typography key={i} variant="caption" component="div" color={h.ok ? 'text.secondary' : 'error'}>
                        {new Date(h.at + 'Z').toLocaleString('he-IL')} · גרסה <span dir="ltr">{h.version}</span>{h.test ? ' (בדיקה)' : ''} · {h.ok ? `אל ${h.to.join(', ')}` : `נכשל: ${h.error}`}
                    </Typography>
                ))}
            </>}
            <Dialog open={!!preview} onClose={() => setPreview(null)} maxWidth="md" fullWidth>
                <DialogTitle>דוח גרסה {preview?.version} — כפי שיישלח</DialogTitle>
                <DialogContent sx={{ p: 0 }}>
                    {preview && <iframe title="release" srcDoc={preview.html} sandbox="" style={{ width: '100%', height: '75vh', border: 0 }} data-testid="release-frame" />}
                </DialogContent>
                <DialogActions><Button onClick={() => setPreview(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Paper>
    );
};
