import React, { useState, useEffect, useMemo } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions, Button,
    Box, Typography, FormControl, InputLabel, Select, MenuItem,
    ToggleButtonGroup, ToggleButton, TextField, IconButton, Tooltip, Alert, Chip, Paper, Divider, Collapse, InputAdornment,
    FormControlLabel, Switch,
} from '@mui/material';
import { alpha } from '@mui/material/styles';
import { ExpandMore as ExpandIcon, Search as SearchIcon, Clear as ClearIcon } from '@mui/icons-material';
import DeleteIcon from '@mui/icons-material/Delete';
import LockIcon from '@mui/icons-material/Lock';
import { useSnackbar } from 'notistack';
import { api, UserGroup, PermissionCategory, PermissionLevel } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { apiErrorText } from '../utils/passwords';

interface RbacManagementModalProps {
    open: boolean;
    onClose: () => void;
}

const LEVEL_LABELS: Record<PermissionLevel, string> = { none: 'אין', read: 'צפייה', write: 'עריכה' };
const RANK: Record<PermissionLevel, number> = { none: 0, read: 1, write: 2 };

/**
 * Groups ("categories" of users) and their permissions, built from the backend catalog
 * (GET /api/rbac/catalog). The UI mirrors the backend rules, which are the real boundary:
 * a non-Creator cannot edit their own group, system groups, or grant more than they have.
 *
 * What the group is given stands out (owner 2026-12-04): a category with at least one permission above «אין» gets an accent
 * (inline-start border, light primary background, «N מתוך M ניתנו»), a given row a soft background and a bold label, and
 * «הצג רק הרשאות שניתנו» hides the rest. Everything is computed from the edited (not yet saved) levels.
 */
