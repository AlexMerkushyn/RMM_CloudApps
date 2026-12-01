/**
 * «שליחת מייל ללקוח» in the «המתנה» window (owner 2026-12-01: «при переводе тикета в המתנה и выборе אין מענה ללקוח должна появляться
 * галочка отправить мейл клиенту»). Shown for the wait reasons of the module's settings (`t.wait_mail.reasons`, «אין מענה מהלקוח» by
 * default). The contact's e-mail from «עובדים» is filled in and marked; it may be replaced, or typed when there is none — for this one
 * send only (never saved to «עובדים»). The text is the «תיאור» of the window (a ready template fills it); the server sends it as a
 * reply to the customer — in «התכתבות» and in Priority — and by e-mail with the sender's «חתימה למיילים» (POST …/state with `mail`).
 */
import React, { useEffect, useState } from 'react';
import { Box, Checkbox, FormControlLabel, TextField, Typography } from '@mui/material';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { SignaturePreview, TemplatePick } from './SvcComposer';
import { SVC } from './svcStyle';
import { EMAIL, waitMailTemplate, type WaitMail } from './svcWaitMailUtil';


export const WaitMailBox: React.FC<{ t: SvcTicketCard; value: WaitMail; onChange: (m: WaitMail) => void; text: string; onText: (s: string) => void }> = ({ t, value, onChange, text, onText }) => {
    const wm = t.wait_mail;
    const [sig, setSig] = useState<string | null>(null);
    useEffect(() => {
        if (!value.on || sig !== null) return;
        api.mySignature().then(s => setSig(s.preview || '')).catch(() => setSig(''));
    }, [value.on, sig]);
    if (!wm) return null;
    const contact = wm.to || '';
    const to = value.to.trim();
    const own = !!contact && to.toLowerCase() === contact.toLowerCase();
    const bad = !!to && !EMAIL.test(to);
    const tick = (on: boolean) => {
        onChange({ on, to: value.to || contact });
        if (on && !text.trim()) { const tp = waitMailTemplate(t); if (tp) onText(tp); }
    };
    return (
        <Box sx={{ border: 1, borderColor: value.on ? '#81D4FA' : SVC.border, bgcolor: value.on ? '#F3FAFE' : 'transparent', borderRadius: 2, px: 1.5, py: 0.75 }} data-testid="svc-wait-mail-box">
            <FormControlLabel sx={{ m: 0 }} disabled={!!wm.why}
                control={<Checkbox size="small" checked={value.on} onChange={e => tick(e.target.checked)} inputProps={{ 'data-testid': 'svc-wait-mail' } as object} />}
                label={<Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>שליחת מייל ללקוח</Typography>} />
            {wm.why && <Typography sx={{ fontSize: 12.5, color: 'error.main' }} data-testid="svc-wait-mail-why">{wm.why}</Typography>}
            {value.on && <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25, mt: 0.75, mb: 0.5 }}>
                <TextField size="small" label="אל" value={value.to} onChange={e => onChange({ ...value, to: e.target.value })} error={bad}
                    onFocus={e => e.target.select()}
                    helperText={bad ? 'כתובת המייל לא תקינה' : own ? 'המייל של איש הקשר ב«עובדים» — אפשר להחליף אותו לשליחה הזאת בלבד'
                        : contact ? 'כתובת לשליחה הזאת בלבד — לא נשמרת ב«עובדים»' : 'לאיש הקשר אין מייל ב«עובדים» — מקלידים כתובת לשליחה הזאת'}
                    sx={own ? { '& .MuiOutlinedInput-root': { bgcolor: SVC.sky, fontWeight: 600 } } : undefined}
                    inputProps={{ dir: 'ltr', maxLength: 254, 'data-testid': 'svc-wait-mail-to' }} />
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <TemplatePick templates={t.templates} onPick={onText} testId="svc-wait-mail-template" outlined />
                    <Typography sx={{ fontSize: 12.5, color: 'text.secondary', flex: '1 1 160px' }}>ממלאת את «תיאור» — אפשר לערוך לפני השמירה</Typography>
                </Box>
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                    «תיאור» הוא גוף המייל. הוא יישלח עם החתימה שלך, יופיע ב«התכתבות» כמו תשובה ללקוח, ותשובת הלקוח תחזור לקריאה.</Typography>
                <SignaturePreview html={sig} />
            </Box>}
        </Box>
    );
};
