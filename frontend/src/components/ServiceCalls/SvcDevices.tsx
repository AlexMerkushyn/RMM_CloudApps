/**
 * «ציוד» in the ticket card (CONCEPT.md Т09 / Т40, stage 4b): the devices tied to the ticket, a suggestion by the ticket's serial
 * (SERNUM), «הוספת מכשיר» — a search over the company's devices from the portal's local copies (each source only with its own
 * permission), the device's other tickets and «חוזרת» (another ticket on it within 30 days). Owner 2026-11-28: the contact's own
 * ScreenConnect computers («עובדים» → «מחשבים») are listed at once, and their icons stand next to the phone (`ContactMachines`) —
 * one click → «התחברות» / «פתיחה בדף «מחשבים»». Backend: services/service_calls/assets.py.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcDevice, SvcScComputer, SvcTicketCard } from '../../types/serviceCalls';
import { DesktopWindows as ScIcon } from '@mui/icons-material';
import { ScMachineActions, type ScMachineRef } from '../ScreenConnect/ScMachineActions';
import { SC_COLOR } from '../ScreenConnect/scUtil';

const scRef = (d: SvcDevice & { removed?: boolean }): ScMachineRef => ({ session_id: d.key, name: d.name, status: d.status, removed: d.removed });
const scTip = (d: SvcDevice & { removed?: boolean }) => `${d.name}${d.removed ? ' (הוסר מ-ScreenConnect)' : ''} — התחברות או פתיחה בדף «מחשבים»`;

/** The contact's ScreenConnect computers next to the phone (owner 2026-11-28): the icon of the employees table, green when
 *  connected; one click → «התחברות» / «פתיחה בדף «מחשבים»». */
export const ContactMachines: React.FC<{ t: SvcTicketCard }> = ({ t }) => {
    const [open, setOpen] = useState<ScMachineRef | null>(null);
    const list = t.devices?.employee || [];
    if (!list.length) return null;
    return (
        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25 }} data-testid="svc-contact-machines">
            {list.slice(0, 3).map(d => (
                <Tooltip key={d.key} describeChild title={scTip(d)}>
                    <IconButton size="small" sx={{ p: 0.25 }} onClick={() => setOpen(scRef(d))} data-testid="svc-contact-machine">
                        <ScIcon fontSize="small" sx={{ color: d.removed ? '#cbd5e1' : SC_COLOR[d.status || ''] || '#94a3b8' }} />
                    </IconButton>
                </Tooltip>
            ))}
            {list.length > 3 && <Typography variant="caption">+{list.length - 3}</Typography>}
            <ScMachineActions machine={open} companyId={t.company_id} onClose={() => setOpen(null)} />
        </Box>
    );
};

/** the details the ticket page shows of a contact's computer (owner 2026-11-28; backend assets.sc_details — our copy only) */
const SC_DETAILS: [string, string, 'ltr' | 'date' | ''][] = [
    ['machine_name', 'שם המחשב', 'ltr'], ['session_name', 'שם ב-ScreenConnect', ''], ['user', 'משתמש מחובר', 'ltr'], ['domain', 'דומיין', 'ltr'],
    ['os', 'מערכת הפעלה', 'ltr'], ['server', 'שרת', ''], ['maker', 'יצרן ודגם', 'ltr'], ['serial', 'מספר סידורי', 'ltr'], ['cpu', 'מעבד', 'ltr'],
    ['ram', 'זיכרון', 'ltr'], ['private_ip', 'כתובת IP פנימית', 'ltr'], ['public_ip', 'כתובת IP חיצונית', 'ltr'], ['mac', 'כתובת MAC', 'ltr'],
    ['online_since', 'מחובר מאז', 'date'], ['last_connected', 'התחבר לאחרונה', 'date'], ['last_disconnected', 'התנתק לאחרונה', 'date'],
    ['last_boot', 'הפעלה אחרונה', 'date'], ['last_activity', 'פעילות אחרונה', 'date'], ['client_version', 'גרסת הסוכן', 'ltr'], ['group', 'קבוצה', ''],
];
const STATUS_HE: Record<string, string> = { online: 'מחובר', offline: 'לא מחובר', never: 'לא התחבר מעולם' };

