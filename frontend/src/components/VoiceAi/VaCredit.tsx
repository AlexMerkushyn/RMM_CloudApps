/**
 * «עוזר קולי» — the Anthropic credit and what Claude costs (owner 2026-11-15; backend services/voice_ai/credit.py, GET /voice-ai/spend).
 * Anthropic gives no balance through the API: the chip says only «there is credit» / «no credit» (the last answer or the portal's own check);
 * the spend is the portal's estimate by list prices — only the portal's requests, not other programs on the same account.
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Chip, CircularProgress, Link, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography } from '@mui/material';
import { api } from '../../api/client';
import type { VaCredit, VaSpend, VaSpendPart } from '../../types/voiceAi';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '');
const money = (v: number | null | undefined) => (v == null ? '—' : v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);
const SOURCE: Record<string, string> = { call: 'שיחות', sim: 'סימולטור', check: 'בדיקות' };

export const CreditChip: React.FC<{ credit: VaCredit }> = ({ credit }) => {
    if (credit.state === 'empty') {
        return <Tooltip title={`מאז ${when(credit.since)} — Anthropic מסרב לבקשות; השיחות הולכות לשידורית`}>
            <Chip size="small" color="error" label="אין קרדיט בחשבון" data-testid="va-credit" />
        </Tooltip>;
    }
    if (credit.state === 'ok') {
        return <Tooltip title={`אושר לאחרונה: ${when(credit.at)}`}><Chip size="small" color="success" variant="outlined" label="יש קרדיט" data-testid="va-credit" /></Tooltip>;
    }
    return <Tooltip title="עוד לא נבדק — «בדיקת Claude» בודקת"><Chip size="small" variant="outlined" label="קרדיט: לא נבדק" data-testid="va-credit" /></Tooltip>;
};

const Row: React.FC<{ label: string; p: VaSpendPart }> = ({ label, p }) => (
    <TableRow>
        <TableCell>{label}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right', fontWeight: 700 }}>{money(p.usd)}</TableCell>
        <TableCell>{Object.entries(p.by_source).map(([k, v]) => `${SOURCE[k] || k} ${money(v)}`).join(' · ') || '—'}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{p.requests}</TableCell>
        <TableCell dir="ltr" sx={{ textAlign: 'right' }}>{`${(p.tokens_in / 1000).toFixed(1)}K / ${(p.tokens_out / 1000).toFixed(1)}K`}</TableCell>
    </TableRow>
);

/** The credit state and the spend table; `tick` reloads it (after «בדיקת Claude»). */
export const ClaudeSpend: React.FC<{ tick: number }> = ({ tick }) => {
    const [d, setD] = useState<VaSpend | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
        let live = true;
        api.vaSpend().then(r => { if (live) { setD(r); setFailed(false); } }).catch(() => { if (live) setFailed(true); });
        return () => { live = false; };
    }, [tick]);
    if (failed) return null;
    if (!d) return <CircularProgress size={18} />;
    return (
        <Box sx={{ display: 'grid', gap: 1 }} data-testid="va-spend">
            {d.credit.state === 'empty' && <Alert severity="error">
                נגמר הקרדיט בחשבון Anthropic (מאז {when(d.credit.since)}). השיחות הולכות לשידורית כמו לפני העוזר. טוענים קרדיט
                ב-<Link href="https://console.anthropic.com/settings/billing" target="_blank" rel="noopener noreferrer">console.anthropic.com ← Plans &amp; Billing</Link> ולוחצים
                «בדיקת Claude» — העוזר חוזר לענות מיד. מומלץ להפעיל שם Auto reload.
            </Alert>}
            <Typography variant="body2" color="text.secondary">
                Anthropic לא מוסר את היתרה דרך ה-API — היא רק ב-console.anthropic.com. כאן: האם יש קרדיט (לפי התשובה האחרונה של Claude ובדיקה של הפורטל כל כמה שעות),
                וכמה הפורטל הוציא — הערכה לפי המחירון של Anthropic, רק הבקשות של הפורטל.
            </Typography>
            <Table size="small" sx={{ maxWidth: 820 }}>
                <TableHead><TableRow>
                    <TableCell>תקופה</TableCell><TableCell>עלות משוערת</TableCell><TableCell>מתוך זה</TableCell><TableCell>בקשות</TableCell><TableCell>טוקנים (קלט / פלט)</TableCell>
                </TableRow></TableHead>
                <TableBody>
                    <Row label="היום" p={d.today} />
                    <Row label="החודש" p={d.month} />
                    <Row label="30 ימים אחרונים" p={d.last30} />
                </TableBody>
            </Table>
            <Typography variant="caption" color="text.secondary">
                {d.per_call_usd != null ? `ממוצע לשיחה החודש: ${money(d.per_call_usd)} (${d.calls_month} שיחות). ` : ''}
                {`מחירון ($ למיליון טוקנים, קלט / פלט): ${Object.entries(d.prices).map(([m, [i, o]]) => `${m.replace('claude-', '')} ${i} / ${o}`).join(' · ')}`}
            </Typography>
        </Box>
    );
};
