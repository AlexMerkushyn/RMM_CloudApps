/** A Priority customer chosen from Priority's list (search by number or name) — routers/priority_sync.py GET /customers. */
import React, { useEffect, useState } from 'react';
import { Autocomplete, Box, CircularProgress, TextField, Typography } from '@mui/material';
import { api } from '../../api/client';
import type { PsCustomer } from '../../types/prioritySync';

export const CustomerPicker: React.FC<{ value: string | null; onChange: (c: PsCustomer | null) => void; disabled?: boolean; width?: number; label?: string }> = ({ value, onChange, disabled, width = 260, label }) => {
    const [q, setQ] = useState('');
    const [opts, setOpts] = useState<PsCustomer[]>([]);
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (disabled) return;
        const t = setTimeout(() => {
            setBusy(true);
            api.psCustomers(q).then(r => setOpts(r.items)).catch(() => setOpts([])).finally(() => setBusy(false));
        }, 250);
        return () => clearTimeout(t);
    }, [q, disabled]);
    const current = value ? (opts.find(o => o.custname === value) || { custname: value, custdes: '', status: '', inactive: false }) : null;
    return (
        <Autocomplete size="small" sx={{ width }} disabled={disabled} options={opts} value={current} loading={busy}
            filterOptions={x => x} isOptionEqualToValue={(a, b) => a.custname === b.custname}
            getOptionLabel={o => (o.custdes ? `${o.custname} · ${o.custdes}` : o.custname)}
            onInputChange={(_, v, reason) => { if (reason === 'input') setQ(v); }}
            onChange={(_, v) => onChange(v)}
            renderOption={(props, o) => (
                <Box component="li" {...props} key={o.custname}>
                    <Box><Typography variant="body2" dir="ltr" component="span" fontWeight={600}>{o.custname}</Typography> · {o.custdes}
                        {o.inactive && <Typography variant="caption" color="error" component="span"> (לא פעיל)</Typography>}</Box>
                </Box>
            )}
            renderInput={p => <TextField {...p} label={label} placeholder="חיפוש לקוח ב-Priority…"
                InputProps={{ ...p.InputProps, endAdornment: <>{busy ? <CircularProgress size={14} /> : null}{p.InputProps.endAdornment}</> }} />} />
    );
};
