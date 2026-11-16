/**
 * «עוזר קולי» → «תסריט וטקסטים»: the steps of the live dialog (C) — order, switches, a note per step and the owner's own questions
 * (owner 2026-11-15). The backend builds the assistant's instructions from this list (config.dialog_steps); opening the ticket is always last.
 */
import React from 'react';
import { Box, Button, Chip, FormControl, IconButton, InputLabel, MenuItem, Paper, Select, Switch, TextField, Tooltip, Typography } from '@mui/material';
import { Add as AddIcon, ArrowDownward as DownIcon, ArrowUpward as UpIcon, DeleteOutline as DeleteIcon } from '@mui/icons-material';
import type { VaConfig, VaSettings, VaStep } from '../../types/voiceAi';

const HINTS: Record<string, string> = {
    identity: 'מאשרת את המתקשר המזוהה, או שואלת שם וחברה. כבוי — מתחילה ישר מהבעיה (השם והחברה נלקחים מהמספר, אם הוא מוכר).',
    problem: 'הלב של הקריאה — תמיד פעיל. אם התיאור לא ברור, שואלת שאלת הבהרה אחת.',
    callback: 'מציעה את המספר שממנו מתקשרים. כבוי — הקריאה נפתחת עם המספר המזוהה (למספר חסוי היא תמיד שואלת).',
    email: 'מתי לשאול כתובת מייל.',
    summary: 'מסכמת את הקריאה במשפט ושואלת אם נכון. כבוי — פותחת את הקריאה מיד אחרי השלב האחרון.',
};

const newKey = () => `c_${Math.random().toString(36).slice(2, 10).padEnd(8, '0')}`;

