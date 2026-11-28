/**
 * «משימות» → «לוח» (owner 2026-11-28, 2nd round): the open tasks of the chosen tab in three columns — the board's `status` (names from the
 * module's settings: «חדשה» / «בעבודה» / «ממתינה» by default). A card is dragged to another column (or moved with its ⋮ menu — for the
 * keyboard / touch); only who may act on the task can move it (`can`). A card's title opens the task's window; a ticket number the
 * ticket's side panel. Nothing else changes when a task moves — the column is the portal's own.
 */
import React, { useState } from 'react';
import { Box, Chip, IconButton, Menu, MenuItem, Paper, Tooltip, Typography } from '@mui/material';
import { MoreVert as MoreIcon, PriorityHigh as HighIcon, ChecklistRtl as CheckIcon } from '@mui/icons-material';
import type { SvcTask, SvcTaskStatus } from '../../types/serviceCalls';
import { DocLink, TextLink } from './SvcDocLink';
import { SVC } from './svcStyle';

const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
const ORDER: SvcTaskStatus[] = ['new', 'doing', 'waiting'];
const TONE: Record<SvcTaskStatus, string> = { new: '#1565C0', doing: '#EF6C00', waiting: '#8D6E63' };

const Card: React.FC<{ k: SvcTask; statuses: Record<SvcTaskStatus, string>; onMove: (id: number, s: SvcTaskStatus) => void; onOpen: (id: number) => void;
    onOpenTicket?: (docno: string) => void }> = ({ k, statuses, onMove, onOpen, onOpenTicket }) => {
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    return (
        <Paper variant="outlined" draggable={k.can} data-testid="svc-board-card" data-id={k.id}
            onDragStart={e => { e.dataTransfer.setData('text/plain', String(k.id)); e.dataTransfer.effectAllowed = 'move'; }}
            sx={{ p: 1.25, mb: 1, borderRadius: 2, cursor: k.can ? 'grab' : 'default', borderInlineStart: `3px solid ${k.late ? '#C62828' : SVC.border}` }}>
            <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'flex-start' }}>
                {k.priority === 'high' && <Tooltip title="עדיפות גבוהה"><HighIcon sx={{ fontSize: 16, color: 'error.main', mt: 0.25 }} /></Tooltip>}
                <TextLink onClick={() => onOpen(k.id)} testid="svc-board-open" sx={{ flex: 1, textAlign: 'start', fontSize: 13.5, fontWeight: 600, color: 'text.primary' }}>{k.title}</TextLink>
                {k.can && <IconButton size="small" aria-label="העברה לעמודה" onClick={e => setMenu(e.currentTarget)} sx={{ p: 0.25 }} data-testid="svc-board-move"><MoreIcon fontSize="small" /></IconButton>}
            </Box>
            <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5, alignItems: 'center' }}>
                <Chip size="small" label={k.kind_label} variant="outlined" sx={{ height: 19, fontSize: 11 }} />
                {!!k.checklist?.length && <Chip size="small" icon={<CheckIcon sx={{ fontSize: 13 }} />} label={`${k.checklist_done}/${k.checklist.length}`} variant="outlined" sx={{ height: 19, fontSize: 11 }} />}
                {k.escalated_at && <Chip size="small" color="error" label="הוסלמה" sx={{ height: 19, fontSize: 11 }} />}
            </Box>
            <Typography component="div" sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>
                {k.ticket && <>{onOpenTicket ? <DocLink docno={k.ticket.docno} onOpen={onOpenTicket} /> : <bdi dir="ltr">{k.ticket.docno}</bdi>} · </>}
                {k.company || k.ticket?.company || ''}
                <div>{k.assignee || 'בלי אחראי'}{k.due_at && <Box component="span" sx={{ color: k.late ? 'error.main' : undefined }}> · עד {dt(k.due_at)}</Box>}</div>
            </Typography>
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
                {ORDER.filter(s => s !== k.status).map(s => <MenuItem key={s} onClick={() => { setMenu(null); onMove(k.id, s); }} data-testid={`svc-board-to-${s}`}>אל «{statuses[s]}»</MenuItem>)}
            </Menu>
        </Paper>
    );
};

export const TaskBoard: React.FC<{ items: SvcTask[]; statuses: Record<SvcTaskStatus, string>; onMove: (id: number, s: SvcTaskStatus) => void;
    onOpen: (id: number) => void; onOpenTicket?: (docno: string) => void }> = ({ items, statuses, onMove, onOpen, onOpenTicket }) => {
    const [over, setOver] = useState<SvcTaskStatus | ''>('');
    const open = items.filter(k => !k.done_at);
    return (
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' }, p: 1.5 }} data-testid="svc-task-board">
            {ORDER.map(s => {
                const col = open.filter(k => (k.status || 'new') === s);
                return (
                    <Box key={s} data-testid={`svc-board-col-${s}`}
                        onDragOver={e => { e.preventDefault(); setOver(s); }} onDragLeave={() => setOver('')}
                        onDrop={e => {
                            e.preventDefault();
                            setOver('');
                            const id = Number(e.dataTransfer.getData('text/plain'));
                            const k = open.find(x => x.id === id);
                            if (k && k.can && k.status !== s) onMove(id, s);
                        }}
                        sx={{ bgcolor: over === s ? SVC.sky : '#f8fafc', borderRadius: 2, p: 1, minHeight: 160, border: 1, borderColor: over === s ? TONE[s] : SVC.rowLine }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, px: 0.5 }}>
                            <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: TONE[s] }} />
                            <Typography sx={{ fontSize: 14, fontWeight: 700, flex: 1 }}>{statuses[s]}</Typography>
                            <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{col.length}</Typography>
                        </Box>
                        {col.map(k => <Card key={k.id} k={k} statuses={statuses} onMove={onMove} onOpen={onOpen} onOpenTicket={onOpenTicket} />)}
                        {!col.length && <Typography sx={{ fontSize: 12.5, color: 'text.secondary', textAlign: 'center', py: 2 }}>גוררים לכאן משימה</Typography>}
                    </Box>
                );
            })}
        </Box>
    );
};
