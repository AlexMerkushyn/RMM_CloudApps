/**
 * The customer's satisfaction survey (/survey/:token, stage 5c-3) — a page of its own: no sign-in, no portal menus. The token in the
 * link is the only key (backend routers/service_calls_public.py). Shows the ticket's number and subject, 1–5 and a comment, once.
 */
import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, Paper, Rating, TextField, Typography } from '@mui/material';
import { api } from '../api/client';
import { apiErrorText } from '../utils/passwords';

const LABELS: Record<number, string> = { 1: 'גרוע', 2: 'לא טוב', 3: 'בסדר', 4: 'טוב', 5: 'מצוין' };

const SurveyPage: React.FC = () => {
    const { token = '' } = useParams();
    const [info, setInfo] = useState<{ docno: string; details: string | null; answered: boolean } | null>(null);
    const [err, setErr] = useState('');
    const [rating, setRating] = useState<number | null>(null);
    const [comment, setComment] = useState('');
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState(false);
    useEffect(() => {
        let alive = true;
        api.surveyGet(token).then(r => { if (alive) setInfo(r); }).catch(e => { if (alive) setErr(apiErrorText(e, 'הקישור לא תקין')); });
        return () => { alive = false; };
    }, [token]);
    const send = async () => {
        if (!rating) return;
        setBusy(true);
        try { await api.surveyAnswer(token, rating, comment.trim()); setDone(true); } catch (e) { setErr(apiErrorText(e, 'השליחה נכשלה')); } finally { setBusy(false); }
    };
    return (
        <Box dir="rtl" sx={{ minHeight: '100vh', bgcolor: 'background.default', display: 'flex', alignItems: 'flex-start', justifyContent: 'center', p: 2, pt: { xs: 4, md: 10 } }}>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 2.5, md: 4 }, width: '100%', maxWidth: 520 }} data-testid="survey-page">
                <Typography variant="h5" fontWeight={700} sx={{ mb: 1 }}>איך היה השירות?</Typography>
                {err ? <Alert severity="warning">{err}</Alert> : !info ? <Box textAlign="center" py={4}><CircularProgress /></Box> : done || info.answered ? (
                    <Alert severity="success">תודה! התשובה שלך התקבלה.</Alert>
                ) : <>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>קריאה <bdi dir="ltr">{info.docno}</bdi>{info.details ? ` — ${info.details}` : ''}</Typography>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
                        <Rating size="large" value={rating} onChange={(_, v) => setRating(v)} data-testid="survey-rating" />
                        <Typography variant="body2">{rating ? LABELS[rating] : ''}</Typography>
                    </Box>
                    <TextField fullWidth multiline minRows={3} label="רוצה להוסיף משהו? (לא חובה)" value={comment} onChange={e => setComment(e.target.value)} inputProps={{ maxLength: 1000 }} />
                    <Button variant="contained" fullWidth sx={{ mt: 2 }} disabled={!rating || busy} onClick={send} data-testid="survey-send">שליחה</Button>
                </>}
            </Paper>
        </Box>
    );
};

export default SurveyPage;
