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
import type { TpChangeItem, TpRestrictions, TpRestRoute } from '../../types/telephony';
import { TpRestChange } from './TpRestChange';
import { Dialog, DialogActions, DialogContent, DialogTitle, IconButton, TextField } from '@mui/material';
import { Add as AddIcon, Edit as EditIcon, Undo as UndoIcon } from '@mui/icons-material';
import { apiErrorText } from '../../utils/passwords';

const KIND: Record<string, { label: string; color: 'default' | 'success' | 'warning' | 'error' }> = {
    emergency: { label: 'חירום — לא משתנה', color: 'default' }, open: { label: 'ללא PIN', color: 'warning' }, pin: { label: 'דורש PIN', color: 'success' },
};
const patternText = (p: TpRestRoute['patterns'][number]) => (typeof p === 'string' ? p : `${p.prefix ? `${p.prefix}|` : ''}${p.pattern}${p.prepend ? ` → ${p.prepend}+` : ''}`);
const REASON: Record<string, string> = {
    not_configured: 'החיבור למרכזייה לא הוגדר או כבוי.', helper_outdated: 'גרסת ה-helper בשרת הטלפוניה ישנה — נדרשת גרסה 5 ומעלה כדי להציג את ההגבלות.',
    rate_limited: 'שרת הטלפוניה מגביל את תדירות הבקשות — נסו שוב בעוד כמה שניות.',
};

const PATTERN_RE = /^[0-9XZN.+*[\]\-!]{1,32}$/;

const PatternsEditor: React.FC<{ route: TpRestRoute; onClose: () => void; onReview: (item: TpChangeItem) => void }> = ({ route, onClose, onReview }) => {
    const [list, setList] = useState<string[]>(route.patterns.map(p => (typeof p === 'string' ? p : p.pattern)));
    const [text, setText] = useState('');
    const add = () => {
        const v = text.trim();
        if (v && PATTERN_RE.test(v) && !list.includes(v)) { setList([...list, v].sort()); setText(''); }
    };
    const bad = text.trim() !== '' && !PATTERN_RE.test(text.trim());
    return (
        <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>תבניות חיוג בניתוב {route.name}</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 1.5 }}>
                <Typography variant="body2" color="text.secondary">
                    X = ספרה, Z = 1–9, N = 2–9, נקודה = עוד ספרות, [2-9] = טווח. {route.kind === 'pin' ? 'לניתוב הזה יש PIN, לכן חיוג לחו״ל מותר.' : 'הניתוב הזה ללא PIN: המרכזייה תסרב לתבנית שפותחת חיוג לחו״ל או למספרי תשלום (1-9xx).'}
                </Typography>
                <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }} dir="ltr">{list.map(p => <Chip key={p} label={p} onDelete={() => setList(list.filter(x => x !== p))} />)}</Box>
                <Box sx={{ display: 'flex', gap: 1 }}>
                    <TextField size="small" label="תבנית חדשה" value={text} error={bad} helperText={bad ? 'תווים מותרים: 0-9 X Z N . + * [ ] - !' : ' '} onChange={e => setText(e.target.value)}
                        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); add(); } }} slotProps={{ htmlInput: { dir: 'ltr', maxLength: 32, 'data-testid': 'tp-rest-pattern' } }} />
                    <IconButton onClick={add} disabled={!text.trim() || bad} aria-label="הוספה"><AddIcon /></IconButton>
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={list.length === 0} onClick={() => onReview({ op: 'route.patterns.set', args: { route: route.name, patterns: list }, title: route.name })} data-testid="tp-rest-review">בדיקה והמשך</Button>
            </DialogActions>
        </Dialog>
    );
};

const NumberEditor: React.FC<{ title: string; label: string; value: number | null; min: number; max: number; onClose: () => void; onReview: (n: number) => void }> = ({ title, label, value, min, max, onClose, onReview }) => {
    const [n, setN] = useState(String(value ?? ''));
    const num = Number(n);
    const ok = n !== '' && Number.isInteger(num) && num >= min && num <= max;
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
            <DialogTitle>{title}</DialogTitle>
            <DialogContent><TextField autoFocus size="small" type="number" label={label} value={n} onChange={e => setN(e.target.value)} sx={{ mt: 1 }} slotProps={{ htmlInput: { min, max, 'data-testid': 'tp-rest-number' } }} helperText={`${min}–${max}`} /></DialogContent>
            <DialogActions><Button onClick={onClose}>ביטול</Button><Button variant="contained" disabled={!ok} onClick={() => onReview(num)} data-testid="tp-rest-review">בדיקה והמשך</Button></DialogActions>
        </Dialog>
    );
};

