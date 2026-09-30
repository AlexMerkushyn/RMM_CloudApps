/**
 * Pure helpers of the KB sidebar tree (components/KnowledgeBase/KbSidebar.tsx): ordering, folder paths,
 * descendants (a folder never moves into itself), the visible rows for keyboard navigation, the drop plan
 * of drag and drop, and search snippets. No React here — covered by kbTree.test.ts.
 */
import type { KBItemOrderUpdate, KnowledgeArticle, KnowledgeFolder } from '../../api/client';

export type KbItemType = 'folder' | 'article';
export type DropPosition = 'before' | 'after' | 'inside';

export interface KbIndex {
    folderById: Map<string, KnowledgeFolder>;
    childFolders: Map<string | null, KnowledgeFolder[]>;
    childArticles: Map<string | null, KnowledgeArticle[]>;
    /** Articles in the folder and all its subfolders */
    articleCount: Map<string, number>;
}

const byOrderThen = <T extends { order?: number }>(label: (x: T) => string) => (a: T, b: T) =>
    (a.order ?? 0) - (b.order ?? 0) || label(a).localeCompare(label(b), 'he');

/** A folder whose parent is missing (deleted, or a broken chain) is shown at the top level instead of disappearing. */
const parentOf = (folders: Map<string, KnowledgeFolder>, id: string | null | undefined) =>
    id && folders.has(id) ? id : null;

export function buildIndex(folders: KnowledgeFolder[], articles: KnowledgeArticle[]): KbIndex {
    const folderById = new Map(folders.map(f => [f.id, f]));
    const childFolders = new Map<string | null, KnowledgeFolder[]>();
    const childArticles = new Map<string | null, KnowledgeArticle[]>();
    for (const f of folders) {
        let parent = parentOf(folderById, f.parent_id);
        if (parent && isInside(folderById, parent, f.id)) parent = null;   // a cycle from old data: break it at the top
        (childFolders.get(parent) ?? childFolders.set(parent, []).get(parent)!).push(f);
    }
    for (const a of articles) {
        const parent = parentOf(folderById, a.folder_id);
        (childArticles.get(parent) ?? childArticles.set(parent, []).get(parent)!).push(a);
    }
    childFolders.forEach(list => list.sort(byOrderThen(f => f.name)));
    childArticles.forEach(list => list.sort(byOrderThen(a => a.title)));

    const articleCount = new Map<string, number>();
    const count = (id: string, seen: Set<string>): number => {
        if (articleCount.has(id)) return articleCount.get(id)!;
        if (seen.has(id)) return 0;
        seen.add(id);
        const n = (childArticles.get(id)?.length ?? 0)
            + (childFolders.get(id) ?? []).reduce((sum, f) => sum + count(f.id, seen), 0);
        articleCount.set(id, n);
        return n;
    };
    folders.forEach(f => count(f.id, new Set()));
    return { folderById, childFolders, childArticles, articleCount };
}

/** Is `nodeId` the folder `ancestorId` itself or somewhere below it? */
export function isInside(folderById: Map<string, KnowledgeFolder>, nodeId: string | null | undefined, ancestorId: string): boolean {
    const seen = new Set<string>();
    let node = nodeId ?? null;
    while (node && !seen.has(node)) {
        if (node === ancestorId) return true;
        seen.add(node);
        node = folderById.get(node)?.parent_id ?? null;
    }
    return false;
}

/** Folder chain from the top level down to `folderId` (inclusive). */
export function folderPath(folderById: Map<string, KnowledgeFolder>, folderId: string | null | undefined): KnowledgeFolder[] {
    const path: KnowledgeFolder[] = [];
    const seen = new Set<string>();
    let node = folderId ?? null;
    while (node && folderById.has(node) && !seen.has(node)) {
        seen.add(node);
        const f = folderById.get(node)!;
        path.unshift(f);
        node = f.parent_id ?? null;
    }
    return path;
}

export interface VisibleRow {
    id: string;
    type: KbItemType;
    depth: number;
    parentId: string | null;
}

/** Rows in screen order for the keyboard (only inside expanded folders). */
export function visibleRows(index: KbIndex, expanded: Set<string>, parentId: string | null = null, depth = 0): VisibleRow[] {
    const rows: VisibleRow[] = [];
    for (const f of index.childFolders.get(parentId) ?? []) {
        rows.push({ id: f.id, type: 'folder', depth, parentId });
        if (expanded.has(f.id)) rows.push(...visibleRows(index, expanded, f.id, depth + 1));
    }
    for (const a of index.childArticles.get(parentId) ?? []) rows.push({ id: a.id, type: 'article', depth, parentId });
    return rows;
}

export interface DropTarget {
    id: string;
    type: KbItemType;
    position: DropPosition;
}

/** before / inside / after from the pointer height inside the row: folders take the middle half as "inside". */
export function dropPosition(type: KbItemType, pointerY: number, top: number, height: number): DropPosition {
    const rel = height > 0 ? (pointerY - top) / height : 0.5;
    if (type === 'folder') return rel < 0.25 ? 'before' : rel > 0.75 ? 'after' : 'inside';
    return rel < 0.5 ? 'before' : 'after';
}

