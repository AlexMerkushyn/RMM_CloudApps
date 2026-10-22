/**
 * Profile pictures (owner 2026-10-22): a photo (users.photo — a small JPEG data URI) or one of AVATARS — funny, serious and
 * business ones — stored as `icon:<key>` (the backend accepts any `icon:[a-z0-9_]`; the list lives only here). Without
 * either: the initials on a colour of the name.
 */
import React, { useRef, useState } from 'react';
import { Avatar, Box, Button, CircularProgress, Tooltip, Typography, type SxProps, type Theme } from '@mui/material';
import { PhotoCamera as CameraIcon, DeleteOutline as DeleteIcon } from '@mui/icons-material';
import { AVATARS } from './avatarList';

const BY_KEY = Object.fromEntries(AVATARS.map(a => [a.key, a]));
const PALETTE = ['#1976d2', '#388e3c', '#f57c00', '#7b1fa2', '#c2185b', '#0097a7', '#5d4037', '#455a64'];

export interface AvatarUser { username?: string; full_name?: string | null; avatar?: string | null; photo?: string | null }

const initials = (u: AvatarUser) => {
    const words = (u.full_name || u.username || '?').trim().split(/\s+/);
    return (words.length > 1 ? words[0][0] + words[1][0] : words[0].slice(0, 2)).toUpperCase();
};
const colourOf = (s: string) => PALETTE[[...s].reduce((n, c) => n + c.charCodeAt(0), 0) % PALETTE.length];

export const UserAvatar: React.FC<{ user: AvatarUser | null | undefined; size?: number; sx?: SxProps<Theme> }> = ({ user, size = 32, sx }) => {
    if (!user) return <Avatar sx={{ width: size, height: size, ...sx as object }} />;
    if (user.avatar === 'photo' && user.photo) return <Avatar src={user.photo} alt={user.full_name || user.username} sx={{ width: size, height: size, ...sx as object }} />;
    const icon = user.avatar?.startsWith('icon:') ? BY_KEY[user.avatar.slice(5)] : undefined;
    if (icon) return <Avatar sx={{ width: size, height: size, bgcolor: icon.bg, fontSize: size * 0.58, ...sx as object }}>{icon.emoji}</Avatar>;
    return <Avatar sx={{ width: size, height: size, bgcolor: colourOf(user.username || user.full_name || ''), fontSize: size * 0.4, fontWeight: 700, ...sx as object }}>
        {initials(user)}</Avatar>;
};

/** The chooser: the current picture, «העלאת תמונה» / «הסרת התמונה», and the 30 icons. */
export const AvatarPicker: React.FC<{
    user: AvatarUser; value: string; onChange: (avatar: string) => void;
    onUpload?: (file: File) => Promise<void>; onRemovePhoto?: () => Promise<void>; disabled?: boolean;
}> = ({ user, value, onChange, onUpload, onRemovePhoto, disabled }) => {
    const fileRef = useRef<HTMLInputElement>(null);
    const [busy, setBusy] = useState(false);
    const run = async (fn: () => Promise<void>) => { setBusy(true); try { await fn(); } finally { setBusy(false); } };
    return (
        <Box data-testid="avatar-picker">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 1.5, flexWrap: 'wrap' }}>
                <UserAvatar user={{ ...user, avatar: value }} size={64} />
                {onUpload && <>
                    <input ref={fileRef} type="file" accept="image/*" hidden onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) run(() => onUpload(f)); }} />
                    <Button size="small" variant="outlined" startIcon={busy ? <CircularProgress size={14} /> : <CameraIcon />} disabled={disabled || busy}
                        onClick={() => fileRef.current?.click()} data-testid="avatar-upload">העלאת תמונה</Button>
                </>}
                {user.photo && value !== 'photo' && <Button size="small" onClick={() => onChange('photo')} disabled={disabled}>להשתמש בתמונה שלי</Button>}
                {user.photo && onRemovePhoto && <Button size="small" color="error" startIcon={<DeleteIcon />} disabled={disabled || busy}
                    onClick={() => run(onRemovePhoto)}>הסרת התמונה</Button>}
                {value && <Button size="small" color="inherit" onClick={() => onChange('')} disabled={disabled}>ללא (ראשי תיבות)</Button>}
            </Box>
            <Typography variant="caption" color="text.secondary">או אחד מהסמלים:</Typography>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, 40px)', gap: 0.75, mt: 0.5 }}>
                {AVATARS.map(a => (
                    <Tooltip key={a.key} title={a.label}>
                        <Box component="span" role="button" tabIndex={0} aria-label={a.label} data-testid={`avatar-${a.key}`}
                            onClick={() => !disabled && onChange(`icon:${a.key}`)}
                            onKeyDown={e => { if (!disabled && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onChange(`icon:${a.key}`); } }}
                            sx={{ width: 40, height: 40, borderRadius: '50%', bgcolor: a.bg, display: 'flex', alignItems: 'center', justifyContent: 'center',
                                fontSize: 22, cursor: disabled ? 'default' : 'pointer', userSelect: 'none',
                                outline: value === `icon:${a.key}` ? '3px solid' : 'none', outlineColor: 'primary.main', outlineOffset: 1,
                                '&:hover': { transform: disabled ? 'none' : 'scale(1.1)' }, transition: 'transform .1s' }}>{a.emoji}</Box>
                    </Tooltip>
                ))}
            </Box>
        </Box>
    );
};
