/**
 * The editor of one document of «ספריית מסמכים» (docs/DOCUMENTS.md): title + the same rich-text editor as the knowledge base.
 * A document that came from a file keeps the original; once its text is saved the original is no longer what is sent
 * (a PDF of the text is), and the editor says so before the save.
 */
import React, { useState } from 'react';
import { Alert, Box, Button, CircularProgress, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { DocFull } from '../../types/documents';
import { RichTextEditor } from '../RichTextEditor/RichTextEditor';
import { normalizeNbsp } from '../../utils/articleHtml';
import { apiErrorText } from '../../utils/passwords';

interface Props {
    doc: DocFull | null;               // null = a new document
    folderId: string | null;
    onSaved: (d: DocFull) => void;
    onCancel: () => void;
}

export function DocEditor({ doc, folderId, onSaved, onCancel }: Props) {
    const { enqueueSnackbar } = useSnackbar();
    const [title, setTitle] = useState(doc?.title || '');
    const [content, setContent] = useState(doc?.content || '');
    const [dirty, setDirty] = useState(false);
    const [busy, setBusy] = useState(false);

    const save = async () => {
        if (!title.trim()) { enqueueSnackbar('יש לתת שם למסמך', { variant: 'warning' }); return; }
        setBusy(true);
        try {
            const body = normalizeNbsp(content);
            const saved = doc ? await api.docUpdate(doc.id, { title: title.trim(), content: body }) : await api.docCreate({ title: title.trim(), content: body, folder_id: folderId });
            enqueueSnackbar('המסמך נשמר', { variant: 'success' });
            onSaved(saved);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שגיאה בשמירת המסמך'), { variant: 'error' }); }
        finally { setBusy(false); }
    };
    const cancel = () => { if (!dirty || window.confirm('יש שינויים שלא נשמרו. לצאת בלי לשמור?')) onCancel(); };

    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="doc-editor">
            <Typography variant="h6" fontWeight={700}>{doc ? 'עריכת מסמך' : 'מסמך חדש'}</Typography>
            <TextField label="שם המסמך" value={title} onChange={e => { setTitle(e.target.value); setDirty(true); }} size="small" fullWidth inputProps={{ maxLength: 255, 'data-testid': 'doc-title' }} autoFocus={!doc} />
            {doc?.has_original && !doc.orig_stale && (
                <Alert severity="info" sx={{ py: 0 }}>
                    המסמך הועלה מהקובץ «{doc.orig_name}». אחרי שמירת שינוי בטקסט, הקובץ המקורי נשאר זמין להורדה, אבל במיילים ובהורדה הרגילה יישלח <b>PDF מהטקסט הערוך</b>.
                </Alert>
            )}
            <RichTextEditor key={doc?.id || 'new'} value={content} onChange={v => { setContent(v); setDirty(true); }}
                uploadImage={async file => (await api.uploadFile(file)).url} onError={msg => enqueueSnackbar(msg, { variant: 'error' })} minHeight={360} />
            <Box sx={{ display: 'flex', gap: 1 }}>
                <Button variant="contained" onClick={save} disabled={busy} startIcon={busy ? <CircularProgress size={14} /> : undefined} data-testid="doc-save">שמירה</Button>
                <Button onClick={cancel} disabled={busy}>ביטול</Button>
            </Box>
        </Box>
    );
}
