/**
 * One computer from ScreenConnect: everything ScreenConnect knows about it (never the screenshot, notes, WOL token or the
 * agent key — the backend does not keep them), «התחברות» / «פתיחה ב-ScreenConnect» (the technician signs in to
 * ScreenConnect with his own account) and «רענון» (one read of this computer now).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, Divider, Drawer, IconButton, Table, TableBody, TableCell, TableRow, Typography,
} from '@mui/material';
import { Close as CloseIcon, ExpandLess, ExpandMore, Launch as OpenIcon, Refresh as RefreshIcon, ScreenShare as JoinIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { ScMachineFull } from '../../types/screenconnect';
import { apiErrorText } from '../../utils/passwords';
import { GUEST_LABELS, PROP_LABELS, SESSION_LABELS, STATUS, ago, dt, fieldValue, lastSeen, ram } from './scUtil';

const Row: React.FC<{ label: string; value?: React.ReactNode; ltr?: boolean }> = ({ label, value, ltr }) => (
    <TableRow>
        <TableCell sx={{ width: 190, color: 'text.secondary', py: 0.5, border: 0 }}>{label}</TableCell>
        <TableCell sx={{ py: 0.5, border: 0, wordBreak: 'break-word' }}>{value === null || value === undefined || value === '' ? '—' : ltr ? <bdi dir="ltr">{value}</bdi> : value}</TableCell>
    </TableRow>
);

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
    <Box sx={{ mb: 2 }}>
        <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 0.5 }}>{title}</Typography>
        <Table size="small"><TableBody>{children}</TableBody></Table>
    </Box>
);

export const ScMachineDrawer: React.FC<{ id: string | null; onClose: () => void; onChanged?: () => void }> = ({ id, onClose, onChanged }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [m, setM] = useState<ScMachineFull | null>(null);
    const [err, setErr] = useState('');
    const [busy, setBusy] = useState(false);
    const [all, setAll] = useState(false);
    const fetchData = useCallback(async (sid: string) => {
        try { setM(await api.scMachine(sid)); setErr(''); } catch (e) { setErr(apiErrorText(e, 'לא ניתן לטעון את המחשב')); }
    }, []);
    useEffect(() => {
        if (id) fetchData(id);
    }, [id, fetchData]);
    const close = () => { setM(null); setErr(''); setAll(false); onClose(); };
    const refresh = async () => {
        if (!m) return;
        setBusy(true);
        try { setM(await api.scRefreshMachine(m.session_id)); enqueueSnackbar('עודכן מ-ScreenConnect', { variant: 'success' }); onChanged?.(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הקריאה מ-ScreenConnect נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const g = (m?.data?.guest || {}) as Record<string, unknown>;
    const s = (m?.data?.session || {}) as Record<string, unknown>;
    const props = (m?.props || []).map((v, i) => ({ i: i + 1, v })).filter(p => p.v);
    return (
        <Drawer anchor="left" open={!!id} onClose={close} PaperProps={{ sx: { width: { xs: '100%', md: 640 } } }}>
            <Box sx={{ p: 2 }} data-testid="sc-drawer">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                    <Typography variant="h6" fontWeight={700} dir="ltr" sx={{ flex: 1, textAlign: 'start' }}>{m?.machine_name || m?.name || '…'}</Typography>
                    {m && <Chip size="small" label={STATUS[m.status].label} color={STATUS[m.status].color} />}
                    <IconButton onClick={close} aria-label="סגירה"><CloseIcon /></IconButton>
                </Box>
                {err && <Alert severity="error">{err}</Alert>}
                {!m && !err && <CircularProgress size={24} />}
                {m && <>
                    {m.removed_at && <Alert severity="warning" sx={{ mb: 1 }}>המחשב כבר לא מופיע ב-ScreenConnect (מאז {dt(m.removed_at)})</Alert>}
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 2 }}>
                        {m.links.join && <Button variant="contained" startIcon={<JoinIcon />} href={m.links.join} target="_blank" rel="noreferrer" data-testid="sc-join">התחברות</Button>}
                        {m.links.open && <Button variant="outlined" startIcon={<OpenIcon />} href={m.links.open} target="_blank" rel="noreferrer">פתיחה ב-ScreenConnect</Button>}
                        <Button startIcon={busy ? <CircularProgress size={14} /> : <RefreshIcon />} onClick={refresh} disabled={busy} data-testid="sc-refresh">רענון</Button>
                    </Box>
                    <Section title="כללי">
                        <Row label="שם ב-ScreenConnect" value={m.name} ltr />
                        <Row label="חברה" value={m.company || (m.group ? `${m.group} (קבוצה לא משויכת)` : 'ללא קבוצה')} />
                        <Row label="אתר (Site)" value={m.props?.[1]} ltr />
                        {m.props?.[7] && <Row label="Tag" value={m.props[7]} ltr />}
                        <Row label="משתמש מחובר" value={m.user_name} ltr />
                        <Row label="משתמשים במחשב" value={(m.data.logons || []).join(', ')} ltr />
                        <Row label="דומיין / קבוצת עבודה" value={m.domain} ltr />
                        <Row label="תיאור" value={g.MachineDescription as string} />
                        <Row label="חיבור אחרון" value={lastSeen(m)} />
                    </Section>
                    <Section title="מערכת הפעלה">
                        <Row label="מערכת" value={m.os_name} ltr />
                        <Row label="גרסה" value={m.os_version} ltr />
                        <Row label="שפה" value={g.OperatingSystemLanguage as string} ltr />
                        <Row label="הותקנה" value={g.OperatingSystemInstallationTime ? dt(String(g.OperatingSystemInstallationTime)) : null} />
                        <Row label="אזור זמן" value={g.TimeZoneName as string} />
                        <Row label="הפעלה אחרונה" value={m.last_boot_at ? `${dt(m.last_boot_at)} (${ago(m.last_boot_at)})` : null} />
                        <Row label="פעילות אחרונה של המשתמש" value={m.last_activity_at ? dt(m.last_activity_at) : null} />
                    </Section>
                    <Section title="חומרה">
                        <Row label="יצרן" value={m.manufacturer} ltr />
                        <Row label="דגם" value={m.model} ltr />
                        <Row label="מק״ט" value={g.MachineProductNumber as string} ltr />
                        <Row label="מספר סידורי" value={m.serial} ltr />
                        <Row label="מעבד" value={m.cpu} ltr />
                        <Row label="ליבות לוגיות" value={m.cpu_cores} />
                        <Row label="זיכרון" value={m.ram_mb ? `${ram(m.ram_mb)}${g.SystemMemoryAvailableMegabytes ? ` (פנוי ${ram(Number(g.SystemMemoryAvailableMegabytes))})` : ''}` : null} />
                    </Section>
                    <Section title="רשת">
                        <Row label="IP פנימי" value={m.private_ip} ltr />
                        <Row label="IP חיצוני" value={m.public_ip} ltr />
                        <Row label="MAC" value={m.mac} ltr />
                    </Section>
                    <Section title="ScreenConnect">
                        <Row label="גרסת סוכן" value={m.client_version === '0.0' ? 'הסוכן לא התחבר מעולם' : m.client_version} ltr />
                        <Row label="מחובר מאז" value={m.online_since ? dt(m.online_since) : null} />
                        <Row label="התחברות אחרונה של הסוכן" value={m.last_connected_at ? dt(m.last_connected_at) : null} />
                        <Row label="ניתוק אחרון" value={m.last_disconnected_at ? dt(m.last_disconnected_at) : null} />
                        <Row label="הטכנאי האחרון שהתחבר" value={s.LastInitiatedJoinEventHost ? `${s.LastInitiatedJoinEventHost} · ${fieldValue(s.LastInitiatedJoinEventTime)}` : null} />
                        <Row label="נוצר ב-ScreenConnect" value={m.created_in_sc_at ? dt(m.created_in_sc_at) : null} />
                        {props.map(p => <Row key={p.i} label={PROP_LABELS[p.i - 1] || `CustomProperty${p.i}`} value={p.v} ltr />)}
                        <Row label="מזהה (SessionID)" value={m.session_id} ltr />
                        <Row label="בפורטל מאז / עודכן" value={`${dt(m.first_seen_at)} · ${ago(m.synced_at)}`} />
                    </Section>
                    <Divider sx={{ my: 1 }} />
                    <Button size="small" onClick={() => setAll(!all)} endIcon={all ? <ExpandLess /> : <ExpandMore />}>כל השדות מ-ScreenConnect</Button>
                    <Collapse in={all} unmountOnExit>
                        <Section title="המחשב (GuestInfo)">
                            {Object.entries(g).map(([k, v]) => <Row key={k} label={GUEST_LABELS[k] || k} value={fieldValue(v)} />)}
                        </Section>
                        <Section title="הסשן">
                            {Object.entries(s).map(([k, v]) => <Row key={k} label={SESSION_LABELS[k] || k} value={fieldValue(v)} />)}
                        </Section>
                        {(m.data.connections || []).length > 0 && <Section title="חיבורים פעילים">
                            {(m.data.connections || []).map((c, i) => <Row key={i} label={`חיבור ${i + 1}`} value={fieldValue(c)} ltr />)}
                        </Section>}
                        <Typography variant="caption" color="text.secondary">צילום מסך, הערות הטכנאים, אסימון Wake-on-LAN ומפתח הסוכן לא נשמרים בפורטל.</Typography>
                    </Collapse>
                </>}
            </Box>
        </Drawer>
    );
};