/** why the block has no computer of the contact (backend assets.computers_state) */
const WHY: Record<string, string> = {
    no_right: 'אין לך הרשאה לצפות במחשבי ScreenConnect («מחשבים» בתיק לקוח או «ScreenConnect»).',
    not_synced: 'ScreenConnect עוד לא מסונכרן בפורטל — אין מחשבים בעותק של הפורטל (ניהול → מודולים ואינטגרציות → ScreenConnect).',
    no_company: 'הקריאה לא מקושרת לחברה בפורטל, ולכן אין מחשבים להציג.',
    no_group: 'לחברה של הקריאה לא מקושרת קבוצה של ScreenConnect (דף המודול ScreenConnect → קישור קבוצות).',
    no_employee: 'איש הקשר של הקריאה לא מקושר לעובד ב«עובדים», ולכן לא ידוע איזה מחשב שלו.',
    no_link: 'לעובד עדיין לא מקושר מחשב («עובדים» → «מחשבים»).',
};

const ComputerDetails: React.FC<{ d: SvcScComputer; onOpen: () => void; extra?: React.ReactNode; first: boolean }> = ({ d, onOpen, extra, first }) => {
    const dt = (v: string) => new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' });
    return (
        <Box sx={{ pt: first ? 0 : 1.5, mt: first ? 0 : 1.5, borderTop: first ? 0 : 1, borderColor: 'divider' }} data-testid="svc-contact-computer">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                <ScIcon sx={{ color: d.removed ? '#cbd5e1' : SC_COLOR[d.status || ''] || '#94a3b8' }} />
                <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography sx={{ fontWeight: 600 }} noWrap><bdi>{d.name}</bdi></Typography>
                    <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{d.removed ? 'הוסר מ-ScreenConnect' : STATUS_HE[d.status || ''] || ''} · ScreenConnect</Typography>
                </Box>
                {extra}
                <Button size="small" variant="outlined" startIcon={<ScIcon />} onClick={onOpen} data-testid="svc-contact-computer-actions">התחברות…</Button>
            </Box>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'minmax(110px, auto) 1fr', columnGap: 1.5, rowGap: 0.5, fontSize: 13 }}>
                {SC_DETAILS.filter(([k]) => d.details?.[k]).map(([k, label, kind]) => (
                    <React.Fragment key={k}>
                        <Box sx={{ color: 'text.secondary' }}>{label}</Box>
                        <Box sx={{ wordBreak: 'break-word', minWidth: 0 }}>{kind === 'date' ? dt(d.details![k]) : kind === 'ltr' ? <bdi dir="ltr">{d.details![k]}</bdi> : d.details![k]}</Box>
                    </React.Fragment>
                ))}
            </Box>
        </Box>
    );
};

/** The ticket page's block «המחשב של …» (owner 2026-11-28; 2nd round — always on the page): the contact's ScreenConnect computers
 *  with what our copy knows of them (system, user, IPs, hardware, times); the name opens «התחברות» / «פתיחה בדף «מחשבים»». Without a
 *  linked computer it says why, and offers the company's computers whose logged-in user is the contact («לקשר לעובד» — the
 *  portal's own link, never ScreenConnect). The ScreenConnect computers tied to the ticket are shown too. */
