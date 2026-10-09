/**
 * «בקשות להעברה»: requests to move a personal article to the general zone — for users with «אישור העברה לאזור הכללי»
 * (kms.approve): read the article, choose the general folder and the title, approve (a copy is made in the general zone)
 * or reject with a reason; the requester gets an e-mail. Also «הבקשות שלי» for everyone (`mine`).
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, TextField, ToggleButton,
    ToggleButtonGroup, Typography,
} from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { KIND_LABEL, type KmsFolder, type KmsPromotion } from '../../types/kms';
import { apiErrorText } from '../../utils/passwords';
import { KmsArticleView } from './KmsArticleView/KmsArticleView';

const STATUS: Record<KmsPromotion['status'], { label: string; color: 'warning' | 'success' | 'error' | 'default' }> = {
    pending: { label: 'ממתין', color: 'warning' }, approved: { label: 'אושר', color: 'success' }, rejected: { label: 'נדחה', color: 'error' }, cancelled: { label: 'בוטל', color: 'default' },
};
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

export function KmsPromotions({ mine, onDecided, onOpen }: { mine?: boolean; onDecided?: () => void; onOpen?: (id: string, zone: 'personal' | 'general') => void }) {
    const { enqueueSnackbar } = useSnackbar();
    const [state, setState] = useState<'pending' | 'all'>('pending');
    const [rows, setRows] = useState<KmsPromotion[] | null>(null);
    const [folders, setFolders] = useState<KmsFolder[]>([]);
    const [view, setView] = useState<KmsPromotion | null>(null);
    const [decide, setDecide] = useState<{ p: KmsPromotion; approve: boolean; title: string; folder: string; note: string } | null>(null);
    const [busy, setBusy] = useState(false);

    const load = useCallback(() => (mine ? api.getKmsMyPromotions() : api.getKmsPromotions(state)).then(setRows)
        .catch(e => { enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת הבקשות'), { variant: 'error' }); setRows([]); }), [mine, state, enqueueSnackbar]);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { if (!mine) api.getKmsFolders('general').then(setFolders).catch(() => undefined); }, [mine]);

    const submit = async () => {
        if (!decide) return;
        if (!decide.approve && !decide.note.trim()) { enqueueSnackbar('כתבו סיבה — היא נשלחת למבקש', { variant: 'warning' }); return; }
        setBusy(true);
        try {
            if (decide.approve) await api.approveKmsPromotion(decide.p.id, { title: decide.title.trim() || undefined, folder_id: decide.folder || null, note: decide.note.trim() || undefined });
            else await api.rejectKmsPromotion(decide.p.id, decide.note.trim());
            enqueueSnackbar(decide.approve ? 'אושר — המאמר נמצא עכשיו באזור הכללי' : 'הבקשה נדחתה', { variant: 'success' });
            setDecide(null); setView(null); load(); onDecided?.();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };

    if (!rows) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid={mine ? 'kms-my-requests' : 'kms-promotions'}>
            {!mine && (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>מאמרים אישיים שהוצעו לאזור הכללי. אישור יוצר עותק באזור הכללי (המבקש נשאר המחבר).</Typography>
                    <ToggleButtonGroup size="small" exclusive value={state} onChange={(_, v) => v && setState(v)}>
                        <ToggleButton value="pending">ממתינות</ToggleButton><ToggleButton value="all">כל הבקשות</ToggleButton>
                    </ToggleButtonGroup>
                </Box>
            )}
            {!rows.length && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', borderRadius: 2 }}><Typography color="text.secondary">{mine ? 'עוד לא שלחת בקשות' : 'אין בקשות ממתינות'}</Typography></Paper>}
            {rows.map(p => (
                <Paper key={p.id} variant="outlined" sx={{ p: 1.5, borderRadius: 2, display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }} data-testid="kms-promotion">
                    <Box sx={{ flex: 1, minWidth: 240 }}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Typography fontWeight={700}>{p.article_title}</Typography>
                            <Chip size="small" label={KIND_LABEL[p.article_kind] || ''} variant="outlined" />
                            <Chip size="small" color={STATUS[p.status].color} label={STATUS[p.status].label} />
                        </Box>
                        <Typography variant="caption" color="text.secondary" component="div">
                            {!mine && p.requested_by_name ? `${p.requested_by_name} · ` : ''}{when(p.requested_at)}
                            {p.target_folder_name ? ` · לתיקייה «${p.target_folder_name}»` : ''}{p.keep_copy ? '' : ' · בלי עותק אישי'}
                        </Typography>
                        {p.note && <Typography variant="body2" sx={{ mt: 0.5 }}>«{p.note}»</Typography>}
                        {p.status !== 'pending' && (p.decided_by_name || p.decision_note) && <Typography variant="caption" color="text.secondary" component="div">
                            {p.decided_by_name ? `${STATUS[p.status].label} ע״י ${p.decided_by_name} ${when(p.decided_at)}` : ''}{p.decision_note ? ` — ${p.decision_note}` : ''}
                        </Typography>}
                    </Box>
                    {p.status === 'approved' && p.result_article_id && onOpen && <Button size="small" onClick={() => onOpen(p.result_article_id!, 'general')}>לאזור הכללי</Button>}
                    {mine && p.status === 'pending' && <Button size="small" onClick={() => api.cancelKmsPromotion(p.id).then(load).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }))}>ביטול</Button>}
                    {!mine && p.status === 'pending' && <>
                        <Button size="small" onClick={() => setView(p)}>צפייה</Button>
                        <Button size="small" color="error" onClick={() => setDecide({ p, approve: false, title: '', folder: '', note: '' })}>דחייה</Button>
                        <Button size="small" variant="contained" color="success" data-testid="kms-approve"
                            onClick={() => setDecide({ p, approve: true, title: p.article_title, folder: p.target_folder_id || '', note: '' })}>אישור</Button>
                    </>}
                </Paper>
            ))}

            <Dialog open={!!view} onClose={() => setView(null)} maxWidth="lg" fullWidth>
                <DialogTitle>בקשה: {view?.article_title}</DialogTitle>
                <DialogContent dividers>{view && <KmsArticleView articleId={view.article_id} readOnly />}</DialogContent>
                <DialogActions>
                    <Button onClick={() => setView(null)}>סגירה</Button>
                    {view && <Button color="error" onClick={() => setDecide({ p: view, approve: false, title: '', folder: '', note: '' })}>דחייה</Button>}
                    {view && <Button variant="contained" color="success" onClick={() => setDecide({ p: view, approve: true, title: view.article_title, folder: view.target_folder_id || '', note: '' })}>אישור</Button>}
                </DialogActions>
            </Dialog>
            <Dialog open={!!decide} onClose={() => setDecide(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{decide?.approve ? 'אישור לאזור הכללי' : 'דחיית הבקשה'}</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }}>
                    {decide?.approve && <>
                        <TextField label="כותרת באזור הכללי" value={decide.title} onChange={e => setDecide({ ...decide, title: e.target.value })} />
                        <TextField select label="תיקייה באזור הכללי" value={decide.folder} onChange={e => setDecide({ ...decide, folder: e.target.value })}>
                            <MenuItem value="">ברמה העליונה</MenuItem>
                            {folders.map(f => <MenuItem key={f.id} value={f.id}>{f.name}</MenuItem>)}
                        </TextField>
                        <Alert severity="info" sx={{ py: 0 }}>ייווצר עותק באזור הכללי עם הקבצים. {decide.p.keep_copy ? 'המאמר האישי נשאר אצל המבקש.' : 'המאמר האישי יעבור לסל המחזור של המבקש.'}</Alert>
                    </>}
                    <TextField label={decide?.approve ? 'הערה למבקש (אופציונלי)' : 'סיבת הדחייה (נשלחת למבקש)'} multiline minRows={2}
                        value={decide?.note || ''} onChange={e => decide && setDecide({ ...decide, note: e.target.value })} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setDecide(null)}>ביטול</Button>
                    <Button variant="contained" color={decide?.approve ? 'success' : 'error'} onClick={submit} disabled={busy} data-testid="kms-decide">{decide?.approve ? 'אישור' : 'דחייה'}</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
}
