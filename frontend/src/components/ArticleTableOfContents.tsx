import React, { useEffect, useState } from 'react';
import { Box, Typography, Link, List, ListItem } from '@mui/material';
import { containsHebrew } from '../utils/rtlDetection';

interface ToCItem {
    id: string;
    text: string;
    level: number;
}

interface ArticleTableOfContentsProps {
    contentRef: React.RefObject<HTMLDivElement>;
    onAnchorClick?: () => void;
}

export const ArticleTableOfContents: React.FC<ArticleTableOfContentsProps> = ({ contentRef, onAnchorClick }) => {
    const [items, setItems] = useState<ToCItem[]>([]);
    const [activeId, setActiveId] = useState<string>('');

    useEffect(() => {
        if (contentRef.current) {
            const headings = Array.from(contentRef.current.querySelectorAll('h1, h2, h3, h4, h5, h6'));
            const tocItems = headings.map((h, index) => {
                const id = h.id || `heading-${index}`;
                if (!h.id) h.id = id; // Ensure heading has an ID for linking
                return {
                    id,
                    text: h.textContent || '',
                    level: parseInt(h.tagName.substring(1))
                };
            });
            setItems(tocItems);

            // Intersection Observer for active heading tracking
            const observer = new IntersectionObserver(
                (entries) => {
                    const visibleEntry = entries.find((entry) => entry.isIntersecting);
                    if (visibleEntry) {
                        setActiveId(visibleEntry.target.id);
                    }
                },
                { rootMargin: '-100px 0px -40% 0px', threshold: 0.1 }
            );

            headings.forEach((h) => observer.observe(h));
            return () => observer.disconnect();
        }
    }, [contentRef.current]);

    if (items.length === 0) return null;

    return (
        <Box
            component="nav"
            aria-label="Table of contents"
            sx={{ position: 'sticky', top: 20, pl: 2, borderLeft: '1px solid', borderColor: 'divider' }}
        >
            <Typography variant="overline" color="textSecondary" sx={{ mb: 1, display: 'block' }}>
                On This Page
            </Typography>
            <List dense sx={{ p: 0 }}>
                {items.map((item) => (
                    <ListItem
                        key={item.id}
                        sx={{
                            pl: (item.level - 1) * 2,
                            py: 0.5,
                            borderRight: activeId === item.id ? '2px solid' : 'none',
                            borderColor: 'primary.main',
                            direction: containsHebrew(item.text) ? 'rtl' : 'ltr'
                        }}
                    >
                        <Link
                            href={`#${item.id}`}
                            underline="none"
                            onClick={(e) => {
                                e.preventDefault();
                                document.getElementById(item.id)?.scrollIntoView({ behavior: 'smooth' });
                                if (onAnchorClick) onAnchorClick();
                            }}
                            sx={{
                                fontSize: '0.85rem',
                                color: activeId === item.id ? 'primary.main' : 'text.secondary',
                                fontWeight: activeId === item.id ? 700 : 400,
                                '&:hover': { color: 'primary.light' }
                            }}
                        >
                            {item.text}
                        </Link>
                    </ListItem>
                ))}
            </List>
        </Box>
    );
};
