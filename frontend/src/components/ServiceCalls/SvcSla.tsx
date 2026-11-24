/**
 * «קריאות שירות» — SLA and service agreements (CONCEPT.md §11, stage 3a).
 * SlaChip — the queue; SlaPanel — the card (targets, due, «השעון עצר», breaches and «הסבר חריגה»); TermsEditor — the terms of
 * an agreement / a plan / a default policy; SvcSlaPanel — «ניהול» → the module's «SLA» tab (level map, first-response formula,
 * warning thresholds, the default and VIP policies); SvcAgreementsPanel — the agreements and plans (service_calls.agreements).
 * Everything is computed by the server (services/service_calls/sla.py); the screen only shows it.
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, LinearProgress, MenuItem,
    Paper, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography, Autocomplete,
} from '@mui/material';
import { Add as AddIcon, PauseCircleOutline as PauseIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { FileList, UploadButton } from './SvcFiles';
import { AGREEMENT_ACCEPT } from './svcFileTypes';
import type {
    SvcAgreementIn, SvcAgreementRow, SvcAgreements, SvcAgreementVersion, SvcPlanRow, SvcSettings, SvcSlaBrief, SvcSlaLevel, SvcSlaTarget,
    SvcTerms, SvcTicketCard,
} from '../../types/serviceCalls';

const LEVELS: SvcSlaLevel[] = ['critical', 'high', 'normal', 'low'];
const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');
const fmtMin = (m: number | null | undefined) => {
    if (m == null) return '—';
    if (m < 60) return `${m} דק׳`;
    const h = Math.floor(m / 60), r = m % 60;
    return r ? `${h}:${String(r).padStart(2, '0')} ש׳` : `${h} ש׳`;
};
const toHours = (m: number | null) => (m == null ? '' : String(Math.round((m / 60) * 100) / 100));
const fromHours = (v: string): number | null => {
    const n = Number(v.replace(',', '.'));
    return v.trim() === '' || !Number.isFinite(n) || n <= 0 ? null : Math.max(1, Math.round(n * 60));
};
const intOrNull = (v: string): number | null => (v.trim() === '' || !Number(v) ? null : Math.round(Number(v)));

const EMPTY_TERMS: SvcTerms = {
    hours: 'calendar', targets: { critical: { response_min: null, resolve_min: null }, high: { response_min: null, resolve_min: null },
        normal: { response_min: null, resolve_min: null }, low: { response_min: null, resolve_min: null } },
    visit_days: null, lab_days: null, stops: ['customer', 'part', 'agreed_date', 'quote'], bank_hours: null, bank_period: 'month', services: '', lab_stop_parts: true,
};

/** the queue: the worst open target */
/** The SLA of a row: a dot + text — green on time, amber at risk (80%+), red breached (redesign 2026-11-22). */
const SlaDot: React.FC<{ color: string; text: string; title?: string; icon?: React.ReactNode }> = ({ color, text, title, icon }) => (
    <Tooltip describeChild title={title || ''}>
        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, fontSize: 12.5, fontWeight: 500, color, whiteSpace: 'nowrap' }} data-testid="svc-sla-chip">
            {icon || <Box component="span" sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: color, flexShrink: 0 }} />}{text}
        </Box>
    </Tooltip>
);

/** «-0:35» / «3:30» — the time past / left to the target (the queue's compact column, owner 2026-11-24) */
/** the time left to a target, from now (read when the row is drawn — the queue redraws every 30 s) */
const leftOf = (iso: string) => new Date(iso).getTime() - Date.now();
const hmLeft = (ms: number) => { const m = Math.round(Math.abs(ms) / 60000); return `${ms < 0 ? '-' : ''}${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`; };

export const SlaChip: React.FC<{ sla: SvcSlaBrief | null; compact?: boolean }> = ({ sla, compact }) => {
    if (!sla || (sla.pct == null && !sla.breached)) return null;
    const until = sla.due_at ? ` · עד ${dt(sla.due_at)}` : '';
    const left = sla.due_at ? leftOf(sla.due_at) : null;
    if (sla.open_breach) return <SlaDot color="#D32F2F" text={compact && left != null ? hmLeft(Math.min(left, 0)) : 'חריגה'} title="חריגה מ-SLA — הקריאה עברה את יעד הזמן שלה (תגובה ראשונה או פתרון)" />;
    if (sla.paused) return <SlaDot color="#546E7A" text={compact ? 'עצר' : `${sla.pct ?? 0}% · עצר`} title={`השעון של ה-SLA עצר — הקריאה ממתינה (או בהצעת מחיר) מסיבה שההסכם לא סופר; ${sla.pct ?? 0}% מהזמן ליעד כבר עבר`} icon={compact ? undefined : <PauseIcon sx={{ fontSize: 14 }} />} />;
    if (sla.pct == null) return sla.breached ? <SlaDot color="#D32F2F" text={compact ? 'איחור' : 'עמד באיחור'} title="היעד של ה-SLA הושג, אבל אחרי המועד" /> : null;
    const risk = sla.pct >= 80;
    return <SlaDot color={risk ? '#B26A00' : '#00733A'} text={compact ? (left != null ? hmLeft(left) : `${sla.pct}%`) : risk ? `בסיכון · ${sla.pct}%` : `${sla.pct}%`}
        title={risk ? `בסיכון — עבר ${sla.pct}% מהזמן ליעד ה-SLA הקרוב${until}` : `בזמן — עבר ${sla.pct}% מהזמן ליעד ה-SLA הקרוב${until}`} />;
};

