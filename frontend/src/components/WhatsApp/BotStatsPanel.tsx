/**
 * The top of a WhatsApp bot's page (owner 2026-10-17; backend routers/bot_admin.py, services/whatsapp/bot_stats.py):
 * how many messages the bot sent, the messaging limits (Meta's phone-number tier — read by a button — or typed by hand)
 * with their use, and the files kept with the conversations — «ניקוי קבצים» removes the content of the files received
 * before a chosen date; the conversations stay whole.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, LinearProgress, Paper, TextField, Tooltip, Typography,
} from '@mui/material';
import { CloudSync as MetaIcon, DeleteSweep as PurgeIcon, Tune as LimitsIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type BotBase, type BotLimits, type BotStats } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

const mb = (b: number) => (b >= 1024 ** 3 ? `${(b / 1024 ** 3).toFixed(1)} GB` : `${(b / 1024 ** 2).toFixed(1)} MB`);
const day = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');

export const BotStatsPanel: React.FC<{ base: BotBase; canSettings: boolean }> = ({ base, canSettings }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [s, setS] = useState<BotStats | null>(null);
    const [limitsOpen, setLimitsOpen] = useState(false);
    const [lim, setLim] = useState<BotLimits>({});
    const [purgeOpen, setPurgeOpen] = useState(false);
    const [before, setBefore] = useState('');
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.botStats(base).then(setS).catch(() => setS(null)), [base]);
    useEffect(() => { load(); const t = window.setInterval(load, 60000); return () => window.clearInterval(t); }, [load]);
    const run = async (fn: () => Promise<unknown>, ok: string) => {
        setBusy(true);
        try { await fn(); enqueueSnackbar(ok, { variant: 'success' }); await load(); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
        finally { setBusy(false); }
    };
    if (!s) return null;
    const c = s.counts, m = s.limits.meta;
    const n = (v: number) => v.toLocaleString('he-IL');
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2, display: 'grid', gap: 1.5 }} data-testid="bot-stats">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ me: 1 }}>הודעות שהבוט שלח</Typography>
                {([['היום', c.today], ['24 שעות', c.h24], ['7 ימים', c.d7], ['30 יום', c.d30], ['החודש', c.month], ['סה״כ', c.total]] as const).map(([l, v]) => (
                    <Chip key={l} size="small" variant="outlined" label={<span>{l}: <b>{n(v)}</b></span>} data-testid={`bot-count-${l}`} />
                ))}
                {c.failed_24h > 0 && <Chip size="small" color="error" variant="outlined" label={`נכשלו ב-24 שעות: ${n(c.failed_24h)}`} />}
                <Tooltip title="בלי השיחות של הסימולטור"><Typography variant="caption" color="text.secondary">ⓘ</Typography></Tooltip>
            </Box>

            <Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 0.5 }}>
                    <Typography variant="subtitle2" sx={{ flex: 1 }}>מגבלות שליחה</Typography>
                    {canSettings && s.limits.provider === 'meta' && <Button size="small" startIcon={<MetaIcon />} disabled={busy}
                        onClick={() => run(() => api.botLimitsMeta(base), 'המגבלות נקראו מ-Meta')} data-testid="bot-limits-meta">קריאה מ-Meta</Button>}
                    {canSettings && <Button size="small" startIcon={<LimitsIcon />} onClick={() => { setLim(s.limits.manual); setLimitsOpen(true); }} data-testid="bot-limits-edit">הגדרה ידנית</Button>}
                </Box>
                {m && <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 0.5 }}>
                    Meta ({day(m.at)}): {m.display_phone ? <bdi dir="ltr">{m.display_phone}</bdi> : null} {m.verified_name ? `· ${m.verified_name}` : ''}
                    {m.tier ? ` · מגבלה: ${m.tier_he}` : ''}{m.quality ? ` · איכות המספר: ${m.quality_he}` : ''}{m.throughput ? ` · קצב: ${m.throughput}` : ''}
                    {m.name_status ? ` · שם: ${m.name_status}` : ''}
                </Typography>}
                {s.limits.rows.length ? s.limits.rows.map(r => (
                    <Tooltip key={r.key} title={r.hint}>
                        <Box sx={{ mb: 0.75 }} data-testid={`bot-limit-${r.key}`}>
                            <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 1 }}>
                                <Typography variant="body2">{r.label} <Typography component="span" variant="caption" color="text.secondary">({r.source === 'meta' ? 'מ-Meta' : 'ידני'})</Typography></Typography>
                                <Typography variant="body2" fontWeight={600}>{n(r.used)} / {r.limit != null ? n(r.limit) : 'ללא הגבלה'}</Typography>
                            </Box>
                            {r.limit != null && <LinearProgress variant="determinate" value={Math.min(100, r.pct || 0)} sx={{ height: 6, borderRadius: 3 }}
                                color={(r.pct || 0) >= 90 ? 'error' : (r.pct || 0) >= 70 ? 'warning' : 'success'} />}
                        </Box>
                    </Tooltip>
                )) : <Typography variant="body2" color="text.secondary">
                    לא הוגדרו מגבלות.{s.limits.provider === 'meta' ? ' «קריאה מ-Meta» מביאה את מגבלת המספר מהחשבון,' : ''} או «הגדרה ידנית» — ואז יוצג כמה נוצל.
                </Typography>}
            </Box>

            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="body2" sx={{ flex: 1 }}>
                    קבצים שמורים בשיחות: <b>{n(s.files.with_content)}</b> ({mb(s.files.bytes)}){s.files.oldest ? ` · הישן מ-${day(s.files.oldest)}` : ''}
                    {s.files.files > s.files.with_content ? ` · ${n(s.files.files - s.files.with_content)} בלי תוכן (נוקו / לא נשמרו)` : ''}
                </Typography>
                {canSettings && <Button size="small" color="warning" startIcon={<PurgeIcon />} disabled={!s.files.with_content}
                    onClick={() => { setBefore(''); setPurgeOpen(true); }} data-testid="bot-purge">ניקוי קבצים…</Button>}
            </Box>

            <Dialog open={limitsOpen} onClose={() => setLimitsOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>מגבלות שליחה — הגדרה ידנית</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 1.5, pt: '8px !important' }}>
                    <Typography variant="body2" color="text.secondary">ריק = בלי מגבלה. מגבלת האנשים ביממה מ-Meta (אם נקראה) גוברת על הערך הידני.</Typography>
                    {([['daily_people', 'אנשים שהבוט פונה אליהם ראשון ביממה'], ['daily_messages', 'הודעות ביממה'], ['monthly_messages', 'הודעות בחודש']] as const).map(([k, l]) => (
                        <TextField key={k} size="small" type="number" label={l} value={lim[k] ?? ''} inputProps={{ min: 0 }}
                            onChange={e => setLim({ ...lim, [k]: e.target.value === '' ? null : Number(e.target.value) })} />
                    ))}
                    <TextField size="small" label="הערה (למשל: מנוי Green-API)" value={lim.note || ''} onChange={e => setLim({ ...lim, note: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setLimitsOpen(false)}>ביטול</Button>
                    <Button variant="contained" disabled={busy} onClick={async () => { if (await run(() => api.botLimits(base, lim), 'המגבלות נשמרו')) setLimitsOpen(false); }}>שמירה</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={purgeOpen} onClose={() => setPurgeOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>ניקוי קבצים</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 1.5, pt: '8px !important' }}>
                    <Typography variant="body2">התוכן של כל הקבצים שהתקבלו <b>לפני התאריך</b> יימחק מהפורטל. השיחות עצמן נשארות במלואן — עם שם הקובץ, הגודל והסטטוס.</Typography>
                    <TextField size="small" type="date" label="לפני תאריך" value={before} onChange={e => setBefore(e.target.value)} InputLabelProps={{ shrink: true }}
                        inputProps={{ 'data-testid': 'bot-purge-date', max: new Date().toISOString().slice(0, 10) }} />
                    <Alert severity="warning" icon={false}>אי אפשר לשחזר את הקבצים אחרי הניקוי.</Alert>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setPurgeOpen(false)}>ביטול</Button>
                    <Button variant="contained" color="warning" disabled={!before || busy} data-testid="bot-purge-confirm"
                        onClick={async () => {
                            setBusy(true);
                            try {
                                const r = await api.botPurgeFiles(base, before);
                                enqueueSnackbar(`נוקו ${n(r.files)} קבצים (${mb(r.bytes)})`, { variant: 'success' });
                                setPurgeOpen(false); await load();
                            } catch (e) { enqueueSnackbar(apiErrorText(e, 'הניקוי נכשל'), { variant: 'error' }); }
                            setBusy(false);
                        }}>ניקוי</Button>
                </DialogActions>
            </Dialog>
        </Paper>
    );
};
