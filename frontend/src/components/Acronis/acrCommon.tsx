/** Shared pieces of the Acronis UI: formatting, status chips, the customer switcher. */
import React, { useMemo } from 'react';
import { Autocomplete, Box, Chip, TextField, Typography } from '@mui/material';
import { Business as CustomerIcon, Folder as FolderIcon, Handshake as PartnerIcon, History as RecentIcon } from '@mui/icons-material';
import type { AcrCustomerRow } from '../../types/acronis';
import { SEVERITY, STATUS, rememberCustomer, recentCustomers } from './acrUtil';

export const StatusChip: React.FC<{ status: string | null | undefined; size?: 'small' | 'medium' }> = ({ status, size = 'small' }) => {
    const s = STATUS[status || ''] || { label: status || 'לא ידוע', color: 'default' as const };
    return <Chip size={size} label={s.label} color={s.color} variant={s.color === 'default' ? 'outlined' : 'filled'} />;
};
export const SeverityChip: React.FC<{ severity: string | null | undefined }> = ({ severity }) => {
    const s = SEVERITY[severity || ''] || { label: severity || '—', color: 'default' as const };
    return <Chip size="small" label={s.label} color={s.color} variant={s.color === 'info' ? 'outlined' : 'filled'} />;
};

/** Search over partners / folders / customers by name or path; recent customers first. */
export const CustomerSwitcher: React.FC<{ customers: AcrCustomerRow[]; value: string | null; onChange: (uid: string | null) => void; width?: number | string; label?: string }> =
    ({ customers, value, onChange, width = 360, label = 'מעבר ללקוח' }) => {
        // eslint-disable-next-line react-hooks/exhaustive-deps
        const rec = useMemo(() => recentCustomers(), [value]);
        const options = useMemo(() => {
            const list = customers.filter(c => c.kind === 'customer');
            const r = rec.map(id => list.find(c => c.uuid === id)).filter(Boolean) as AcrCustomerRow[];
            return [...r.map(c => ({ ...c, _group: 'אחרונים' })), ...list.map(c => ({ ...c, _group: 'כל הלקוחות' }))];
        }, [customers, rec]);
        const selected = customers.find(c => c.uuid === value) || null;
        return (
            <Autocomplete size="small" sx={{ width }} options={options} groupBy={o => o._group}
                value={selected ? { ...selected, _group: '' } : null} onChange={(_, v) => { if (v) rememberCustomer(v.uuid); onChange(v ? v.uuid : null); }}
                isOptionEqualToValue={(a, b) => a.uuid === b.uuid} getOptionLabel={o => o.name}
                filterOptions={(opts, st) => {
                    const q = st.inputValue.trim().toLowerCase();
                    const f = q ? opts.filter(o => o._group !== 'אחרונים' && (`${o.name} ${o.path || ''}`).toLowerCase().includes(q)) : opts;
                    return f.slice(0, 200);
                }}
                renderOption={(props, o) => {
                    const { key, ...rest } = props as React.HTMLAttributes<HTMLLIElement> & { key: string };
                    const bad = (o.critical || 0) + (o.error || 0);
                    return (
                        <li key={`${o._group}-${o.uuid}-${key}`} {...rest}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, width: '100%' }}>
                                {o._group === 'אחרונים' ? <RecentIcon fontSize="small" color="action" /> : o.kind === 'partner' ? <PartnerIcon fontSize="small" /> : o.kind === 'folder' ? <FolderIcon fontSize="small" /> : <CustomerIcon fontSize="small" color="success" />}
                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                    <Typography variant="body2" noWrap>{o.name}</Typography>
                                    {o.path && o.path.split(' / ').length > 2 && <Typography variant="caption" color="text.secondary" noWrap display="block">{o.path}</Typography>}
                                </Box>
                                {o.no_access && <Chip size="small" label="אין גישה" />}
                                {!!o.devices && <Chip size="small" variant="outlined" label={o.devices} />}
                                {bad > 0 && <Chip size="small" color="error" label={bad} />}
                            </Box>
                        </li>
                    );
                }}
                renderInput={p => <TextField {...p} label={label} placeholder="חיפוש לפי שם…" />} />
        );
    };