export default function RbacManagementModal({ open, onClose }: RbacManagementModalProps) {
    const [catalog, setCatalog] = useState<PermissionCategory[]>([]);
    const [groups, setGroups] = useState<UserGroup[]>([]);
    const [selectedGroupId, setSelectedGroupId] = useState<string>('');
    const [permissions, setPermissions] = useState<Record<string, PermissionLevel>>({});
    const [editingName, setEditingName] = useState('');
    const [isCreating, setIsCreating] = useState(false);
    const [saving, setSaving] = useState(false);
    // categories folded until clicked; a search shows only the matching permissions, their categories open (owner 2026-10-22)
    const [expanded, setExpanded] = useState<Set<string>>(new Set());
    const [query, setQuery] = useState('');
    const [onlyGiven, setOnlyGiven] = useState(false);
    const toggleCat = (key: string) => setExpanded(s => { const n = new Set(s); if (n.has(key)) n.delete(key); else n.add(key); return n; });

    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const isSuperuser = !!user?.is_superuser;
    const myLevels = user?.permissions || {};

    const allKeys = useMemo(() => catalog.flatMap(c => c.permissions), [catalog]);
    const emptyPermissions = () => Object.fromEntries(allKeys.map(p => [p.key, 'none' as PermissionLevel]));

    const fetchGroups = async () => {
        try {
            setGroups(await api.getGroups());
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הקבוצות'), { variant: 'error' });
        }
    };

    useEffect(() => {
        if (!open) return;
        api.getPermissionCatalog().then(setCatalog).catch(() => enqueueSnackbar('שגיאה בטעינת רשימת ההרשאות', { variant: 'error' }));
        fetchGroups();
        setIsCreating(false);
        setEditingName('');
        setSelectedGroupId('');
        setPermissions({});
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [open]);

    const selected = groups.find(g => g.id === selectedGroupId) || null;

    const selectGroup = (id: string) => {
        setSelectedGroupId(id);
        setIsCreating(false);
        const group = groups.find(g => g.id === id);
        if (group) {
            setPermissions({ ...emptyPermissions(), ...group.permissions });
            setEditingName(group.name);
        }
    };

    const startCreate = () => {
        setIsCreating(true);
        setSelectedGroupId('');
        setEditingName('');
        setPermissions(emptyPermissions());
    };

    // Why the selected group cannot be edited (null = editable)
    const lockReason = (() => {
        if (isCreating || !selected) return null;
        if (selected.is_superuser) return 'לקבוצת Creator יש תמיד את כל ההרשאות, ואין צורך להגדיר אותן.';
        if (isSuperuser) return null;
        if (selected.is_system) return 'רק Creator יכול לערוך קבוצת מערכת.';
        if (user?.group_id === selected.id) return 'לא ניתן לערוך את הקבוצה שלך.';
        const over = Object.entries(selected.permissions).some(([k, lv]) => RANK[lv] > RANK[myLevels[k] || 'none']);
        if (over) return 'לקבוצה זו הרשאות גבוהות משלך.';
        return null;
    })();
    const editable = (isCreating || !!selected) && !lockReason;

    // A non-Creator cannot grant a level above their own
    const levelAllowed = (key: string, level: PermissionLevel) => isSuperuser || RANK[level] <= RANK[myLevels[key] || 'none'];

    const setLevel = (key: string, level: PermissionLevel | null) => {
        if (!level) return;
        setPermissions(prev => ({ ...prev, [key]: level }));
    };

    const setCategory = (category: PermissionCategory, level: PermissionLevel) => {
        setPermissions(prev => {
            const next = { ...prev };
            for (const p of category.permissions) {
                // highest allowed level of this key not above the requested one
                const candidates = p.levels.filter(lv => RANK[lv] <= RANK[level] && levelAllowed(p.key, lv));
                next[p.key] = candidates[candidates.length - 1] || 'none';
            }
            return next;
        });
    };

    // given = any level above «אין», from the edited state (what will be saved), not the stored group
    const given = (key: string) => (permissions[key] || 'none') !== 'none';

    const changedCount = selected
        ? allKeys.filter(p => (selected.permissions[p.key] || 'none') !== (permissions[p.key] || 'none')).length
        : 0;

    const handleSave = async () => {
        setSaving(true);
        try {
            if (isCreating) {
                if (!editingName.trim()) {
                    enqueueSnackbar('יש להזין שם קבוצה', { variant: 'error' });
                    return;
                }
                const created = await api.createGroup({ name: editingName.trim(), permissions });
                enqueueSnackbar('הקבוצה נוצרה', { variant: 'success' });
                await fetchGroups();
                setIsCreating(false);
                setSelectedGroupId(created.id);
            } else if (selected) {
                const payload: { name?: string; permissions?: Record<string, PermissionLevel> } = { permissions };
                if (!selected.is_system && editingName.trim() && editingName.trim() !== selected.name) payload.name = editingName.trim();
                await api.updateGroup(selected.id, payload);
                enqueueSnackbar('ההרשאות עודכנו', { variant: 'success' });
                await fetchGroups();
            }
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירה'), { variant: 'error' });
        } finally {
            setSaving(false);
        }
    };

    const handleDelete = async () => {
        if (!selected) return;
        if (!window.confirm(`למחוק את הקבוצה "${selected.name}"?`)) return;
        try {
            await api.deleteGroup(selected.id);
            enqueueSnackbar('הקבוצה נמחקה', { variant: 'success' });
            setSelectedGroupId('');
            setPermissions({});
            fetchGroups();
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שגיאה במחיקת הקבוצה'), { variant: 'error' });
        }
    };

    const canDelete = !!selected && !selected.is_system && !selected.is_superuser && !lockReason && !selected.user_count;

    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>קבוצות והרשאות</DialogTitle>
            <DialogContent dividers>
                <Box display="flex" gap={2} mb={2} alignItems="center" flexWrap="wrap">
                    <FormControl sx={{ flex: 1, minWidth: 240 }} size="small">
                        <InputLabel>קבוצה</InputLabel>
                        <Select
                            value={isCreating ? '' : selectedGroupId}
                            label="קבוצה"
                            onChange={(e) => selectGroup(e.target.value as string)}
                        >
                            {groups.map(g => (
                                <MenuItem key={g.id} value={g.id}>
                                    <Box display="flex" gap={1} alignItems="center" width="100%">
                                        <span>{g.name}</span>
                                        {g.is_superuser && <Chip size="small" color="primary" label="מנהל-על" />}
                                        {g.is_system && !g.is_superuser && <Chip size="small" label="מערכת" />}
                                        <Typography variant="caption" color="text.secondary" sx={{ mr: 'auto' }}>
                                            {g.user_count ?? 0} משתמשים
                                        </Typography>
                                    </Box>
                                </MenuItem>
                            ))}
                        </Select>
                    </FormControl>
                    {(isCreating || (selected && !selected.is_system)) && (
                        <TextField
                            label={isCreating ? 'שם הקבוצה החדשה' : 'שם קבוצה'}
                            size="small"
                            value={editingName}
                            onChange={(e) => setEditingName(e.target.value)}
                            disabled={!editable}
                            sx={{ minWidth: 200 }}
                            autoFocus={isCreating}
                        />
                    )}
                    {isCreating ? (
                        <Button color="inherit" onClick={() => setIsCreating(false)}>ביטול</Button>
                    ) : (
                        <Button variant="outlined" onClick={startCreate}>קבוצה חדשה</Button>
                    )}
                    {selected && !selected.is_system && (
                        <Tooltip title={selected.user_count ? 'לא ניתן למחוק קבוצה שיש בה משתמשים' : 'מחק קבוצה'}>
                            <span>
                                <IconButton color="error" onClick={handleDelete} disabled={!canDelete}><DeleteIcon /></IconButton>
                            </span>
                        </Tooltip>
                    )}
                </Box>

                {lockReason && (
                    <Alert severity={selected?.is_superuser ? 'info' : 'warning'} icon={<LockIcon />} sx={{ mb: 2 }}>
                        {lockReason}
                    </Alert>
                )}
                {!isSuperuser && editable && (
                    <Alert severity="info" sx={{ mb: 2 }}>
                        ניתן להעניק רק הרשאות שיש לך בעצמך. איפוס סיסמאות, שחזור גיבוי וניקוי יומן הביקורת שמורים ל-Creator.
                    </Alert>
                )}

                {(selected || isCreating) && !selected?.is_superuser ? (
                    <Box display="flex" flexDirection="column" gap={1.5}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <TextField size="small" placeholder="חיפוש הרשאה…" value={query} onChange={e => setQuery(e.target.value)} sx={{ flex: 1, minWidth: 220 }}
                                inputProps={{ 'data-testid': 'rbac-search' }}
                                InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment>,
                                    endAdornment: query ? <InputAdornment position="end"><IconButton size="small" aria-label="ניקוי" onClick={() => setQuery('')}><ClearIcon fontSize="small" /></IconButton></InputAdornment> : undefined }} />
                            {!query && <>
                                <Button size="small" onClick={() => setExpanded(new Set(catalog.map(c => c.key)))}>לפתוח הכל</Button>
                                <Button size="small" onClick={() => setExpanded(new Set())}>לסגור הכל</Button>
                            </>}
                            <FormControlLabel sx={{ mx: 0 }} data-testid="rbac-only-given"
                                control={<Switch size="small" checked={onlyGiven} onChange={e => {
                                    setOnlyGiven(e.target.checked);
                                    // turning it on opens every category that gives something — the point is to see it at once
                                    if (e.target.checked) setExpanded(new Set(catalog.filter(c => c.permissions.some(p => given(p.key))).map(c => c.key)));
                                }} />}
                                label={<Typography variant="body2">הצג רק הרשאות שניתנו</Typography>} />
                        </Box>
                        <Typography variant="caption" color="text.secondary" data-testid="rbac-given-total">
                            ניתנו {allKeys.filter(p => given(p.key)).length} מתוך {allKeys.length} הרשאות
                        </Typography>
                        {(() => {
                            const q = query.trim().toLowerCase();
                            const hit = (p: PermissionCategory['permissions'][number], c: PermissionCategory) => !q
                                || [p.label, p.description || '', p.key, c.label].some(t => t.toLowerCase().includes(q));
                            // «only given» keeps a row that was given before this edit too, so a level just set to «אין» does not vanish under the cursor
                            const kept = (key: string) => !onlyGiven || given(key) || (selected?.permissions[key] || 'none') !== 'none';
                            const shown = catalog.map(c => ({ c, perms: c.permissions.filter(p => hit(p, c) && kept(p.key)) })).filter(x => x.perms.length);
                            if (!shown.length) return <Typography color="text.secondary" sx={{ py: 2 }}>
                                {q ? <>אין הרשאה שמתאימה ל«{query}»{onlyGiven ? ' מבין ההרשאות שניתנו' : ''}.</> : 'לקבוצה הזו עדיין לא ניתנה אף הרשאה.'}</Typography>;
                            return shown.map(({ c: category, perms }) => {
                                const isOpen = !!q || expanded.has(category.key);
                                const counts = { read: 0, write: 0 };
                                category.permissions.forEach(p => { const lv = permissions[p.key]; if (lv === 'read' || lv === 'write') counts[lv]++; });
                                const givenHere = category.permissions.filter(p => given(p.key)).length;
                                return (
                            <Paper key={category.key} variant="outlined" data-testid={`rbac-cat-${category.key}`} data-given={givenHere}
                                sx={givenHere ? { borderInlineStart: (t) => `4px solid ${t.palette.primary.main}` } : undefined}>
                                <Box display="flex" alignItems="center" gap={1} px={2} py={1} role="button" tabIndex={0}
                                    aria-expanded={isOpen} onClick={() => !q && toggleCat(category.key)}
                                    onKeyDown={e => { if (!q && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggleCat(category.key); } }}
                                    sx={{ cursor: q ? 'default' : 'pointer', userSelect: 'none', flexWrap: 'wrap',
                                        bgcolor: givenHere ? (t) => alpha(t.palette.primary.main, 0.08) : 'action.hover' }}>
                                    <ExpandIcon sx={{ transform: isOpen ? 'rotate(180deg)' : 'none', transition: 'transform .15s', color: 'text.secondary' }} />
                                    <Typography fontWeight="bold" sx={{ flex: 1, color: givenHere ? 'text.primary' : 'text.secondary' }}>{category.label}</Typography>
                                    {givenHere ? <>
                                        <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>
                                            {[counts.write ? `עריכה ${counts.write}` : '', counts.read ? `צפייה ${counts.read}` : ''].filter(Boolean).join(' · ')}
                                        </Typography>
                                        <Chip size="small" color="primary" label={`${givenHere} מתוך ${category.permissions.length} ניתנו`} data-testid="rbac-cat-given"
                                            sx={{ height: 22, fontWeight: 600 }} />
                                    </> : (
                                        <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>
                                            {category.permissions.length} הרשאות · לא ניתנו
                                        </Typography>
                                    )}
                                    {editable && isOpen && (
                                        <Box display="flex" gap={0.5} onClick={e => e.stopPropagation()}>
                                            {(['none', 'read', 'write'] as PermissionLevel[]).map(lv => (
                                                <Button key={lv} size="small" onClick={() => setCategory(category, lv)}>
                                                    הכל: {LEVEL_LABELS[lv]}
                                                </Button>
                                            ))}
                                        </Box>
                                    )}
                                </Box>
                                <Collapse in={isOpen} unmountOnExit>
                                <Divider />
                                {perms.map(p => (
                                    <Box key={p.key} display="flex" alignItems="center" gap={2} px={2} py={1} data-given={given(p.key) ? 'yes' : 'no'}
                                        sx={{ '&:not(:last-child)': { borderBottom: 1, borderColor: 'divider' },
                                            ...(given(p.key) && { bgcolor: (t) => alpha(t.palette.primary.main, 0.05) }) }}>
                                        <Box flex={1} minWidth={0}>
                                            <Typography variant="body2" fontWeight={given(p.key) ? 700 : 400}>{p.label}</Typography>
                                            {p.description && (
                                                <Typography variant="caption" color="text.secondary">{p.description}</Typography>
                                            )}
                                        </Box>
                                        <ToggleButtonGroup
                                            value={permissions[p.key] || 'none'}
                                            exclusive
                                            size="small"
                                            onChange={(_, val) => setLevel(p.key, val)}
                                            disabled={!editable}
                                        >
                                            {p.levels.map(lv => (
                                                <ToggleButton
                                                    key={lv}
                                                    value={lv}
                                                    color={lv === 'none' ? 'error' : lv === 'read' ? 'primary' : 'success'}
                                                    disabled={!editable || !levelAllowed(p.key, lv)}
                                                    sx={{ px: 1.5, minWidth: 64 }}
                                                >
                                                    {LEVEL_LABELS[lv]}
                                                </ToggleButton>
                                            ))}
                                        </ToggleButtonGroup>
                                    </Box>
                                ))}
                                </Collapse>
                            </Paper>
                                );
                            });
                        })()}
                    </Box>
                ) : !selected && !isCreating ? (
                    <Typography color="text.secondary">בחרו קבוצה או צרו קבוצה חדשה.</Typography>
                ) : null}
            </DialogContent>
            <DialogActions>
                {selected && changedCount > 0 && (
                    <Typography variant="caption" color="warning.main" sx={{ ml: 'auto', px: 2 }}>
                        {changedCount} שינויים · ישפיעו על {selected.user_count ?? 0} משתמשים מיד
                    </Typography>
                )}
                <Button onClick={onClose}>סגור</Button>
                <Button onClick={handleSave} variant="contained" disabled={!editable || saving || (!!selected && changedCount === 0 && editingName.trim() === selected.name)}>
                    שמור
                </Button>
            </DialogActions>
        </Dialog>
    );
}
