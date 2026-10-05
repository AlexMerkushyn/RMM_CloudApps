/**
 * «ניהול» → «חברות» → «תבנית דף הבית»: what a company page shows until it is filled (backend routers/portfolio_home.py).
 * The structure is edited on a company page (עריכת הדף → ⋮ → שמירת המבנה כתבנית); here it is reviewed and reset.
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { HomeData } from '../../types/portfolioHome';
import { FIELD_TYPES, WIDTHS } from '../PortfolioHome/homeUtil';
import { apiErrorText } from '../../utils/passwords';

const KIND: Record<string, string> = { fields: 'שדות', contacts: 'אנשי קשר', text: 'טקסט חופשי' };

export const HomeTemplateDialog: React.FC<{ open: boolean; onClose: () => void }> = ({ open, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<{ template: HomeData; custom: boolean } | null>(null);
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (open) api.portfolioHomeTemplate().then(setT).catch(e => enqueueSnackbar(apiErrorText(e, 'טעינת התבנית נכשלה'), { variant: 'error' }));
    }, [open, enqueueSnackbar]);
    const reset = async () => {
        if (!window.confirm('להחזיר את התבנית המובנית?')) return;
        setBusy(true);
        try { setT(await api.savePortfolioHomeTemplate(null)); enqueueSnackbar('הוחזרה התבנית המובנית', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>תבנית «דף הבית» של חברה</DialogTitle>
            <DialogContent>
                <Alert severity="info" sx={{ mb: 2 }}>
                    התבנית מוצגת בכל חברה שהדף שלה עוד לא מולא, ומשמשת בסיס למילוי. כדי לשנות אותה: פתחו דף בית של חברה ← «עריכת הדף» ←
                    סדרו סעיפים ושדות ← תפריט ⋮ ← «שמירת המבנה כתבנית». הערכים עצמם לא נשמרים בתבנית.
                </Alert>
                {!t ? <Box textAlign="center" py={4}><CircularProgress /></Box> : (
                    <>
                        <Typography variant="body2" sx={{ mb: 1.5 }}>
                            בשימוש: <b>{t.custom ? 'תבנית שנשמרה בפורטל' : 'התבנית המובנית'}</b>
                        </Typography>
                        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                            {t.template.sections.map(s => (
                                <Paper key={s.id} variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
                                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 0.5 }}>
                                        <Typography fontWeight={700} sx={{ flex: 1 }}>{s.title}</Typography>
                                        <Chip size="small" variant="outlined" label={KIND[s.kind]} />
                                        <Chip size="small" variant="outlined" label={WIDTHS.find(w => w.key === s.width)?.label} />
                                    </Box>
                                    {(s.fields || []).map(f => (
                                        <Typography key={f.id} variant="body2" color="text.secondary">• {f.label} <Typography component="span" variant="caption">({FIELD_TYPES.find(x => x.key === f.type)?.label})</Typography></Typography>
                                    ))}
                                </Paper>
                            ))}
                        </Box>
                        {!t.template.sections.length && <Typography color="text.secondary">התבנית ריקה</Typography>}
                    </>
                )}
            </DialogContent>
            <DialogActions>
                {t?.custom && <Button color="warning" onClick={reset} disabled={busy}>חזרה לתבנית המובנית</Button>}
                <Box sx={{ flex: 1 }} />
                <Button onClick={onClose}>סגירה</Button>
            </DialogActions>
        </Dialog>
    );
};
