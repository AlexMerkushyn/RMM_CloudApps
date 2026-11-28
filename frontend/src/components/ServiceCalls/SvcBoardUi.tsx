/**
 * The small parts of the boards page («Service Calls Boards» handoff §12, owner 2026-11-24): the segmented control of the four boards,
 * the avatars, the grey / amber / green pills, the pick box that becomes the visit's number, a kanban column and the selection strip.
 */
import React from 'react';
import { Box, Button, ButtonBase, Typography } from '@mui/material';
import { BOARD, avatarBg, initial } from './svcBoards';
import { SVC } from './svcStyle';

/** the four boards as one segmented control; the name of each tab is its label (the count is beside it) */
export const BoardSeg: React.FC<{ tabs: { key: string; label: string; count?: number }[]; value: string; onChange: (k: string) => void; testid?: string; prefix?: string }> = (
    { tabs, value, onChange, testid = 'svc-board-seg', prefix = 'svc-board-tab' }) => (
    <Box role="tablist" sx={{ display: 'inline-flex', gap: 0.5, p: 0.5, borderRadius: '10px', bgcolor: BOARD.segBg, flexShrink: 0, maxWidth: '100%', overflowX: 'auto' }} data-testid={testid}>
        {tabs.map(t => {
            const on = t.key === value;
            return (
                <ButtonBase key={t.key} role="tab" aria-selected={on} aria-label={t.label} onClick={() => onChange(t.key)} data-testid={`${prefix}-${t.key}`}
                    sx={{ height: 34, px: 1.5, gap: 0.75, borderRadius: '8px', fontSize: 14, whiteSpace: 'nowrap', color: on ? BOARD.ink : BOARD.sub, fontWeight: on ? 600 : 400,
                        bgcolor: on ? '#fff' : 'transparent', boxShadow: on ? '0 1px 3px rgba(13,31,53,0.12)' : 'none', '&:hover': { color: BOARD.ink } }}>
                    {t.label}
                    {t.count !== undefined && <Box component="span" sx={{ fontSize: 12.5, color: SVC.hint, fontWeight: 400 }}>{t.count}</Box>}
                </ButtonBase>
            );
        })}
    </Box>
);

