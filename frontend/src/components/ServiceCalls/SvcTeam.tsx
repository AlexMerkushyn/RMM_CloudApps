/**
 * Followers and mentions in the ticket card (CONCEPT.md Т16, stage 5a-3) — inside the portal only, never to the customer / Priority.
 * FollowBar — «מעקב» (me / a colleague) and who follows; NoteComposer — an internal note with mentions («לידיעה» / «נדרשת תשובה עד»);
 * MentionList — the mentions of the ticket, with «תשובה» / «ראיתי» for the ones asked of me.
 */
import React, { useEffect, useState } from 'react';
import { Box, Button, Chip, MenuItem, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcTicketCard } from '../../types/serviceCalls';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
type Person = { id: string; name: string };
const usePeople = (on: boolean) => {
    const [people, setPeople] = useState<Person[]>([]);
    useEffect(() => {
        if (!on) return undefined;
        let alive = true;
        api.svcPeople().then(x => { if (alive) setPeople(x); }).catch(() => undefined);
        return () => { alive = false; };
    }, [on]);
    return people;
};

export const FollowBar: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [adding, setAdding] = useState(false);
    const people = usePeople(adding);
    const act = async (fn: () => Promise<SvcTicketCard>) => { try { onCard(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    return (
        <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', flexWrap: 'wrap', mb: 1 }} data-testid="svc-follow">
<Tooltip describeChild title={t.team.following ? 'במעקב שלך — לחיצה מפסיקה לעקוב' : 'מעקב — תקבל/י בפעמון «עדכון בקריאה שבמעקב» כשמישהו אחר משנה בה משהו'}>
                <Button size="small" variant={t.team.following ? 'contained' : 'outlined'} onClick={() => act(() => api.svcFollow(t.docno, !t.team.following))} data-testid="svc-follow-toggle">
                    {t.team.following ? 'במעקב שלי' : 'מעקב'}
                </Button>
            </Tooltip>
            {t.team.followers.map(f => <Tooltip describeChild key={f.id} title="עוקב/ת אחרי הקריאה — מקבל/ת בפעמון את השינויים של אחרים"><Chip size="small" variant="outlined" label={f.name} /></Tooltip>)}
            {!adding ? <Tooltip describeChild title="הוספת עוקב — עמית שיקבל בפעמון את השינויים בקריאה; רק העוקב עצמו מפסיק לעקוב"><Button size="small" color="inherit" onClick={() => setAdding(true)}>הוספת עוקב</Button></Tooltip>
                : <TextField select size="small" label="עוקב" value="" sx={{ minWidth: 150 }} onChange={e => { setAdding(false); act(() => api.svcFollow(t.docno, true, e.target.value)); }}>
                    {people.filter(p => !t.team.followers.some(f => f.id === p.id)).map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                </TextField>}
        </Box>
    );
};

type Draft = { user_id: string; name: string; kind: 'info' | 'answer'; due: string };

export const NoteComposer: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [text, setText] = useState('');
    const [ms, setMs] = useState<Draft[]>([]);
    const [picking, setPicking] = useState(false);
    const [busy, setBusy] = useState(false);
    const people = usePeople(picking);
    const send = async () => {
        setBusy(true);
        try {
            onCard(await api.svcNote(t.docno, text.trim(), ms.map(m => ({ user_id: m.user_id, kind: m.kind, due_at: m.kind === 'answer' ? new Date(m.due).toISOString() : undefined }))));
            setText(''); setMs([]); enqueueSnackbar('ההערה נוספה', { variant: 'success' });
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: '10px', borderColor: '#FFD54F', bgcolor: '#FFFDF5' }} data-testid="svc-note-composer">
            <TextField fullWidth multiline minRows={2} size="small" label="הערה פנימית (לא נשלחת ללקוח)" title="הערה פנימית — נשארת בפורטל, לא נשלחת ללקוח ולא ל-Priority" value={text} onChange={e => setText(e.target.value)} inputProps={{ 'data-testid': 'svc-note-text', maxLength: 8000 }} />
            {ms.map((m, i) => (
                <Box key={m.user_id} sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 1, flexWrap: 'wrap' }}>
                    <Tooltip describeChild title="אזכור — ההערה תגיע לפעמון של העמית; ✕ מוריד את האזכור"><Chip size="small" color="primary" label={`@ ${m.name}`} onDelete={() => setMs(ms.filter((_, k) => k !== i))} /></Tooltip>
                    <TextField select size="small" value={m.kind} title="«לידיעה» — העמית מסמן «ראיתי»; «נדרשת תשובה עד» — העמית עונה עד המועד, ואם לא — גם את/ה מקבל/ת בפעמון" sx={{ minWidth: 140 }} onChange={e => setMs(ms.map((x, k) => (k === i ? { ...x, kind: e.target.value as Draft['kind'] } : x)))}>
                        <MenuItem value="info">לידיעה</MenuItem>
                        <MenuItem value="answer">נדרשת תשובה עד</MenuItem>
                    </TextField>
                    {m.kind === 'answer' && <TextField type="datetime-local" size="small" value={m.due} onChange={e => setMs(ms.map((x, k) => (k === i ? { ...x, due: e.target.value } : x)))} />}
                </Box>
            ))}
            <Box sx={{ display: 'flex', gap: 1, mt: 1, alignItems: 'center' }}>
                <Tooltip describeChild title="הוספת הערה — שומר את ההערה הפנימית בקריאה (והאזכורים יוצאים לפעמון)">
                    <span><Button size="small" variant="contained" color="warning" disabled={busy || !text.trim() || ms.some(m => m.kind === 'answer' && !m.due)} onClick={send} data-testid="svc-note-send">הוספת הערה</Button></span>
                </Tooltip>
                {!picking ? <Tooltip describeChild title="@ אזכור — מזכירים עמית בהערה: «לידיעה» או «נדרשת תשובה עד»"><Button size="small" onClick={() => setPicking(true)} data-testid="svc-mention-add">@ אזכור</Button></Tooltip>
                    : <TextField select size="small" label="את מי להזכיר" value="" sx={{ minWidth: 160 }} onChange={e => {
                        const p = people.find(x => x.id === e.target.value); setPicking(false);
                        if (p && !ms.some(m => m.user_id === p.id)) setMs([...ms, { user_id: p.id, name: p.name, kind: 'info', due: localInput(new Date(Date.now() + 2 * 3600 * 1000)) }]);
                    }}>
                        {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                    </TextField>}
            </Box>
        </Paper>
    );
};

