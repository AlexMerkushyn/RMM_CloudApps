/**
 * «טכנאים נוספים» of a ticket (owner 2026-11-29: «возможность присвоения тикета к нескольким техникам»; backend actions.set_helpers,
 * POST /service-calls/tickets/{docno}/helpers). Besides the owner (who is responsible and moves the ticket) up to two more technicians —
 * Priority's TECHNICIANLOGIN2 / 3. They see the ticket in «הקריאות שלי» / «היום שלי» and get the «שובצת לקריאה» pop-up. The owner or a
 * manager changes them: the avatars, a click opens the people with checkboxes (the owner is not offered).
 */
import React, { useState } from 'react';
import { Box, ButtonBase, Checkbox, CircularProgress, ListItemButton, Popover, Tooltip, Typography } from '@mui/material';
import { GroupAdd as AddIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { apiErrorText } from '../../utils/passwords';
import { Avatar } from './SvcBoardUi';
import { BOARD } from './svcBoards';
import { SVC } from './svcStyle';

type Person = { id: string; name: string; username: string };

export const HelpersButton: React.FC<{ t: SvcTicketCard; onCard: (c: SvcTicketCard) => void }> = ({ t, onCard }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [people, setPeople] = useState<Person[] | null>(null);
    const [busy, setBusy] = useState(false);
    const helpers = t.helpers || [];
    const max = t.helpers_max || 2;
    const can = !!t.can_helpers;
    if (!helpers.length && !can) return null;
    const open = (el: HTMLElement) => {
        setAnchor(el);
        if (!people) api.svcPeople().then(setPeople).catch(() => setPeople([]));
    };
    const toggle = async (p: Person) => {
        const ids = helpers.map(h => h.id);
        const next = ids.includes(p.id) ? ids.filter(x => x !== p.id) : [...ids, p.id];
        if (next.length > max) { enqueueSnackbar(`אפשר עד ${max} טכנאים נוספים (כמו ב-Priority)`, { variant: 'warning' }); return; }
        setBusy(true);
        try { onCard(await api.svcHelpers(t.docno, next)); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const list = (people || []).filter(p => p.id !== t.owner_id);
    return (
        <>
            <Tooltip title={can ? 'טכנאים נוספים בקריאה — לחיצה לשינוי' : 'טכנאים נוספים בקריאה'} disableInteractive>
                <ButtonBase disabled={!can} onClick={e => open(e.currentTarget)} data-testid="svc-helpers" aria-haspopup="dialog"
                    sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, height: 30, px: 1, borderRadius: '15px', border: '1px solid',
                        borderColor: helpers.length ? SVC.border : '#CFD8DC', borderStyle: helpers.length ? 'solid' : 'dashed', bgcolor: '#fff', fontSize: 12.5, color: BOARD.sub,
                        '&:hover': can ? { borderColor: '#4FC3F7', bgcolor: SVC.sky } : undefined }}>
                    {helpers.length ? <>
                        <Box sx={{ display: 'flex' }}>{helpers.map((h, i) => <Box key={h.id} sx={{ marginInlineStart: i ? '-6px' : 0, border: '2px solid #fff', borderRadius: '50%', display: 'flex' }}>
                            <Avatar name={h.name} size={20} /></Box>)}</Box>
                        <Typography component="span" noWrap sx={{ fontSize: 12.5, color: BOARD.ink, maxWidth: 200 }} data-testid="svc-helpers-names">+ {helpers.map(h => h.name).join(', ')}</Typography>
                    </> : <><AddIcon sx={{ fontSize: 17 }} />טכנאי נוסף</>}
                </ButtonBase>
            </Tooltip>
            <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }} transformOrigin={{ vertical: 'top', horizontal: 'left' }}
                slotProps={{ paper: { sx: { width: 270, borderRadius: '10px', boxShadow: '0 8px 24px rgba(0,168,232,.16)', mt: 0.5 } } }}>
                <Box sx={{ px: 1.5, pt: 1.25, pb: 0.75 }} data-testid="svc-helpers-pop">
                    <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>טכנאים נוספים</Typography>
                    <Typography sx={{ fontSize: 12, color: SVC.hint }}>עד {max}, מלבד המטפל{t.owner ? ` (${t.owner})` : ''}. ב-Priority — «טכנאי 2» ו«טכנאי 3».</Typography>
                </Box>
                <Box sx={{ maxHeight: 300, overflowY: 'auto', pb: 0.5 }}>
                    {!people && <Box sx={{ textAlign: 'center', py: 2 }}><CircularProgress size={20} /></Box>}
                    {list.map(p => {
                        const on = helpers.some(h => h.id === p.id);
                        return (
                            <ListItemButton key={p.id} dense disabled={busy || (!on && helpers.length >= max)} onClick={() => toggle(p)} data-testid="svc-helpers-person" data-id={p.id}
                                sx={{ gap: 1, py: 0.25, mx: 0.5, borderRadius: '8px' }}>
                                <Checkbox size="small" checked={on} tabIndex={-1} sx={{ p: 0.5 }} />
                                <Avatar name={p.name} size={22} />
                                <Typography noWrap sx={{ fontSize: 13.5 }}>{p.name}</Typography>
                            </ListItemButton>
                        );
                    })}
                </Box>
            </Popover>
        </>
    );
};

/** «טכנאים נוספים (לא חובה)» in «שיבוץ ל…» — up to `max` people besides the one chosen (`exclude`) */
export const HelpersPick: React.FC<{ value: string[]; onChange: (ids: string[]) => void; exclude?: string; max?: number }> = ({ value, onChange, exclude, max = 2 }) => {
    const [people, setPeople] = useState<Person[] | null>(null);
    const [openList, setOpenList] = useState(false);
    const load = () => { if (!people) api.svcPeople().then(setPeople).catch(() => setPeople([])); };
    const chosen = value.filter(id => id !== exclude);
    const names = (people || []).filter(p => chosen.includes(p.id));
    return (
        <Box data-testid="svc-assign-helpers">
            <ButtonBase onClick={() => { load(); setOpenList(!openList); }} sx={{ fontSize: 13, color: 'primary.main', gap: 0.5, borderRadius: '8px', px: 0.5 }} data-testid="svc-assign-helpers-toggle">
                <AddIcon sx={{ fontSize: 17 }} />טכנאים נוספים (לא חובה){chosen.length ? `: ${names.map(p => p.name).join(', ') || chosen.length}` : ''}
            </ButtonBase>
            {openList && <Box sx={{ border: 1, borderColor: SVC.border, borderRadius: '10px', maxHeight: 180, overflowY: 'auto', mt: 0.5 }}>
                {!people && <Box sx={{ textAlign: 'center', py: 1.5 }}><CircularProgress size={18} /></Box>}
                {(people || []).filter(p => p.id !== exclude).map(p => {
                    const on = chosen.includes(p.id);
                    return (
                        <ListItemButton key={p.id} dense disabled={!on && chosen.length >= max} onClick={() => onChange(on ? chosen.filter(x => x !== p.id) : [...chosen, p.id])}
                            data-testid="svc-assign-helper" sx={{ gap: 1, py: 0.25 }}>
                            <Checkbox size="small" checked={on} tabIndex={-1} sx={{ p: 0.5 }} />
                            <Typography sx={{ fontSize: 13.5 }}>{p.name}</Typography>
                        </ListItemButton>
                    );
                })}
            </Box>}
        </Box>
    );
};
