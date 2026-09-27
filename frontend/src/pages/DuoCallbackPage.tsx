import React, { useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, CircularProgress, Container, Paper, Typography } from '@mui/material';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { MFA_RETURN_KEY } from '../types/mfa';
import { apiErrorText } from '../utils/passwords';

/** Duo sends the browser here (?state&duo_code) after the Universal Prompt: finish the login or the enrolment. */
export default function DuoCallbackPage() {
    const [params] = useSearchParams();
    const navigate = useNavigate();
    const { login, refreshUser } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const [error, setError] = useState('');
    const done = useRef(false);

    useEffect(() => {
        if (done.current) return;   // StrictMode runs effects twice; the Duo code is single-use
        done.current = true;
        const state = params.get('state') || '';
        const code = params.get('duo_code') || params.get('code') || '';
        const duoError = params.get('error_description') || params.get('error');
        const request = duoError || !state || !code
            ? Promise.reject(new Error(duoError ? `Duo: ${duoError}` : 'חסרים פרטי האימות מ-Duo'))
            : api.duoCallback(state, code);
        request
            .then(async r => {
                if (r.enrolled) {
                    let back = '/';
                    try { back = sessionStorage.getItem(MFA_RETURN_KEY) || '/'; sessionStorage.removeItem(MFA_RETURN_KEY); } catch { /* storage unavailable */ }
                    await refreshUser();
                    enqueueSnackbar('האימות הדו-שלבי הופעל. מעכשיו הכניסה תדרוש אישור ב-Duo.', { variant: 'success' });
                    navigate(back, { replace: true });
                } else if (r.access_token) {
                    await login(r.access_token);
                } else {
                    setError('תשובה לא צפויה מהשרת');
                }
            })
            .catch(e => setError(apiErrorText(e, 'האימות נכשל')));
    }, [params, login, navigate, refreshUser, enqueueSnackbar]);

    return (
        <Container maxWidth="sm" sx={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', minHeight: '80vh' }}>
            <Paper elevation={3} sx={{ p: 4, textAlign: 'center' }}>
                {error ? (
                    <>
                        <Alert severity="error" sx={{ mb: 2, textAlign: 'right' }}>{error}</Alert>
                        <Button variant="contained" onClick={() => navigate('/login', { replace: true })}>חזרה לכניסה</Button>
                    </>
                ) : (
                    <Box>
                        <CircularProgress sx={{ mb: 2 }} />
                        <Typography>מאמת מול Duo...</Typography>
                    </Box>
                )}
            </Paper>
        </Container>
    );
}
