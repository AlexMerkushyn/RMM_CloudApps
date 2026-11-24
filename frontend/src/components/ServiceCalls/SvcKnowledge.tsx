/**
 * «מאמר למאגר» in the ticket card (CONCEPT.md §17 stage 4, stage 4c): a draft of a «מאגר מידע פנימי» article from the ticket —
 * the problem, what was done, the solution — with the customer's data and secrets already removed (the server says what it
 * removed); the person edits it, confirms «בדקתי» and it is saved as HIS PERSONAL article (scrubbed once more on the server).
 * To the general zone only through the KMS approval request. Backend: services/service_calls/knowledge.py.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcTicketCard } from '../../types/serviceCalls';

/** «שמירה למאגר הידע» — the dialog; opened from «עוד» of the ticket (owner 2026-11-24, «Service Calls v3») */
export const KmsDialog: React.FC<{ t: SvcTicketCard; open: boolean; onClose: () => void; onSaved: () => void }> = ({ t, open, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<{ title: string; text: string; removed: { key: string; label: string; count: number }[] } | null>(null);
    const [checked, setChecked] = useState(false);
    const [busy, setBusy] = useState(false);
    const [link, setLink] = useState<string | null>(null);
    useEffect(() => {
        if (!open) return undefined;
        let alive = true;
        setD(null); setChecked(false); setLink(null);
        api.svcKmsDraft(t.docno).then(x => { if (alive) setD(x); })
            .catch(e => { enqueueSnackbar(apiErrorText(e, 'לא ניתן להכין טיוטה'), { variant: 'error' }); onClose(); });
        return () => { alive = false; };
    }, [open, t.docno]);     // eslint-disable-line react-hooks/exhaustive-deps
    const setOpen = (v: boolean) => { if (!v) onClose(); };
    const save = async () => {
        if (!d) return;
        setBusy(true);
        try { const r = await api.svcKmsSave(t.docno, { title: d.title, text: d.text, checked }); setLink(r.link); onSaved(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <>
            <Dialog open={open} onClose={() => setOpen(false)} maxWidth="md" fullWidth>
                <DialogTitle>מאמר ל«מאגר מידע פנימי»</DialogTitle>
                <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }} data-testid="svc-kms-form">
                    {link ? <Alert severity="success">המאמר נשמר באזור «אישי» שלך. <RouterLink to={link}>פתיחה במאגר</RouterLink> — משם אפשר לבקש להעביר אותו לאזור הכללי.</Alert>
                        : !d ? <Box textAlign="center" py={4}><CircularProgress /></Box> : <>
                            <Typography variant="body2" color="text.secondary">
                                טיוטה מהקריאה: הבעיה, מה נעשה והפתרון. פרטי הלקוח, טלפונים, מיילים, כתובות IP, קישורים, סיסמאות ומחרוזות ארוכות הוסרו — בדקו וערכו לפני השמירה.
                            </Typography>
                            {d.removed.length > 0 && <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                                <Typography variant="caption">הוסרו:</Typography>
                                {d.removed.map(r => <Tooltip describeChild key={r.key} title={`מה הוסר מהטיוטה ובכמה מקומות: ${r.label}`}><Chip size="small" variant="outlined" label={`${r.label} · ${r.count}`} /></Tooltip>)}
                            </Box>}
                            <TextField size="small" label="כותרת" value={d.title} onChange={e => setD({ ...d, title: e.target.value })} inputProps={{ maxLength: 200 }} />
                            <TextField multiline minRows={10} label="הטקסט" value={d.text} onChange={e => setD({ ...d, text: e.target.value })} inputProps={{ 'data-testid': 'svc-kms-text' }} />
                            <FormControlLabel control={<Checkbox checked={checked} onChange={e => setChecked(e.target.checked)} />} label="בדקתי שאין במאמר פרטי לקוח, סיסמאות או מידע רגיש" />
                        </>}
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setOpen(false)}>{link ? 'סגירה' : 'ביטול'}</Button>
                    {!link && <Button variant="contained" disabled={!d || !checked || busy || !d.title.trim() || !d.text.trim()} onClick={save} data-testid="svc-kms-save">שמירה במאגר האישי</Button>}
                </DialogActions>
            </Dialog>
        </>
    );
};
