/**
 * Claude for a ticket (stage 5c-2, an option in «אפשרויות») — suggestions only. AssistPanel: «סיכום» and «פתרונות דומים» on the ticket
 * page; DraftButton: «טיוטה עם Claude» fills the reply box — the technician edits and sends it himself. Nothing is stored or sent here.
 */
import React, { useState } from 'react';
import { Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { AutoAwesome as AiIcon } from '@mui/icons-material';
import { Link as RouterLink } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcAssistResult, SvcTicketCard } from '../../types/serviceCalls';

const PARTS: [keyof NonNullable<SvcAssistResult['summary']>, string][] = [['problem', 'הבעיה'], ['checked', 'מה נבדק'], ['blocking', 'מה מעכב'], ['now', 'מה עכשיו']];

export const AssistPanel: React.FC<{ t: SvcTicketCard }> = ({ t }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState<'' | 'summary' | 'similar'>('');
    const [res, setRes] = useState<SvcAssistResult | null>(null);
    if (!t.ai_on) return null;
    const ask = async (kind: 'summary' | 'similar') => {
        setBusy(kind);
        try { setRes(await api.svcAssist(t.docno, kind)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'Claude לא ענה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(''); }
    };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 1.5, md: 2 }, mb: 2 }} data-testid="svc-assist">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: res ? 1 : 0 }}>
                <AiIcon fontSize="small" color="primary" />
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>Claude</Typography>
                <Tooltip describeChild title="סיכום — Claude מסכם את הקריאה: הבעיה, מה נבדק, מה מעכב ומה עכשיו (הצעה בלבד; פרטים אישיים מוסרים לפני השליחה)">
                    <span><Button size="small" variant="outlined" disabled={!!busy} onClick={() => ask('summary')} data-testid="svc-assist-summary">
                        {busy === 'summary' ? <CircularProgress size={16} /> : 'סיכום'}
                    </Button></span>
                </Tooltip>
                <Tooltip describeChild title="פתרונות דומים — Claude מחפש קריאות סגורות דומות ומה פתר אותן (הצעה בלבד)">
                    <span><Button size="small" variant="outlined" disabled={!!busy} onClick={() => ask('similar')} data-testid="svc-assist-similar">
                        {busy === 'similar' ? <CircularProgress size={16} /> : 'פתרונות דומים'}
                    </Button></span>
                </Tooltip>
            </Box>
            {res?.kind === 'summary' && res.summary && PARTS.map(([k, label]) => res.summary![k] ? (
                <Box key={k} sx={{ py: 0.5 }}>
                    <Typography variant="caption" color="text.secondary">{label}</Typography>
                    <Typography variant="body2">{res.summary![k]}</Typography>
                </Box>
            ) : null)}
            {res?.kind === 'similar' && (res.items?.length ? res.items.map(i => (
                <Box key={i.docno} sx={{ py: 0.75, borderTop: 1, borderColor: 'divider' }}>
                    <RouterLink to={`/service-calls/ticket/${encodeURIComponent(i.docno)}`}><bdi dir="ltr">{i.docno}</bdi></RouterLink>
                    <Typography variant="body2" color="text.secondary" component="span"> · {i.details}</Typography>
                    <Typography variant="body2">{i.solution}</Typography>
                </Box>
            )) : <Typography variant="body2" color="text.secondary">לא נמצאו קריאות סגורות דומות.</Typography>)}
            {res && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>הצעה של Claude — לבדוק לפני שמשתמשים. פרטים אישיים הוסרו מהטקסט לפני השליחה.</Typography>}
        </Paper>
    );
};

/** «✦ טיוטה» in the reply box's bar (owner 2026-11-24, «Service Calls v3»): a small dialog asks what to stress, Claude writes the draft
 *  into the box — the technician edits and sends it himself */
export const DraftButton: React.FC<{ t: SvcTicketCard; onDraft: (text: string) => void }> = ({ t, onDraft }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    const [hint, setHint] = useState('');
    const [busy, setBusy] = useState(false);
    if (!t.ai_on) return null;
    const go = async () => {
        setBusy(true);
        try {
            const r = await api.svcAssist(t.docno, 'draft', hint.trim());
            if (r.reply) { onDraft(r.reply); setOpen(false); setHint(''); }
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'Claude לא ענה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <>
            <Button size="small" startIcon={<AiIcon sx={{ fontSize: '16px !important' }} />} onClick={() => setOpen(true)} data-testid="svc-assist-draft-open" sx={{ minWidth: 0, px: 0.75, fontSize: 13 }}>טיוטה</Button>
            <Dialog open={open} onClose={busy ? undefined : () => setOpen(false)} fullWidth maxWidth={false} slotProps={{ paper: { sx: { maxWidth: 460, borderRadius: '12px' } } }}>
                <DialogTitle sx={{ fontSize: 17, fontWeight: 600, pb: 0.5 }}>טיוטה עם Claude</DialogTitle>
                <DialogContent sx={{ pt: '4px !important' }}>
                    <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>Claude כותב טיוטת תשובה לתיבה — עורכים ושולחים בעצמכם. שום דבר לא נשלח בלי «שליחה ללקוח».</Typography>
                    <TextField fullWidth size="small" label="מה להדגיש (לא חובה)" value={hint} onChange={e => setHint(e.target.value)} inputProps={{ maxLength: 500 }} autoFocus />
                </DialogContent>
                <DialogActions sx={{ px: 3, pb: 2 }}>
                    <Button color="inherit" onClick={() => setOpen(false)} disabled={busy}>ביטול</Button>
                    <Button variant="contained" disabled={busy} onClick={go} data-testid="svc-assist-draft">{busy ? <CircularProgress size={18} color="inherit" /> : 'כתיבת טיוטה'}</Button>
                </DialogActions>
            </Dialog>
        </>
    );
};
