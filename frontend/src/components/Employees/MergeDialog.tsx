/**
 * «השוואה ואיחוד» (owner 2026-10-19; backend services/employee_links.py): two or more employees — or an employee and a
 * Priority contact (a «הצעת קישור») — side by side. Every field shows each side's value; an empty one is filled from the
 * other («יושלם»); a differing one is a choice, with its explanation. «איחוד» applies the choices; for a suggestion
 * «לא אותו אדם» rejects it for good. Nothing goes to Priority here: a value chosen against Priority's waits for
 * «שליחה ל-Priority» on «עובדים».
 * Owner 2026-11-27: a filled or differing field may be left empty (where the server allows it — `can_empty`): the side
 * without a value has its own radio next to «(ריק)» (2nd round — no separate «ריק» column); choosing it sends
 * `EMPTY_SIDE`; where it is not allowed (`empty_why`) the radio is disabled with the reason (3rd round). In the import, «לאחד ולהחיל על כל השורות» repeats this row's choices on the other matched rows
 * (bulkChoices.ts `applyPattern`).
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Radio, Table, TableBody, TableCell,
    TableHead, TableRow, Tooltip, Typography,
} from '@mui/material';
import { CallMerge as MergeIcon, PersonOff as NotSameIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type EmpMergeField, type EmpMergePreview } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { EMPTY_SIDE } from './bulkChoices';

export type MergeTarget = { kind: 'suggestion'; id: string } | { kind: 'ids'; ids: string[] }
    /** an Excel row in the import's check step (2026-10-20): the comparison is given, the choice goes back to the wizard */
    | { kind: 'local'; preview: EmpMergePreview; title: string; initial?: Record<string, string>; others?: number };

/** `all`: the same choices for the other matched rows of the file */
export interface LocalChoice { action: 'merge' | 'separate' | 'skip'; choices?: Record<string, string>; all?: boolean }

/** a person picks in a differing field, and in a filled one when it may be left empty */
const choosable = (f: EmpMergeField) => f.state === 'conflict' || (f.state === 'filled' && !!f.can_empty);
const defaults = (r: EmpMergePreview) =>
    Object.fromEntries([...r.fields, ...(r.status ? [r.status] : [])].filter(choosable).map(f => [f.key, f.choice]));

const STATE: Record<string, { label: string; color: 'default' | 'success' | 'warning' }> = {
    same: { label: 'זהה', color: 'default' }, filled: { label: 'יושלם', color: 'success' }, conflict: { label: 'בחירה', color: 'warning' },
};