const F2bEditor: React.FC<{ init: { jail: string; bantime_s: number | null; findtime_s: number | null; maxretry: number | null }; onClose: () => void; onReview: (args: Record<string, unknown>) => void }> = ({ init, onClose, onReview }) => {
    const [v, setV] = useState({ bantime_s: String(init.bantime_s ?? ''), findtime_s: String(init.findtime_s ?? ''), maxretry: String(init.maxretry ?? '') });
    const f = (k: 'bantime_s' | 'findtime_s' | 'maxretry', lo: number, hi: number) => { const n = Number(v[k]); return v[k] !== '' && Number.isInteger(n) && n >= lo && n <= hi; };
    const ok = f('bantime_s', 60, 604800) && f('findtime_s', 60, 86400) && f('maxretry', 1, 50);
    const changed = (['bantime_s', 'findtime_s', 'maxretry'] as const).filter(k => Number(v[k]) !== (init[k] ?? NaN));
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
            <DialogTitle>fail2ban — {init.jail}</DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 1.5, pt: 1 }}>
                <TextField size="small" type="number" label="משך חסימה (שניות)" value={v.bantime_s} onChange={e => setV({ ...v, bantime_s: e.target.value })} helperText="60–604800 (3600 = שעה)" />
                <TextField size="small" type="number" label="חלון זמן לספירת ניסיונות (שניות)" value={v.findtime_s} onChange={e => setV({ ...v, findtime_s: e.target.value })} helperText="60–86400" />
                <TextField size="small" type="number" label="ניסיונות כושלים עד חסימה" value={v.maxretry} onChange={e => setV({ ...v, maxretry: e.target.value })} helperText="1–50" />
                <Alert severity="info">מחליפים רק את השדות ששונו. בזמן החלפת סיסמה למספר (עד 30 דקות) המרכזייה תדחה את השינוי.</Alert>
            </DialogContent>
            <DialogActions><Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={!ok || changed.length === 0} onClick={() => onReview({ jail: init.jail, ...Object.fromEntries(changed.map(k => [k, Number(v[k])])) })}>בדיקה והמשך</Button></DialogActions>
        </Dialog>
    );
};