const TargetRow: React.FC<{ label: string; st: SvcSlaTarget }> = ({ label, st }) => {
    const color = st.breached ? 'error' : st.pct >= 80 ? 'warning' : 'primary';
    const goal = st.unit === 'min' ? fmtMin(st.target) : `${st.target} ימי עבודה`;
    return (
        <Box sx={{ mb: 1 }}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography variant="body2" fontWeight={600} sx={{ minWidth: 110 }}>{label}</Typography>
                <Typography variant="caption" color="text.secondary">יעד {goal}</Typography>
                <Box sx={{ flex: 1 }} />
                {st.met_at ? <Chip size="small" color={st.breached ? 'error' : 'success'} variant="outlined" label={st.breached ? `עמד באיחור · ${dt(st.met_at)}` : `עמד · ${dt(st.met_at)}`} />
                    : st.final ? <Chip size="small" color={st.breached ? 'error' : 'default'} variant="outlined" label={st.breached ? 'לא עמד' : 'נסגרה'} />
                        : st.paused ? <Chip size="small" variant="outlined" icon={<PauseIcon />} label="השעון עצר" />
                            : st.breached ? <Chip size="small" color="error" label="חריגה" />
                                : <Typography variant="caption">{st.due_at ? `עד ${dt(st.due_at)}` : ''}</Typography>}
            </Box>
            <LinearProgress variant="determinate" value={Math.min(st.pct, 100)} color={color} sx={{ height: 6, borderRadius: 3, mt: 0.5 }} aria-label={`${label} ${st.pct}%`} />
            <Typography variant="caption" color="text.secondary">{st.pct}%{st.unit === 'min' && st.elapsed != null ? ` · ${fmtMin(st.elapsed)} מתוך ${fmtMin(st.target)}` : ''}</Typography>
        </Box>
    );
};

/** The compact SLA of the side panel (redesign 2026-11-22): each target as a label, what is left and a 5px bar, side by side. */
export const SlaBars: React.FC<{ t: SvcTicketCard }> = ({ t }) => {
    const s = t.sla_card;
    if (!s) return null;
    const rows = Object.entries(s.status).filter((e): e is [string, SvcSlaTarget] => typeof e[1] === 'object' && e[1] !== null);
    if (!rows.length) return null;
    return (
        <Box sx={{ display: 'grid', gridTemplateColumns: `repeat(${Math.min(rows.length, 3)}, 1fr)`, gap: 1.5, mb: 1.5 }} data-testid="svc-sla-bars">
            {rows.map(([k, st]) => {
                const color = st.breached ? '#D32F2F' : st.pct >= 80 ? '#FFB300' : '#00A8E8';
                const text = st.met_at ? (st.breached ? 'עמד באיחור' : 'עמד') : st.final ? (st.breached ? 'לא עמד' : 'נסגרה') : st.paused ? 'השעון עצר'
                    : st.breached ? 'חריגה' : st.due_at ? `עד ${dt(st.due_at)}` : `${st.pct}%`;
                return (
                    <Tooltip describeChild key={k} title={`יעד ה-SLA «${s.labels[k] || k}»: ${text} — עבר ${st.pct}% מהזמן ליעד${st.unit === 'min' && st.elapsed != null && st.target != null ? ` (${fmtMin(st.elapsed)} מתוך ${fmtMin(st.target)})` : ''}. כחול — בזמן, כתום — בסיכון, אדום — חריגה`}>
                        <Box sx={{ minWidth: 0 }}>
                            <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'baseline' }}>
                                <Typography noWrap sx={{ fontSize: 12, color: '#78909C', flexShrink: 0 }}>{s.labels[k] || k}</Typography>
                                <Typography noWrap sx={{ fontSize: 12.5, fontWeight: 500, color: st.breached ? '#D32F2F' : st.pct >= 80 && !st.met_at ? '#B26A00' : 'text.primary' }}>{text}</Typography>
                            </Box>
                            <Box sx={{ height: 5, borderRadius: 3, bgcolor: '#EEF4F8', mt: 0.5, overflow: 'hidden' }}>
                                <Box sx={{ height: '100%', width: `${Math.min(st.pct, 100)}%`, bgcolor: color }} />
                            </Box>
                        </Box>
                    </Tooltip>
                );
            })}
        </Box>
    );
};

