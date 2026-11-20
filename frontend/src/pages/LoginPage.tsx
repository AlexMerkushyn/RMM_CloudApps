import React, { useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Container, Dialog, DialogActions, DialogContent, DialogTitle, Paper, TextField, Typography } from '@mui/material';
import { Cloud as CloudIcon, Security as ShieldIcon } from '@mui/icons-material';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import type { LoginResponse } from '../types/mfa';
import type { SsoStatus } from '../api/client';
import { apiErrorText } from '../utils/passwords';

/**
 * Login: password, then — for users with two-factor on — Duo (redirect to the Universal Prompt,
 * back through /login/duo-callback). While Duo is unreachable, Creator may get a one-time code by e-mail.
 */
export const LoginPage = () => {
    const { login } = useAuth();
    const [username, setUsername] = useState('');
    // «שכחתי סיסמה» (owner 2026-10-22): the administrators get an e-mail; the answer never says whether the user exists
    const [forgot, setForgot] = useState<{ login: string; busy: boolean; done: string } | null>(null);
    const sendForgot = async () => {
        if (!forgot?.login.trim()) return;
        setForgot({ ...forgot, busy: true });
        try { const r = await api.forgotPassword(forgot.login.trim()); setForgot({ ...forgot, busy: false, done: r.message }); }
        catch (e) { setForgot({ ...forgot, busy: false, done: apiErrorText(e, 'הבקשה לא נשלחה — נסו שוב בעוד דקה') }); }
    };
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [mfa, setMfa] = useState<LoginResponse | null>(null);
    const [emailSentTo, setEmailSentTo] = useState<string | null>(null);
    const [code, setCode] = useState('');
    // Remote access: through the Cloudflare Tunnel the Access (Duo) identity signs in without the form
    const [sso, setSso] = useState<SsoStatus | null>(null);
    const [ssoBusy, setSsoBusy] = useState(false);
    const [ssoError, setSsoError] = useState('');
    const tried = useRef(false);

    const handleResponse = async (data: LoginResponse) => {
        if (data.token_type === 'cookie') {      // the server set the session cookie
            await login();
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

    const ssoLogin = async () => {
        setSsoBusy(true);
        setSsoError('');
        try {
            await handleResponse(await api.ssoLogin());
        } catch (err) {
            setSsoError(apiErrorText(err, 'הכניסה האוטומטית נכשלה'));
        } finally {
            setSsoBusy(false);
        }
    };
    useEffect(() => {
        if (tried.current) return;
        tried.current = true;
        api.ssoStatus().then(st => {
            setSso(st);
            try { sessionStorage.setItem('portal-ingress', st.ingress); } catch { /* private mode */ }
            let skip = false;
            try { skip = sessionStorage.getItem('sso-skip') === '1'; sessionStorage.removeItem('sso-skip'); } catch { /* private mode */ }
            if (st.sso && !skip) ssoLogin();
        }).catch(() => undefined);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    const showForm = !sso?.sso || !!sso.fallback_form || !!mfa;

    const handleSubmit = (e: React.FormEvent) => {
        e.preventDefault();
        run(async () => {
            try {
                await handleResponse(await api.login(username.trim(), password));
            } catch (err) {
                // only a 401 means a wrong name / password (the API says it in English); a server failure says what it is (apiErrorText)
                if ((err as { response?: { status?: number } })?.response?.status === 401) throw new Error('שם משתמש או סיסמה שגויים');
                throw err;
            }
        }, 'הכניסה נכשלה');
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
                {sso?.sso && !mfa && (
                    <Box sx={{ mb: 3, textAlign: 'center' }} data-testid="sso-box">
                        {ssoBusy ? (
                            <Box sx={{ py: 2 }}><CircularProgress /><Typography sx={{ mt: 1 }}>נכנסים עם {sso.email}…</Typography></Box>
                        ) : (
                            <>
                                {ssoError && <Alert severity="warning" sx={{ mb: 1.5, textAlign: 'start' }}>{ssoError}</Alert>}
                                <Button variant="contained" size="large" fullWidth startIcon={<CloudIcon />} onClick={ssoLogin}>
                                    כניסה כ-{sso.email}
                                </Button>
                                {sso.logout_url && (
                                    <Button size="small" sx={{ mt: 1 }} onClick={() => window.location.assign(sso.logout_url!)}>זה לא אני — יציאה מ-Cloudflare</Button>
                                )}
                            </>
                        )}
                        {showForm && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 2 }}>או עם שם משתמש וסיסמה:</Typography>}
                    </Box>
                )}

                {!showForm ? null : !mfa ? (
                    <form onSubmit={handleSubmit}>
                        <Box display="flex" flexDirection="column" gap={3}>
                            <TextField label="שם משתמש" fullWidth value={username} onChange={e => setUsername(e.target.value)} autoFocus
                                autoComplete="username" inputProps={{ dir: 'ltr' }} />
                            <TextField label="סיסמה" type="password" fullWidth value={password} onChange={e => setPassword(e.target.value)}
                                autoComplete="current-password" inputProps={{ dir: 'ltr' }} />
                            <Button type="submit" variant="contained" size="large" fullWidth disabled={loading || !username || !password}>
                                {loading ? <CircularProgress size={24} /> : 'כניסה'}
                            </Button>
                            <Button size="small" sx={{ mt: -2, alignSelf: 'center' }} onClick={() => setForgot({ login: username, busy: false, done: '' })}
                                data-testid="login-forgot">שכחתי סיסמה</Button>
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
        <Dialog open={!!forgot} onClose={() => setForgot(null)} maxWidth="xs" fullWidth>
                <DialogTitle>שכחתי סיסמה</DialogTitle>
                <DialogContent data-testid="forgot-dialog">
                    {forgot?.done ? <Alert severity="success" sx={{ mt: 1 }}>{forgot.done}</Alert> : <>
                        <Typography variant="body2" sx={{ mb: 2 }}>
                            הקלידו את שם המשתמש או כתובת המייל שלכם. מנהל המערכת יקבל הודעה ויצור לכם סיסמה זמנית חדשה.
                        </Typography>
                        <TextField autoFocus fullWidth label="שם משתמש או אימייל" value={forgot?.login || ''} inputProps={{ dir: 'ltr', 'data-testid': 'forgot-login' }}
                            onChange={e => forgot && setForgot({ ...forgot, login: e.target.value })}
                            onKeyDown={e => { if (e.key === 'Enter') sendForgot(); }} />
                    </>}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setForgot(null)}>{forgot?.done ? 'סגירה' : 'ביטול'}</Button>
                    {!forgot?.done && <Button variant="contained" onClick={sendForgot} disabled={!forgot?.login.trim() || forgot?.busy} data-testid="forgot-send">
                        {forgot?.busy ? <CircularProgress size={20} /> : 'שליחה'}</Button>}
                </DialogActions>
            </Dialog>
        </Container>
    );
};
