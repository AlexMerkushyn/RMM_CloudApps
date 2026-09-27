import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    Box, Typography, Button, Dialog, DialogTitle, DialogContent, DialogActions, TextField, IconButton,
    Chip, CircularProgress, Tooltip, Card, CardContent, CardActions, CardActionArea,
} from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import UploadFileIcon from '@mui/icons-material/UploadFile';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { DiagramListItem } from '../../types/diagram';
import { checkPermission } from '../PermissionGuard';
import { useAuth } from '../../contexts/AuthContext';

interface DiagramListProps {
    companyId: string;
    onOpen: (diagram: DiagramListItem) => void;
}

const formatDate = (iso: string) => new Date(iso).toLocaleString('he-IL', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
});

/** Preview SVG exported by the editor, fetched with the auth token and shown as an <img> (inert) */
export const DiagramPreview: React.FC<{ diagram: Pick<DiagramListItem, 'id' | 'name' | 'has_preview' | 'version'>; height?: number }> = ({ diagram, height = 160 }) => {
    const [url, setUrl] = useState<string | null>(null);
    useEffect(() => {
        if (!diagram.has_preview) return;
        let objectUrl: string | null = null;
        let cancelled = false;
        api.getDiagramPreview(diagram.id).then(blob => {
            if (cancelled) return;
            objectUrl = URL.createObjectURL(blob);
            setUrl(objectUrl);
        }).catch(() => undefined);
        return () => {
            cancelled = true;
            if (objectUrl) URL.revokeObjectURL(objectUrl);
        };
    }, [diagram.id, diagram.has_preview, diagram.version]);

    return (
        <Box sx={{ height, bgcolor: '#f7f9fb', display: 'flex', alignItems: 'center', justifyContent: 'center',
            borderBottom: 1, borderColor: 'divider', overflow: 'hidden', p: 1 }}>
            {url ? (
                <img src={url} alt={diagram.name} style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' }} />
            ) : (
                <Box textAlign="center" color="text.disabled">
                    <AccountTreeIcon sx={{ fontSize: Math.min(56, height / 2) }} />
                    {height >= 120 && (
                        <Typography variant="caption" display="block">
                            {diagram.has_preview ? '' : 'התצוגה המקדימה תיווצר בשמירה הבאה'}
                        </Typography>
                    )}
                </Box>
            )}
        </Box>
    );
};