export const TpRestrictionsPanel: React.FC<{ canWrite?: boolean }> = ({ canWrite = false }) => {
    const [edit, setEdit] = useState<{ kind: 'route'; route: TpRestRoute } | { kind: 'trunk'; id: number; name: string; value: number | null } | { kind: 'ext'; ext: string; name: string; value: number | null } | null>(null);
    const [review, setReview] = useState<TpChangeItem[] | null>(null);
    const [confirmWord, setConfirmWord] = useState<string | undefined>(undefined);
    const [f2b, setF2b] = useState<{ jail: string; bantime_s: number | null; findtime_s: number | null; maxretry: number | null } | null>(null);
    const startReview = (items: TpChangeItem[], word?: string) => { setConfirmWord(word); setReview(items); };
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
    const w = canWrite && (d.helper_version ?? 0) >= 6;
    const w7 = canWrite && (d.helper_version ?? 0) >= 7;
    const locked = !!d.lockdown?.on;
    return (
        <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 2 }} data-testid="tp-restrictions">
            {head}
            <Typography variant="body2" color="text.secondary">מה מגביל את המרכזייה עכשיו, כפי שהיא מדווחת. הקודי PIN אינם מוצגים לעולם — רק מספרם. {canWrite ? ((d.helper_version ?? 0) >= 6 ? 'עריכה: כל שינוי מוצג קודם בתצוגה מקדימה, דורש סיבה ואישור, מתועד וניתן לביטול.' : 'לעריכה מהפורטל נדרש helper בגרסה 6 ומעלה — כרגע התצוגה לקריאה בלבד.') : 'התצוגה לקריאה בלבד (לעריכה נדרשת הרשאת עריכה ל«הגבלות המרכזייה»).'}</Typography>
            {(w7 || locked) && <Alert severity={locked ? 'error' : 'warning'} data-testid="tp-rest-lockdown" action={w7 ? (locked
                ? <Button color="inherit" size="small" variant="outlined" onClick={() => startReview([{ op: 'lockdown', args: { on: false }, title: 'lockdown' }])} data-testid="tp-rest-unlock">ביטול הכפתור האדום</Button>
                : <Button color="error" size="small" variant="contained" onClick={() => startReview([{ op: 'lockdown', args: { on: true }, title: 'lockdown' }], 'נעילה')} data-testid="tp-rest-lock">כפתור אדום — חסימת כל השיחות היוצאות</Button>) : undefined}>
                {locked ? `הכפתור האדום פעיל${d.lockdown?.since ? ` מ-${new Date(d.lockdown.since).toLocaleString('he-IL')}` : ''} — כל השיחות היוצאות חסומות (חירום, נכנסות ופנימיות עובדות).` : 'במקרה חירום (חשד לפריצה, חיוגים לא מוכרים) אפשר לחסום מיד את כל השיחות היוצאות. חירום 100/101/102/112, שיחות נכנסות ופנימיות ושיחות פעילות לא מושפעות.'}
            </Alert>}
            <Box>
                <Typography fontWeight={600} sx={{ mb: 0.5 }}>ניתובי שיחות יוצאות (לפי סדר הבדיקה)</Typography>
                <Table size="small"><TableHead><TableRow><TableCell>#</TableCell><TableCell>ניתוב</TableCell><TableCell>מה מותר לחייג</TableCell><TableCell>קווים</TableCell><TableCell>PIN</TableCell>{w && <TableCell />}</TableRow></TableHead>
                    <TableBody>{(d.routes ?? []).map(r => (
                        <TableRow key={r.id} data-testid="tp-rest-route">
                            <TableCell>{(r.order ?? 0) + 1}</TableCell><TableCell>{r.name}</TableCell>
                            <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{r.emergency ? '—' : <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>{r.patterns.map((p, i) => <Chip key={i} size="small" variant="outlined" label={patternText(p)} />)}</Box>}</TableCell>
                            <TableCell>{r.trunks.join(' ← ')}</TableCell>
                            <TableCell><Chip size="small" label={KIND[r.kind]?.label ?? r.kind} color={KIND[r.kind]?.color ?? 'default'} /></TableCell>
                            {w && <TableCell>{!r.emergency && <IconButton size="small" aria-label="עריכה" onClick={() => setEdit({ kind: 'route', route: r })} data-testid="tp-rest-edit-route"><EditIcon fontSize="small" /></IconButton>}</TableCell>}
                        </TableRow>))}</TableBody></Table>
            </Box>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                <Box>
                    <Typography fontWeight={600} sx={{ mb: 0.5 }}>קווים (טראנקים) — מגבלת שיחות בו-זמנית</Typography>
                    <Table size="small"><TableBody>{(d.trunks ?? []).map(t => (
                        <TableRow key={t.id}><TableCell>{t.name}</TableCell><TableCell>{t.maxchans ?? 'ללא הגבלה'}</TableCell><TableCell>{t.disabled ? <Chip size="small" color="error" label="מושבת" /> : null}</TableCell>
                            {w && <TableCell><IconButton size="small" aria-label="עריכה" onClick={() => setEdit({ kind: 'trunk', id: t.id, name: t.name, value: t.maxchans })}><EditIcon fontSize="small" /></IconButton></TableCell>}</TableRow>))}</TableBody></Table>
                    <Box sx={{ mt: 1, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Typography variant="body2" color="text.secondary">קודי PIN: {(d.pinsets ?? []).map(p => `${p.description} — ${p.pins}`).join(' · ') || 'אין'}</Typography>
                        {w7 && (d.pinsets ?? []).map(p => (
                            <React.Fragment key={p.id}>
                                <Button size="small" startIcon={<AddIcon />} onClick={() => startReview([{ op: 'pin.add', args: { pinset: p.id }, title: p.description }])} data-testid="tp-rest-pin-add">PIN חדש ל«{p.description}»</Button>
                                {p.pins > 0 && <Button size="small" color="error" onClick={() => startReview([{ op: 'pin.clear', args: { pinset: p.id }, title: p.description }], 'מחיקה')}>מחיקת כל הקודים</Button>}
                            </React.Fragment>))}
                    </Box>
                </Box>
                <Box>
                    <Typography fontWeight={600} sx={{ mb: 0.5 }}>מכשירים מותרים למספר</Typography>
                    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                        {(d.extensions ?? []).map(x => <Chip key={x.ext} size="small" variant="outlined" color={(x.max_contacts ?? 0) > 2 ? 'warning' : 'default'}
                            label={`${x.ext}${x.name ? ` ${x.name}` : ''}: ${x.max_contacts ?? '—'}`}
                            onClick={w ? () => setEdit({ kind: 'ext', ext: x.ext, name: x.name, value: x.max_contacts }) : undefined} />)}
                    </Box>
                    {wide.length > 0 && <Alert severity="info" sx={{ mt: 1 }}>{wide.length} מספרים מאפשרים יותר משני מכשירים. ההחלטה: שני מכשירים למספר (טלפון שולחני + נייד).
                        {w && <Button size="small" sx={{ ms: 1 }} onClick={() => startReview(wide.map(x => ({ op: 'ext.max_contacts.set' as const, args: { ext: x.ext, max_contacts: 2 }, title: x.ext })))} data-testid="tp-rest-all-two">הגדרת שני מכשירים לכולם</Button>}</Alert>}
                    {w && <Typography variant="caption" color="text.secondary">לחיצה על מספר משנה את מספר המכשירים המותר לו.</Typography>}
                </Box>
            </Box>
            {d.fail2ban && (d.fail2ban.jails ?? []).length > 0 && <Box data-testid="tp-rest-f2b">
                <Typography fontWeight={600} sx={{ mb: 0.5 }}>fail2ban — חסימת כתובות אחרי ניסיונות כושלים</Typography>
                <Table size="small"><TableHead><TableRow><TableCell>jail</TableCell><TableCell>משך חסימה</TableCell><TableCell>חלון</TableCell><TableCell>ניסיונות</TableCell><TableCell>חסומות</TableCell>{w7 && <TableCell />}</TableRow></TableHead>
                    <TableBody>{d.fail2ban.jails.map(j => (
                        <TableRow key={j.name}><TableCell dir="ltr" sx={{ textAlign: 'start' }}>{j.name}</TableCell><TableCell>{j.bantime_s ? `${Math.round(j.bantime_s / 60)} דק׳` : '—'}</TableCell>
                            <TableCell>{j.findtime_s ? `${Math.round(j.findtime_s / 60)} דק׳` : '—'}</TableCell><TableCell>{j.maxretry ?? '—'}</TableCell><TableCell>{j.currently_banned ?? 0}</TableCell>
                            {w7 && <TableCell><IconButton size="small" aria-label="עריכה" onClick={() => setF2b({ jail: j.name, bantime_s: j.bantime_s, findtime_s: j.findtime_s, maxretry: j.maxretry })}><EditIcon fontSize="small" /></IconButton></TableCell>}</TableRow>))}</TableBody></Table>
                {d.fail2ban.bans.length > 0 && <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 1, alignItems: 'center' }}>
                    <Typography variant="body2">כתובות חסומות עכשיו:</Typography>
                    {d.fail2ban.bans.map(b => <Chip key={`${b.jail}${b.ip}`} size="small" color="warning" dir="ltr" label={`${b.ip} (${b.jail})`}
                        onDelete={w7 ? () => startReview([{ op: 'fail2ban.unban', args: { ip: b.ip }, title: b.ip }]) : undefined} />)}
                </Box>}
            </Box>}
            {(d.changes ?? []).length > 0 && <Box>
                <Typography fontWeight={600} sx={{ mb: 0.5 }}>שינויים אחרונים</Typography>
                <Table size="small"><TableBody>{(d.changes ?? []).slice(0, 15).map(c => {
                    const id = String(c.change_id);
                    return (<TableRow key={id} sx={{ opacity: c.rolled_back ? 0.55 : 1 }}>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{c.at ? new Date(String(c.at)).toLocaleString('he-IL') : ''}</TableCell><TableCell>{String(c.by ?? '')}</TableCell>
                        <TableCell dir="ltr" sx={{ textAlign: 'start' }}>{String(c.summary ?? c.op ?? '')}</TableCell><TableCell>{String(c.reason ?? '')}</TableCell>
                        <TableCell>{c.rolled_back ? 'בוטל' : (w && c.rollbackable && c.op !== 'change.rollback'
                            ? <Button size="small" startIcon={<UndoIcon />} onClick={() => startReview([{ op: 'change.rollback', args: { change_id: id }, title: id }])}>ביטול</Button> : null)}</TableCell></TableRow>);
                })}</TableBody></Table></Box>}
            {edit?.kind === 'route' && <PatternsEditor route={edit.route} onClose={() => setEdit(null)} onReview={item => { setEdit(null); startReview([item]); }} />}
            {edit?.kind === 'trunk' && <NumberEditor title={`שיחות בו-זמנית בקו ${edit.name}`} label="מקסימום (0 = ללא הגבלה)" value={edit.value} min={0} max={50} onClose={() => setEdit(null)}
                onReview={n => { setEdit(null); startReview([{ op: 'trunk.maxchans.set', args: { trunk: edit.name, maxchans: n }, title: edit.name }]); }} />}
            {edit?.kind === 'ext' && <NumberEditor title={`מכשירים מותרים למספר ${edit.ext}`} label="מכשירים" value={edit.value} min={1} max={5} onClose={() => setEdit(null)}
                onReview={n => { setEdit(null); startReview([{ op: 'ext.max_contacts.set', args: { ext: edit.ext, max_contacts: n }, title: edit.ext }]); }} />}
            {f2b && <F2bEditor init={f2b} onClose={() => setF2b(null)} onReview={args => { setF2b(null); startReview([{ op: 'fail2ban.set', args, title: String(args.jail) }]); }} />}
            {review && <TpRestChange items={review} confirmWord={confirmWord} onClose={() => setReview(null)} onDone={() => load(true)} />}
            {d.lockdown?.on && <Alert severity="error">מצב חירום פעיל — השיחות היוצאות חסומות.</Alert>}
        </Paper>
    );
};
