/**
 * «לוח הערות» of a company (on «דף הבית», backend routers/company_notes.py).
 * Edits are saved automatically: changes of one note are merged and sent 600 ms after the last key press, and whatever is
 * still pending is sent when the note is closed or the page is left. Without portfolio.notes:write the board is read-only.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Box, Button, CircularProgress, Fade, IconButton, Menu, MenuItem, Paper, TextField, Tooltip, Typography } from '@mui/material';
import { Add as AddIcon, Check as DoneIcon, ColorLens as ColorLensIcon, Delete as DeleteIcon, Edit as EditIcon } from '@mui/icons-material';
import { AnimatePresence, motion } from 'framer-motion';
import { useSnackbar } from 'notistack';
import { api, type CompanyNote, type NoteUpdate } from '../api/client';
import { apiErrorText } from '../utils/passwords';
import { colors } from '../theme/colors';

interface Props { companyId: string; canWrite?: boolean }

// three colors, the site's own green / yellow / red (theme/colors.ts, light tones so the text stays readable) —
// the same as everywhere on the portal (owner's rule 2026-10-09; backend routers/company_notes.NOTE_COLORS)
const COLOR_PALETTE = [
    { name: 'ירוק', value: colors.success.light }, { name: 'צהוב', value: colors.warning.light }, { name: 'אדום', value: colors.error.light },
];

const when = (v?: string) => (v ? new Date(v.endsWith('Z') || v.includes('+') ? v : `${v}Z`).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

export const NotesBoard: React.FC<Props> = ({ companyId, canWrite = false }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [notes, setNotes] = useState<CompanyNote[]>([]);
    const [loading, setLoading] = useState(true);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [confirmId, setConfirmId] = useState<string | null>(null);
    const [colorMenu, setColorMenu] = useState<{ el: HTMLElement; noteId: string } | null>(null);
    const pending = useRef<Record<string, NoteUpdate>>({});
    const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

    useEffect(() => {
        api.getNotes(companyId).then(setNotes).catch(e => enqueueSnackbar(apiErrorText(e, 'טעינת ההערות נכשלה'), { variant: 'error' })).finally(() => setLoading(false));
    }, [companyId, enqueueSnackbar]);

    const flush = useCallback((noteId: string) => {
        clearTimeout(timers.current[noteId]);
        delete timers.current[noteId];
        const data = pending.current[noteId];
        delete pending.current[noteId];
        if (!data) return;
        api.updateNote(companyId, noteId, data).catch(e => enqueueSnackbar(apiErrorText(e, 'שמירת ההערה נכשלה'), { variant: 'error' }));
    }, [companyId, enqueueSnackbar]);

    // leaving the page / switching company sends what is still waiting
    useEffect(() => () => { Object.keys(pending.current).forEach(flush); }, [flush]);

    const handleUpdate = (noteId: string, field: 'title' | 'content', value: string) => {
        setNotes(prev => prev.map(n => (n.id === noteId ? { ...n, [field]: value } : n)));
        pending.current[noteId] = { ...pending.current[noteId], [field]: value };
        clearTimeout(timers.current[noteId]);
        timers.current[noteId] = setTimeout(() => flush(noteId), 600);
    };

    const close = (noteId: string) => { flush(noteId); setEditingId(null); };

    const handleCreate = async () => {
        try {
            const n = await api.createNote(companyId, { title: '', content: '', color: colors.warning.light });
            setNotes(prev => [n, ...prev]);
            if (editingId) flush(editingId);
            setEditingId(n.id);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'יצירת ההערה נכשלה'), { variant: 'error' }); }
    };

    const handleColor = async (noteId: string, color: string) => {
        setColorMenu(null);
        try {
            await api.updateNote(companyId, noteId, { color });
            setNotes(prev => prev.map(n => (n.id === noteId ? { ...n, color } : n)));
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שינוי הצבע נכשל'), { variant: 'error' }); }
    };

    const handleDelete = async (noteId: string) => {
        setConfirmId(null);
        clearTimeout(timers.current[noteId]);
        delete pending.current[noteId];
        try {
            await api.deleteNote(companyId, noteId);
            setNotes(prev => prev.filter(n => n.id !== noteId));
            if (editingId === noteId) setEditingId(null);
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'המחיקה נכשלה'), { variant: 'error' }); }
    };

    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, bgcolor: 'rgba(0,0,0,0.015)' }} data-testid="notes-board">
            <Box display="flex" alignItems="center" justifyContent="space-between" mb={1.5}>
                <Typography variant="subtitle1" fontWeight={700} color="primary">לוח הערות{notes.length ? ` (${notes.length})` : ''}</Typography>
                {canWrite && <Button size="small" variant="contained" startIcon={<AddIcon />} onClick={handleCreate} data-testid="note-add">הערה חדשה</Button>}
            </Box>
            {loading ? <Box textAlign="center" py={4}><CircularProgress size={28} /></Box> : notes.length === 0 ? (
                <Box textAlign="center" py={3}>
                    <Typography color="text.secondary">אין הערות עדיין</Typography>
                    {canWrite && <Typography variant="body2" color="text.secondary">«הערה חדשה» — לדברים שחשוב לזכור על החברה</Typography>}
                </Box>
            ) : (
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', md: 'repeat(3, 1fr)', lg: 'repeat(4, 1fr)' }, gap: 2, alignItems: 'start' }}>
                    <AnimatePresence>
                        {notes.map(note => {
                            const editing = editingId === note.id;
                            return (
                                <motion.div key={note.id} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.9 }} transition={{ duration: 0.15 }}>
                                    <Paper elevation={editing ? 6 : 1} data-testid="note"
                                        sx={{ p: 2, bgcolor: note.color, borderRadius: 2, border: editing ? '2px solid' : '1px solid', borderColor: editing ? 'primary.main' : 'rgba(0,0,0,0.08)',
                                            color: 'rgba(0,0,0,0.87)', transition: 'box-shadow .2s', '&:hover': editing ? undefined : { boxShadow: 4 } }}
                                        onDoubleClick={() => canWrite && !editing && setEditingId(note.id)}>
                                        {editing ? (
                                            <>
                                                <TextField fullWidth variant="standard" placeholder="כותרת…" value={note.title} autoFocus inputProps={{ maxLength: 200 }}
                                                    onChange={e => handleUpdate(note.id, 'title', e.target.value)} sx={{ mb: 1, '& .MuiInput-root': { fontWeight: 700 } }} />
                                                <TextField fullWidth multiline minRows={4} variant="standard" placeholder="תוכן ההערה…" value={note.content}
                                                    onChange={e => handleUpdate(note.id, 'content', e.target.value)} />
                                            </>
                                        ) : (
                                            <>
                                                {note.title && <Typography variant="subtitle2" fontWeight={700} gutterBottom sx={{ wordBreak: 'break-word' }}>{note.title}</Typography>}
                                                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', minHeight: 40, opacity: note.content ? 1 : 0.6 }}>
                                                    {note.content || (canWrite ? 'לחיצה כפולה לעריכה' : '')}
                                                </Typography>
                                            </>
                                        )}
                                        <Box display="flex" alignItems="center" gap={0.25} mt={1}>
                                            <Typography variant="caption" sx={{ flex: 1, opacity: 0.6 }}>{when(note.updated_at || note.created_at)}</Typography>
                                            {canWrite && (confirmId === note.id ? (
                                                <>
                                                    <Button size="small" color="error" onClick={() => handleDelete(note.id)}>מחיקה</Button>
                                                    <Button size="small" sx={{ color: 'rgba(0,0,0,0.6)' }} onClick={() => setConfirmId(null)}>ביטול</Button>
                                                </>
                                            ) : (
                                                <>
                                                    {editing
                                                        ? <Tooltip title="סיום עריכה"><IconButton size="small" onClick={() => close(note.id)} sx={{ color: 'rgba(0,0,0,0.6)' }} aria-label="סיום עריכה"><DoneIcon fontSize="small" /></IconButton></Tooltip>
                                                        : <Tooltip title="עריכה"><IconButton size="small" onClick={() => { if (editingId) flush(editingId); setEditingId(note.id); }} sx={{ color: 'rgba(0,0,0,0.6)' }} aria-label="עריכה"><EditIcon fontSize="small" /></IconButton></Tooltip>}
                                                    <Tooltip title="צבע"><IconButton size="small" onClick={e => setColorMenu({ el: e.currentTarget, noteId: note.id })} sx={{ color: 'rgba(0,0,0,0.6)' }} aria-label="צבע"><ColorLensIcon fontSize="small" /></IconButton></Tooltip>
                                                    <Tooltip title="מחיקה"><IconButton size="small" onClick={() => setConfirmId(note.id)} sx={{ color: 'error.main' }} aria-label="מחיקה"><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                                                </>
                                            ))}
                                        </Box>
                                    </Paper>
                                </motion.div>
                            );
                        })}
                    </AnimatePresence>
                </Box>
            )}
            <Menu anchorEl={colorMenu?.el} open={!!colorMenu} onClose={() => setColorMenu(null)} TransitionComponent={Fade}>
                {COLOR_PALETTE.map(c => (
                    <MenuItem key={c.value} selected={notes.find(n => n.id === colorMenu?.noteId)?.color?.toLowerCase() === c.value.toLowerCase()}
                        onClick={() => colorMenu && handleColor(colorMenu.noteId, c.value)} sx={{ gap: 1.5 }} data-testid={`note-color-${c.name}`}>
                        <Box sx={{ width: 22, height: 22, borderRadius: 1, bgcolor: c.value, border: '1px solid rgba(0,0,0,0.2)' }} />
                        <Typography variant="body2">{c.name}</Typography>
                    </MenuItem>
                ))}
            </Menu>
        </Paper>
    );
};
