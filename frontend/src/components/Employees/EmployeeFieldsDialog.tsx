/**
 * Field editor of the employee list: order (drag the handle or ↑ / ↓), name, type, shown / in the table /
 * required, options of a select field, new fields, deleting own fields (with their values — the count is shown
 * first), which fields make the employee's name, and the page title. Saved with PUT /employees/settings.
 */
import React, { useMemo, useState } from 'react';
import {
    Alert, Autocomplete, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider,
    FormControlLabel, IconButton, MenuItem, Paper, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, ArrowDownward as DownIcon, ArrowUpward as UpIcon, DeleteOutline as DeleteIcon,
    DragIndicator as DragIcon, Lock as BuiltinIcon, Visibility as ShownIcon, VisibilityOff as HiddenIcon,
} from '@mui/icons-material';
import { DndContext, closestCenter, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { SortableContext, arrayMove, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useSnackbar } from 'notistack';
import { api, type Employee } from '../../api/client';
import { FIELD_TYPES, fieldValue, typeLabel, type EmpField, type EmpSettings, type FieldType } from './employeeFields';

interface Row extends EmpField { uid: string }

let uidSeq = 0;
const toRow = (f: EmpField): Row => ({ ...f, uid: f.key || `new-${++uidSeq}` });

const FieldRow: React.FC<{
    row: Row; index: number; count: number; used: number;
    onChange: (patch: Partial<Row>) => void; onMove: (to: number) => void; onDelete: () => void;
}> = ({ row, index, count, used, onChange, onMove, onDelete }) => {
    const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: row.uid });
    return (
        <Paper ref={setNodeRef} variant="outlined" data-field-row={row.label}
            style={{ transform: CSS.Transform.toString(transform), transition }}
            sx={{ p: 1.25, mb: 1, borderRadius: 2, opacity: row.visible ? 1 : 0.6, boxShadow: isDragging ? 6 : 0,
                bgcolor: isDragging ? 'background.paper' : undefined, position: 'relative', zIndex: isDragging ? 2 : 0 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Box {...attributes} {...listeners} aria-label={`גרירת ${row.label}`} sx={{ cursor: 'grab', color: 'text.disabled', display: 'flex', touchAction: 'none' }}>
                    <DragIcon />
                </Box>
                <Box sx={{ display: 'flex', flexDirection: 'column' }}>
                    <IconButton size="small" sx={{ p: 0.1 }} disabled={index === 0} onClick={() => onMove(index - 1)} aria-label={`הזזת ${row.label} למעלה`}><UpIcon sx={{ fontSize: 16 }} /></IconButton>
                    <IconButton size="small" sx={{ p: 0.1 }} disabled={index === count - 1} onClick={() => onMove(index + 1)} aria-label={`הזזת ${row.label} למטה`}><DownIcon sx={{ fontSize: 16 }} /></IconButton>
                </Box>
                <TextField size="small" label="שם השדה" value={row.label} onChange={e => onChange({ label: e.target.value })}
                    sx={{ flex: 1, minWidth: 170 }} inputProps={{ maxLength: 60 }} error={!row.label.trim()} />
                {row.priority && (
                    <Tooltip title={`מסונכרן עם העמודה ${row.priority} של איש הקשר ב-Priority. אפשר לשנות את השם; הסוג קבוע. כדי להפסיק לסנכרן — ניהול ← סנכרון עובדים ↔ Priority`}>
                        <Chip size="small" color="secondary" variant="outlined" label={`Priority · ${row.priority}`} sx={{ direction: 'ltr' }} />
                    </Tooltip>
                )}
                {row.builtin ? (
                    <Tooltip title="שדה מערכת: אפשר לשנות שם, להסתיר ולהזיז, לא למחוק">
                        <Chip size="small" icon={<BuiltinIcon />} label={typeLabel(row.type)} sx={{ minWidth: 120 }} />
                    </Tooltip>
                ) : (
                    <TextField select size="small" label="סוג" value={row.type} sx={{ width: 150 }} disabled={!!row.priority}
                        onChange={e => onChange({ type: e.target.value as FieldType, options: e.target.value === 'select' ? row.options : [] })}>
                        {FIELD_TYPES.map(t => <MenuItem key={t.value} value={t.value}>{t.label}</MenuItem>)}
                    </TextField>
                )}
                <Tooltip title={row.visible ? 'מוצג (לחצו להסתרה)' : 'מוסתר בטבלה, בטופס ובייצוא'}>
                    <IconButton onClick={() => onChange({ visible: !row.visible })} color={row.visible ? 'primary' : 'default'}
                        aria-label={row.visible ? `הסתרת ${row.label}` : `הצגת ${row.label}`}>
                        {row.visible ? <ShownIcon /> : <HiddenIcon />}
                    </IconButton>
                </Tooltip>
                <FormControlLabel disabled={!row.visible} sx={{ m: 0 }} label={<Typography variant="body2">בטבלה</Typography>}
                    control={<Checkbox size="small" checked={row.in_table && row.visible} onChange={e => onChange({ in_table: e.target.checked })} />} />
                <FormControlLabel disabled={!row.visible || row.type === 'checkbox'} sx={{ m: 0 }} label={<Typography variant="body2">חובה</Typography>}
                    control={<Checkbox size="small" checked={row.required && row.visible} onChange={e => onChange({ required: e.target.checked })} />} />
                {!row.builtin && (
                    <Tooltip title={row.priority ? 'שדה מסונכרן עם Priority — יחזור בסנכרון הבא; כדי להפסיק, כבו את העמודה בניהול ← סנכרון עובדים ↔ Priority'
                        : used ? `מחיקה תמחק גם את הערכים של ${used} עובדים` : 'מחיקת השדה'}>
                        <IconButton color="error" onClick={onDelete} aria-label={`מחיקת ${row.label}`}><DeleteIcon /></IconButton>
                    </Tooltip>
                )}
            </Box>
            {row.type === 'select' && (
                <Autocomplete multiple freeSolo options={[]} value={row.options} sx={{ mt: 1, pr: 6 }}
                    onChange={(_, v) => onChange({ options: Array.from(new Set((v as string[]).map(x => x.trim()).filter(Boolean))) })}
                    renderTags={(v, getTagProps) => v.map((o, i) => <Chip {...getTagProps({ index: i })} key={o} label={o} size="small" />)}
                    renderInput={p => <TextField {...p} size="small" label="אפשרויות" placeholder="הקלידו אפשרות ו-Enter"
                        error={!row.options.length} helperText={!row.options.length ? 'צריך לפחות אפשרות אחת' : undefined} />} />
            )}
        </Paper>
    );
};

interface Props {
    open: boolean;
    companyId: string;
    settings: EmpSettings;
    employees: Employee[];
    onClose: () => void;
    onSaved: (settings: EmpSettings) => void;
}

export const EmployeeFieldsDialog: React.FC<Props> = ({ open, companyId, settings, employees, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<Row[]>(() => settings.fields.map(toRow));
    const [title, setTitle] = useState(settings.page_title);
    const [nameFields, setNameFields] = useState<string[]>(settings.display_name_fields);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    React.useEffect(() => {
        if (open) {
            setRows(settings.fields.map(toRow));
            setTitle(settings.page_title);
            setNameFields(settings.display_name_fields);
            setError('');
        }
    }, [open, settings]);

    const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));
    const used = useMemo(() => {
        const m: Record<string, number> = {};
        for (const f of settings.fields) m[f.key] = employees.filter(e => { const v = fieldValue(e, f); return v !== null && v !== undefined && v !== ''; }).length;
        return m;
    }, [employees, settings.fields]);

    const update = (uid: string, patch: Partial<Row>) => setRows(rs => rs.map(r => (r.uid === uid ? { ...r, ...patch } : r)));
    const onDragEnd = (e: DragEndEvent) => {
        if (!e.over || e.active.id === e.over.id) return;
        setRows(rs => arrayMove(rs, rs.findIndex(r => r.uid === e.active.id), rs.findIndex(r => r.uid === e.over!.id)));
    };
    const addField = () => setRows(rs => [...rs, { key: '', uid: `new-${++uidSeq}`, label: '', type: 'text', builtin: false, visible: true, in_table: true, required: false, options: [] }]);
    const removeField = (row: Row) => {
        const n = used[row.key] || 0;
        if (n && !window.confirm(`למחוק את השדה «${row.label}»?\nהערכים שלו אצל ${n} עובדים יימחקו בשמירה.`)) return;
        setRows(rs => rs.filter(r => r.uid !== row.uid));
        setNameFields(nf => nf.filter(k => k !== row.key));
    };

    const save = async () => {
        setError('');
        setSaving(true);
        try {
            const fields = rows.map(r => {
                const f: Partial<Row> = { ...r, label: r.label.trim() };
                delete f.uid;
                return f as EmpField;
            });
            const res = await api.saveEmployeeSettings(companyId, { ...settings, page_title: title, fields, display_name_fields: nameFields });
            enqueueSnackbar(res.purged_employees ? `ההגדרות נשמרו · נמחקו ערכים אצל ${res.purged_employees} עובדים` : 'הגדרות השדות נשמרו', { variant: 'success' });
            onSaved(res.settings);
        } catch (err) {
            const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
            setError(typeof detail === 'string' ? detail : 'שגיאה בשמירת ההגדרות');
        } finally {
            setSaving(false);
        }
    };

    const nameOptions = rows.filter(r => r.key && r.visible && ['text', 'email', 'number', 'select'].includes(r.type));
    return (
        <Dialog open={open} onClose={onClose} fullWidth maxWidth="md" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700 }}>שדות העובדים</DialogTitle>
            <DialogContent dividers>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    הסדר כאן הוא סדר העמודות בטבלה, בטופס, בייצוא ובתבנית הייבוא. גררו את <DragIcon sx={{ fontSize: 16, verticalAlign: 'middle' }} /> או השתמשו בחצים כדי להזיז.
                </Typography>
                <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                    <SortableContext items={rows.map(r => r.uid)} strategy={verticalListSortingStrategy}>
                        {rows.map((r, i) => (
                            <FieldRow key={r.uid} row={r} index={i} count={rows.length} used={used[r.key] || 0}
                                onChange={p => update(r.uid, p)} onDelete={() => removeField(r)}
                                onMove={to => setRows(rs => arrayMove(rs, i, to))} />
                        ))}
                    </SortableContext>
                </DndContext>
                <Button startIcon={<AddIcon />} variant="outlined" onClick={addField} sx={{ mt: 0.5 }}>הוספת שדה</Button>

                <Divider sx={{ my: 2.5 }} />
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2 }}>
                    <Autocomplete multiple options={nameOptions.map(r => r.key)} value={nameFields.filter(k => rows.some(r => r.key === k))}
                        getOptionLabel={k => rows.find(r => r.key === k)?.label || k}
                        onChange={(_, v) => setNameFields(v)}
                        renderInput={p => <TextField {...p} size="small" label="שם העובד מורכב מ…"
                            helperText="למשל «שם פרטי» + «שם משפחה». השם משמש לחיפוש, למיון ולזיהוי עובדים קיימים בייבוא" />} />
                    <TextField size="small" label="כותרת הדף" value={title} onChange={e => setTitle(e.target.value)} placeholder="ניהול עובדים" inputProps={{ maxLength: 60 }} />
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