export const ContactComputers: React.FC<{ t: SvcTicketCard; sx?: object; onReload?: () => void }> = ({ t, sx, onReload }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState<ScMachineRef | null>(null);
    const [busy, setBusy] = useState('');
    const list = t.devices?.employee || [];
    const st = t.devices?.computers;
    const guesses = st?.guesses || [];
    const ticketPcs = st?.ticket || [];
    const who = t.employee?.name || t.contact_name || 'איש הקשר';
    const link = async (d: SvcScComputer) => {
        if (!t.company_id || !t.employee) return;
        setBusy(d.key);
        try {
            await api.linkEmployeeDevice(t.company_id, t.employee.id, d.key, 'share');
            enqueueSnackbar('המחשב קושר לעובד', { variant: 'success' });
            onReload?.();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הקישור נכשל'), { variant: 'error' }); } finally { setBusy(''); }
    };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 1.5, md: 2 }, mb: 2, ...sx }} data-testid="svc-contact-computers">
            <Typography sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>{list.length > 1 ? 'המחשבים' : 'המחשב'} של {who}</Typography>
            {list.map((d, i) => <ComputerDetails key={d.key} d={d} first={i === 0} onOpen={() => setOpen(scRef(d))} />)}
            {!list.length && <Typography variant="body2" color="text.secondary" data-testid="svc-contact-computers-why">{WHY[st?.why || 'no_link'] || WHY.no_link}</Typography>}
            {!list.length && guesses.length > 0 && <Box sx={{ mt: 1.5 }} data-testid="svc-contact-computers-guesses">
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 1 }}>אולי זה המחשב — המשתמש המחובר בו הוא {who}:</Typography>
                {guesses.map((d, i) => <ComputerDetails key={d.key} d={d} first={i === 0} onOpen={() => setOpen(scRef(d))}
                    extra={st?.can_link ? <Button size="small" disabled={busy === d.key} onClick={() => link(d)} data-testid="svc-contact-computer-link">לקשר לעובד</Button> : undefined} />)}
            </Box>}
            {ticketPcs.length > 0 && <Box sx={{ mt: 1.5, pt: 1.5, borderTop: 1, borderColor: 'divider' }} data-testid="svc-ticket-computers">
                <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 1 }}>מחשבים שמקושרים לקריאה</Typography>
                {ticketPcs.map((d, i) => <ComputerDetails key={d.key} d={d} first={i === 0} onOpen={() => setOpen(scRef(d))} />)}
            </Box>}
            <ScMachineActions machine={open} companyId={t.company_id} onClose={() => setOpen(null)} />
        </Paper>
    );
};

const when = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '');
const sub = (d: { model?: string | null; serial?: string | null; user?: string | null; os?: string | null }) =>
    [d.model, d.serial && `S/N ${d.serial}`, d.user, d.os].filter(Boolean).join(' · ');

