/**
 * A person's word on one finding (owner 2026-10-17, backend services/domain_overrides.py):
 * «מקובל — כך צריך להיות» (out of the level, the score and the e-mails), «שינוי רמה», «לא לשלוח במייל».
 * Bound to the finding's text: when it changes (another target / record), it alerts again.
 */
import React, { useState } from 'react';
import {
    Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, Radio, RadioGroup, TextField, Typography,
} from '@mui/material';
import type { Finding, OverrideMode } from '../../types/domain';

const UNTIL = [{ v: '', l: 'לתמיד' }, { v: '30', l: '30 יום' }, { v: '90', l: '90 יום' }, { v: '365', l: 'שנה' }];
const plus = (days: string) => (days ? new Date(Date.now() + Number(days) * 86400000).toISOString().slice(0, 10) : null);

export const OverrideDialog: React.FC<{ finding: Finding | null; initial?: OverrideMode; onClose: () => void;
    onSave: (mode: OverrideMode | 'none', level: string | null, note: string, until: string | null) => Promise<void> }> = ({ finding, initial, onClose, onSave }) => {
    const [mode, setMode] = useState<OverrideMode>('accepted');
    const [level, setLevel] = useState('info');
    const [note, setNote] = useState('');
    const [until, setUntil] = useState('');
    const [busy, setBusy] = useState(false);
    const [seen, setSeen] = useState<Finding | null>(null);
    if (finding !== seen) {                       // a new opening: start from the finding's override
        setSeen(finding);
        if (finding) {
            setMode(finding.override?.mode || initial || 'accepted');
            setLevel(finding.override?.level || 'info');
            setNote(finding.override?.note || '');
            setUntil('');
        }
    }
    const save = async (m: OverrideMode | 'none') => {
        setBusy(true);
        try { await onSave(m, m === 'level' ? level : null, note, m === 'accepted' ? plus(until) : null); } finally { setBusy(false); }
    };
    return (
        <Dialog open={!!finding} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>מה לעשות עם הממצא?</DialogTitle>
            {finding && <DialogContent dividers sx={{ display: 'grid', gap: 1.5 }}>
                <Box sx={{ p: 1, borderRadius: 1, bgcolor: 'action.hover' }}>
                    <Typography variant="body2" fontWeight={600}>{finding.title}</Typography>
                    {finding.detail && <Typography variant="caption" dir="auto" component="div" color="text.secondary" sx={{ wordBreak: 'break-word' }}>{finding.detail}</Typography>}
                </Box>
                <RadioGroup value={mode} onChange={e => setMode(e.target.value as OverrideMode)}>
                    <FormControlLabel value="accepted" control={<Radio />} data-testid="ov-accepted" label={<Box><b>מקובל — כך צריך להיות</b>
                        <Typography variant="caption" component="div" color="text.secondary">לא מוריד מהציון, לא נחשב ברמה ולא נשלח במייל. מוצג בנפרד ב«מקובלים».</Typography></Box>} />
                    <FormControlLabel value="level" control={<Radio />} data-testid="ov-level" label={<Box><b>שינוי רמה</b>
                        <Typography variant="caption" component="div" color="text.secondary">למשל מ«דורש טיפול» ל«מידע» — הציון והמיילים לפי הרמה החדשה.</Typography></Box>} />
                    <FormControlLabel value="mute" control={<Radio />} data-testid="ov-mute" label={<Box><b>לא לשלוח במייל</b>
                        <Typography variant="caption" component="div" color="text.secondary">נשאר בפורטל ובציון כמו שהוא — רק המיילים לא יזכירו אותו.</Typography></Box>} />
                </RadioGroup>
                {mode === 'level' && <TextField select size="small" label="רמה חדשה" value={level} onChange={e => setLevel(e.target.value)}>
                    <MenuItem value="action">דורש טיפול</MenuItem><MenuItem value="improve">מומלץ לשפר</MenuItem><MenuItem value="info">מידע</MenuItem>
                </TextField>}
                {mode === 'accepted' && <TextField select size="small" label="עד מתי" value={until} onChange={e => setUntil(e.target.value)}>
                    {UNTIL.map(u => <MenuItem key={u.v} value={u.v}>{u.l}</MenuItem>)}
                </TextField>}
                <TextField size="small" label="הערה (למה)" value={note} onChange={e => setNote(e.target.value)} inputProps={{ maxLength: 500 }} placeholder="למשל: רשומת DKIM של SMTP2GO, בשימוש" />
                <Alert severity="info" icon={false}>אם הממצא ישתנה (יעד אחר, רשומה אחרת) — הוא יופיע ויתריע שוב.</Alert>
                {finding.override && <Typography variant="caption" color="text.secondary">
                    כרגע: {finding.override.mode === 'accepted' ? 'מקובל' : finding.override.mode === 'level' ? 'רמה שונתה' : 'לא נשלח במייל'}
                    {finding.override.by ? ` · ${finding.override.by}` : ''}{finding.override.at ? ` · ${new Date(finding.override.at).toLocaleDateString('he-IL')}` : ''}
                    {finding.override.until ? ` · עד ${new Date(finding.override.until).toLocaleDateString('he-IL')}` : ''}</Typography>}
            </DialogContent>}
            <DialogActions>
                {finding?.override && <Button color="warning" disabled={busy} onClick={() => save('none')} sx={{ me: 'auto' }}>ביטול הסימון</Button>}
                <Button onClick={onClose}>סגירה</Button>
                <Button variant="contained" disabled={busy} onClick={() => save(mode)} data-testid="ov-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};
