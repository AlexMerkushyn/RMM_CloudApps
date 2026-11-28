/**
 * «נהלי החברה» in a ticket (owner 2026-11-28): the «נהלי עבודה» of the ticket's company (and its main company's — `inherited`) from
 * «תיק לקוח», one under the other — critical (red) first, then important, then the others (green). Hovering a procedure shows its text
 * in a floating window (read once through GET /companies/{the ticket's company}/work-procedures/{id} — the same right
 * «נהלי עבודה» as the tab; nothing is confirmed from here). «פתיחת נהלי החברה» opens the company's tab.
 *   - the ticket page: the link «נהלי החברה» in the header — hovering it opens the list (`ProceduresLink`);
 *   - the side panel: the tab «נהלי חברה» after «זמנים» (`ProceduresTab`).
 * The list comes with the card (`t.procedures`, empty without the right or a linked company).
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link as RouterLink, useNavigate } from 'react-router-dom';
import { Box, Button, ButtonBase, CircularProgress, Paper, Popper, Tooltip, Typography } from '@mui/material';
import { Gavel as ProcIcon, Launch as OpenIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { SvcProcedureRef, SvcTicketCard } from '../../types/serviceCalls';
import { SmartArticleRenderer } from '../SmartArticleRenderer';
import { SVC } from './svcStyle';
import { TextLink } from './SvcDocLink';

/** the same three levels and colours as «נהלי עבודה» (WorkProcedures.tsx) */
const LEVELS = [
    { key: 'critical', label: 'נהלים קריטיים', color: '#d32f2f', bg: 'rgba(211, 47, 47, 0.08)' },
    { key: 'important', label: 'נהלים חשובים', color: '#ef8f00', bg: 'rgba(239, 143, 0, 0.10)' },
    { key: 'other', label: 'נהלים נוספים', color: '#2e7d32', bg: 'rgba(46, 125, 50, 0.08)' },
] as const;
const levelOf = (p: SvcProcedureRef) => LEVELS.find(l => l.key === (p.level || 'other')) || LEVELS[2];
const sorted = (ps: SvcProcedureRef[]) => [...ps].sort((a, b) => LEVELS.indexOf(levelOf(a)) - LEVELS.indexOf(levelOf(b)));

/** the texts read on hover, per company + procedure (kept while the page is open) */
const textCache = new Map<string, string>();

/** open on hover, closed a moment after the pointer left the anchor and every floating window that belongs to it */
const useHover = (delay = 220) => {
    const [open, setOpen] = useState(false);
    const timer = useRef<number | undefined>(undefined);
    const keep = useCallback(() => { window.clearTimeout(timer.current); setOpen(true); }, []);
    const leave = useCallback(() => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setOpen(false), delay); }, [delay]);
    useEffect(() => () => window.clearTimeout(timer.current), []);
    return { open, keep, leave, close: () => { window.clearTimeout(timer.current); setOpen(false); } };
};

const ProcedureText: React.FC<{ companyId: string; p: SvcProcedureRef }> = ({ companyId, p }) => {
    const key = `${companyId}:${p.id}`;
    const [text, setText] = useState<string | null>(textCache.get(key) ?? null);
    const [err, setErr] = useState(false);
    useEffect(() => {
        if (textCache.has(key)) return undefined;
        let alive = true;
        api.wpGet(companyId, p.id).then(r => { textCache.set(key, r.content || ''); if (alive) setText(r.content || ''); })
            .catch(() => { if (alive) setErr(true); });
        return () => { alive = false; };
    }, [companyId, p.id, key]);
    const l = levelOf(p);
    return (
        <Box>
            <Typography sx={{ fontSize: 12, color: l.color, fontWeight: 600 }}>{l.label.replace('נהלים', 'נוהל').replace('קריטיים', 'קריטי').replace('חשובים', 'חשוב').replace('נוספים', 'נוסף')}{p.inherited ? ` · מהחברה הראשית «${p.inherited}»` : ''}</Typography>
            <Typography sx={{ fontSize: 15, fontWeight: 600, mb: 1 }}>{p.title}</Typography>
            {err ? <Typography variant="body2" color="error">לא ניתן לטעון את הנוהל</Typography>
                : text === null ? <Box textAlign="center" py={2}><CircularProgress size={20} /></Box>
                    : text.trim() ? <Box sx={{ fontSize: 14, '& img': { maxWidth: '100%' } }}><SmartArticleRenderer content={text} /></Box>
                        : <Typography variant="body2" color="text.secondary">אין טקסט בנוהל.</Typography>}
        </Box>
    );
};

