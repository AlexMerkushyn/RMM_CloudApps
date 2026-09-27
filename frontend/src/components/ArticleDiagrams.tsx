import React, { useCallback, useEffect, useState } from 'react';
import {
    Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, List,
    ListItemButton, ListItemText, Paper, Tooltip, Typography,
} from '@mui/material';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import AddLinkIcon from '@mui/icons-material/AddLink';
import LinkOffIcon from '@mui/icons-material/LinkOff';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { checkPermission } from './PermissionGuard';
import { DiagramPreview } from './InfraDiagram/DiagramList';
import { diagramHref, type DiagramListItem, type LinkedDiagram } from '../types/diagram';

interface Props {
    articleId: string;
    companyId: string;
    /** View mode: no link/unlink buttons; the block is hidden when nothing is linked */
    readOnly?: boolean;
}

/**
 * Diagrams linked to a KB article (kb_article_diagram_links), shown under the attachments.
 * Links are made here (edit mode) or from the diagram ("מאמרים מקושרים").
 */
export const ArticleDiagrams: React.FC<Props> = ({ articleId, companyId, readOnly = false }) => {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const { enqueueSnackbar } = useSnackbar();
    const visible = isModuleEnabled('diagram') && checkPermission(user, 'portfolio.diagram', 'read');
    const canLink = !readOnly && checkPermission(user, 'portfolio.kb', 'write');

    const [items, setItems] = useState<LinkedDiagram[] | null>(null);
    const [pickOpen, setPickOpen] = useState(false);

    const load = useCallback(() => {
        api.getArticleDiagrams(articleId).then(setItems).catch(() => setItems([]));
    }, [articleId]);

    useEffect(() => {
        if (visible) load();
    }, [visible, load]);

    if (!visible || items === null || (readOnly && items.length === 0)) return null;

    const unlink = async (d: LinkedDiagram) => {
        try {
            await api.unlinkDiagramArticle(d.id, articleId);
            load();
        } catch {
            enqueueSnackbar('ביטול הקישור נכשל', { variant: 'error' });
        }
    };

    return (
        <Paper variant="outlined" sx={{ p: 2, mt: 3 }}>
            <Box display="flex" alignItems="center" justifyContent="space-between" mb={1.5}>
                <Typography variant="h6" display="flex" alignItems="center" gap={1}>
                    <AccountTreeIcon color="primary" /> דיאגרמות מקושרות ({items.length})
                </Typography>
                {canLink && (
                    <Button variant="outlined" startIcon={<AddLinkIcon />} onClick={() => setPickOpen(true)}>קשר דיאגרמה</Button>
                )}
            </Box>
            {items.length === 0 ? (
                <Typography color="text.secondary" variant="body2">אין דיאגרמות מקושרות למאמר זה</Typography>
            ) : (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 1.5 }}>
                    {items.map(d => (
                        <Paper key={d.id} variant="outlined" component="a" href={diagramHref(companyId, d.id)}
                            target="_blank" rel="noopener noreferrer" title="פתיחה בכרטיסייה חדשה"
                            sx={{ overflow: 'hidden', position: 'relative', cursor: 'pointer', display: 'block',
                                textDecoration: 'none', color: 'inherit', '&:hover': { boxShadow: 3 } }}
                            className="allow-read">
                            <DiagramPreview diagram={d} height={110} />
                            <Box px={1.5} py={1} display="flex" alignItems="center" gap={1}>
                                <Typography fontWeight={600} noWrap flex={1} title={d.name}>{d.name}</Typography>
                                {canLink && (
                                    <Tooltip title="ביטול קישור">
                                        <IconButton size="small" onClick={(e) => { e.preventDefault(); e.stopPropagation(); unlink(d); }}>
                                            <LinkOffIcon fontSize="small" />
                                        </IconButton>
                                    </Tooltip>
                                )}
                            </Box>
                        </Paper>
                    ))}
                </Box>
            )}
            {pickOpen && (
                <DiagramPicker
                    companyId={companyId}
                    exclude={new Set(items.map(i => i.id))}
                    title="קישור דיאגרמה למאמר"
                    onClose={() => setPickOpen(false)}
                    onPick={async (d) => {
                        try {
                            await api.linkDiagramArticle(d.id, articleId);
                            setPickOpen(false);
                            load();
                        } catch {
                            enqueueSnackbar('הקישור נכשל', { variant: 'error' });
                        }
                    }}
                />
            )}
        </Paper>
    );
};

interface PickerProps {
    companyId: string;
    title: string;
    exclude?: Set<string>;
    onPick: (d: DiagramListItem) => void;
    onClose: () => void;
    /** Extra content under the list (e.g. link text field) */
    children?: React.ReactNode;
    selectedId?: string | null;
}

/** Company diagram chooser used for linking and for inserting a diagram link into article text */
export const DiagramPicker: React.FC<PickerProps> = ({ companyId, title, exclude, onPick, onClose, children, selectedId }) => {
    const [diagrams, setDiagrams] = useState<DiagramListItem[] | null>(null);

    // Mounted only while open
    useEffect(() => {
        api.getDiagrams(companyId).then(setDiagrams).catch(() => setDiagrams([]));
    }, [companyId]);

    const shown = (diagrams || []).filter(d => !exclude?.has(d.id));

    return (
        <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>{title}</DialogTitle>
            <DialogContent>
                {diagrams === null ? <CircularProgress size={24} /> : shown.length === 0 ? (
                    <Typography color="text.secondary">אין דיאגרמות זמינות לחברה זו</Typography>
                ) : (
                    <List dense sx={{ maxHeight: 360, overflow: 'auto' }}>
                        {shown.map(d => (
                            <ListItemButton key={d.id} selected={selectedId === d.id} onClick={() => onPick(d)}>
                                <AccountTreeIcon fontSize="small" color="action" sx={{ ml: 1 }} />
                                <ListItemText primary={d.name} secondary={new Date(d.updated_at).toLocaleDateString('he-IL')} />
                            </ListItemButton>
                        ))}
                    </List>
                )}
                {children}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגור</Button></DialogActions>
        </Dialog>
    );
};
