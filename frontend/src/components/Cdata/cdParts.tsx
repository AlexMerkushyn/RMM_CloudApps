/**
 * Small parts of the C-Data screens: a button / icon / card with its hover explanation, chips, a key–value table and the
 * input of one C-Data form field (GetFieldsForService, custom actions, renew / upgrade forms — DisplayTemplate decides).
 */
import React from 'react';
import {
    Box, Button, type ButtonProps, Card, CardContent, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, MenuItem,
    Table, TableBody, TableCell, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { InfoOutlined as InfoIcon } from '@mui/icons-material';
import type { CdChange, CdField, CdSub } from '../../types/cdata';
import {
    CHANGE_EVENT, CHANGE_FIELD, CHANGE_SOURCE, END_ACTION, KIND, KIND_HELP, type SimpleField, changeValue, daysTo, day, dt, fieldError, fieldKey, fieldOptions,
    isReadOnly, isRequired, show, stateOf,
} from './cdUtil';

/** a hover explanation that also works on a disabled control */
export const Tip: React.FC<{ title: React.ReactNode; children: React.ReactElement; placement?: 'top' | 'bottom' | 'left' | 'right' }> = ({ title, children, placement }) => (
    <Tooltip title={title} arrow placement={placement} enterDelay={250}><span style={{ display: 'inline-flex' }}>{children}</span></Tooltip>
);

export const TipButton: React.FC<ButtonProps & { help: React.ReactNode }> = ({ help, ...props }) => <Tip title={help}><Button {...props} /></Tip>;

export const Help: React.FC<{ text: React.ReactNode; size?: number }> = ({ text, size = 16 }) => (
    <Tooltip title={text} arrow enterDelay={150}>
        <IconButton size="small" sx={{ p: 0.25, color: 'text.secondary' }} aria-label="הסבר" tabIndex={-1}><InfoIcon sx={{ fontSize: size }} /></IconButton>
    </Tooltip>
);

export const Stat: React.FC<{ label: string; value: React.ReactNode; help: string; tone?: string; sub?: React.ReactNode; onClick?: () => void; testid?: string }> = (
    { label, value, help, tone, sub, onClick, testid }) => (
    <Tooltip title={help} arrow enterDelay={250}>
        <Card variant="outlined" sx={{ borderRadius: 3, cursor: onClick ? 'pointer' : 'default', '&:hover': onClick ? { borderColor: 'primary.main' } : undefined }}
            onClick={onClick} data-testid={testid}>
            <CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
                <Typography variant="caption" color="text.secondary">{label}</Typography>
                <Typography variant="h5" fontWeight={700} color={tone} dir="ltr" sx={{ textAlign: 'start' }}>{value}</Typography>
                {sub && <Typography variant="caption" color="text.secondary" display="block">{sub}</Typography>}
            </CardContent>
        </Card>
    </Tooltip>
);

export const StateChip: React.FC<{ state?: string | null; provisioning?: string | null; error?: string | null }> = ({ state, provisioning, error }) => {
    const s = stateOf(state);
    const failed = provisioning && !['Completed', 'Provisioned', ''].includes(provisioning);
    return <Box sx={{ display: 'inline-flex', gap: 0.5 }}>
        <Tooltip title={`המצב ב-C-Data: ${state || '—'}`} arrow><Chip size="small" label={s.label} color={s.color} variant={state === 'Active' ? 'filled' : 'outlined'} /></Tooltip>
        {failed && <Tooltip title={`אספקה: ${provisioning}${error ? ` — ${error}` : ''}`} arrow><Chip size="small" color="error" variant="outlined" label="אספקה נכשלה" /></Tooltip>}
    </Box>;
};

export const KindChip: React.FC<{ kind: CdSub['kind'] }> = ({ kind }) => (
    <Tooltip title={KIND_HELP[kind]} arrow><Chip size="small" variant="outlined" label={KIND[kind]} color={kind === 'tenant' ? 'secondary' : 'default'} /></Tooltip>
);

/** the end of the NCE term: red ≤ 7 days, orange ≤ 30, with what happens then; a monthly (P1M) one that renews is neutral —
 *  it «ends» every month and can be changed every month */
export const EndChip: React.FC<{ s: Pick<CdSub, 'contract_end' | 'end_action'> & { billing_type?: string | null } }> = ({ s }) => {
    const d = daysTo(s.contract_end);
    if (d === null) return <Typography variant="body2" color="text.secondary">—</Typography>;
    const monthly = (s.billing_type || '').endsWith('P1M') && s.end_action !== 'Terminate';
    const color = d < 0 || monthly ? 'default' : d <= 7 ? 'error' : d <= 30 ? 'warning' : 'default';
    return <Tooltip arrow title={`סוף תקופת ההתחייבות: ${day(s.contract_end)} — ${END_ACTION[s.end_action || ''] || 'לא ידוע מה יקרה'}${monthly ? ' (התחייבות חודשית — מתחדש כל חודש)' : ''}`}>
        <Chip size="small" color={color} variant={color === 'default' ? 'outlined' : 'filled'}
            label={`${day(s.contract_end)}${d >= 0 && d <= 60 ? ` · ${d} ימים` : ''}${s.end_action === 'Terminate' ? ' · לא יתחדש' : ''}`} />
    </Tooltip>;
};

export const KV: React.FC<{ rows: [string, React.ReactNode, string?][] }> = ({ rows }) => (
    <Table size="small"><TableBody>
        {rows.map(([k, v, help]) => (
            <TableRow key={k}>
                <TableCell sx={{ width: 200, color: 'text.secondary', py: 0.5, border: 0, verticalAlign: 'top' }}>
                    <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25 }}>{k}{help && <Help text={help} size={14} />}</Box>
                </TableCell>
                <TableCell sx={{ py: 0.5, border: 0, wordBreak: 'break-word' }}>{v === null || v === undefined || v === '' ? '—' : v}</TableCell>
            </TableRow>
        ))}
    </TableBody></Table>
);

