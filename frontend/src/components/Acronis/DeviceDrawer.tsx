/**
 * Everything about one protected workload: protection status and plans (last / successful / next run per module),
 * the machine (OS, hardware, agent, network, CyberFit), its backup archives with sizes, the recovery points
 * (live from Acronis on request, GET only) and its alerts.
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Divider, Drawer, IconButton, Paper, Tab, Table, TableBody, TableCell, TableHead, TableRow,
    Tabs, Tooltip, Typography,
} from '@mui/material';
import { Close as CloseIcon, CloudDownload as LiveIcon, Lock as LockIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { AcrDeviceFull, AcrRecoveryPoint } from '../../types/acronis';
import { apiErrorText } from '../../utils/passwords';
import { SeverityChip, StatusChip } from './acrCommon';
import { KIND_LABEL, ago, bytes, dt } from './acrUtil';

const POLICY_LABEL: Record<string, string> = {
    'policy.backup.machine': 'גיבוי', 'policy.security.antimalware_protection': 'הגנה מפני נוזקות',
    'policy.security.vulnerability_assessment': 'הערכת פגיעויות', 'policy.security.patch_management': 'ניהול עדכונים', copyingBackup: 'העתקת גיבוי',
};

const Kv: React.FC<{ rows: [string, React.ReactNode][] }> = ({ rows }) => (
    <Table size="small"><TableBody>
        {rows.filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => (
            <TableRow key={k}><TableCell sx={{ color: 'text.secondary', width: 190, border: 0, py: 0.5 }}>{k}</TableCell><TableCell sx={{ border: 0, py: 0.5 }}>{v}</TableCell></TableRow>
        ))}
    </TableBody></Table>
);

/** Keyed by the device id: opening another device starts with a clean state. */
export const DeviceDrawer: React.FC<{ id: string | null; onClose: () => void }> = ({ id, onClose }) => <DeviceDrawerInner key={id || 'none'} id={id} onClose={onClose} />;

