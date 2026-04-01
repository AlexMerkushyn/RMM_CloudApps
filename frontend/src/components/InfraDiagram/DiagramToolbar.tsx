import React, { useCallback } from 'react';
import {
    Box, Button, Tooltip, Typography, Chip, Divider, IconButton, TextField
} from '@mui/material';
import UndoIcon from '@mui/icons-material/Undo';
import RedoIcon from '@mui/icons-material/Redo';
import SaveIcon from '@mui/icons-material/Save';
import DownloadIcon from '@mui/icons-material/Download';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import SyncIcon from '@mui/icons-material/Sync';
import { useDiagramStore } from '../../store/diagramStore';
import { toPng } from 'html-to-image';

interface DiagramToolbarProps {
    diagramName: string;
    onSave: () => void;
    onAutoLayout: () => void;
    readOnly?: boolean;
}

export const DiagramToolbar: React.FC<DiagramToolbarProps> = ({ 
    diagramName, 
    onSave, 
    onAutoLayout,
    readOnly = false
}) => {
    const { past, future, undo, redo, isDirty, isSaving, nodes, searchQuery, setSearchQuery } = useDiagramStore();

    const handleExportPng = useCallback(() => {
        const viewport = document.querySelector('.react-flow__viewport') as HTMLElement;
        if (!viewport) return;

        toPng(viewport, {
            backgroundColor: '#f9fafb',
            width: viewport.scrollWidth,
            height: viewport.scrollHeight,
        }).then((dataUrl) => {
            const a = document.createElement('a');
            a.download = `${diagramName || 'diagram'}.png`;
            a.href = dataUrl;
            a.click();
        });
    }, [diagramName]);

    return (
        <Box
            sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.5,
                px: 1.5,
                py: 0.75,
                borderBottom: '1px solid',
                borderColor: 'divider',
                bgcolor: 'background.paper',
                minHeight: 48,
                flexShrink: 0,
            }}
        >
            {/* Diagram name */}
            <Typography variant="subtitle2" fontWeight={600} sx={{ mr: 1, minWidth: 60, maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', direction: 'rtl' }}>
                {diagramName}
            </Typography>

            <Divider orientation="vertical" flexItem />

            {/* Search Input */}
            <TextField
                size="small"
                placeholder="חיפוש לפי שם, IP, VLAN..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                sx={{ 
                    ml: 1, 
                    mr: 1,
                    width: 250, 
                    '& .MuiInputBase-root': { 
                        bgcolor: 'background.default',
                        fontSize: '0.875rem',
                        height: 32
                    } 
                }}
                inputProps={{ className: 'allow-read', dir: 'rtl' }}
            />

            <Divider orientation="vertical" flexItem />

            {!readOnly && (
                <>
                    {/* Undo/Redo */}
                    <Tooltip title="בטל (Ctrl+Z)">
                        <span>
                            <IconButton size="small" onClick={undo} disabled={past.length === 0}>
                                <UndoIcon fontSize="small" />
                            </IconButton>
                        </span>
                    </Tooltip>
                    <Tooltip title="חזור (Ctrl+Y)">
                        <span>
                            <IconButton size="small" onClick={redo} disabled={future.length === 0}>
                                <RedoIcon fontSize="small" />
                            </IconButton>
                        </span>
                    </Tooltip>

                    <Divider orientation="vertical" flexItem />

                    {/* Auto layout */}
                    <Tooltip title="סידור אוטומטי של רכיבים">
                        <span>
                            <IconButton size="small" onClick={onAutoLayout} disabled={nodes.length === 0}>
                                <AutoFixHighIcon fontSize="small" />
                            </IconButton>
                        </span>
                    </Tooltip>

                    <Divider orientation="vertical" flexItem />
                </>
            )}

            {/* Export PNG */}
            <Tooltip title="ייצוא PNG">
                <span>
                    <IconButton className="allow-read" size="small" onClick={handleExportPng} disabled={nodes.length === 0}>
                        <DownloadIcon fontSize="small" />
                    </IconButton>
                </span>
            </Tooltip>

            <Divider orientation="vertical" flexItem />

            {/* Save status */}
            <Box sx={{ ml: 'auto', display: 'flex', alignItems: 'center', gap: 1 }}>
                {!readOnly && (
                    <>
                        {isSaving ? (
                            <Chip
                                icon={<SyncIcon sx={{ animation: 'spin 1s linear infinite', '@keyframes spin': { from: { transform: 'rotate(0deg)' }, to: { transform: 'rotate(360deg)' } } }} />}
                                label="שומר..."
                                size="small"
                                variant="outlined"
                                color="default"
                            />
                        ) : isDirty ? (
                            <Chip label="לא נשמר" size="small" variant="outlined" color="warning" />
                        ) : (
                            <Chip
                                icon={<CheckCircleOutlineIcon sx={{ fontSize: 14 }} />}
                                label="נשמר"
                                size="small"
                                variant="outlined"
                                color="success"
                            />
                        )}

                        <Button
                            size="small"
                            variant="contained"
                            startIcon={<SaveIcon />}
                            onClick={onSave}
                            disabled={isSaving || !isDirty}
                        >
                            שמור
                        </Button>
                    </>
                )}
            </Box>
        </Box>
    );
};
