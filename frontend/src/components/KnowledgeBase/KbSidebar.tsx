/**
 * Sidebar of the company knowledge base ("מאגר מידע", pages/KnowledgeBasePage.tsx).
 *
 * - Tree of folders and articles: folders first, each level ordered by `order`; article counts per folder;
 *   the expanded folders are remembered per company (localStorage); the open article is revealed
 *   (its folders expand and it scrolls into view).
 * - Drag and drop (editors): drop before / after an item or into a folder, with a drop indicator; a folder
 *   never goes into itself (also enforced by the API). Touch uses a long press so the list still scrolls.
 * - A menu on every item (the ⋮ button or right click): new article / subfolder here, import here, rename,
 *   move to…, pin, export, copy link, delete.
 * - Pinned items are shortcuts at the top; the items stay in their folders.
 * - Search: titles, tags and folder names locally, article content through /search; results show the
 *   folder path and the matched text.
 * - Keyboard (WAI-ARIA tree, RTL): ↑/↓ move, ←/→ open / close a folder or go into / out of it,
 *   Enter opens, F2 renames, Delete deletes, Shift+F10 / the menu key opens the item menu.
 * Pure tree logic lives in kbTree.ts.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { filesFromDrop, type DroppedFile } from './kbImport';
import {
    Box, Button, CircularProgress, Collapse, Divider, IconButton, InputAdornment, ListItemIcon, ListItemText, Menu, MenuItem,
    Skeleton, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, AttachFile as AttachIcon, ChevronLeft as ChevronIcon, Close as CloseIcon, ContentCopy as CopyIcon,
    CreateNewFolder as NewFolderIcon, Delete as DeleteIcon, DescriptionOutlined as ArticleIcon, DriveFileMove as MoveIcon, Check as CheckIcon,
    DriveFileRenameOutline as RenameIcon, ExpandMore as ExpandMoreIcon, FolderOpen as FolderOpenIcon,
    FolderZip as ZipIcon, KeyboardDoubleArrowRight as HideIcon, MoreHoriz as MoreIcon, MoreVert as RowMenuIcon,
    OpenInNew as OpenIcon, Policy as ProcedureIcon, PushPin as PinIcon, Search as SearchIcon, UnfoldLess as CollapseAllIcon,
    UnfoldMore as ExpandAllIcon, UploadFile as ImportIcon,
} from '@mui/icons-material';
import {
    DndContext, DragOverlay, MeasuringStrategy, MouseSensor, pointerWithin, TouchSensor, useDraggable, useDroppable, useSensor, useSensors,
    type DragEndEvent, type DragMoveEvent, type DragStartEvent,
} from '@dnd-kit/core';
import { useSnackbar } from 'notistack';
import type { KBItemOrderUpdate, KnowledgeArticle, KnowledgeFolder } from '../../api/client';
import { FOLDER_COLORS, folderColor, type FolderColorKey } from './folderColors';
import { FolderTile } from './FolderTile';
import {
    buildIndex, dropPosition, folderPath, highlightParts, htmlToText, matches, planDrop, planMove, snippet, visibleRows,
    type DropTarget, type KbIndex, type KbItemType,
} from './kbTree';
import { KbMoveDialog } from './KbMoveDialog';

export interface KbReveal {
    id: string;
    type: KbItemType;
    /** changes on every request, so the same item can be revealed again */
    n: number;
}

export interface KbSidebarProps {
    /** remembers the expanded folders per scope (company id, KMS zone…) */
    scopeId: string;
    title?: string;
    /** full-text search in article content; the ids must be articles of this tree */
    search: (query: string) => Promise<{ id: string; content?: string | null }[]>;
    /** "copy link" in the article menu */
    articleLink?: (article: KnowledgeArticle) => string;
    /** extra items of the "⋯" menu (e.g. the KMS trash) */
    moreItems?: { key: string; label: string; icon: React.ReactNode; onClick: () => void }[];
    /** a folder row was clicked (the KMS shows the folder's article list) */
    onActivateFolder?: (folder: KnowledgeFolder) => void;
    onSetFolderColor?: (folder: KnowledgeFolder, color: FolderColorKey | null) => void;
    folders: KnowledgeFolder[];
    articles: KnowledgeArticle[];
    loading: boolean;
    selectedArticleId: string | null;
    canEdit: boolean;
    reveal?: KbReveal | null;
    onSelectArticle: (article: KnowledgeArticle) => void;
    onCreateArticle: (folderId: string | null) => void;
    onCreateFolder: (parentId: string | null) => void;
    onRenameFolder: (folder: KnowledgeFolder) => void;
    onDeleteFolder: (folder: KnowledgeFolder) => void;
    onDeleteArticle: (article: KnowledgeArticle) => void;
    onImport?: (folderId: string | null) => void;
    /** files dropped from the computer on the sidebar (into the folder under the pointer, or the top level) */
    /** files dragged in from the computer — also the files inside dropped folders, with their folder path (2026-10-21) */
    onDropFiles?: (files: DroppedFile[], folderId: string | null) => void;
    onBatchExport?: (articleIds?: string[]) => void;
    /** order / parent / pin changes (drag and drop, move, pin); the page applies them and saves */
    onReorder: (updates: KBItemOrderUpdate[], message?: string) => Promise<void>;
    /** desktop: hide the sidebar; mobile: close the drawer */
    onHide?: () => void;
    hideLabel?: string;
    /** under «מאמר חדש»: the company's procedures (ProceduresBlock) — the portfolio KB only */
    top?: React.ReactNode;
}

type Item = { type: 'folder'; item: KnowledgeFolder } | { type: 'article'; item: KnowledgeArticle };

const storageKey = (scopeId: string) => `kb.expanded.${scopeId}`;
const readExpanded = (scopeId: string): Set<string> => {
    try {
        return new Set(JSON.parse(localStorage.getItem(storageKey(scopeId)) || '[]'));
    } catch {
        return new Set();
    }
};

const INDENT = 1.75;   // theme spacing per level

const MENU_PAPER = {
    borderRadius: 3, minWidth: 240, mt: 0.5, border: 1, borderColor: 'divider',
    boxShadow: '0 12px 32px rgba(15, 23, 42, 0.14)',
    '& .MuiMenuItem-root': { borderRadius: 1.5, mx: 0.75, px: 1.25, py: 0.75, gap: 0.5, fontSize: 14 },
    '& .MuiListItemIcon-root': { minWidth: 30, color: 'text.secondary' },
    '& .MuiDivider-root': { my: 0.5 },
};

