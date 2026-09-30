/** "העבר ל…" of the KB sidebar: pick a folder (or the top level) for an article or a folder. */
import React, { useMemo, useState } from 'react';
import {
    Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, InputAdornment, List, ListItemButton, ListItemIcon,
    ListItemText, TextField, Typography,
} from '@mui/material';
import { Home as RootIcon, Search as SearchIcon } from '@mui/icons-material';
import { FolderTile } from './FolderTile';
import type { KnowledgeArticle, KnowledgeFolder } from '../../api/client';
import { folderPath, isInside, type KbIndex, type KbItemType } from './kbTree';

interface Props {
    index: KbIndex;
    item: KnowledgeFolder | KnowledgeArticle;
    type: KbItemType;
    onClose: () => void;
    onMove: (folderId: string | null) => void;
}

export const KbMoveDialog: React.FC<Props> = ({ index, item, type, onClose, onMove }) => {
    const [query, setQuery] = useState('');
    const current = (type === 'folder' ? (item as KnowledgeFolder).parent_id : (item as KnowledgeArticle).folder_id) ?? null;
    const [picked, setPicked] = useState<string | null | undefined>(undefined);
    const name = type === 'folder' ? (item as KnowledgeFolder).name : (item as KnowledgeArticle).title;

    // Folders depth-first, like the tree
    const rows = useMemo(() => {
        const out: { folder: KnowledgeFolder; depth: number }[] = [];
        const walk = (parent: string | null, depth: number) => {
            for (const f of index.childFolders.get(parent) ?? []) {
                out.push({ folder: f, depth });
                walk(f.id, depth + 1);
            }
        };
        walk(null, 0);
        return out;
    }, [index]);
    const q = query.trim().toLowerCase();
    const visible = q ? rows.filter(r => r.folder.name.toLowerCase().includes(q)) : rows;
    const disabled = (id: string) => type === 'folder' && isInside(index.folderById, id, item.id);

    return (
        <Dialog open onClose={onClose} fullWidth maxWidth="xs" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700, pb: 0.5 }}>העברה לתיקייה</DialogTitle>
            <DialogContent>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }} noWrap title={name}>
                    {type === 'folder' ? 'תיקייה' : 'מאמר'}: <b>{name}</b>
                </Typography>
                <TextField fullWidth size="small" autoFocus placeholder="חיפוש תיקייה…" value={query} onChange={e => setQuery(e.target.value)}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
                <List dense sx={{ mt: 1, maxHeight: 340, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 2 }}>
                    {!q && (
                        <ListItemButton selected={picked === null} disabled={current === null} onClick={() => setPicked(null)}
                            onDoubleClick={() => current !== null && onMove(null)}>
                            <ListItemIcon sx={{ minWidth: 32 }}><RootIcon fontSize="small" /></ListItemIcon>
                            <ListItemText primary="רמה עליונה" secondary={current === null ? 'המיקום הנוכחי' : undefined} />
                        </ListItemButton>
                    )}
                    {visible.map(({ folder, depth }) => {
                        const isCurrent = folder.id === current;
                        const off = isCurrent || disabled(folder.id);
                        return (
                            <ListItemButton key={folder.id} selected={picked === folder.id} disabled={off}
                                sx={{ pl: 2 + (q ? 0 : depth * 2) }} onClick={() => setPicked(folder.id)}
                                onDoubleClick={() => !off && onMove(folder.id)}>
                                <ListItemIcon sx={{ minWidth: 34 }}><FolderTile color={folder.color} size={22} /></ListItemIcon>
                                <ListItemText primary={folder.name}
                                    secondary={isCurrent ? 'המיקום הנוכחי'
                                        : disabled(folder.id) ? 'לא ניתן להעביר תיקייה לתוך עצמה'
                                        : q ? folderPath(index.folderById, folder.parent_id).map(f => f.name).join(' / ') || undefined : undefined} />
                            </ListItemButton>
                        );
                    })}
                    {q && !visible.length && <Box p={2} textAlign="center" color="text.secondary">לא נמצאו תיקיות</Box>}
                </List>
            </DialogContent>
            <DialogActions sx={{ p: 2, pt: 0 }}>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={picked === undefined} onClick={() => onMove(picked ?? null)}>העבר</Button>
            </DialogActions>
        </Dialog>
    );
};
