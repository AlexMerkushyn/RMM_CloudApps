/**
 * «מרכז הידע»: the home page (a big search, «מתחילים כאן», a card per section) and a section's page (its articles).
 * /help?from=<portal address> — opened by the «?» button of the portal — goes straight to that screen's article.
 */
import React from 'react';
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom';
import { Box, Breadcrumbs, Card, CardActionArea, CardContent, Chip, Link as MuiLink, Paper, Typography } from '@mui/material';
import { CATEGORIES, categoryOf } from './categories';
import { ARTICLES, articleBy, articlesOf, contextArticle } from './content';
import { helpHref, readingMinutes, useHelp } from './ctx';
import { HelpIcon } from './HelpIcons';
import { HelpSearchBox } from './HelpSearchBox';

const START = ['start/welcome', 'start/login', 'start/interface', 'start/help-center'];

export const HelpHome: React.FC = () => {
    const [params] = useSearchParams();
    const { visible } = useHelp();
    const from = params.get('from');
    const ctx = from ? contextArticle(from) : null;
    if (ctx) return <Navigate to={helpHref(ctx)} replace state={{ fromScreen: from }} />;
    const shown = ARTICLES.filter(visible);
    const start = START.map(k => ARTICLES.find(a => a.key === k)).filter((a): a is NonNullable<typeof a> => !!a && visible(a));
    return <Box data-testid="help-home">
        <Box sx={{ textAlign: 'center', py: { xs: 3, md: 5 }, px: 2, mb: 3, borderRadius: 4,
            background: 'linear-gradient(135deg, rgba(30,58,95,.06) 0%, rgba(0,168,232,.10) 100%)' }}>
            <Typography variant="h3" fontWeight={800} sx={{ fontSize: { xs: 28, md: 40 }, color: '#1e3a5f' }}>מרכז הידע של הפורטל</Typography>
            <Typography color="text.secondary" sx={{ mt: 1, mb: 3 }}>
                כל המסכים, הפעולות, ההגדרות והדקויות של הפורטל — מוסבר צעד אחר צעד. מחפשים או בוחרים נושא.
            </Typography>
            <Box sx={{ maxWidth: 720, mx: 'auto' }}><HelpSearchBox big autoFocus /></Box>
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1.5 }}>
                {shown.length} מאמרים · {shown.reduce((n, a) => n + a.sections.length, 0)} סעיפים · <kbd>Ctrl</kbd>+<kbd>K</kbd> לחיפוש מכל מקום
            </Typography>
        </Box>
        {start.length > 0 && <Box sx={{ mb: 3 }}>
            <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>מתחילים כאן</Typography>
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(4, 1fr)' } }}>
                {start.map(a => <Card key={a.key} variant="outlined" sx={{ borderRadius: 3 }}><CardActionArea component={Link} to={helpHref(a)} sx={{ height: '100%' }}>
                    <CardContent><Typography fontWeight={700}>{a.title}</Typography>
                        <Typography variant="body2" color="text.secondary">{a.summary}</Typography></CardContent>
                </CardActionArea></Card>)}
            </Box>
        </Box>}
        <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>כל הנושאים</Typography>
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr', xl: 'repeat(3, 1fr)' } }}>
            {CATEGORIES.map(c => {
                const items = articlesOf(c.id).filter(visible);
                const all = articlesOf(c.id).length;
                return <Paper key={c.id} variant="outlined" sx={{ borderRadius: 3, p: 2, display: 'flex', flexDirection: 'column' }} data-testid="help-category-card">
                    <Box component={Link} to={`/help/${c.id}`} sx={{ display: 'flex', alignItems: 'center', gap: 1.25, textDecoration: 'none', color: 'inherit', mb: 1 }}>
                        <Box sx={{ width: 42, height: 42, borderRadius: 2, display: 'grid', placeItems: 'center', bgcolor: 'rgba(0,168,232,.1)', color: 'primary.main' }}>
                            <HelpIcon name={c.icon} /></Box>
                        <Box sx={{ minWidth: 0 }}>
                            <Typography fontWeight={700}>{c.title}</Typography>
                            <Typography variant="caption" color="text.secondary">{all ? `${items.length} מאמרים` : 'בהכנה'}</Typography>
                        </Box>
                    </Box>
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{c.description}</Typography>
                    <Box sx={{ mt: 'auto' }}>
                        {items.slice(0, 5).map(a => <MuiLink key={a.key} component={Link} to={helpHref(a)} display="block" underline="hover" sx={{ py: 0.25, fontSize: 14 }}>{a.title}</MuiLink>)}
                        {items.length > 5 && <MuiLink component={Link} to={`/help/${c.id}`} underline="hover" sx={{ fontSize: 13, fontWeight: 600 }}>כל {items.length} המאמרים ←</MuiLink>}
                    </Box>
                </Paper>;
            })}
        </Box>
    </Box>;
};

