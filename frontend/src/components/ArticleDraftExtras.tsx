import React, { useState } from 'react';
import { Box, Button, Chip, IconButton, List, ListItem, ListItemIcon, ListItemText, Paper, Typography } from '@mui/material';
import {
    AccountTree as DiagramIcon, AddLink as AddLinkIcon, AttachFile as AttachFileIcon, Close as RemoveIcon,
    CloudUpload as UploadIcon, InsertDriveFile as FileIcon,
} from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { DiagramPicker } from './ArticleDiagrams';
import type { DiagramListItem } from '../types/diagram';

const MAX = 600 * 1024 * 1024;
const size = (b: number) => (b < 1024 * 1024 ? `${(b / 1024).toFixed(1)} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`);

interface Props {
    companyId: string;
    files: File[];
    onFiles: (f: File[]) => void;
    diagrams: DiagramListItem[];
    onDiagrams: (d: DiagramListItem[]) => void;
    /** the diagram module is on and the user may read diagrams */
    canDiagrams: boolean;
}

/**
 * Files and diagrams chosen while a new article is written (ArticleAttachments / ArticleDiagrams need an article id):
 * they are uploaded / linked right after the article is created (KnowledgeBasePage.handleSave).
 */
export const ArticleDraftExtras: React.FC<Props> = ({ companyId, files, onFiles, diagrams, onDiagrams, canDiagrams }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [pick, setPick] = useState(false);
    const add = (list: FileList | null) => {
        if (!list?.length) return;
        const ok = Array.from(list).filter(f => {
            if (f.size > MAX) enqueueSnackbar(`${f.name}: הקובץ גדול מדי. מקסימום 600 MB`, { variant: 'error' });
            return f.size <= MAX;
        });
        onFiles([...files, ...ok]);
    };
    return (
        <Box sx={{ mt: 3, display: 'grid', gap: 2 }} data-testid="kb-draft-extras">
            <Paper sx={{ p: 2 }}>
                <Box display="flex" justifyContent="space-between" alignItems="center" mb={1}>
                    <Typography variant="h6" display="flex" alignItems="center" gap={1}><AttachFileIcon /> קבצים מצורפים</Typography>
                    <Button variant="contained" component="label" startIcon={<UploadIcon />}>
                        בחירת קבצים
                        <input type="file" hidden multiple data-testid="kb-draft-file" onChange={e => { add(e.target.files); e.target.value = ''; }} />
                    </Button>
                </Box>
                {files.length === 0 ? (
                    <Typography variant="body2" color="text.secondary">הקבצים יועלו מיד אחרי שמירת המאמר</Typography>
                ) : (
                    <List dense>
                        {files.map((f, i) => (
                            <ListItem key={`${f.name}-${i}`} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, mb: 0.5 }}
                                secondaryAction={<IconButton edge="end" aria-label="הסרה" onClick={() => onFiles(files.filter((_, j) => j !== i))}><RemoveIcon fontSize="small" /></IconButton>}>
                                <ListItemIcon><FileIcon /></ListItemIcon>
                                <ListItemText primary={f.name} secondary={`${size(f.size)} · יועלה בשמירה`} />
                            </ListItem>
                        ))}
                    </List>
                )}
                <Typography variant="caption" color="text.secondary">גודל מקסימלי לקובץ: 600 MB</Typography>
            </Paper>
            {canDiagrams && (
                <Paper variant="outlined" sx={{ p: 2 }}>
                    <Box display="flex" justifyContent="space-between" alignItems="center" mb={1}>
                        <Typography variant="h6" display="flex" alignItems="center" gap={1}><DiagramIcon color="primary" /> דיאגרמות מקושרות</Typography>
                        <Button variant="outlined" startIcon={<AddLinkIcon />} onClick={() => setPick(true)} data-testid="kb-draft-diagram">קשר דיאגרמה</Button>
                    </Box>
                    {diagrams.length === 0 ? (
                        <Typography variant="body2" color="text.secondary">הדיאגרמות יקושרו מיד אחרי שמירת המאמר</Typography>
                    ) : (
                        <Box display="flex" gap={1} flexWrap="wrap">
                            {diagrams.map(d => <Chip key={d.id} icon={<DiagramIcon />} label={d.name} onDelete={() => onDiagrams(diagrams.filter(x => x.id !== d.id))} />)}
                        </Box>
                    )}
                </Paper>
            )}
            {pick && (
                <DiagramPicker companyId={companyId} title="קישור דיאגרמה למאמר" exclude={new Set(diagrams.map(d => d.id))}
                    onClose={() => setPick(false)} onPick={d => { onDiagrams([...diagrams, d]); setPick(false); }} />
            )}
        </Box>
    );
};
