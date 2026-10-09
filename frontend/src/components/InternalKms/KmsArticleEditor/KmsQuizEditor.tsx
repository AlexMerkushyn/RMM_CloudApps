/**
 * The optional quiz before approving an article (backend internal_kms.normalize_quiz): up to 5 questions, 2–6 answers
 * each, the right one marked. Users approve only after answering all of them right.
 */
import React from 'react';
import { Box, Button, IconButton, Paper, Radio, TextField, Tooltip, Typography } from '@mui/material';
import { Add as AddIcon, Close as RemoveIcon, Delete as DeleteIcon } from '@mui/icons-material';
import type { KmsQuizQuestion } from '../../../types/kms';

const MAX_Q = 5, MAX_O = 6;

// eslint-disable-next-line react-refresh/only-export-components -- a small check used by the editor
export function quizProblem(quiz: KmsQuizQuestion[]): string {
    for (let i = 0; i < quiz.length; i++) {
        const q = quiz[i];
        const opts = q.options.filter(o => o.trim());
        if (!q.q.trim() || opts.length < 2 || q.correct == null || !q.options[q.correct]?.trim()) return `שאלה ${i + 1}: צריך טקסט, לפחות 2 תשובות ותשובה נכונה מסומנת`;
    }
    return '';
}

export function KmsQuizEditor({ value, onChange }: { value: KmsQuizQuestion[]; onChange: (q: KmsQuizQuestion[]) => void }) {
    const set = (i: number, q: KmsQuizQuestion) => onChange(value.map((x, j) => (j === i ? q : x)));
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="kms-quiz-editor">
            {value.map((q, i) => (
                <Paper key={i} variant="outlined" sx={{ p: 1.5, borderRadius: 2, display: 'grid', gap: 1 }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                        <TextField size="small" fullWidth label={`שאלה ${i + 1}`} value={q.q} onChange={e => set(i, { ...q, q: e.target.value })} inputProps={{ 'data-testid': `kms-quiz-q-${i}` }} />
                        <Tooltip title="מחיקת השאלה"><IconButton onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="מחיקת שאלה"><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                    </Box>
                    <Typography variant="caption" color="text.secondary">סמנו את התשובה הנכונה</Typography>
                    {q.options.map((o, k) => (
                        <Box key={k} sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>
                            <Radio size="small" checked={q.correct === k} onChange={() => set(i, { ...q, correct: k })} inputProps={{ 'aria-label': `תשובה ${k + 1} נכונה` }} data-testid={`kms-quiz-correct-${i}-${k}`} />
                            <TextField size="small" fullWidth placeholder={`תשובה ${k + 1}`} value={o} onChange={e => set(i, { ...q, options: q.options.map((x, j) => (j === k ? e.target.value : x)) })}
                                inputProps={{ 'data-testid': `kms-quiz-o-${i}-${k}` }} />
                            {q.options.length > 2 && <IconButton size="small" aria-label="מחיקת תשובה"
                                onClick={() => set(i, { ...q, options: q.options.filter((_, j) => j !== k), correct: q.correct === k ? undefined : (q.correct ?? 0) > k ? (q.correct ?? 0) - 1 : q.correct })}><RemoveIcon fontSize="small" /></IconButton>}
                        </Box>
                    ))}
                    {q.options.length < MAX_O && <Box><Button size="small" startIcon={<AddIcon />} onClick={() => set(i, { ...q, options: [...q.options, ''] })}>תשובה</Button></Box>}
                </Paper>
            ))}
            {value.length < MAX_Q && <Box><Button size="small" variant="outlined" startIcon={<AddIcon />} data-testid="kms-quiz-add"
                onClick={() => onChange([...value, { q: '', options: ['', ''], correct: 0 }])}>הוספת שאלה ({value.length}/{MAX_Q})</Button></Box>}
        </Box>
    );
}
