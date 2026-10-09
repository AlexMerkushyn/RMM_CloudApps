/**
 * «אישורי קריאה» — every general article that asks users to read, understand and approve it, with its progress, the
 * open questions and the due date (backend GET /kms/confirmation-requests). For users with «בקשת אישור קריאה».
 */
import React, { useEffect, useState } from 'react';
import { Box, Chip, CircularProgress, LinearProgress, Paper, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { KIND_LABEL, type KmsConfirmRequestRow } from '../../types/kms';
import { apiErrorText } from '../../utils/passwords';

export function KmsConfirmTracker({ onOpen }: { onOpen: (id: string) => void }) {
    const { enqueueSnackbar } = useSnackbar();
    const [mine, setMine] = useState(true);
    const [rows, setRows] = useState<KmsConfirmRequestRow[] | null>(null);
    useEffect(() => {
        api.getKmsConfirmationRequests(mine).then(setRows).catch(e => { enqueueSnackbar(apiErrorText(e, 'שגיאה'), { variant: 'error' }); setRows([]); });
    }, [mine, enqueueSnackbar]);
    if (!rows) return <Box textAlign="center" py={6}><CircularProgress /></Box>;
    const open = rows.filter(r => r.confirmed < r.total);
    return (
        <Box sx={{ display: 'grid', gap: 1.5 }} data-testid="kms-tracker">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
                    מאמרים שביקשו לקרוא ולאשר: {rows.length} · עוד לא הושלמו {open.length}{rows.some(r => r.overdue) ? ` · באיחור ${rows.filter(r => r.overdue).length}` : ''}.
                    מאמר חדש עם בקשת אישור — באזור «כללי», בעורך: «בקשת אישור: לקרוא, להבין ולאשר».
                </Typography>
                <ToggleButtonGroup size="small" exclusive value={mine ? 'mine' : 'all'} onChange={(_, v) => v && setMine(v === 'mine')}>
                    <ToggleButton value="mine">שלי</ToggleButton><ToggleButton value="all">הכול</ToggleButton>
                </ToggleButtonGroup>
            </Box>
            {!rows.length && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', borderRadius: 2 }}><Typography color="text.secondary">אין בקשות</Typography></Paper>}
            {rows.map(r => {
                const pct = r.total ? (r.confirmed / r.total) * 100 : 0;
                return (
                    <Paper key={r.id} variant="outlined" role="button" tabIndex={0} onClick={() => onOpen(r.id)} onKeyDown={e => { if (e.key === 'Enter') onOpen(r.id); }}
                        sx={{ p: 1.5, borderRadius: 2, cursor: 'pointer', '&:hover': { boxShadow: 3 }, borderInlineStart: 4, borderInlineStartColor: r.overdue ? 'error.main' : pct === 100 ? 'success.main' : 'warning.main' }}
                        data-testid="kms-tracker-row">
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                            <Typography fontWeight={700} sx={{ flex: 1, minWidth: 200 }}>{r.title}</Typography>
                            <Chip size="small" variant="outlined" label={KIND_LABEL[r.kind]} />
                            {r.confirm_due_at && <Chip size="small" color={r.overdue ? 'error' : 'default'} label={`עד ${new Date(r.confirm_due_at).toLocaleDateString('he-IL')}${r.overdue ? ' · באיחור' : ''}`} />}
                            {r.questions > 0 && <Chip size="small" color="warning" label={`${r.questions} שאלות`} />}
                        </Box>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mt: 1 }}>
                            <LinearProgress variant="determinate" value={pct} color={pct === 100 ? 'success' : r.overdue ? 'error' : 'primary'} sx={{ flex: 1, height: 8, borderRadius: 4 }} />
                            <Typography variant="body2" sx={{ minWidth: 110 }}>אישרו {r.confirmed}/{r.total}{r.pending ? ` · ממתינים ${r.pending}` : ''}</Typography>
                        </Box>
                        <Typography variant="caption" color="text.secondary">{r.requested_by_name ? `ביקש/ה: ${r.requested_by_name}` : ''}{r.created_by_name && r.created_by_name !== r.requested_by_name ? ` · נכתב ע״י ${r.created_by_name}` : ''}</Typography>
                    </Paper>
                );
            })}
        </Box>
    );
}
