/**
 * «ניהול» → «מודולים ואינטגרציות» (docs/MODULES_HUB.md, owner's request 2026-10-08): every module as a card — what it is,
 * its live state, a few numbers, the on / off switch, its settings. Groups, a search and quick filters.
 */
import React, { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
    Alert, Avatar, Box, Button, Chip, CircularProgress, InputAdornment, Paper, Skeleton, Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import { Launch as OpenIcon, Search as SearchIcon, Settings as SettingsIcon } from '@mui/icons-material';
import type { ModuleStatus } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import { GROUPS, MODULES, type ModuleDef } from './catalog';
import { ago, useModuleToggle, useModulesStatus } from './moduleState';
import { StateChip } from './ModuleParts';

type Filter = 'all' | 'on' | 'attention' | 'off';
const needsAttention = (s?: ModuleStatus) => !!s && s.enabled && ['warn', 'error', 'setup'].includes(s.state);

export const ModuleCard: React.FC<{ def: ModuleDef; status?: ModuleStatus; canToggle: boolean; canSettings: boolean; busy: boolean;
    onToggle: (on: boolean) => void; base?: string }> = ({ def, status, canToggle, canSettings, busy, onToggle, base = '/admin/modules' }) => {
    const navigate = useNavigate();
    const on = status?.enabled ?? true;
    const target = def.page || `${base}/${def.key}`;
    return (
        <Paper variant="outlined" data-testid={`module-card-${def.key}`}
            sx={{ p: 2, borderRadius: 3, display: 'flex', flexDirection: 'column', gap: 1.25, height: '100%', position: 'relative', overflow: 'hidden',
                transition: 'box-shadow .15s, transform .15s', cursor: canSettings ? 'pointer' : 'default',
                '&:hover': canSettings ? { boxShadow: 4, transform: 'translateY(-1px)' } : undefined,
                '&::before': { content: '""', position: 'absolute', insetInline: 0, top: 0, height: 4, bgcolor: on ? def.color : 'action.disabled' } }}
            onClick={() => canSettings && navigate(target)}>
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5 }}>
                <Avatar sx={{ bgcolor: on ? def.color : 'action.disabledBackground', color: on ? '#fff' : 'text.disabled', width: 44, height: 44 }}>{def.icon}</Avatar>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ lineHeight: 1.3 }}>{def.title}</Typography>
                    <Typography variant="body2" color="text.secondary" sx={{ lineHeight: 1.5 }}>{def.short}</Typography>
                </Box>
                <Box onClick={e => e.stopPropagation()} sx={{ display: 'flex', alignItems: 'center' }}>
                    {def.fixed ? null : def.shared ? <Chip size="small" variant="outlined" label="משותף" /> : busy ? <CircularProgress size={22} sx={{ m: 1 }} /> : (
                        <Tooltip title={canToggle ? (on ? 'כיבוי המודול' : 'הפעלת המודול') : 'רק בעלי הרשאת «מודולים» מפעילים ומכבים'}>
                            <span><Switch checked={on} disabled={!canToggle || !status} onChange={e => onToggle(e.target.checked)}
                                inputProps={{ 'aria-label': `${def.title} פעיל` }} data-testid={`module-switch-${def.key}`} /></span>
                        </Tooltip>
                    )}
                </Box>
            </Box>
            {!status ? <Skeleton height={28} /> : (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', minHeight: 28 }}>
                    <StateChip state={status.state} />
                    {status.enabled && status.message && <Typography variant="caption" color="text.secondary" sx={{ flex: 1, minWidth: 140 }}>{status.message}</Typography>}
                    {!status.enabled && <Typography variant="caption" color="text.secondary">{status.configured ? 'מוגדר — מוכן להפעלה' : def.wizard ? 'בהפעלה ייפתח אשף הגדרה' : 'מוכן להפעלה'}</Typography>}
                </Box>
            )}
            {status?.enabled && status.needs.filter(n => !n.ok).map(n => (
                <Alert key={n.key} severity="warning" sx={{ py: 0 }} onClick={e => e.stopPropagation()}
                    action={<Button size="small" component={Link} to={`/admin/modules/${n.key}`}>להגדרה</Button>}>חסר: {n.label}</Alert>
            ))}
            <Box sx={{ flex: 1 }} />
            {status?.enabled && !!status.metrics.length && (
                <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
                    {status.metrics.map(m => (
                        <Box key={m.label}>
                            <Typography variant="h6" fontWeight={700} sx={{ lineHeight: 1.1 }}>{m.value}</Typography>
                            <Typography variant="caption" color="text.secondary">{m.label}</Typography>
                        </Box>
                    ))}
                </Box>
            )}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, borderTop: 1, borderColor: 'divider', pt: 1 }} onClick={e => e.stopPropagation()}>
                <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>{status?.enabled && status.last_activity ? `פעילות אחרונה ${ago(status.last_activity)}` : ''}</Typography>
                {on && def.open && <Button size="small" component={Link} to={def.open} startIcon={<OpenIcon />}>פתיחה</Button>}
                {canSettings && <Button size="small" component={Link} to={target} startIcon={<SettingsIcon />} data-testid={`module-settings-${def.key}`}>הגדרות</Button>}
            </Box>
        </Paper>
    );
};

