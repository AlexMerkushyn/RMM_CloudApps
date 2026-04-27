import React, { useState, useEffect } from 'react';
import { Autocomplete, TextField, Checkbox, Box } from '@mui/material';
import CheckBoxOutlineBlankIcon from '@mui/icons-material/CheckBoxOutlineBlank';
import CheckBoxIcon from '@mui/icons-material/CheckBox';
import { api, User } from '../../../api/client';
import { useSnackbar } from 'notistack';

const icon = <CheckBoxOutlineBlankIcon fontSize="small" />;
const checkedIcon = <CheckBoxIcon fontSize="small" />;

interface Props {
    value: string[]; // array of user IDs
    onChange: (userIds: string[]) => void;
}

export function KmsReadConfirmSelect({ value, onChange }: Props) {
    const [users, setUsers] = useState<User[]>([]);
    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        const fetchUsers = async () => {
            try {
                const data = await api.getUsers();
                setUsers(data);
            } catch (e) {
                enqueueSnackbar('שגיאה בטעינת משתמשים', { variant: 'error' });
            }
        };
        fetchUsers();
    }, []);

    // Helper to select all
    const handleToggleSelectAll = () => {
        if (value.length === users.length) {
            onChange([]);
        } else {
            onChange(users.map(u => u.id));
        }
    };

    return (
        <Box>
            <Autocomplete
                multiple
                options={users}
                disableCloseOnSelect
                getOptionLabel={(option) => `${option.full_name || option.username}`}
                value={users.filter(u => value.includes(u.id))}
                onChange={(e, newValue) => {
                    onChange(newValue.map(v => v.id));
                }}
                renderOption={(props, option, { selected }) => (
                    <li {...props}>
                        <Checkbox
                            icon={icon}
                            checkedIcon={checkedIcon}
                            style={{ marginRight: 8 }}
                            checked={selected}
                        />
                        {option.full_name || option.username}
                    </li>
                )}
                renderInput={(params) => (
                    <TextField 
                        {...params} 
                        label="בחר משתמשים לאישור קריאה" 
                        placeholder="חפש משתמש..." 
                        helperText={
                            <span 
                                style={{ cursor: 'pointer', color: '#1976d2', textDecoration: 'underline' }} 
                                onClick={handleToggleSelectAll}
                            >
                                בחר הכל / נקה הכל
                            </span>
                        }
                    />
                )}
            />
        </Box>
    );
}
