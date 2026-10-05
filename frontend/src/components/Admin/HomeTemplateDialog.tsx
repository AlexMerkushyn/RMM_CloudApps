/**
 * «ניהול» → «חברות» → «תבניות דף הבית»: the named templates of a company's «דף הבית» (backend routers/portfolio_home.py).
 * List (default, sections / fields, who changed) → create / edit the structure / rename / make default / duplicate / delete.
 * The default template is the page of companies not filled yet and the base of companies from the Excel import;
 * any template is applied to a company from its «דף הבית» («החלת תבנית»).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
    Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material';
import { Add as AddIcon, ArrowBack as BackIcon, ContentCopy as CopyIcon, DeleteOutline as DeleteIcon, Edit as EditIcon, Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { HomeData, HomeTemplate } from '../../types/portfolioHome';
import { TemplateEditor } from '../PortfolioHome/TemplateDialogs';
import { apiErrorText } from '../../utils/passwords';

type Editing = { id: number | null; name: string; data: HomeData; is_default: boolean };

export const HomeTemplateDialog: React.FC<{ open: boolean; onClose: () => void }> = ({ open, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [list, setList] = useState<HomeTemplate[] | null>(null);
    const [edit, setEdit] = useState<Editing | null>(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.homeTemplates().then(setList).catch(e => enqueueSnackbar(apiErrorText(e, 'טעינת התבניות נכשלה'), { variant: 'error' })), [enqueueSnackbar]);
    useEffect(() => { if (open) { setEdit(null); load(); } }, [open, load]);

    const run = async (fn: () => Promise<unknown>, ok: string) => {
        setBusy(true);
        try { await fn(); enqueueSnackbar(ok, { variant: 'success' }); await load(); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; } finally { setBusy(false); }
    };
    const startNew = () => {
        const base = list?.find(t => t.is_default)?.data;
        if (base) setEdit({ id: null, name: '', data: JSON.parse(JSON.stringify(base)), is_default: false });
    };
    const save = async () => {
        if (!edit) return;
        const ok = await run(() => (edit.id ? api.updateHomeTemplate(edit.id, { name: edit.name, data: edit.data, ...(edit.is_default ? { is_default: true } : {}) })
            : api.createHomeTemplate({ name: edit.name, data: edit.data, is_default: edit.is_default })), 'התבנית נשמרה');
        if (ok) setEdit(null);
    };

    return (
        <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="lg" fullWidth PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                {edit && <IconButton onClick={() => setEdit(null)} aria-label="חזרה לרשימה"><BackIcon /></IconButton>}
                {edit ? (edit.id ? `עריכת התבנית «${list?.find(t => t.id === edit.id)?.name}»` : 'תבנית חדשה') : 'תבניות «דף הבית»'}
            </DialogTitle>
            <DialogContent dividers>
                {!edit && (
                    <>
                        <Alert severity="info" sx={{ mb: 2 }}>
                            תבנית קובעת אילו סעיפים ושדות יש בדף הבית של חברה, באיזה רוחב ומה מוצג בו. תבנית <b>ברירת המחדל</b> מוצגת בחברות שהדף שלהן עוד לא מולא
                            ומשמשת לחברות מייבוא Excel. כל תבנית אפשר להחיל על חברה מסוימת (ועל החברות הבנות שלה) בדף הבית שלה — «החלת תבנית»; ערכים שמולאו לא משתנים.
                        </Alert>
                        {!list ? <Box textAlign="center" py={4}><CircularProgress /></Box> : (
                            <Table size="small" data-testid="home-templates">
                                <TableHead><TableRow><TableCell>שם</TableCell><TableCell>מבנה</TableCell><TableCell>עודכן</TableCell><TableCell align="left" sx={{ width: 190 }} /></TableRow></TableHead>
                                <TableBody>
                                    {list.map(t => (
                                        <TableRow key={t.id} hover>
                                            <TableCell>
                                                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                                                    <Typography fontWeight={600}>{t.name}</Typography>
                                                    {t.is_default && <Chip size="small" color="primary" label="ברירת מחדל" />}
                                                </Box>
                                                <Typography variant="caption" color="text.secondary">{t.data.sections.map(s => s.title).join(' · ')}</Typography>
                                            </TableCell>
                                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{t.sections} סעיפים · {t.fields} שדות</TableCell>
                                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{t.updated_at ? new Date(t.updated_at).toLocaleDateString('he-IL') : '—'}{t.updated_by ? ` · ${t.updated_by}` : ''}</TableCell>
                                            <TableCell align="left" sx={{ whiteSpace: 'nowrap' }}>
                                                <Tooltip title="עריכה"><IconButton size="small" onClick={() => setEdit({ id: t.id, name: t.name, data: JSON.parse(JSON.stringify(t.data)), is_default: t.is_default })} aria-label={`עריכת ${t.name}`}><EditIcon fontSize="small" /></IconButton></Tooltip>
                                                <Tooltip title="שכפול"><IconButton size="small" disabled={busy} aria-label={`שכפול ${t.name}`}
                                                    onClick={() => run(() => api.createHomeTemplate({ name: `${t.name} (עותק)`, data: t.data }), 'נוצר עותק')}><CopyIcon fontSize="small" /></IconButton></Tooltip>
                                                <Tooltip title={t.is_default ? 'זו ברירת המחדל' : 'קביעה כברירת מחדל'}><span><IconButton size="small" disabled={busy || t.is_default} aria-label={`ברירת מחדל ${t.name}`}
                                                    onClick={() => run(() => api.updateHomeTemplate(t.id, { is_default: true }), `«${t.name}» היא עכשיו ברירת המחדל`)}><StarIcon fontSize="small" /></IconButton></span></Tooltip>
                                                <Tooltip title={t.is_default ? 'אי אפשר למחוק את ברירת המחדל' : 'מחיקה'}><span><IconButton size="small" color="error" disabled={busy || t.is_default} aria-label={`מחיקת ${t.name}`}
                                                    onClick={() => window.confirm(`למחוק את התבנית «${t.name}»? דפים של חברות לא משתנים.`) && run(() => api.deleteHomeTemplate(t.id), 'התבנית נמחקה')}><DeleteIcon fontSize="small" /></IconButton></span></Tooltip>
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        )}
                    </>
                )}
                {edit && (
                    <>
                        <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap', mb: 2 }}>
                            <TextField size="small" label="שם התבנית" value={edit.name} onChange={e => setEdit({ ...edit, name: e.target.value })} sx={{ minWidth: 280 }}
                                autoFocus={!edit.id} inputProps={{ maxLength: 120, 'data-testid': 'template-name' }} />
                            <FormControlLabel disabled={!!list?.find(t => t.id === edit.id)?.is_default}
                                control={<Checkbox size="small" checked={edit.is_default} onChange={e => setEdit({ ...edit, is_default: e.target.checked })} />}
                                label={<Typography variant="body2">ברירת מחדל (לחברות חדשות ולדפים שלא מולאו)</Typography>} />
                        </Box>
                        <TemplateEditor data={edit.data} onChange={d => setEdit({ ...edit, data: d })} />
                    </>
                )}
            </DialogContent>
            <DialogActions>
                {!edit && <Button startIcon={<AddIcon />} onClick={startNew} disabled={!list} data-testid="template-new">תבנית חדשה</Button>}
                <Box sx={{ flex: 1 }} />
                {edit ? <>
                    <Button onClick={() => setEdit(null)} disabled={busy}>ביטול</Button>
                    <Button variant="contained" onClick={save} disabled={busy || !edit.name.trim()} data-testid="template-save">שמירה</Button>
                </> : <Button onClick={onClose}>סגירה</Button>}
            </DialogActions>
        </Dialog>
    );
};