export const MentionList: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [answer, setAnswer] = useState<Record<number, string>>({});
    if (!t.team.mentions.length) return null;
    const act = async (fn: () => Promise<SvcTicketCard>) => { try { onCard(await fn()); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } };
    return (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, borderRadius: 2 }} data-testid="svc-mentions">
            <Typography variant="subtitle2" fontWeight={700}>אזכורים</Typography>
            {t.team.mentions.map(m => (
                <Box key={m.id} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Typography variant="body2" title="מי הזכיר את מי">{m.from} ← @ {m.to}</Typography>
                        <Tooltip describeChild title={m.state === 'done' ? 'האזכור טופל' : m.kind === 'answer' ? 'העמית צריך לענות עד המועד' : 'לידיעה — העמית מסמן «ראיתי»'}>
                            <Chip size="small" variant="outlined" color={m.state === 'done' ? 'success' : m.late ? 'error' : 'warning'}
                                label={m.state === 'done' ? (m.kind === 'answer' ? 'נענה' : 'נראה') : m.kind === 'answer' ? `נדרשת תשובה עד ${when(m.due_at)}` : 'לידיעה'} />
                        </Tooltip>
                        {m.late && m.state === 'done' && <Tooltip describeChild title="התשובה הגיעה אחרי המועד שנדרש"><Chip size="small" color="error" variant="outlined" label="באיחור" /></Tooltip>}
                    </Box>
                    {m.answer && <Typography variant="body2" color="text.secondary">↩ {m.answer}</Typography>}
                    {m.to_me && m.state === 'open' && (m.kind === 'info'
                        ? <Tooltip describeChild title="ראיתי — מסמן שקראת את האזכור"><Button size="small" onClick={() => act(() => api.svcMentionSeen(m.id))}>ראיתי</Button></Tooltip>
                        : <Box sx={{ display: 'flex', gap: 1, mt: 0.5 }}>
                            <TextField size="small" fullWidth placeholder="התשובה שלך" value={answer[m.id] || ''} onChange={e => setAnswer({ ...answer, [m.id]: e.target.value })} />
                            <Tooltip describeChild title="תשובה — נשמרת כהערה פנימית בקריאה, ומי ששאל רואה אותה"><span><Button size="small" variant="contained" disabled={!(answer[m.id] || '').trim()} onClick={() => act(() => api.svcMentionAnswer(m.id, answer[m.id]))} data-testid="svc-mention-answer">תשובה</Button></span></Tooltip>
                        </Box>)}
                </Box>
            ))}
        </Paper>
    );
};
