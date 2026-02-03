import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
    Box,
    Paper,
    Typography,
    IconButton,
    TextField,
    Tooltip,
    Menu,
    MenuItem,
    Fade,
    CircularProgress,
    Fab
} from '@mui/material';
import {
    Add as AddIcon,
    Delete as DeleteIcon,
    Edit as EditIcon,
    ColorLens as ColorLensIcon,
    Save as SaveIcon,
    Close as CloseIcon
} from '@mui/icons-material';
import { api, CompanyNote, NoteCreate, NoteUpdate } from '../api/client';
import { useSnackbar } from 'notistack';
import { motion, AnimatePresence } from 'framer-motion';

interface Props {
    companyId: string;
}

const COLOR_PALETTE = [
    { name: 'Жёлтый', value: '#fff740' },
    { name: 'Оранжевый', value: '#ffaa40' },
    { name: 'Розовый', value: '#ff80ab' },
    { name: 'Фиолетовый', value: '#e1bee7' },
    { name: 'Голубой', value: '#80deea' },
    { name: 'Зелёный', value: '#ccff90' },
    { name: 'Серый', value: '#e0e0e0' },
    { name: 'Белый', value: '#ffffff' },
];

export const NotesBoard: React.FC<Props> = ({ companyId }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [notes, setNotes] = useState<CompanyNote[]>([]);
    const [loading, setLoading] = useState(true);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [colorMenuAnchor, setColorMenuAnchor] = useState<{ el: HTMLElement; noteId: string } | null>(null);
    const saveTimeoutRef = useRef<Record<string, NodeJS.Timeout>>({});

    // Загрузка заметок
    const loadNotes = useCallback(async () => {
        try {
            const data = await api.getNotes(companyId);
            setNotes(data);
        } catch (error) {
            console.error('Error loading notes:', error);
            enqueueSnackbar('Ошибка загрузки заметок', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [companyId, enqueueSnackbar]);

    useEffect(() => {
        loadNotes();
    }, [loadNotes]);

    // Создание новой заметки
    const handleCreate = async () => {
        try {
            const newNote = await api.createNote(companyId, {
                title: '',
                content: '',
                color: '#fff740'
            });
            setNotes(prev => [newNote, ...prev]);
            setEditingId(newNote.id);
        } catch (error) {
            console.error('Error creating note:', error);
            enqueueSnackbar('Ошибка создания заметки', { variant: 'error' });
        }
    };

    // Автосохранение с debounce
    const debouncedSave = useCallback((noteId: string, data: NoteUpdate) => {
        if (saveTimeoutRef.current[noteId]) {
            clearTimeout(saveTimeoutRef.current[noteId]);
        }

        saveTimeoutRef.current[noteId] = setTimeout(async () => {
            try {
                await api.updateNote(companyId, noteId, data);
            } catch (error) {
                console.error('Error saving note:', error);
                enqueueSnackbar('Ошибка сохранения', { variant: 'error' });
            }
        }, 500);
    }, [companyId, enqueueSnackbar]);

    // Обновление заметки
    const handleUpdate = (noteId: string, field: keyof NoteUpdate, value: string) => {
        setNotes(prev =>
            prev.map(note =>
                note.id === noteId ? { ...note, [field]: value } : note
            )
        );
        debouncedSave(noteId, { [field]: value });
    };

    // Изменение цвета
    const handleColorChange = async (noteId: string, color: string) => {
        try {
            await api.updateNote(companyId, noteId, { color });
            setNotes(prev =>
                prev.map(note =>
                    note.id === noteId ? { ...note, color } : note
                )
            );
            setColorMenuAnchor(null);
        } catch (error) {
            console.error('Error changing color:', error);
            enqueueSnackbar('Ошибка изменения цвета', { variant: 'error' });
        }
    };

    // Удаление заметки
    const handleDelete = async (noteId: string) => {
        try {
            await api.deleteNote(companyId, noteId);
            setNotes(prev => prev.filter(note => note.id !== noteId));
            enqueueSnackbar('Заметка удалена', { variant: 'success' });
        } catch (error) {
            console.error('Error deleting note:', error);
            enqueueSnackbar('Ошибка удаления', { variant: 'error' });
        }
    };

    if (loading) {
        return (
            <Box display="flex" alignItems="center" justifyContent="center" height="100%">
                <CircularProgress />
            </Box>
        );
    }

    return (
        <Box
            sx={{
                height: '100%',
                display: 'flex',
                flexDirection: 'column',
                bgcolor: 'rgba(0, 0, 0, 0.02)',
                borderRadius: 2,
                p: 2,
                position: 'relative'
            }}
        >
            {/* Header */}
            <Box display="flex" alignItems="center" justifyContent="space-between" mb={2}>
                <Typography variant="h6" fontWeight={700} color="primary">
                    לוח הערות
                </Typography>
                <Tooltip title="הערה חדשה">
                    <Fab
                        color="primary"
                        size="small"
                        onClick={handleCreate}
                        sx={{ boxShadow: 3 }}
                    >
                        <AddIcon />
                    </Fab>
                </Tooltip>
            </Box>

            {/* Notes Grid - Masonry Layout */}
            <Box
                sx={{
                    flex: 1,
                    overflow: 'auto',
                    display: 'grid',
                    gridTemplateColumns: {
                        xs: '1fr',
                        sm: 'repeat(2, 1fr)',
                        md: 'repeat(3, 1fr)',
                        lg: 'repeat(4, 1fr)'
                    },
                    gap: 2,
                    alignContent: 'start'
                }}
            >
                <AnimatePresence>
                    {notes.map((note) => (
                        <motion.div
                            key={note.id}
                            initial={{ opacity: 0, scale: 0.8 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0, scale: 0.8 }}
                            transition={{ duration: 0.2 }}
                        >
                            <Paper
                                elevation={editingId === note.id ? 8 : 2}
                                sx={{
                                    p: 2,
                                    bgcolor: note.color,
                                    borderRadius: 2,
                                    border: editingId === note.id ? '2px solid' : '1px solid',
                                    borderColor: editingId === note.id ? 'primary.main' : 'rgba(0,0,0,0.08)',
                                    transition: 'all 0.2s ease',
                                    cursor: editingId === note.id ? 'default' : 'pointer',
                                    '&:hover': {
                                        transform: editingId === note.id ? 'none' : 'translateY(-2px)',
                                        boxShadow: editingId === note.id ? undefined : 6
                                    }
                                }}
                                onDoubleClick={() => setEditingId(note.id)}
                            >
                                {/* Заголовок */}
                                {editingId === note.id ? (
                                    <TextField
                                        fullWidth
                                        variant="standard"
                                        placeholder="Заголовок..."
                                        value={note.title}
                                        onChange={(e) => handleUpdate(note.id, 'title', e.target.value)}
                                        autoFocus
                                        sx={{
                                            mb: 1,
                                            '& .MuiInput-root': {
                                                fontWeight: 700,
                                                fontSize: '1.1rem'
                                            }
                                        }}
                                    />
                                ) : (
                                    note.title && (
                                        <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                                            {note.title}
                                        </Typography>
                                    )
                                )}

                                {/* Контент */}
                                {editingId === note.id ? (
                                    <TextField
                                        fullWidth
                                        multiline
                                        rows={4}
                                        variant="standard"
                                        placeholder="Текст заметки..."
                                        value={note.content}
                                        onChange={(e) => handleUpdate(note.id, 'content', e.target.value)}
                                        sx={{ mb: 2 }}
                                    />
                                ) : (
                                    <Typography
                                        variant="body2"
                                        sx={{
                                            whiteSpace: 'pre-wrap',
                                            wordBreak: 'break-word',
                                            minHeight: 60
                                        }}
                                    >
                                        {note.content || 'Двойной клик для редактирования'}
                                    </Typography>
                                )}

                                {/* Actions */}
                                <Box display="flex" justifyContent="flex-end" gap={0.5} mt={1}>
                                    {editingId === note.id ? (
                                        <Tooltip title="Закрыть">
                                            <IconButton
                                                size="small"
                                                onClick={() => setEditingId(null)}
                                                sx={{ color: 'rgba(0,0,0,0.6)' }}
                                            >
                                                <SaveIcon fontSize="small" />
                                            </IconButton>
                                        </Tooltip>
                                    ) : (
                                        <Tooltip title="Редактировать">
                                            <IconButton
                                                size="small"
                                                onClick={() => setEditingId(note.id)}
                                                sx={{ color: 'rgba(0,0,0,0.6)' }}
                                            >
                                                <EditIcon fontSize="small" />
                                            </IconButton>
                                        </Tooltip>
                                    )}

                                    <Tooltip title="Изменить цвет">
                                        <IconButton
                                            size="small"
                                            onClick={(e) => setColorMenuAnchor({ el: e.currentTarget, noteId: note.id })}
                                            sx={{ color: 'rgba(0,0,0,0.6)' }}
                                        >
                                            <ColorLensIcon fontSize="small" />
                                        </IconButton>
                                    </Tooltip>

                                    <Tooltip title="Удалить">
                                        <IconButton
                                            size="small"
                                            onClick={() => handleDelete(note.id)}
                                            sx={{ color: 'error.main' }}
                                        >
                                            <DeleteIcon fontSize="small" />
                                        </IconButton>
                                    </Tooltip>
                                </Box>
                            </Paper>
                        </motion.div>
                    ))}
                </AnimatePresence>
            </Box>

            {/* Empty State */}
            {notes.length === 0 && (
                <Box
                    display="flex"
                    flexDirection="column"
                    alignItems="center"
                    justifyContent="center"
                    flex={1}
                    gap={2}
                >
                    <Typography variant="h6" color="textSecondary">
                        אין הערות עדיין
                    </Typography>
                    <Typography variant="body2" color="textSecondary">
                        לחץ על הכפתור + כדי ליצור הערה חדשה
                    </Typography>
                </Box>
            )}

            {/* Color Picker Menu */}
            <Menu
                anchorEl={colorMenuAnchor?.el}
                open={Boolean(colorMenuAnchor)}
                onClose={() => setColorMenuAnchor(null)}
                TransitionComponent={Fade}
            >
                {COLOR_PALETTE.map((color) => (
                    <MenuItem
                        key={color.value}
                        onClick={() => colorMenuAnchor && handleColorChange(colorMenuAnchor.noteId, color.value)}
                        sx={{ gap: 2 }}
                    >
                        <Box
                            sx={{
                                width: 24,
                                height: 24,
                                borderRadius: 1,
                                bgcolor: color.value,
                                border: '1px solid rgba(0,0,0,0.2)'
                            }}
                        />
                        <Typography>{color.name}</Typography>
                    </MenuItem>
                ))}
            </Menu>
        </Box>
    );
};