export const MergeDialog: React.FC<{ companyId: string; target: MergeTarget | null; onClose: () => void; onDone: () => void;
    onChoose?: (c: LocalChoice) => void }> = ({ companyId, target, onClose, onDone, onChoose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [pv, setPv] = useState<EmpMergePreview | null>(null);
    const [error, setError] = useState('');
    const [choices, setChoices] = useState<Record<string, string>>({});
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (!target) return;
        let alive = true;
        const local = (r: EmpMergePreview, initial?: Record<string, string>) => {
            setPv(r); setError('');
            setChoices({ ...defaults(r), ...(initial || {}) });
        };
        if (target.kind === 'local') {
            Promise.resolve().then(() => alive && local(target.preview, target.initial));
            return () => { alive = false; setPv(null); setError(''); };
        }
        const p = target.kind === 'suggestion' ? api.suggestionPreview(companyId, target.id) : api.mergePreview(companyId, target.ids);
        p.then(r => {
            if (!alive) return;
            setPv(r); setError('');
            setChoices(defaults(r));
        }).catch(e => alive && setError(apiErrorText(e, 'ההשוואה נכשלה')));
        return () => { alive = false; setPv(null); setError(''); };
    }, [companyId, target]);
    if (!target) return null;

    const merge = async (all = false) => {
        if (target.kind === 'local') { onChoose?.({ action: 'merge', choices, all }); return; }
        setBusy(true);
        try {
            const r = target.kind === 'suggestion' ? await api.suggestionMerge(companyId, target.id, choices)
                : await api.mergeEmployees(companyId, (target as { ids: string[] }).ids, choices);
            enqueueSnackbar(`אוחד: «${r.name}»${r.proposals.length ? ` · ${r.proposals.length} ערכים שבחרתם יישלחו ל-Priority בלחיצה על «שליחה ל-Priority»` : ''}`,
                { variant: 'success', autoHideDuration: 9000 });
            onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'האיחוד נכשל'), { variant: 'error' }); }
        setBusy(false);
    };
    const notSame = async () => {
        if (target.kind !== 'suggestion') return;
        setBusy(true);
        try {
            const r = await api.suggestionReject(companyId, target.id);
            enqueueSnackbar(r.created ? 'סומן «לא אותו אדם» — איש הקשר מ-Priority נוסף כעובד נפרד' : 'סומן «לא אותו אדם» — ההצעה לא תחזור', { variant: 'success' });
            onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        setBusy(false);
    };
    const anyEmpty = !!pv && pv.fields.some(f => f.can_empty);
    const row = (f: EmpMergeField) => {
        const pick = choosable(f) ? choices[f.key] ?? f.choice : f.choice;
        const empty = pick === EMPTY_SIDE;
        // «ריק» is the radio of the (first) side without a value — one radio for it even when several sides are empty;
        // where the server does not allow it (`empty_why`) the radio is there but disabled, with the reason (owner 2026-11-27)
        const emptySide = f.can_empty || f.empty_why ? pv!.sides.find(s => !f.values.find(x => x.side === s.id)?.value)?.id : undefined;
        return (
            <TableRow key={f.key} sx={{ bgcolor: f.state === 'conflict' ? 'rgba(245, 158, 11, 0.07)' : undefined, verticalAlign: 'top' }}>
                <TableCell sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{f.label}<Box><Chip size="small" label={empty ? 'יישאר ריק' : STATE[f.state].label}
                    color={empty ? 'default' : STATE[f.state].color} variant="outlined" sx={{ height: 18, mt: 0.5 }} /></Box></TableCell>
                {pv!.sides.map(s => {
                    const v = f.values.find(x => x.side === s.id)?.value || '';
                    const isEmpty = !v && s.id === emptySide;
                    const chosen = isEmpty ? empty : pick === s.id;
                    return (
                        <TableCell key={s.id} sx={{ minWidth: 150 }}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                                {choosable(f) && (v || isEmpty) && <Radio size="small" checked={chosen}
                                    onChange={() => setChoices(c => ({ ...c, [f.key]: isEmpty ? EMPTY_SIDE : s.id }))}
                                    inputProps={{ 'aria-label': `${f.label}: ${v || 'ריק'}` }}
                                    data-testid={isEmpty ? `merge-pick-${f.key}-empty` : `merge-pick-${f.key}-${s.id}`} />}
                                {!f.can_empty && f.empty_why && isEmpty && <Tooltip title={f.empty_why}><span>
                                    <Radio size="small" checked={false} disabled inputProps={{ 'aria-label': `${f.label}: ריק — ${f.empty_why}` }}
                                        data-testid={`merge-pick-${f.key}-empty-off`} /></span></Tooltip>}
                                <Typography variant="body2" sx={{ fontWeight: chosen ? 700 : 400, color: v && !empty ? 'text.primary' : 'text.disabled',
                                    textDecoration: empty && v ? 'line-through' : undefined }}><bdi>{v || '(ריק)'}</bdi></Typography>
                            </Box>
                        </TableCell>
                    );
                })}
                <TableCell sx={{ fontSize: 12, color: 'text.secondary', maxWidth: 280 }}>{empty ? 'השדה יישאר ריק.' : f.explain}
                    {!f.can_empty && f.empty_why && emptySide && <Box sx={{ mt: 0.25 }}>{f.empty_why}</Box>}</TableCell>
            </TableRow>
        );
    };
    return (
        <Dialog open onClose={() => !busy && onClose()} maxWidth="lg" fullWidth data-testid="merge-dialog">
            <DialogTitle>{target.kind === 'local' ? target.title : target.kind === 'suggestion' ? 'הצעת קישור — השוואה' : 'איחוד עובדים — השוואה'}</DialogTitle>
            <DialogContent dividers>
                {error && <Alert severity="error">{error}</Alert>}
                {!pv && !error && <Box textAlign="center" py={4}><CircularProgress /></Box>}
                {pv && <>
                    {pv.why && <Alert severity="info" sx={{ mb: 1.5 }}>למה זה נראה כמו אותו אדם: {pv.why}</Alert>}
                    {pv.blocked && <Alert severity="error" sx={{ mb: 1.5 }} data-testid="merge-blocked">{pv.blocked}</Alert>}
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                        שדה ריק בצד אחד יושלם מהצד השני. בשדה שהערכים בו שונים — בחרו איזה ערך להשאיר ({pv.conflicts} בחירות).
                        {anyEmpty && ' כדי שהשדה יישאר ריק — בחרו את הצד שבו כתוב «(ריק)».'}
                    </Typography>
                    <Box sx={{ overflow: 'auto' }}>
                        <Table size="small">
                            <TableHead><TableRow>
                                <TableCell>שדה</TableCell>
                                {pv.sides.map(s => <TableCell key={s.id}><b>{s.label}</b><Typography variant="caption" display="block" color="text.secondary">
                                    {s.name}{s.origin ? ` · מקור: ${s.origin}` : ''}</Typography></TableCell>)}
                                <TableCell>הסבר</TableCell>
                            </TableRow></TableHead>
                            <TableBody>
                                {pv.fields.filter(f => f.state === 'conflict').map(row)}
                                {pv.status && row(pv.status)}
                                {pv.fields.filter(f => f.state !== 'conflict').map(row)}
                            </TableBody>
                        </Table>
                    </Box>
                    {pv.notes.map(n => <Alert key={n} severity="info" sx={{ mt: 1 }}>{n}</Alert>)}
                </>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={busy}>סגירה</Button>
                {target.kind === 'suggestion' && <Button color="inherit" startIcon={<NotSameIcon />} onClick={notSame} disabled={busy || !pv} data-testid="merge-reject">לא אותו אדם</Button>}
                {target.kind === 'local' && <>
                    <Button color="inherit" onClick={() => onChoose?.({ action: 'skip' })} data-testid="merge-local-skip">לדלג על השורה</Button>
                    <Button color="inherit" startIcon={<NotSameIcon />} onClick={() => onChoose?.({ action: 'separate' })} data-testid="merge-local-separate">לא אותו אדם — עובד נפרד</Button>
                </>}
                {target.kind === 'local' && !!target.others && (
                    <Button variant="outlined" startIcon={<MergeIcon />} onClick={() => merge(true)} disabled={busy || !pv || !!pv.blocked}
                        data-testid="merge-local-all">לאחד ולהחיל על כל השורות ({target.others + 1})</Button>
                )}
                <Button variant="contained" startIcon={busy ? <CircularProgress size={14} color="inherit" /> : <MergeIcon />} onClick={() => merge()}
                    disabled={busy || !pv || !!pv.blocked} data-testid="merge-confirm">{target.kind === 'local' ? 'לאחד בייבוא' : 'איחוד'}</Button>
            </DialogActions>
        </Dialog>
    );
};
