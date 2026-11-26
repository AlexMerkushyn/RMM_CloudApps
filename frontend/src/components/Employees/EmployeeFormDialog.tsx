/** Add / edit one employee: the visible fields in the company's order, each with an input of its type. */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel,
    MenuItem, Switch, TextField,
} from '@mui/material';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';
import { useSnackbar } from 'notistack';
import { api, type Employee } from '../../api/client';
import { fieldValue, type EmpField, type EmpSettings } from './employeeFields';

interface Props {
    open: boolean;
    companyId: string;
    settings: EmpSettings;
    employee: Employee | null;      // null = new
    onClose: () => void;
    onSaved: () => void;
}

const toDate = (v: unknown) => {
    if (!v) return null;
    const d = new Date(String(v));
    return isNaN(d.getTime()) ? null : d;
};
const isoDate = (d: Date | null) => (d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` : null);

export const EmployeeFormDialog: React.FC<Props> = ({ open, companyId, settings, employee, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [values, setValues] = useState<Record<string, unknown>>({});
    const [left, setLeft] = useState(false);
    const [leftDate, setLeftDate] = useState<Date | null>(null);
    const [error, setError] = useState('');
    const [saving, setSaving] = useState(false);
    const fields = settings.fields.filter(f => f.visible);
    // «שם מלא» = «שם פרטי» + «שם משפחה» when both are filled (owner 2026-11-26); otherwise it is typed
    const [firstKey, lastKey] = settings.display_name_fields;

    useEffect(() => {
        if (!open) return;
        const v: Record<string, unknown> = {};
        if (employee) for (const f of settings.fields) v[f.key] = fieldValue(employee, f) ?? '';
        setValues(v);
        setLeft(!!employee?.terminated_date);
        setLeftDate(toDate(employee?.terminated_date));
        setError('');
    }, [open, employee, settings.fields]);

    const set = (key: string, v: unknown) => setValues(prev => ({ ...prev, [key]: v }));
    const part = (k?: string) => String((k && values[k]) ?? '').trim();
    const autoName = !!(firstKey && lastKey && part(firstKey) && part(lastKey));
    const missing = fields.filter(f => f.required && f.type !== 'checkbox' && (values[f.key] === undefined || String(values[f.key] ?? '').trim() === ''));

    const save = async () => {
        if (missing.length) { setError(`שדות חובה ריקים: ${missing.map(f => f.label).join(', ')}`); return; }
        const builtin: Record<string, unknown> = {};
        const extra: Record<string, unknown> = {};
        for (const f of fields) {
            const v = values[f.key];
            (f.builtin ? builtin : extra)[f.key] = v === '' ? null : v;
        }
        if (!Object.values(builtin).some(v => v !== null && v !== undefined && v !== '') && !Object.values(extra).some(v => v !== null && v !== undefined && v !== '' && v !== false)) {
            setError('יש למלא לפחות שדה אחד');
            return;
        }
        setSaving(true);
        setError('');
        const payload = { ...builtin, extra_data: extra, terminated_date: left ? (leftDate ?? new Date()).toISOString() : null } as Partial<Employee>;
        try {
            const saved: Employee | null = employee ? await api.updateEmployee(companyId, employee.id, payload) : await api.createEmployee(companyId, payload).then(() => null);
            const waits = saved && Object.values(saved.proposed || {}).some(p => !p.dismissed && p.at && Date.now() - new Date(p.at).getTime() < 60000);
            enqueueSnackbar(waits ? 'נשמר. השינויים בשדות של Priority מסומנים בטבלה וממתינים ל«שליחה ל-Priority»' : employee ? 'העובד עודכן' : 'העובד נוסף',
                { variant: waits ? 'info' : 'success' });
            onSaved();
        } catch (err) {
            const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
            setError(typeof detail === 'string' ? detail : 'שגיאה בשמירה');
        } finally {
            setSaving(false);
        }
    };

    // Priority keeps only N characters of a column (owner 2026-10-19): say it before the value is cut there
    const tooLong = (f: EmpField, v: unknown) => {
        const max = f.priority ? settings.priority_columns?.[f.priority]?.max : null;
        const len = typeof v === 'string' ? v.trim().length : 0;
        return max && len > max ? `ב-Priority נשמרים רק ${max} תווים (כאן ${len}) — הערך ייחתך שם` : undefined;
    };
    const input = (f: EmpField) => {
        const v = values[f.key];
        const common = { label: f.label, required: f.required, fullWidth: true, size: 'small' as const };
        switch (f.type) {
            case 'checkbox':
                return <FormControlLabel control={<Checkbox checked={!!v} onChange={e => set(f.key, e.target.checked)} />} label={f.label} />;
            case 'date':
                return <DatePicker label={f.label} value={toDate(v)} onChange={d => set(f.key, isoDate(d))} format="dd/MM/yyyy"
                    slotProps={{ textField: { fullWidth: true, size: 'small', required: f.required } }} />;
            case 'select':
                return (
                    <TextField select {...common} value={(v as string) ?? ''} onChange={e => set(f.key, e.target.value)}>
                        <MenuItem value=""><em>—</em></MenuItem>
                        {f.options.map(o => <MenuItem key={o} value={o}>{o}</MenuItem>)}
                    </TextField>
                );
            case 'textarea':
                return <TextField {...common} multiline minRows={3} value={(v as string) ?? ''} onChange={e => set(f.key, e.target.value)} />;
            case 'number':
                return <TextField {...common} type="number" value={(v as string) ?? ''} onChange={e => set(f.key, e.target.value === '' ? '' : Number(e.target.value))} inputProps={{ dir: 'ltr' }} />;
            default:
                return <TextField {...common} type={f.type === 'email' ? 'email' : f.type === 'url' ? 'url' : 'text'}
                    onChange={e => set(f.key, e.target.value)}
                    inputProps={['email', 'phone', 'url'].includes(f.type) ? { dir: 'ltr' } : undefined}
                    helperText={f.key === 'full_name' ? (autoName ? 'נבנה אוטומטית: «שם פרטי» + «שם משפחה»' : 'כשממלאים «שם פרטי» ו«שם משפחה» — השם נבנה מהם') : tooLong(f, v)}
                    FormHelperTextProps={tooLong(f, v) ? { sx: { color: 'warning.main' } } : undefined}
                    value={f.key === 'full_name' && autoName ? `${part(firstKey)} ${part(lastKey)}` : (v as string) ?? ''}
                    disabled={f.key === 'full_name' && autoName} />;
        }
    };

    return (
        <Dialog open={open} onClose={onClose} fullWidth maxWidth="md" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700 }}>{employee ? `עריכת עובד · ${employee.full_name}` : 'הוספת עובד'}</DialogTitle>
            <DialogContent dividers>
                {employee?.priority_linked && <Alert severity="info" sx={{ mb: 2 }}>העובד מקושר ל-Priority: מוצגים הערכים של Priority. שינוי בשדה של Priority יסומן בטבלה ויישלח רק בלחיצה על «שליחה ל-Priority».</Alert>}
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2, pt: 0.5 }}>
                    {fields.map(f => (
                        <Box key={f.key} sx={{ gridColumn: f.type === 'textarea' ? '1 / -1' : undefined }}>{input(f)}</Box>
                    ))}
                </Box>
                <Divider sx={{ my: 2 }} />
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
                    <FormControlLabel label="לא פעיל (סיים לעבוד)" control={<Switch color="error" checked={left}
                        onChange={e => { setLeft(e.target.checked); if (e.target.checked && !leftDate) setLeftDate(new Date()); }} />} />
                    {left && <DatePicker label="תאריך עזיבה" value={leftDate} onChange={setLeftDate} format="dd/MM/yyyy" slotProps={{ textField: { size: 'small' } }} />}
                </Box>
                {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
            </DialogContent>
            <DialogActions sx={{ p: 2 }}>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={saving}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};
