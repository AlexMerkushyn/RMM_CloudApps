/** Who must confirm reading a general article: users who can read the general zone (backend /kms/assignable-users). */
import React, { useEffect, useState } from 'react';
import { Autocomplete, Checkbox, TextField } from '@mui/material';
import { CheckBox as CheckedIcon, CheckBoxOutlineBlank as BlankIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../../api/client';
import { apiErrorText } from '../../../utils/passwords';

type U = { id: string; name: string; username: string };
const ALL: U = { id: '__all__', name: 'כל המשתמשים', username: '' };

export function KmsReadConfirmSelect({ value, onChange }: { value: string[]; onChange: (ids: string[]) => void }) {
    const [users, setUsers] = useState<U[]>([]);
    const { enqueueSnackbar } = useSnackbar();
    useEffect(() => { api.getKmsAssignableUsers().then(setUsers).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת המשתמשים'), { variant: 'error' })); }, [enqueueSnackbar]);
    const selected = users.filter(u => value.includes(u.id));
    return (
        <Autocomplete multiple disableCloseOnSelect options={[ALL, ...users]} value={selected} getOptionLabel={o => o.name}
            isOptionEqualToValue={(a, b) => a.id === b.id}
            onChange={(_, v) => onChange(v.some(o => o.id === ALL.id) ? (selected.length === users.length ? [] : users.map(u => u.id)) : v.map(o => o.id))}
            renderOption={(props, o, { selected: sel }) => (
                <li {...props} key={o.id}>
                    <Checkbox icon={<BlankIcon fontSize="small" />} checkedIcon={<CheckedIcon fontSize="small" />} sx={{ mr: 1 }}
                        checked={o.id === ALL.id ? users.length > 0 && selected.length === users.length : sel} />
                    {o.name}{o.username && o.username !== o.name ? ` (${o.username})` : ''}
                </li>
            )}
            renderInput={p => <TextField {...p} label="מי צריך לאשר קריאה" placeholder={selected.length ? '' : 'בחירת משתמשים'} />} />
    );
}
