/**
 * «חתימה למיילים» in «הפרופיל שלי» (owner 2026-11-28; backend services/mail_signature.py): text lines and an optional picture
 * (a logo / a photo), added automatically to the e-mails the user sends through the portal — «שליחה כמייל ללקוח» and «עדכון ללקוח»
 * in a ticket, «מייל לעובדים». The text and the picture's place are saved with the profile's «שמירה» (the parent calls `save`);
 * the picture is uploaded / removed at once. The preview here is drawn by React (no HTML from the server).
 */
import React from 'react';
import { Box, Button, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { AddPhotoAlternateOutlined as PicIcon, DeleteOutline as DeleteIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type MailSignature } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

const SIG_PLACES: Record<string, string> = { side: 'לצד הטקסט', above: 'מעל הטקסט', below: 'מתחת לטקסט' };

export const SignatureSection: React.FC<{ sig: MailSignature | null; text: string; place: string; onText: (v: string) => void;
    onPlace: (v: string) => void; onImage: (s: MailSignature) => void }> = ({ sig, text, place, onText, onPlace, onImage }) => {
    const { enqueueSnackbar } = useSnackbar();
    const pick = React.useRef<HTMLInputElement>(null);
    const image = sig?.image || null;
    const upload = async (f: File | undefined) => {
        if (!f) return;
        try { onImage(await api.uploadSignatureImage(f)); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'העלאת התמונה נכשלה'), { variant: 'error' }); }
        finally { if (pick.current) pick.current.value = ''; }
    };
    const remove = async () => {
        try { onImage(await api.deleteSignatureImage()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההסרה נכשלה'), { variant: 'error' }); }
    };
    const lines = text.split('\n');
    const pic = image ? <Box component="img" src={image} alt="" sx={{ display: 'block', maxWidth: 160, maxHeight: 80, objectFit: 'contain' }} /> : null;
    const words = text.trim() ? <Box sx={{ fontSize: 13.5, lineHeight: 1.5, color: '#334155' }}>{lines.map((l, i) => <div key={i}>{l || ' '}</div>)}</Box> : null;
    return (
        <Box data-testid="profile-signature">
            <Typography variant="subtitle2" fontWeight={700}>חתימה למיילים</Typography>
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 1 }}>
                מתווספת אוטומטית בסוף המיילים שנשלחים מהפורטל בשמך: «שליחה כמייל ללקוח» ו«עדכון ללקוח» בקריאת שירות, ו«מייל לעובדים».
            </Typography>
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, alignItems: 'start' }}>
                <TextField label="טקסט החתימה" multiline minRows={3} maxRows={8} value={text} onChange={e => onText(e.target.value)}
                    placeholder={'בברכה,\nשם מלא · תפקיד\nטלפון · אתר'} inputProps={{ maxLength: 2000, 'data-testid': 'profile-signature-text' }} />
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                    <input ref={pick} type="file" hidden accept="image/png,image/jpeg,image/gif,image/webp" onChange={e => upload(e.target.files?.[0])} data-testid="profile-signature-file" />
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <Button size="small" variant="outlined" startIcon={<PicIcon />} onClick={() => pick.current?.click()} data-testid="profile-signature-pic">
                            {image ? 'החלפת תמונה' : 'הוספת תמונה'}</Button>
                        {image && <Button size="small" color="inherit" startIcon={<DeleteIcon />} onClick={remove} data-testid="profile-signature-pic-remove">הסרת התמונה</Button>}
                    </Box>
                    {image && <TextField select size="small" label="מיקום התמונה" value={place} onChange={e => onPlace(e.target.value)} inputProps={{ 'data-testid': 'profile-signature-place' }}>
                        {Object.entries(SIG_PLACES).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>}
                    <Typography variant="caption" color="text.secondary">לוגו או תמונה (JPG / PNG, עד 5MB) — מוקטנת ל-320×160 לכל היותר.</Typography>
                </Box>
            </Box>
            {(pic || words) && <Paper variant="outlined" sx={{ mt: 1.5, p: 1.5, borderRadius: 2 }} data-testid="profile-signature-preview">
                <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.75 }}>כך תיראה החתימה:</Typography>
                {pic && words && place === 'side'
                    ? <Box sx={{ display: 'flex', gap: 1.75, alignItems: 'flex-start' }}>{pic}{words}</Box>
                    : <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>{place === 'below' ? <>{words}{pic}</> : <>{pic}{words}</>}</Box>}
            </Paper>}
        </Box>
    );
};