/** the card: the ticket's own terms (taken when it arrived), the targets, the breaches */
export const SlaPanel: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [explain, setExplain] = useState<{ id: number; label: string } | null>(null);
    const [text, setText] = useState('');
    const s = t.sla_card;
    if (!s) return null;
    const rows = Object.entries(s.status).filter((e): e is [string, SvcSlaTarget] => typeof e[1] === 'object' && e[1] !== null);
    const src = s.snapshot.source === 'agreement' ? `הסכם: ${s.snapshot.name}${s.snapshot.version ? ` (גרסה ${s.snapshot.version})` : ''}` : s.snapshot.name;
    return (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: 2 }} data-testid="svc-sla">
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: rows.length ? 1 : 0 }}>
                <Typography variant="subtitle2" fontWeight={700}>SLA</Typography>
                <Tooltip describeChild title="מאיפה היעדים של הקריאה — הסכם השירות של החברה (וגרסתו) או המדיניות; נקבעים פעם אחת כשהקריאה נקלטת"><Chip size="small" variant="outlined" label={src} /></Tooltip>
                <Tooltip describeChild title="רמת הדחיפות של הקריאה (מהשדה PRIORITY ב-Priority) — לכל רמה יעדים משלה"><Chip size="small" variant="outlined" label={`דחיפות: ${s.snapshot.level_label}`} /></Tooltip>
                {s.snapshot.hours === '24x7' && <Tooltip describeChild title="השעון של היעדים נספר 24/7, לא רק בשעות העבודה"><Chip size="small" variant="outlined" label="24/7" /></Tooltip>}
            </Box>
            {rows.length === 0 && <Typography variant="body2" color="text.secondary">אין יעד</Typography>}
            {rows.map(([k, st]) => <TargetRow key={k} label={s.labels[k] || k} st={st} />)}
            {s.snapshot.stop_labels.length > 0 && rows.length > 0 && (
                <Typography variant="caption" color="text.secondary" display="block">השעון עוצר: {s.snapshot.stop_labels.join(', ')}</Typography>
            )}
            {s.breaches.map(b => (
                <Alert key={b.id} severity={b.explanation ? 'info' : 'error'} sx={{ mt: 1 }} data-testid="svc-sla-breach"
                    action={!b.explanation && t.can_explain ? <Tooltip describeChild title="הסבר חריגה — כותבים למה היעד לא נשמר; ההסבר מופיע בדוחות, והחריגה עצמה לא נמחקת"><Button size="small" color="inherit" onClick={() => { setText(''); setExplain({ id: b.id, label: b.label }); }} data-testid="svc-sla-explain">הסבר חריגה</Button></Tooltip> : undefined}>
                    חריגה מ«{b.label}» · {dt(b.at)}{b.data.state_label ? ` · המצב אז: ${String(b.data.state_label)}` : ''}
                    {b.explanation && <Typography variant="body2" sx={{ mt: 0.5 }}>הסבר: {b.explanation} <Typography component="span" variant="caption" color="text.secondary">({b.explained_by})</Typography></Typography>}
                </Alert>
            ))}
            <Dialog open={!!explain} onClose={() => setExplain(null)} maxWidth="sm" fullWidth>
                <DialogTitle>הסבר חריגה — {explain?.label}</DialogTitle>
                <DialogContent sx={{ pt: '8px !important' }}>
                    <TextField autoFocus fullWidth multiline minRows={3} label="למה היעד לא נשמר" value={text} onChange={e => setText(e.target.value)} inputProps={{ maxLength: 2000 }} />
                    <Typography variant="caption" color="text.secondary">ההסבר מופיע בדוחות. החריגה עצמה לא נמחקת.</Typography>
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setExplain(null)}>ביטול</Button>
                    <Button variant="contained" disabled={!text.trim() || !explain} onClick={async () => {
                        if (!explain) return;
                        try { onCard(await api.svcSlaExplain(t.docno, explain.id, text)); setExplain(null); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
                    }}>שמירה</Button>
                </DialogActions>
            </Dialog>
        </Paper>
    );
};

type Labels = { levels: Record<string, string>; stops: Record<string, string>; hours: Record<string, string>; bank_periods: Record<string, string> };

