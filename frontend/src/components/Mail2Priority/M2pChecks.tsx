/**
 * Test buttons of the settings page: each one checks its section with the values typed in the form
 * (an empty password = the stored one) and shows the steps that passed and the error.
 */
import React, { useState } from 'react';
import { Alert, Box, Button, CircularProgress, TextField, Typography } from '@mui/material';
import { FactCheck as TestIcon } from '@mui/icons-material';
import type { M2pCheck } from '../../types/mail2priority';
import { m2pError } from './common';

export const CheckButton: React.FC<{ label: string; run: () => Promise<M2pCheck>; disabled?: boolean }> = ({ label, run, disabled }) => {
    const [busy, setBusy] = useState(false);
    const [result, setResult] = useState<M2pCheck | null>(null);
    const go = async () => {
        setBusy(true);
        setResult(null);
        try {
            setResult(await run());
        } catch (err) {
            setResult({ ok: false, message: m2pError(err), details: [] });
        } finally {
            setBusy(false);
        }
    };
    return (
        <Box>
            <Button variant="outlined" size="small" onClick={go} disabled={busy || disabled}
                startIcon={busy ? <CircularProgress size={16} color="inherit" /> : <TestIcon />}>
                {busy ? 'בודק…' : label}
            </Button>
            {result && (
                <Alert severity={result.ok ? 'success' : 'error'} sx={{ mt: 1 }} onClose={() => setResult(null)}>
                    <Typography fontWeight={600}>{result.message}</Typography>
                    {result.details.map((d, i) => <Typography key={i} variant="body2">✓ {d}</Typography>)}
                </Alert>
            )}
        </Box>
    );
};

/** 'pdf, .DOCX; *.jpg' → ['pdf', 'docx', 'jpg'] — same rule as parse_allowed_extensions on the server */
function parseExtensions(value: string): string[] {
    const out: string[] = [];
    for (const raw of value.split(/[\s,;]+/)) {
        const t = raw.trim().toLowerCase().replace(/^\*/, '').replace(/^\./, '');
        if (/^[a-z0-9]{1,10}$/.test(t) && !out.includes(t)) out.push(t);
    }
    return out;
}

/** Would a file with this name and size be attached to the ticket? (checked in the browser, rules of mail_worker) */
export const AttachmentCheck: React.FC<{ restrict: boolean; allowed: string; maxMb: number }> = ({ restrict, allowed, maxMb }) => {
    const [name, setName] = useState('');
    const [size, setSize] = useState('');
    const [result, setResult] = useState<M2pCheck | null>(null);
    const check = () => {
        const file = name.trim() || 'attachment';
        const ext = file.includes('.') ? file.split('.').pop()!.toLowerCase() : '';
        const list = parseExtensions(allowed);
        const mb = Number(size) || 0;
        const limit = Number(maxMb) || 5;
        const details = [restrict ? `סיומות מותרות: ${list.join(', ') || '(אין)'}` : 'אין הגבלת סוגי קבצים', `גודל מרבי: ${limit} MB`];
        if (restrict && !list.includes(ext)) {
            setResult({ ok: false, message: `הקובץ ${file} לא יצורף: הסיומת ${ext ? '.' + ext : '(ללא סיומת)'} אינה ברשימת המותרות`, details });
        } else if (mb > limit) {
            setResult({ ok: false, message: `הקובץ ${file} לא יצורף: ${mb} MB — מעל המותר (${limit} MB)`, details });
        } else {
            setResult({ ok: true, message: `הקובץ ${file} יצורף לקריאה`, details });
        }
    };
    return (
        <Box>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField size="small" label="שם קובץ לבדיקה" placeholder="scan.pdf" value={name} onChange={e => setName(e.target.value)} inputProps={{ dir: 'ltr' }} />
                <TextField size="small" type="number" label="גודל (MB)" value={size} onChange={e => setSize(e.target.value)} sx={{ width: 120 }} inputProps={{ dir: 'ltr', min: 0, step: 0.1 }} />
                <Button variant="outlined" size="small" startIcon={<TestIcon />} onClick={check}>בדוק קובץ</Button>
            </Box>
            <Typography variant="caption" color="text.secondary">לפי ההגדרות בטופס (גם לפני שמירה). תמונות מגוף המייל לא מצורפות בכל מקרה.</Typography>
            {result && (
                <Alert severity={result.ok ? 'success' : 'warning'} sx={{ mt: 1 }} onClose={() => setResult(null)}>
                    <Typography fontWeight={600}>{result.message}</Typography>
                    {result.details.map((d, i) => <Typography key={i} variant="body2">{d}</Typography>)}
                </Alert>
            )}
        </Box>
    );
};
