/**
 * The bell next to the profile (owner 2026-10-17; it replaced the number on «ניהול»): what needs a look, for this user
 * (backend services/notifications.py — only what the user may open). The number counts the items not seen yet in this
 * browser; opening the list marks them seen. A click on an item opens its page.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Badge, Box, IconButton, List, ListItemButton, ListItemIcon, ListItemText, Popover, Tooltip, Typography } from '@mui/material';
import { ErrorOutline as ErrorIcon, Notifications as BellIcon, NotificationsNone as BellEmptyIcon, WarningAmber as WarnIcon } from '@mui/icons-material';
import { useLocation, useNavigate } from 'react-router-dom';
import { api, type AppNotification } from '../api/client';

const EVERY = 5 * 60 * 1000;
const seenKey = (uid: string | number) => `notif.seen.${uid}`;
const readSeen = (uid: string | number): string[] => { try { return JSON.parse(localStorage.getItem(seenKey(uid)) || '[]'); } catch { return []; } };

const ago = (iso: string | null) => {
    if (!iso) return '';
    const h = Math.floor((Date.now() - new Date(iso).getTime()) / 3600000);
    return h < 1 ? 'עכשיו' : h < 48 ? `לפני ${h} שעות` : `לפני ${Math.floor(h / 24)} ימים`;
};

export const NotificationsBell: React.FC<{ userId: string | number }> = ({ userId }) => {
    const navigate = useNavigate();
    const { pathname } = useLocation();
    const [items, setItems] = useState<AppNotification[]>([]);
    const [seen, setSeen] = useState<string[]>(() => readSeen(userId));
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const load = useCallback(() => api.notifications().then(r => setItems(r.items)).catch(() => undefined), []);
    useEffect(() => {
        load();
        const t = window.setInterval(load, EVERY);
        return () => window.clearInterval(t);
    }, [load, pathname]);
    const fresh = items.filter(i => !seen.includes(i.key)).length;
    const open = (el: HTMLElement) => {
        setAnchor(el);
        const keys = items.map(i => i.key);                 // only the current ones are kept (the list never grows)
        setSeen(keys);
        try { localStorage.setItem(seenKey(userId), JSON.stringify(keys)); } catch { /* private mode */ }
    };
    return (
        <>
            <Tooltip title={items.length ? `${items.length} התראות` : 'אין התראות'}>
                <IconButton onClick={e => open(e.currentTarget)} sx={{ color: '#FFFFFF' }} aria-label="התראות" data-testid="bell">
                    <Badge badgeContent={fresh} color="warning" data-testid="bell-count">
                        {items.length ? <BellIcon /> : <BellEmptyIcon />}
                    </Badge>
                </IconButton>
            </Tooltip>
            <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
                transformOrigin={{ vertical: 'top', horizontal: 'left' }} slotProps={{ paper: { sx: { width: 380, maxWidth: 'calc(100vw - 32px)', maxHeight: 460 } } }}>
                <Box sx={{ px: 2, py: 1.25, borderBottom: 1, borderColor: 'divider' }}>
                    <Typography fontWeight={700}>התראות</Typography>
                </Box>
                {!items.length ? <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>אין כרגע התראות — הכול תקין.</Typography> : (
                    <List dense disablePadding data-testid="bell-list">
                        {items.map(i => (
                            <ListItemButton key={i.key} onClick={() => { setAnchor(null); navigate(i.link); }} sx={{ alignItems: 'flex-start', borderBottom: 1, borderColor: 'divider' }}>
                                <ListItemIcon sx={{ minWidth: 34, mt: 0.5 }}>
                                    {i.severity === 'error' ? <ErrorIcon color="error" fontSize="small" /> : <WarnIcon color="warning" fontSize="small" />}
                                </ListItemIcon>
                                <ListItemText primary={i.title} primaryTypographyProps={{ fontWeight: 600, variant: 'body2' }}
                                    secondary={<>{i.text}{i.at ? <Typography component="span" variant="caption" color="text.disabled" sx={{ display: 'block' }}>{ago(i.at)}</Typography> : null}</>} />
                            </ListItemButton>
                        ))}
                    </List>
                )}
            </Popover>
        </>
    );
};
