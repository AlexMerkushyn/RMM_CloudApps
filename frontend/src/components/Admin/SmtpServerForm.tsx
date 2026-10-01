/** The fields of an SMTP server (system server or a company's own), shared by «דואר יוצא». */
import React from 'react';
import { Box, Checkbox, FormControlLabel, MenuItem, TextField } from '@mui/material';
import type { SmtpSecurity, SmtpServerIn } from '../../api/client';
import { DEFAULT_PORT, SECURITY_LABELS } from './smtpForm';

export const SmtpServerForm: React.FC<{
    value: SmtpServerIn;
    onChange: (v: SmtpServerIn) => void;
    passwordSet: boolean;
    disabled?: boolean;
    recipientsLabel?: string;
    recipientsHelp?: string;
}> = ({ value, onChange, passwordSet, disabled, recipientsLabel, recipientsHelp }) => {
    const set = <K extends keyof SmtpServerIn>(k: K, v: SmtpServerIn[K]) => onChange({ ...value, [k]: v });
    const setSecurity = (sec: SmtpSecurity) => {
        // a port that was the default of the old mode follows the new mode
        const port = Object.values(DEFAULT_PORT).includes(value.port) ? DEFAULT_PORT[sec] : value.port;
        onChange({ ...value, security: sec, port });
    };
    const noAuth = !value.username?.trim();
    const emailBad = !!value.sender_email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value.sender_email.trim());
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '2fr 1fr' } }}>
            <TextField label="שרת SMTP" required size="small" value={value.host} disabled={disabled} onChange={e => set('host', e.target.value)}
                placeholder="smtp.office365.com" inputProps={{ dir: 'ltr', 'data-testid': 'smtp-host' }} />
            <TextField label="פורט" required size="small" type="number" value={value.port} disabled={disabled}
                onChange={e => set('port', Number(e.target.value) || 0)} inputProps={{ dir: 'ltr', min: 1, max: 65535 }} />
            <TextField select label="אבטחת החיבור" size="small" value={value.security} disabled={disabled}
                onChange={e => setSecurity(e.target.value as SmtpSecurity)} sx={{ gridColumn: { md: '1 / -1' } }}
                SelectProps={{ inputProps: { 'data-testid': 'smtp-security' } }}>
                {(Object.keys(SECURITY_LABELS) as SmtpSecurity[]).map(k => <MenuItem key={k} value={k}>{SECURITY_LABELS[k]}</MenuItem>)}
            </TextField>
            <TextField label="שם משתמש" size="small" value={value.username || ''} disabled={disabled} onChange={e => set('username', e.target.value)}
                inputProps={{ dir: 'ltr', autoComplete: 'off' }} helperText={noAuth ? 'ריק = שליחה בלי התחברות (relay)' : undefined} />
            <TextField label="סיסמה" size="small" type="password" value={value.password || ''} disabled={disabled || noAuth || value.clear_password}
                onChange={e => set('password', e.target.value)} inputProps={{ dir: 'ltr', autoComplete: 'new-password' }}
                placeholder={passwordSet ? '•••••••• (שמורה)' : ''} helperText={passwordSet ? 'ריק = להשאיר את הסיסמה השמורה' : 'נשמרת מוצפנת ולא מוצגת'} />
            <TextField label="כתובת השולח" required size="small" value={value.sender_email} disabled={disabled} error={emailBad}
                onChange={e => set('sender_email', e.target.value)} inputProps={{ dir: 'ltr' }} placeholder="noreply@example.com"
                helperText={emailBad ? 'כתובת לא תקינה' : 'חלק מהשרתים מחייבים שתהיה זהה לשם המשתמש'} />
            <TextField label="שם השולח" size="small" value={value.sender_name || ''} disabled={disabled} onChange={e => set('sender_name', e.target.value)}
                placeholder="פורטל השירות" inputProps={{ maxLength: 120 }} />
            {recipientsLabel && (
                <TextField label={recipientsLabel} size="small" value={value.recipients || ''} disabled={disabled} onChange={e => set('recipients', e.target.value)}
                    inputProps={{ dir: 'ltr' }} helperText={recipientsHelp} sx={{ gridColumn: { md: '1 / -1' } }} />
            )}
            <Box sx={{ gridColumn: { md: '1 / -1' }, display: 'flex', gap: 2, flexWrap: 'wrap' }}>
                <FormControlLabel disabled={disabled} label="לבדוק את תעודת השרת (מומלץ)"
                    control={<Checkbox checked={value.verify_certs} onChange={e => set('verify_certs', e.target.checked)} />} />
                {passwordSet && !noAuth && (
                    <FormControlLabel disabled={disabled} label="למחוק את הסיסמה השמורה"
                        control={<Checkbox checked={!!value.clear_password} onChange={e => set('clear_password', e.target.checked)} />} />
                )}
            </Box>
        </Box>
    );
};