/**
 * Order updates for dropping `activeId` at `target`. Folders and articles are ordered separately
 * (folders are always listed first), so the moved item takes a place among the items of its own type.
 * Returns null when the drop is not allowed (a folder into itself or its descendant) or changes nothing.
 */
export function planDrop(
    index: KbIndex, articles: KnowledgeArticle[],
    activeId: string, activeType: KbItemType, target: DropTarget,
): KBItemOrderUpdate[] | null {
    if (target.id === activeId) return null;
    const targetItem = target.type === 'folder' ? index.folderById.get(target.id) : articles.find(a => a.id === target.id);
    if (!targetItem) return null;
    const newParent = target.position === 'inside'
        ? target.id
        : (target.type === 'folder' ? parentOf(index.folderById, (targetItem as KnowledgeFolder).parent_id)
            : parentOf(index.folderById, (targetItem as KnowledgeArticle).folder_id));
    if (activeType === 'folder' && newParent && isInside(index.folderById, newParent, activeId)) return null;

    const siblings: { id: string; is_pinned?: boolean }[] = activeType === 'folder'
        ? [...(index.childFolders.get(newParent) ?? [])]
        : [...(index.childArticles.get(newParent) ?? [])];
    const active = activeType === 'folder' ? index.folderById.get(activeId) : articles.find(a => a.id === activeId);
    if (!active) return null;
    const rest = siblings.filter(s => s.id !== activeId);
    let at: number;
    if (target.position === 'inside') at = rest.length;
    else if (target.type === activeType) {
        const i = rest.findIndex(s => s.id === target.id);
        at = i < 0 ? rest.length : (target.position === 'before' ? i : i + 1);
    } else {
        // an article dropped next to a folder goes first among the articles; a folder next to an article — last among the folders
        at = activeType === 'article' ? 0 : rest.length;
    }
    const ordered = [...rest.slice(0, at), active, ...rest.slice(at)];
    const currentParent = activeType === 'folder'
        ? parentOf(index.folderById, (active as KnowledgeFolder).parent_id)
        : parentOf(index.folderById, (active as KnowledgeArticle).folder_id);
    if (currentParent === newParent && siblings.map(s => s.id).join() === ordered.map(s => s.id).join()) return null;
    return ordered.map((item, order) => ({
        id: item.id, item_type: activeType, order, parent_id: newParent ?? undefined, is_pinned: !!item.is_pinned,
    }));
}

/** Update that moves one item to the end of `folderId` (the "העבר ל…" dialog), or null for the current folder. */
export function planMove(index: KbIndex, item: KnowledgeFolder | KnowledgeArticle, type: KbItemType, folderId: string | null): KBItemOrderUpdate[] | null {
    const current = type === 'folder'
        ? parentOf(index.folderById, (item as KnowledgeFolder).parent_id)
        : parentOf(index.folderById, (item as KnowledgeArticle).folder_id);
    if (current === folderId) return null;
    if (type === 'folder' && folderId && isInside(index.folderById, folderId, item.id)) return null;
    const siblings = type === 'folder' ? index.childFolders.get(folderId) ?? [] : index.childArticles.get(folderId) ?? [];
    const last = siblings.reduce((m, s) => Math.max(m, s.order ?? 0), -1);
    return [{ id: item.id, item_type: type, order: last + 1, parent_id: folderId ?? undefined, is_pinned: !!item.is_pinned }];
}

/** Plain text of article HTML (for content search snippets). */
export function htmlToText(html: string): string {
    if (!html) return '';
    if (typeof DOMParser !== 'undefined') {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        return (doc.body.textContent || '').replace(/\s+/g, ' ').trim();
    }
    return html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

/** Text around the first match of any query word, with an ellipsis where cut. */
export function snippet(text: string, query: string, radius = 50): string {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const lower = text.toLowerCase();
    let pos = -1;
    for (const w of words) {
        const i = lower.indexOf(w);
        if (i >= 0 && (pos < 0 || i < pos)) pos = i;
    }
    if (pos < 0) return text.slice(0, radius * 2) + (text.length > radius * 2 ? '…' : '');
    const start = Math.max(0, pos - radius);
    const end = Math.min(text.length, pos + radius);
    return (start > 0 ? '…' : '') + text.slice(start, end) + (end < text.length ? '…' : '');
}

/** Split `text` into parts marked as matching / not matching the query words (for highlighting). */
export function highlightParts(text: string, query: string): { text: string; match: boolean }[] {
    const words = query.split(/\s+/).filter(Boolean).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    if (!words.length || !text) return [{ text, match: false }];
    const re = new RegExp(`(${words.join('|')})`, 'gi');
    const whole = new RegExp(`^(?:${words.join('|')})$`, 'i');
    return text.split(re).filter(part => part !== '').map(part => ({ text: part, match: whole.test(part) }));
}

/** Local match: title, tags or folder name contains every query word. */
export function matches(query: string, ...fields: (string | undefined | null)[]): boolean {
    const hay = fields.filter(Boolean).join(' ').toLowerCase();
    return query.toLowerCase().split(/\s+/).filter(Boolean).every(w => hay.includes(w));
}
