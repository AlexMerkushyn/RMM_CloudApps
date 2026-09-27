import React, { useState } from 'react';
import { Alert, Box, Button, CircularProgress, Container, Paper, TextField, Typography } from '@mui/material';
import { Security as ShieldIcon } from '@mui/icons-material';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import type { LoginResponse } from '../types/mfa';
import { apiErrorText } from '../utils/passwords';

/**
 * Login: password, then — for users with two-factor on — Duo (redirect to the Universal Prompt,
 * back through /login/duo-callback). While Duo is unreachable, Creator may get a one-time code by e-mail.
 */
export const LoginPage = () => {
    const { login } = useAuth();
    const [username, setUsername] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [mfa, setMfa] = useState<LoginResponse | null>(null);
    const [emailSentTo, setEmailSentTo] = useState<string | null>(null);
    const [code, setCode] = useState('');

    const handleResponse = async (data: LoginResponse) => {
        if (data.access_token) {
            await login(data.access_token);
            return;
        }
        if (data.mfa_required && data.duo_auth_url) {
            setMfa(data);
            window.location.assign(data.duo_auth_url);   // Duo Universal Prompt; comes back to /login/duo-callback
            return;
        }
        setMfa(data);
    };

    const run = async (fn: () => Promise<void>, fallback: string) => {
        setError('');
        setLoading(true);
        try {
            await fn();
        } catch (err) {
            setError(apiErrorText(err, fallback));
        } finally {
            setLoading(false);
        }
    };

    const handleSubmit = (e: React.FormEvent) => {
        e.preventDefault();
        run(async () => handleResponse(await api.login(username.trim(), password)), 'שם משתמש או סיסמה שגויים');
    };

    const retryDuo = () => run(async () => handleResponse(await api.duoRetry(mfa!.mfa_token!)), 'Duo עדיין אינו זמין');
    const sendCode = () => run(async () => setEmailSentTo((await api.mfaEmailSend(mfa!.mfa_token!)).sent_to), 'שליחת הקוד נכשלה');
    const verifyCode = (e: React.FormEvent) => {
        e.preventDefault();
        run(async () => handleResponse(await api.mfaEmailVerify(mfa!.mfa_token!, code.trim())), 'קוד שגוי');
    };
    const restart = () => { setMfa(null); setEmailSentTo(null); setCode(''); setPassword(''); setError(''); };

    return (
        <Container maxWidth="sm" sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', minHeight: '100vh' }}>
            <Paper elevation={3} sx={{ p: 4 }}>
                <Typography variant="h4" gutterBottom align="center" sx={{ mb: 3 }}>כניסה לפורטל</Typography>
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

                {!mfa ? (
                    <form onSubmit={handleSubmit}>
                        <Box display="flex" flexDirection="column" gap={3}>
                            <TextField label="שם משתמש" fullWidth value={username} onChange={e => setUsername(e.target.value)} autoFocus
                                autoComplete="username" inputProps={{ dir: 'ltr' }} />
                            <TextField label="סיסמה" type="password" fullWidth value={password} onChange={e => setPassword(e.target.value)}
                                autoComplete="current-password" inputProps={{ dir: 'ltr' }} />
                            <Button type="submit" variant="contained" size="large" fullWidth disabled={loading || !username || !password}>
                                {loading ? <CircularProgress size={24} /> : 'כניסה'}
                            </Button>
                        </Box>
                    </form>
                ) : mfa.duo_auth_url ? (
                    <Box textAlign="center">
                        <CircularProgress sx={{ mb: 2 }} />
                        <Typography>מעביר לאימות דו-שלבי ב-Duo...</Typography>
                    </Box>
                ) : (
                    <Box display="flex" flexDirection="column" gap={2}>
                        <Alert severity="warning" icon={<ShieldIcon />}>
                            נדרש אימות דו-שלבי, אבל Duo אינו זמין כרגע.
                            {mfa.duo_error && <Typography variant="caption" component="div" dir="auto">{mfa.duo_error}</Typography>}
                        </Alert>
                        <Button variant="outlined" onClick={retryDuo} disabled={loading}>נסה שוב את Duo</Button>
                        {mfa.email_fallback ? (
                            !emailSentTo ? (
                                <Button variant="contained" onClick={sendCode} disabled={loading}>שלח לי קוד חד-פעמי במייל</Button>
                            ) : (
                                <form onSubmit={verifyCode}>
                                    <Box display="flex" flexDirection="column" gap={2}>
                                        <Typography variant="body2">נשלח קוד בן 6 ספרות אל <bdi dir="ltr">{emailSentTo}</bdi>. הקוד תקף ל-10 דקות.</Typography>
                                        <TextField label="קוד מהמייל" value={code} autoFocus autoComplete="one-time-code"
                                            onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                                            inputProps={{ dir: 'ltr', inputMode: 'numeric', style: { letterSpacing: 8, fontSize: 22, textAlign: 'center' } }} />
                                        <Button type="submit" variant="contained" disabled={loading || code.length !== 6}>
                                            {loading ? <CircularProgress size={24} /> : 'אישור'}
                                        </Button>
                                        <Button size="small" onClick={sendCode} disabled={loading}>שלח קוד חדש</Button>
                                    </Box>
                                </form>
                            )
                        ) : (
                            <Typography variant="body2" color="text.secondary">יש לפנות למנהל המערכת (Creator).</Typography>
                        )}
                        <Button size="small" color="inherit" onClick={restart}>חזרה</Button>
                    </Box>
                )}
            </Paper>
        </Container>
    );
};
