/**
 * Labels and «מועד יעד» in the ticket card (CONCEPT.md §9 / §18, stage 5a-5) — the portal's own, never written to Priority.
 * Labels: anyone who works on tickets adds / removes them (≤ 10, ≤ 30 characters). «מועד יעד»: only the ticket's owner or the manager
 * (`t.can_due`); once it passed while the ticket is open, the owner's bell says so.
 */
import React, { useEffect, useState } from 'react';
import { Box, Button, Chip, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcTicketCard } from '../../types/serviceCalls';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
const localInput = (v: string) => { const d = new Date(v); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };

export const LabelsBar: React.FC<{ t: SvcTicketCard; canWrite: boolean; onCard: (c: SvcTicketCard) => void }> = ({ t, canWrite, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [adding, setAdding] = useState(false);
    const [tag, setTag] = useState('');
    const [known, setKnown] = useState<string[]>([]);
    const [editDue, setEditDue] = useState(false);
    const [due, setDue] = useState('');
    useEffect(() => {
        if (!adding) return undefined;
        let alive = true;
        api.svcTagsInUse().then(x => { if (alive) setKnown(x.tags); }).catch(() => undefined);
        return () => { alive = false; };
    }, [adding]);
    const act = async (fn: () => Promise<SvcTicketCard>) => {
        try { onCard(await fn()); return true; } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
    };
    const addTag = async () => {
        if (tag.trim() && await act(() => api.svcTags(t.docno, { add: [tag.trim()] }))) { setTag(''); setAdding(false); }
    };
    const late = !!t.due_at && new Date(t.due_at) <= new Date() && !['closed', 'final', 'cancelled'].includes(t.state);
    return (
        <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', flexWrap: 'wrap', mb: 1 }} data-testid="svc-labels">
            {t.tags.map(x => <Tooltip describeChild key={x} title={`תווית «${x}» — פנימית לפורטל, לא נשלחת ל-Priority${canWrite ? '; ✕ מסיר אותה' : ''}`}>
                <Chip size="small" color="secondary" variant="outlined" label={x}
                      onDelete={canWrite ? () => act(() => api.svcTags(t.docno, { remove: [x] })) : undefined} />
            </Tooltip>)}
            {canWrite && (!adding ? <Tooltip describeChild title="+ תווית — מוסיף לקריאה תווית פנימית (עד 10, עד 30 תווים); לא נשלחת ל-Priority ולא ללקוח"><Button size="small" color="inherit" onClick={() => setAdding(true)} data-testid="svc-tag-open">+ תווית</Button></Tooltip> : <>
                <TextField size="small" label="תווית" value={tag} autoFocus onChange={e => setTag(e.target.value)} sx={{ width: 150 }}
                           onKeyDown={e => { if (e.key === 'Enter') addTag(); if (e.key === 'Escape') setAdding(false); }}
                           slotProps={{ htmlInput: { list: 'svc-card-tags', maxLength: 30, 'data-testid': 'svc-tag-input' } }} />
                <datalist id="svc-card-tags">{known.filter(k => !t.tags.includes(k)).map(k => <option key={k} value={k} />)}</datalist>
                <Tooltip describeChild title="הוספת התווית לקריאה (גם Enter)"><span><Button size="small" variant="outlined" disabled={!tag.trim()} onClick={addTag} data-testid="svc-tag-add">הוספה</Button></span></Tooltip>
            </>)}
            <Box sx={{ flexGrow: 1 }} />
            {!editDue ? <>
                {t.due_at && <Tooltip describeChild title={`מועד יעד — מועד פנימי לסיום הטיפול; לא קשור ל-SLA ולא נכתב ל-Priority${late ? '. המועד עבר והקריאה עוד פתוחה' : ''}`}>
                    <Chip size="small" color={late ? 'error' : 'default'} variant={late ? 'filled' : 'outlined'} label={`מועד יעד: ${when(t.due_at)}`} data-testid="svc-due-chip" />
                </Tooltip>}
                {t.can_due && canWrite && <Tooltip describeChild title={t.due_at ? 'שינוי או הסרה של «מועד יעד»' : 'מועד יעד — קובעים מועד פנימי לסיום הטיפול; כשהוא עובר, מי שהקריאה אצלו מקבל התראה בפעמון'}>
                    <Button size="small" color="inherit" onClick={() => { setDue(t.due_at ? localInput(t.due_at) : ''); setEditDue(true); }} data-testid="svc-due-open">
                        {t.due_at ? 'שינוי' : 'מועד יעד'}
                    </Button>
                </Tooltip>}
            </> : <>
                <TextField size="small" type="datetime-local" label="מועד יעד" value={due} onChange={e => setDue(e.target.value)}
                           slotProps={{ inputLabel: { shrink: true }, htmlInput: { 'data-testid': 'svc-due-input' } }} />
                <Tooltip describeChild title="שמירת «מועד יעד» — נרשם בציר הזמן">
                    <span><Button size="small" variant="outlined" disabled={!due} data-testid="svc-due-save"
                        onClick={async () => { if (await act(() => api.svcDue(t.docno, new Date(due).toISOString()))) setEditDue(false); }}>שמירה</Button></span>
                </Tooltip>
                {t.due_at && <Tooltip describeChild title="הסרת «מועד יעד» מהקריאה"><Button size="small" color="inherit" onClick={async () => { if (await act(() => api.svcDue(t.docno, null))) setEditDue(false); }}>הסרה</Button></Tooltip>}
                <Button size="small" color="inherit" onClick={() => setEditDue(false)}>ביטול</Button>
            </>}
            {!t.tags.length && !t.due_at && !canWrite && <Typography variant="caption" color="text.secondary">אין תוויות</Typography>}
        </Box>
    );
};
