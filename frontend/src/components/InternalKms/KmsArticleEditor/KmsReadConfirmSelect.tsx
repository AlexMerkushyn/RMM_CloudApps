/**
 * Who must read, understand and approve a general article: users who can read the general zone
 * (backend /kms/assignable-users, needs «בקשת אישור קריאה»), one by one, «כל המשתמשים», or a whole group at once.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { Autocomplete, Box, Checkbox, Chip, TextField, Typography } from '@mui/material';
import { CheckBox as CheckedIcon, CheckBoxOutlineBlank as BlankIcon, Groups as GroupIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import type { KmsAssignable } from '../../../types/kms';
import { apiErrorText } from '../../../utils/passwords';

const ALL: KmsAssignable = { id: '__all__', name: 'כל המשתמשים', username: '' };

/** `loadUsers` — another list of who may be asked (e.g. «נהלי עבודה», 2026-10-21); the KMS one by default */
export function KmsReadConfirmSelect({ value, onChange, loadUsers }: { value: string[]; onChange: (ids: string[]) => void; loadUsers?: () => Promise<KmsAssignable[]> }) {
    const [users, setUsers] = useState<KmsAssignable[]>([]);
    const { enqueueSnackbar } = useSnackbar();
    useEffect(() => {
        (loadUsers || api.getKmsAssignableUsers)().then(setUsers).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת המשתמשים'), { variant: 'error' }));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [enqueueSnackbar]);
    const selected = users.filter(u => value.includes(u.id));
    const groups = useMemo(() => {
        const m = new Map<string, { name: string; ids: string[] }>();
        users.forEach(u => { if (u.group_id && u.group) { const g = m.get(u.group_id) || { name: u.group, ids: [] }; g.ids.push(u.id); m.set(u.group_id, g); } });
        return [...m.values()].sort((a, b) => a.name.localeCompare(b.name, 'he'));
    }, [users]);
    return (
        <Box sx={{ display: 'grid', gap: 1 }}>
            {groups.length > 0 && (
                <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Typography variant="caption" color="text.secondary">קבוצה שלמה:</Typography>
                    {groups.map(g => {
                        const all = g.ids.every(id => value.includes(id));
                        return <Chip key={g.name} size="small" icon={<GroupIcon />} label={`${g.name} (${g.ids.length})`} clickable color={all ? 'primary' : 'default'}
                            variant={all ? 'filled' : 'outlined'} data-testid="kms-group-chip"
                            onClick={() => onChange(all ? value.filter(id => !g.ids.includes(id)) : Array.from(new Set([...value, ...g.ids])))} />;
                    })}
                </Box>
            )}
            <Autocomplete multiple disableCloseOnSelect options={[ALL, ...users]} value={selected} getOptionLabel={o => o.name}
                isOptionEqualToValue={(a, b) => a.id === b.id} groupBy={o => (o.id === ALL.id ? '' : o.group || 'ללא קבוצה')}
                onChange={(_, v) => onChange(v.some(o => o.id === ALL.id) ? (selected.length === users.length ? [] : users.map(u => u.id)) : v.map(o => o.id))}
                renderOption={(props, o, { selected: sel }) => (
                    <li {...props} key={o.id}>
                        <Checkbox icon={<BlankIcon fontSize="small" />} checkedIcon={<CheckedIcon fontSize="small" />} sx={{ mr: 1 }}
                            checked={o.id === ALL.id ? users.length > 0 && selected.length === users.length : sel} />
                        {o.name}{o.username && o.username !== o.name ? ` (${o.username})` : ''}
                    </li>
                )}
                renderInput={p => <TextField {...p} label={`מי צריך לקרוא ולאשר (${selected.length})`} placeholder={selected.length ? '' : 'בחירת משתמשים'} />} />
        </Box>
    );
}