export const Avatar: React.FC<{ name: string; size?: number }> = ({ name, size = 22 }) => (
    <Box component="span" sx={{ width: size, height: size, borderRadius: '50%', bgcolor: avatarBg(name), color: '#fff', fontSize: size * 0.5, fontWeight: 600, flexShrink: 0,
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}>{initial(name)}</Box>
);

const TONE = {
    grey: { bg: BOARD.pillBg, fg: BOARD.sub }, amber: { bg: '#FFF8E1', fg: '#8A5A00' }, green: { bg: '#E3F8EC', fg: '#00733A' },
    navy: { bg: '#E8EDF4', fg: BOARD.navy }, red: { bg: '#FFEBEE', fg: '#C62828' }, blue: { bg: '#E1F5FE', fg: '#0277BD' },
};
export const Pill: React.FC<{ tone?: keyof typeof TONE; children: React.ReactNode; testid?: string }> = ({ tone = 'grey', children, testid }) => (
    <Box component="span" data-testid={testid} sx={{ height: 20, px: 0.875, borderRadius: '10px', bgcolor: TONE[tone].bg, color: TONE[tone].fg, fontSize: 12, display: 'inline-flex', alignItems: 'center', whiteSpace: 'nowrap', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis' }}>{children}</Box>
);

/** the 24px pick box of a waiting visit — once picked, it shows its place in the trip (1, 2, 3…); a real checkbox under it */
export const PickBox: React.FC<{ n: number; onToggle: () => void; label: string }> = ({ n, onToggle, label }) => (
    <Box onClick={e => e.stopPropagation()} sx={{ position: 'relative', width: 24, height: 24, flexShrink: 0, mt: 0.25 }}>
        <Box sx={{ width: 24, height: 24, borderRadius: n ? '50%' : '6px', border: n ? 0 : '1.5px solid #B0BEC5', bgcolor: n ? BOARD.current : '#fff', color: '#fff',
            fontSize: 12.5, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{n || ''}</Box>
        <input type="checkbox" checked={n > 0} onChange={onToggle} aria-label={label}
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', margin: 0, opacity: 0, cursor: 'pointer' }} />
    </Box>
);

/** a kanban column: a coloured dot, the title, the count (and the sum), its cards scroll on their own; empty — a dashed «ריק» */
export const Column: React.FC<{ title: string; dot?: string; count: number; extra?: string; children: React.ReactNode; testid?: string }> = ({ title, dot, count, extra, children, testid }) => (
    <Box data-testid={testid} sx={{ bgcolor: BOARD.colBg, borderRadius: '12px', display: 'flex', flexDirection: 'column', minHeight: 0, minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, px: 1.5, pt: 1.25, pb: 1, flexShrink: 0 }}>
            {dot && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: dot }} />}
            <Typography sx={{ fontSize: 14, fontWeight: 600 }}>{title}</Typography>
            <Typography sx={{ fontSize: 12.5, color: SVC.hint }}>{count}</Typography>
            <Box sx={{ flex: 1 }} />
            {extra && <Typography sx={{ fontSize: 13, fontWeight: 600, color: BOARD.navy }}>{extra}</Typography>}
        </Box>
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', px: 1, pb: 1, display: 'flex', flexDirection: 'column', gap: 1 }}>
            {count === 0 && <Box sx={{ border: '1px dashed #CFD8DC', borderRadius: '10px', py: 1.5, textAlign: 'center', color: SVC.hint, fontSize: 13 }}>ריק</Box>}
            {children}
        </Box>
    </Box>
);

/** the white card of a column — selected (its panel is open) blue, late red */
export const BoardCard: React.FC<{ onOpen: () => void; open?: boolean; late?: boolean; testid: string; children: React.ReactNode }> = ({ onOpen, open, late, testid, children }) => (
    <Box onClick={onOpen} data-testid={testid}
        sx={{ bgcolor: '#fff', borderRadius: '10px', p: 1.25, display: 'flex', flexDirection: 'column', gap: 0.5, cursor: 'pointer', flexShrink: 0,
            border: open ? `1.5px solid ${BOARD.current}` : `1px solid ${late ? BOARD.lateBorder : SVC.border}`, boxShadow: open ? '0 2px 10px rgba(0,168,232,.18)' : SVC.shadow,
            '&:hover': { borderColor: open ? BOARD.current : late ? '#E57373' : '#B3E5FC' } }}>
        {children}
    </Box>
);

/** «N נבחרו» · «החזרה לתור» · what happens · «ביטול בחירה» */
export const BulkStrip: React.FC<{ n: number; kind: string; text: string; onBack: () => void; onClear: () => void }> = ({ n, kind, text, onBack, onClear }) => (n ? (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', px: 1.5, py: 0.75, borderRadius: '10px', bgcolor: SVC.sky, border: 1, borderColor: '#B3E5FC', flexShrink: 0 }} data-testid="svc-bulk-strip">
        <Typography sx={{ fontSize: 13.5, fontWeight: 600, color: '#0277BD' }}>{n} נבחרו</Typography>
        <Button size="small" variant="contained" onClick={onBack} data-testid={`svc-back-selected-${kind}`}>החזרה לתור</Button>
        <Typography sx={{ fontSize: 12.5, color: BOARD.sub, flex: 1, minWidth: 160 }}>{text}</Typography>
        <Button size="small" color="inherit" onClick={onClear}>ביטול בחירה</Button>
    </Box>
) : null);

/** «הערות» of a record on a board card / row (owner 2026-11-25) — one line, the whole text in the side panel */
export const NoteLine: React.FC<{ text?: string | null }> = ({ text }) => (text ? (
    <Typography noWrap title={text} data-testid="svc-board-notes" sx={{ fontSize: 12.5, color: '#8A5A00', minWidth: 0 }}>הערות: {text}</Typography>
) : null);