/** the terms: hours, targets per level (hours of work), visit / lab days, what stops the clock, the bank of hours */
export const TermsEditor: React.FC<{ terms: SvcTerms; labels: Labels; onChange: (t: SvcTerms) => void; disabled?: boolean; bank?: boolean }> = ({ terms, labels, onChange, disabled, bank }) => {
    const [txt, setTxt] = useState<Record<string, string>>({});
    const hv = (k: string, m: number | null) => txt[k] ?? toHours(m);
    const setTarget = (lvl: SvcSlaLevel, f: 'response_min' | 'resolve_min', v: string) => {
        setTxt({ ...txt, [`${lvl}.${f}`]: v });
        onChange({ ...terms, targets: { ...terms.targets, [lvl]: { ...terms.targets[lvl], [f]: fromHours(v) } } });
    };
    return (
        <Box data-testid="svc-terms">
            <TextField select size="small" label="שעות השירות" value={terms.hours} disabled={disabled} sx={{ minWidth: 220, mb: 1.5 }}
                onChange={e => onChange({ ...terms, hours: e.target.value as SvcTerms['hours'] })}>
                {Object.entries(labels.hours).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
            </TextField>
            <Table size="small" sx={{ mb: 1.5 }}>
                <TableHead><TableRow><TableCell>דחיפות</TableCell><TableCell>תגובה ראשונה (שעות)</TableCell><TableCell>פתרון (שעות)</TableCell></TableRow></TableHead>
                <TableBody>
                    {LEVELS.map(lvl => (
                        <TableRow key={lvl}>
                            <TableCell sx={{ fontWeight: 600 }}>{labels.levels[lvl]}</TableCell>
                            <TableCell><TextField size="small" value={hv(`${lvl}.response_min`, terms.targets[lvl].response_min)} disabled={disabled} placeholder="אין יעד" sx={{ width: 110 }}
                                onChange={e => setTarget(lvl, 'response_min', e.target.value)} inputProps={{ inputMode: 'decimal', 'aria-label': `תגובה ראשונה — ${labels.levels[lvl]}`, 'data-testid': `svc-terms-${lvl}-response` }} /></TableCell>
                            <TableCell><TextField size="small" value={hv(`${lvl}.resolve_min`, terms.targets[lvl].resolve_min)} disabled={disabled} placeholder="אין יעד" sx={{ width: 110 }}
                                onChange={e => setTarget(lvl, 'resolve_min', e.target.value)} inputProps={{ inputMode: 'decimal', 'aria-label': `פתרון — ${labels.levels[lvl]}` }} /></TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mb: 1.5 }}>
                <TextField size="small" type="number" label="הגעה ללקוח (ימי עבודה)" value={terms.visit_days ?? ''} disabled={disabled} sx={{ width: 190 }}
                    onChange={e => onChange({ ...terms, visit_days: intOrNull(e.target.value) })} />
                <TextField size="small" type="number" label="מעבדה (ימי עבודה)" value={terms.lab_days ?? ''} disabled={disabled} sx={{ width: 170 }}
                    onChange={e => onChange({ ...terms, lab_days: intOrNull(e.target.value) })} />
                <FormControlLabel disabled={disabled} title="ימי עבודה שבהם המכשיר חיכה לחלק לא נספרים ביעד המעבדה" label="מעבדה: בלי ימי «ממתין לחלקים»" control={<Checkbox size="small" checked={terms.lab_stop_parts !== false}
                    onChange={e => onChange({ ...terms, lab_stop_parts: e.target.checked })} />} />
            </Box>
            <Typography variant="body2" fontWeight={600}>השעון עוצר כשהקריאה:</Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', mb: 1 }}>
                {Object.entries(labels.stops).map(([k, l]) => (
                    <FormControlLabel key={k} disabled={disabled} label={l} control={<Checkbox size="small" checked={terms.stops.includes(k)}
                        onChange={e => onChange({ ...terms, stops: e.target.checked ? [...terms.stops, k] : terms.stops.filter(x => x !== k) })} />} />
                ))}
            </Box>
            {bank && <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" type="number" label="בנק שעות" value={terms.bank_hours ?? ''} disabled={disabled} sx={{ width: 130 }}
                    onChange={e => onChange({ ...terms, bank_hours: intOrNull(e.target.value) })} />
                <TextField select size="small" label="לתקופה" value={terms.bank_period} disabled={disabled} sx={{ width: 120 }}
                    onChange={e => onChange({ ...terms, bank_period: e.target.value as SvcTerms['bank_period'] })}>
                    {Object.entries(labels.bank_periods).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                </TextField>
                <TextField size="small" label="שירותים כלולים" value={terms.services} disabled={disabled} sx={{ flex: 1, minWidth: 220 }} multiline
                    onChange={e => onChange({ ...terms, services: e.target.value })} />
            </Box>}
        </Box>
    );
};

/** «ניהול» → «קריאות שירות» → «SLA»: the level map, the formula, the thresholds and the two default policies */
export const SvcSlaPanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<SvcSettings | null>(null);
    const [form, setForm] = useState<SvcSettings['sla'] | null>(null);
    const [mapTxt, setMapTxt] = useState<{ code: string; level: SvcSlaLevel }[]>([]);
    useEffect(() => {
        let alive = true;
        api.svcSettings().then(r => {
            if (!alive) return;
            setS(r); setForm(r.sla); setMapTxt(Object.entries(r.sla.priority_map).map(([code, level]) => ({ code, level })));
        }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההגדרות'), { variant: 'error' }));
        return () => { alive = false; };
    }, [enqueueSnackbar]);
    if (!s || !form) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const L = s.sla_labels;
    const pctTxt = (v: number[]) => v.join(', ');
    const pcts = (v: string) => v.split(/[,\s]+/).map(Number).filter(n => n > 0 && n < 100);
    const save = async () => {
        try {
            const r = await api.svcSaveSettings({ sla: { ...form, priority_map: Object.fromEntries(mapTxt.filter(x => x.code.trim()).map(x => [x.code.trim(), x.level])) } });
            setS(r); setForm(r.sla); enqueueSnackbar('נשמר', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Box data-testid="svc-sla-settings">
            <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }}>
                <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>חישוב ה-SLA</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    כל קריאה מקבלת את היעדים כשהיא נקלטת: מהסכם השירות של החברה (בתוקף ביום הפתיחה), ואם אין — מהמדיניות למטה. שינוי הסכם או מדיניות לא משנה קריאות שכבר קיבלו יעדים.
                    השעון סופר בשעות העבודה של «שעות עבודה» (או 24/7), ועוצר בהמתנות שנבחרו. יעד ריק = «אין יעד».
                </Typography>
                <Typography variant="body2" fontWeight={600}>דחיפות לפי השדה PRIORITY ב-Priority</Typography>
                {mapTxt.map((m, i) => (
                    <Box key={i} sx={{ display: 'flex', gap: 1, mt: 1 }}>
                        <TextField size="small" label="קוד" value={m.code} disabled={!canWrite} sx={{ width: 100 }} onChange={e => setMapTxt(mapTxt.map((x, k) => (k === i ? { ...x, code: e.target.value } : x)))} />
                        <TextField select size="small" label="רמה" value={m.level} disabled={!canWrite} sx={{ width: 140 }} onChange={e => setMapTxt(mapTxt.map((x, k) => (k === i ? { ...x, level: e.target.value as SvcSlaLevel } : x)))}>
                            {LEVELS.map(l => <MenuItem key={l} value={l}>{L.levels[l]}</MenuItem>)}
                        </TextField>
                        {canWrite && <Button size="small" color="inherit" onClick={() => setMapTxt(mapTxt.filter((_, k) => k !== i))}>הסרה</Button>}
                    </Box>
                ))}
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mt: 1 }}>
                    {canWrite && <Button size="small" startIcon={<AddIcon />} onClick={() => setMapTxt([...mapTxt, { code: '', level: 'normal' }])}>קוד</Button>}
                    <TextField select size="small" label="כל קוד אחר / ריק" value={form.default_level} disabled={!canWrite} sx={{ width: 170 }}
                        onChange={e => setForm({ ...form, default_level: e.target.value as SvcSlaLevel })}>
                        {LEVELS.map(l => <MenuItem key={l} value={l}>{L.levels[l]}</MenuItem>)}
                    </TextField>
                </Box>
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mt: 2 }}>
                    <TextField select size="small" label="תגובה ראשונה היא" value={form.response_formula} disabled={!canWrite} sx={{ minWidth: 300 }}
                        onChange={e => setForm({ ...form, response_formula: e.target.value as 'message' | 'take' })}>
                        {Object.entries(L.formulas).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="התראה ב-% מהיעד" defaultValue={pctTxt(form.warn_pct)} disabled={!canWrite} sx={{ width: 160 }}
                        onBlur={e => setForm({ ...form, warn_pct: pcts(e.target.value) })} helperText="למשל 50, 80" />
                    <TextField size="small" label="התראה ל-VIP ב-%" defaultValue={pctTxt(form.vip_warn_pct)} disabled={!canWrite} sx={{ width: 160 }}
                        onBlur={e => setForm({ ...form, vip_warn_pct: pcts(e.target.value) })} helperText="מוקדם יותר" />
                </Box>
            </Paper>
            {(['default', 'vip'] as const).map(k => (
                <Paper key={k} variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }} data-testid={`svc-sla-policy-${k}`}>
                    <Typography variant="h6" fontWeight={700} sx={{ mb: 0.5 }}>{k === 'default' ? 'מדיניות ברירת מחדל' : 'מדיניות VIP'}</Typography>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                        {k === 'default' ? 'ללקוחות בלי הסכם שירות.' : 'לקריאות VIP של לקוחות בלי הסכם שירות.'}
                    </Typography>
                    <TermsEditor terms={form.policies[k]} labels={L} disabled={!canWrite} onChange={terms => setForm({ ...form, policies: { ...form.policies, [k]: terms } })} />
                </Paper>
            ))}
            {canWrite && <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <Button variant="contained" onClick={save} data-testid="svc-sla-save" title="שמירה — חלה על קריאות חדשות; קריאות שכבר קיבלו יעדים לא משתנות">שמירת הגדרות ה-SLA</Button>
                <Tooltip title="קריאות פתוחות שנקלטו כשלא היה להן אף יעד יקבלו יעדים לפי ההסכמים וההגדרות של היום. השעון שלהן נספר ממועד הפתיחה — ייתכן שיופיעו מיד בחריגה. קריאה שיש לה יעד לא משתנה.">
                    <Button color="inherit" onClick={async () => {
                        if (!window.confirm('להחיל את היעדים של היום על קריאות פתוחות שאין להן אף יעד? השעון שלהן נספר ממועד הפתיחה.')) return;
                        try { const r = await api.svcSlaReapply(); enqueueSnackbar(`${r.tickets} קריאות יקבלו יעדים בדקה הקרובה`, { variant: 'success' }); }
                        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
                    }}>החלת היעדים על קריאות פתוחות בלי יעד</Button>
                </Tooltip>
            </Box>}
        </Box>
    );
};