/** the procedures one under the other by level; hovering one opens its text beside the list. `onEnter` / `onLeave` keep an outer
 *  floating list open while the pointer is in the text window. */
const ProceduresList: React.FC<{ t: SvcTicketCard; onEnter?: () => void; onLeave?: () => void; maxHeight?: number | string }> = ({ t, onEnter, onLeave, maxHeight }) => {
    const navigate = useNavigate();
    const [cur, setCur] = useState<{ p: SvcProcedureRef; el: HTMLElement } | null>(null);
    const timer = useRef<number | undefined>(undefined);
    useEffect(() => () => window.clearTimeout(timer.current), []);
    const show = (p: SvcProcedureRef, el: HTMLElement) => { window.clearTimeout(timer.current); setCur({ p, el }); onEnter?.(); };
    const hide = () => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setCur(null), 200); onLeave?.(); };
    const stay = () => { window.clearTimeout(timer.current); onEnter?.(); };
    const list = sorted(t.procedures);
    if (!t.company_id) return null;
    return (
        <Box sx={{ maxHeight, overflowY: maxHeight ? 'auto' : undefined }} data-testid="svc-procedures-list">
            {list.map((p, i) => {
                const l = levelOf(p);
                const prev = i ? levelOf(list[i - 1]).key : '';
                const head = l.key !== prev ? <Typography sx={{ fontSize: 12, fontWeight: 600, color: l.color, mt: prev ? 1.25 : 0, mb: 0.5 }}>{l.label}</Typography> : null;
                return (
                    <React.Fragment key={p.id}>
                        {head}
                        <ButtonBase onMouseEnter={e => show(p, e.currentTarget)} onMouseLeave={hide} onFocus={e => show(p, e.currentTarget)} onBlur={hide}
                            onClick={() => navigate(`/portfolio/${t.company_id}/procedures?open=${p.id}`)} data-testid="svc-procedure" data-level={l.key}
                            sx={{ display: 'flex', width: '100%', justifyContent: 'flex-start', textAlign: 'start', gap: 1, px: 1.25, py: 0.75, mb: 0.5, borderRadius: '8px',
                                bgcolor: l.bg, borderInlineStart: `4px solid ${l.color}`, '&:hover': { filter: 'brightness(0.96)' } }}>
                            <Box sx={{ minWidth: 0 }}>
                                <Typography sx={{ fontSize: 13.5, fontWeight: 600, color: 'text.primary' }}>{p.title}</Typography>
                                {p.inherited && <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>מהחברה הראשית «{p.inherited}»</Typography>}
                            </Box>
                        </ButtonBase>
                    </React.Fragment>
                );
            })}
            <Popper open={!!cur} anchorEl={cur?.el} placement="left-start" sx={{ zIndex: 1600 }}
                modifiers={[{ name: 'offset', options: { offset: [0, 8] } }, { name: 'flip', options: { fallbackPlacements: ['right-start', 'bottom'] } }, { name: 'preventOverflow', options: { padding: 8 } }]}>
                <Paper elevation={8} onMouseEnter={stay} onMouseLeave={hide} data-testid="svc-procedure-text"
                    sx={{ p: 2, width: { xs: 300, sm: 420 }, maxHeight: '70vh', overflowY: 'auto', borderRadius: '12px', borderTop: cur ? `4px solid ${levelOf(cur.p).color}` : undefined }}>
                    {cur && <ProcedureText companyId={t.company_id} p={cur.p} />}
                </Paper>
            </Popper>
        </Box>
    );
};

