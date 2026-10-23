/**
 * «מרכז הידע»: one article — the path, the title, «מי יכול להשתמש», «פתיחה בפורטל» / print / copy link, the body
 * (links to other articles stay here, to portal screens open a new tab), the table of contents that follows the reading,
 * the words searched highlighted, previous / next and related articles.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { Alert, Box, Breadcrumbs, Button, Chip, Link as MuiLink, Paper, Tooltip, Typography } from '@mui/material';
import { ChevronLeft, ChevronRight, ContentCopy, Launch, Print } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import '../styles/article.css';
import './help.css';
import { categoryOf } from './categories';
import { ARTICLES, articleBy, neighbours, renderArticle, type HelpArticle } from './content';
import { helpHref, readingMinutes, useHelp } from './ctx';
import { HelpNotFound } from './HelpHome';
import { highlighter } from './search';

const MODULE_NAMES: Record<string, string> = {
    open_ticket: 'פתיחת קריאה', employees: 'עובדים', kb: 'מאגר מידע', internal_kms: 'מאגר מידע פנימי', network_map: 'מפת רשת', diagram: 'דיאגרמת תשתית',
    domain_tracking: 'מעקב דומיינים', mail2priority: 'Mail2Priority', whatsapp: 'WhatsApp', wa_relay: 'בוט טכנאים', firewall: 'פיירוולים', acronis: 'Acronis',
    m365: 'Microsoft 365', priority_sync: 'סנכרון עובדים ↔ Priority', ad: 'Active Directory', screenconnect: 'ScreenConnect', cdata: 'C-Data', portfolio: 'תיק לקוח',
};

/** wraps the searched words in <mark> inside the article (text nodes only) */
function highlight(root: HTMLElement, terms: string[]): HTMLElement | null {
    const rx = highlighter(terms);
    if (!rx) return null;
    const test = new RegExp(rx.source, 'i');               // no «g»: test() of a global RegExp skips matches
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes: Text[] = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) if (test.test((n as Text).data)) nodes.push(n as Text);
    let first: HTMLElement | null = null;
    for (const t of nodes) {
        const parts = t.data.split(rx);
        const frag = document.createDocumentFragment();
        parts.forEach((p, i) => {
            if (i % 2) { const m = document.createElement('mark'); m.className = 'help-hl'; m.textContent = p; frag.appendChild(m); first = first || m; }
            else if (p) frag.appendChild(document.createTextNode(p));
        });
        t.parentNode?.replaceChild(frag, t);
    }
    return first;
}

const related = (a: HelpArticle) => {
    const tags = new Set(a.tags.map(t => t.toLowerCase()));
    return ARTICLES.filter(x => x.key !== a.key).map(x => ({ x, n: x.tags.filter(t => tags.has(t.toLowerCase())).length + (x.category === a.category ? 0.5 : 0) }))
        .filter(r => r.n >= 1.5).sort((p, q) => q.n - p.n).slice(0, 4).map(r => r.x);
};

export const HelpArticleView: React.FC = () => {
    const { cat = '', slug = '' } = useParams();
    const a = articleBy(cat, slug);
    return a ? <ArticleBody key={a.key} a={a} /> : <HelpNotFound />;
};

