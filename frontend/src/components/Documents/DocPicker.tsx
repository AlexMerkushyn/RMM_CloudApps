/**
 * Picks documents of «ספריית מסמכים» to attach to a mail (docs/DOCUMENTS.md): a searchable list with the folder of each and
 * what would be sent («הקובץ המקורי» / «PDF מהטקסט»). Several can be marked.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
    Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, InputAdornment, List, ListItemButton, ListItemIcon,
    ListItemText, TextField, Typography,
} from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { DocFolderRow, DocShort } from '../../types/documents';
import { sizeText } from './docUtil';

interface Props {
    open: boolean;
    /** documents already attached (they are shown as taken) */
    taken: string[];
    onClose: () => void;
    onPick: (docs: DocShort[]) => void;
}

/** Mounted only while open, so every opening starts clean. */
export function DocPicker(props: Props) { return props.open ? <DocPickerBody {...props} /> : null; }

function DocPickerBody({ open, taken, onClose, onPick }: Props) {
    const [docs, setDocs] = useState<DocShort[] | null>(null);
    const [folders, setFolders] = useState<DocFolderRow[]>([]);
    const [q, setQ] = useState('');
    const [marked, setMarked] = useState<string[]>([]);
    const [error, setError] = useState(false);
    useEffect(() => {
        api.docTree().then(t => { setDocs(t.articles); setFolders(t.folders); setError(false); }).catch(() => { setDocs([]); setError(true); });
    }, []);
    const pathOf = useMemo(() => {
        const by = new Map(folders.map(f => [f.id, f]));
        return (id: string | null) => { const out: string[] = []; let n = id ? by.get(id) : undefined, guard = 0; while (n && guard++ < 20) { out.unshift(n.name); n = n.parent_id ? by.get(n.parent_id) : undefined; } return out.join(' / '); };
    }, [folders]);
    const rows = useMemo(() => (docs || []).filter(d => !q.trim() || `${d.title} ${pathOf(d.folder_id)}`.toLowerCase().includes(q.trim().toLowerCase())), [docs, q, pathOf]);
    const toggle = (id: string) => setMarked(m => (m.includes(id) ? m.filter(x => x !== id) : [...m, id]));
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>צירוף מסמכים מהספרייה</DialogTitle>
            <DialogContent dividers sx={{ minHeight: 280 }} data-testid="doc-picker">
                <TextField size="small" fullWidth placeholder="חיפוש מסמך או תיקייה…" value={q} onChange={e => setQ(e.target.value)} sx={{ mb: 1 }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'doc-picker-search' }} />
                {!docs ? <Box textAlign="center" py={3}><CircularProgress size={22} /></Box>
                    : error ? <Typography color="error">לא ניתן לטעון את הספרייה (אין הרשאה או שהמודול כבוי).</Typography>
                        : !rows.length ? <Typography color="text.secondary" sx={{ py: 2 }}>{docs.length ? 'לא נמצא מסמך מתאים.' : 'הספרייה ריקה — אפשר להעלות מסמכים בדף «מסמכים».'}</Typography>
                            : <List dense>
                                {rows.map(d => {
                                    const isTaken = taken.includes(d.id);
                                    return (
                                        <ListItemButton key={d.id} disabled={isTaken} onClick={() => toggle(d.id)} data-testid="doc-picker-row">
                                            <ListItemIcon sx={{ minWidth: 36 }}><Checkbox edge="start" checked={isTaken || marked.includes(d.id)} tabIndex={-1} disableRipple /></ListItemIcon>
                                            <ListItemText primary={d.title} secondary={[pathOf(d.folder_id), d.sent_as === 'original' ? `ייצורף: ${d.orig_name} ${sizeText(d.orig_size)}` : 'ייצורף: PDF מהטקסט'].filter(Boolean).join(' · ')} />
                                            {isTaken && <Chip size="small" label="מצורף" />}
                                        </ListItemButton>
                                    );
                                })}
                            </List>}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={!marked.length} onClick={() => onPick((docs || []).filter(d => marked.includes(d.id)))} data-testid="doc-picker-add">
                    צירוף{marked.length ? ` (${marked.length})` : ''}
                </Button>
            </DialogActions>
        </Dialog>
    );
}
