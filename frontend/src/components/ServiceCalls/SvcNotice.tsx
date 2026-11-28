/**
 * «עדכון ללקוח» and the survey on the ticket page (stage 5c-3, options; owner 2026-11-21: by hand only, e-mail, the technician edits and
 * sends). The text is prepared by the server (GET …/notice), edited here and sent only by «שליחה» — to the contact's e-mail in «עובדים».
 * A closed ticket may carry the satisfaction-survey link. The sent notices and the survey's answer are listed under it.
 * Owner 2026-11-28: «תבנית» fills the text from the module's templates; the sender's «חתימה למיילים» closes the e-mail (shown here).
 */
import React, { useState } from 'react';
import { Alert, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { MailOutline as MailIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcNoticePreview, SvcTicketCard } from '../../types/serviceCalls';
import { dt } from './svcTicketUtil';
import { SignaturePreview, TemplatePick } from './SvcComposer';

export const NoticePanel: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [pv, setPv] = useState<SvcNoticePreview | null>(null);
    const [subject, setSubject] = useState('');
    const [body, setBody] = useState('');
    const [survey, setSurvey] = useState(false);
    const [busy, setBusy] = useState(false);
    const n = t.notify;
    if (!n.enabled && !n.notices.length && !n.survey) return null;
    const open = async () => {
        try {
            const p = await api.svcNoticePreview(t.docno);
            setPv(p); setSubject(p.subject); setBody(p.body); setSurvey(p.survey_possible);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להכין את העדכון'), { variant: 'error' }); }
    };
    const send = async () => {
        if (!pv?.to || !window.confirm(`לשלוח את המייל ל-${pv.to}?`)) return;
        setBusy(true);
        try {
            const c = await api.svcNoticeSend(t.docno, { subject, body, survey });
            onCard(c); setPv(null);
            const last = c.notify.notices[0];
            enqueueSnackbar(last?.state === 'sent' ? 'המייל נשלח' : `השליחה נכשלה: ${last?.error || ''}`, { variant: last?.state === 'sent' ? 'success' : 'error', autoHideDuration: 8000 });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השליחה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, p: { xs: 1.5, md: 2 }, mb: 2 }} data-testid="svc-notify">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }}>עדכון ללקוח</Typography>
                {n.can_send && <Tooltip describeChild title="עדכון ללקוח… — מייל ידני לאיש הקשר (המייל שלו ב«עובדים»); בקריאה סגורה אפשר לצרף סקר שביעות רצון. נשלח רק אחרי «שליחה»"><Button size="small" variant="outlined" startIcon={<MailIcon />} onClick={open} data-testid="svc-notice-open">עדכון ללקוח…</Button></Tooltip>}
            </Box>
            {n.survey && (
                <Box sx={{ py: 0.5 }} data-testid="svc-survey">
                    {n.survey.answered_at
                        ? <><Tooltip describeChild title="התשובה של הלקוח לסקר שביעות הרצון (1–5)"><Chip size="small" color={n.survey.rating! >= 4 ? 'success' : n.survey.rating! <= 2 ? 'error' : 'warning'} label={`סקר: ${n.survey.rating}/5`} /></Tooltip>
                            <Typography variant="caption" color="text.secondary"> {dt(n.survey.answered_at)}</Typography>
                            {n.survey.comment && <Typography variant="body2" sx={{ mt: 0.5 }}>«{n.survey.comment}»</Typography>}</>
                        : <Typography variant="body2" color="text.secondary">{n.survey.expired ? 'הסקר לא נענה ותוקפו פג' : `נשלח סקר — מחכה לתשובה (עד ${dt(n.survey.expires_at)})`}</Typography>}
                </Box>
            )}
            {n.notices.map(x => (
                <Box key={x.id} sx={{ py: 0.5, borderTop: 1, borderColor: 'divider' }}>
                    <Typography variant="body2" title="עדכון שנשלח ללקוח במייל">{x.subject}{x.survey ? ' · עם סקר' : ''}</Typography>
                    <Typography variant="caption" color={x.state === 'sent' ? 'text.secondary' : 'error'}>
                        {x.state === 'sent' ? 'נשלח' : `נכשל: ${x.error || ''}`} · {x.to} · {dt(x.at)}
                    </Typography>
                </Box>
            ))}
            <Dialog open={!!pv} onClose={() => setPv(null)} maxWidth="sm" fullWidth>
                <DialogTitle>עדכון ללקוח — מייל</DialogTitle>
                <DialogContent>
                    {pv && !pv.to && <Alert severity="warning" sx={{ mb: 1 }}>לאיש הקשר אין מייל ב«עובדים» — מוסיפים אותו שם, ואז שולחים.</Alert>}
                    {pv?.to && <Typography variant="body2" sx={{ mb: 1 }}>אל: <bdi dir="ltr">{pv.to}</bdi> (איש הקשר ב«עובדים»)</Typography>}
                    <TextField fullWidth size="small" label="נושא" value={subject} onChange={e => setSubject(e.target.value)} sx={{ my: 1 }} inputProps={{ maxLength: 200, 'data-testid': 'svc-notice-subject' }} />
                    <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 1 }}><TemplatePick outlined templates={t.templates || []} onPick={setBody} testId="svc-notice-template" /></Box>
                    <TextField fullWidth multiline minRows={6} label="הטקסט" value={body} onChange={e => setBody(e.target.value)} inputProps={{ maxLength: 5000, 'data-testid': 'svc-notice-body' }} />
                    {pv && <SignaturePreview html={pv.signature ?? ''} fallback="בלי חתימה משלך — המייל נחתם בטקסט שלמעלה" />}
                    {pv?.survey_possible && <FormControlLabel sx={{ mt: 1 }} control={<Checkbox checked={survey} onChange={e => setSurvey(e.target.checked)} />}
                        label={`לצרף סקר שביעות רצון (קישור, בתוקף ${pv.survey_days} ימים)`} />}
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
                        המייל נשלח רק אחרי «שליחה», מהדואר היוצא של המערכת. הוא לא נכתב ל-Priority; נשמר בקריאה ובציר הזמן.
                    </Typography>
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setPv(null)}>ביטול</Button>
                    <Tooltip describeChild title="שליחת המייל לאיש הקשר מהדואר היוצא של המערכת (אחרי אישור); לא נכתב ל-Priority"><span><Button variant="contained" disabled={busy || !pv?.to || !subject.trim() || !body.trim()} onClick={send} data-testid="svc-notice-send">שליחה</Button></span></Tooltip>
                </DialogActions>
            </Dialog>
        </Paper>
    );
};
