import React, { useState, useEffect, useRef } from 'react';
import { Popover, Box, Typography, CircularProgress, Paper, Fade } from '@mui/material';
import { Description as DescriptionIcon } from '@mui/icons-material';
import { api } from '../api/client';

interface ArticlePreviewPopoverProps {
    articleId: string | null;
    anchorEl: HTMLElement | null;
    onClose: () => void;
}

export const ArticlePreviewPopover: React.FC<ArticlePreviewPopoverProps> = ({ articleId, anchorEl, onClose }) => {
    const [preview, setPreview] = useState<{ title: string; updated_at: string; summary: string } | null>(null);
    const [loading, setLoading] = useState(false);
    const visible = Boolean(anchorEl) && Boolean(articleId);

    useEffect(() => {
        if (articleId && visible) {
            const loadPreview = async () => {
                setLoading(true);
                try {
                    const data = await api.getArticlePreview(articleId);
                    setPreview(data);
                } catch (e) {
                    console.error("Failed to load article preview", e);
                } finally {
                    setLoading(false);
                }
            };
            loadPreview();
        } else {
            setPreview(null);
        }
    }, [articleId, visible]);

    return (
        <Popover
            open={visible}
            anchorEl={anchorEl}
            onClose={onClose}
            anchorOrigin={{
                vertical: 'bottom',
                horizontal: 'right', // RTL default
            }}
            transformOrigin={{
                vertical: 'top',
                horizontal: 'right',
            }}
            sx={{
                pointerEvents: 'none',
                '& .MuiPopover-paper': {
                    pointerEvents: 'auto',
                    borderRadius: 2,
                    boxShadow: '0 8px 32px rgba(0,0,0,0.12)',
                    border: '1px solid',
                    borderColor: 'divider',
                    maxWidth: 350,
                    overflow: 'hidden'
                }
            }}
            disableRestoreFocus
        >
            <Box onMouseLeave={onClose}>
                {loading ? (
                    <Box p={3} display="flex" justifyContent="center">
                        <CircularProgress size={24} />
                    </Box>
                ) : preview ? (
                    <Paper elevation={0} sx={{ p: 2, bgcolor: 'background.paper', dir: 'rtl' }}>
                        <Box display="flex" alignItems="center" gap={1} mb={1}>
                            <DescriptionIcon color="primary" fontSize="small" />
                            <Typography variant="subtitle1" fontWeight={700} noWrap>
                                {preview.title}
                            </Typography>
                        </Box>
                        <Typography variant="caption" color="text.secondary" display="block" mb={1}>
                            עודכן לאחרונה: {new Date(preview.updated_at).toLocaleDateString()}
                        </Typography>
                        <Divider sx={{ my: 1 }} />
                        <Typography variant="body2" color="text.secondary" sx={{ 
                            display: '-webkit-box',
                            WebkitLineClamp: 4,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                            lineHeight: 1.6
                        }}>
                            {preview.summary || 'אין תצוגה מקדימה זמינה.'}
                        </Typography>
                    </Paper>
                ) : null}
            </Box>
        </Popover>
    );
};

const Divider = ({ sx }: { sx?: any }) => <Box sx={{ height: '1px', bgcolor: 'divider', ...sx }} />;
