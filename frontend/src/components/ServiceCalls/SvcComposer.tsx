/**
 * The one box for writing in a ticket (owner 2026-11-24; files with a reply — owner 2026-11-25, `POST …/reply-files`, they go to
 * the ticket's attachments in Priority) (owner 2026-11-24, the «Service Calls v3» handoff §5): two text tabs — «תשובה ללקוח» (blue) and
 * «הערה פנימית» (amber) — one framed text area, the bar (Claude's draft and the template for a reply; @ mention and an internal file for
 * a note; the send button at the end) and one hint line under it saying what happens. Sticky at the bottom of the side panel, under the
 * tabs on the ticket page. The same API as before: a reply is `POST …/reply` (written to Priority through the outbox), a note `POST
 * …/notes` with its mentions (stays in the portal). No browser confirm any more — the hint line says it.
 * «שליחה כמייל ללקוח» (owner 2026-11-28): the reply also by e-mail to the contact's address in «עובדים» — asked once more with the
 * address; the customer's answer comes back through Mail2Priority (backend notices.reply_mail). Owner 2026-11-28: the confirm shows the
 * sender's «חתימה למיילים» (from «הפרופיל שלי») that closes the e-mail, and «תבנית» is always there for a reply (the templates of
 * «הגדרות» → «תבניות»; none yet → a hint where to add them).
 * What is not sent yet stays with the ticket — the side panel's «דף מלא» opens the page with the same text, mentions, files and tab
 * (owner 2026-12-04, `svcTicketDraft.ts`).
 * Who may: a reply — only the ticket's owner while it is open in Priority (otherwise a grey line says why, with «קח אליי» when nobody has
 * it); a note — everyone who works on tickets.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
    Box, Button, ButtonBase, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, InputBase, Menu, MenuItem, TextField, Tooltip, Typography,
} from '@mui/material';
import { AttachFile as AttachIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcReplyResult, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { DraftButton } from './SvcAssist';
import { UploadButton } from './SvcFiles';
import { INTERNAL_ACCEPT, REPLY_ACCEPT, REPLY_MAX_FILES, REPLY_MAX_MB } from './svcFileTypes';
import { localInput } from './svcTicketUtil';
import { SVC, V3 } from './svcStyle';
import type { ComposeMode } from './useSvcTicket';
import { readDraft, saveDraft } from './svcTicketDraft';

type Mention = { user_id: string; name: string; kind: 'info' | 'answer'; due: string };

const HINT: Record<ComposeMode, string> = {
    reply: 'תתווסף לטקסט הקריאה ב-Priority והלקוח יראה אותה',
    note: 'לא נשלחת ללקוח ולא ל-Priority · @ מזכיר עמית',
};

export const TicketComposer: React.FC<{ t: SvcTicketCard; mode: ComposeMode; onMode: (m: ComposeMode) => void; onCard: (c: SvcTicketCard) => void; onSent?: (m: ComposeMode) => void; footer?: boolean }> = ({ t, mode, onMode, onCard, onSent, footer }) => {
    const { enqueueSnackbar } = useSnackbar();
    // the draft moves with the ticket between the side panel and «דף מלא» (owner 2026-12-04, svcTicketDraft.ts)
    const [text, setText] = useState<Record<ComposeMode, string>>(() => readDraft(t.docno).text);
    const [ms, setMs] = useState<Mention[]>(() => readDraft(t.docno).ms);
    const [people, setPeople] = useState<{ id: string; name: string }[] | null>(null);
    const [at, setAt] = useState<HTMLElement | null>(null);
    const [busy, setBusy] = useState(false);
    const [files, setFiles] = useState<File[]>(() => readDraft(t.docno).files);   // attached to the reply → the ticket's attachments in Priority (owner 2026-11-25)
    const [byMail, setByMail] = useState(() => readDraft(t.docno).byMail);         // «שליחה כמייל ללקוח» (owner 2026-11-28) — asked again with the address
    const [confirm, setConfirm] = useState(false);
    const [sigHtml, setSigHtml] = useState<string | null>(null);   // the confirm's preview of «חתימה למיילים» ('' = none)
    const pick = useRef<HTMLInputElement>(null);
    const docno = t.docno;
    useEffect(() => { saveDraft(docno, { text, ms, files, byMail }); }, [docno, text, ms, files, byMail]);
    if (!t.can_work) return null;
    const closed = ['closed', 'final', 'cancelled'].includes(t.state) || !t.prio_active;
    const canReply = t.mine && t.prio_active;
    const note = mode === 'note';
    const value = text[mode];
    const set = (v: string) => setText(x => ({ ...x, [mode]: v }));
    const send = async () => {
        setBusy(true);
        try {
            if (note) {
                onCard(await api.svcNote(t.docno, value.trim(), ms.map(m => ({ user_id: m.user_id, kind: m.kind, due_at: m.kind === 'answer' ? new Date(m.due).toISOString() : undefined }))));
                setMs([]); enqueueSnackbar('ההערה נשמרה', { variant: 'success' });
            } else {
                const email = byMail && !mailWhy;
                let r: SvcReplyResult;
                if (files.length) {
                    r = await api.svcReplyFiles(t.docno, value.trim(), files, email);
                    setFiles([]);
                    enqueueSnackbar(value.trim() ? 'התשובה והקבצים יישלחו ל-Priority' : 'הקבצים יצורפו לקריאה ב-Priority', { variant: 'success' });
                } else {
                    r = await api.svcReply(t.docno, value.trim(), email);
                    enqueueSnackbar('התשובה תישלח ל-Priority', { variant: 'success' });
                }
                onCard(r);
                if (r.mail?.state === 'sent') enqueueSnackbar(`המייל נשלח אל ${r.mail.to}`, { variant: 'success' });
                else if (r.mail) enqueueSnackbar(`התשובה נשמרה, אבל המייל לא נשלח: ${r.mail.error || ''}`, { variant: 'error', autoHideDuration: 10000 });
                setByMail(false);
            }
            set(''); onSent?.(mode);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    const take = async () => {
        setBusy(true);
        try { onCard(await api.svcTake(t.docno, t.version)); enqueueSnackbar('הקריאה אצלך', { variant: 'success' }); window.dispatchEvent(new Event('svc-timer')); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    const addFiles = (list: FileList | null) => {
        const got = Array.from(list || []);
        const big = got.filter(f => f.size > REPLY_MAX_MB * 1024 * 1024);
        if (big.length) enqueueSnackbar(`גדול מדי (עד ${REPLY_MAX_MB}MB): ${big.map(f => f.name).join(', ')}`, { variant: 'warning' });
        const next = [...files, ...got.filter(f => f.size <= REPLY_MAX_MB * 1024 * 1024)];
        if (next.length > REPLY_MAX_FILES) enqueueSnackbar(`עד ${REPLY_MAX_FILES} קבצים בתשובה אחת`, { variant: 'warning' });
        setFiles(next.slice(0, REPLY_MAX_FILES));
        if (pick.current) pick.current.value = '';
    };
    const mail = t.notify?.reply_mail;
    const mailWhy = mail ? mail.why : 'לא זמין';
    const askMail = () => {
        setConfirm(true); setSigHtml(null);
        api.mySignature().then(sg => setSigHtml(sg.preview || '')).catch(() => setSigHtml(''));
    };
    const onSend = () => (!note && byMail && !mailWhy ? askMail() : send());
    const pickPeople = async (el: HTMLElement) => {
        setAt(el);
        if (!people) { try { setPeople(await api.svcPeople()); } catch { setPeople([]); } }
    };
    const tab = (m: ComposeMode, label: string) => {
        const on = mode === m;
        const line = m === 'note' ? V3.note.tab : '#00A8E8';
        return (
            <ButtonBase onClick={() => onMode(m)} aria-pressed={on} data-testid={`svc-compose-${m}`}
                sx={{ px: 0.5, pb: 0.5, mb: '-1px', fontSize: 13.5, fontWeight: on ? 600 : 400, borderBottom: 2, borderColor: on ? line : 'transparent',
                    color: on ? (m === 'note' ? V3.note.text : 'primary.dark') : 'text.secondary' }}>{label}</ButtonBase>
        );
    };
    // a reply that this person cannot send — say why, in one grey line
    const blocked = mode === 'reply' && !canReply ? (closed ? 'הקריאה סגורה'
        : !t.owner ? 'כדי לענות ללקוח — קח את הקריאה' : `רק ${t.owner} עונה ללקוח בקריאה הזו`) : '';
    return (
        <Box sx={footer ? { px: 2, pt: 1, pb: 1.25, borderTop: 1, borderColor: SVC.border, bgcolor: 'background.paper' } : { mt: 1.5 }} data-testid="svc-composer">
            <Box sx={{ display: 'flex', gap: 2, borderBottom: 1, borderColor: SVC.rowLine, mb: 1 }}>
                {tab('reply', 'תשובה ללקוח')}
                {tab('note', 'הערה פנימית')}
            </Box>
            {blocked ? (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.5, py: 1, borderRadius: '10px', bgcolor: SVC.elevated, color: 'text.secondary', fontSize: 13.5 }} data-testid="svc-compose-blocked">
                    <Box sx={{ flex: 1 }}>{blocked}</Box>
                    {!closed && !t.owner && <Button size="small" variant="contained" disabled={busy} onClick={take}>קח אליי</Button>}
                </Box>
            ) : <>
                <Box sx={{ border: 1, borderColor: note ? V3.note.border : '#CFD8DC', bgcolor: note ? V3.note.bg : 'background.paper', borderRadius: '10px', overflow: 'hidden',
                    '&:focus-within': { borderColor: note ? V3.note.tab : 'primary.main' } }} data-testid={note ? 'svc-note-composer' : undefined}>
                    <InputBase fullWidth multiline minRows={1} maxRows={8} value={value} onChange={e => set(e.target.value)}
                        placeholder={note ? 'הערה פנימית — רק לצוות' : 'תשובה ללקוח…'}
                        inputProps={{ 'data-testid': note ? 'svc-note-text' : 'svc-reply-text', maxLength: 8000, 'aria-label': note ? 'הערה פנימית' : 'תשובה ללקוח' }}
                        sx={{ px: 1.5, pt: 1, pb: 0.5, fontSize: 14, '& textarea': { minHeight: 44 } }} />
                    {!note && files.length > 0 && <Box sx={{ px: 1.25, pb: 0.75, display: 'flex', gap: 0.75, flexWrap: 'wrap' }} data-testid="svc-reply-files">
                        {files.map((f, i) => <Chip key={`${f.name}-${i}`} size="small" icon={<AttachIcon />} label={f.name} onDelete={() => setFiles(files.filter((_, k) => k !== i))} />)}
                    </Box>}
                    {note && ms.length > 0 && <Box sx={{ px: 1.25, pb: 0.75, display: 'flex', flexDirection: 'column', gap: 0.75 }}>
                        {ms.map((m, i) => (
                            <Box key={m.user_id} sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Chip size="small" color="primary" label={`@ ${m.name}`} onDelete={() => setMs(ms.filter((_, k) => k !== i))} />
                                <TextField select size="small" variant="standard" value={m.kind} sx={{ minWidth: 130 }} onChange={e => setMs(ms.map((x, k) => (k === i ? { ...x, kind: e.target.value as Mention['kind'] } : x)))}>
                                    <MenuItem value="info">לידיעה</MenuItem>
                                    <MenuItem value="answer">נדרשת תשובה עד</MenuItem>
                                </TextField>
                                {m.kind === 'answer' && <TextField type="datetime-local" size="small" variant="standard" value={m.due} onChange={e => setMs(ms.map((x, k) => (k === i ? { ...x, due: e.target.value } : x)))} />}
                            </Box>
                        ))}
                    </Box>}
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, px: 0.75, py: 0.5, borderTop: 1, borderColor: note ? '#FFE082' : SVC.rowLine, bgcolor: note ? 'transparent' : SVC.elevated }}>
                        {!note && <DraftButton t={t} onDraft={d => setText(x => ({ ...x, reply: d }))} />}
                        {!note && <TemplatePick templates={t.templates || []} onPick={set} testId="svc-reply-template" />}
                        {!note && <>
                            <input ref={pick} type="file" hidden multiple accept={REPLY_ACCEPT} data-testid="svc-reply-file-input" onChange={e => addFiles(e.target.files)} />
                            <Tooltip title={`צירוף קבצים לתשובה — יצורפו לקריאה ב-Priority (עד ${REPLY_MAX_FILES}, ${REPLY_MAX_MB}MB כל אחד)`}>
                                <Button size="small" onClick={() => pick.current?.click()} startIcon={<AttachIcon sx={{ fontSize: 16 }} />} data-testid="svc-reply-attach"
                                    sx={{ minWidth: 0, px: 0.75, fontSize: 13, color: 'text.secondary' }}>קובץ</Button>
                            </Tooltip>
                        </>}
                        {note && <Button size="small" onClick={e => pickPeople(e.currentTarget)} data-testid="svc-mention-add" sx={{ minWidth: 0, px: 0.75, fontSize: 13 }}>@ אזכור</Button>}
                        {note && <UploadButton icon label="קובץ פנימי (נשאר בפורטל)" accept={INTERNAL_ACCEPT} testId="svc-compose-file" upload={async f => onCard(await api.svcFileUpload(t.docno, f))} />}
                        <Box sx={{ flex: 1 }} />
                        <Button size="small" variant="contained" color={note ? 'warning' : 'primary'} disabled={busy || (!value.trim() && (note || !files.length)) || (note && ms.some(m => m.kind === 'answer' && !m.due))}
                            onClick={onSend} data-testid={note ? 'svc-note-send' : 'svc-reply-send'}
                            sx={{ '&.Mui-disabled': { bgcolor: note ? '#FFE9A8' : V3.sendOff, color: '#fff' } }}>{note ? 'שמירת הערה' : 'שליחה ללקוח'}</Button>
                    </Box>
                </Box>
                {!note && <Tooltip title={mailWhy || `גם במייל אל ${mail?.to} — תשובת הלקוח למייל תחזור לקריאה (Mail2Priority, ${mail?.reply_to})`}>
                    <FormControlLabel sx={{ mt: 0.25, mr: 0 }} control={<Checkbox size="small" checked={byMail && !mailWhy} disabled={!!mailWhy} onChange={e => setByMail(e.target.checked)}
                        inputProps={{ 'aria-label': 'שליחה כמייל ללקוח' }} data-testid="svc-reply-email" />}
                        label={<Typography sx={{ fontSize: 13 }}>שליחה כמייל ללקוח{mailWhy ? '' : <Typography component="span" sx={{ fontSize: 12, color: 'text.secondary' }}> · <bdi dir="ltr">{mail?.to}</bdi></Typography>}</Typography>} />
                </Tooltip>}
                <Typography sx={{ fontSize: 11.5, color: SVC.hint, mt: 0.5 }}>{HINT[mode]}{!note && files.length > 0 ? ' · הקבצים יצורפו לקריאה ב-Priority' : ''}{!note && byMail && !mailWhy ? ' · ותישלח גם במייל ללקוח' : ''}</Typography>
            </>}
            <Dialog open={confirm} onClose={() => setConfirm(false)} maxWidth="xs" fullWidth data-testid="svc-reply-email-confirm">
                <DialogTitle>שליחת מייל ללקוח</DialogTitle>
                <DialogContent>
                    <Typography>האם את/ה בטוח/ה שברצונך לשלוח מייל לכתובת <b><bdi dir="ltr">{mail?.to}</bdi></b>?</Typography>
                    <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                        התשובה תתווסף לקריאה ב-Priority כרגיל, ותישלח גם במייל{files.length ? ' עם הקבצים' : ''}. בנושא המייל יופיע מספר הקריאה — אם הלקוח ישיב, התשובה תצורף לקריאה ותופיע בהתכתבות.
                    </Typography>
                    <SignaturePreview html={sigHtml} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setConfirm(false)}>ביטול</Button>
                    <Button variant="contained" onClick={() => { setConfirm(false); send(); }} data-testid="svc-reply-email-ok">שליחה</Button>
                </DialogActions>
            </Dialog>
            <Menu anchorEl={at} open={!!at} onClose={() => setAt(null)}>
                {(people || []).filter(p => !ms.some(m => m.user_id === p.id)).map(p => (
                    <MenuItem key={p.id} onClick={() => { setAt(null); setMs([...ms, { user_id: p.id, name: p.name, kind: 'info', due: localInput(new Date(Date.now() + 2 * 3600 * 1000)) }]); }}>{p.name}</MenuItem>
                ))}
            </Menu>
        </Box>
    );
};

/** «תבנית» (the templates of «הגדרות» → «תבניות», filled with the ticket's details by the server) — for a reply and «עדכון ללקוח»;
 *  none yet → one disabled line saying where to add them (owner 2026-11-28). */
