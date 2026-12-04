/** The queue's «מטפל» filter (owner 2026-12-04): choose one or several people (and / or «ללא מטפל») — only the tickets of the portal's
 *  owner they are. A Popover, not a Menu: it has a search field and a Menu's typeahead eats the keys. The server side is
 *  `routers/service_calls.tickets(owners=…)` / `queue.owner_list`. */
import React, { useEffect, useMemo, useState } from 'react';
import { Box, Button, Checkbox, Chip, FormControlLabel, Popover, TextField, Typography } from '@mui/material';
import { Person as PersonIcon } from '@mui/icons-material';
import { api } from '../../api/client';

export const NO_OWNER = 'none';

export const OwnersFilter: React.FC<{ value: string[]; onChange: (v: string[]) => void }> = ({ value, onChange }) => {
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [find, setFind] = useState('');
    useEffect(() => {
        let alive = true;
        api.svcPeople().then(p => { if (alive) setPeople(p); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    const name = (id: string) => (id === NO_OWNER ? 'ללא מטפל' : people.find(p => p.id === id)?.name || '…');
    const shown = useMemo(() => people.filter(p => !find.trim() || p.name.toLowerCase().includes(find.trim().toLowerCase())), [people, find]);
    const toggle = (id: string) => onChange(value.includes(id) ? value.filter(x => x !== id) : [...value, id]);
    const on = value.length > 0;
    const label = !on ? 'מטפל' : value.length <= 2 ? `מטפל: ${value.map(name).join(', ')}` : `מטפל: ${name(value[0])} ועוד ${value.length - 1}`;
    return (
        <>
            <Chip icon={<PersonIcon />} label={label} onClick={e => { setAnchor(e.currentTarget); setFind(''); }} onDelete={on ? () => onChange([]) : undefined}
                color={on ? 'primary' : 'default'} variant={on ? 'filled' : 'outlined'} data-testid="svc-owners"
                sx={{ height: 32, borderRadius: '8px', fontWeight: on ? 600 : 400, maxWidth: 320, ...(on ? {} : { borderColor: '#CFD8DC' }) }} />
            <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
                transformOrigin={{ vertical: 'top', horizontal: 'left' }} slotProps={{ paper: { sx: { width: 280, p: 1.5 } } }}>
                <Box data-testid="svc-owners-list">
                    <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1 }}>הקריאות שאצל — אפשר לבחור כמה</Typography>
                    <TextField size="small" fullWidth autoFocus placeholder="חיפוש שם" value={find} onChange={e => setFind(e.target.value)} sx={{ mb: 1 }}
                        inputProps={{ 'data-testid': 'svc-owners-find' }} />
                    <Box sx={{ maxHeight: 320, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
                        {!find.trim() && <FormControlLabel sx={{ m: 0 }} control={<Checkbox size="small" checked={value.includes(NO_OWNER)} onChange={() => toggle(NO_OWNER)} />}
                            label={<Typography sx={{ fontSize: 14 }}>ללא מטפל</Typography>} data-testid="svc-owner-none" />}
                        {shown.map(p => (
                            <FormControlLabel key={p.id} sx={{ m: 0 }} control={<Checkbox size="small" checked={value.includes(p.id)} onChange={() => toggle(p.id)} />}
                                label={<Typography sx={{ fontSize: 14 }}>{p.name}</Typography>} data-testid="svc-owner-option" />
                        ))}
                        {shown.length === 0 && find.trim() && <Typography sx={{ fontSize: 13, color: 'text.secondary', py: 1 }}>אין מי שמתאים</Typography>}
                    </Box>
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', mt: 1 }}>
                        <Button size="small" color="inherit" disabled={!on} onClick={() => onChange([])}>ניקוי</Button>
                        <Button size="small" variant="contained" onClick={() => setAnchor(null)}>סגירה</Button>
                    </Box>
                </Box>
            </Popover>
        </>
    );
};