/** every key of a C-Data object, for «כל השדות» */
export const AllFields: React.FC<{ data: Record<string, unknown> }> = ({ data }) => (
    <KV rows={Object.entries(data || {}).filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length))
        .map(([k, v]) => [k, <bdi dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{show(v)}</bdi>] as [string, React.ReactNode])} />
);

/* ---------- a C-Data form field ---------- */

export const CdFieldInput: React.FC<{
    f: CdField; value: unknown; onChange: (v: unknown) => void; remote?: { DisplayName?: string; Value: unknown; Hint?: string }[]; onLoadRemote?: () => void;
    loading?: boolean; disabled?: boolean;
}> = ({ f, value, onChange, remote, onLoadRemote, loading, disabled }) => {
    const label = `${f.DisplayName || fieldKey(f.Name)}${isRequired(f) ? ' *' : ''}`;
    const hint = (f.Hint || '').trim();
    const err = fieldError(f, value);
    const help = <Box>{hint && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }} dir="auto">{hint}</Typography>}
        <Typography variant="caption" sx={{ opacity: 0.8 }} dir="ltr">{f.Name}{f.Type ? ` · ${f.Type}` : ''}</Typography></Box>;
    if (isReadOnly(f) && (f.DisplayTemplate === 'TextArea' || !value)) {
        return value ? <Box sx={{ gridColumn: '1 / -1', p: 1.5, borderRadius: 2, bgcolor: 'action.hover' }}>
            <Typography variant="caption" color="text.secondary">{f.DisplayName}</Typography>
            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }} dir="auto">{String(value).replace(/\*\*/g, '')}</Typography>
        </Box> : null;
    }
    if (f.DisplayTemplate === 'Checkbox' || f.Type === 'boolean') {
        return <Tip title={help}><FormControlLabel disabled={disabled || isReadOnly(f)} label={label}
            control={<Checkbox checked={!!value} onChange={e => onChange(e.target.checked)} />} /></Tip>;
    }
    const opts = remote || fieldOptions(f);
    const end = f.IsRemoteDatasource && onLoadRemote
        ? <Button size="small" onClick={onLoadRemote} disabled={loading || disabled} sx={{ whiteSpace: 'nowrap', minWidth: 0 }}>{loading ? '…' : 'טעינת ערכים'}</Button> : undefined;
    if (opts.length || f.DisplayTemplate === 'Combobox') {
        return <Tip title={help}><TextField select size="small" fullWidth label={label} value={value ?? ''} disabled={disabled || isReadOnly(f)}
            onChange={e => onChange(e.target.value)} error={!!err} helperText={err || (f.DisplayValue && !opts.length ? f.DisplayValue : ' ')}
            InputProps={{ endAdornment: end }} SelectProps={{ MenuProps: { PaperProps: { sx: { maxHeight: 360 } } } }}>
            {!isRequired(f) && <MenuItem value=""><em>—</em></MenuItem>}
            {opts.map(o => <MenuItem key={String(o.Value)} value={String(o.Value)}>
                <Tooltip title={o.Hint || ''} placement="left" arrow><span dir="auto">{o.DisplayName || String(o.Value)}</span></Tooltip></MenuItem>)}
            {value !== '' && value !== undefined && !opts.some(o => String(o.Value) === String(value)) && <MenuItem value={String(value)}>{String(value)}</MenuItem>}
        </TextField></Tip>;
    }
    if (f.IsList) {
        const list = Array.isArray(value) ? value.map(String) : [];
        return <Tip title={help}><TextField size="small" fullWidth label={label} value={list.join(', ')} disabled={disabled || isReadOnly(f)} error={!!err}
            helperText={err || 'כמה ערכים — מופרדים בפסיקים'} onChange={e => onChange(e.target.value.split(',').map(x => x.trim()).filter(Boolean))}
            InputProps={{ endAdornment: end }} /></Tip>;
    }
    const numeric = f.DisplayTemplate === 'Numeric' || /^int|decimal|double/.test(f.Type || '');
    return <Tip title={help}><TextField size="small" fullWidth label={label} value={value ?? ''} disabled={disabled || isReadOnly(f)}
        type={numeric ? 'number' : 'text'} multiline={f.DisplayTemplate === 'TextArea'} minRows={f.DisplayTemplate === 'TextArea' ? 2 : undefined}
        onChange={e => onChange(numeric ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value)} error={!!err}
        helperText={err || (f.DisplayTemplate === 'SIPControl' && f.EnumMembers?.length ? `.${String(f.EnumMembers[0].Value)}` : ' ')}
        inputProps={{ dir: 'auto', min: f.MinValue, max: f.MaxValue }} InputProps={{ endAdornment: end }} /></Tip>;
};