export const DiagramList: React.FC<DiagramListProps> = ({ companyId, onOpen }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [diagrams, setDiagrams] = useState<DiagramListItem[]>([]);
    const [loading, setLoading] = useState(true);
    const [createOpen, setCreateOpen] = useState(false);
    const [newName, setNewName] = useState('');
    const [importXml, setImportXml] = useState<string | null>(null);
    const [deleteTarget, setDeleteTarget] = useState<DiagramListItem | null>(null);
    const fileRef = useRef<HTMLInputElement>(null);

    const { user } = useAuth();
    const canEdit = checkPermission(user, 'portfolio.diagram', 'write');

    const loadDiagrams = useCallback(async () => {
        setLoading(true);
        try {
            setDiagrams(await api.getDiagrams(companyId));
        } catch {
            enqueueSnackbar('שגיאה בטעינת דיאגרמות', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [companyId, enqueueSnackbar]);

    useEffect(() => { loadDiagrams(); }, [loadDiagrams]);

    const openCreate = (xml: string | null = null, name = '') => {
        setImportXml(xml);
        setNewName(name);
        setCreateOpen(true);
    };

    const handleCreate = async () => {
        if (!newName.trim()) return;
        try {
            const diagram = await api.createDiagram({ name: newName.trim(), company_id: companyId, ...(importXml ? { xml: importXml } : {}) });
            setCreateOpen(false);
            onOpen({ ...diagram, has_preview: false });
        } catch (e: unknown) {
            const status = (e as { response?: { status?: number } }).response?.status;
            enqueueSnackbar(status === 422 ? 'הקובץ אינו דיאגרמת draw.io תקינה' : 'שגיאה ביצירת דיאגרמה', { variant: 'error' });
        }
    };

    // .drawio / .xml files from diagrams.net (Visio .vsdx: open a diagram and use File → Import)
    const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (!file) return;
        const text = await file.text();
        if (!/<mxfile|<mxGraphModel/.test(text)) {
            enqueueSnackbar('הקובץ אינו דיאגרמת draw.io. קבצי Visio ניתן לייבא מתוך העורך (קובץ ← ייבוא)', { variant: 'warning' });
            return;
        }
        openCreate(text, file.name.replace(/\.(drawio|xml)$/i, ''));
    };

    const handleDuplicate = async (d: DiagramListItem) => {
        try {
            await api.duplicateDiagram(d.id);
            enqueueSnackbar('הדיאגרמה שוכפלה', { variant: 'success' });
            loadDiagrams();
        } catch {
            enqueueSnackbar('השכפול נכשל', { variant: 'error' });
        }
    };

    const handleDelete = async () => {
        if (!deleteTarget) return;
        try {
            await api.deleteDiagram(deleteTarget.id);
            enqueueSnackbar('הדיאגרמה נמחקה', { variant: 'success' });
            setDeleteTarget(null);
            loadDiagrams();
        } catch {
            enqueueSnackbar('שגיאה במחיקה', { variant: 'error' });
        }
    };

    return (
        <Box sx={{ p: 3, width: '100%' }}>
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={3} flexWrap="wrap" gap={1}>
                <Box display="flex" alignItems="center" gap={1.5}>
                    <AccountTreeIcon color="primary" />
                    <Typography variant="h5" fontWeight={700}>דיאגרמות תשתית IT</Typography>
                </Box>
                {canEdit && (
                    <Box display="flex" gap={1}>
                        <Button variant="outlined" startIcon={<UploadFileIcon />} onClick={() => fileRef.current?.click()}>
                            ייבוא קובץ draw.io
                        </Button>
                        <Button variant="contained" startIcon={<AddIcon />} onClick={() => openCreate()}>דיאגרמה חדשה</Button>
                        <input ref={fileRef} type="file" hidden accept=".drawio,.xml" onChange={handleFile} />
                    </Box>
                )}
            </Box>

            {loading ? (
                <Box display="flex" justifyContent="center" p={6}><CircularProgress /></Box>
            ) : diagrams.length === 0 ? (
                <Box textAlign="center" color="text.secondary" p={6} border="2px dashed" borderColor="divider" borderRadius={2}>
                    <Typography variant="h6">אין עדיין דיאגרמות לחברה זו</Typography>
                    {canEdit && <Button sx={{ mt: 2 }} variant="contained" startIcon={<AddIcon />} onClick={() => openCreate()}>צור דיאגרמה</Button>}
                </Box>
            ) : (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 2 }}>
                    {diagrams.map(d => (
                        <Card key={d.id} variant="outlined" sx={{ display: 'flex', flexDirection: 'column', borderRadius: 2,
                            transition: 'box-shadow .2s', '&:hover': { boxShadow: 4 } }}>
                            <CardActionArea onClick={() => onOpen(d)} sx={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'stretch' }}>
                                <DiagramPreview diagram={d} />
                                <CardContent sx={{ p: 1.5 }}>
                                    <Typography fontWeight={700} noWrap title={d.name}>{d.name}</Typography>
                                    <Typography variant="caption" color="text.secondary" display="block" noWrap>
                                        עודכן {formatDate(d.updated_at)}{d.updated_by_name ? ` · ${d.updated_by_name}` : ''}
                                    </Typography>
                                </CardContent>
                            </CardActionArea>
                            <CardActions sx={{ justifyContent: 'space-between', borderTop: 1, borderColor: 'divider', px: 1.5 }}>
                                <Chip size="small" variant="outlined" label={`גרסה ${d.version}`} />
                                {canEdit && (
                                    <Box>
                                        <Tooltip title="שכפול">
                                            <IconButton size="small" onClick={() => handleDuplicate(d)}><ContentCopyIcon fontSize="small" /></IconButton>
                                        </Tooltip>
                                        <Tooltip title="מחיקה">
                                            <IconButton size="small" color="error" onClick={() => setDeleteTarget(d)}><DeleteIcon fontSize="small" /></IconButton>
                                        </Tooltip>
                                    </Box>
                                )}
                            </CardActions>
                        </Card>
                    ))}
                </Box>
            )}

            <Dialog open={createOpen} onClose={() => setCreateOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>{importXml ? 'ייבוא דיאגרמה' : 'דיאגרמה חדשה'}</DialogTitle>
                <DialogContent>
                    <TextField autoFocus fullWidth label="שם הדיאגרמה" value={newName} sx={{ mt: 1 }}
                        onChange={e => setNewName(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') handleCreate(); }}
                        placeholder="לדוגמה: רשת משרד ראשי" inputProps={{ maxLength: 255 }} />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setCreateOpen(false)}>ביטול</Button>
                    <Button variant="contained" onClick={handleCreate} disabled={!newName.trim()}>{importXml ? 'ייבא' : 'צור'}</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!deleteTarget} onClose={() => setDeleteTarget(null)} maxWidth="xs">
                <DialogTitle sx={{ color: 'error.main' }}>למחוק את הדיאגרמה?</DialogTitle>
                <DialogContent>
                    <Typography>הדיאגרמה "{deleteTarget?.name}" וכל הגרסאות שלה יימחקו לצמיתות.</Typography>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setDeleteTarget(null)}>ביטול</Button>
                    <Button color="error" variant="contained" onClick={handleDelete}>מחק</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
