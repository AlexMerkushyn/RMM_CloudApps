import { describe, expect, it } from 'vitest';
import type { KnowledgeArticle, KnowledgeFolder } from '../../api/client';
import {
    buildIndex, dropPosition, folderPath, highlightParts, isInside, matches, planDrop, planMove, snippet, visibleRows,
} from './kbTree';

const F = (id: string, parent_id?: string, order = 0, name = id): KnowledgeFolder =>
    ({ id, parent_id, name, order, is_pinned: false, company_id: 'c', created_at: '' });
const A = (id: string, folder_id?: string, order = 0, title = id): KnowledgeArticle =>
    ({ id, folder_id, title, order, content: '', tags: [], company_id: 'c', created_at: '' });

// root ─ f1 ─ f2 ─ a3
//      │     └ a2
//      └ a1
const folders = [F('f1'), F('f2', 'f1')];
const articles = [A('a1'), A('a2', 'f1'), A('a3', 'f2')];

describe('kbTree index', () => {
    it('groups, orders and counts articles recursively', () => {
        const idx = buildIndex(folders, articles);
        expect(idx.childFolders.get(null)!.map(f => f.id)).toEqual(['f1']);
        expect(idx.articleCount.get('f1')).toBe(2);
        expect(idx.articleCount.get('f2')).toBe(1);
    });

    it('shows orphans and cycles at the top level instead of losing them', () => {
        const idx = buildIndex([F('x', 'missing'), F('p', 'q'), F('q', 'p')], [A('o', 'gone')]);
        const top = idx.childFolders.get(null)!.map(f => f.id).sort();
        expect(top).toContain('x');
        expect(top.some(id => id === 'p' || id === 'q')).toBe(true);
        expect(idx.childArticles.get(null)!.map(a => a.id)).toEqual(['o']);
    });

    it('paths, descendants and visible rows', () => {
        const idx = buildIndex(folders, articles);
        expect(folderPath(idx.folderById, 'f2').map(f => f.id)).toEqual(['f1', 'f2']);
        expect(isInside(idx.folderById, 'f2', 'f1')).toBe(true);
        expect(isInside(idx.folderById, 'f1', 'f2')).toBe(false);
        expect(visibleRows(idx, new Set()).map(r => r.id)).toEqual(['f1', 'a1']);
        expect(visibleRows(idx, new Set(['f1', 'f2'])).map(r => `${r.id}:${r.depth}`)).toEqual(['f1:0', 'f2:1', 'a3:2', 'a2:1', 'a1:0']);
    });
});

describe('kbTree drag and drop', () => {
    it('drop position from the pointer height', () => {
        expect(dropPosition('folder', 102, 100, 40)).toBe('before');
        expect(dropPosition('folder', 120, 100, 40)).toBe('inside');
        expect(dropPosition('folder', 138, 100, 40)).toBe('after');
        expect(dropPosition('article', 110, 100, 40)).toBe('before');
        expect(dropPosition('article', 130, 100, 40)).toBe('after');
    });

    it('never moves a folder into itself or its descendant', () => {
        const idx = buildIndex(folders, articles);
        expect(planDrop(idx, articles, 'f1', 'folder', { id: 'f2', type: 'folder', position: 'inside' })).toBeNull();
        expect(planDrop(idx, articles, 'f1', 'folder', { id: 'a3', type: 'article', position: 'before' })).toBeNull();
        expect(planMove(idx, folders[0], 'folder', 'f2')).toBeNull();
    });

    it('nests into a folder and reorders among items of the same type', () => {
        const idx = buildIndex(folders, articles);
        const into = planDrop(idx, articles, 'a1', 'article', { id: 'f2', type: 'folder', position: 'inside' })!;
        expect(into.map(u => [u.id, u.parent_id, u.order])).toEqual([['a3', 'f2', 0], ['a1', 'f2', 1]]);
        const before = planDrop(idx, articles, 'a1', 'article', { id: 'a2', type: 'article', position: 'before' })!;
        expect(before.map(u => u.id)).toEqual(['a1', 'a2']);
        expect(before.every(u => u.parent_id === 'f1')).toBe(true);
        const up = planDrop(idx, articles, 'f2', 'folder', { id: 'f1', type: 'folder', position: 'after' })!;
        expect(up.map(u => [u.id, u.parent_id ?? null])).toEqual([['f1', null], ['f2', null]]);
        // no change → nothing to send
        expect(planDrop(idx, articles, 'a2', 'article', { id: 'f1', type: 'folder', position: 'inside' })).toBeNull();
        expect(planMove(idx, articles[1], 'article', 'f1')).toBeNull();
        expect(planMove(idx, articles[1], 'article', null)).toEqual([{ id: 'a2', item_type: 'article', order: 1, parent_id: undefined, is_pinned: false }]);
    });
});

describe('kbTree search helpers', () => {
    it('matches every word in title, tags or folder', () => {
        expect(matches('vpn הגדרות', 'הגדרות VPN', 'network')).toBe(true);
        expect(matches('vpn printer', 'הגדרות VPN')).toBe(false);
    });

    it('snippet and highlight', () => {
        const text = 'a'.repeat(100) + ' password reset steps ' + 'b'.repeat(100);
        const s = snippet(text, 'reset', 20);
        expect(s.startsWith('…') && s.endsWith('…') && s.includes('reset')).toBe(true);
        expect(highlightParts('Reset the VPN', 'vpn reset')).toEqual([
            { text: 'Reset', match: true }, { text: ' the ', match: false }, { text: 'VPN', match: true },
        ]);
        expect(highlightParts('a.b', '.')).toEqual([{ text: 'a', match: false }, { text: '.', match: true }, { text: 'b', match: false }]);
    });
});