export const VaSteps: React.FC<{ s: VaSettings; cfg: VaConfig; ro: boolean; onChange: (steps: VaStep[], askEmail?: VaConfig['dialog']['ask_email']) => void }> = (
    { s, cfg, ro, onChange }) => {
    const steps = cfg.steps;
    const cat = s.catalog.steps;
    const own = steps.filter(st => !cat[st.key]).length;
    const put = (i: number, patch: Partial<VaStep>) => onChange(steps.map((st, j) => j === i ? { ...st, ...patch } : st));
    const move = (i: number, d: -1 | 1) => {
        const next = [...steps];
        [next[i], next[i + d]] = [next[i + d], next[i]];
        onChange(next);
    };
    const add = () => {
        const at = steps.findIndex(st => st.key === 'summary');
        const next = [...steps];
        next.splice(at < 0 ? next.length : at, 0, { key: newKey(), on: true, label: '', ask: '' });
        onChange(next);
    };
    const isActive = (st: VaStep) => st.on && !(st.key === 'email' && cfg.dialog.ask_email === 'never');
    const numbers = steps.reduce<number[]>((acc, st) => [...acc, (acc.length ? Math.max(...acc) : 0) + (isActive(st) ? 1 : 0)], []);
    const last = numbers.length ? numbers[numbers.length - 1] : 0;
    return (
        <Box sx={{ display: 'grid', gap: 1 }} data-testid="va-steps">
            {steps.map((st, i) => {
                const builtIn = cat[st.key];
                const email = st.key === 'email';
                const active = isActive(st);
                return (
                    <Paper key={st.key} variant="outlined" sx={{ p: 1.5, display: 'grid', gap: 1, opacity: active ? 1 : 0.6 }} data-testid={`va-step-${st.key}`}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                            <Chip size="small" label={active ? numbers[i] : '—'} color={active ? 'primary' : 'default'} sx={{ minWidth: 32 }} />
                            <Typography sx={{ fontWeight: 600, flex: 1, minWidth: 160 }}>{builtIn ? builtIn.label : (st.label || 'שאלה חדשה')}</Typography>
                            {!builtIn && <Chip size="small" variant="outlined" label="שאלה שלכם" />}
                            {!ro && <>
                                <Tooltip title="למעלה"><span><IconButton size="small" disabled={i === 0} onClick={() => move(i, -1)} aria-label="למעלה"><UpIcon fontSize="small" /></IconButton></span></Tooltip>
                                <Tooltip title="למטה"><span><IconButton size="small" disabled={i === steps.length - 1} onClick={() => move(i, 1)} aria-label="למטה"><DownIcon fontSize="small" /></IconButton></span></Tooltip>
                                {!builtIn && <Tooltip title="מחיקה"><IconButton size="small" onClick={() => onChange(steps.filter((_x, j) => j !== i))} aria-label="מחיקה" data-testid={`va-step-del-${st.key}`}><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                            </>}
                            {email
                                ? <FormControl size="small" sx={{ width: 240 }}><InputLabel>לשאול כתובת מייל</InputLabel>
                                    <Select label="לשאול כתובת מייל" value={st.on ? cfg.dialog.ask_email : 'never'} disabled={ro}
                                        onChange={e => { const v = e.target.value as VaConfig['dialog']['ask_email']; onChange(steps.map((x, j) => j === i ? { ...x, on: v !== 'never' } : x), v); }}>
                                        <MenuItem value="never">לא לשאול (השלב כבוי)</MenuItem>
                                        <MenuItem value="unknown">רק כשהמתקשר לא מזוהה</MenuItem>
                                        <MenuItem value="always">תמיד</MenuItem>
                                    </Select></FormControl>
                                : <Tooltip title={builtIn?.locked ? 'השלב הזה תמיד פעיל' : (st.on ? 'כיבוי השלב' : 'הפעלת השלב')}>
                                    <span><Switch checked={st.on} disabled={ro || !!builtIn?.locked} onChange={e => put(i, { on: e.target.checked })}
                                        slotProps={{ input: { 'aria-label': 'שלב פעיל', ...({ 'data-testid': `va-step-on-${st.key}` } as object) } }} /></span>
                                </Tooltip>}
                        </Box>
                        {builtIn && <Typography variant="body2" color="text.secondary">{HINTS[st.key]}</Typography>}
                        {builtIn
                            ? <TextField size="small" label="הנחיה נוספת לשלב (לא חובה)" value={st.note || ''} disabled={ro} onChange={e => put(i, { note: e.target.value })}
                                slotProps={{ htmlInput: { maxLength: 300 } }} placeholder={st.key === 'problem' ? 'למשל: לשאול אם הבעיה במחשב אחד או בכולם' : ''} />
                            : <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr', md: '1fr 2fr' } }}>
                                <TextField size="small" label="שם השדה בקריאה" value={st.label || ''} disabled={ro} onChange={e => put(i, { label: e.target.value })}
                                    slotProps={{ htmlInput: { maxLength: 60, 'data-testid': `va-step-label-${st.key}` } }} placeholder="למשל: מזהה AnyDesk" />
                                <TextField size="small" label="מה לשאול" value={st.ask || ''} disabled={ro} onChange={e => put(i, { ask: e.target.value })} required
                                    error={!(st.ask || '').trim()} helperText={!(st.ask || '').trim() ? 'בלי שאלה השלב לא יישמר' : 'העוזרת שואלת במילים שלה; התשובה נכנסת לפרטי הקריאה'}
                                    slotProps={{ htmlInput: { maxLength: 300, 'data-testid': `va-step-ask-${st.key}` } }} placeholder="למשל: מה מספר ה-AnyDesk שמופיע במחשב?" />
                            </Box>}
                    </Paper>
                );
            })}
            <Paper variant="outlined" sx={{ p: 1.5, display: 'flex', alignItems: 'center', gap: 1, bgcolor: 'action.hover' }}>
                <Chip size="small" label={last + 1} color="primary" sx={{ minWidth: 32 }} />
                <Typography sx={{ fontWeight: 600 }}>פתיחת הקריאה וסיום</Typography>
                <Typography variant="body2" color="text.secondary">— תמיד השלב האחרון</Typography>
            </Paper>
            {!ro && <Box><Button size="small" variant="outlined" startIcon={<AddIcon />} onClick={add} disabled={own >= s.catalog.max_own_steps} data-testid="va-step-add">
                הוספת שאלה</Button>
                {own >= s.catalog.max_own_steps && <Typography variant="caption" color="text.secondary" sx={{ ml: 1 }}>עד {s.catalog.max_own_steps} שאלות משלכם</Typography>}
            </Box>}
        </Box>
    );
};
