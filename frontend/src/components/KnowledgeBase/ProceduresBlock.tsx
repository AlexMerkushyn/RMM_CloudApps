/**
 * «נהלי החברה» on top of a company's knowledge base (owner's request 2026-10-09; backend routers/knowledge.py
 * MAX_PROCEDURES / guard_procedure): one or two procedure articles, always in sight right under «מאמר חדש», in their
 * own amber card. Everyone with the KB reads them; only portfolio.procedures sets / changes / removes them.
 * Hidden entirely when the company has none and the user cannot add one — the sidebar stays as light as before.
 */
import React, { useState } from 'react';
import { Box, Button, ListItemIcon, ListItemText, Menu, MenuItem, Tooltip, Typography } from '@mui/material';
import { Add as AddIcon, NoteAdd as NewIcon, Policy as ProcedureIcon, PlaylistAddCheck as MarkIcon } from '@mui/icons-material';
import type { KnowledgeArticle } from '../../api/client';
import { MAX_PROCEDURES, PROCEDURE_COLOR } from './procedures';
const fmt = (v?: string) => (v ? new Date(v).toLocaleDateString('he-IL') : '');

interface Props {
    procedures: KnowledgeArticle[];
    selectedId: string | null;
    canManage: boolean;
    onOpen: (a: KnowledgeArticle) => void;
    onCreate: () => void;          // a new article that is a procedure
    onMarkExisting: () => void;    // choose an existing article
}

export const ProceduresBlock: React.FC<Props> = ({ procedures, selectedId, canManage, onOpen, onCreate, onMarkExisting }) => {
    const [menu, setMenu] = useState<HTMLElement | null>(null);
    if (!procedures.length && !canManage) return null;
    const room = procedures.length < MAX_PROCEDURES;
    return (
        <Box data-testid="kb-procedures" sx={{
            mt: 1.25, borderRadius: 2, overflow: 'hidden', border: 1, borderColor: 'rgba(249,168,37,.45)',
            bgcolor: 'rgba(249,168,37,.08)', borderInlineStart: `4px solid ${PROCEDURE_COLOR}`,
        }}>
            <Tooltip title="נהלים מחייבים של החברה — לקרוא לפני עבודה אצל הלקוח" placement="top">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, px: 1.25, pt: 0.75, pb: procedures.length ? 0.25 : 0.75 }}>
                    <ProcedureIcon sx={{ fontSize: 18, color: PROCEDURE_COLOR }} />
                    <Typography variant="caption" fontWeight={800} sx={{ letterSpacing: '.02em', flex: 1 }}>נהלי החברה</Typography>
                    {canManage && room && (
                        <Button size="small" startIcon={<AddIcon sx={{ fontSize: '16px !important' }} />} onClick={e => setMenu(e.currentTarget)}
                            sx={{ minWidth: 0, py: 0, px: 0.75, fontSize: 12 }} data-testid="kb-procedure-add">הוספה</Button>
                    )}
                </Box>
            </Tooltip>
            {procedures.map(p => {
                const sel = p.id === selectedId;
                return (
                    <Box key={p.id} role="button" tabIndex={0} onClick={() => onOpen(p)} onKeyDown={e => { if (e.key === 'Enter') onOpen(p); }}
                        data-testid="kb-procedure" sx={{
                            mx: 0.75, mb: 0.75, px: 1, py: 0.75, borderRadius: 1.5, cursor: 'pointer',
                            bgcolor: sel ? 'rgba(249,168,37,.28)' : 'background.paper', boxShadow: sel ? 'none' : '0 1px 2px rgba(0,0,0,.06)',
                            '&:hover': { bgcolor: 'rgba(249,168,37,.18)' }, outline: 'none', '&:focus-visible': { boxShadow: `0 0 0 2px ${PROCEDURE_COLOR}` },
                        }}>
                        <Typography variant="body2" fontWeight={sel ? 700 : 600} sx={{ lineHeight: 1.35, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{p.title}</Typography>
                        <Typography variant="caption" color="text.secondary">עודכן {fmt(p.updated_at || p.created_at)}</Typography>
                    </Box>
                );
            })}
            {!procedures.length && (
                <Typography variant="caption" color="text.secondary" component="div" sx={{ px: 1.25, pb: 1 }}>
                    עוד לא נקבעו נהלים לחברה. אפשר לקבוע עד {MAX_PROCEDURES} מאמרים — הם יופיעו כאן לכל מי שפותח את המאגר.
                </Typography>
            )}
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
                <MenuItem onClick={() => { setMenu(null); onCreate(); }} data-testid="kb-procedure-new">
                    <ListItemIcon><NewIcon fontSize="small" /></ListItemIcon><ListItemText primary="נוהל חדש" secondary="מאמר חדש שיהיה נוהל של החברה" />
                </MenuItem>
                <MenuItem onClick={() => { setMenu(null); onMarkExisting(); }} data-testid="kb-procedure-mark">
                    <ListItemIcon><MarkIcon fontSize="small" /></ListItemIcon><ListItemText primary="מאמר קיים" secondary="לבחור מאמר מהמאגר ולקבוע אותו כנוהל" />
                </MenuItem>
            </Menu>
        </Box>
    );
};
