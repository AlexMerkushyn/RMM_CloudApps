import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
    FormControlLabel, IconButton, Link, List, ListItem, ListItemIcon, ListItemText, Paper, Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, CloudDownload as ImportIcon, Delete as DeleteIcon, Edit as EditIcon, NetworkCheck as TestIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { PanelOrDialog } from '../Admin/PanelOrDialog';
import { api } from '../../api/client';
import type { CloudflareZone, DomainIntegration, IntegrationProvider, IntegrationsListing } from '../../types/domain';
import { apiErrorText } from '../../utils/passwords';
import { fmtDateTime } from './domainFormat';

interface Props {
    open: boolean;
    canWrite: boolean;
    onClose: () => void;
    onImported: () => void;
    inline?: boolean;   // a tab of «ניהול» → «מודולים» → «מעקב דומיינים»
}

interface EditState {
    provider: IntegrationProvider;
    item: DomainIntegration | null;
    name: string;
    secret: string;
    scheduled: boolean;
}

/**
 * Optional integrations (backend PROVIDERS): Cloudflare (several accounts, zone import), SecurityTrails,
 * VirusTotal, OTX, Safe Browsing, AbuseIPDB. Keys are write-only; the scan works without any of them.
 */
export default function IntegrationsDialog({ open, canWrite, onClose, onImported, inline }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<IntegrationsListing | null>(null);
    const [edit, setEdit] = useState<EditState | null>(null);
    const [busy, setBusy] = useState<string | null>(null);
    const [zonesFor, setZonesFor] = useState<DomainIntegration | null>(null);
    const [zones, setZones] = useState<CloudflareZone[] | null>(null);
    const [selected, setSelected] = useState<Set<string>>(new Set());

    const load = () => api.getDomainIntegrations().then(setData)
        .catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת אינטגרציות'), { variant: 'error' }));

    useEffect(() => { if (open) load(); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

    const startEdit = (provider: IntegrationProvider, item: DomainIntegration | null) => setEdit({
        provider, item, name: item?.name || provider.label, secret: '',
        scheduled: item ? (item.config.scheduled ?? true) : (provider.default_config.scheduled ?? true),
    });

    const saveEdit = async () => {
        if (!edit) return;
        const config = 'scheduled' in edit.provider.default_config || edit.item?.config.scheduled !== undefined
            ? { scheduled: edit.scheduled } : {};
        try {
            let saved: DomainIntegration;
            if (edit.item) {
                saved = await api.updateDomainIntegration(edit.item.id, {
                    name: edit.name, config, ...(edit.secret ? { secret: edit.secret } : {}),
                });
            } else {
                if (!edit.secret.trim()) {
                    enqueueSnackbar('יש להזין מפתח', { variant: 'warning' });
                    return;
                }
                saved = await api.createDomainIntegration({ provider: edit.provider.key, name: edit.name, secret: edit.secret, config });
            }
            setEdit(null);
            await load();
            if (!edit.item || edit.secret) test(saved);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירה'), { variant: 'error' });
        }
    };

    const test = async (item: DomainIntegration) => {
        setBusy(item.id);
        try {
            const r = await api.testDomainIntegration(item.id);
            enqueueSnackbar(`${item.name}: ${r.last_test_message}`, { variant: r.last_test_ok ? 'success' : 'error' });
            load();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'בדיקת החיבור נכשלה'), { variant: 'error' });
        } finally {
            setBusy(null);
        }
    };

    const toggle = async (item: DomainIntegration) => {
        try {
            await api.updateDomainIntegration(item.id, { enabled: !item.enabled });
            load();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בעדכון'), { variant: 'error' });
        }
    };

    const remove = async (item: DomainIntegration) => {
        if (!window.confirm(`למחוק את האינטגרציה "${item.name}"? המפתח יימחק.`)) return;
        try {
            await api.deleteDomainIntegration(item.id);
            load();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקה'), { variant: 'error' });
        }
    };

    const openZones = async (item: DomainIntegration) => {
        setZonesFor(item);
        setZones(null);
        setSelected(new Set());
        try {
            const z = await api.getCloudflareZones(item.id);
            setZones(z);
            setSelected(new Set(z.filter(x => !x.tracked).map(x => x.name)));
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת האזורים'), { variant: 'error' });
            setZonesFor(null);
        }
    };

    const importZones = async () => {
        if (!zonesFor || selected.size === 0) return;
        try {
            const r = await api.importCloudflareZones(zonesFor.id, [...selected]);
            enqueueSnackbar(`נוספו ${r.count} דומיינים`, { variant: 'success' });
            setZonesFor(null);
            onImported();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בייבוא'), { variant: 'error' });
        }
    };

    return (
        <>
            <PanelOrDialog inline={inline} open={open} onClose={onClose} maxWidth="md" fullWidth>
                {!inline && <DialogTitle>אינטגרציות</DialogTitle>}
                <DialogContent>
                    <Alert severity="info" sx={{ mb: 2 }}>
                        כל האינטגרציות אופציונליות: בלעדיהן הבדיקה אוספת את המקסימום ממקורות ציבוריים (DNS, WHOIS/RDAP, יומני תעודות,
                        Shodan InternetDB ועוד). מפתח מוסיף מידע מדויק או נוסף. המפתחות נשמרים מוצפנים ולא מוצגים לאחר השמירה.
                    </Alert>
                    {!data ? <CircularProgress /> : data.providers.map(p => {
                        const items = data.items.filter(i => i.provider === p.key);
                        return (
                            <Paper key={p.key} variant="outlined" sx={{ p: 2, mb: 1.5 }}>
                                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                                    <Typography variant="subtitle1" fontWeight={700} sx={{ flexGrow: 1 }}>{p.label}</Typography>
                                    {items.length === 0 && <Chip size="small" label="לא מוגדר" variant="outlined" />}
                                    {canWrite && (p.multiple || items.length === 0) && (
                                        <Button size="small" startIcon={<AddIcon />} onClick={() => startEdit(p, null)}>
                                            {items.length ? 'חשבון נוסף' : 'הגדר'}
                                        </Button>
                                    )}
                                </Box>
                                <Typography variant="body2" color="text.secondary">
                                    {p.help} <Link href={p.url} target="_blank" rel="noopener noreferrer">קבלת מפתח</Link>
                                </Typography>
                                {items.map(i => (
                                    <Box key={i.id} sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1, p: 1, bgcolor: 'action.hover', borderRadius: 1, flexWrap: 'wrap' }}>
                                        <Switch size="small" checked={i.enabled} disabled={!canWrite} onChange={() => toggle(i)} />
                                        <Typography fontWeight={600}>{i.name}</Typography>
                                        {i.last_test_ok === true && <Chip size="small" color="success" label="מחובר" />}
                                        {i.last_test_ok === false && (
                                            <Tooltip title={i.last_test_message || ''}><Chip size="small" color="error" label="שגיאה" /></Tooltip>
                                        )}
                                        {i.config.scheduled === false && <Chip size="small" variant="outlined" label="בבדיקה ידנית בלבד" />}
                                        <Typography variant="caption" color="text.secondary" sx={{ flexGrow: 1 }}>
                                            {i.last_test_at ? `נבדק ${fmtDateTime(i.last_test_at)}${i.last_test_message ? ` — ${i.last_test_message}` : ''}` : ''}
                                        </Typography>
                                        {canWrite && (
                                            <>
                                                {p.key === 'cloudflare' && (
                                                    <Button size="small" startIcon={<ImportIcon />} onClick={() => openZones(i)}>ייבוא דומיינים</Button>
                                                )}
                                                <Tooltip title="בדוק חיבור">
                                                    <span><IconButton size="small" disabled={busy === i.id} onClick={() => test(i)}>
                                                        {busy === i.id ? <CircularProgress size={18} /> : <TestIcon fontSize="small" />}
                                                    </IconButton></span>
                                                </Tooltip>
                                                <Tooltip title="ערוך"><IconButton size="small" onClick={() => startEdit(p, i)}><EditIcon fontSize="small" /></IconButton></Tooltip>
                                                <Tooltip title="מחק"><IconButton size="small" color="error" onClick={() => remove(i)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                                            </>
                                        )}
                                    </Box>
                                ))}
                            </Paper>
                        );
                    })}
                </DialogContent>
                {!inline && <DialogActions><Button onClick={onClose}>סגור</Button></DialogActions>}
            </PanelOrDialog>

            <Dialog open={!!edit} onClose={() => setEdit(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{edit?.item ? `עריכת ${edit.provider.label}` : `הגדרת ${edit?.provider.label}`}</DialogTitle>
                <DialogContent>
                    {edit && (
                        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
                            <TextField label="שם (למשל שם הלקוח או החשבון)" value={edit.name} onChange={e => setEdit({ ...edit, name: e.target.value })} />
                            <TextField label={edit.provider.secret_label} type="password" value={edit.secret} inputProps={{ dir: 'ltr' }}
                                placeholder={edit.item?.has_secret ? '•••••••• (שמור — השאר ריק כדי לא לשנות)' : ''}
                                onChange={e => setEdit({ ...edit, secret: e.target.value })} />
                            <FormControlLabel label="להשתמש גם בבדיקה הלילית האוטומטית (אחרת רק בבדיקה ידנית — חוסך מכסת שאילתות)"
                                control={<Checkbox checked={edit.scheduled} onChange={e => setEdit({ ...edit, scheduled: e.target.checked })} />} />
                        </Box>
                    )}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEdit(null)}>ביטול</Button>
                    <Button variant="contained" onClick={saveEdit}>שמור ובדוק</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!zonesFor} onClose={() => setZonesFor(null)} maxWidth="sm" fullWidth>
                <DialogTitle>ייבוא דומיינים מ-Cloudflare — {zonesFor?.name}</DialogTitle>
                <DialogContent>
                    {!zones ? <CircularProgress /> : zones.length === 0 ? <Typography>אין אזורים בחשבון.</Typography> : (
                        <>
                            <Box sx={{ display: 'flex', gap: 1, mb: 1 }}>
                                <Button size="small" onClick={() => setSelected(new Set(zones.filter(z => !z.tracked).map(z => z.name)))}>בחר את כל החדשים</Button>
                                <Button size="small" onClick={() => setSelected(new Set())}>נקה בחירה</Button>
                            </Box>
                            <List dense>
                                {zones.map(z => (
                                    <ListItem key={z.name} disablePadding secondaryAction={z.tracked ? <Chip size="small" label="כבר במעקב" /> : null}>
                                        <ListItemIcon>
                                            <Checkbox edge="start" disabled={z.tracked} checked={selected.has(z.name)} onChange={e => {
                                                const next = new Set(selected);
                                                if (e.target.checked) next.add(z.name); else next.delete(z.name);
                                                setSelected(next);
                                            }} />
                                        </ListItemIcon>
                                        <ListItemText primary={<span dir="ltr">{z.name}</span>} secondary={[z.status, z.plan].filter(Boolean).join(' · ')} />
                                    </ListItem>
                                ))}
                            </List>
                        </>
                    )}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setZonesFor(null)}>ביטול</Button>
                    <Button variant="contained" disabled={selected.size === 0} onClick={importZones}>ייבא {selected.size} דומיינים</Button>
                </DialogActions>
            </Dialog>
        </>
    );
}
