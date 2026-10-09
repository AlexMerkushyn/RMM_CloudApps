/**
 * The start of a zone of «מאגר מידע פנימי» (no article open): «לקריאה» — general articles I must confirm, my favorites,
 * a filter by kind (articles / how-tos / scripts / code) and the articles of the chosen folder as cards.
 */
import React, { useMemo, useState } from 'react';
import { Alert, Box, Button, Chip, Paper, Typography } from '@mui/material';
import { Add as AddIcon, MarkEmailUnread as ToReadIcon, Star as StarIcon } from '@mui/icons-material';
import { KIND_LABEL, type KmsArticleShort, type KmsFolder, type KmsKind, type KmsZone } from '../../types/kms';
import { KIND_COLOR, KIND_ICON } from './kindIcons';

interface Props {
    zone: KmsZone;
    articles: KmsArticleShort[];
    folders: KmsFolder[];
    folderId: string | null;
    favorites: KmsArticleShort[];
    toConfirm: KmsArticleShort[];
    canEdit: boolean;
    onSelect: (id: string) => void;
    onCreate: () => void;
    onClearFolder: () => void;
}

const Card: React.FC<{ a: KmsArticleShort; onClick: () => void }> = ({ a, onClick }) => (
    <Paper variant="outlined" onClick={onClick} role="button" tabIndex={0} onKeyDown={e => { if (e.key === 'Enter') onClick(); }} data-testid="kms-card"
        sx={{ p: 1.5, borderRadius: 2, cursor: 'pointer', borderInlineStart: `4px solid ${KIND_COLOR[a.kind]}`, '&:hover': { boxShadow: 3 }, display: 'grid', gap: 0.5 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, color: KIND_COLOR[a.kind] }}>
            {KIND_ICON[a.kind]}<Typography variant="caption" fontWeight={700}>{KIND_LABEL[a.kind]}{a.language ? ` · ${a.language}` : ''}</Typography>
        </Box>
        <Typography fontWeight={700} sx={{ lineHeight: 1.35 }}>{a.title}</Typography>
        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', alignItems: 'center' }}>
            {(a.tags || []).slice(0, 4).map(t => <Chip key={t} size="small" label={t} variant="outlined" sx={{ height: 20 }} />)}
            {a.requires_read_confirmation && <Chip size="small" color="warning" label="אישור קריאה" sx={{ height: 20 }} />}
            <Typography variant="caption" color="text.secondary" sx={{ ms: 'auto' }}>{new Date(a.updated_at || a.created_at).toLocaleDateString('he-IL')}</Typography>
        </Box>
    </Paper>
);

export function KmsHome({ zone, articles, folders, folderId, favorites, toConfirm, canEdit, onSelect, onCreate, onClearFolder }: Props) {
    const [kind, setKind] = useState<KmsKind | 'all'>('all');
    const [tag, setTag] = useState<string | null>(null);
    const inFolder = useMemo(() => (folderId ? articles.filter(a => a.folder_id === folderId) : articles), [articles, folderId]);
    const tags = useMemo(() => {        // the most used tags of what is shown — a quick filter (like AD, VPN, PowerShell)
        const n = new Map<string, number>();
        inFolder.forEach(a => (a.tags || []).forEach(t => n.set(t, (n.get(t) || 0) + 1)));
        return [...n.entries()].sort((x, y) => y[1] - x[1]).slice(0, 15).map(([t]) => t);
    }, [inFolder]);
    const shown = useMemo(() => [...inFolder].filter(a => (kind === 'all' || a.kind === kind) && (!tag || (a.tags || []).includes(tag)))
        .sort((x, y) => (y.updated_at || y.created_at).localeCompare(x.updated_at || x.created_at)), [inFolder, kind, tag]);
    const count = (k: KmsKind) => inFolder.filter(a => a.kind === k).length;
    const favs = favorites.filter(f => f.zone === zone);
    const folderName = folderId ? folders.find(f => f.id === folderId)?.name : null;

    return (
        <Box sx={{ display: 'grid', gap: 2 }} data-testid="kms-home">
            {zone === 'general' && toConfirm.length > 0 && (
                <Alert severity="warning" icon={<ToReadIcon />} data-testid="kms-to-confirm">
                    <Typography fontWeight={700} gutterBottom>לקריאה ואישור ({toConfirm.length})</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        {toConfirm.map(a => <Button key={a.id} size="small" variant="outlined" color="warning" onClick={() => onSelect(a.id)}>{a.title}</Button>)}
                    </Box>
                </Alert>
            )}
            {!folderId && favs.length > 0 && (
                <Box>
                    <Typography variant="subtitle2" fontWeight={700} sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1 }}><StarIcon sx={{ color: '#f9a825', fontSize: 18 }} />מועדפים</Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                        {favs.map(a => <Chip key={a.id} icon={KIND_ICON[a.kind]} label={a.title} onClick={() => onSelect(a.id)} clickable variant="outlined" />)}
                    </Box>
                </Box>
            )}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>
                    {folderName ? `תיקייה: ${folderName}` : zone === 'personal' ? 'הידע האישי שלי' : 'הידע הכללי של הארגון'}
                    {folderName && <Button size="small" onClick={onClearFolder} sx={{ mx: 1 }}>הכול</Button>}
                </Typography>
                {canEdit && <Button variant="contained" startIcon={<AddIcon />} onClick={onCreate}>חדש</Button>}
            </Box>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                <Chip label={`הכול (${inFolder.length})`} color={kind === 'all' ? 'primary' : 'default'} onClick={() => setKind('all')} />
                {(Object.keys(KIND_LABEL) as KmsKind[]).map(k => (
                    <Chip key={k} icon={KIND_ICON[k]} label={`${KIND_LABEL[k]} (${count(k)})`} onClick={() => setKind(k)} data-testid={`kms-filter-${k}`}
                        color={kind === k ? 'primary' : 'default'} variant={kind === k ? 'filled' : 'outlined'} />
                ))}
            </Box>
            {tags.length > 0 && (
                <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                    <Typography variant="caption" color="text.secondary">תגיות:</Typography>
                    {tags.map(t => <Chip key={t} size="small" label={t} clickable color={tag === t ? 'secondary' : 'default'} variant={tag === t ? 'filled' : 'outlined'}
                        onClick={() => setTag(tag === t ? null : t)} />)}
                </Box>
            )}
            {!shown.length ? (
                <Paper variant="outlined" sx={{ p: 4, textAlign: 'center', borderRadius: 2 }}>
                    <Typography color="text.secondary">
                        {zone === 'personal'
                            ? 'כאן שומרים ידע לעצמך: הוראות, סקריפטים, קטעי קוד ופתרונות שעבדו. רק את/ה רואה אותם. מאמר טוב אפשר להציע לאזור הכללי.'
                            : 'אין עדיין מאמרים כאן.'}
                    </Typography>
                    {canEdit && <Button sx={{ mt: 2 }} variant="outlined" startIcon={<AddIcon />} onClick={onCreate}>יצירת הראשון</Button>}
                </Paper>
            ) : (
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', xl: 'repeat(3, 1fr)' } }}>
                    {shown.map(a => <Card key={a.id} a={a} onClick={() => onSelect(a.id)} />)}
                </Box>
            )}
        </Box>
    );
}
