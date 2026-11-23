/**
 * «קריאות שירות» — checklists and «פעולות מוכנות» in the card (CONCEPT.md §9 Т15 / Т20, stage 2f).
 * «צ'ק-ליסט»: a checklist of the settings or a «נהלי עבודה» procedure of the ticket's company → the chosen items become tasks.
 * «פעולה מוכנה…»: fills a reply / a wait / a task / a checklist — everything is shown and editable; only «ביצוע» runs it.
 */
import React, { useState } from 'react';
import {
    Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, ListSubheader, Menu, MenuItem, TextField, Typography, Tooltip } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcChecklistItem, SvcPreparedAction, SvcTicketCard } from '../../types/serviceCalls';

const localInput = (iso: string | null) => {
    if (!iso) return '';
    const d = new Date(iso);
    return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

const ItemsPicker: React.FC<{ items: (SvcChecklistItem & { on: boolean })[]; onChange: (x: (SvcChecklistItem & { on: boolean })[]) => void }> = ({ items, onChange }) => (
    <Box data-testid="svc-checklist-items">
        {items.map((it, i) => (
            <Box key={i} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                <Checkbox size="small" checked={it.on} onChange={e => onChange(items.map((x, j) => (j === i ? { ...x, on: e.target.checked } : x)))} inputProps={{ 'aria-label': it.text }} />
                <Typography variant="body2" sx={{ flex: 1 }}>{it.text}</Typography>
                <Tooltip describeChild title={it.required ? 'משימת חובה — לא סוגרים את הקריאה לפני שבוצעה; לחיצה מבטלת' : 'לחיצה הופכת את הסעיף למשימת חובה — לא סוגרים את הקריאה לפני שבוצעה'}>
                    <Chip size="small" clickable color={it.required ? 'warning' : 'default'} variant={it.required ? 'filled' : 'outlined'} label="חובה"
                        onClick={() => onChange(items.map((x, j) => (j === i ? { ...x, required: !x.required } : x)))} />
                </Tooltip>
            </Box>
        ))}
    </Box>
);

/** «צ'ק-ליסט» next to «משימה»: pick a source, keep / drop items, mark required → tasks */
export const ChecklistButton: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [src, setSrc] = useState<{ checklist_id?: number; procedure_id?: string; title: string } | null>(null);
    const [items, setItems] = useState<(SvcChecklistItem & { on: boolean })[]>([]);
    if (!t.can_work || (t.checklists.length === 0 && t.procedures.length === 0)) return null;
    const pick = (s: { checklist_id?: number; procedure_id?: string; title: string }, its: SvcChecklistItem[]) => {
        setAnchor(null); setSrc(s); setItems(its.map(x => ({ ...x, on: true })));
    };
    const add = async () => {
        if (!src) return;
        try {
            onCard(await api.svcTicketChecklist(t.docno, { checklist_id: src.checklist_id, procedure_id: src.procedure_id, items: items.filter(x => x.on).map(({ text, required }) => ({ text, required })) }));
            setSrc(null);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); }
    };
    return (
        <>
            <Tooltip describeChild title="צ'ק-ליסט — בוחרים צ'ק-ליסט מההגדרות או נוהל עבודה של הלקוח, והסעיפים המסומנים נהיים משימות בקריאה"><Button size="small" onClick={e => setAnchor(e.currentTarget)} data-testid="svc-checklist">צ'ק-ליסט</Button></Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
                {t.checklists.length > 0 && <ListSubheader>צ'ק-ליסטים</ListSubheader>}
                {t.checklists.map(c => <MenuItem key={`c${c.id}`} onClick={() => pick({ checklist_id: c.id, title: c.title }, c.items)}>{c.title}</MenuItem>)}
                {t.procedures.length > 0 && <ListSubheader>נהלי עבודה של הלקוח</ListSubheader>}
                {t.procedures.map(p => (
                    <MenuItem key={`p${p.id}`} onClick={() => pick({ procedure_id: p.id, title: p.title },
                        (p.items.length ? p.items : [`לעבור על הנוהל «${p.title}»`]).map(text => ({ text, required: false })))}>{p.title}</MenuItem>
                ))}
            </Menu>
            <Dialog open={!!src} onClose={() => setSrc(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{src?.title}</DialogTitle>
                <DialogContent>
                    <Typography variant="caption" color="text.secondary">הסעיפים המסומנים יתווספו כמשימות. «חובה» — לא סוגרים את הקריאה לפני שבוצעה.</Typography>
                    <ItemsPicker items={items} onChange={setItems} />
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setSrc(null)}>ביטול</Button>
                    <Tooltip describeChild title="מוסיף את הסעיפים המסומנים כמשימות בקריאה"><span><Button variant="contained" disabled={!items.some(x => x.on)} onClick={add} data-testid="svc-checklist-add">הוספה ({items.filter(x => x.on).length})</Button></span></Tooltip>
                </DialogActions>
            </Dialog>
        </>
    );
};

/** «פעולה מוכנה…» on my ticket: the form filled from the chosen action, edited, then «ביצוע» */
export const ActionButton: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [a, setA] = useState<SvcPreparedAction | null>(null);
    const [f, setF] = useState({ reply: '', wait_reason: '', follow_up_at: '', task_title: '', task_due_at: '' });
    const [items, setItems] = useState<(SvcChecklistItem & { on: boolean })[]>([]);
    const [busy, setBusy] = useState(false);
    if (!t.mine || !t.actions.length) return null;
    const open = (x: SvcPreparedAction) => {
        setAnchor(null); setA(x);
        setF({ reply: x.reply, wait_reason: x.wait_reason || '', follow_up_at: localInput(x.follow_up_at), task_title: x.task_title, task_due_at: localInput(x.task_due_at) });
        setItems((x.checklist?.items || []).map(i => ({ ...i, on: true })));
    };
    const run = async () => {
        if (!a) return;
        setBusy(true);
        try {
            const on = items.filter(x => x.on);
            onCard(await api.svcRunAction(t.docno, {
                version: t.version, template_id: a.id, reply: f.reply || undefined,
                wait_reason: f.wait_reason || undefined, follow_up_at: f.wait_reason && f.follow_up_at ? new Date(f.follow_up_at).toISOString() : undefined,
                task_title: f.task_title || undefined, task_due_at: f.task_title && f.task_due_at ? new Date(f.task_due_at).toISOString() : undefined,
                checklist_id: a.checklist && on.length ? a.checklist.id : undefined, checklist_items: a.checklist && on.length ? on.map(({ text, required }) => ({ text, required })) : undefined,
            }));
            setA(null);
            enqueueSnackbar('בוצע', { variant: 'success' });
            window.dispatchEvent(new Event('svc-timer'));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error', autoHideDuration: 8000 }); } finally { setBusy(false); }
    };
    return (
        <>
            <Tooltip describeChild title="פעולה מוכנה… — ממלאת מראש תשובה ללקוח, המתנה, משימה או צ'ק-ליסט; הכול נערך, ושום דבר לא נשלח לפני «ביצוע»"><Button size="small" color="inherit" onClick={e => setAnchor(e.currentTarget)} data-testid="svc-action">פעולה מוכנה…</Button></Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
                {t.actions.map(x => <MenuItem key={x.id} onClick={() => open(x)}>{x.title}</MenuItem>)}
            </Menu>
            <Dialog open={!!a} onClose={() => setA(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{a?.title}</DialogTitle>
                <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }} data-testid="svc-action-form">
                    <Typography variant="caption" color="text.secondary">הכול מוכן — אפשר לשנות או למחוק כל חלק. שום דבר לא נשלח לפני «ביצוע».</Typography>
                    <TextField label="תשובה ללקוח (נשלחת ל-Priority)" multiline minRows={3} size="small" value={f.reply} onChange={e => setF({ ...f, reply: e.target.value })} />
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <TextField select size="small" label="המתנה" value={f.wait_reason} onChange={e => setF({ ...f, wait_reason: e.target.value })} sx={{ minWidth: 170 }}>
                            <MenuItem value="">בלי המתנה</MenuItem>
                            {Object.entries(t.wait_reasons).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                        </TextField>
                        {f.wait_reason && <TextField type="datetime-local" size="small" label="חוזרים לטיפול עד (לא חובה)" value={f.follow_up_at} onChange={e => setF({ ...f, follow_up_at: e.target.value })} InputLabelProps={{ shrink: true }} />}
                    </Box>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        <TextField size="small" label="משימה" value={f.task_title} onChange={e => setF({ ...f, task_title: e.target.value })} sx={{ flex: 1, minWidth: 180 }} />
                        {f.task_title && <TextField type="datetime-local" size="small" label="עד" value={f.task_due_at} onChange={e => setF({ ...f, task_due_at: e.target.value })} InputLabelProps={{ shrink: true }} />}
                    </Box>
                    {a?.checklist && <Box>
                        <Typography variant="subtitle2">צ'ק-ליסט: {a.checklist.title}</Typography>
                        <ItemsPicker items={items} onChange={setItems} />
                    </Box>}
                    {f.wait_reason && <Typography variant="caption" color="text.secondary">הקריאה תעבור ל«ממתינה» (וב-Priority — לפי ההגדרות).</Typography>}
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setA(null)}>ביטול</Button>
                    <Tooltip describeChild title="ביצוע — שולח את התשובה ל-Priority, מעביר ל«ממתינה» ומוסיף את המשימות, לפי מה שמולא בטופס"><span><Button variant="contained" disabled={busy} onClick={run} data-testid="svc-action-run">ביצוע</Button></span></Tooltip>
                </DialogActions>
            </Dialog>
        </>
    );
};
