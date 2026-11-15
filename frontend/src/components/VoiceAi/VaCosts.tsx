/**
 * «עוזר קולי» — what each option costs us (owner 2026-11-15; backend services/voice_ai/costs.py, GET /voice-ai/costs).
 * List prices (USD, checked on the providers' pages), a call modelled from calls a month / minutes / mode; the calls a month default to
 * the calls that went to Shidurit or the assistant in the last 30 days. The measured figures (Claude this month, Vapi's real charge) are shown beside.
 */
import React, { useEffect, useState } from 'react';
import {
    Accordion, AccordionDetails, AccordionSummary, Alert, Box, Chip, CircularProgress, FormControl, InputLabel, MenuItem, Select, Stack, Table, TableBody,
    TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { ExpandMore as ExpandIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { VaCostRow, VaCosts as VaCostsData } from '../../types/voiceAi';

const usd = (v: number | null | undefined, digits = 3) => (v == null ? '—' : v === 0 ? '$0' : v < 0.001 ? `$${v.toFixed(5)}` : `$${v.toFixed(digits)}`);
const month = (v: number) => (v >= 100 ? `$${Math.round(v)}` : `$${v.toFixed(2)}`);

const CostRow: React.FC<{ r: VaCostRow; current?: boolean }> = ({ r, current }) => (
    <TableRow sx={current ? { bgcolor: 'action.selected' } : undefined} data-testid={`va-cost-${r.key}`}>
        <TableCell>
            <Typography variant="body2" fontWeight={current ? 700 : 400}>{r.label}</Typography>
            <Typography variant="caption" color="text.secondary">{[r.parts.stt, r.parts.tts, r.parts.llm.replace('claude-', 'Claude ')].join(' · ')}</Typography>
        </TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{usd(r.call.stt)}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{r.call.unknown.length ? '?' : usd(r.call.tts)}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{usd(r.call.llm)}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{r.vapi ? usd(r.call.vapi) : '—'}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right', fontWeight: 700 }}>{usd(r.call.total)}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right', fontWeight: 700 }}>{month(r.month)}</TableCell>
    </TableRow>
);