const Highlight: React.FC<{ text: string; query: string }> = ({ text, query }) => (
    <>
        {highlightParts(text, query).map((p, i) => p.match
            ? <Box key={i} component="mark" sx={{ bgcolor: 'warning.light', color: 'inherit', borderRadius: 0.5, px: 0.25 }}>{p.text}</Box>
            : <React.Fragment key={i}>{p.text}</React.Fragment>)}
    </>
);

// ─── One row of the tree ──────────────────────────────────────────────────────
interface RowProps {
    entry: Item;
    depth: number;
    selected: boolean;
    focused: boolean;
    expanded?: boolean;
    count?: number;
    canEdit: boolean;
    drop: DropTarget | null;
    dragging: boolean;
    onActivate: () => void;
    onMenu: (anchor: HTMLElement | null, pos?: { top: number; left: number }) => void;
    onFocus: () => void;
}

const TreeRow: React.FC<RowProps> = ({ entry, depth, selected, focused, expanded, count, canEdit, drop, dragging, onActivate, onMenu, onFocus }) => {
    const { item, type } = entry;
    const isFolder = type === 'folder';
    const label = isFolder ? (item as KnowledgeFolder).name : (item as KnowledgeArticle).title;
    const drag = useDraggable({ id: item.id, data: entry, disabled: !canEdit });
    const dropZone = useDroppable({ id: item.id, data: entry });
    const setRef = (el: HTMLElement | null) => { drag.setNodeRef(el); dropZone.setNodeRef(el); };
    const menuBtn = useRef<HTMLButtonElement>(null);
    const attachments = !isFolder ? (item as KnowledgeArticle).attachments_count || 0 : 0;
    const tint = folderColor(isFolder ? (item as KnowledgeFolder).color : null);

    return (
        <Box
            ref={setRef}
            role="treeitem"
            aria-level={depth + 1}
            aria-selected={selected}
            aria-expanded={isFolder ? !!expanded : undefined}
            tabIndex={focused ? 0 : -1}
            data-kb-id={item.id}
            onClick={onActivate}
            onFocus={onFocus}
            onContextMenu={e => { e.preventDefault(); onMenu(null, { top: e.clientY, left: e.clientX }); }}
            {...(canEdit ? drag.listeners : {})}
            {...(canEdit ? drag.attributes : {})}
            // attributes set role="button" / tabIndex; the tree semantics win
            {...{ role: 'treeitem', tabIndex: focused ? 0 : -1 }}
            sx={{
                position: 'relative',
                display: 'flex', alignItems: 'center', gap: 0.75,
                minHeight: isFolder ? 38 : 34, pl: 1 + depth * INDENT, pr: 0.5, mx: 0.75, my: '1px', borderRadius: 2,
                cursor: 'pointer', userSelect: 'none', outline: 'none',
                opacity: dragging ? 0.4 : 1,
                bgcolor: selected ? 'rgba(37, 99, 235, 0.09)' : drop?.position === 'inside' ? tint.bg : 'transparent',
                boxShadow: drop?.position === 'inside' ? `inset 0 0 0 2px ${tint.main}` : 'none',
                color: selected ? 'primary.dark' : 'text.primary',
                transition: 'background-color .12s',
                '&:hover': { bgcolor: selected ? 'rgba(37, 99, 235, 0.13)' : 'rgba(15, 23, 42, 0.045)' },
                '&:hover .kb-folder-tile > *': { transform: 'scale(1.06)' },
                '&:focus-visible': { boxShadow: (t) => `inset 0 0 0 2px ${t.palette.primary.light}` },
                '& .kb-row-menu': { opacity: selected ? 1 : 0 },
                '&:hover .kb-row-menu, &:focus-within .kb-row-menu, &:focus-visible .kb-row-menu': { opacity: 1 },
                '@media (hover: none)': { '& .kb-row-menu': { opacity: 1 } },
                // selected article: a bar at the start edge
                '&::before': selected ? {
                    content: '""', position: 'absolute', insetInlineStart: 0, top: 6, bottom: 6, width: 3, borderRadius: 2, bgcolor: 'primary.main',
                } : {},
            }}
        >
            {drop && drop.position !== 'inside' && (
                <Box sx={{
                    position: 'absolute', insetInlineStart: 8 + depth * 14, insetInlineEnd: 8, height: 2, bgcolor: 'primary.main', borderRadius: 1,
                    ...(drop.position === 'before' ? { top: -1 } : { bottom: -1 }),
                    pointerEvents: 'none',
                }} />
            )}
            <Box sx={{ width: 18, display: 'flex', justifyContent: 'center', flexShrink: 0, color: 'text.disabled' }}>
                {isFolder && (
                    <ChevronIcon sx={{ fontSize: 18, transition: 'transform .18s ease', transform: expanded ? 'rotate(-90deg)' : 'none' }} />
                )}
            </Box>
            {isFolder
                ? <Box className="kb-folder-tile" sx={{ display: 'flex' }}><FolderTile color={(item as KnowledgeFolder).color} open={expanded} /></Box>
                : <Box sx={{ width: 26, display: 'flex', justifyContent: 'center', flexShrink: 0 }}>
                    <ArticleIcon sx={{ fontSize: 18, color: selected ? 'primary.main' : 'text.disabled' }} />
                </Box>}
            <Typography variant="body2" noWrap title={label} sx={{
                flex: 1, minWidth: 0, ml: 0.25,
                fontWeight: isFolder ? 600 : selected ? 600 : 400,
                color: isFolder ? 'text.primary' : selected ? 'primary.dark' : 'text.primary',
                letterSpacing: isFolder ? '-0.005em' : 0,
            }}>
                {label}
            </Typography>
            {!isFolder && (item as KnowledgeArticle).is_procedure && <ProcedureIcon sx={{ fontSize: 15, color: '#f9a825', flexShrink: 0 }} titleAccess="נוהל של החברה" />}
            {item.is_pinned && <PinIcon sx={{ fontSize: 14, color: 'secondary.main', transform: 'rotate(45deg)', flexShrink: 0 }} titleAccess="מוצמד" />}
            {attachments > 0 && (
                <Tooltip title={`${attachments} קבצים מצורפים`}><AttachIcon sx={{ fontSize: 14, color: 'text.disabled', flexShrink: 0 }} /></Tooltip>
            )}
            {isFolder && (
                <Box component="span" title={`${count} מאמרים בתיקייה ובתתי-התיקיות`} sx={{
                    minWidth: 22, height: 20, px: 0.75, borderRadius: 10, flexShrink: 0,
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                    fontSize: 11, fontWeight: 600, lineHeight: 1,
                    bgcolor: expanded ? tint.bg : 'rgba(15, 23, 42, 0.05)', color: expanded ? tint.main : 'text.secondary',
                }}>
                    {count}
                </Box>
            )}
            <IconButton
                ref={menuBtn}
                size="small"
                className="kb-row-menu allow-read"
                aria-label={`פעולות: ${label}`}
                tabIndex={-1}
                onPointerDown={e => e.stopPropagation()}
                onClick={e => { e.stopPropagation(); onMenu(menuBtn.current); }}
                sx={{ p: 0.25, flexShrink: 0, transition: 'opacity .15s' }}
            >
                <RowMenuIcon fontSize="small" />
            </IconButton>
        </Box>
    );
};