const SearchDialog: React.FC<{ t: SvcTicketCard; open: boolean; onClose: () => void; onCard: (c: SvcTicketCard) => void }> = ({ t, open, onClose, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [q, setQ] = useState('');
    const [query, setQuery] = useState('');
    const [rows, setRows] = useState<SvcDevice[] | null>(null);
    const [noCompany, setNoCompany] = useState(false);
    useEffect(() => { const h = setTimeout(() => setQuery(q.trim()), 350); return () => clearTimeout(h); }, [q]);
    useEffect(() => {
        if (!open) return undefined;
        let alive = true;
        api.svcDeviceSearch(t.docno, query).then(r => { if (alive) { setRows(r.devices); setNoCompany(r.no_company); } })
            .catch(e => enqueueSnackbar(apiErrorText(e, 'החיפוש נכשל'), { variant: 'error' }));
        return () => { alive = false; };
    }, [open, query, t.docno, enqueueSnackbar]);
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>הוספת מכשיר — {t.company || t.cust_des}</DialogTitle>
            <DialogContent data-testid="svc-device-search">
                <TextField autoFocus fullWidth size="small" placeholder="שם מחשב, מספר סידורי, משתמש" value={q} onChange={e => setQ(e.target.value)} sx={{ mb: 1, mt: 0.5 }} />
                {noCompany ? <Typography color="text.secondary">הקריאה לא מקושרת לחברה בפורטל — אין ממה לבחור.</Typography>
                    : !rows ? <Box textAlign="center" py={3}><CircularProgress /></Box>
                        : rows.length === 0 ? <Typography color="text.secondary">לא נמצאו מכשירים.</Typography>
                            : rows.map(d => (
                                <Box key={`${d.source}:${d.key}`} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                                    <Tooltip describeChild title="מאיזה מקור בפורטל המכשיר"><Chip size="small" variant="outlined" label={d.source_label} /></Tooltip>
                                    <Box sx={{ flex: 1, minWidth: 0 }}>
                                        <Typography variant="body2" fontWeight={600}>{d.name}</Typography>
                                        <Typography variant="caption" color="text.secondary">{sub(d)}{d.last_seen ? ` · ${when(d.last_seen)}` : ''}</Typography>
                                    </Box>
                                    {d.linked ? <Tooltip describeChild title="המכשיר כבר מקושר לקריאה"><Chip size="small" color="success" label="מקושר" /></Tooltip> : <Tooltip describeChild title="קישור המכשיר לקריאה"><Button size="small" onClick={async () => {
                                        try { onCard(await api.svcDeviceLink(t.docno, d.source, d.key)); onClose(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הקישור נכשל'), { variant: 'error' }); }
                                    }}>קישור</Button></Tooltip>}
                                </Box>
                            ))}
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>מהעותקים של הפורטל: ציוד לקוח{t.devices.sources.includes('sc') ? ', ScreenConnect' : ''}{t.devices.sources.includes('acronis') ? ', Acronis' : ''}{t.devices.sources.includes('fortigate') ? ', FortiGate' : ''}{t.devices.sources.includes('m365') ? ', Microsoft 365' : ''}.</Typography>
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};

export const DevicesBlock: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [search, setSearch] = useState(false);
    const [hist, setHist] = useState<{ name: string; rows: { docno: string; details: string | null; state_label: string; started_at: string | null; current: boolean }[] } | null>(null);
    const [machine, setMachine] = useState<ScMachineRef | null>(null);
    const dv = t.devices;
    const mine = dv?.employee || [];
    if (!dv || (!t.can_work && dv.linked.length === 0 && mine.length === 0)) return null;
    const act = async (fn: () => Promise<SvcTicketCard>) => { try { onCard(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    return (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: 2 }} data-testid="svc-devices">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Typography variant="subtitle2" fontWeight={700} sx={{ flex: 1 }} title="המכשירים שקושרו לקריאה">ציוד</Typography>
                {t.can_work && t.company_id && <Tooltip describeChild title="הוספת מכשיר — חיפוש בין המכשירים של החברה מהעותקים של הפורטל (ציוד לקוח, ScreenConnect, Acronis, FortiGate, Microsoft 365)"><Button size="small" onClick={() => setSearch(true)} data-testid="svc-device-add">הוספת מכשיר</Button></Tooltip>}
            </Box>
            {dv.linked.length === 0 && dv.suggested.length === 0 && !mine.length && <Typography variant="body2" color="text.secondary">לא קושר מכשיר.</Typography>}
            {mine.length > 0 && <Box sx={{ mb: 0.5 }} data-testid="svc-employee-machines">
                <Typography variant="caption" color="text.secondary">המחשבים של {t.employee?.name || 'איש הקשר'} (ScreenConnect, מ«עובדים»)</Typography>
                {mine.map(d => (
                    <Box key={d.key} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.25, flexWrap: 'wrap' }} data-testid="svc-employee-machine">
                        <Tooltip describeChild title={scTip(d)}>
                            <IconButton size="small" onClick={() => setMachine(scRef(d))} data-testid="svc-employee-machine-sc">
                                <ScIcon fontSize="small" sx={{ color: d.removed ? '#cbd5e1' : SC_COLOR[d.status || ''] || '#94a3b8' }} />
                            </IconButton>
                        </Tooltip>
                        <Box sx={{ flex: 1, minWidth: 140 }}>
                            <Typography variant="body2" fontWeight={600}>{d.name}{d.removed && <Typography component="span" variant="caption" color="error"> · הוסר מ-ScreenConnect</Typography>}</Typography>
                            <Typography variant="caption" color="text.secondary">{sub(d)}</Typography>
                        </Box>
                        {d.linked ? <Chip size="small" color="success" label="מקושר לקריאה" />
                            : t.can_work && !d.removed && <Tooltip describeChild title="קישור המחשב לקריאה — כך הוא ייספר בהיסטוריה של המכשיר"><Button size="small" onClick={() => act(() => api.svcDeviceLink(t.docno, 'sc', d.key))} data-testid="svc-employee-machine-link">קישור לקריאה</Button></Tooltip>}
                    </Box>
                ))}
            </Box>}
            {dv.linked.map(d => (
                <Box key={d.id} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, flexWrap: 'wrap' }}>
                    <Tooltip describeChild title="מאיזה מקור בפורטל המכשיר"><Chip size="small" variant="outlined" label={d.source_label} /></Tooltip>
                    <Box sx={{ flex: 1, minWidth: 140 }}>
                        <Typography variant="body2" fontWeight={600}>{d.name || '—'}</Typography>
                        <Typography variant="caption" color="text.secondary">{sub(d)}</Typography>
                    </Box>
                    {d.repeat && <Tooltip describeChild title={`חוזרת — הייתה עוד קריאה על המכשיר ב-${dv.repeat_days} הימים האחרונים`}><Chip size="small" color="warning" label={`חוזרת · ${d.history.recent} ב-${dv.repeat_days} יום`} data-testid="svc-device-repeat" /></Tooltip>}
                    {d.history.total > 0 && <Tooltip describeChild title="קריאות קודמות — הקריאות האחרות של המכשיר (לפי המכשיר או לפי המספר הסידורי)"><Button size="small" onClick={async () => {
                        try { setHist({ name: d.name || '', rows: await api.svcDeviceHistory(t.docno, d.id) }); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }); }
                    }}>קריאות קודמות ({d.history.total})</Button></Tooltip>}
                    {t.can_work && <Tooltip describeChild title="הסרה — מבטל את הקישור של המכשיר לקריאה (המכשיר עצמו לא נמחק)"><Button size="small" color="inherit" onClick={() => act(() => api.svcDeviceUnlink(t.docno, d.id))}>הסרה</Button></Tooltip>}
                </Box>
            ))}
            {t.can_work && dv.suggested.map(d => (
                <Box key={`${d.source}:${d.key}`} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5 }}>
                    <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>לפי המספר הסידורי: {d.name} ({d.source_label}) — לקשר?</Typography>
                    <Tooltip describeChild title="קישור — למכשיר יש אותו מספר סידורי כמו בקריאה ב-Priority"><Button size="small" onClick={() => act(() => api.svcDeviceLink(t.docno, d.source, d.key))} data-testid="svc-device-suggest">קישור</Button></Tooltip>
                </Box>
            ))}
            <SearchDialog t={t} open={search} onClose={() => setSearch(false)} onCard={onCard} />
            <ScMachineActions machine={machine} companyId={t.company_id} onClose={() => setMachine(null)} />
            <Dialog open={!!hist} onClose={() => setHist(null)} maxWidth="sm" fullWidth>
                <DialogTitle>קריאות של {hist?.name}</DialogTitle>
                <DialogContent>
                    {hist?.rows.map(r => (
                        <Box key={r.docno} sx={{ display: 'flex', gap: 1, py: 0.5, alignItems: 'center' }}>
                            {r.current ? <bdi dir="ltr">{r.docno}</bdi> : <RouterLink to={`/service-calls?t=${r.docno}`} onClick={() => setHist(null)}><bdi dir="ltr">{r.docno}</bdi></RouterLink>}
                            <Typography variant="body2" sx={{ flex: 1 }}>{r.details || '—'}</Typography>
                            <Typography variant="caption">{when(r.started_at)}</Typography>
                            <Chip size="small" variant="outlined" label={r.current ? 'הקריאה הזאת' : r.state_label} />
                        </Box>
                    ))}
                </DialogContent>
                <DialogActions><Button onClick={() => setHist(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Paper>
    );
};
