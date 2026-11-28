/**
 * «משימות» → «לוח» (owner 2026-11-28, 2nd round; redesigned in the 3rd round to look like the module's other boards — the columns and
 * cards of «יציאות, מעבדה והצעות»): the open tasks of the chosen tab in three columns — the board's `status` (names from the module's
 * settings: «חדשה» / «בעבודה» / «ממתינה» by default). A card is dragged to another column (or moved with its ⋮ menu — for the keyboard /
 * touch); only who may act on the task can move it (`can`). A card opens the task's window; its ticket number — the ticket's side panel;
 * its avatar — whose it is (two clicks). A sub-task's card says whose part it is; a main task shows how many of its sub-tasks are done.
 */
import React, { useState } from 'react';
import { Box, IconButton, Menu, MenuItem, Tooltip, Typography } from '@mui/material';
import {
    MoreVert as MoreIcon, PriorityHigh as HighIcon, ChecklistRtl as CheckIcon, SubdirectoryArrowLeft as SubIcon, ScheduleOutlined as ScheduleIcon,
} from '@mui/icons-material';
import type { SvcTask, SvcTaskStatus } from '../../types/serviceCalls';
import { DocLink } from './SvcDocLink';
import { Column, Pill } from './SvcBoardUi';
import { AssigneeButton, MiniProgress, ReminderPill } from './SvcTaskUi';
import { BOARD } from './svcBoards';
import { STATUS_DOT, STATUS_ORDER, kindTone, showKind, when } from './svcTasks';
import { SVC } from './svcStyle';

const Card: React.FC<{ k: SvcTask; statuses: Record<SvcTaskStatus, string>; onMove: (id: number, s: SvcTaskStatus) => void; onOpen: (id: number) => void;
    onOpenTicket?: (docno: string) => void; onChanged: (k: SvcTask) => void; selected: boolean }> = ({ k, statuses, onMove, onOpen, onOpenTicket, onChanged, selected }) => {
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    const kids = k.children || [];
    const kidsDone = kids.filter(c => c.done_at).length;
    return (
        <Box draggable={k.can} data-testid="svc-board-card" data-id={k.id} role="button" tabIndex={0} aria-label={k.title}
            onClick={() => onOpen(k.id)} onKeyDown={e => { if (e.key === 'Enter') onOpen(k.id); }}
            onDragStart={e => { e.dataTransfer.setData('text/plain', String(k.id)); e.dataTransfer.effectAllowed = 'move'; }}
            sx={{ bgcolor: '#fff', borderRadius: '10px', p: 1.25, display: 'flex', flexDirection: 'column', gap: 0.625, cursor: k.can ? 'grab' : 'pointer', flexShrink: 0,
                border: selected ? `1.5px solid ${BOARD.current}` : `1px solid ${k.late ? BOARD.lateBorder : SVC.border}`,
                borderInlineStart: `3px solid ${k.priority === 'high' ? SVC.bad : k.late ? BOARD.lateBorder : SVC.border}`,
                boxShadow: selected ? '0 2px 10px rgba(0,168,232,.18)' : SVC.shadow, '&:hover': { borderColor: '#B3E5FC' }, '&:active': { cursor: k.can ? 'grabbing' : 'pointer' } }}>
            {k.parent && <Typography noWrap sx={{ fontSize: 11.5, color: SVC.hint, display: 'flex', alignItems: 'center', gap: 0.375 }} data-testid="svc-board-parent">
                <SubIcon sx={{ fontSize: 13, transform: 'scaleX(-1)' }} />חלק מ«{k.parent.title}»</Typography>}
            <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'flex-start' }}>
                {k.priority === 'high' && <Tooltip title="עדיפות גבוהה"><HighIcon sx={{ fontSize: 16, color: 'error.main', mt: 0.125 }} /></Tooltip>}
                <Typography data-testid="svc-board-open" sx={{ flex: 1, fontSize: 13.5, fontWeight: 600, color: BOARD.ink, lineHeight: 1.35, overflow: 'hidden', display: '-webkit-box',
                    WebkitLineClamp: 3, WebkitBoxOrient: 'vertical' }}>{k.title}</Typography>
                {k.can && <IconButton size="small" aria-label="העברה לעמודה" onClick={e => { e.stopPropagation(); setMenu(e.currentTarget); }} sx={{ p: 0.25, mt: -0.25 }}
                    data-testid="svc-board-move"><MoreIcon fontSize="small" /></IconButton>}
            </Box>
            {(showKind(k.kind) || !!k.checklist?.length || kids.length > 0 || k.reminder || k.escalated_at) && <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap', alignItems: 'center' }}>
                {showKind(k.kind) && <Pill tone={kindTone(k.kind)}>{k.kind_label}</Pill>}
                {!!k.checklist?.length && <MiniProgress done={k.checklist_done} total={k.checklist.length} label="רשימת תיוג" icon={<CheckIcon sx={{ fontSize: 13 }} />} />}
                {kids.length > 0 && <MiniProgress done={kidsDone} total={kids.length} label="תת-משימות" icon={<SubIcon sx={{ fontSize: 13 }} />} />}
                {k.reminder && <ReminderPill r={k.reminder} />}
                {k.escalated_at && <Pill tone="red">הוסלמה</Pill>}
            </Box>}
            {(k.ticket || k.company) && <Typography noWrap component="div" sx={{ fontSize: 12, color: SVC.hint }} onClick={e => e.stopPropagation()}>
                {k.ticket && <>{onOpenTicket ? <DocLink docno={k.ticket.docno} onOpen={onOpenTicket} /> : <bdi dir="ltr">{k.ticket.docno}</bdi>}{(k.company || k.ticket.company) ? ' · ' : ''}</>}
                {k.company || k.ticket?.company || ''}
            </Typography>}
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mt: 0.125 }}>
                <AssigneeButton k={k} can={k.can} onChanged={onChanged} />
                <Box sx={{ flex: 1 }} />
                {k.due_at && <Typography sx={{ fontSize: 12, color: k.late ? 'error.main' : BOARD.sub, fontWeight: k.late ? 600 : 400, display: 'inline-flex', alignItems: 'center', gap: 0.25,
                    whiteSpace: 'nowrap' }}><ScheduleIcon sx={{ fontSize: 13 }} />{when(k.due_at)}</Typography>}
            </Box>
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)} onClick={e => e.stopPropagation()}>
                {STATUS_ORDER.filter(s => s !== k.status).map(s => <MenuItem key={s} onClick={() => { setMenu(null); onMove(k.id, s); }} data-testid={`svc-board-to-${s}`}>
                    <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: STATUS_DOT[s], marginInlineEnd: '8px' }} />אל «{statuses[s]}»</MenuItem>)}
            </Menu>
        </Box>
    );
};

