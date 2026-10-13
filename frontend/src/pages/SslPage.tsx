import React, { useCallback, useEffect, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog,
    DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, MenuItem, Paper, Radio, RadioGroup, Switch, Tab,
    Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Autorenew as RenewIcon, CheckCircle as OkIcon, Delete as DeleteIcon, Download as DownloadIcon, ExpandMore as ExpandMoreIcon,
    Lock as LockIcon, LockOpen as LockOpenIcon, Refresh as RefreshIcon, UploadFile as UploadIcon, VerifiedUser as LeIcon,
    Build as SelfIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { differenceInDays, format } from 'date-fns';
import { api } from '../api/client';
import type { DomainIntegration } from '../types/domain';
import type { TlsCertificate, TlsEvent, TlsStatus } from '../types/tls';
import { apiErrorText } from '../utils/passwords';

const SOURCE: Record<string, string> = { letsencrypt: "Let's Encrypt", upload: 'הועלתה', self_signed: 'חתימה עצמית' };
const ACTION: Record<string, string> = { issue: 'הנפקה', renew: 'חידוש', upload: 'העלאה', self_signed: 'חתימה עצמית', apply: 'החלה על האתר', delete: 'מחיקה' };
const fmt = (v?: string | null) => (v ? format(new Date(v), 'dd/MM/yyyy') : '—');
const fmtTime = (v?: string | null) => (v ? format(new Date(v), 'dd/MM/yyyy HH:mm') : '—');
const days = (v?: string | null) => (v ? differenceInDays(new Date(v), new Date()) : null);

const Expiry: React.FC<{ date: string | null }> = ({ date }) => {
    const d = days(date);
    if (d === null) return <>—</>;
    return (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
            {fmt(date)}
            <Chip size="small" label={d < 0 ? `פג לפני ${-d} ימים` : `${d} ימים`} color={d < 14 ? 'error' : d < 30 ? 'warning' : 'success'} />
        </Box>
    );
};

const NamesInput: React.FC<{ value: string[]; onChange: (v: string[]) => void; label: string; helper?: string }> = ({ value, onChange, label, helper }) => (
    <Autocomplete multiple freeSolo options={[] as string[]} value={value}
        onChange={(_, v) => onChange((v as string[]).map(x => x.trim().toLowerCase()).filter(Boolean))}
        renderTags={(v, getTagProps) => v.map((o, i) => <Chip {...getTagProps({ index: i })} key={o} label={<span dir="ltr">{o}</span>} size="small" />)}
        renderInput={p => <TextField {...p} label={label} helperText={helper || 'Enter אחרי כל שם'} inputProps={{ ...p.inputProps, dir: 'ltr' }} />} />
);

/** Can this browser open https://<host>/ ? (no-cors: any answer counts; a closed port 443 or an untrusted certificate fails) */
/** https://<name>[:port] — the public HTTPS address (port omitted when 443) */
const httpsBase = (hostname: string, port: number) => `https://${hostname}${port && port !== 443 ? `:${port}` : ''}`;

async function httpsReachable(base: string): Promise<boolean> {
    const ctrl = new AbortController();
    const t = window.setTimeout(() => ctrl.abort(), 7000);
    try {
        await fetch(`${base}/favicon.ico?reach=${Date.now()}`, { mode: 'no-cors', cache: 'no-store', signal: ctrl.signal });
        return true;
    } catch {
        return false;
    } finally {
        window.clearTimeout(t);
    }
}

/** Creator: SSL of the portal's own site — certificates (Let's Encrypt, upload, self-signed), HTTPS settings, history. */
/** «ניהול» → «תעודת SSL» (Creator only); `embedded` = inside the admin page (no own padding / big title). */
export default function SslPage({ embedded = false }: { embedded?: boolean }) {
    const { enqueueSnackbar } = useSnackbar();
    const [status, setStatus] = useState<TlsStatus | null>(null);
    const [certs, setCerts] = useState<TlsCertificate[]>([]);
    const [events, setEvents] = useState<TlsEvent[]>([]);
    const [form, setForm] = useState({ https: false, redirect: true, hsts: false, server_names: [] as string[], active_cert_id: '', https_port: 443 });
    const [applying, setApplying] = useState(false);
    const [dialog, setDialog] = useState<'le' | 'upload' | 'self' | null>(null);
    const [logCert, setLogCert] = useState<TlsCertificate | null>(null);

    const load = useCallback(async () => {
        try {
            const [s, c, e] = await Promise.all([api.getTlsStatus(), api.getTlsCertificates(), api.getTlsEvents()]);
            setStatus(s);
            setCerts(c);
            setEvents(e);
            setForm({ https: s.settings.https, redirect: s.settings.redirect, hsts: s.settings.hsts,
                server_names: s.settings.server_names, active_cert_id: s.settings.active_cert_id || '', https_port: s.settings.https_port || 443 });
        } catch (err) {
            enqueueSnackbar(apiErrorText(err, 'שגיאה בטעינה'), { variant: 'error' });
        }
    }, [enqueueSnackbar]);

    useEffect(() => { load(); }, [load]);

    // opened at the address of a pending risky change: the page loaded, so the change works — confirm it
    useEffect(() => {
        if (!status?.pending) return;
        api.confirmTls().then(() => {
            enqueueSnackbar('השינוי אושר — האתר נגיש בכתובת הזו', { variant: 'success' });
            setStatus(st => (st ? { ...st, pending: null } : st));
        }).catch(() => undefined);
    }, [status?.pending, enqueueSnackbar]);

    // poll while a Let's Encrypt request runs
    const pending = certs.some(c => c.status === 'pending');
    useEffect(() => {
        if (!pending) return;
        const t = window.setInterval(async () => {
            const c = await api.getTlsCertificates().catch(() => null);
            if (!c) return;
            setCerts(c);
            if (!c.some(x => x.status === 'pending')) {
                load();
                const done = c.find(x => x.source === 'letsencrypt');
                enqueueSnackbar(done?.status === 'valid' ? 'התעודה הונפקה' : 'ההנפקה נכשלה — ראה פרטים', { variant: done?.status === 'valid' ? 'success' : 'error' });
            }
        }, 4000);
        return () => window.clearInterval(t);
    }, [pending, load, enqueueSnackbar]);

    const apply = async () => {
        if (form.https && form.hsts && !window.confirm('HSTS גורם לדפדפנים לסרב ל-HTTP לשנה שלמה. להמשיך?')) return;
        if (!status?.helper.managed && !window.confirm('זו ההחלה הראשונה: הפורטל ייקח לניהולו את קובץ ה-nginx של האתר (גיבוי של הקובץ הקודם נשמר). להמשיך?')) return;
        setApplying(true);
        const base = httpsBase(window.location.hostname, form.https_port);
        const payload = { ...form, active_cert_id: form.active_cert_id || null };
        try {
            const forcing = form.https && (form.redirect || form.hsts);
            if (forcing) {
                // HTTPS first without forcing it, then check from this browser before sending everybody there
                if (!status?.helper.applied?.https || status.helper.applied.cert_id !== payload.active_cert_id) {
                    const step = await api.applyTlsSettings({ ...payload, redirect: false, hsts: false });
                    if (step.pending_confirm) await api.confirmTls();   // HTTP keeps working, nothing to confirm
                }
                if (!(await httpsReachable(base))) {
                    enqueueSnackbar(`HTTPS הופעל, אבל הדפדפן לא מצליח לפתוח את ${base} — ההפניה לא הופעלה. `
                        + `בדרך כלל פורט ${form.https_port} לא מועבר לשרת בחומת האש / בנתב, או שהתעודה לא מתאימה לכתובת הזו.`, { variant: 'warning', autoHideDuration: 15000 });
                    load();
                    return;
                }
            }
            const r = await api.applyTlsSettings(payload);
            enqueueSnackbar('ההגדרות הוחלו על האתר', { variant: 'success' });
            const target = form.https && form.redirect ? `${base}/admin/ssl`
                : !form.https && window.location.protocol === 'https:' ? `http://${window.location.hostname}/admin/ssl` : null;
            if (r.pending_confirm && target && !window.location.href.startsWith(target.replace('/admin/ssl', ''))) {
                enqueueSnackbar(`עובר ל-${target}. אם הדף לא נטען — ההגדרות הקודמות יחזרו אוטומטית תוך ${Math.round((r.confirm_seconds || 180) / 60)} דקות.`, { variant: 'info' });
                window.setTimeout(() => window.location.assign(target), 1500);
                return;
            }
            if (r.pending_confirm) await api.confirmTls();
            load();
        } catch (err) {
            enqueueSnackbar(apiErrorText(err, 'החלת ההגדרות נכשלה'), { variant: 'error' });
            load();
        } finally {
            setApplying(false);
        }
    };

    const act = async (fn: () => Promise<unknown>, ok: string, fail: string) => {
        try {
            await fn();
            enqueueSnackbar(ok, { variant: 'success' });
            load();
        } catch (err) {
            enqueueSnackbar(apiErrorText(err, fail), { variant: 'error' });
        }
    };

    if (!status) return <Box display="flex" justifyContent="center" mt={6}><CircularProgress /></Box>;
    const helper = status.helper;
    const validCerts = certs.filter(c => c.status === 'valid' && (days(c.not_after) ?? -1) >= 0);
    const live = status.live;

    return (
        <Box sx={embedded ? undefined : { p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, flexWrap: 'wrap' }}>
                {status.settings.https ? <LockIcon color="success" fontSize="large" /> : <LockOpenIcon color="warning" fontSize="large" />}
                <Typography variant={embedded ? 'h5' : 'h4'} fontWeight={600} sx={{ flexGrow: 1 }}>תעודת SSL של הפורטל</Typography>
                <Button startIcon={<RefreshIcon />} onClick={load}>רענן</Button>
            </Box>

            {status.pending && (
                <Alert severity="warning" sx={{ mb: 2 }} action={<Button color="inherit" onClick={() => api.confirmTls().then(load)}>אשר</Button>}>
                    שינוי בהגדרות ה-HTTPS ממתין לאישור. אם לא יאושר עד {fmtTime(status.pending.deadline + 'Z')}, ההגדרות הקודמות יחזרו אוטומטית.
                </Alert>
            )}
            {helper.ok && helper.outdated && (
                <Alert severity="error" sx={{ mb: 2 }} data-testid="ssl-helper-outdated">
                    {helper.outdated}
                    <Typography variant="body2" sx={{ mt: 1 }}>על השרת, בתיקיית הפורטל: <code dir="ltr">sudo bash scripts/install_tls_helper.sh</code> — ואז «החל על האתר» כאן.</Typography>
                </Alert>
            )}
            {!helper.installed || !helper.ok ? (
                <Alert severity="error" sx={{ mb: 2 }}>
                    רכיב הניהול של nginx אינו זמין: {helper.error}
                    <Typography variant="body2" sx={{ mt: 1 }}>התקנה חד-פעמית על השרת: <code dir="ltr">sudo bash scripts/install_tls_helper.sh</code></Typography>
                </Alert>
            ) : !helper.managed && helper.unmanaged_https ? (
                <Alert severity="warning" sx={{ mb: 2 }}>
                    באתר כבר מוגדר HTTPS ידנית (מחוץ לפורטל). ההחלה הראשונה תחליף את קובץ ה-nginx: כדי לא לאבד את ה-HTTPS,
                    קודם יש להעלות או להנפיק תעודה ולהחיל עם "HTTPS פעיל". גיבוי של הקובץ הקודם יישמר ב-/etc/servicedesk/backup.
                </Alert>
            ) : !helper.managed && (
                <Alert severity="info" sx={{ mb: 2 }}>
                    קובץ ה-nginx של האתר עדיין לא מנוהל ע״י הפורטל. בהחלה הראשונה (גם בלי HTTPS) הפורטל יכתוב אותו מחדש מהתבנית ויישמר גיבוי.
                    זה נדרש גם לאימות HTTP-01 של Let's Encrypt.
                </Alert>
            )}

            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2, mb: 2 }}>
                <Paper variant="outlined" sx={{ p: 2 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>מה האתר מגיש כרגע</Typography>
                    {!status.settings.https && !helper.unmanaged_https ? (
                        <Typography>HTTPS כבוי — האתר זמין רק ב-HTTP.</Typography>
                    ) : live?.ok ? (
                        <>
                            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
                                <Chip size="small" color={live.trusted ? 'success' : 'warning'} icon={live.trusted ? <OkIcon /> : undefined}
                                    label={live.trusted ? 'תעודה מאושרת' : 'תעודה לא מאושרת (חתימה עצמית / שם לא תואם)'} />
                                <Chip size="small" label={live.protocol} variant="outlined" />
                            </Box>
                            <Typography variant="body2" dir="ltr" sx={{ textAlign: 'right' }}>{live.cert?.sans.join(', ')}</Typography>
                            <Typography variant="body2">מנפיק: {live.cert?.issuer} · בתוקף עד {fmt(live.cert?.not_after)} ({live.cert?.days_left} ימים)</Typography>
                        </>
                    ) : <Alert severity="error">{live?.error || 'לא נבדק'}</Alert>}
                    {helper.applied?.applied_at && <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>הוחל לאחרונה: {fmtTime(helper.applied.applied_at)}</Typography>}
                </Paper>

                <Paper variant="outlined" sx={{ p: 2 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1 }}>הגדרות האתר</Typography>
                    <NamesInput label="שמות האתר (server_name)" value={form.server_names} onChange={v => setForm({ ...form, server_names: v })} />
                    <FormControlLabel sx={{ mt: 1 }} label="HTTPS פעיל" control={<Switch checked={form.https} onChange={e => setForm({ ...form, https: e.target.checked })} />} />
                    {form.https && (
                        <>
                            <TextField select fullWidth size="small" label="תעודה" value={form.active_cert_id} sx={{ mt: 1 }}
                                onChange={e => setForm({ ...form, active_cert_id: e.target.value })}>
                                {validCerts.map(c => (
                                    <MenuItem key={c.id} value={c.id}>{c.name} — {SOURCE[c.source]}, עד {fmt(c.not_after)}</MenuItem>
                                ))}
                            </TextField>
                            <TextField size="small" type="number" label="פורט HTTPS חיצוני" value={form.https_port} sx={{ mt: 1, width: 200 }}
                                onChange={e => setForm({ ...form, https_port: Number(e.target.value) || 443 })} inputProps={{ min: 1, max: 65535 }}
                                helperText={form.https_port !== 443
                                    ? `nginx יאזין ב-443 וב-${form.https_port}; ההפניה תהיה ל-${httpsBase(form.server_names[0] || 'host', form.https_port)}`
                                    : 'אם פורט 443 של ה-IP החיצוני תפוס — פורט אחר שחומת האש מעבירה לשרת (למשל 11443)'} />
                            <br />
                            <FormControlLabel label="הפניית HTTP ל-HTTPS" control={<Checkbox checked={form.redirect} onChange={e => setForm({ ...form, redirect: e.target.checked })} />} />
                            <FormControlLabel label="HSTS (לשנה — רק כשהתעודה אמינה ומתחדשת)" control={<Checkbox checked={form.hsts} onChange={e => setForm({ ...form, hsts: e.target.checked })} />} />
                        </>
                    )}
                    <Box sx={{ mt: 1 }}>
                        <Button variant="contained" onClick={apply} disabled={applying || !helper.ok || !form.server_names.length || (form.https && !form.active_cert_id)}
                            startIcon={applying ? <CircularProgress size={16} color="inherit" /> : undefined}>החל על האתר</Button>
                    </Box>
                    <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
                        ההחלה בודקת את התצורה (nginx -t) ומחזירה את הקודמת אם משהו נכשל.
                    </Typography>
                </Paper>
            </Box>

            <Paper variant="outlined" sx={{ mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, p: 2, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flexGrow: 1 }}>תעודות</Typography>
                    <Button variant="contained" startIcon={<LeIcon />} onClick={() => setDialog('le')}>תעודה חינמית מ-Let's Encrypt</Button>
                    <Button variant="outlined" startIcon={<UploadIcon />} onClick={() => setDialog('upload')}>העלאת תעודה</Button>
                    <Button variant="outlined" startIcon={<SelfIcon />} onClick={() => setDialog('self')}>חתימה עצמית</Button>
                </Box>
                {certs.length === 0 ? <Typography sx={{ px: 2, pb: 2 }} color="text.secondary">אין תעודות עדיין.</Typography> : (
                    <TableContainer>
                        <Table size="small">
                            <TableHead><TableRow><TableCell>שם</TableCell><TableCell>שמות בתעודה</TableCell><TableCell>מקור</TableCell><TableCell>בתוקף עד</TableCell><TableCell>חידוש אוטומטי</TableCell><TableCell>סטטוס</TableCell><TableCell /></TableRow></TableHead>
                            <TableBody>
                                {certs.map(c => (
                                    <TableRow key={c.id} selected={c.is_active && status.settings.https}>
                                        <TableCell>
                                            <Typography variant="body2" fontWeight={600}>{c.name}</Typography>
                                            {c.is_active && status.settings.https && <Chip size="small" color="success" label="פעילה באתר" sx={{ height: 20 }} />}
                                        </TableCell>
                                        <TableCell sx={{ maxWidth: 260 }}><Typography variant="body2" dir="ltr" sx={{ textAlign: 'right', wordBreak: 'break-all' }}>{c.domains.join(', ')}</Typography></TableCell>
                                        <TableCell>
                                            {SOURCE[c.source]}{c.acme_staging && <Chip size="small" label="staging" sx={{ mr: 0.5, height: 20 }} />}
                                            <Typography variant="caption" component="div" color="text.secondary">{c.issuer} {c.key_type ? `· ${c.key_type}` : ''}</Typography>
                                        </TableCell>
                                        <TableCell><Expiry date={c.not_after} /></TableCell>
                                        <TableCell>
                                            {c.source === 'letsencrypt' ? (
                                                <Switch size="small" checked={c.auto_renew} onChange={e => act(() => api.setTlsAutoRenew(c.id, e.target.checked), 'עודכן', 'שגיאה')} />
                                            ) : <Typography variant="caption" color="text.secondary">ידני</Typography>}
                                            {c.last_renew_at && <Typography variant="caption" component="div" color="text.secondary">חודש {fmt(c.last_renew_at)}</Typography>}
                                        </TableCell>
                                        <TableCell>
                                            {c.status === 'pending' ? <Chip size="small" color="info" icon={<CircularProgress size={12} />} label="מנפיק..." />
                                                : c.status === 'error' ? <Chip size="small" color="error" label="שגיאה" onClick={() => setLogCert(c)} />
                                                    : <Chip size="small" color="success" variant="outlined" label="תקינה" />}
                                            {c.last_error && c.status !== 'error' && (
                                                <Tooltip title={c.last_error}><Chip size="small" color="warning" label="החידוש האחרון נכשל" onClick={() => setLogCert(c)} sx={{ mr: 0.5 }} /></Tooltip>
                                            )}
                                        </TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                            {c.source === 'letsencrypt' && (
                                                <Tooltip title="חדש עכשיו"><span><IconButton size="small" disabled={c.status === 'pending'} onClick={() => act(() => api.renewTlsCertificate(c.id), 'החידוש התחיל', 'שגיאה')}><RenewIcon fontSize="small" /></IconButton></span></Tooltip>
                                            )}
                                            {c.last_log && <Button size="small" onClick={() => setLogCert(c)}>יומן</Button>}
                                            {c.status === 'valid' && (
                                                <Tooltip title="הורד את התעודה (ללא המפתח הפרטי)"><IconButton size="small" onClick={() => api.downloadTlsCertificate(c.id, c.domains[0] || 'certificate')}><DownloadIcon fontSize="small" /></IconButton></Tooltip>
                                            )}
                                            <Tooltip title="מחק"><span><IconButton size="small" color="error" disabled={c.is_active && status.settings.https}
                                                onClick={() => window.confirm(`למחוק את "${c.name}"? גם המפתח הפרטי יימחק.`) && act(() => api.deleteTlsCertificate(c.id), 'נמחקה', 'שגיאה במחיקה')}>
                                                <DeleteIcon fontSize="small" /></IconButton></span></Tooltip>
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </TableContainer>
                )}
            </Paper>

            <Accordion variant="outlined">
                <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography fontWeight={700}>היסטוריה ({events.length})</Typography></AccordionSummary>
                <AccordionDetails>
                    {events.map(e => (
                        <Box key={e.id} sx={{ display: 'flex', gap: 1, py: 0.5, borderTop: 1, borderColor: 'divider', alignItems: 'baseline' }}>
                            <Typography variant="caption" sx={{ minWidth: 115 }} color="text.secondary">{fmtTime(e.created_at)}</Typography>
                            <Chip size="small" color={e.ok ? 'default' : 'error'} label={ACTION[e.action] || e.action} />
                            <Typography variant="body2" sx={{ flexGrow: 1, whiteSpace: 'pre-wrap' }} dir="auto">{e.message}</Typography>
                            <Typography variant="caption" color="text.secondary">{e.user_name}</Typography>
                        </Box>
                    ))}
                </AccordionDetails>
            </Accordion>

            {/* mounted only while open, so each opening starts from fresh state */}
            {dialog === 'le' && <LetsEncryptDialog open onClose={() => setDialog(null)} defaults={form.server_names} onDone={load} />}
            {dialog === 'upload' && <UploadDialog open onClose={() => setDialog(null)} onDone={load} />}
            {dialog === 'self' && <SelfSignedDialog open onClose={() => setDialog(null)} defaults={form.server_names} onDone={load} />}
            <Dialog open={!!logCert} onClose={() => setLogCert(null)} maxWidth="md" fullWidth>
                <DialogTitle>יומן certbot — {logCert?.name}</DialogTitle>
                <DialogContent>
                    {logCert?.last_error && <Alert severity="error" sx={{ mb: 1 }} dir="auto">{logCert.last_error}</Alert>}
                    <Box component="pre" dir="ltr" sx={{ fontSize: 12, whiteSpace: 'pre-wrap', maxHeight: 460, overflow: 'auto', bgcolor: 'action.hover', p: 1, borderRadius: 1 }}>{logCert?.last_log || '—'}</Box>
                </DialogContent>
                <DialogActions><Button onClick={() => setLogCert(null)}>סגור</Button></DialogActions>
            </Dialog>
        </Box>
    );
}

function LetsEncryptDialog({ open, onClose, defaults, onDone }: { open: boolean; onClose: () => void; defaults: string[]; onDone: () => void }) {
    const { enqueueSnackbar } = useSnackbar();
    const [domains, setDomains] = useState<string[]>(() => defaults.filter(d => d !== 'localhost' && !/^\d+\.\d+\.\d+\.\d+$/.test(d)));
    const [email, setEmail] = useState('');
    const [challenge, setChallenge] = useState<'http-01' | 'dns-cloudflare'>('http-01');
    const [integrationId, setIntegrationId] = useState('');
    const [accounts, setAccounts] = useState<DomainIntegration[]>([]);
    const [staging, setStaging] = useState(false);
    const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        api.getDomainIntegrations().then(r => setAccounts(r.items.filter(i => i.provider === 'cloudflare' && i.enabled))).catch(() => setAccounts([]));
    }, []);

    const runTest = async () => {
        if (!domains[0]) return;
        setTest(await api.testHttp01(domains[0]).catch(e => ({ ok: false, message: apiErrorText(e, 'הבדיקה נכשלה') })));
    };

    const submit = async () => {
        setBusy(true);
        try {
            await api.requestLetsEncrypt({ domains, email, challenge, integration_id: challenge === 'dns-cloudflare' ? integrationId : null, staging, auto_renew: true });
            enqueueSnackbar('הבקשה נשלחה ל-Let\'s Encrypt (בדרך כלל פחות מדקה)', { variant: 'info' });
            onClose();
            onDone();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'הבקשה נכשלה'), { variant: 'error' });
        } finally {
            setBusy(false);
        }
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>תעודה חינמית מ-Let's Encrypt</DialogTitle>
            <DialogContent>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                    <NamesInput label="שמות (דומיינים)" value={domains} onChange={setDomains} helper="שמות ציבוריים בלבד; Wildcard (*.example.com) רק באימות DNS" />
                    <TextField label="מייל להתראות מ-Let's Encrypt" value={email} onChange={e => setEmail(e.target.value)} inputProps={{ dir: 'ltr' }} />
                    <RadioGroup value={challenge} onChange={e => setChallenge(e.target.value as 'http-01' | 'dns-cloudflare')}>
                        <FormControlLabel value="http-01" control={<Radio />} label="אימות HTTP — השרת חייב להיות נגיש מהאינטרנט בפורט 80 בשם הזה" />
                        <FormControlLabel value="dns-cloudflare" control={<Radio />} disabled={!accounts.length}
                            label={`אימות DNS דרך Cloudflare — מתאים גם לשרת פנימי ול-Wildcard${accounts.length ? '' : ' (אין חשבון Cloudflare באינטגרציות)'}`} />
                    </RadioGroup>
                    {challenge === 'http-01' ? (
                        <Box>
                            <Button size="small" onClick={runTest} disabled={!domains.length}>בדוק נגישות HTTP</Button>
                            {test && <Alert severity={test.ok ? 'success' : 'warning'} sx={{ mt: 1 }}>{test.message}{!test.ok && ' — הבדיקה מהשרת עצמו; ייתכן שמבחוץ זה כן נגיש.'}</Alert>}
                        </Box>
                    ) : (
                        <TextField select label="חשבון Cloudflare" value={integrationId} onChange={e => setIntegrationId(e.target.value)}
                            helperText="הטוקן צריך הרשאת Zone:DNS:Edit לאזור של הדומיין">
                            {accounts.map(a => <MenuItem key={a.id} value={a.id}>{a.name}</MenuItem>)}
                        </TextField>
                    )}
                    <FormControlLabel label="בדיקה בלבד (staging — תעודה לא אמינה, בלי מגבלות קצב)" control={<Checkbox checked={staging} onChange={e => setStaging(e.target.checked)} />} />
                    <Alert severity="info" icon={false}>התעודה תקפה 90 יום ותתחדש אוטומטית כ-30 יום לפני הפקיעה; אם היא פעילה באתר — היא תוחל מחדש אוטומטית.</Alert>
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={submit} disabled={busy || !domains.length || !email || (challenge === 'dns-cloudflare' && !integrationId)}>הנפק</Button>
            </DialogActions>
        </Dialog>
    );
}

function UploadDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
    const { enqueueSnackbar } = useSnackbar();
    const [mode, setMode] = useState(0);
    const [files, setFiles] = useState<Record<string, File | null>>({});
    const [texts, setTexts] = useState({ certificate_text: '', private_key_text: '', chain_text: '' });
    const [password, setPassword] = useState('');
    const [name, setName] = useState('');
    const [busy, setBusy] = useState(false);


    const fileField = (key: string, label: string, accept: string) => (
        <Button variant="outlined" component="label" sx={{ justifyContent: 'flex-start' }}>
            {label}: {files[key]?.name || 'לא נבחר'}
            <input hidden type="file" accept={accept} onChange={e => setFiles({ ...files, [key]: e.target.files?.[0] || null })} />
        </Button>
    );

    const submit = async () => {
        const form = new FormData();
        form.append('name', name);
        form.append('password', password);
        if (mode === 0) {
            for (const k of ['certificate', 'private_key', 'chain']) if (files[k]) form.append(k, files[k] as File);
        } else if (mode === 1) {
            if (files.pfx) form.append('pfx', files.pfx);
        } else {
            Object.entries(texts).forEach(([k, v]) => form.append(k, v));
        }
        setBusy(true);
        try {
            const c = await api.uploadTlsCertificate(form);
            enqueueSnackbar(`התעודה נקלטה: ${c.domains.join(', ')}`, { variant: 'success' });
            onClose();
            onDone();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'העלאה נכשלה'), { variant: 'error' });
        } finally {
            setBusy(false);
        }
    };

    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>העלאת תעודה</DialogTitle>
            <Tabs value={mode} onChange={(_, v) => setMode(v)} sx={{ px: 3 }}>
                <Tab label="קבצי PEM / CRT" /><Tab label="PFX / P12" /><Tab label="הדבקת טקסט" />
            </Tabs>
            <DialogContent>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, mt: 1 }}>
                    <TextField size="small" label="שם (לא חובה)" value={name} onChange={e => setName(e.target.value)} />
                    {mode === 0 && (<>
                        {fileField('certificate', 'תעודה', '.pem,.crt,.cer,.der')}
                        {fileField('private_key', 'מפתח פרטי', '.pem,.key,.der')}
                        {fileField('chain', 'שרשרת ביניים (לא חובה)', '.pem,.crt,.cer,.ca-bundle')}
                    </>)}
                    {mode === 1 && fileField('pfx', 'קובץ PFX', '.pfx,.p12')}
                    {mode === 2 && (<>
                        <TextField multiline minRows={3} label="תעודה (BEGIN CERTIFICATE)" value={texts.certificate_text} onChange={e => setTexts({ ...texts, certificate_text: e.target.value })} inputProps={{ dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 11 } }} />
                        <TextField multiline minRows={3} label="מפתח פרטי (BEGIN PRIVATE KEY)" value={texts.private_key_text} onChange={e => setTexts({ ...texts, private_key_text: e.target.value })} inputProps={{ dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 11 } }} />
                        <TextField multiline minRows={2} label="שרשרת ביניים (לא חובה)" value={texts.chain_text} onChange={e => setTexts({ ...texts, chain_text: e.target.value })} inputProps={{ dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 11 } }} />
                    </>)}
                    <TextField size="small" type="password" label={mode === 1 ? 'סיסמת ה-PFX' : 'סיסמת המפתח (אם מוצפן)'} value={password} onChange={e => setPassword(e.target.value)} inputProps={{ dir: 'ltr' }} />
                    <Alert severity="info" icon={false}>התעודה נבדקת: המפתח תואם, השרשרת מסודרת, התוקף. המפתח הפרטי נשמר בשרת בלבד ואינו ניתן להורדה.</Alert>
                </Box>
            </DialogContent>
            <DialogActions><Button onClick={onClose}>ביטול</Button><Button variant="contained" onClick={submit} disabled={busy}>העלה</Button></DialogActions>
        </Dialog>
    );
}

