import React, { useState, useEffect } from 'react';
import { Box, Button, TextField, Typography, FormControlLabel, Checkbox, Chip, Stack } from '@mui/material';
import { api } from '../../../api/client';
import { useSnackbar } from 'notistack';
import { KmsReadConfirmSelect } from './KmsReadConfirmSelect';
import { PermissionGuard } from '../../PermissionGuard';
import { RichTextEditor } from '../../RichTextEditor/RichTextEditor';
import { normalizeNbsp } from '../../../utils/articleHtml';

interface Props {
    zone: 'personal' | 'general';
    articleId: string | null;
    folderId: string | null;
    /** the saved article (a new one gets selected in the tree) */
    onSave: (article?: { id: string }) => void;
    onCancel: () => void;
}

export function KmsArticleEditor({ zone, articleId, folderId, onSave, onCancel }: Props) {
    const [title, setTitle] = useState('');
    const [content, setContent] = useState('');
    const [tags, setTags] = useState<string[]>([]);
    const [tagInput, setTagInput] = useState('');
    const [requiresReadConf, setRequiresReadConf] = useState(false);
    const [assignees, setAssignees] = useState<string[]>([]);
    const [changeSummary, setChangeSummary] = useState('');
    // The editor is uncontrolled: remount it once the article has been loaded
    const [loadedVersion, setLoadedVersion] = useState(0);
    // An edited article stays in its own folder (the layout's selected folder is only for new articles)
    const [articleFolderId, setArticleFolderId] = useState<string | null>(null);
    
    const { enqueueSnackbar } = useSnackbar();

    useEffect(() => {
        if (articleId) {
            fetchArticle();
        }
    }, [articleId]);

    const fetchArticle = async () => {
        try {
            const data = await api.getKmsArticle(articleId!);
            setTitle(data.title);
            setArticleFolderId(data.folder_id ?? null);
            setContent(data.content || '');
            setLoadedVersion(v => v + 1);
            setTags(data.tags || []);
            setRequiresReadConf(data.requires_read_confirmation);
            
            if (zone === 'general' && data.requires_read_confirmation) {
                const confs = await api.getKmsConfirmations(articleId!);
                setAssignees(confs.map((c: any) => c.user_id));
            }
        } catch (e) {
            enqueueSnackbar('שגיאה בטעינת מאמר', { variant: 'error' });
        }
    };

    const handleAddTag = (e: React.KeyboardEvent) => {
        if (e.key === 'Enter' && tagInput.trim() !== '') {
            e.preventDefault();
            if (!tags.includes(tagInput.trim())) {
                setTags([...tags, tagInput.trim()]);
            }
            setTagInput('');
        }
    };

    const handleRemoveTag = (tagToRemove: string) => {
        setTags(tags.filter(t => t !== tagToRemove));
    };

    const handleSave = async () => {
        if (!title.trim()) {
            enqueueSnackbar('חובה להזין כותרת', { variant: 'warning' });
            return;
        }

        const payload = {
            title,
            content: normalizeNbsp(content),
            tags,
            folder_id: articleId ? articleFolderId : folderId,
            requires_read_confirmation: requiresReadConf,
            assignees: requiresReadConf ? assignees : [],
            zone,
            change_summary: changeSummary
        };

        try {
            let saved;
            if (articleId) {
                saved = await api.updateKmsArticle(articleId, payload);
                enqueueSnackbar('המאמר עודכן', { variant: 'success' });
            } else {
                saved = await api.createKmsArticle(payload);
                enqueueSnackbar('המאמר נוצר', { variant: 'success' });
            }
            onSave(saved);
        } catch (e) {
            enqueueSnackbar('שגיאה בשמירת מאמר', { variant: 'error' });
        }
    };

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3, height: '100%' }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Typography variant="h5">{articleId ? 'עריכת מאמר' : 'מאמר חדש'}</Typography>
                <Box>
                    <Button onClick={onCancel} sx={{ mr: 1 }}>ביטול</Button>
                    <Button variant="contained" onClick={handleSave}>שמור</Button>
                </Box>
            </Box>

            <TextField 
                label="כותרת המאמר" 
                value={title} 
                onChange={(e) => setTitle(e.target.value)} 
                fullWidth 
                required
            />

            {articleId && zone === 'general' && (
                <TextField
                    label="תקציר שינויים (נשמר בהיסטוריית גרסאות)"
                    value={changeSummary}
                    onChange={(e) => setChangeSummary(e.target.value)}
                    size="small"
                    fullWidth
                    placeholder="לדוגמה: תוקן באג בהוראות..."
                />
            )}

            <RichTextEditor
                key={`${articleId || 'new'}-${loadedVersion}`}
                value={content}
                onChange={setContent}
                uploadImage={async file => (await api.uploadFile(file)).url}
                onError={msg => enqueueSnackbar(msg, { variant: 'error' })}
                minHeight={320}
            />

            <Box>
                <TextField
                    label="הוסף תגית (לחץ אנטר)"
                    size="small"
                    value={tagInput}
                    onChange={(e) => setTagInput(e.target.value)}
                    onKeyDown={handleAddTag}
                    sx={{ width: 250, mb: 1 }}
                />
                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                    {tags.map(tag => (
                        <Chip key={tag} label={tag} onDelete={() => handleRemoveTag(tag)} />
                    ))}
                </Stack>
            </Box>

            {zone === 'general' && (
                <PermissionGuard module="kms.general">
                    <Box sx={{ p: 2, bgcolor: 'background.default', borderRadius: 1 }}>
                        <FormControlLabel
                            control={
                                <Checkbox 
                                    checked={requiresReadConf} 
                                    onChange={(e) => setRequiresReadConf(e.target.checked)} 
                                />
                            }
                            label="דורש אישור קריאה (קומפליינס)"
                        />
                        {requiresReadConf && (
                            <Box sx={{ mt: 2 }}>
                                <KmsReadConfirmSelect value={assignees} onChange={setAssignees} />
                            </Box>
                        )}
                    </Box>
                </PermissionGuard>
            )}
        </Box>
    );
}
