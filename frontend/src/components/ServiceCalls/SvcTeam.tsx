/**
 * Followers and mentions in the ticket card (CONCEPT.md Т16, stage 5a-3) — inside the portal only, never to the customer / Priority.
 * FollowBar — «מעקב» (me / a colleague) and who follows; the internal note with mentions is `SvcComposer.TicketComposer` (2026-11-24);
 * MentionList — the mentions of the ticket, with «תשובה» / «ראיתי» for the ones asked of me.
 */
import React, { useEffect, useState } from 'react';
import { Box, Button, Chip, MenuItem, Paper, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcTicketCard } from '../../types/serviceCalls';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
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
