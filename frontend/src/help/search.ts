/**
 * The search of «מרכז הידע» — in the browser, over every article's title, tags, summary and sections. Hebrew-aware:
 * - niqqud and quotes are ignored, final letters (ך ם ן ף ץ) equal the regular ones, Latin is case-free;
 * - a word matches the beginning of a word («הרשא» → «הרשאות»), also after a one-letter prefix (ו ה ב ל מ ש כ) on
 *   either side («ברישיונות» ↔ «רישיונות», «והגדרות» → «הגדרות»);
 * - SYNONYMS widen a word («סיסמא» → «סיסמה», «login» → «כניסה»…);
 * - every word of the query must be found in the article (in its fields or one section); title > tags > heading >
 *   summary > text; a section that holds the words is the result (it opens at its heading);
 * - nothing found → «האם התכוונתם» from the vocabulary (one or two letters apart).
 */
import type { HelpArticle } from './content';

const FINALS: Record<string, string> = { 'ך': 'כ', 'ם': 'מ', 'ן': 'נ', 'ף': 'פ', 'ץ': 'צ' };
const PREFIX = new Set(['ו', 'ה', 'ב', 'ל', 'מ', 'ש', 'כ']);

export const normalize = (s: string) => (s || '').toLowerCase()
    .replace(/[֑-ׇ]/g, '')
    .replace(/[ךםןףץ]/g, c => FINALS[c])
    .replace(/[«»"'`״׳]/g, '')
    .replace(/[^0-9a-zא-ת]+/g, ' ')
    .trim();

export const words = (s: string) => normalize(s).split(' ').filter(Boolean);

/** the word and, for a Hebrew word with a one-letter prefix, the word without it (and without two: «וה», «שב»…) */
export function stems(w: string): string[] {
    const out = [w];
    if (w.length >= 4 && PREFIX.has(w[0])) out.push(w.slice(1));
    if (w.length >= 5 && PREFIX.has(w[0]) && PREFIX.has(w[1])) out.push(w.slice(2));
    return out;
}

// both directions are applied; keys and values are normalized on load
const SYNONYMS_RAW: [string, string[]][] = [
    ['סיסמא', ['סיסמה']], ['password', ['סיסמה']], ['login', ['כניסה', 'התחברות']], ['התחברות', ['כניסה']], ['logout', ['יציאה', 'התנתקות']],
    ['2fa', ['דו שלבי', 'duo']], ['mfa', ['דו שלבי', 'duo']], ['רשיון', ['רישיון']], ['רשיונות', ['רישיונות']], ['license', ['רישיון', 'רישיונות']],
    ['licence', ['רישיון', 'רישיונות']], ['מייל', ['דואר', 'אימייל']], ['email', ['מייל', 'דואר']], ['mail', ['דואר', 'מייל']], ['אימייל', ['מייל']],
    ['permission', ['הרשאה', 'הרשאות']], ['הרשאה', ['הרשאות']], ['user', ['משתמש']], ['users', ['משתמשים']], ['group', ['קבוצה']],
    ['backup', ['גיבוי']], ['גיבוי', ['backup']], ['firewall', ['פיירוול']], ['fortigate', ['פיירוול']], ['פיירוול', ['firewall', 'fortigate']],
    ['domain', ['דומיין']], ['דומיין', ['domain']], ['customer', ['לקוח']], ['לקוח', ['חברה']], ['חברה', ['לקוח']], ['company', ['חברה']],
    ['ticket', ['קריאה']], ['טיקט', ['קריאה']], ['קריאה', ['טיקט']], ['תקלה', ['בעיה', 'שגיאה']], ['בעיה', ['תקלה', 'שגיאה']], ['error', ['שגיאה']],
    ['employee', ['עובד']], ['עובד', ['איש קשר']], ['contact', ['איש קשר']], ['subscription', ['מנוי']], ['מנוי', ['subscription']],
    ['invoice', ['חשבונית']], ['חשבונית', ['invoice']], ['settings', ['הגדרות']], ['הגדרה', ['הגדרות']], ['alert', ['התראה']], ['התראה', ['התראות']],
    ['notification', ['התראה', 'פעמון']], ['bell', ['פעמון']], ['search', ['חיפוש']], ['kb', ['מאגר מידע']], ['knowledge', ['מאגר מידע']],
    ['ssl', ['תעודה']], ['certificate', ['תעודה']], ['תעודה', ['ssl']], ['vpn', ['vpn']], ['m365', ['microsoft 365']], ['office', ['microsoft 365']],
    ['azure', ['entra']], ['ad', ['active directory']], ['ldap', ['active directory']], ['whatsapp', ['וואטסאפ']], ['וואטסאפ', ['whatsapp']],
    ['priority', ['פריוריטי']], ['פריוריטי', ['priority']], ['cdata', ['c data']], ['סי דאטה', ['c data']], ['acronis', ['אקרוניס']], ['אקרוניס', ['acronis']],
    ['screenconnect', ['screen connect']], ['remote', ['מרחוק']], ['cloudflare', ['גישה מרחוק']], ['diagram', ['דיאגרמה']], ['drawio', ['דיאגרמה']],
    ['creator', ['קריאייטור', 'מנהל ראשי']], ['admin', ['ניהול', 'מנהל']], ['מנהל', ['ניהול']], ['delete', ['מחיקה']], ['מחיקה', ['מחיקת', 'הסרה']],
    ['import', ['ייבוא']], ['ייבוא', ['יבוא']], ['יבוא', ['ייבוא']], ['export', ['ייצוא']], ['excel', ['אקסל']], ['אקסל', ['excel']],
    ['sync', ['סנכרון']], ['סינכרון', ['סנכרון']], ['סנכרון', ['sync']], ['webhook', ['וובהוק']], ['token', ['טוקן']], ['טוקן', ['token']],
];
const SYN = new Map<string, string[][]>();
for (const [k, vs] of SYNONYMS_RAW) {
    const nk = normalize(k);
    for (const v of vs) {
        const nv = words(v);
        SYN.set(nk, [...(SYN.get(nk) || []), nv]);
        if (nv.length === 1) SYN.set(nv[0], [...(SYN.get(nv[0]) || []), [nk]]);
    }
}

/* ---------- the index ---------- */

interface Field { words: string[]; weight: number }
interface Doc { article: HelpArticle; anchor: string | null; heading: string | null; text: string; fields: Field[] }
const W = { title: 12, tags: 8, heading: 6, summary: 4, text: 1 };

let DOCS: Doc[] = [];
let VOCAB: string[] = [];

export function buildIndex(articles: HelpArticle[]) {
    const docs: Doc[] = [];
    const vocab = new Set<string>();
    for (const a of articles) {
        const head: Field[] = [{ words: words(a.title), weight: W.title }, { words: words(a.tags.join(' ')), weight: W.tags }, { words: words(a.summary), weight: W.summary }];
        docs.push({ article: a, anchor: null, heading: null, text: a.intro || a.summary, fields: [...head, { words: words(a.intro), weight: W.text }] });
        for (const s of a.sections) docs.push({ article: a, anchor: s.anchor, heading: s.title, text: s.text,
            fields: [...head, { words: words(s.title), weight: W.heading }, { words: words(s.text), weight: W.text }] });
        for (const d of docs.slice(-1 - a.sections.length)) for (const f of d.fields) for (const w of f.words) if (w.length > 2) vocab.add(w);
    }
    DOCS = docs;
    VOCAB = [...vocab];
}

/** the alternatives of one query word: itself, without a prefix, its synonyms (each may be several words) */
function alternatives(q: string): string[][] {
    const out: string[][] = stems(q).map(s => [s]);
    for (const s of stems(q)) for (const syn of SYN.get(s) || []) out.push(syn);
    return out;
}

/** how well a word of the text matches a query form: the beginning of the word, or after its own prefix */
function wordHit(w: string, q: string): number {
    if (w.startsWith(q)) return w.length === q.length ? 1 : 0.8;
    if (w.length >= 4 && PREFIX.has(w[0]) && w.slice(1).startsWith(q)) return 0.6;
    return 0;
}

function fieldScore(f: Field, alt: string[]): number {
    if (alt.length === 1) {
        let best = 0, count = 0;
        for (const w of f.words) { const h = wordHit(w, alt[0]); if (h) { best = Math.max(best, h); count++; } }
        return best ? f.weight * best * (f.weight === W.text ? Math.min(1 + Math.log2(count), 4) : 1) : 0;
    }
    // a phrase (a multi-word synonym): consecutive words
    for (let i = 0; i + alt.length <= f.words.length; i++) {
        if (alt.every((q, j) => wordHit(f.words[i + j], q))) return f.weight * 0.9;
    }
    return 0;
}

export interface HelpHit { article: HelpArticle; anchor: string | null; heading: string | null; snippet: string; score: number; terms: string[] }

const minQ = (q: string) => /[a-z]/.test(q) ? 2 : 1;

export function search(query: string, limit = 60): { hits: HelpHit[]; suggestion: string | null } {
    const qs = words(query).filter(q => q.length >= minQ(q));
    if (!qs.length) return { hits: [], suggestion: null };
    const alts = qs.map(alternatives);
    const terms = [...new Set(alts.flat(2))];
    const best = new Map<string, HelpHit>();          // one result per article section, the best sections first
    for (const d of DOCS) {
        let score = 0, ok = true;
        for (const alt of alts) {
            let s = 0;
            for (const a of alt) for (const f of d.fields) s = Math.max(s, fieldScore(f, a));
            if (!s) { ok = false; break; }
            score += s;
        }
        if (!ok) continue;
        const key = `${d.article.key}#${d.anchor || ''}`;
        best.set(key, { article: d.article, anchor: d.anchor, heading: d.heading, snippet: snippet(d.text, terms), score: score + (d.anchor ? 0 : 0.5), terms });
    }
    // an article's own record vs its sections: keep the article and its 2 best sections
    const byArticle = new Map<string, HelpHit[]>();
    for (const h of [...best.values()].sort((a, b) => b.score - a.score)) {
        const l = byArticle.get(h.article.key) || [];
        if (l.length < 3) l.push(h);
        byArticle.set(h.article.key, l);
    }
    const hits = [...byArticle.values()].sort((a, b) => b[0].score - a[0].score).flat().slice(0, limit);
    return { hits, suggestion: hits.length ? null : suggest(qs) };
}

/** a short piece of the text around the first matching word */
export function snippet(text: string, terms: string[], size = 170): string {
    if (!text) return '';
    const n = normalize(text);
    let at = -1;
    for (const t of terms) {
        const m = new RegExp(`(^| )(?:[והבלמשכ])?${t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`).exec(n);
        if (m && (at < 0 || m.index < at)) at = m.index;
    }
    if (at < 0) return text.slice(0, size) + (text.length > size ? '…' : '');
    // the normalized text is about as long as the text (niqqud / quotes aside) — good enough to place the window
    const start = Math.max(0, at - 50);
    const piece = text.slice(start, start + size);
    return `${start > 0 ? '…' : ''}${piece.replace(/^\S*\s/, start > 0 ? '' : '$&')}${start + size < text.length ? '…' : ''}`;
}

/** for highlighting: a RegExp of the matched forms in the original text (final letters either way) */
export function highlighter(terms: string[]): RegExp | null {
    const forms = terms.filter(t => t.length >= 2).map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
        .replace(/[כמנפצ]/g, c => `[${c}${({ 'כ': 'ך', 'מ': 'ם', 'נ': 'ן', 'פ': 'ף', 'צ': 'ץ' } as Record<string, string>)[c]}]`).replace(/ /g, '\\s+'));
    return forms.length ? new RegExp(`(${forms.sort((a, b) => b.length - a.length).join('|')})`, 'gi') : null;
}

function distance(a: string, b: string, max: number): number {
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
        const cur = [i];
        for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (Math.min(...cur) > max) return max + 1;
        prev = cur;
    }
    return prev[b.length];
}

const TO_FINAL: Record<string, string> = { 'כ': 'ך', 'מ': 'ם', 'נ': 'ן', 'פ': 'ף', 'צ': 'ץ' };
/** a vocabulary word as people write it (the final letter back) */
const display = (w: string) => (/[\u05D0-\u05EA]$/.test(w) && TO_FINAL[w[w.length - 1]] ? w.slice(0, -1) + TO_FINAL[w[w.length - 1]] : w);

function suggest(qs: string[]): string | null {
    let changed = false;
    const out = qs.map(q => {
        if (q.length < 3 || stems(q).some(s => VOCAB.some(w => w.startsWith(s)))) return q;
        let best: string | null = null, bd = 99;
        for (const s of stems(q)) {                          // with and without a prefix
            const max = s.length >= 7 ? 2 : 1;
            for (const w of VOCAB) {
                const d = distance(s, w.slice(0, Math.max(s.length, Math.min(w.length, s.length + 1))), max);
                if (d <= max && d < bd) { bd = d; best = w; }
            }
        }
        if (best) { changed = true; return best; }
        return q;
    });
    return changed ? out.map(display).join(' ') : null;
}