const DeviceDrawerInner: React.FC<{ id: string | null; onClose: () => void }> = ({ id, onClose }) => {
    const [d, setD] = useState<AcrDeviceFull | null>(null);
    const [err, setErr] = useState('');
    const [tab, setTab] = useState(0);
    const [points, setPoints] = useState<AcrRecoveryPoint[] | null>(null);
    const [pointsBusy, setPointsBusy] = useState(false);
    const [pointsErr, setPointsErr] = useState('');

    useEffect(() => {
        if (id) api.acrDevice(id).then(setD).catch(e => setErr(apiErrorText(e, 'שגיאה בטעינה')));
    }, [id]);
    const loadPoints = async () => {
        if (!id) return;
        setPointsBusy(true);
        setPointsErr('');
        try { setPoints(await api.acrRecoveryPoints(id)); } catch (e) { setPointsErr(apiErrorText(e, 'הטעינה מ-Acronis נכשלה')); } finally { setPointsBusy(false); }
    };
    const hw = (d?.hardware || {}) as Record<string, unknown>;
    const totalSize = d?.archives.reduce((s, a) => s + (a.size || 0), 0) || 0;
    const totalPoints = d?.archives.reduce((s, a) => s + (a.backups || 0), 0) || 0;

    return (
        <Drawer anchor="left" open={!!id} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 860 } } }}>
            {err && <Alert severity="error" sx={{ m: 2 }}>{err}</Alert>}
            {!d && !err ? <Box textAlign="center" py={8}><CircularProgress /></Box> : d && (
                <Box sx={{ p: 2 }} data-testid="acr-device">
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography variant="h6" fontWeight={700} noWrap>{d.name}</Typography>
                            <Typography variant="body2" color="text.secondary">{d.customer}{d.unit && d.unit !== d.customer ? ` · ${d.unit}` : ''} · {KIND_LABEL[d.kind] || d.type}</Typography>
                        </Box>
                        <StatusChip status={d.status} size="medium" />
                        {d.online !== null && <Chip label={d.online ? 'מחובר' : 'מנותק'} color={d.online ? 'success' : 'default'} variant="outlined" />}
                        <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                    </Box>
                    <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: 'repeat(4, 1fr)', mb: 2 }}>
                        {([['גיבוי מוצלח אחרון', ago(d.last_success), dt(d.last_success)], ['גיבוי הבא', d.next_backup ? ago(d.next_backup) : '—', dt(d.next_backup)],
                            ['נפח בגיבוי', bytes(totalSize), `${d.archives.length} ארכיונים`], ['נקודות שחזור', String(totalPoints), d.cyberfit ? `CyberFit ${d.cyberfit}` : '']] as [string, string, string][])
                            .map(([l, v, s]) => (
                                <Paper key={l} variant="outlined" sx={{ p: 1.25, borderRadius: 2 }}>
                                    <Typography variant="caption" color="text.secondary">{l}</Typography>
                                    <Typography fontWeight={700}>{v}</Typography>
                                    <Typography variant="caption" color="text.secondary">{s}</Typography>
                                </Paper>
                            ))}
                    </Box>
                    <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: 1, borderColor: 'divider', mb: 1.5 }}>
                        <Tab label="הגנה" /><Tab label={`גיבויים (${d.archives.length})`} /><Tab label="נקודות שחזור" /><Tab label={`התראות (${d.alerts.length})`} /><Tab label="המכשיר" />
                    </Tabs>
                    {tab === 0 && (
                        <Box>
                            <Typography variant="subtitle2" gutterBottom>תוכניות הגנה: {d.plans || 'אין'}</Typography>
                            <Table size="small">
                                <TableHead><TableRow><TableCell>מודול</TableCell><TableCell>הרצה אחרונה</TableCell><TableCell>הצלחה אחרונה</TableCell><TableCell>הרצה הבאה</TableCell></TableRow></TableHead>
                                <TableBody>
                                    {(d.policies || []).map((p, i) => {
                                        const last = p.last_run || p.last_run_time;
                                        const ok = p.last_success_run;
                                        const failed = last && ok && new Date(last) > new Date(ok);
                                        return (
                                            <TableRow key={i}>
                                                <TableCell>{POLICY_LABEL[p.type] || p.type}</TableCell>
                                                <TableCell sx={{ color: failed ? 'error.main' : undefined }}>{dt(last)}{failed && ' ✗'}</TableCell>
                                                <TableCell>{dt(ok)} <Typography variant="caption" color="text.secondary">({ago(ok)})</Typography></TableCell>
                                                <TableCell>{dt(p.next_run || p.next_run_time)}</TableCell>
                                            </TableRow>
                                        );
                                    })}
                                </TableBody>
                            </Table>
                            {!d.policies?.length && <Alert severity="warning" sx={{ mt: 1 }}>אין תוכנית הגנה על המכשיר.</Alert>}
                        </Box>
                    )}
                    {tab === 1 && (
                        d.archives.length === 0 ? <Typography color="text.secondary">אין ארכיוני גיבוי למכשיר בנתונים שסונכרנו.</Typography> : (
                            <Table size="small">
                                <TableHead><TableRow><TableCell>תוכנית / ארכיון</TableCell><TableCell>יעד</TableCell><TableCell>נפח</TableCell><TableCell>מקורי</TableCell><TableCell>נקודות</TableCell><TableCell>אחרון</TableCell></TableRow></TableHead>
                                <TableBody>
                                    {d.archives.map(a => (
                                        <TableRow key={a.id}>
                                            <TableCell><b>{a.plan || '—'}</b><Typography variant="caption" display="block" color="text.secondary">{a.name} · {a.type}</Typography></TableCell>
                                            <TableCell>{a.storage_type}<Typography variant="caption" display="block" color="text.secondary">{a.vault}</Typography></TableCell>
                                            <TableCell>{bytes(a.size)}</TableCell>
                                            <TableCell>{bytes(a.original_size)}</TableCell>
                                            <TableCell>{a.backups ?? '—'}</TableCell>
                                            <TableCell>{dt(a.last_backup)}{a.encrypted && <Tooltip title="מוצפן"><LockIcon fontSize="inherit" sx={{ mx: 0.5 }} /></Tooltip>}
                                                {a.malware && <Chip size="small" color="error" label="נוזקה" sx={{ mx: 0.5 }} />}</TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        )
                    )}
                    {tab === 2 && (
                        <Box>
                            {!points && (
                                <Box sx={{ textAlign: 'center', py: 3 }}>
                                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>נקודות השחזור נטענות ישירות מ-Acronis (קריאה בלבד).</Typography>
                                    <Button variant="contained" startIcon={pointsBusy ? <CircularProgress size={14} color="inherit" /> : <LiveIcon />} disabled={pointsBusy || !d.archives.length} onClick={loadPoints}>
                                        טעינת נקודות שחזור
                                    </Button>
                                    {!d.archives.length && <Typography variant="caption" display="block" sx={{ mt: 1 }}>אין ארכיונים למכשיר</Typography>}
                                </Box>
                            )}
                            {pointsErr && <Alert severity="error">{pointsErr}</Alert>}
                            {points && (points.length === 0 ? <Typography color="text.secondary">אין נקודות שחזור.</Typography> : (
                                <Box sx={{ maxHeight: '55vh', overflow: 'auto' }}>
                                    <Table size="small" stickyHeader>
                                        <TableHead><TableRow><TableCell>נוצר</TableCell><TableCell>סוג</TableCell><TableCell>נפח</TableCell><TableCell>נתונים</TableCell><TableCell>תוכנית</TableCell><TableCell>דיסקים</TableCell></TableRow></TableHead>
                                        <TableBody>
                                            {points.map(p => (
                                                <TableRow key={p.id}>
                                                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(p.created)}</TableCell>
                                                    <TableCell><Chip size="small" variant="outlined" label={{ full: 'מלא', incremental: 'מצטבר', differential: 'דיפרנציאלי' }[p.type || ''] || p.type} /></TableCell>
                                                    <TableCell>{bytes(p.size)}</TableCell>
                                                    <TableCell>{bytes(p.original_size)}</TableCell>
                                                    <TableCell>{p.plan}</TableCell>
                                                    <TableCell>{p.disks.map(x => `${x.name} (${bytes(x.size)})`).join(', ')}</TableCell>
                                                </TableRow>
                                            ))}
                                        </TableBody>
                                    </Table>
                                </Box>
                            ))}
                        </Box>
                    )}
                    {tab === 3 && (
                        d.alerts.length === 0 ? <Typography color="text.secondary">אין התראות למכשיר ב-90 הימים האחרונים.</Typography> : (
                            <Table size="small">
                                <TableBody>
                                    {d.alerts.map(a => (
                                        <TableRow key={a.id}>
                                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{dt(a.updated_at)}</TableCell>
                                            <TableCell><SeverityChip severity={a.severity} /></TableCell>
                                            <TableCell><b>{a.title}</b><Typography variant="caption" display="block" color="text.secondary">{a.description || a.plan}</Typography></TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        )
                    )}
                    {tab === 4 && (
                        <Box>
                            <Kv rows={[
                                ['מערכת הפעלה', d.os], ['כתובת IP', d.ip && <bdi dir="ltr">{d.ip}</bdi>], ['גרסת סוכן', d.agent_version],
                                ['מעבד', hw.cpu as string], ['ליבות', hw.cores as number], ['זיכרון', hw.memory ? bytes(hw.memory as number) : null],
                                ['דיסק', hw.disk_size ? `${bytes(hw.used_disk_size as number)} בשימוש מתוך ${bytes(hw.disk_size as number)}` : null],
                                ['דומיין', hw.domain as string], ['וירטואלי', hw.virtual as string], ['מספר סידורי', hw.serial as string],
                                ['BIOS', hw.bios as string], ['רישיון', d.license], ['CyberFit', d.cyberfit],
                                ['עודכן ב-Acronis', dt(d.acr_updated_at)], ['סונכרן', dt(d.synced_at)], ['מזהה', <bdi dir="ltr" style={{ fontSize: 12 }}>{d.resource_id}</bdi>],
                            ]} />
                            <Divider sx={{ my: 1 }} />
                        </Box>
                    )}
                </Box>
            )}
        </Drawer>
    );
};