export const VaCosts: React.FC = () => {
    const [d, setD] = useState<VaCostsData | null>(null);
    const [calls, setCalls] = useState<string>('');
    const [minutes, setMinutes] = useState<string>('');
    const [mode, setMode] = useState<string>('');
    const [error, setError] = useState(false);
    useEffect(() => {
        let live = true;
        const t = window.setTimeout(() => {
            api.vaCosts({ calls: calls === '' ? undefined : Number(calls), minutes: minutes === '' ? undefined : Number(minutes), mode: mode || undefined })
                .then(r => { if (live) { setD(r); setError(false); } }).catch(() => { if (live) setError(true); });
        }, 300);
        return () => { live = false; window.clearTimeout(t); };
    }, [calls, minutes, mode]);
    if (error) return <Alert severity="warning">לא ניתן לחשב עכשיו</Alert>;
    if (!d) return <CircularProgress size={20} />;
    const p = d.profile;
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="va-costs">
            <Stack direction="row" gap={2} flexWrap="wrap" alignItems="center">
                <TextField size="small" type="number" label="שיחות בחודש" value={calls === '' ? p.calls_month : calls} onChange={e => setCalls(e.target.value)} sx={{ width: 150 }}
                    helperText={d.seen_30_days ? `ב-30 הימים האחרונים: ${d.seen_30_days}` : 'אין עדיין נתונים — דוגמה'} slotProps={{ htmlInput: { min: 0, 'data-testid': 'va-costs-calls' } }} />
                <TextField size="small" type="number" label="דקות לשיחה" value={minutes === '' ? p.minutes : minutes} onChange={e => setMinutes(e.target.value)} sx={{ width: 150 }}
                    helperText={p.mode === 'C' ? `≈ ${p.turns} חילופי דברים` : 'אורך ההודעה'} slotProps={{ htmlInput: { min: 0.2, step: 0.5 } }} />
                <FormControl size="small" sx={{ width: 220 }}><InputLabel>מצב</InputLabel>
                    <Select label="מצב" value={mode || p.mode} onChange={e => setMode(e.target.value)} data-testid="va-costs-mode">
                        <MenuItem value="C">C — שיחה חיה</MenuItem>
                        <MenuItem value="D">D — הודעה קולית</MenuItem>
                    </Select></FormControl>
                {d.measured_call_usd != null && <Chip size="small" color="info" variant="outlined" label={`Claude נמדד החודש: ${usd(d.measured_call_usd)} לשיחה`} />}
                {d.measured_vapi_usd != null && <Chip size="small" color="info" variant="outlined" label={`Vapi בפועל: ${usd(d.measured_vapi_usd)} לשיחה (${d.vapi_calls_30_days} שיחות)`} />}
            </Stack>
            <Table size="small">
                <TableHead><TableRow>
                    <TableCell>אפשרות</TableCell><TableCell>תמלול</TableCell><TableCell>הקראה</TableCell><TableCell>Claude</TableCell><TableCell>Vapi</TableCell>
                    <TableCell>לשיחה</TableCell><TableCell>{`לחודש (${p.calls_month})`}</TableCell>
                </TableRow></TableHead>
                <TableBody>
                    <CostRow r={d.current} current />
                    {d.presets.map(r => <CostRow key={r.key} r={r} />)}
                </TableBody>
            </Table>
            <Accordion disableGutters variant="outlined">
                <AccordionSummary expandIcon={<ExpandIcon />}><Typography variant="body2" fontWeight={600}>כל ספק בנפרד — מחיר מחירון ומקור</Typography></AccordionSummary>
                <AccordionDetails sx={{ display: 'grid', gap: 2 }}>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>תמלול</TableCell><TableCell>$ לדקה</TableCell><TableCell>לשיחה</TableCell><TableCell>חינם בחודש</TableCell><TableCell>מקור</TableCell></TableRow></TableHead>
                        <TableBody>{d.singles.stt.map(x => <TableRow key={x.key}><TableCell>{x.label}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{usd(x.usd_min, 4)}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{usd(x.call)}</TableCell><TableCell>{x.free}</TableCell><TableCell><Typography variant="caption">{x.source}</Typography></TableCell></TableRow>)}</TableBody>
                    </Table>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>הקראה</TableCell><TableCell>$ למיליון תווים</TableCell><TableCell>לשיחה</TableCell><TableCell>חינם בחודש</TableCell><TableCell>מקור</TableCell></TableRow></TableHead>
                        <TableBody>{d.singles.tts.map(x => <TableRow key={x.key}><TableCell>{x.label}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{x.usd_m == null ? '?' : `$${x.usd_m}`}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{usd(x.call)}</TableCell><TableCell>{x.free}</TableCell><TableCell><Typography variant="caption">{x.source}</Typography></TableCell></TableRow>)}</TableBody>
                    </Table>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>Claude</TableCell><TableCell>$ למיליון טוקנים (קלט / פלט)</TableCell><TableCell>לשיחה</TableCell></TableRow></TableHead>
                        <TableBody>{d.singles.llm.map(x => <TableRow key={x.key}><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{x.key}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{`$${x.usd_in} / $${x.usd_out}`}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{usd(x.call)}</TableCell></TableRow>)}</TableBody>
                    </Table>
                    <Typography variant="caption" color="text.secondary">{`${d.sources.llm} · ${d.sources.vapi}`}</Typography>
                </AccordionDetails>
            </Accordion>
            <Typography variant="caption" color="text.secondary">
                {`המחירים נבדקו ב-${d.checked}. ${d.notes.join(' ')} הערכה לשיחה: ${p.mode === 'C' ? `הלקוח מדבר כ-40% מהזמן; Claude מקבל כ-${Math.round(p.tokens[0])} טוקנים וכותב כ-${Math.round(p.tokens[1])}` : 'ההודעה מתומללת פעם אחת, אין הקראה (טקסטים קבועים נשמרים)'}.`}
            </Typography>
        </Box>
    );
};
