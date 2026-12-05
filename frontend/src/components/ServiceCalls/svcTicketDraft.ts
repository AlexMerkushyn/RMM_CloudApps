/** What a person started in a ticket and did not send yet (owner 2026-12-04): the side panel and «דף מלא» are two different screens —
 *  the reply / note text, the mentions, the files picked for the reply, «שליחה כמייל ללקוח» and the open tab / writing mode move with
 *  the ticket from one to the other and back. Kept per ticket in this browser tab: in memory (the files can only live there) and the
 *  text parts also in sessionStorage, so a reload keeps them too. A sent text is cleared by the composer itself. Unit tests:
 *  svcTicketDraft.test.ts */
export type DraftMention = { user_id: string; name: string; kind: 'info' | 'answer'; due: string };
export interface TicketDraft {
    text: { reply: string; note: string };
    ms: DraftMention[];
    files: File[];
    byMail: boolean;
    tab?: string;
    mode?: 'reply' | 'note';
}

const KEY = 'svc-draft:';
const mem = new Map<string, TicketDraft>();

const empty = (): TicketDraft => ({ text: { reply: '', note: '' }, ms: [], files: [], byMail: false });

export const readDraft = (docno: string): TicketDraft => {
    const got = mem.get(docno);
    if (got) return got;
    try {
        const raw = window.sessionStorage.getItem(KEY + docno);
        if (raw) {
            const x = JSON.parse(raw) as Partial<TicketDraft>;
            return { ...empty(), ...x, text: { ...empty().text, ...(x.text || {}) }, ms: Array.isArray(x.ms) ? x.ms : [], files: [] };
        }
    } catch { /* no storage — memory only */ }
    return empty();
};

const isEmpty = (d: TicketDraft) => !d.text.reply && !d.text.note && !d.ms.length && !d.files.length && !d.byMail && !d.tab && !d.mode;

export const saveDraft = (docno: string, patch: Partial<TicketDraft>) => {
    const d = { ...readDraft(docno), ...patch };
    if (isEmpty(d)) mem.delete(docno); else mem.set(docno, d);
    try {
        if (isEmpty(d)) window.sessionStorage.removeItem(KEY + docno);
        else window.sessionStorage.setItem(KEY + docno, JSON.stringify({ text: d.text, ms: d.ms, byMail: d.byMail, tab: d.tab, mode: d.mode }));
    } catch { /* full / blocked storage — memory still has it */ }
};
