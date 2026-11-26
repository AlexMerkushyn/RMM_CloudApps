/**
 * The Excel import with Microsoft 365 (owner 2026-11-26): the template — where each field comes from for every new row — and
 * one row by hand (Excel / Microsoft 365 / ריק for every field, also when one side is empty; or «לא אותו אדם»).
 */
import React from 'react';
import {
    Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, Radio, Table, TableBody,
    TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import type { EmpImportRow, EmpSourceMode, EmpSourceSide } from '../../api/client';
import { DEFAULT_MODE, LINK, MODES, rowChoices, SIDES } from './importSources';
import { M365SourceIcon } from './sourceIcons';

interface TemplateProps {
    keys: string[];
    labels: Record<string, string>;
    template: Record<string, EmpSourceMode>;
    matched: number;
    manual: number;
    busy: boolean;
    onApply: (t: Record<string, EmpSourceMode>) => void;
}

export const M365TemplatePanel: React.FC<TemplateProps> = ({ keys, labels, template, matched, manual, busy, onApply }) => {
    const [draft, setDraft] = React.useState(template);
    React.useEffect(() => setDraft(template), [template]);
    const changed = keys.some(k => (draft[k] || DEFAULT_MODE) !== (template[k] || DEFAULT_MODE));
    return (
        <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1.5, mb: 1.5 }} data-testid="import-m365-template">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                <M365SourceIcon fontSize="small" />
                <Typography variant="subtitle2">Microsoft 365 — מאיפה לקחת כל שדה ({matched} עובדים חדשים הותאמו)</Typography>
                <Box sx={{ flex: 1 }} />
                <Button size="small" variant={changed ? 'contained' : 'outlined'} disabled={busy} onClick={() => onApply(draft)} data-testid="import-m365-apply">
                    להחיל על כל העובדים
                </Button>
            </Box>
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', md: '1fr 1fr 1fr' }, gap: 1 }}>
                {keys.map(k => (
                    <TextField key={k} select size="small" label={labels[k] || k} value={draft[k] || DEFAULT_MODE}
                        onChange={e => setDraft(d => ({ ...d, [k]: e.target.value as EmpSourceMode }))}>
                        {MODES.map(m => <MenuItem key={m.value} value={m.value}>{m.label}</MenuItem>)}
                    </TextField>
                ))}
            </Box>
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
                התבנית חלה על כל העובדים החדשים שהותאמו ל-Microsoft 365 ונשמרת לייבוא הבא של החברה.
                «להחיל על כל העובדים» מבטל גם בחירות ידניות בשורות{manual ? ` (${manual})` : ''}. עובד שהותאם יקושר למשתמש ב-Microsoft 365,
                וערך של Microsoft 365 שלא נבחר לא יחזור בסנכרון.
            </Typography>
        </Box>
    );
};

interface RowProps {
    row: EmpImportRow | null;
    onClose: () => void;
    onSave: (choices: Record<string, string>) => void;
}

export const M365RowDialog: React.FC<RowProps> = ({ row, onClose, onSave }) => {
    const m = row?.m365;
    const [chosen, setChosen] = React.useState<Record<string, EmpSourceSide>>({});
    const [notSame, setNotSame] = React.useState(false);
    // what the template gave (fields not changed by hand) — to keep only real changes as «by hand»
    const [given, setGiven] = React.useState<Record<string, EmpSourceSide>>({});
    React.useEffect(() => {
        if (!m) return;
        setChosen(Object.fromEntries(m.fields.map(f => [f.key, f.choice])));
        setGiven(Object.fromEntries(m.fields.filter(f => !f.manual).map(f => [f.key, f.choice])));
        setNotSame(m.rejected);
    }, [m]);
    if (!row || !m) return null;
    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle sx={{ fontWeight: 700 }}>שורה {row.row}: מאיפה לקחת כל שדה</DialogTitle>
            <DialogContent dividers>
                <Alert severity="info" icon={<M365SourceIcon />} sx={{ mb: 1.5 }}>
                    השורה הותאמה לפי {m.by} למשתמש Microsoft 365 <b><bdi>{m.name}</bdi></b> (<bdi>{m.upn}</bdi>). אפשר לבחור לכל שדה — גם «ריק», גם אם יש ערך.
                </Alert>
                <Table size="small" sx={{ opacity: notSame ? 0.45 : 1 }}>
                    <TableHead>
                        <TableRow>
                            <TableCell>שדה</TableCell>
                            {SIDES.map(s => <TableCell key={s.value} align="center">{s.label}</TableCell>)}
                        </TableRow>
                    </TableHead>
                    <TableBody>
                        {m.fields.map(f => (
                            <TableRow key={f.key} data-testid="m365-field">
                                <TableCell sx={{ fontWeight: 600 }}>{f.label}</TableCell>
                                {SIDES.map(s => {
                                    const value = s.value === 'file' ? f.file : s.value === 'm365' ? f.m365 : '';
                                    return (
                                        <TableCell key={s.value} align="center" sx={{ cursor: notSame ? 'default' : 'pointer' }}
                                            onClick={() => !notSame && setChosen(c => ({ ...c, [f.key]: s.value }))}>
                                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, justifyContent: 'center' }}>
                                                <Radio size="small" checked={chosen[f.key] === s.value} disabled={notSame}
                                                    inputProps={{ 'aria-label': `${f.label}: ${s.label}` }} />
                                                {s.value !== 'none' && <Typography variant="body2" color={value ? 'text.primary' : 'text.disabled'}><bdi>{value || '(ריק)'}</bdi></Typography>}
                                            </Box>
                                        </TableCell>
                                    );
                                })}
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
                <FormControlLabel sx={{ mt: 1 }} control={<Checkbox checked={notSame} onChange={e => setNotSame(e.target.checked)} />}
                    label="לא אותו אדם — לא לקשר ל-Microsoft 365, רק הערכים מהקובץ" />
            </DialogContent>
            <DialogActions sx={{ p: 2 }}>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={() => onSave(rowChoices(given, chosen, notSame))} data-testid="m365-row-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

export { LINK };
