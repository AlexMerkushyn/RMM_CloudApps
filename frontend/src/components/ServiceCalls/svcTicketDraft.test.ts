import { beforeAll, describe, expect, it, vi } from 'vitest';
import { readDraft, saveDraft } from './svcTicketDraft';

const store = new Map<string, string>();
beforeAll(() => {
    vi.stubGlobal('window', { sessionStorage: {
        getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); }, removeItem: (k: string) => { store.delete(k); },
    } });
});

describe('svcTicketDraft', () => {
    it('a draft of one ticket comes back, the files from memory, another ticket stays empty', () => {
        const f = new File(['x'], 'a.txt');
        saveDraft('SC1', { text: { reply: 'שלום', note: '' }, files: [f], byMail: true, tab: 'chat', mode: 'reply' });
        const d = readDraft('SC1');
        expect(d.text.reply).toBe('שלום');
        expect(d.files[0]).toBe(f);
        expect(d.byMail).toBe(true);
        expect(readDraft('SC2').text.reply).toBe('');
    });

    it('the text parts survive in sessionStorage (a reload), never the files; an emptied draft is removed', () => {
        saveDraft('SC3', { text: { reply: '', note: 'הערה' }, mode: 'note', files: [new File(['x'], 'b.txt')] });
        const kept = JSON.parse(store.get('svc-draft:SC3') || '{}');
        expect(kept.text.note).toBe('הערה');
        expect(kept.files).toBeUndefined();
        saveDraft('SC3', { text: { reply: '', note: '' }, mode: undefined, files: [] });
        expect(store.has('svc-draft:SC3')).toBe(false);
    });
});
