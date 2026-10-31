/**
 * One document of «ספריית מסמכים»: the text (like an article), who wrote it, what leaves the library when it is attached or
 * downloaded («הקובץ המקורי» or «PDF מהטקסט»), the downloads and — for editors — edit / replace the file / delete.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, CircularProgress, Divider, ListItemText, Menu, MenuItem, Typography } from '@mui/material';
import {
    Delete as DeleteIcon, Download as DownloadIcon, Edit as EditIcon, FileUpload as ReplaceIcon, InsertDriveFile as FileIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { DocFull } from '../../types/documents';
import { SmartArticleRenderer } from '../SmartArticleRenderer';
import { apiErrorText } from '../../utils/passwords';
import { sizeText } from './docUtil';

const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

interface Props {
    docId: string;
    canEdit: boolean;
    onEdit: (d: DocFull) => void;
    onDelete: (d: DocFull) => void;
    onChanged: () => void;
}

export function DocView({ docId, canEdit, onEdit, onDelete, onChanged }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<DocFull | null>(null);
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    const [busy, setBusy] = useState(false);
    const fileRef = useRef<HTMLInputElement>(null);
    useEffect(() => { setD(null); api.docGet(docId).then(setD).catch(e => enqueueSnackbar(apiErrorText(e, 'שגיאה בטעינת המסמך'), { variant: 'error' })); }, [docId, enqueueSnackbar]);
    if (!d) return <Box textAlign="center" py={4}><CircularProgress /></Box>;

    const download = async (as: 'sent' | 'original' | 'pdf') => {
        setMenu(null);
        try { await api.docDownload(d.id, as, d.orig_name || `${d.title}.pdf`); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'ההורדה נכשלה'), { variant: 'error' }); }
    };
    const replace = async (file?: File) => {
        if (!file) return;
        setBusy(true);
        try { setD(await api.docReplace(d.id, file)); enqueueSnackbar('הקובץ הוחלף', { variant: 'success' }); onChanged(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'החלפת הקובץ נכשלה'), { variant: 'error' }); }
        finally { setBusy(false); if (fileRef.current) fileRef.current.value = ''; }
    };

    return (
        <Box data-testid="doc-view">
            <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                <Box sx={{ flex: 1, minWidth: 220 }}>
                    <Typography variant="h5" fontWeight={700} data-testid="doc-view-title">{d.title}</Typography>
                    <Typography variant="caption" color="text.secondary">
                        {d.created_by ? `נוצר ע״י ${d.created_by} · ${when(d.created_at)}` : ''}{d.updated_at && d.updated_by ? ` · עודכן ע״י ${d.updated_by} · ${when(d.updated_at)}` : ''}
                    </Typography>
                </Box>
                <Button startIcon={<DownloadIcon />} onClick={e => setMenu(e.currentTarget)} data-testid="doc-download">הורדה</Button>
                <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
                    <MenuItem onClick={() => download('sent')}><ListItemText primary="כפי שיישלח במייל" secondary={d.sent_as === 'original' ? 'הקובץ המקורי' : 'PDF מהטקסט'} /></MenuItem>
                    {d.has_original && <MenuItem onClick={() => download('original')} data-testid="doc-download-original"><ListItemText primary="הקובץ המקורי" secondary={`${d.orig_name || ''} ${sizeText(d.orig_size)}`} /></MenuItem>}
                    {d.kind === 'doc' && <MenuItem onClick={() => download('pdf')} data-testid="doc-download-pdf"><ListItemText primary="PDF מהטקסט הנוכחי" /></MenuItem>}
                </Menu>
                {canEdit && d.kind === 'doc' && <Button startIcon={<EditIcon />} variant="contained" onClick={() => onEdit(d)} data-testid="doc-edit">עריכה</Button>}
                {canEdit && <Button startIcon={busy ? <CircularProgress size={14} /> : <ReplaceIcon />} disabled={busy} onClick={() => fileRef.current?.click()} data-testid="doc-replace">החלפת קובץ</Button>}
                <input ref={fileRef} type="file" hidden onChange={e => replace(e.target.files?.[0])} data-testid="doc-replace-input" />
                {canEdit && <Button color="error" startIcon={<DeleteIcon />} onClick={() => onDelete(d)} data-testid="doc-delete">מחיקה</Button>}
            </Box>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
                <Chip size="small" color={d.sent_as === 'original' ? 'success' : 'info'} variant="outlined" data-testid="doc-sent-as"
                    label={d.sent_as === 'original' ? 'בצירוף למייל: הקובץ המקורי' : 'בצירוף למייל: PDF מהטקסט'} />
                {d.has_original && <Chip size="small" icon={<FileIcon />} variant="outlined" label={`${d.orig_name} ${sizeText(d.orig_size)}`} />}
                {d.orig_stale && <Chip size="small" color="warning" label="הטקסט נערך אחרי ההעלאה" />}
            </Box>
            <Divider sx={{ mb: 2 }} />
            {d.kind === 'file'
                ? <Alert severity="info">לסוג הקובץ הזה אין טקסט לעריכה או לתצוגה. אפשר להוריד אותו, לצרף אותו למייל או להחליף אותו בגרסה חדשה.</Alert>
                : d.content ? <SmartArticleRenderer content={d.content} /> : <Typography color="text.secondary">המסמך ריק.</Typography>}
        </Box>
    );
}