const OpenPage: React.FC<{ t: SvcTicketCard; onClick?: () => void }> = ({ t, onClick }) => (
    <Button size="small" variant="outlined" startIcon={<OpenIcon />} component={RouterLink} to={`/portfolio/${t.company_id}/procedures`} onClick={onClick}
        data-testid="svc-procedures-open">פתיחת נהלי החברה</Button>
);

/** the ticket page: «נהלי החברה (n)» — hovering opens the list (a click opens it too, for touch screens) */
export const ProceduresLink: React.FC<{ t: SvcTicketCard }> = ({ t }) => {
    const h = useHover();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    if (!t.company_id) return (
        <Tooltip describeChild title="הקריאה לא מקושרת לחברה בפורטל — אין נהלים להציג">
            <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, color: SVC.hint }} data-testid="svc-procedures-link-off">
                <ProcIcon sx={{ fontSize: 16 }} />נהלי החברה
            </Box>
        </Tooltip>
    );
    const list = t.procedures || [];
    const top = list.length ? levelOf(sorted(list)[0]) : null;
    const color = top ? top.color : SVC.hint;
    return (
        <>
            <Box component="span" ref={setAnchor} onMouseEnter={h.keep} onMouseLeave={h.leave} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
                <ProcIcon sx={{ fontSize: 16, color }} />
                <TextLink onClick={() => (h.open ? h.close() : h.keep())} testid="svc-procedures-link" sx={{ fontSize: 13.5, fontWeight: 600, color }}>
                    נהלי החברה ({list.length})
                </TextLink>
            </Box>
            <Popper open={h.open && !!anchor} anchorEl={anchor} placement="bottom-start" sx={{ zIndex: 1500 }} modifiers={[{ name: 'offset', options: { offset: [0, 6] } }]}>
                <Paper elevation={8} onMouseEnter={h.keep} onMouseLeave={h.leave} data-testid="svc-procedures-pop" sx={{ p: 1.5, width: 340, borderRadius: '12px' }}>
                    <Typography sx={{ fontSize: 15, fontWeight: 600, mb: 1 }}>נהלי החברה</Typography>
                    {list.length ? <ProceduresList t={t} onEnter={h.keep} onLeave={h.leave} maxHeight="55vh" />
                        : <Typography variant="body2" color="text.secondary" data-testid="svc-procedures-empty">ל{t.company || 'חברה'} עדיין אין נהלים ב«נהלי עבודה» של «תיק לקוח».</Typography>}
                    <Box sx={{ mt: 1.25, display: 'flex', justifyContent: 'flex-end' }}><OpenPage t={t} onClick={h.close} /></Box>
                </Paper>
            </Popper>
        </>
    );
};

/** the side panel's tab «נהלי חברה» */
export const ProceduresTab: React.FC<{ t: SvcTicketCard }> = ({ t }) => (
    <Box data-testid="svc-procedures-tab">
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.25 }}>
            <Typography sx={{ fontSize: 15, fontWeight: 600, flex: 1 }}>נהלי החברה</Typography>
            {t.company_id && <OpenPage t={t} />}
        </Box>
        {!t.company_id ? <Typography variant="body2" color="text.secondary">הלקוח ב-Priority לא מקושר לחברה בפורטל — אין נהלים להציג.</Typography>
            : t.procedures_access === 'no_right' ? <Typography variant="body2" color="text.secondary">אין לך הרשאה «נהלי עבודה» — הנהלים לא מוצגים.</Typography>
            : !t.procedures.length ? <Typography variant="body2" color="text.secondary" data-testid="svc-procedures-empty">ל{t.company || 'חברה'} עדיין אין נהלים ב«נהלי עבודה» של «תיק לקוח».</Typography>
                : <>
                    <Typography sx={{ fontSize: 12.5, color: SVC.hint, mb: 1 }}>מצביעים על נוהל כדי לקרוא אותו; לחיצה פותחת אותו בדף «נהלי עבודה».</Typography>
                    <ProceduresList t={t} />
                </>}
    </Box>
);