// ─── Sidebar ──────────────────────────────────────────────────────────────────
export const KbSidebar: React.FC<KbSidebarProps> = (props) => {
    const { scopeId, folders, articles, loading, selectedArticleId, canEdit, reveal } = props;
    const { enqueueSnackbar } = useSnackbar();
    const index: KbIndex = useMemo(() => buildIndex(folders, articles), [folders, articles]);
    const articleById = useMemo(() => new Map(articles.map(a => [a.id, a])), [articles]);

    // ── Expanded folders, remembered per company ──
    const [expanded, setExpanded] = useState<Set<string>>(() => readExpanded(scopeId));
    useEffect(() => { setExpanded(readExpanded(scopeId)); }, [scopeId]);
    useEffect(() => {
        try { localStorage.setItem(storageKey(scopeId), JSON.stringify([...expanded])); } catch { /* private mode */ }
    }, [expanded, scopeId]);
    const setFolderOpen = useCallback((id: string, open: boolean) => setExpanded(prev => {
        if (prev.has(id) === open) return prev;
        const next = new Set(prev);
        if (open) next.add(id); else next.delete(id);
        return next;
    }), []);

    // ── Keyboard focus (roving tabindex) ──
    const treeRef = useRef<HTMLDivElement>(null);
    const [focusId, setFocusId] = useState<string | null>(null);
    const focusRow = (id: string) => {
        setFocusId(id);
        const el = treeRef.current?.querySelector<HTMLElement>(`[data-kb-id="${id}"]`);
        if (el) el.focus();   // at once: the next key press must already see the new row
        else requestAnimationFrame(() => treeRef.current?.querySelector<HTMLElement>(`[data-kb-id="${id}"]`)?.focus());
    };

    // ── Reveal an item: expand its folders, scroll to it ──
    const revealItem = useCallback((id: string, type: KbItemType, focus = false) => {
        const parent = type === 'folder' ? index.folderById.get(id)?.parent_id : articleById.get(id)?.folder_id;
        const chain = folderPath(index.folderById, parent);
        if (chain.length) setExpanded(prev => {
            const next = new Set(prev);
            chain.forEach(f => next.add(f.id));
            return next;
        });
        setFocusId(id);
        requestAnimationFrame(() => requestAnimationFrame(() => {
            const el = treeRef.current?.querySelector<HTMLElement>(`[data-kb-id="${id}"]`);
            el?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
            if (focus) el?.focus();
        }));
    }, [index, articleById]);

    useEffect(() => {
        if (selectedArticleId && articleById.has(selectedArticleId)) revealItem(selectedArticleId, 'article');
        // only when the open article changes, not on every tree reload
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [selectedArticleId, articles.length > 0]);
    useEffect(() => {
        if (reveal) {
            if (reveal.type === 'folder') setFolderOpen(reveal.id, true);
            revealItem(reveal.id, reveal.type, true);
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [reveal?.n]);

    // ── Search ──
    const [query, setQuery] = useState('');
    const [remote, setRemote] = useState<KnowledgeArticle[]>([]);
    const searchRef = useRef(props.search);
    searchRef.current = props.search;
    const [searching, setSearching] = useState(false);
    const q = query.trim();
    useEffect(() => {
        if (q.length < 2) { setRemote([]); setSearching(false); return; }
        setSearching(true);
        const timer = window.setTimeout(async () => {
            try {
                setRemote((await searchRef.current(q)) as KnowledgeArticle[]);
            } catch {
                setRemote([]);
            } finally {
                setSearching(false);
            }
        }, 300);
        return () => window.clearTimeout(timer);
    }, [q, scopeId]);
    const results = useMemo(() => {
        if (!q) return null;
        const folderHits = folders.filter(f => matches(q, f.name));
        const titleHits = articles.filter(a => matches(q, a.title, ...(a.tags || [])));
        const titleIds = new Set(titleHits.map(a => a.id));
        const contentHits = remote.filter(r => !titleIds.has(r.id) && articleById.has(r.id))
            .map(r => ({ article: articleById.get(r.id)!, text: snippet(htmlToText(r.content || ''), q) }));
        return { folderHits, titleHits, contentHits, total: folderHits.length + titleHits.length + contentHits.length };
    }, [q, folders, articles, remote, articleById]);
    const pathText = (folderId?: string | null) => folderPath(index.folderById, folderId).map(f => f.name).join(' / ');

    // ── Item menu ──
    const [menu, setMenu] = useState<{ entry: Item; anchor: HTMLElement | null; pos?: { top: number; left: number } } | null>(null);
    const [moving, setMoving] = useState<Item | null>(null);
    const [moreAnchor, setMoreAnchor] = useState<HTMLElement | null>(null);

    const togglePin = async (entry: Item) => {
        const { item, type } = entry;
        const parent = type === 'folder' ? (item as KnowledgeFolder).parent_id : (item as KnowledgeArticle).folder_id;
        await props.onReorder([{ id: item.id, item_type: type, order: item.order ?? 0, parent_id: parent || undefined, is_pinned: !item.is_pinned }],
            item.is_pinned ? 'ההצמדה בוטלה' : 'הוצמד לראש הרשימה');
    };
    const copyLink = async (article: KnowledgeArticle) => {
        if (!props.articleLink) return;
        const url = `${window.location.origin}${props.articleLink(article)}`;
        try {
            await navigator.clipboard.writeText(url);
            enqueueSnackbar('הקישור הועתק', { variant: 'success' });
        } catch {
            window.prompt('העתק את הקישור:', url);
        }
    };
    const articlesUnder = (folderId: string): string[] => [
        ...(index.childArticles.get(folderId) ?? []).map(a => a.id),
        ...(index.childFolders.get(folderId) ?? []).flatMap(f => articlesUnder(f.id)),
    ];

    const activate = (entry: Item) => {
        setFocusId(entry.item.id);
        if (entry.type === 'folder') {
            setFolderOpen(entry.item.id, !expanded.has(entry.item.id));
            props.onActivateFolder?.(entry.item);
        }
        else props.onSelectArticle(entry.item);
    };

    // ── Keyboard ──
    const rows = useMemo(() => visibleRows(index, expanded), [index, expanded]);
    const entryOf = (id: string, type: KbItemType): Item | null => {
        if (type === 'folder') { const f = index.folderById.get(id); return f ? { type, item: f } : null; }
        const a = articleById.get(id); return a ? { type, item: a } : null;
    };
    const onTreeKey = (e: React.KeyboardEvent) => {
        if (!rows.length) return;
        const i = Math.max(0, rows.findIndex(r => r.id === focusId));
        const row = rows[i];
        const entry = entryOf(row.id, row.type);
        if (!entry) return;
        const isFolder = row.type === 'folder';
        const open = isFolder && expanded.has(row.id);
        const key = e.key;
        let handled = true;
        if (key === 'ArrowDown') focusRow(rows[Math.min(rows.length - 1, i + 1)].id);
        else if (key === 'ArrowUp') focusRow(rows[Math.max(0, i - 1)].id);
        else if (key === 'Home') focusRow(rows[0].id);
        else if (key === 'End') focusRow(rows[rows.length - 1].id);
        // RTL: ← goes "in" (open / first child), → goes "out" (close / parent)
        else if (key === 'ArrowLeft') {
            if (isFolder && !open) setFolderOpen(row.id, true);
            else if (isFolder && rows[i + 1]?.parentId === row.id) focusRow(rows[i + 1].id);
        } else if (key === 'ArrowRight') {
            if (open) setFolderOpen(row.id, false);
            else if (row.parentId) focusRow(row.parentId);
        } else if (key === 'Enter' || key === ' ') activate(entry);
        else if ((key === 'F10' && e.shiftKey) || key === 'ContextMenu') {
            setMenu({ entry, anchor: treeRef.current?.querySelector<HTMLElement>(`[data-kb-id="${row.id}"]`) ?? null });
        } else if (key === 'F2' && canEdit && isFolder) props.onRenameFolder(entry.item as KnowledgeFolder);
        else if (key === 'Delete' && canEdit) {
            if (isFolder) props.onDeleteFolder(entry.item as KnowledgeFolder); else props.onDeleteArticle(entry.item as KnowledgeArticle);
        } else handled = false;
        if (handled) e.preventDefault();
    };

    // ── Drag and drop ──
    const sensors = useSensors(
        useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
        useSensor(TouchSensor, { activationConstraint: { delay: 300, tolerance: 8 } }),
    );
    const [dragItem, setDragItem] = useState<Item | null>(null);
    const [drop, setDrop] = useState<DropTarget | null>(null);
    const dropRef = useRef<DropTarget | null>(null);   // read on drop: the state may not be rendered yet
    const startY = useRef(0);
    const hoverTimer = useRef<number | undefined>(undefined);
    const onDragStart = (e: DragStartEvent) => {
        setDragItem(e.active.data.current as Item);
        dropRef.current = null;
        const ev = e.activatorEvent as MouseEvent & TouchEvent;
        startY.current = ev.touches?.[0]?.clientY ?? ev.clientY ?? 0;
    };
    const onDragMove = (e: DragMoveEvent) => {
        const over = e.over;
        const active = e.active.data.current as Item | undefined;
        if (!over || !active) { dropRef.current = null; setDrop(null); return; }
        const target = over.data.current as Item;
        const position = dropPosition(target.type, startY.current + e.delta.y, over.rect.top, over.rect.height);
        const next: DropTarget = { id: target.item.id, type: target.type, position };
        const valid = !!planDrop(index, articles, active.item.id, active.type, next);
        const shown = valid ? next : null;
        dropRef.current = shown;
        setDrop(prev => (prev?.id === shown?.id && prev?.position === shown?.position ? prev : shown));
        // hovering the middle of a closed folder opens it
        window.clearTimeout(hoverTimer.current);
        if (valid && position === 'inside' && !expanded.has(target.item.id)) {
            hoverTimer.current = window.setTimeout(() => setFolderOpen(target.item.id, true), 700);
        }
    };
    const onDragEnd = async (e: DragEndEvent) => {
        window.clearTimeout(hoverTimer.current);
        const active = e.active.data.current as Item | undefined;
        const target = dropRef.current;
        dropRef.current = null;
        setDragItem(null);
        setDrop(null);
        if (!active || !target) return;
        const updates = planDrop(index, articles, active.item.id, active.type, target);
        if (!updates) return;
        if (target.position === 'inside') setFolderOpen(target.id, true);
        await props.onReorder(updates);
    };

    // ── Rendering ──
    const renderLevel = (parentId: string | null, depth: number): React.ReactNode => {
        const subFolders = index.childFolders.get(parentId) ?? [];
        const subArticles = index.childArticles.get(parentId) ?? [];
        if (parentId && !subFolders.length && !subArticles.length) {
            return (
                <Typography variant="caption" color="text.disabled" sx={{ display: 'block', py: 0.5, pl: 5 + depth * INDENT }}>
                    תיקייה ריקה
                    {canEdit && (
                        <Box component="span" role="button" tabIndex={0} className="allow-read"
                            sx={{ color: 'primary.main', cursor: 'pointer', mx: 0.75, '&:hover': { textDecoration: 'underline' } }}
                            onClick={() => props.onCreateArticle(parentId)}>
                            + מאמר
                        </Box>
                    )}
                </Typography>
            );
        }
        return (
            <>
                {subFolders.map(f => {
                    const entry: Item = { type: 'folder', item: f };
                    const open = expanded.has(f.id);
                    return (
                        <React.Fragment key={f.id}>
                            <TreeRow entry={entry} depth={depth} selected={false} focused={focusId === f.id} expanded={open}
                                count={index.articleCount.get(f.id) ?? 0} canEdit={canEdit}
                                drop={drop?.id === f.id ? drop : fileDrag === f.id ? { id: f.id, type: 'folder', position: 'inside' } : null} dragging={dragItem?.item.id === f.id}
                                onActivate={() => activate(entry)} onFocus={() => setFocusId(f.id)}
                                onMenu={(anchor, pos) => setMenu({ entry, anchor, pos })} />
                            <Collapse in={open} timeout={150} unmountOnExit>
                                <Box role="group" sx={{ position: 'relative',
                                    '&::before': { content: '""', position: 'absolute', top: 2, bottom: 6,
                                        insetInlineStart: (t) => t.spacing(4.6 + depth * INDENT), width: '2px', borderRadius: 1,
                                        bgcolor: folderColor(f.color).bg } }}>
                                    {renderLevel(f.id, depth + 1)}
                                </Box>
                            </Collapse>
                        </React.Fragment>
                    );
                })}
                {subArticles.map(a => {
                    const entry: Item = { type: 'article', item: a };
                    return (
                        <TreeRow key={a.id} entry={entry} depth={depth} selected={a.id === selectedArticleId} focused={focusId === a.id}
                            canEdit={canEdit} drop={drop?.id === a.id ? drop : null} dragging={dragItem?.item.id === a.id}
                            onActivate={() => activate(entry)} onFocus={() => setFocusId(a.id)}
                            onMenu={(anchor, pos) => setMenu({ entry, anchor, pos })} />
                    );
                })}
            </>
        );
    };

    // the first visible row is the tab stop until something is focused
    useEffect(() => {
        if (rows.length && (!focusId || !rows.some(r => r.id === focusId))) {
            const sel = selectedArticleId && rows.find(r => r.id === selectedArticleId);
            setFocusId(sel ? sel.id : rows[0].id);
        }
    }, [rows, focusId, selectedArticleId]);

    const pinned: Item[] = useMemo(() => [
        ...folders.filter(f => f.is_pinned).map(f => ({ type: 'folder' as const, item: f })),
        ...articles.filter(a => a.is_pinned).map(a => ({ type: 'article' as const, item: a })),
    ], [folders, articles]);
    const [pinnedOpen, setPinnedOpen] = useState(true);
    const selectedFolderId = selectedArticleId ? articleById.get(selectedArticleId)?.folder_id ?? null : null;
    const newArticleTarget = selectedFolderId && index.folderById.has(selectedFolderId) ? selectedFolderId : null;

    const menuEntry = menu?.entry;
    const closeMenu = () => setMenu(null);
    const menuItems: React.ReactNode[] = [];
    if (menuEntry?.type === 'folder') {
        const f = menuEntry.item;
        if (canEdit) {
            menuItems.push(
                <MenuItem key="na" onClick={() => { closeMenu(); props.onCreateArticle(f.id); }}><ListItemIcon><AddIcon fontSize="small" /></ListItemIcon><ListItemText>מאמר חדש כאן</ListItemText></MenuItem>,
                <MenuItem key="nf" onClick={() => { closeMenu(); props.onCreateFolder(f.id); }}><ListItemIcon><NewFolderIcon fontSize="small" /></ListItemIcon><ListItemText>תיקיית משנה</ListItemText></MenuItem>,
                ...(props.onImport ? [<MenuItem key="im" onClick={() => { closeMenu(); props.onImport?.(f.id); }}><ListItemIcon><ImportIcon fontSize="small" /></ListItemIcon><ListItemText>ייבוא מאמרים לתיקייה</ListItemText></MenuItem>] : []),
                <Divider key="d1" />,
                <MenuItem key="rn" onClick={() => { closeMenu(); props.onRenameFolder(f); }}><ListItemIcon><RenameIcon fontSize="small" /></ListItemIcon><ListItemText>שינוי שם</ListItemText><Typography variant="caption" color="text.disabled">F2</Typography></MenuItem>,
                <MenuItem key="mv" onClick={() => { closeMenu(); setMoving(menuEntry); }}><ListItemIcon><MoveIcon fontSize="small" /></ListItemIcon><ListItemText>העבר ל…</ListItemText></MenuItem>,
                <MenuItem key="pn" onClick={() => { closeMenu(); togglePin(menuEntry); }}><ListItemIcon><PinIcon fontSize="small" /></ListItemIcon><ListItemText>{f.is_pinned ? 'בטל הצמדה' : 'הצמד לראש הרשימה'}</ListItemText></MenuItem>,
            );
        }
        if (canEdit && props.onSetFolderColor) {
            const current = folderColor(f.color);
            menuItems.push(
                <Box key="color" sx={{ px: 2, py: 1 }} onKeyDown={e => e.stopPropagation()}>
                    <Typography variant="caption" color="text.secondary">צבע התיקייה</Typography>
                    <Box sx={{ display: 'flex', gap: 0.5, mt: 0.75 }}>
                        {(Object.keys(FOLDER_COLORS) as FolderColorKey[]).map(key => {
                            const c = FOLDER_COLORS[key];
                            const on = c === current;
                            return (
                                <Tooltip key={key} title={c.label}>
                                    {/* a span, not <button>: index.css styles every plain <button> */}
                                    <Box component="span" role="button" tabIndex={0} aria-label={`צבע ${c.label}`} aria-pressed={on}
                                        onClick={() => { closeMenu(); props.onSetFolderColor?.(f, key === 'blue' ? null : key); }}
                                        onKeyDown={(e: React.KeyboardEvent) => {
                                            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); closeMenu(); props.onSetFolderColor?.(f, key === 'blue' ? null : key); }
                                        }}
                                        sx={{ width: 22, height: 22, flexShrink: 0, borderRadius: '50%', cursor: 'pointer', outline: 'none',
                                            '&:focus-visible': { boxShadow: `0 0 0 2px #fff, 0 0 0 4px ${c.main}` },
                                            bgcolor: c.main, color: '#fff', display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                            boxShadow: on ? `0 0 0 2px #fff, 0 0 0 4px ${c.main}` : 'none',
                                            transition: 'transform .1s', '&:hover': { transform: 'scale(1.12)' } }}>
                                        {on && <CheckIcon sx={{ fontSize: 15 }} />}
                                    </Box>
                                </Tooltip>
                            );
                        })}
                    </Box>
                </Box>,
            );
        }
        const ids = articlesUnder(f.id);
        if (props.onBatchExport) {
            menuItems.push(
                <MenuItem key="ex" className="allow-read" disabled={!ids.length} onClick={() => { closeMenu(); props.onBatchExport?.(ids); }}>
                    <ListItemIcon><ZipIcon fontSize="small" /></ListItemIcon><ListItemText>ייצוא מאמרי התיקייה ({ids.length})</ListItemText>
                </MenuItem>,
            );
        }
        if (canEdit) {
            menuItems.push(
                <Divider key="d2" />,
                <MenuItem key="dl" onClick={() => { closeMenu(); props.onDeleteFolder(f); }} sx={{ color: 'error.main' }}><ListItemIcon><DeleteIcon fontSize="small" color="error" /></ListItemIcon><ListItemText>מחיקת תיקייה</ListItemText></MenuItem>,
            );
        }
    } else if (menuEntry?.type === 'article') {
        const a = menuEntry.item;
        menuItems.push(
            <MenuItem key="op" className="allow-read" onClick={() => { closeMenu(); props.onSelectArticle(a); }}><ListItemIcon><OpenIcon fontSize="small" /></ListItemIcon><ListItemText>פתיחה</ListItemText></MenuItem>,
            ...(props.articleLink ? [<MenuItem key="cl" className="allow-read" onClick={() => { closeMenu(); copyLink(a); }}><ListItemIcon><CopyIcon fontSize="small" /></ListItemIcon><ListItemText>העתקת קישור</ListItemText></MenuItem>] : []),
        );
        if (canEdit) {
            menuItems.push(
                <MenuItem key="mv" onClick={() => { closeMenu(); setMoving(menuEntry); }}><ListItemIcon><MoveIcon fontSize="small" /></ListItemIcon><ListItemText>העבר לתיקייה…</ListItemText></MenuItem>,
                <MenuItem key="pn" onClick={() => { closeMenu(); togglePin(menuEntry); }}><ListItemIcon><PinIcon fontSize="small" /></ListItemIcon><ListItemText>{a.is_pinned ? 'בטל הצמדה' : 'הצמד לראש הרשימה'}</ListItemText></MenuItem>,
                <Divider key="d" />,
                <MenuItem key="dl" onClick={() => { closeMenu(); props.onDeleteArticle(a); }} sx={{ color: 'error.main' }}><ListItemIcon><DeleteIcon fontSize="small" color="error" /></ListItemIcon><ListItemText>מחיקת מאמר</ListItemText></MenuItem>,
            );
        }
    }

    const empty = !loading && !folders.length && !articles.length;

    // ── Files dragged in from the computer (native DnD; the tree's own drag uses pointer events) ──
    const [fileDrag, setFileDrag] = useState<string | null | undefined>(undefined);   // undefined = no file drag
    const isFileDrag = (e: React.DragEvent) => !!props.onDropFiles && Array.from(e.dataTransfer.types).includes('Files');
    const folderUnder = (target: EventTarget | null): string | null => {
        const id = (target as HTMLElement | null)?.closest?.('[data-kb-id]')?.getAttribute('data-kb-id');
        if (!id) return null;
        if (index.folderById.has(id)) return id;
        const a = articleById.get(id);
        return a?.folder_id && index.folderById.has(a.folder_id) ? a.folder_id : null;
    };
    const fileDragProps = props.onDropFiles ? {
        onDragOver: (e: React.DragEvent) => {
            if (!isFileDrag(e)) return;
            e.preventDefault();
            e.dataTransfer.dropEffect = 'copy';
            const f = folderUnder(e.target);
            setFileDrag(prev => (prev === f ? prev : f));
        },
        onDragLeave: (e: React.DragEvent) => {
            if (!(e.currentTarget as HTMLElement).contains(e.relatedTarget as Node)) setFileDrag(undefined);
        },
        onDrop: (e: React.DragEvent) => {
            if (!isFileDrag(e)) return;
            e.preventDefault();
            const f = folderUnder(e.target);
            setFileDrag(undefined);
            filesFromDrop(e.dataTransfer).then(files => { if (files.length) props.onDropFiles?.(files, f); });
        },
    } : {};

    return (
        <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', minWidth: 0, position: 'relative' }} {...fileDragProps}>
            {fileDrag !== undefined && (
                <Box sx={{ position: 'absolute', insetInlineStart: 8, insetInlineEnd: 8, bottom: 8, zIndex: 5, pointerEvents: 'none',
                    bgcolor: 'primary.main', color: '#fff', borderRadius: 2, px: 1.5, py: 1, boxShadow: 4, fontSize: 13, fontWeight: 600, textAlign: 'center' }}>
                    שחררו כדי לייבא {fileDrag ? `לתיקייה «${index.folderById.get(fileDrag)?.name}»` : 'לרמה העליונה'} · כל קובץ = מאמר
                </Box>
            )}
            {/* ─── Header ─── */}
            <Box sx={{ p: 1.5, pb: 1, borderBottom: 1, borderColor: 'divider' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1 }}>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ flex: 1 }} noWrap>{props.title ?? 'מאגר מידע'}</Typography>
                    {!loading && (
                        <Typography variant="caption" color="text.secondary" sx={{ mx: 0.5 }}>
                            {articles.length} מאמרים{folders.length ? ` · ${folders.length} תיקיות` : ''}
                        </Typography>
                    )}
                    {props.onHide && (
                        <Tooltip title={props.hideLabel || 'הסתר רשימה'}>
                            <IconButton size="small" onClick={props.onHide} className="allow-read" aria-label={props.hideLabel || 'הסתר רשימה'}>
                                {props.hideLabel === 'סגור' ? <CloseIcon fontSize="small" /> : <HideIcon fontSize="small" />}
                            </IconButton>
                        </Tooltip>
                    )}
                </Box>
                <TextField
                    size="small" fullWidth value={query} placeholder="חיפוש בכותרות, בתגיות ובתוכן…"
                    onChange={e => setQuery(e.target.value)}
                    onKeyDown={e => {
                        if (e.key === 'Escape') { setQuery(''); }
                        if (e.key === 'ArrowDown' && q) {
                            e.preventDefault();
                            treeRef.current?.parentElement?.querySelector<HTMLElement>('[data-kb-result]')?.focus();
                        }
                    }}
                    inputProps={{ 'aria-label': 'חיפוש במאגר המידע', className: 'allow-read' }}
                    InputProps={{
                        startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment>,
                        endAdornment: query ? (
                            <InputAdornment position="end">
                                {searching && <CircularProgress size={14} sx={{ mx: 0.5 }} />}
                                <IconButton size="small" onClick={() => setQuery('')} aria-label="ניקוי החיפוש" className="allow-read"><CloseIcon fontSize="small" /></IconButton>
                            </InputAdornment>
                        ) : undefined,
                        sx: { borderRadius: 2, bgcolor: 'rgba(0,0,0,0.02)' },
                    }}
                />
                <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
                    {canEdit && (
                        <Tooltip title={newArticleTarget ? `ייווצר בתיקייה «${index.folderById.get(newArticleTarget)?.name}»` : 'ייווצר ברמה העליונה'}>
                            <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => props.onCreateArticle(newArticleTarget)}
                                sx={{ flex: 1, borderRadius: 2, fontWeight: 700 }}>
                                מאמר חדש
                            </Button>
                        </Tooltip>
                    )}
                    {canEdit && (
                        <Tooltip title="תיקייה חדשה">
                            <IconButton size="small" onClick={() => props.onCreateFolder(null)} aria-label="תיקייה חדשה"
                                sx={{ border: 1, borderColor: 'divider', borderRadius: 2 }}>
                                <NewFolderIcon fontSize="small" />
                            </IconButton>
                        </Tooltip>
                    )}
                    <Tooltip title="פעולות נוספות">
                        <IconButton size="small" onClick={e => setMoreAnchor(e.currentTarget)} aria-label="פעולות נוספות" className="allow-read"
                            sx={{ border: 1, borderColor: 'divider', borderRadius: 2, ...(canEdit ? {} : { flex: 1 }) }}>
                            <MoreIcon fontSize="small" />
                        </IconButton>
                    </Tooltip>
                </Box>
                {props.top}
            </Box>

            {/* ─── Body ─── */}
            <Box sx={{ flex: 1, overflowY: 'auto', py: 1 }}>
                {loading ? (
                    <Box px={1.5}>{[70, 55, 80, 60, 45, 75].map((w, i) => <Skeleton key={i} height={32} width={`${w}%`} />)}</Box>
                ) : results ? (
                    /* ─── Search results ─── */
                    <Box>
                        <Typography variant="caption" color="text.secondary" sx={{ px: 2, display: 'block', mb: 0.5 }}>
                            {results.total ? `${results.total} תוצאות` : searching ? 'מחפש…' : `לא נמצאו תוצאות עבור «${q}»`}
                        </Typography>
                        {results.folderHits.map(f => (
                            <SearchRow key={f.id} icon={<FolderTile color={f.color} size={22} />} title={f.name} query={q}
                                path={pathText(f.parent_id)} onClick={() => { setQuery(''); setFolderOpen(f.id, true); revealItem(f.id, 'folder', true); }} />
                        ))}
                        {results.titleHits.map(a => (
                            <SearchRow key={a.id} icon={<ArticleIcon fontSize="small" color="action" />} title={a.title} query={q}
                                path={pathText(a.folder_id)} selected={a.id === selectedArticleId}
                                tags={(a.tags || []).filter(t => matches(q, t))} onClick={() => props.onSelectArticle(a)} />
                        ))}
                        {results.contentHits.length > 0 && (
                            <Typography variant="overline" color="text.secondary" sx={{ px: 2, display: 'block', mt: 1 }}>נמצא בתוכן המאמר</Typography>
                        )}
                        {results.contentHits.map(({ article, text }) => (
                            <SearchRow key={article.id} icon={<ArticleIcon fontSize="small" color="action" />} title={article.title} query={q}
                                path={pathText(article.folder_id)} excerpt={text} selected={article.id === selectedArticleId}
                                onClick={() => props.onSelectArticle(article)} />
                        ))}
                    </Box>
                ) : empty ? (
                    /* ─── Empty knowledge base ─── */
                    <Box sx={{ textAlign: 'center', px: 3, py: 6, color: 'text.secondary' }}>
                        <FolderOpenIcon sx={{ fontSize: 48, color: 'action.disabled' }} />
                        <Typography variant="body2" sx={{ mt: 1, mb: 2 }}>אין עדיין מאמרים במאגר של החברה</Typography>
                        {canEdit && (
                            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                                <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => props.onCreateArticle(null)}>מאמר ראשון</Button>
                                {props.onImport && <Button size="small" startIcon={<ImportIcon />} onClick={() => props.onImport?.(null)}>ייבוא מקבצים (Word, PDF…)</Button>}
                                <Button size="small" startIcon={<NewFolderIcon />} onClick={() => props.onCreateFolder(null)}>תיקייה</Button>
                            </Box>
                        )}
                    </Box>
                ) : (
                    <>
                        {/* ─── Pinned shortcuts ─── */}
                        {pinned.length > 0 && (
                            <Box sx={{ mb: 1 }}>
                                <Box role="button" tabIndex={0} className="allow-read" onClick={() => setPinnedOpen(o => !o)}
                                    onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setPinnedOpen(o => !o); } }}
                                    sx={{ display: 'flex', alignItems: 'center', gap: 0.5, px: 2, py: 0.25, cursor: 'pointer', color: 'text.secondary' }}>
                                    <Typography variant="overline" fontWeight={700} sx={{ flex: 1, lineHeight: 2 }}>מוצמדים · {pinned.length}</Typography>
                                    <ExpandMoreIcon fontSize="small" sx={{ transition: 'transform .15s', transform: pinnedOpen ? 'none' : 'rotate(90deg)' }} />
                                </Box>
                                <Collapse in={pinnedOpen} timeout={120}>
                                    {pinned.map(entry => (
                                        <SearchRow key={entry.item.id} dense
                                            icon={entry.type === 'folder' ? <FolderTile color={entry.item.color} size={22} /> : <ArticleIcon fontSize="small" color="action" />}
                                            title={entry.type === 'folder' ? entry.item.name : entry.item.title}
                                            path={pathText(entry.type === 'folder' ? entry.item.parent_id : entry.item.folder_id)}
                                            selected={entry.type === 'article' && entry.item.id === selectedArticleId}
                                            onMenu={(anchor, pos) => setMenu({ entry, anchor, pos })}
                                            onClick={() => {
                                                if (entry.type === 'article') props.onSelectArticle(entry.item);
                                                else { setFolderOpen(entry.item.id, true); revealItem(entry.item.id, 'folder', true); }
                                            }} />
                                    ))}
                                </Collapse>
                                <Divider sx={{ mt: 1, mx: 2 }} />
                            </Box>
                        )}

                        {/* ─── Tree ─── */}
                        <DndContext sensors={sensors} collisionDetection={pointerWithin}
                            // rows move while folders open / the pinned list appears: measure during the drag, not once at its start
                            measuring={{ droppable: { strategy: MeasuringStrategy.Always } }} onDragStart={onDragStart} onDragMove={onDragMove} onDragEnd={onDragEnd}
                            onDragCancel={() => { setDragItem(null); setDrop(null); }}>
                            <Box ref={treeRef} role="tree" aria-label="תיקיות ומאמרים" onKeyDown={onTreeKey} sx={{ pb: 2 }}>
                                {renderLevel(null, 0)}
                            </Box>
                            <DragOverlay dropAnimation={null}>
                                {dragItem && (
                                    <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 1, px: 1.5, py: 0.75, bgcolor: 'background.paper',
                                        borderRadius: 2, boxShadow: 6, maxWidth: 260, direction: 'rtl' }}>
                                        {dragItem.type === 'folder' ? <FolderTile color={dragItem.item.color} size={22} /> : <ArticleIcon fontSize="small" color="action" />}
                                        <Typography variant="body2" noWrap>{dragItem.type === 'folder' ? dragItem.item.name : dragItem.item.title}</Typography>
                                    </Box>
                                )}
                            </DragOverlay>
                        </DndContext>
                        {canEdit && articles.length > 0 && (
                            <Typography variant="caption" color="text.disabled" sx={{ display: 'block', px: 2, pb: 1 }}>
                                גררו כדי לסדר או להעביר לתיקייה · קליק ימני לפעולות
                            </Typography>
                        )}
                    </>
                )}
            </Box>

            {/* ─── Menus and dialogs ─── */}
            <Menu open={!!menu} onClose={closeMenu} anchorEl={menu?.anchor} slotProps={{ paper: { sx: MENU_PAPER } }}
                anchorReference={menu?.pos ? 'anchorPosition' : 'anchorEl'} anchorPosition={menu?.pos}>
                {menuItems}
            </Menu>
            <Menu open={!!moreAnchor} anchorEl={moreAnchor} onClose={() => setMoreAnchor(null)} slotProps={{ paper: { sx: MENU_PAPER } }}>
                {canEdit && props.onImport && (
                    <MenuItem onClick={() => { setMoreAnchor(null); props.onImport?.(newArticleTarget); }}>
                        <ListItemIcon><ImportIcon fontSize="small" /></ListItemIcon><ListItemText>ייבוא מאמרים מקבצים</ListItemText>
                    </MenuItem>
                )}
                {props.onBatchExport && (
                    <MenuItem className="allow-read" disabled={!articles.length} onClick={() => { setMoreAnchor(null); props.onBatchExport?.(); }}>
                        <ListItemIcon><ZipIcon fontSize="small" /></ListItemIcon><ListItemText>ייצוא מרובה (ZIP)</ListItemText>
                    </MenuItem>
                )}
                {(props.moreItems || []).map(item => (
                    <MenuItem key={item.key} className="allow-read" onClick={() => { setMoreAnchor(null); item.onClick(); }}>
                        <ListItemIcon>{item.icon}</ListItemIcon><ListItemText>{item.label}</ListItemText>
                    </MenuItem>
                ))}
                <Divider />
                <MenuItem className="allow-read" disabled={!folders.length} onClick={() => { setMoreAnchor(null); setExpanded(new Set(folders.map(f => f.id))); }}>
                    <ListItemIcon><ExpandAllIcon fontSize="small" /></ListItemIcon><ListItemText>הרחב את כל התיקיות</ListItemText>
                </MenuItem>
                <MenuItem className="allow-read" disabled={!expanded.size} onClick={() => { setMoreAnchor(null); setExpanded(new Set()); }}>
                    <ListItemIcon><CollapseAllIcon fontSize="small" /></ListItemIcon><ListItemText>כווץ את כל התיקיות</ListItemText>
                </MenuItem>
            </Menu>
            {moving && (
                <KbMoveDialog index={index} item={moving.item} type={moving.type} onClose={() => setMoving(null)}
                    onMove={async folderId => {
                        const updates = planMove(index, moving.item, moving.type, folderId);
                        const target = folderId ? index.folderById.get(folderId)?.name : 'הרמה העליונה';
                        const moved = moving;
                        setMoving(null);
                        if (!updates) return;
                        if (folderId) setFolderOpen(folderId, true);
                        await props.onReorder(updates, `הועבר אל ${target}`);
                        revealItem(moved.item.id, moved.type);
                    }} />
            )}
        </Box>
    );
};