export const HelpCategoryPage: React.FC = () => {
    const { cat = '' } = useParams();
    const { visible } = useHelp();
    const c = categoryOf(cat);
    if (!c) return <HelpNotFound />;
    const items = articlesOf(c.id);
    const shown = items.filter(visible);
    return <Box data-testid="help-category">
        <Breadcrumbs sx={{ mb: 1.5 }}><MuiLink component={Link} to="/help" underline="hover">מרכז הידע</MuiLink><Typography color="text.primary">{c.title}</Typography></Breadcrumbs>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1 }}>
            <Box sx={{ width: 52, height: 52, borderRadius: 2.5, display: 'grid', placeItems: 'center', bgcolor: 'rgba(0,168,232,.1)', color: 'primary.main' }}>
                <HelpIcon name={c.icon} fontSize="large" /></Box>
            <Box><Typography variant="h4" fontWeight={800}>{c.title}</Typography><Typography color="text.secondary">{c.description}</Typography></Box>
        </Box>
        {!items.length && <Paper variant="outlined" sx={{ p: 3, borderRadius: 3, mt: 2 }}><Typography>המאמרים של הנושא הזה בהכנה.</Typography></Paper>}
        {items.length > 0 && shown.length < items.length && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            {items.length - shown.length} מאמרים מוסתרים — הסינון «רק מה שזמין לי» פעיל.</Typography>}
        <Box sx={{ display: 'grid', gap: 1.5, mt: 2 }}>
            {shown.map((a, i) => <Card key={a.key} variant="outlined" sx={{ borderRadius: 3 }}>
                <CardActionArea component={Link} to={helpHref(a)} data-testid="help-category-item">
                    <CardContent sx={{ display: 'flex', gap: 2, alignItems: 'flex-start' }}>
                        <Typography color="primary.main" fontWeight={800} sx={{ minWidth: 26 }}>{i + 1}</Typography>
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography fontWeight={700} variant="h6" sx={{ fontSize: 18 }}>{a.title}</Typography>
                            <Typography variant="body2" color="text.secondary">{a.summary}</Typography>
                            <Box sx={{ display: 'flex', gap: 0.75, mt: 1, flexWrap: 'wrap' }}>
                                <Chip size="small" variant="outlined" label={`${readingMinutes(a.words)} דק׳ קריאה`} />
                                <Chip size="small" variant="outlined" label={`${a.sections.filter(s => s.depth === 2).length} נושאים`} />
                            </Box>
                        </Box>
                    </CardContent>
                </CardActionArea>
            </Card>)}
        </Box>
    </Box>;
};

export const HelpNotFound: React.FC = () => {
    const { cat = '', slug = '' } = useParams();
    const a = articleBy(cat, slug);
    return <Paper variant="outlined" sx={{ p: 3, borderRadius: 3 }} data-testid="help-not-found">
        <Typography variant="h6" fontWeight={700}>{a ? '' : 'המאמר לא נמצא'}</Typography>
        <Typography color="text.secondary" sx={{ mb: 2 }}>ייתכן שהכתובת השתנתה. אפשר לחפש:</Typography>
        <Box sx={{ maxWidth: 560 }}><HelpSearchBox initial={slug.replace(/-/g, ' ')} /></Box>
        <MuiLink component={Link} to="/help" sx={{ display: 'inline-block', mt: 2 }}>לדף הבית של מרכז הידע</MuiLink>
    </Paper>;
};