/* ---------- a plain form of our own keys (customer / reseller / department / user cards) ---------- */

/** `onlyChanged`: hands over only what differs from `initial` (an update lays it over the full card on the server) */
export const SimpleFormDialog: React.FC<{
    open: boolean; title: string; help?: string; fields: SimpleField[]; initial?: Record<string, unknown>; onClose: () => void;
    onSubmit: (v: Record<string, unknown>) => void; onlyChanged?: boolean; submitLabel?: string;
}> = ({ open, title, help, fields, initial = {}, onClose, onSubmit, onlyChanged, submitLabel = 'המשך לאישור' }) => {
    const [v, setV] = React.useState<Record<string, unknown>>({});
    React.useEffect(() => {
        if (open) setV(Object.fromEntries(fields.map(f => [f.key, f.type === 'bool' ? !!initial[f.key] : Array.isArray(initial[f.key]) ? (initial[f.key] as unknown[]).join(', ') : initial[f.key] ?? ''])));
    }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
    const missing = fields.filter(f => f.required && !String(v[f.key] ?? '').trim()).length;
    const out = () => {
        const r: Record<string, unknown> = {};
        for (const f of fields) {
            const val = f.type === 'number' && v[f.key] !== '' ? Number(v[f.key]) : typeof v[f.key] === 'string' ? (v[f.key] as string).trim() : v[f.key];
            const was = Array.isArray(initial[f.key]) ? (initial[f.key] as unknown[]).join(', ') : initial[f.key] ?? (f.type === 'bool' ? false : '');
            if (!onlyChanged || String(val) !== String(was)) r[f.key] = val;
        }
        return r;
    };
    const changes = Object.keys(out()).length;
    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth data-testid="cd-simple-form">
            <DialogTitle>{title}</DialogTitle>
            <DialogContent dividers>
                {help && <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{help}</Typography>}
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    {fields.map(f => f.type === 'bool'
                        ? <Tip key={f.key} title={f.help || ''}><FormControlLabel label={f.label} control={<Checkbox checked={!!v[f.key]} onChange={e => setV({ ...v, [f.key]: e.target.checked })} />} /></Tip>
                        : <Tip key={f.key} title={f.help || ''}><TextField size="small" fullWidth label={`${f.label}${f.required ? ' *' : ''}`} value={v[f.key] ?? ''}
                            type={f.type === 'number' ? 'number' : f.type === 'email' ? 'email' : 'text'} sx={f.wide ? { gridColumn: '1 / -1' } : undefined}
                            onChange={e => setV({ ...v, [f.key]: e.target.value })} inputProps={{ dir: f.ltr ? 'ltr' : 'auto', maxLength: 255, 'data-testid': `cd-f-${f.key}` }} /></Tip>)}
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={missing > 0 || (onlyChanged && !changes)} onClick={() => onSubmit(out())}>{submitLabel}</Button>
            </DialogActions>
        </Dialog>
    );
};

