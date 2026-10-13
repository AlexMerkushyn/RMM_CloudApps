/**
 * A saved column view of «עובדים» (backend employee_fields.validate_views): its name, which columns and in which order,
 * and whether it is the main view (the page opens with it for everyone). employees:write.
 */
import React, { useEffect, useState } from 'react';
import {
    Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, List, ListItem, TextField, Tooltip, Typography,
} from '@mui/material';
import { ArrowDownward as DownIcon, ArrowUpward as UpIcon } from '@mui/icons-material';
import type { EmpField, EmpView } from './employeeFields';

interface Props {
    open: boolean; view: EmpView | null; fields: EmpField[]; initial: string[]; isMain: boolean;
    onClose: () => void; onSave: (v: EmpView, main: boolean) => Promise<void>; onDelete?: () => Promise<void>;
}

const newId = () => `v_${Array.from(crypto.getRandomValues(new Uint8Array(4))).map(b => b.toString(16).padStart(2, '0')).join('')}`;

export const EmployeeViewDialog: React.FC<Props> = ({ open, view, fields, initial, isMain, onClose, onSave, onDelete }) => {
    const [name, setName] = useState('');
    const [order, setOrder] = useState<string[]>([]);          // every field, the chosen ones first in their order
    const [chosen, setChosen] = useState<Set<string>>(new Set());
    const [main, setMain] = useState(false);
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (!open) return;
        const cols = view?.columns || initial;
        setName(view?.name || '');
        setOrder([...cols.filter(k => fields.some(f => f.key === k)), ...fields.map(f => f.key).filter(k => !cols.includes(k))]);
        setChosen(new Set(cols));
        setMain(isMain);
    }, [open, view, initial, fields, isMain]);
    const label = (k: string) => fields.find(f => f.key === k)?.label || k;
    const move = (i: number, d: number) => setOrder(o => { const n = [...o]; const j = i + d; if (j < 0 || j >= n.length) return o; [n[i], n[j]] = [n[j], n[i]]; return n; });
    const columns = order.filter(k => chosen.has(k));
    return (
        <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
            <DialogTitle>{view ? 'עריכת תצוגה' : 'תצוגה חדשה'}</DialogTitle>
            <DialogContent>
                <TextField autoFocus fullWidth size="small" label="שם התצוגה" value={name} onChange={e => setName(e.target.value)} sx={{ mt: 1, mb: 1 }}
                    inputProps={{ 'data-testid': 'emp-view-name', maxLength: 60 }} />
                <FormControlLabel control={<Checkbox checked={main} onChange={e => setMain(e.target.checked)} />}
                    label="תצוגה ראשית — הדף ייפתח בה לכולם" />
                <Typography variant="subtitle2" sx={{ mt: 1 }}>עמודות ({columns.length}) — מסמנים ומסדרים בחצים</Typography>
                <List dense sx={{ maxHeight: 380, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 2 }} data-testid="emp-view-columns">
                    {order.map((k, i) => (
                        <ListItem key={k} disableGutters sx={{ px: 1, opacity: chosen.has(k) ? 1 : 0.55 }}
                            secondaryAction={<Box>
                                <Tooltip title="למעלה"><span><IconButton size="small" disabled={i === 0} onClick={() => move(i, -1)}><UpIcon fontSize="small" /></IconButton></span></Tooltip>
                                <Tooltip title="למטה"><span><IconButton size="small" disabled={i === order.length - 1} onClick={() => move(i, 1)}><DownIcon fontSize="small" /></IconButton></span></Tooltip>
                            </Box>}>
                            <FormControlLabel sx={{ flex: 1, m: 0 }} control={<Checkbox size="small" checked={chosen.has(k)}
                                onChange={e => setChosen(c => { const n = new Set(c); if (e.target.checked) n.add(k); else n.delete(k); return n; })} />}
                                label={<Typography variant="body2">{label(k)}{fields.find(f => f.key === k)?.priority ? <Typography component="span" variant="caption" color="text.secondary"> · Priority</Typography> : null}</Typography>} />
                        </ListItem>
                    ))}
                </List>
            </DialogContent>
            <DialogActions>
                {view && onDelete && <Button color="error" disabled={busy} onClick={async () => { setBusy(true); try { await onDelete(); } finally { setBusy(false); } }}>מחיקת התצוגה</Button>}
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                <Button variant="contained" data-testid="emp-view-save" disabled={busy || !name.trim() || !columns.length}
                    onClick={async () => { setBusy(true); try { await onSave({ id: view?.id || newId(), name: name.trim(), columns }, main); } finally { setBusy(false); } }}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};
