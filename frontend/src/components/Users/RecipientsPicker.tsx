/**
 * E-mail recipients picked from the portal's users with autocomplete (owner 2026-10-22) — any other address can be typed
 * too (Enter). The value is a list of e-mails. Without users:read the list is empty and only typing works.
 */
import React, { useEffect, useState } from 'react';
import { Autocomplete, Box, Chip, TextField, Typography } from '@mui/material';
import { api, type User } from '../../api/client';
import { UserAvatar } from './avatars';

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export const RecipientsPicker: React.FC<{ value: string[]; onChange: (v: string[]) => void; label?: string; helperText?: React.ReactNode;
    disabled?: boolean; testid?: string }> = ({ value, onChange, label = 'נמענים', helperText, disabled, testid }) => {
    const [users, setUsers] = useState<User[]>([]);
    useEffect(() => { api.getUsers().then(us => setUsers(us.filter(u => u.is_active && u.email))).catch(() => setUsers([])); }, []);
    const byEmail = Object.fromEntries(users.map(u => [u.email.toLowerCase(), u]));
    return (
        <Autocomplete multiple freeSolo disabled={disabled} filterSelectedOptions
            options={users.map(u => u.email.toLowerCase())}
            value={value}
            onChange={(_, v) => onChange([...new Set(v.map(x => String(x).trim().toLowerCase()).filter(x => EMAIL.test(x)))])}
            getOptionLabel={o => o}
            filterOptions={(opts, s) => {
                const q = s.inputValue.trim().toLowerCase();
                return opts.filter(o => !q || o.includes(q) || (byEmail[o]?.full_name || '').toLowerCase().includes(q) || (byEmail[o]?.username || '').includes(q));
            }}
            renderOption={(props, o) => {
                const { key, ...rest } = props as React.HTMLAttributes<HTMLLIElement> & { key: string };
                const u = byEmail[o];
                return <Box component="li" key={key} {...rest} sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                    {u && <UserAvatar user={u} size={24} />}
                    <Box><Typography variant="body2">{u?.full_name || u?.username || o}</Typography>
                        <Typography variant="caption" color="text.secondary" dir="ltr">{o}</Typography></Box>
                </Box>;
            }}
            renderTags={(v, getTagProps) => v.map((o, i) => {
                const { key, ...props } = getTagProps({ index: i });
                const u = byEmail[o];
                return <Chip key={key} {...props} size="small" avatar={u ? <UserAvatar user={u} size={20} /> : undefined}
                    label={u ? (u.full_name || u.username) : o} title={o} />;
            })}
            renderInput={p => <TextField {...p} label={label} helperText={helperText ?? 'בחרו משתמשים מהרשימה, או הקלידו כתובת ולחצו Enter'}
                inputProps={{ ...p.inputProps, 'data-testid': testid }} />} />
    );
};