const ArticleBody: React.FC<{ a: HelpArticle }> = ({ a }) => {
    const navigate = useNavigate();
    const location = useLocation();
    const { enqueueSnackbar } = useSnackbar();
    const { can, moduleOn, labels } = useHelp();
    const ref = useRef<HTMLDivElement | null>(null);
    const [active, setActive] = useState('');
    const html = useMemo(() => renderArticle(a), [a]);
    const c = categoryOf(a.category);
    const { prev, next } = neighbours(a);
    const toc = a.sections.filter(s => s.depth <= 3);
    const state = (location.state || {}) as { terms?: string[]; fromScreen?: string };

    useEffect(() => { document.title = `${a.title} · מרכז הידע`; }, [a]);
    // the searched words are highlighted once per article (the component is keyed by the article)
    const firstMark = useRef<HTMLElement | null>(null);
    useEffect(() => {
        if (ref.current && state.terms?.length) firstMark.current = highlight(ref.current, state.terms);
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [a.key]);
    // the section of the address (#…), else the first highlighted word, else the top
    useEffect(() => {
        const id = decodeURIComponent(location.hash.replace(/^#/, ''));
        const target = id ? document.getElementById(id) : null;
        if (target) target.scrollIntoView({ block: 'start' });
        else if (firstMark.current) firstMark.current.scrollIntoView({ block: 'center' });
        else window.scrollTo(0, 0);
    }, [a.key, location.hash]);
    // the table of contents follows the heading being read
    useEffect(() => {
        const root = ref.current;
        if (!root || !('IntersectionObserver' in window)) return;
        const hs = [...root.querySelectorAll<HTMLElement>('h2[id], h3[id]')];
        const io = new IntersectionObserver(es => {
            const vis = es.filter(e => e.isIntersecting).sort((x, y) => x.boundingClientRect.top - y.boundingClientRect.top);
            if (vis[0]) setActive(vis[0].target.id);
        }, { rootMargin: '-80px 0px -70% 0px' });
        hs.forEach(h => io.observe(h));
        return () => io.disconnect();
    }, [a.key]);

    const onClick = (e: React.MouseEvent) => {
        const link = (e.target as HTMLElement).closest('a[data-help-link]') as HTMLAnchorElement | null;
        if (!link || e.ctrlKey || e.metaKey || e.button !== 0) return;
        e.preventDefault();
        const href = link.getAttribute('href') || '';
        if (href.startsWith('#')) { navigate({ hash: href }, { replace: true }); return; }
        navigate(href);
    };
    const copy = () => {
        navigator.clipboard?.writeText(window.location.href).then(() => enqueueSnackbar('הקישור הועתק', { variant: 'success' }), () => undefined);
    };

    return <Box data-testid="help-article" sx={{ display: 'grid', gap: 3, gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 1fr) 260px' }, alignItems: 'start' }}>
        <Box sx={{ minWidth: 0, maxWidth: 980 }}>
            <Breadcrumbs sx={{ mb: 1.5 }} className="help-no-print">
                <MuiLink component={Link} to="/help" underline="hover">מרכז הידע</MuiLink>
                <MuiLink component={Link} to={`/help/${a.category}`} underline="hover">{c?.title || a.category}</MuiLink>
                <Typography color="text.primary">{a.title}</Typography>
            </Breadcrumbs>
            {state.fromScreen && <Alert severity="info" sx={{ mb: 2 }} className="help-no-print">
                זה המדריך למסך שממנו הגעתם. לכל הנושאים — <MuiLink component={Link} to="/help">דף הבית של מרכז הידע</MuiLink>.</Alert>}
            <Typography variant="h3" component="h1" fontWeight={800} sx={{ fontSize: { xs: 26, md: 34 }, color: '#1e3a5f' }} data-testid="help-article-title">{a.title}</Typography>
            <Typography color="text.secondary" sx={{ mt: 1, fontSize: 17 }}>{a.summary}</Typography>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mt: 1.5 }} className="help-no-print">
                <Chip size="small" variant="outlined" label={`${readingMinutes(a.words)} דק׳ קריאה`} />
                {a.link && <Button size="small" variant="contained" startIcon={<Launch />} href={a.link} target="_blank" rel="noopener" data-testid="help-open-portal">פתיחה בפורטל</Button>}
                <Tooltip title="הדפסה או שמירה כ-PDF"><Button size="small" startIcon={<Print />} onClick={() => window.print()}>הדפסה</Button></Tooltip>
                <Tooltip title="העתקת הקישור למאמר"><Button size="small" startIcon={<ContentCopy />} onClick={copy}>קישור</Button></Tooltip>
            </Box>
            {(a.permissions.length > 0 || a.modules.length > 0) && <Paper variant="outlined" sx={{ mt: 2, p: 1.5, borderRadius: 2, bgcolor: '#f8fbfd' }} data-testid="help-who">
                <Typography variant="subtitle2" fontWeight={700} sx={{ mb: 0.75 }}>מי יכול להשתמש</Typography>
                <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                    {a.modules.map(m => <Tooltip key={m} title={moduleOn(m) ? 'המודול פעיל בפורטל' : 'המודול כבוי בפורטל (ניהול ← מודולים ואינטגרציות)'}>
                        <Chip size="small" color={moduleOn(m) ? 'success' : 'default'} variant="outlined" label={`מודול: ${MODULE_NAMES[m] || m}${moduleOn(m) ? '' : ' (כבוי)'}`} /></Tooltip>)}
                    {a.permissions.map(p => <Tooltip key={p} title={can(p) ? 'יש לכם את ההרשאה הזו' : 'אין לכם את ההרשאה הזו — מבקשים ממנהל המערכת'}>
                        <Chip size="small" color={can(p) ? 'success' : 'default'} label={`${can(p) ? '✓' : '✗'} ${labels[p] || p}`} /></Tooltip>)}
                </Box>
                {a.permissions.length > 1 && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>מספיקה אחת מההרשאות; מה כל רמה מאפשרת — בגוף המאמר.</Typography>}
            </Paper>}
            <Box ref={ref} className="smart-article-renderer help-article" sx={{ mt: 3 }} onClick={onClick} dangerouslySetInnerHTML={{ __html: html }} data-testid="help-article-body" />
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, mt: 4 }} className="help-no-print">
                {prev ? <Button component={Link} to={helpHref(prev)} variant="outlined" startIcon={<ChevronRight />} sx={{ justifyContent: 'flex-start', textAlign: 'start', py: 1.25 }}>
                    <Box><Typography variant="caption" display="block" color="text.secondary">הקודם</Typography>{prev.title}</Box></Button> : <span />}
                {next && <Button component={Link} to={helpHref(next)} variant="outlined" endIcon={<ChevronLeft />} sx={{ justifyContent: 'flex-end', textAlign: 'end', py: 1.25 }}>
                    <Box><Typography variant="caption" display="block" color="text.secondary">הבא</Typography>{next.title}</Box></Button>}
            </Box>
            {related(a).length > 0 && <Box sx={{ mt: 3 }} className="help-no-print">
                <Typography variant="subtitle1" fontWeight={700}>מאמרים קשורים</Typography>
                {related(a).map(r => <MuiLink key={r.key} component={Link} to={helpHref(r)} display="block" underline="hover" sx={{ py: 0.3 }}>
                    {r.title} <Typography component="span" variant="caption" color="text.secondary">· {categoryOf(r.category)?.title}</Typography></MuiLink>)}
            </Box>}
        </Box>
        {toc.length > 1 && <Box component="nav" sx={{ position: 'sticky', top: 84, display: { xs: 'none', lg: 'block' }, maxHeight: 'calc(100vh - 100px)', overflowY: 'auto' }}
            data-testid="help-toc">
            <Typography variant="overline" color="text.secondary">בעמוד הזה</Typography>
            {toc.map(s => <MuiLink key={s.anchor} href={`#${s.anchor}`} underline="none" display="block"
                onClick={e => { e.preventDefault(); navigate({ hash: s.anchor }, { replace: true, state: location.state }); }}
                sx={{ py: 0.4, pl: s.depth === 3 ? 2 : 0, fontSize: s.depth === 3 ? 13 : 14, borderInlineStart: 2,
                    borderColor: active === s.anchor ? 'primary.main' : 'transparent', paddingInlineStart: s.depth === 3 ? 2.5 : 1.25,
                    color: active === s.anchor ? 'primary.main' : 'text.secondary', fontWeight: active === s.anchor ? 700 : 400 }}>{s.title}</MuiLink>)}
        </Box>}
    </Box>;
};
