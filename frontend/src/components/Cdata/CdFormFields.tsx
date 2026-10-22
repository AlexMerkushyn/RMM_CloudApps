/**
 * A C-Data form (the fields C-Data itself describes: purchase, custom actions, renew, upgrade) — hidden fields skipped,
 * read-only ones shown as text, values the field takes from Microsoft loaded on «טעינת ערכים» (remote enums).
 * `CdFormDialog` puts one in a dialog and hands the values to the operation dialog.
 */
import React, { useState } from 'react';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import type { CdField } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { formErrors, isHidden, sendValues, startValues } from './cdUtil';
import { CdFieldInput } from './cdParts';

type Opt = { DisplayName?: string; Value: unknown; Hint?: string };
export type LoadRemote = (f: CdField) => Promise<Opt[]>;

export const CdFormFields: React.FC<{ fields: CdField[]; values: Record<string, unknown>; onChange: (name: string, v: unknown) => void; loadRemote?: LoadRemote; disabled?: boolean }> = (
    { fields, values, onChange, loadRemote, disabled }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [remote, setRemote] = useState<Record<string, Opt[]>>({});
    const [loading, setLoading] = useState('');
    const load = async (f: CdField) => {
        if (!loadRemote) return;
        setLoading(f.Name);
        try { setRemote(r => ({ ...r, [f.Name]: [] })); const opts = await loadRemote(f); setRemote(r => ({ ...r, [f.Name]: opts || [] })); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'C-Data לא החזירה ערכים לשדה'), { variant: 'error' }); } finally { setLoading(''); }
    };
    const shown = fields.filter(f => !isHidden(f));
    if (!shown.length) return <Typography variant="body2" color="text.secondary">אין שדות למלא.</Typography>;
    return (
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, alignItems: 'start' }} data-testid="cd-form">
            {shown.map(f => <CdFieldInput key={f.Name} f={f} value={values[f.Name]} onChange={v => onChange(f.Name, v)} disabled={disabled}
                remote={remote[f.Name]?.length ? remote[f.Name] : undefined} loading={loading === f.Name} onLoadRemote={loadRemote ? () => load(f) : undefined} />)}
        </Box>
    );
};

export const CdFormDialog: React.FC<{
    open: boolean; title: string; help?: string; fields: CdField[]; loadRemote?: LoadRemote; onClose: () => void; onSubmit: (values: Record<string, unknown>) => void;
    submitLabel?: string; extra?: React.ReactNode;
}> = ({ open, title, help, fields, loadRemote, onClose, onSubmit, submitLabel = 'המשך לאישור', extra }) => {
    // mounted per form (the callers render it only while open), so the start values are read once
    const [values, setValues] = useState<Record<string, unknown>>(() => startValues(fields));
    const errors = formErrors(fields, values);
    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth data-testid="cd-form-dialog">
            <DialogTitle>{title}</DialogTitle>
            <DialogContent dividers>
                {help && <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{help}</Typography>}
                <CdFormFields fields={fields} values={values} onChange={(k, v) => setValues(s => ({ ...s, [k]: v }))} loadRemote={loadRemote} />
                {extra}
                {errors > 0 && <Alert severity="warning" sx={{ mt: 1.5 }}>{errors} שדות דורשים תיקון</Alert>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={errors > 0} onClick={() => onSubmit(sendValues(fields, values))}>{submitLabel}</Button>
            </DialogActions>
        </Dialog>
    );
};