/* ---------- the change history (services/cdata/changes.py) ---------- */

export const SourceChip: React.FC<{ c: Pick<CdChange, 'source' | 'reviewed_at' | 'reviewed_by' | 'review_note'> }> = ({ c }) => {
    const src = CHANGE_SOURCE[c.source] || CHANGE_SOURCE.auto;
    const reviewed = c.source === 'outside' && c.reviewed_at;
    return <Tooltip arrow title={<>{src.help}{reviewed && <><br />נבדק ע״י {c.reviewed_by} · {dt(c.reviewed_at)}{c.review_note ? ` · ${c.review_note}` : ''}</>}</>}>
        <Chip size="small" label={reviewed ? `${src.label} · נבדק` : src.label} color={reviewed ? 'default' : src.color} variant={reviewed || c.source === 'auto' ? 'outlined' : 'filled'} />
    </Tooltip>;
};

/** «כמות 3 → 5», one per field; a new / removed row says so first */
export const ChangeDiff: React.FC<{ c: CdChange }> = ({ c }) => (
    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }}>
        {c.event !== 'changed' && <Chip size="small" variant="outlined" label={`${c.entity === 'subscription' ? 'מנוי' : 'לקוח'} ${CHANGE_EVENT[c.event]}`} />}
        {c.changes.filter(i => c.event === 'changed' || i.old !== null || i.new !== null).map(i => (
            <Typography key={i.field} variant="body2" component="span" sx={{ whiteSpace: 'nowrap' }} title={CHANGE_SOURCE[i.how]?.label}>
                <b>{CHANGE_FIELD[i.field] || i.field}:</b>{' '}
                {c.event === 'changed' || i.old !== null ? <><bdi>{changeValue(i.field, i.old)}</bdi> ← </> : null}<bdi>{changeValue(i.field, i.new)}</bdi>
            </Typography>
        ))}
    </Box>
);

/** the short history of one subscription / customer (the drawers) */
export const ChangeRows: React.FC<{ rows: CdChange[]; empty: string }> = ({ rows, empty }) => (
    <>
        {!rows.length && <Typography variant="body2" color="text.secondary">{empty}</Typography>}
        {rows.map(c => <Box key={c.id} sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 0.75, flexWrap: 'wrap' }} data-testid="cd-change-row">
            <SourceChip c={c} />
            <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{dt(c.at)}</Typography>
            {c.entity === 'subscription' && c.name && <Typography variant="body2" dir="auto" color="text.secondary">{c.name} ·</Typography>}
            <ChangeDiff c={c} />
        </Box>)}
    </>
);
