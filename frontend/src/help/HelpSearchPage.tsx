/** «מרכז הידע»: all the results of a search (/help/search?q=…), grouped by article, filtered by section */
import React, { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Box, Chip, Link as MuiLink, Paper, Typography } from '@mui/material';
import { CATEGORIES, categoryOf } from './categories';
import { helpHref, useHelp } from './ctx';
import { Highlight, HelpSearchBox } from './HelpSearchBox';
import { type HelpHit, search } from './search';

export const HelpSearchPage: React.FC = () => {
    const [params, setParams] = useSearchParams();
    const q = params.get('q') || '';
    const { visible } = useHelp();
    const [cat, setCat] = useState('');
    const res = useMemo(() => search(q, 300), [q]);
    const hits = res.hits.filter(h => visible(h.article));
    const groups = useMemo(() => {
        const m = new Map<string, HelpHit[]>();
        for (const h of hits) if (!cat || h.article.category === cat) m.set(h.article.key, [...(m.get(h.article.key) || []), h]);
        return [...m.values()];
    }, [hits, cat]);
    const counts = useMemo(() => {
        const c: Record<string, number> = {};
        for (const k of new Set(hits.map(h => h.article.key))) { const cc = k.split('/')[0]; c[cc] = (c[cc] || 0) + 1; }
        return c;
    }, [hits]);
    return <Box data-testid="help-search-page">
        <Box sx={{ maxWidth: 720, mb: 2 }}><HelpSearchBox key={q} initial={q} big /></Box>
        <Typography variant="h5" fontWeight={700}>{q ? `תוצאות עבור «${q}»` : 'חיפוש'}</Typography>
        <Typography color="text.secondary" sx={{ mb: 1.5 }}>{new Set(hits.map(h => h.article.key)).size} מאמרים</Typography>
        {Object.keys(counts).length > 1 && <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', mb: 2 }}>
            <Chip label="הכול" color={!cat ? 'primary' : 'default'} variant={!cat ? 'filled' : 'outlined'} onClick={() => setCat('')} />
            {CATEGORIES.filter(c => counts[c.id]).map(c => <Chip key={c.id} label={`${c.title} (${counts[c.id]})`} color={cat === c.id ? 'primary' : 'default'}
                variant={cat === c.id ? 'filled' : 'outlined'} onClick={() => setCat(cat === c.id ? '' : c.id)} />)}
        </Box>}
        {q && !hits.length && <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Typography fontWeight={700}>לא נמצא דבר.</Typography>
            {res.suggestion && <Typography sx={{ mt: 1 }}>אולי התכוונתם ל<MuiLink component="button" onClick={() => setParams({ q: res.suggestion || '' })} sx={{ fontWeight: 700 }}>
                «{res.suggestion}»</MuiLink>?</Typography>}
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                טיפים: מילה אחת או שתיים מספיקות; אפשר בעברית או באנגלית (Priority, backup, SSL); אפשר את שם הכפתור כמו שהוא על המסך.
                אם הסינון «רק מה שזמין לי» פעיל — חלק מהמאמרים מוסתרים.
            </Typography>
        </Paper>}
        <Box sx={{ display: 'grid', gap: 1.5 }}>
            {groups.map(g => {
                const a = g[0].article;
                return <Paper key={a.key} variant="outlined" sx={{ p: 1.75, borderRadius: 3 }} data-testid="help-result">
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                        <MuiLink component={Link} to={helpHref(a)} state={{ terms: g[0].terms }} underline="hover" sx={{ fontWeight: 700, fontSize: 18 }}>
                            <Highlight text={a.title} terms={g[0].terms} /></MuiLink>
                        <Chip size="small" variant="outlined" label={categoryOf(a.category)?.title} />
                    </Box>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5 }}>{a.summary}</Typography>
                    {g.filter(h => h.anchor).map(h => <Box key={h.anchor} component={Link} to={helpHref(a, h.anchor)} state={{ terms: h.terms }}
                        sx={{ display: 'block', textDecoration: 'none', color: 'inherit', borderInlineStart: 3, borderColor: 'primary.light', pl: 1.25, py: 0.5, my: 0.75,
                            '&:hover': { bgcolor: 'action.hover' } }}>
                        <Typography variant="body2" fontWeight={700} color="primary.main"><Highlight text={h.heading || ''} terms={h.terms} /></Typography>
                        <Typography variant="body2" color="text.secondary"><Highlight text={h.snippet} terms={h.terms} /></Typography>
                    </Box>)}
                </Paper>;
            })}
        </Box>
    </Box>;
};
