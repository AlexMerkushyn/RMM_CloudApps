/**
 * «הגבלות המרכזייה» (docs/asterisc/STAGE_C_DESIGN.md, step C1): what limits the PBX has NOW — the outgoing routes (what may be dialled, which need a PIN),
 * the channel limit of each trunk, the PIN sets (only how many PINs) and the devices allowed per number. Read-only for now: changes are made on the PBX.
 * The values are what the PBX helper reports (v5); the portal writes nothing here.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, Paper, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { Refresh as RefreshIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpRestrictions, TpRestRoute } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

const KIND: Record<string, { label: string; color: 'default' | 'success' | 'warning' | 'error' }> = {
    emergency: { label: 'חירום — לא משתנה', color: 'default' }, open: { label: 'ללא PIN', color: 'warning' }, pin: { label: 'דורש PIN', color: 'success' },
};
const patternText = (p: TpRestRoute['patterns'][number]) => (typeof p === 'string' ? p : `${p.prefix ? `${p.prefix}|` : ''}${p.pattern}${p.prepend ? ` → ${p.prepend}+` : ''}`);
const REASON: Record<string, string> = {
    not_configured: 'החיבור למרכזייה לא הוגדר או כבוי.', helper_outdated: 'גרסת ה-helper בשרת הטלפוניה ישנה — נדרשת גרסה 5 ומעלה כדי להציג את ההגבלות.',
    rate_limited: 'שרת הטלפוניה מגביל את תדירות הבקשות — נסו שוב בעוד כמה שניות.',
};

export const TpRestrictionsPanel: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<TpRestrictions | null>(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(async (refresh = false) => {
        setBusy(true);
        try { setD(await api.tpRestrictions(refresh)); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הטעינה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    }, [enqueueSnackbar]);
    useEffect(() => { void load(); }, [load]);
    if (!d) return <CircularProgress />;
    const head = (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Typography fontWeight={600} sx={{ flexGrow: 1 }}>הגבלות המרכזייה</Typography>
            <Button size="small" startIcon={<RefreshIcon />} onClick={() => load(true)} disabled={busy} data-testid="tp-rest-refresh">רענון</Button>
        </Box>);
    if (!d.available) {
        return <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1 }} data-testid="tp-restrictions">{head}
            <Alert severity="info">{REASON[d.reason ?? ''] ?? d.message ?? 'לא ניתן לקרוא את ההגבלות כרגע.'}</Alert></Paper>;
    }
    const wide = (d.extensions ?? []).filter(x => (x.max_contacts ?? 0) > 2);
    return (
        <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 2 }} data-testid="tp-restrictions">
            {head}
            <Typography variant="body2" color="text.secondary">מה מגביל את המרכזייה עכשיו, כפי שהיא מדווחת. התצוגה לקריאה בלבד — שינוי ההגבלות נעשה כרגע במרכזייה; עריכה מהפורטל (עם תצוגה מקדימה, אישור וביטול) תתווסף בהמשך. קודי PIN אינם מוצגים לעולם — רק מספרם.</Typography>
            <Box>
                <Typography fontWeight={600} sx={{ mb: 0.5 }}>ניתובי שיחות יוצאות (לפי סדר הבדיקה)</Typography>
                <Table size="small"><TableHead><TableRow><TableCell>#</TableCell><TableCell>ניתוב</TableCell><TableCell>מה מותר לחייג</TableCell><TableCell>קווים</TableCell><TableCell>PIN</TableCell></TableRow></TableHead>
                    <TableBody>{(d.routes ?? []).map(r => (
                        <TableRow key={r.id} data-testid="tp-rest-route">
                            <TableCell>{(r.order ?? 0) + 1}</TableCell><TableCell>{r.name}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{r.emergency ? '—' : <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>{r.patterns.map((p, i) => <Chip key={i} size="small" variant="outlined" label={patternText(p)} />)}</Box>}</TableCell>
                            <TableCell>{r.trunks.join(' ← ')}</TableCell>
                            <TableCell><Chip size="small" label={KIND[r.kind]?.label ?? r.kind} color={KIND[r.kind]?.color ?? 'default'} /></TableCell>
                        </TableRow>))}</TableBody></Table>
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                <Box>
                    <Typography fontWeight={600} sx={{ mb: 0.5 }}>קווים (טראנקים) — מגבלת שיחות בו-זמנית</Typography>
                    <Table size="small"><TableBody>{(d.trunks ?? []).map(t => (
                        <TableRow key={t.id}><TableCell>{t.name}</TableCell><TableCell>{t.maxchans ?? 'ללא הגבלה'}</TableCell><TableCell>{t.disabled ? <Chip size="small" color="error" label="מושבת" /> : null}</TableCell></TableRow>))}</TableBody></Table>
                    <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>קודי PIN: {(d.pinsets ?? []).map(p => `${p.description} — ${p.pins}`).join(' · ') || 'אין'}</Typography>
                </Box>
                <Box>
                    <Typography fontWeight={600} sx={{ mb: 0.5 }}>מכשירים מותרים למספר</Typography>
                    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                        {(d.extensions ?? []).map(x => <Chip key={x.ext} size="small" variant="outlined" color={(x.max_contacts ?? 0) > 2 ? 'warning' : 'default'}
                            label={`${x.ext}${x.name ? ` ${x.name}` : ''}: ${x.max_contacts ?? '—'}`} />)}
                    </Box>
                    {wide.length > 0 && <Alert severity="info" sx={{ mt: 1 }}>{wide.length} מספרים מאפשרים יותר משני מכשירים. ההחלטה: שני מכשירים למספר (טלפון שולחני + נייד).</Alert>}
                </Box>
            </Box>
            {(d.changes ?? []).length > 0 && <Typography variant="body2">שינויים אחרונים: {(d.changes ?? []).length}</Typography>}
            {d.lockdown?.on && <Alert severity="error">מצב חירום פעיל — השיחות היוצאות חסומות.</Alert>}
        </Paper>
    );
};
