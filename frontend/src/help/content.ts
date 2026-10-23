/**
 * «מרכז הידע»: the articles (src/help/articles/<category>/<slug>.md, format src/help/README.md) — loaded with the help
 * chunk, parsed once: the header, the sections (## / ###) with their anchors for the table of contents and the search,
 * the HTML (marked + DOMPurify; links to other articles stay in the help window, links to portal screens open a new tab).
 */
import DOMPurify from 'dompurify';
import { Marked, type Tokens } from 'marked';
import { CATEGORIES } from './categories';

export interface HelpSection { anchor: string; title: string; depth: number; text: string }
export interface HelpArticle {
    key: string;            // "<category>/<slug>"
    category: string;
    slug: string;
    title: string;
    summary: string;
    order: number;
    tags: string[];
    routes: string[];
    permissions: string[];
    modules: string[];
    link: string | null;
    body: string;           // the Markdown without the header
    intro: string;          // the text before the first heading (plain)
    sections: HelpSection[];
    words: number;
}

const RAW = import.meta.glob('./articles/*/*.md', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

// keep in sync with scripts/help-check.mjs
const plain = (s: string) => s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/<[^>]+>/g, '').replace(/[*_`]/g, '');
export const anchorOf = (s: string) => plain(s).trim().toLowerCase()
    .replace(/[\u0591-\u05C7]/g, '')
    .replace(/[«»"'`״׳.,:;!?()[\]{}<>/\\|@#$%^&*+=~]/g, '')
    .replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');

const list = (v?: string) => (v || '').split(',').map(x => x.trim()).filter(Boolean);

/** Markdown → plain text for the search and the snippets */
export const toPlain = (md: string) => md
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/^>\s*\[![A-Za-z]+\]\s*$/gm, ' ')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/<\/?kbd>/g, '')
    .replace(/^\s*\|?[\s:|-]+\|?\s*$/gm, ' ')          // table separator rows
    .replace(/[|>#*_`]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

function parse(path: string, raw: string): HelpArticle | null {
    const m = /\/articles\/([a-z0-9-]+)\/([a-z0-9-]+)\.md$/.exec(path);
    if (!m) return null;
    const text = raw.replace(/\r\n/g, '\n');
    const h = /^---\n([\s\S]*?)\n---\n/.exec(text);
    const head: Record<string, string> = {};
    for (const line of (h?.[1] || '').split('\n')) {
        const i = line.indexOf(':');
        if (i > 0) head[line.slice(0, i).trim()] = line.slice(i + 1).trim();
    }
    const body = h ? text.slice(h[0].length) : text;
    // sections: split at ## / ### outside code fences
    const sections: HelpSection[] = [];
    const seen: Record<string, number> = {};
    let fence = false, current: HelpSection | null = null;
    const intro: string[] = [];
    for (const line of body.split('\n')) {
        if (/^\s*```/.test(line)) fence = !fence;
        const hm = !fence && /^(#{2,4})\s+(.+?)\s*#*$/.exec(line);
        if (hm) {
            let anchor = anchorOf(hm[2]);
            seen[anchor] = (seen[anchor] || 0) + 1;
            if (seen[anchor] > 1) anchor = `${anchor}-${seen[anchor]}`;
            current = { anchor, title: plain(hm[2]).trim(), depth: hm[1].length, text: '' };
            sections.push(current);
        } else if (current) current.text += `${line}\n`;
        else intro.push(line);
    }
    for (const s of sections) s.text = toPlain(s.text);
    const introText = toPlain(intro.join('\n'));
    return {
        key: `${m[1]}/${m[2]}`, category: m[1], slug: m[2], title: head.title || m[2], summary: head.summary || '', order: Number(head.order) || 999,
        tags: list(head.tags), routes: list(head.routes), permissions: list(head.permissions), modules: list(head.modules), link: head.link || null,
        body, intro: introText, sections, words: toPlain(body).split(' ').length,
    };
}

const catOrder = Object.fromEntries(CATEGORIES.map((c, i) => [c.id, i]));
export const ARTICLES: HelpArticle[] = Object.entries(RAW).map(([p, r]) => parse(p, r)).filter((a): a is HelpArticle => !!a)
    .sort((a, b) => (catOrder[a.category] ?? 99) - (catOrder[b.category] ?? 99) || a.order - b.order || a.title.localeCompare(b.title, 'he'));
const BY_KEY = new Map(ARTICLES.map(a => [a.key, a]));

export const articleBy = (category: string, slug: string) => BY_KEY.get(`${category}/${slug}`);
export const articlesOf = (category: string) => ARTICLES.filter(a => a.category === category);

/** the neighbours inside the category (previous / next) */
export const neighbours = (a: HelpArticle) => {
    const list_ = articlesOf(a.category);
    const i = list_.findIndex(x => x.key === a.key);
    return { prev: i > 0 ? list_[i - 1] : null, next: i >= 0 && i < list_.length - 1 ? list_[i + 1] : null };
};

/** the article of a portal screen: the most specific `routes` pattern that matches the address («:id» = one part) */
export function contextArticle(path: string): HelpArticle | null {
    let best: { a: HelpArticle; score: number } | null = null;
    const clean = (path || '').split(/[?#]/)[0].replace(/\/+$/, '') || '/';
    for (const a of ARTICLES) {
        for (const r of a.routes) {
            const pattern = r.replace(/\/+$/, '');
            const rx = new RegExp(`^${pattern.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/:[a-z_]+/gi, '[^/]+').replace(/\*/g, '.*')}(?:/.*)?$`);
            if (rx.test(clean)) {
                const score = pattern.split('/').filter(Boolean).length * 10 + (pattern.includes(':') ? 0 : 1);
                if (!best || score > best.score) best = { a, score };
            }
        }
    }
    return best?.a || null;
}

/* ---------- rendering ---------- */

const CALLOUT: Record<string, string> = { TIP: 'טיפ', NOTE: 'הערה', IMPORTANT: 'חשוב', WARNING: 'זהירות' };
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function renderer() {
    const seen: Record<string, number> = {};
    const md = new Marked({ gfm: true, breaks: false });
    md.use({
        renderer: {
            heading(this: { parser: { parseInline: (t: Tokens.Generic[]) => string } }, t: Tokens.Heading) {
                const inner = this.parser.parseInline(t.tokens);
                let a = anchorOf(t.text);
                seen[a] = (seen[a] || 0) + 1;
                if (seen[a] > 1) a = `${a}-${seen[a]}`;
                const level = Math.min(Math.max(t.depth, 2), 4);
                return `<h${level} id="${esc(a)}" class="help-h">${inner}<a class="help-anchor" href="#${esc(a)}" aria-label="קישור לסעיף">#</a></h${level}>\n`;
            },
            blockquote(this: { parser: { parse: (t: Tokens.Generic[]) => string } }, t: Tokens.Blockquote) {
                let inner = this.parser.parse(t.tokens);
                const m = /^\s*<p>\s*%%CALLOUT:([A-Z]+)%%\s*(?:<br>)?/.exec(inner);
                if (!m) return `<blockquote>${inner}</blockquote>\n`;
                inner = inner.replace(m[0], '<p>').replace(/<p>\s*<\/p>/, '');
                const k = m[1].toLowerCase();
                return `<div class="help-callout help-callout-${k}"><div class="help-callout-title">${CALLOUT[m[1]] || ''}</div>${inner}</div>\n`;
            },
            link(this: { parser: { parseInline: (t: Tokens.Generic[]) => string } }, t: Tokens.Link) {
                const text = this.parser.parseInline(t.tokens);
                const href = t.href || '';
                if (href.startsWith('/help') || href.startsWith('#')) return `<a href="${esc(href)}" data-help-link="1">${text}</a>`;
                if (href.startsWith('/')) return `<a href="${esc(href)}" target="_blank" rel="noopener" class="help-portal-link">${text}</a>`;
                return `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${text}</a>`;
            },
            codespan(t: Tokens.Codespan) {
                return `<code dir="ltr">${t.text}</code>`;
            },
            table(this: { parser: { parseInline: (t: Tokens.Generic[]) => string } }, t: Tokens.Table) {
                const cell = (c: Tokens.TableCell, tag: string) => `<${tag}>${this.parser.parseInline(c.tokens)}</${tag}>`;
                const head = `<tr>${t.header.map(c => cell(c, 'th')).join('')}</tr>`;
                const rows = t.rows.map(r => `<tr>${r.map(c => cell(c, 'td')).join('')}</tr>`).join('');
                return `<div class="help-table"><table><thead>${head}</thead><tbody>${rows}</tbody></table></div>\n`;
            },
        },
    });
    return md;
}

const html = new Map<string, string>();

/** the article's HTML (cached), sanitized */
export function renderArticle(a: HelpArticle): string {
    const cached = html.get(a.key);
    if (cached) return cached;
    const src = a.body.replace(/^(\s*>\s*)\[!([A-Za-z]+)\]\s*$/gm, (_m, p, k) => `${p}%%CALLOUT:${String(k).toUpperCase()}%%`);
    const out = DOMPurify.sanitize(renderer().parse(src) as string, {
        ADD_ATTR: ['target', 'data-help-link'], ALLOWED_TAGS: ['h2', 'h3', 'h4', 'p', 'a', 'ul', 'ol', 'li', 'strong', 'em', 'code', 'pre', 'blockquote', 'div',
            'table', 'thead', 'tbody', 'tr', 'th', 'td', 'hr', 'br', 'kbd', 'del', 'span'],
    });
    html.set(a.key, out);
    return out;
}

/** «מי יכול להשתמש»: does the reader have one of the permissions and the module on? */
export function availableTo(a: HelpArticle, can: (key: string) => boolean, moduleOn: (key: string) => boolean): boolean {
    if (a.modules.some(m => !moduleOn(m))) return false;
    return !a.permissions.length || a.permissions.some(can);
}