export const ModulesHub: React.FC = () => {
    const { user } = useAuth();
    const { data, error, load } = useModulesStatus();
    const { toggle, busy, dialog } = useModuleToggle(() => { load(); });
    const [q, setQ] = useState('');
    const [filter, setFilter] = useState<Filter>('all');
    const canToggle = checkPermission(user, 'system.modules', 'write');
    const visible = MODULES.filter(m => canToggle || checkPermission(user, m.settings, 'read'));

    const counts = useMemo(() => {
        const list = visible.map(m => data?.[m.key]).filter(Boolean) as ModuleStatus[];
        return { all: visible.length, on: list.filter(s => s.enabled).length, attention: list.filter(needsAttention).length, off: list.filter(s => !s.enabled).length };
    }, [data, visible]);

    const match = (m: ModuleDef) => {
        const s = data?.[m.key];
        if (filter === 'on' && !s?.enabled) return false;
        if (filter === 'off' && s?.enabled !== false) return false;
        if (filter === 'attention' && !needsAttention(s)) return false;
        const t = q.trim().toLowerCase();
        return !t || [m.title, m.short, ...m.about].some(x => x.toLowerCase().includes(t));
    };
    const chips: { key: Filter; label: string; color?: 'warning' }[] = [
        { key: 'all', label: `הכול (${counts.all})` }, { key: 'on', label: `פעילים (${counts.on})` },
        { key: 'attention', label: `דורשים טיפול (${counts.attention})`, color: 'warning' }, { key: 'off', label: `כבויים (${counts.off})` },
    ];

    return (
        <Box data-testid="modules-hub">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 2 }}>
                <Box sx={{ flex: 1, minWidth: 240 }}>
                    <Typography variant="h5" fontWeight={700}>מודולים ואינטגרציות</Typography>
                    <Typography variant="body2" color="text.secondary">כל החלקים והחיבורים של הפורטל במקום אחד: מה פעיל, מה דורש טיפול, והגדרות. מודול חדש מופעל עם אשף שמסביר כל שלב.</Typography>
                </Box>
                <TextField size="small" placeholder="חיפוש מודול…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 240 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'modules-search' }} />
            </Box>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 2 }}>
                {chips.map(c => <Chip key={c.key} label={c.label} clickable onClick={() => setFilter(c.key)} data-testid={`modules-filter-${c.key}`}
                    color={filter === c.key ? (c.color || 'primary') : 'default'} variant={filter === c.key ? 'filled' : 'outlined'} />)}
            </Box>
            {error && <Alert severity="error" sx={{ mb: 2 }} action={<Button onClick={() => load()}>ניסיון נוסף</Button>}>{error}</Alert>}
            {GROUPS.map(g => {
                const mods = visible.filter(m => m.group === g.key && match(m));
                if (!mods.length) return null;
                return (
                    <Box key={g.key} sx={{ mb: 3 }}>
                        <Typography variant="subtitle1" fontWeight={700}>{g.title}</Typography>
                        <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 1 }}>{g.hint}</Typography>
                        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', xl: 'repeat(3, 1fr)' } }}>
                            {mods.map(m => (
                                <ModuleCard key={m.key} def={m} status={data?.[m.key]} canToggle={canToggle} busy={busy === m.key}
                                    canSettings={checkPermission(user, m.settings, 'read') || canToggle}
                                    onToggle={on => toggle(m, on, data?.[m.key])} />
                            ))}
                        </Box>
                    </Box>
                );
            })}
            {data && !visible.some(match) && <Typography color="text.secondary" sx={{ textAlign: 'center', py: 4 }}>אין מודולים שמתאימים לחיפוש</Typography>}
            {dialog}
        </Box>
    );
};