// ─── Row of the search results / pinned shortcuts ─────────────────────────────
const SearchRow: React.FC<{
    icon: React.ReactNode; title: string; query?: string; path?: string; excerpt?: string; tags?: string[];
    selected?: boolean; dense?: boolean; onClick: () => void;
    onMenu?: (anchor: HTMLElement | null, pos?: { top: number; left: number }) => void;
}> = ({ icon, title, query = '', path, excerpt, tags, selected, dense, onClick, onMenu }) => (
    <Box
        role="button" tabIndex={0} data-kb-result className="allow-read" onClick={onClick}
        onKeyDown={e => {
            if (e.key === 'Enter') onClick();
            if (e.key === 'ArrowDown') { e.preventDefault(); (e.currentTarget.nextElementSibling as HTMLElement | null)?.focus?.(); }
            if (e.key === 'ArrowUp') { e.preventDefault(); (e.currentTarget.previousElementSibling as HTMLElement | null)?.focus?.(); }
        }}
        onContextMenu={onMenu ? e => { e.preventDefault(); onMenu(null, { top: e.clientY, left: e.clientX }); } : undefined}
        sx={{
            display: 'flex', gap: 1, alignItems: 'flex-start', px: 1.5, py: dense ? 0.5 : 0.75, mx: 0.5, borderRadius: 1.5, cursor: 'pointer',
            bgcolor: selected ? 'rgba(0, 105, 180, 0.10)' : 'transparent', outline: 'none',
            '&:hover': { bgcolor: selected ? 'rgba(0, 105, 180, 0.14)' : 'action.hover' },
            '&:focus-visible': { boxShadow: (t) => `inset 0 0 0 2px ${t.palette.primary.light}` },
        }}
    >
        <Box sx={{ pt: 0.25, flexShrink: 0 }}>{icon}</Box>
        <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography variant="body2" noWrap title={title} fontWeight={selected ? 600 : 500}><Highlight text={title} query={query} /></Typography>
            {path && (
                <Typography variant="caption" color="text.secondary" noWrap component="div" title={path}>
                    {path.split(' / ').map((seg, i) => (
                        <React.Fragment key={i}>{i > 0 && <Box component="span" sx={{ mx: 0.5, color: 'text.disabled' }}>‹</Box>}<bdi>{seg}</bdi></React.Fragment>
                    ))}
                </Typography>
            )}
            {excerpt && (
                <Typography variant="caption" color="text.secondary" component="div"
                    sx={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                    <Highlight text={excerpt} query={query} />
                </Typography>
            )}
            {!!tags?.length && (
                <Typography variant="caption" color="primary.main" component="div" noWrap>#{tags.join(' #')}</Typography>
            )}
        </Box>
    </Box>
);
