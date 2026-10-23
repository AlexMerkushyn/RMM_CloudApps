/**
 * The search box of «מרכז הידע»: results while typing (the best 8 sections), arrows + Enter, Enter on nothing → the
 * results page; Ctrl+K or «/» anywhere focuses it (the big one on the home page when it is there).
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Box, Chip, ClickAwayListener, InputAdornment, Paper, Popper, TextField, Typography } from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { categoryOf } from './categories';
import { helpHref, useHelp } from './ctx';
import { type HelpHit, highlighter, search } from './search';

export const Highlight: React.FC<{ text: string; terms: string[] }> = ({ text, terms }) => {
    const rx = useMemo(() => highlighter(terms), [terms]);
    if (!rx || !text) return <>{text}</>;
    return <>{text.split(rx).map((p, i) => (i % 2 ? <mark key={i} className="help-mark">{p}</mark> : <React.Fragment key={i}>{p}</React.Fragment>))}</>;
};

export const HitLine: React.FC<{ h: HelpHit; compact?: boolean }> = ({ h, compact }) => (
    <Box sx={{ minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
            <Typography variant="body2" fontWeight={700} dir="auto"><Highlight text={h.article.title} terms={h.terms} /></Typography>
            {h.heading && <Typography variant="body2" color="primary.main" dir="auto">› <Highlight text={h.heading} terms={h.terms} /></Typography>}
            <Chip size="small" variant="outlined" label={categoryOf(h.article.category)?.title || h.article.category} sx={{ height: 20, fontSize: 11 }} />
        </Box>
        {h.snippet && <Typography variant="caption" color="text.secondary" display="block" dir="auto" sx={compact ? { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } : undefined}>
            <Highlight text={h.snippet} terms={h.terms} /></Typography>}
    </Box>
);

export const HelpSearchBox: React.FC<{ big?: boolean; autoFocus?: boolean; initial?: string }> = ({ big, autoFocus, initial = '' }) => {
    const navigate = useNavigate();
    const { visible } = useHelp();
    const [q, setQ] = useState(initial);
    const [open, setOpen] = useState(false);
    const [sel, setSel] = useState(-1);
    const [box, setBox] = useState<HTMLDivElement | null>(null);       // the Popper's anchor (state: read during render)
    const input = useRef<HTMLInputElement | null>(null);
    const res = useMemo(() => (q.trim() ? search(q) : { hits: [], suggestion: null }), [q]);
    const hits = res.hits.filter(h => visible(h.article)).slice(0, 8);

    useEffect(() => {
        // Ctrl+K / «/» focus the search (the big box of the home page wins over the one in the top bar)
        const onKey = (e: KeyboardEvent) => {
            const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement)?.tagName || '') || (e.target as HTMLElement)?.isContentEditable;
            if (((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') || (!typing && e.key === '/')) {
                const bigBox = document.querySelector<HTMLInputElement>('[data-help-search="big"] input');
                if (big || !bigBox) { e.preventDefault(); input.current?.focus(); input.current?.select(); }
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [big]);

    const go = (h?: HelpHit) => {
        setOpen(false);
        if (h) navigate(helpHref(h.article, h.anchor), { state: { terms: h.terms } });
        else if (q.trim()) navigate(`/help/search?q=${encodeURIComponent(q.trim())}`);
        input.current?.blur();
    };
    const onKeyDown = (e: React.KeyboardEvent) => {
        if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setSel(s => Math.min(s + 1, hits.length - 1)); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); setSel(s => Math.max(s - 1, -1)); }
        else if (e.key === 'Enter') { e.preventDefault(); go(sel >= 0 ? hits[sel] : undefined); }
        else if (e.key === 'Escape') setOpen(false);
    };

    return <ClickAwayListener onClickAway={() => setOpen(false)}>
        <Box ref={setBox} sx={{ width: '100%' }} data-help-search={big ? 'big' : 'bar'}>
            <TextField fullWidth size={big ? 'medium' : 'small'} value={q} autoFocus={autoFocus} inputRef={input}
                placeholder={big ? 'מה מחפשים? למשל: הוספת משתמש, סיסמה, גיבוי, רישיונות…' : 'חיפוש במרכז הידע (Ctrl+K)'}
                onChange={e => { setQ(e.target.value); setOpen(true); setSel(-1); }} onFocus={() => setOpen(true)} onKeyDown={onKeyDown}
                inputProps={{ 'data-testid': big ? 'help-search-big' : 'help-search', 'aria-label': 'חיפוש במרכז הידע' }}
                sx={big ? { '& .MuiOutlinedInput-root': { bgcolor: '#fff', borderRadius: 3, fontSize: '1.1rem', boxShadow: '0 6px 24px rgba(30,58,95,.12)' } }
                    : { '& .MuiOutlinedInput-root': { bgcolor: 'rgba(255,255,255,.95)', borderRadius: 2 } }}
                InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon /></InputAdornment> }} />
            <Popper open={open && !!q.trim()} anchorEl={box} placement="bottom-start" style={{ zIndex: 1400, width: box?.offsetWidth }}>
                <Paper elevation={8} sx={{ mt: 0.5, borderRadius: 2, overflow: 'hidden', maxHeight: '70vh', overflowY: 'auto' }} data-testid="help-search-popup">
                    {!hits.length && <Box sx={{ p: 1.5 }}>
                        <Typography variant="body2">לא נמצא דבר עבור «{q}».</Typography>
                        {res.suggestion && <Typography variant="body2" sx={{ mt: 0.5 }}>אולי התכוונתם ל<Box component="span" sx={{ color: 'primary.main', cursor: 'pointer', fontWeight: 700 }}
                            onClick={() => setQ(res.suggestion || '')}>«{res.suggestion}»</Box>?</Typography>}
                    </Box>}
                    {hits.map((h, i) => <Box key={`${h.article.key}#${h.anchor}`} onMouseDown={e => e.preventDefault()} onClick={() => go(h)} onMouseEnter={() => setSel(i)}
                        sx={{ px: 1.5, py: 1, cursor: 'pointer', bgcolor: sel === i ? 'action.selected' : undefined, borderBottom: 1, borderColor: 'divider' }} data-testid="help-hit">
                        <HitLine h={h} compact />
                    </Box>)}
                    {hits.length > 0 && <Box sx={{ px: 1.5, py: 0.75, bgcolor: 'grey.50' }} onMouseDown={e => e.preventDefault()}>
                        <Typography variant="caption" sx={{ cursor: 'pointer', color: 'primary.main' }} onClick={() => go()}>כל התוצאות ל«{q.trim()}» (Enter) ←</Typography>
                    </Box>}
                </Paper>
            </Popper>
        </Box>
    </ClickAwayListener>;
};