const today = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jerusalem' }).format(new Date());   // Israel's date (YYYY-MM-DD)
const blankAgreement = (): SvcAgreementIn => ({ plan_id: null, title: '', valid_from: today(), valid_to: null, vip: false, terms: EMPTY_TERMS, escalation: [], notes: '' });

const AgreementDialog: React.FC<{ data: SvcAgreements; edit: SvcAgreementRow | null; open: boolean; onClose: () => void; onSaved: (d: SvcAgreements) => void; companyId?: string }> = ({ data, edit, open, onClose, onSaved, companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [f, setF] = useState<SvcAgreementIn>(blankAgreement());
    const [company, setCompany] = useState<string>('');
    const [contacts, setContacts] = useState<{ id: string; name: string }[]>([]);
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (!open) return;
        const next = edit ? { plan_id: edit.plan_id, title: edit.title || '', valid_from: edit.valid_from, valid_to: edit.valid_to, vip: edit.vip, terms: edit.terms,
            escalation: edit.escalation, notes: edit.notes || '', version: edit.version, reason: '' } : blankAgreement();
        Promise.resolve().then(() => { setF(next); setCompany(edit?.company_id || companyId || ''); });
    }, [open, edit, companyId]);
    useEffect(() => {
        if (!company) return undefined;
        let alive = true;
        api.svcAgreementContacts(company).then(x => { if (alive) setContacts(x); }).catch(() => undefined);
        return () => { alive = false; };
    }, [company]);
    const save = async () => {
        setBusy(true);
        try { onSaved(await api.svcAgreementSave({ ...f, company_id: company }, edit?.id)); onClose(); enqueueSnackbar('ההסכם נשמר', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{edit ? `הסכם שירות — ${edit.company}` : 'הסכם שירות חדש'}</DialogTitle>
            <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }} data-testid="svc-agreement-form">
                {!edit && !companyId && <Autocomplete options={data.companies} getOptionLabel={o => o.name} value={data.companies.find(c => c.id === company) || null}
                    onChange={(_, v) => setCompany(v?.id || '')} renderInput={p => <TextField {...p} size="small" label="חברה" inputProps={{ ...p.inputProps, 'data-testid': 'svc-agreement-company' }} />} />}
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                    <TextField select size="small" label="תוכנית" value={f.plan_id ?? ''} sx={{ minWidth: 180 }} onChange={e => {
                        const p = data.plans.find(x => x.id === Number(e.target.value));
                        setF({ ...f, plan_id: p ? p.id : null, terms: p ? p.terms : f.terms });
                    }} helperText="בחירה ממלאת את היעדים — אפשר לשנות">
                        <MenuItem value="">בלי תוכנית</MenuItem>
                        {data.plans.filter(p => p.active || p.id === f.plan_id).map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="שם ההסכם (לא חובה)" value={f.title} sx={{ flex: 1, minWidth: 180 }} onChange={e => setF({ ...f, title: e.target.value })} />
                </Box>
                <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
                    <TextField size="small" type="date" label="בתוקף מ" value={f.valid_from} InputLabelProps={{ shrink: true }} onChange={e => setF({ ...f, valid_from: e.target.value })} />
                    <TextField size="small" type="date" label="בתוקף עד" value={f.valid_to || ''} InputLabelProps={{ shrink: true }} onChange={e => setF({ ...f, valid_to: e.target.value || null })} helperText="ריק = בלי סוף" />
                    <FormControlLabel title="כל קריאה פתוחה של החברה תסומן VIP" control={<Switch checked={f.vip} onChange={e => setF({ ...f, vip: e.target.checked })} />} label="החברה VIP" />
                </Box>
                <TermsEditor terms={f.terms} labels={data.labels} onChange={terms => setF({ ...f, terms })} bank />
                <Autocomplete multiple options={contacts} getOptionLabel={o => o.name} value={contacts.filter(c => f.escalation.includes(c.id))}
                    onChange={(_, v) => setF({ ...f, escalation: v.map(x => x.id) })} disabled={!company}
                    renderInput={p => <TextField {...p} size="small" label="אנשי קשר לאסקלציה (מ«עובדים»)" />} />
                <TextField size="small" label="הערות" multiline minRows={2} value={f.notes} onChange={e => setF({ ...f, notes: e.target.value })} />
                {edit && <TextField size="small" label="מה השתנה ולמה (חובה)" value={f.reason || ''} onChange={e => setF({ ...f, reason: e.target.value })} inputProps={{ 'data-testid': 'svc-agreement-reason' }} />}
                <Typography variant="caption" color="text.secondary">כל שמירה נשמרת כגרסה. קריאות שכבר קיבלו יעדים לא משתנות.</Typography>
            </DialogContent>
            <DialogActions>
                <Button color="inherit" onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={busy || !company || !f.valid_from || (!!edit && !f.reason?.trim())} onClick={save} data-testid="svc-agreement-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

const PlanDialog: React.FC<{ data: SvcAgreements; edit: SvcPlanRow | null; open: boolean; onClose: () => void; onSaved: (d: SvcAgreements) => void }> = ({ data, edit, open, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [name, setName] = useState('');
    const [terms, setTerms] = useState<SvcTerms>(EMPTY_TERMS);
    const [active, setActive] = useState(true);
    useEffect(() => {
        if (!open) return;
        Promise.resolve().then(() => { setName(edit?.name || ''); setTerms(edit?.terms || EMPTY_TERMS); setActive(edit?.active ?? true); });
    }, [open, edit]);
    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{edit ? `תוכנית — ${edit.name}` : 'תוכנית חדשה'}</DialogTitle>
            <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }}>
                <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center' }}>
                    <TextField size="small" label="שם" value={name} onChange={e => setName(e.target.value)} sx={{ flex: 1 }} inputProps={{ maxLength: 80, 'data-testid': 'svc-plan-name' }} />
                    <FormControlLabel control={<Switch checked={active} onChange={e => setActive(e.target.checked)} />} label="פעילה" />
                </Box>
                <TermsEditor terms={terms} labels={data.labels} onChange={setTerms} bank />
                <Typography variant="caption" color="text.secondary">תוכנית ממלאת הסכם חדש. שינוי תוכנית לא משנה הסכמים קיימים.</Typography>
            </DialogContent>
            <DialogActions>
                <Button color="inherit" onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={!name.trim()} onClick={async () => {
                    try { onSaved(await api.svcPlanSave({ name, terms, active }, edit?.id)); onClose(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); }
                }}>שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};

const goals = (t: SvcTerms) => {
    const n = t.targets.normal;
    const parts = [n.response_min ? `תגובה ${fmtMin(n.response_min)}` : '', n.resolve_min ? `פתרון ${fmtMin(n.resolve_min)}` : ''].filter(Boolean);
    return parts.length ? `רגיל: ${parts.join(' · ')}` : 'אין יעד ל«רגיל»';
};

/** «הסכמי שירות»: the agreements (versions) and the plans */
export const SvcAgreementsPanel: React.FC<{ companyId?: string }> = ({ companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcAgreements | null>(null);
    const [edit, setEdit] = useState<SvcAgreementRow | null | undefined>(undefined);
    const [plan, setPlan] = useState<SvcPlanRow | null | undefined>(undefined);
    const [versions, setVersions] = useState<{ ag: SvcAgreementRow; rows: SvcAgreementVersion[] } | null>(null);
    useEffect(() => {
        let alive = true;
        api.svcAgreements(companyId).then(d => { if (alive) setData(d); }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההסכמים'), { variant: 'error' }));
        return () => { alive = false; };
    }, [companyId, enqueueSnackbar]);
    const reload = () => api.svcAgreements(companyId).then(setData).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את ההסכמים'), { variant: 'error' }));
    if (!data) return <Box textAlign="center" py={4}><CircularProgress /></Box>;
    const rows = companyId ? data.agreements.filter(a => a.company_id === companyId) : data.agreements;
    return (
        <Box data-testid="svc-agreements">
            <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
                    <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>הסכמי שירות</Typography>
                    {data.can_write && <Button size="small" variant="contained" startIcon={<AddIcon />} onClick={() => setEdit(null)} data-testid="svc-agreement-new" title="הסכם שירות חדש לחברה — היעדים שלו חלים על קריאות שנפתחות מיום התוקף">הסכם</Button>}
                </Box>
                {rows.length === 0 ? <Typography variant="body2" color="text.secondary">אין עדיין הסכמי שירות. לקוח בלי הסכם מקבל את מדיניות ברירת המחדל.</Typography> : (
                    <Box sx={{ overflowX: 'auto' }}>
                        <Table size="small">
                            <TableHead><TableRow><TableCell>חברה</TableCell><TableCell>תוכנית</TableCell><TableCell>תוקף</TableCell><TableCell>יעדים</TableCell><TableCell>מצב</TableCell><TableCell>ההסכם החתום</TableCell><TableCell /></TableRow></TableHead>
                            <TableBody>
                                {rows.map(a => (
                                    <TableRow key={a.id} hover>
                                        <TableCell>{a.company}{a.vip && <Chip size="small" color="warning" label="VIP" title="«החברה VIP» — כל קריאה פתוחה של החברה מסומנת VIP" sx={{ ml: 1 }} />}</TableCell>
                                        <TableCell>{a.title || a.plan || '—'}</TableCell>
                                        <TableCell><bdi>{a.valid_from}</bdi> – <bdi>{a.valid_to || '…'}</bdi></TableCell>
                                        <TableCell>{goals(a.terms)}{a.terms.hours === '24x7' ? ' · 24/7' : ''}</TableCell>
                                        <TableCell><Chip size="small" color={a.status === 'active' ? 'success' : 'default'} variant="outlined" label={a.status_label} title="האם ההסכם בתוקף היום" /></TableCell>
                                        <TableCell>
                                            <FileList files={a.files || []} canRemove={() => data.can_write} onChanged={reload} />
                                            {data.can_write && <UploadButton label="קובץ" accept={AGREEMENT_ACCEPT} testId="svc-agreement-file" upload={async f => setData(await api.svcAgreementFileUpload(a.id, f))} />}
                                        </TableCell>
                                        <TableCell sx={{ whiteSpace: 'nowrap' }}>
                                            <Button size="small" title="מי שינה את ההסכם, מתי ולמה" onClick={async () => setVersions({ ag: a, rows: await api.svcAgreementVersions(a.id) })}>גרסאות ({a.version})</Button>
                                            {data.can_write && <Button size="small" title="עריכת ההסכם — כל שמירה היא גרסה חדשה, עם «מה השתנה ולמה»" onClick={() => setEdit(a)}>עריכה</Button>}
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </Box>
                )}
            </Paper>
            {!companyId && <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2, md: 2.5 }, mb: 2 }} data-testid="svc-plans">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
                    <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>תוכניות</Typography>
                    {data.can_write && <Button size="small" startIcon={<AddIcon />} onClick={() => setPlan(null)} data-testid="svc-plan-new" title="תוכנית — יעדים מוכנים שממלאים הסכם חדש; שינוי שלה לא משנה הסכמים קיימים">תוכנית</Button>}
                </Box>
                {data.plans.length === 0 && <Typography variant="body2" color="text.secondary">תוכנית («Basic», «Premium»…) היא יעדים מוכנים שממלאים הסכם חדש.</Typography>}
                {data.plans.map(p => (
                    <Box key={p.id} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5, flexWrap: 'wrap' }}>
                        <Typography fontWeight={600}>{p.name}</Typography>
                        {!p.active && <Chip size="small" label="לא פעילה" />}
                        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{goals(p.terms)}</Typography>
                        {data.can_write && <Button size="small" onClick={() => setPlan(p)}>עריכה</Button>}
                    </Box>
                ))}
            </Paper>}
            <AgreementDialog data={data} edit={edit ?? null} open={edit !== undefined} onClose={() => setEdit(undefined)} onSaved={setData} companyId={companyId} />
            <PlanDialog data={data} edit={plan ?? null} open={plan !== undefined} onClose={() => setPlan(undefined)} onSaved={setData} />
            <Dialog open={!!versions} onClose={() => setVersions(null)} maxWidth="sm" fullWidth>
                <DialogTitle>גרסאות — {versions?.ag.company}</DialogTitle>
                <DialogContent data-testid="svc-agreement-versions">
                    {versions?.rows.map(v => (
                        <Box key={v.version} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                            <Typography variant="body2" fontWeight={600}>גרסה {v.version} · {dt(v.at)} · {v.by}</Typography>
                            <Typography variant="body2" color="text.secondary">{v.reason}</Typography>
                        </Box>
                    ))}
                </DialogContent>
                <DialogActions><Button onClick={() => setVersions(null)}>סגירה</Button></DialogActions>
            </Dialog>
        </Box>
    );
};
