/**
 * Parts of a ticket view shared by the ticket page (pages/ServiceCallPage.tsx) and the side panel in the queue: the writes to Priority
 * (OutboxList) and the messages. The buttons are `SvcTicketActions.tsx`, the reply / note box `SvcComposer.tsx` (owner 2026-11-24).
 */
import React, { useState } from 'react';
import { TextLink } from './SvcDocLink';
import { Alert, Box, Button, Chip, Collapse, Tooltip, Typography } from '@mui/material';
import { AttachFile as AttachIcon, ExpandLess as LessIcon, ExpandMore as ExpandIcon, MailOutline as MailIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcMessage, SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { OUT_COLOR, dt, payloadText } from './svcTicketUtil';
import { SVC } from './svcStyle';

export const Field: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (
    <Box sx={{ display: 'flex', gap: 1, py: 0.5 }}>
        <Typography variant="body2" color="text.secondary" sx={{ width: 130, flexShrink: 0 }}>{label}</Typography>
        <Typography variant="body2" sx={{ wordBreak: 'break-word' }}>{value || '—'}</Typography>
    </Box>
);

/** what each state of a write to Priority means (the chip of a row in the opened list) */
const OUT_HINT: Record<string, string> = {
    pending: 'ממתין — העדכון עוד לא נשלח ל-Priority',
    sent: 'נשלח — Priority עודכן',
    failed: 'נכשל — Priority סירב; ההודעה שלו כתובה מתחת. «שוב» שולח שוב, «ביטול» מוותר',
    conflict: 'התנגשות — ב-Priority «סוג קריאה» כבר לא היה מה שהפורטל ציפה, או שהקריאה נסגרה שם; שום דבר לא נשלח. «שוב» שולח לפי מה שיש ב-Priority עכשיו',
    cancelled: 'בוטל — העדכון לא יישלח',
};

/** The writes to Priority: one status line (redesign 2026-11-22); a click opens the list. A failed write (owner 2026-11-24, «Service
 *  Calls v3»): the line is red and its «שוב» sends the failed ones again — the same retry as in the list. */
export const OutboxList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    const [busy, setBusy] = useState(false);
    if (!t.outbox.length) return null;
    const act = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    const pending = t.outbox.filter(o => o.state === 'pending').length;
    const bad = t.outbox.filter(o => o.state === 'failed' || o.state === 'conflict');
    const failed = bad.length;
    const [color, text] = failed ? ['#D32F2F', `${failed === 1 ? 'עדכון אחד' : `${failed} עדכונים`} ל-Priority נכשל${failed === 1 ? '' : 'ו'}`]
        : pending ? ['#FFB300', `${pending === 1 ? 'עדכון אחד ממתין' : `${pending} עדכונים ממתינים`} ל-Priority`] : ['#00C853', 'כל העדכונים נשלחו ל-Priority'];
    const retryAll = async () => {
        setBusy(true);
        try { for (const o of bad) onCard(await api.svcOutboxRetry(t.docno, o.id)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    return (
        <Box sx={{ mt: 1.5 }} data-testid="svc-outbox">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Box component="div" role="button" tabIndex={0} onClick={() => setOpen(!open)} onKeyDown={e => { if (e.key === 'Enter') setOpen(!open); }} data-testid="svc-outbox-toggle"
                    sx={{ display: 'flex', alignItems: 'center', gap: 1, cursor: 'pointer', py: 0.5, color: failed ? 'error.dark' : 'text.secondary', fontSize: 13 }}>
                    <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: color, flexShrink: 0 }} />
                    <span>{text}</span>
                    {open ? <LessIcon sx={{ fontSize: 18 }} /> : <ExpandIcon sx={{ fontSize: 18 }} />}
                </Box>
                {failed > 0 && t.can_work && <TextLink disabled={busy} onClick={retryAll} testid="svc-outbox-retry"
                    sx={{ fontSize: 13, color: 'error.dark', fontWeight: 600 }}>שוב</TextLink>}
            </Box>
            {!t.writes_enabled && pending > 0 && (
                <Alert severity="info" sx={{ my: 0.5, py: 0 }}>הכתיבה ל-Priority כבויה (בהגדרות המודול) — העדכונים ממתינים ויישלחו כשהיא תופעל.</Alert>
            )}
            <Collapse in={open}>
                {t.outbox.map(o => (
                    <Box key={o.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Tooltip describeChild title={OUT_HINT[o.state] || ''}><Chip size="small" color={OUT_COLOR[o.state]} label={o.state_label} /></Tooltip>
                            <Typography variant="body2" sx={{ flex: 1 }}>{payloadText(o.payload)}</Typography>
                            {(o.state === 'failed' || o.state === 'conflict') && t.can_work && <Button size="small" onClick={() => act(() => api.svcOutboxRetry(t.docno, o.id))}>שוב</Button>}
                            {['pending', 'failed', 'conflict'].includes(o.state) && t.can_work && <Button size="small" color="inherit" onClick={() => act(() => api.svcOutboxCancel(t.docno, o.id))}>ביטול</Button>}
                        </Box>
                        {o.error && <Typography variant="caption" color={o.state === 'pending' ? 'text.secondary' : 'error'} display="block">{o.error}</Typography>}
                        <Typography variant="caption" color="text.secondary">{dt(o.sent_at || o.created_at)}</Typography>
                    </Box>
                ))}
            </Collapse>
        </Box>
    );
};

/** Closed in the portal, still open in Priority (owner 2026-11-25): why, and «שליחת הסגירה שוב ל-Priority» when it can be queued again
 *  (a close that never reached Priority — «כתיבה ל-Priority» was off, a write of the old kind was cancelled). */
export const PrioOpenNote: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const c = t.close_resend;
    if (!c) return null;
    const send = async () => {
        setBusy(true);
        try { onCard(await api.svcResendClose(t.docno)); enqueueSnackbar(t.writes_enabled ? 'הסגירה נשלחה שוב ל-Priority' : 'הסגירה ממתינה — «כתיבה ל-Priority» כבויה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    return (
        <Alert severity="warning" sx={{ mt: 1.5, py: 0.25 }} data-testid="svc-prio-open"
            action={!c.why && c.can ? <Button size="small" color="inherit" disabled={busy} onClick={send} data-testid="svc-resend-close">שליחת הסגירה שוב ל-Priority</Button> : undefined}>
            נסגרה בפורטל, אבל ב-Priority היא עוד פתוחה (שם: «{t.prio_status || '—'}»).{c.why ? ` ${c.why.replace(/^נסגרה בפורטל; /, '')}.` : ' הסגירה לא הגיעה ל-Priority.'}
        </Alert>
    );
};

const MSG_STYLE: Record<string, { bg: string; border: string; label: string }> = {
    customer: { bg: '#F5F7FA', border: '#E3E8EF', label: 'לקוח' },
    reply: { bg: '#EAF7FC', border: '#B3E5FC', label: 'טכנאי' },
    unknown: { bg: '#F5F7FA', border: '#E3E8EF', label: 'לא מזוהה' },
    internal: { bg: '#FFF8E1', border: '#FFE082', label: 'פנימי בלבד' },
};
const SOURCE: Record<string, string> = { bots: 'מייל / WhatsApp / עוזר קולי', priority: 'Priority', portal: 'הפורטל', internal: 'הפורטל', unknown: '' };

/**
 * The messages. `chat` (owner 2026-11-22, the «Service Calls v2» design): a conversation — oldest first, the customer's
 * bubbles on the left (the end), ours on the right (the start — owner 2026-11-23, as in Priority), at most 86% wide. The internal
 * notes are a conversation too (owner 2026-11-22: «like with the customer») — mine on the right, the colleagues' on the left. Without `chat`: full width, newest first.
 */
export const MessageList: React.FC<{ items: SvcMessage[]; empty: string; chat?: boolean }> = ({ items, empty, chat }) => {
    const list = chat ? [...items].reverse() : items;           // the API sends newest first
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
            {list.length === 0 && <Typography variant="body2" color="text.secondary">{empty}</Typography>}
            {list.map(m => {
                const st = MSG_STYLE[m.kind] || MSG_STYLE.unknown;
                return (
                    <Box key={m.id} sx={{ display: 'flex', justifyContent: chat && !(m.kind === 'reply' || (m.kind === 'internal' && m.mine)) ? 'flex-end' : 'flex-start' }}>
                        <Box sx={{ maxWidth: chat ? '86%' : '100%', width: chat ? 'auto' : '100%', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 0.75,
                            px: 1.75, py: 1.25, borderRadius: '10px', bgcolor: st.bg, border: 1, borderColor: st.border }} data-testid={`svc-msg-${m.kind}`}>
                            {/* one line: the author, «לקוח · מקור» (cut with «…» when narrow), the send state, the time at the far end */}
                            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'baseline', minWidth: 0 }}>
                                <Typography component="span" sx={{ fontSize: 12.5, fontWeight: 600, whiteSpace: 'nowrap', flexShrink: 0 }}>{m.author || st.label}</Typography>
                                <Typography component="span" title={SOURCE[m.source] || undefined} sx={{ fontSize: 12.5, color: SVC.hint, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', minWidth: 0 }}>
                                    {st.label}{SOURCE[m.source] ? ` · ${SOURCE[m.source]}` : ''}</Typography>
                                {m.send_state && <Chip size="small" label={m.send_state} title={m.send_state === 'נשלח' ? 'התשובה הגיעה ל-Priority' : m.send_state === 'ממתין' ? 'התשובה עוד לא נשלחה ל-Priority' : 'השליחה ל-Priority לא עברה — הסיבה מתחת'} color={m.send_state === 'נשלח' ? 'success' : m.send_state === 'ממתין' ? 'warning' : 'error'} sx={{ height: 20, alignSelf: 'center', flexShrink: 0 }} />}
                                {m.mail && <Tooltip describeChild title={m.mail.state === 'sent' ? `נשלחה גם במייל אל ${m.mail.to || 'הלקוח'}` : `המייל אל ${m.mail.to || 'הלקוח'} לא נשלח${m.mail.error ? `: ${m.mail.error}` : ''} — התשובה עצמה נשמרה`}>
                                    <Chip size="small" variant="outlined" icon={<MailIcon />} label={m.mail.state === 'sent' ? 'גם במייל' : 'המייל נכשל'} color={m.mail.state === 'sent' ? 'primary' : 'error'}
                                        data-testid="svc-msg-mail" sx={{ height: 20, alignSelf: 'center', flexShrink: 0, '& .MuiChip-icon': { fontSize: 14 } }} />
                                </Tooltip>}
                                <Typography component="span" sx={{ ml: 'auto', pl: 1, fontSize: 12, color: SVC.hint, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', flexShrink: 0 }}>{dt(m.at)}</Typography>
                            </Box>
                            {m.text && <Typography sx={{ fontSize: 14, lineHeight: 1.55, color: '#37474F', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{m.text}</Typography>}
                            {m.send_error && <Typography variant="caption" color="error" display="block">{m.send_error}</Typography>}
                            {!!m.files?.length && <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }} data-testid="svc-msg-files">
                                {m.files.map(f => (
                                    <Tooltip key={f.id} describeChild title={f.send_error || (f.send_state === 'נשלח' ? 'צורף לקריאה ב-Priority' : f.send_state === 'ממתין' ? 'עוד לא צורף ב-Priority' : f.send_state || '')}>
                                        <Chip size="small" icon={<AttachIcon />} label={`${f.name}${f.send_state && f.send_state !== 'נשלח' ? ` · ${f.send_state}` : ''}`} clickable
                                            color={f.send_state === 'נכשל' || f.send_state === 'התנגשות' ? 'error' : 'default'} variant="outlined"
                                            onClick={() => api.svcFileDownload(f.id, f.name).catch(() => undefined)} sx={{ maxWidth: 260, bgcolor: '#fff' }} />
                                    </Tooltip>
                                ))}
                            </Box>}
                        </Box>
                    </Box>
                );
            })}
        </Box>
    );
};
