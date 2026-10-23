import { describe, expect, it } from 'vitest';
import type { HelpArticle } from './content';
import { buildIndex, normalize, search, stems } from './search';

const art = (key: string, title: string, tags: string[], sections: [string, string][]): HelpArticle => ({
    key, category: key.split('/')[0], slug: key.split('/')[1], title, summary: '', order: 10, tags, routes: [], permissions: [], modules: [], link: null,
    body: '', intro: '', words: 100, sections: sections.map(([t, x]) => ({ anchor: t.replace(/\s+/g, '-'), title: t, depth: 2, text: x })),
});

describe('help search', () => {
    buildIndex([
        art('cdata/subscriptions', 'מנויים', ['רישיונות', 'NCE'], [['שינוי כמות', 'משנים את מספר הרישיונות במנוי'], ['ביטול', 'ביטול המנוי ב-C-Data']]),
        art('start/login', 'כניסה לפורטל', ['סיסמה', 'Duo'], [['שכחתי סיסמה', 'מקבלים קישור במייל']]),
    ]);

    it('normalizes final letters, niqqud and quotes', () => {
        expect(normalize('רישיוֹן «חדש»')).toBe('רישיונ חדש');
        expect(stems('והרישיונות')).toEqual(['והרישיונות', 'הרישיונות', 'רישיונות']);
    });
    it('finds Hebrew words with a prefix, by the beginning of a word, and opens the section', () => {
        const r = search('ברישיון').hits;
        expect(r[0].article.key).toBe('cdata/subscriptions');
        expect(search('כמות').hits[0].anchor).toBe('שינוי-כמות');
    });
    it('every word must match; synonyms and English work', () => {
        expect(search('סיסמא').hits[0].article.key).toBe('start/login');
        expect(search('password').hits[0].article.key).toBe('start/login');
        expect(search('סיסמה מנויים').hits).toEqual([]);
    });
    it('suggests a close word when nothing is found', () => {
        const r = search('ביטל המניים');
        expect(r.hits).toEqual([]);
        expect(r.suggestion).toBe('ביטול מנויים');
    });
});