function SelfSignedDialog({ open, onClose, defaults, onDone }: { open: boolean; onClose: () => void; defaults: string[]; onDone: () => void }) {
    const { enqueueSnackbar } = useSnackbar();
    const [domains, setDomains] = useState<string[]>(defaults);
    const [daysValid, setDaysValid] = useState(825);
    const submit = async () => {
        try {
            await api.createSelfSignedTls({ domains, days: daysValid });
            enqueueSnackbar('נוצרה תעודה חתומה עצמית', { variant: 'success' });
            onClose();
            onDone();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' });
        }
    };
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>תעודה בחתימה עצמית</DialogTitle>
            <DialogContent>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                    <Alert severity="warning">מתאים לשרת פנימי או לבדיקה: הדפדפן יציג אזהרה עד שתתקבל התעודה ידנית במחשבים.</Alert>
                    <NamesInput label="שמות וכתובות IP" value={domains} onChange={setDomains} />
                    <TextField type="number" label="תוקף בימים" value={daysValid} onChange={e => setDaysValid(Number(e.target.value))} inputProps={{ min: 1, max: 3650 }} />
                </Box>
            </DialogContent>
            <DialogActions><Button onClick={onClose}>ביטול</Button><Button variant="contained" onClick={submit} disabled={!domains.length}>צור</Button></DialogActions>
        </Dialog>
    );
}
