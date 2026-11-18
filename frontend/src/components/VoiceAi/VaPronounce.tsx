/**
 * «עוזר קולי» → «תסריט וטקסטים» → «מילון הגייה» (owner 2026-11-18): a word or a name → how the assistant says it, applied before every
 * synthesizer of our pipeline (speech.Pronounce). Latin words our own Hebrew voice cannot read are transliterated automatically anyway.
 */
import React, { useState } from 'react';
import { Box, Button, CircularProgress, IconButton, TextField, Tooltip, Typography } from '@mui/material';
import { Add as AddIcon, DeleteOutline as DeleteIcon, PlayArrow as PlayIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { VaConfig } from '../../types/voiceAi';

const MAX = 100;

export const VaPronounce: React.FC<{ cfg: VaConfig; ro: boolean; onChange: (rows: VaConfig['pronounce']) => void }> = ({ cfg, ro, onChange }) => {
    const { enqueueSnackbar } = useSnackbar();
    const rows = cfg.pronounce;
    const [playing, setPlaying] = useState(-1);
    const put = (i: number, k: 'from' | 'to', v: string) => onChange(rows.map((r, j) => j === i ? { ...r, [k]: v } : r));
    const hear = async (i: number) => {
        setPlaying(i);
        try {
            const r = await api.vaTestTts(rows[i].to);
            new Audio(URL.createObjectURL(r.blob)).play();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההקראה נכשלה'), { variant: 'error' }); } finally { setPlaying(-1); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 1 }} data-testid="va-pronounce">
            {!rows.length && <Typography variant="body2" color="text.secondary">אין מילים במילון.</Typography>}
            {rows.map((r, i) => (
                <Box key={i} sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                    <TextField size="small" label="כך זה כתוב" value={r.from} disabled={ro} onChange={e => put(i, 'from', e.target.value)} sx={{ width: 220 }}
                        slotProps={{ htmlInput: { maxLength: 40, dir: 'auto', 'data-testid': `va-pron-from-${i}` } }} placeholder="CloudApps" />
                    <Typography color="text.secondary">←</Typography>
                    <TextField size="small" label="כך העוזרת אומרת" value={r.to} disabled={ro} onChange={e => put(i, 'to', e.target.value)} sx={{ width: 260 }}
                        slotProps={{ htmlInput: { maxLength: 60, 'data-testid': `va-pron-to-${i}` } }} placeholder="קלאוד אפס" />
                    <Tooltip title="השמעה (בקול השמור)"><span>
                        <IconButton size="small" onClick={() => hear(i)} disabled={playing >= 0 || !r.to.trim()} aria-label="השמעה">
                            {playing === i ? <CircularProgress size={16} /> : <PlayIcon fontSize="small" />}</IconButton></span></Tooltip>
                    {!ro && <Tooltip title="מחיקה"><IconButton size="small" onClick={() => onChange(rows.filter((_x, j) => j !== i))} aria-label="מחיקה">
                        <DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            ))}
            {!ro && <Box><Button size="small" variant="outlined" startIcon={<AddIcon />} disabled={rows.length >= MAX} data-testid="va-pron-add"
                onClick={() => onChange([...rows, { from: '', to: '' }])}>הוספת מילה</Button></Box>}
        </Box>
    );
};
