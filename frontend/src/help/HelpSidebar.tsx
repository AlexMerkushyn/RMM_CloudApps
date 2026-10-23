/** «מרכז הידע»: the tree of sections and articles (the open section follows the address), with a filter by title */
import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Box, Collapse, InputAdornment, List, ListItemButton, ListItemIcon, ListItemText, TextField, Typography } from '@mui/material';
import { ExpandLess, ExpandMore, FilterList } from '@mui/icons-material';
import { CATEGORIES } from './categories';
import { articlesOf } from './content';
import { helpHref, useHelp } from './ctx';
import { HelpIcon } from './HelpIcons';
import { normalize } from './search';

export const HelpSidebar: React.FC<{ onPick?: () => void }> = ({ onPick }) => {
    const { pathname } = useLocation();
    const { visible } = useHelp();
    const [, , cur, curSlug] = pathname.split('/');
    const [open, setOpen] = useState<Record<string, boolean>>({});
    const [f, setF] = useState('');
    const nf = normalize(f);
    return <Box sx={{ py: 1 }} data-testid="help-sidebar">
        <Box sx={{ px: 1.5, pb: 1 }}>
            <TextField size="small" fullWidth placeholder="סינון לפי כותרת" value={f} onChange={e => setF(e.target.value)}
                InputProps={{ startAdornment: <InputAdornment position="start"><FilterList fontSize="small" /></InputAdornment> }} />
        </Box>
        <List dense disablePadding>
            {CATEGORIES.map(c => {
                const items = articlesOf(c.id).filter(a => visible(a) && (!nf || normalize(a.title).includes(nf)));
                if (!items.length && (nf || !articlesOf(c.id).length)) return null;
                const isOpen = !!nf || (open[c.id] ?? c.id === cur);
                return <React.Fragment key={c.id}>
                    <ListItemButton selected={c.id === cur && !curSlug} onClick={() => setOpen({ ...open, [c.id]: !isOpen })} sx={{ py: 0.6 }}>
                        <ListItemIcon sx={{ minWidth: 34, color: 'primary.main' }}><HelpIcon name={c.icon} fontSize="small" /></ListItemIcon>
                        <ListItemText primary={c.title} primaryTypographyProps={{ fontWeight: c.id === cur ? 700 : 500, fontSize: 14 }} />
                        <Typography variant="caption" color="text.secondary" sx={{ mx: 0.5 }}>{items.length}</Typography>
                        {isOpen ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
                    </ListItemButton>
                    <Collapse in={isOpen} unmountOnExit>
                        <List dense disablePadding>
                            <ListItemButton component={Link} to={`/help/${c.id}`} onClick={onPick} sx={{ pl: 6, py: 0.3 }} selected={c.id === cur && !curSlug}>
                                <ListItemText primary="כל המאמרים בנושא" primaryTypographyProps={{ fontSize: 13, color: 'text.secondary' }} />
                            </ListItemButton>
                            {items.map(a => <ListItemButton key={a.key} component={Link} to={helpHref(a)} onClick={onPick} selected={a.category === cur && a.slug === curSlug}
                                sx={{ pl: 6, py: 0.3 }} data-testid="help-tree-item">
                                <ListItemText primary={a.title} primaryTypographyProps={{ fontSize: 13.5, fontWeight: a.category === cur && a.slug === curSlug ? 700 : 400 }} />
                            </ListItemButton>)}
                        </List>
                    </Collapse>
                </React.Fragment>;
            })}
        </List>
    </Box>;
};