export const TaskBoard: React.FC<{ items: SvcTask[]; statuses: Record<SvcTaskStatus, string>; onMove: (id: number, s: SvcTaskStatus) => void;
    onOpen: (id: number) => void; onOpenTicket?: (docno: string) => void; onChanged: (k: SvcTask) => void; selected?: number | null }> = (
    { items, statuses, onMove, onOpen, onOpenTicket, onChanged, selected }) => {
    const [over, setOver] = useState<SvcTaskStatus | ''>('');
    const open = items.filter(k => !k.done_at);
    return (
        <Box sx={{ display: 'grid', gap: 1.5, p: 1.5, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(220px, 1fr))' }, gridTemplateRows: { md: 'minmax(0, 1fr)' },
            height: { md: 'calc(100vh - 360px)' }, minHeight: { md: 440 } }} data-testid="svc-task-board">
            {STATUS_ORDER.map(s => {
                const col = open.filter(k => (k.status || 'new') === s);
                return (
                    <Box key={s} sx={{ minHeight: 0, display: 'grid', gridTemplateRows: 'minmax(0, 1fr)', borderRadius: '12px', outline: over === s ? `2px dashed ${STATUS_DOT[s]}` : 'none', outlineOffset: 2 }}
                        onDragOver={e => { e.preventDefault(); setOver(s); }} onDragLeave={() => setOver('')}
                        onDrop={e => {
                            e.preventDefault();
                            setOver('');
                            const id = Number(e.dataTransfer.getData('text/plain'));
                            const k = open.find(x => x.id === id);
                            if (k && k.can && k.status !== s) onMove(id, s);
                        }}>
                        <Column title={statuses[s]} dot={STATUS_DOT[s]} count={col.length} testid={`svc-board-col-${s}`}>
                            {col.map(k => <Card key={k.id} k={k} statuses={statuses} onMove={onMove} onOpen={onOpen} onOpenTicket={onOpenTicket} onChanged={onChanged} selected={k.id === selected} />)}
                        </Column>
                    </Box>
                );
            })}
        </Box>
    );
};