export const TemplatePick: React.FC<{ templates: { id: number; title: string; text: string }[]; onPick: (text: string) => void; testId: string; outlined?: boolean }> = ({ templates, onPick, testId, outlined }) => (
    <TextField select size="small" variant={outlined ? 'outlined' : 'standard'} value="" label={outlined ? 'תבנית' : undefined}
        onChange={e => { const tp = templates.find(x => String(x.id) === e.target.value); if (tp) onPick(tp.text); }}
        SelectProps={{ displayEmpty: !outlined, renderValue: () => (outlined ? '' : 'תבנית'), ...(outlined ? {} : { disableUnderline: true }) } as object}
        sx={outlined ? { minWidth: 180 } : { minWidth: 76, '& .MuiSelect-select': { fontSize: 13, color: 'text.secondary', py: 0.25 } }}
        inputProps={{ 'data-testid': testId }}>
        {templates.map(tp => <MenuItem key={tp.id} value={String(tp.id)}>{tp.title}</MenuItem>)}
        {!templates.length && <MenuItem value="" disabled sx={{ whiteSpace: 'normal', maxWidth: 280, fontSize: 13 }}>אין תבניות פעילות — מוסיפים ב«ניהול» ← «מודולים ואינטגרציות» ← «קריאות שירות» ← «תבניות»</MenuItem>}
    </TextField>
);

/** what closes the e-mail: the sender's «חתימה למיילים» — the server's own markup (escaped text, the picture as a data URI) */
export const SignaturePreview: React.FC<{ html: string | null; fallback?: string }> = ({ html, fallback }) => (
    <Box sx={{ mt: 1.5, p: 1.25, borderRadius: 2, bgcolor: SVC.elevated }} data-testid="svc-mail-signature">
        <Typography sx={{ fontSize: 12, color: 'text.secondary', mb: 0.5 }}>החתימה שתתווסף למייל</Typography>
        {html === null ? <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>…</Typography>
            : html ? <Box sx={{ '& [data-signature]': { mt: '0 !important' } }} dangerouslySetInnerHTML={{ __html: html }} />
                : <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{fallback || '«בברכה,» ושמך'} — חתימה משלך מגדירים ב«הפרופיל שלי» ← «חתימה למיילים».</Typography>}
    </Box>
);
