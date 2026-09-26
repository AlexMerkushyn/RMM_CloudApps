import DOMPurify from 'dompurify';
import { containsHebrew } from './rtlDetection';
import { lowlight } from './lowlight';

/**
 * HTML helpers shared by the article renderer and the TipTap editor (KB + KMS).
 *
 * - sanitizeArticleHtml: client-side safety net (the backend sanitizes on save as well)
 * - normalizeNbsp: Quill 2 stores every space as &nbsp;, which prevents word wrapping
 * - prepareHtmlForEditor: converts Quill-era markup and wraps what the editor cannot hold into "HTML blocks"
 * - renderArticleHtml: final HTML for read mode (direction per block, code/table wrappers)
 */

export const HTML_BLOCK_CLASS = 'kb-html-block';

const PURIFY_CONFIG = {
    FORBID_TAGS: ['style', 'script', 'form', 'input', 'button', 'textarea', 'select', 'option', 'iframe', 'object', 'embed'],
    FORBID_ATTR: ['contenteditable'],
    ADD_ATTR: ['target'],
};

export const sanitizeArticleHtml = (html: string): string =>
    DOMPurify.sanitize(html || '', PURIFY_CONFIG) as unknown as string;

const PRESERVE_WS = new Set(['PRE', 'CODE', 'KBD', 'SAMP']);

const insidePreformatted = (node: Node): boolean => {
    let el = node.parentElement;
    while (el) {
        if (PRESERVE_WS.has(el.tagName)) return true;
        el = el.parentElement;
    }
    return false;
};

/** Single &nbsp; between words -> normal space (runs of 2+ are kept as intentional spacing). */
const normalizeNbspIn = (node: Node) => {
    node.childNodes.forEach(child => {
        if (child.nodeType === Node.TEXT_NODE) {
            const text = child.nodeValue || '';
            if (text.includes('\u00a0') && !insidePreformatted(child)) {
                child.nodeValue = text.replace(/(?<![\u00a0 ])\u00a0(?![\u00a0 ])/g, ' ');
            }
        } else if (child.nodeType === Node.ELEMENT_NODE && !PRESERVE_WS.has((child as Element).tagName)) {
            normalizeNbspIn(child);
        }
    });
};

export const normalizeNbsp = (html: string): string => {
    if (!html || (!html.includes('&nbsp;') && !html.includes('\u00a0'))) return html;
    const tpl = document.createElement('template');
    tpl.innerHTML = html;
    normalizeNbspIn(tpl.content);
    return tpl.innerHTML;
};

// ---------------------------------------------------------------------------
// Editor preparation (TipTap)
// ---------------------------------------------------------------------------

const EDITOR_BLOCK_TAGS = new Set(['P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'UL', 'OL', 'LI', 'BLOCKQUOTE', 'PRE', 'HR', 'IMG', 'BR']);
const EDITOR_INLINE_TAGS = new Set(['A', 'STRONG', 'B', 'EM', 'I', 'U', 'S', 'STRIKE', 'DEL', 'SUB', 'SUP', 'SPAN', 'MARK', 'CODE', 'LABEL', 'INPUT']);
const TABLE_TAGS = new Set(['TABLE', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'TD', 'TH', 'COLGROUP', 'COL']);
// Inline styles the editor keeps (TextStyle/Highlight/TextAlign); anything else would be lost
const EDITOR_STYLE_PROPS = new Set(['color', 'background-color', 'background', 'font-size', 'font-family', 'line-height',
    'text-align', 'direction', 'width', 'height', 'min-width']);

const hasOnlyEditorStyles = (el: Element): boolean => {
    const style = (el as HTMLElement).style;
    if (!style) return true;
    for (let i = 0; i < style.length; i++) {
        if (!EDITOR_STYLE_PROPS.has(style[i])) return false;
    }
    return true;
};

const KNOWN_CLASS = /^(ql-|qlbt-|quill-better-table|language-|hljs|kb-callout|tableWrapper)/;

/** Can the TipTap schema load this node and give back equivalent HTML? */
const isEditorFriendly = (el: Element, inTable = false): boolean => {
    const tag = el.tagName;
    if (el.classList.contains(HTML_BLOCK_CLASS)) return true;
    if (tag === 'DIV' && (el.classList.contains('kb-callout') || el.classList.contains('tableWrapper'))) {
        return Array.from(el.children).every(c => isEditorFriendly(c, inTable));
    }
    if (tag === 'TABLE') {
        if (inTable) return false; // nested tables
        return Array.from(el.children).every(c => isEditorFriendly(c, true));
    }
    const allowed = EDITOR_BLOCK_TAGS.has(tag) || EDITOR_INLINE_TAGS.has(tag) || (inTable && TABLE_TAGS.has(tag))
        || (tag === 'DIV' && !el.attributes.length);
    if (!allowed) return false;
    if (!hasOnlyEditorStyles(el) || !Array.from(el.classList).every(c => KNOWN_CLASS.test(c))) return false;
    return Array.from(el.children).every(c => isEditorFriendly(c, inTable));
};

const isPlainWrapperDiv = (el: Element) =>
    el.tagName === 'DIV' && el.attributes.length === 0;

/** Quill 2 / quill-better-table markup -> semantic HTML the TipTap schema understands. */
const convertLegacyQuill = (root: DocumentFragment) => {
    root.querySelectorAll('div.ql-code-block-container').forEach(container => {
        const pre = document.createElement('pre');
        const code = document.createElement('code');
        code.textContent = Array.from(container.querySelectorAll('.ql-code-block')).map(l => l.textContent || '').join('\n');
        pre.appendChild(code);
        container.replaceWith(pre);
    });
    root.querySelectorAll('[class*="ql-align-"]').forEach(node => {
        const el = node as HTMLElement;
        const cls = Array.from(el.classList).find(c => c.startsWith('ql-align-'));
        if (cls && !el.style.textAlign) el.style.textAlign = cls.replace('ql-align-', '');
        el.classList.remove(cls!);
    });
    root.querySelectorAll('.ql-direction-rtl').forEach(el => {
        if (!el.hasAttribute('dir')) el.setAttribute('dir', 'rtl');
        el.classList.remove('ql-direction-rtl');
    });
    root.querySelectorAll('[class*="ql-indent-"]').forEach(el => {
        Array.from(el.classList).filter(c => c.startsWith('ql-indent-')).forEach(c => el.classList.remove(c));
    });
    // Old non-semantic Quill lists: <ol><li data-list="bullet">
    root.querySelectorAll('ol').forEach(ol => {
        const items = Array.from(ol.children);
        if (items.length && items.every(li => li.getAttribute('data-list') === 'bullet')) {
            const ul = document.createElement('ul');
            items.forEach(li => ul.appendChild(li));
            ol.replaceWith(ul);
        }
    });
    root.querySelectorAll('div.quill-better-table-wrapper').forEach(w => w.replaceWith(...Array.from(w.childNodes)));
    root.querySelectorAll('table.quill-better-table').forEach(t => {
        t.classList.remove('quill-better-table');
        (t as HTMLElement).style.removeProperty('width');
        t.querySelector('colgroup')?.remove();
    });
    root.querySelectorAll('p.qlbt-cell-line').forEach(p => p.classList.remove('qlbt-cell-line'));
    root.querySelectorAll('[class=""]').forEach(el => el.removeAttribute('class'));
};

/**
 * Prepare stored article HTML for the TipTap editor:
 * - Quill-era markup is converted (code blocks, alignment classes, better-table tables)
 * - top-level markup the editor schema cannot hold (styled divs, <details>, figures, nested
 *   tables...) is wrapped into <div class="kb-html-block">, an atomic, re-editable HTML block
 */
export const prepareHtmlForEditor = (html: string): string => {
    if (!html) return '';
    const tpl = document.createElement('template');
    tpl.innerHTML = normalizeNbsp(html);
    const root = tpl.content;
    convertLegacyQuill(root);

    // Unwrap plain <div> wrappers (common in pasted/imported HTML) so their children are evaluated
    let unwrapped = true;
    while (unwrapped) {
        unwrapped = false;
        Array.from(root.children).forEach(child => {
            if (isPlainWrapperDiv(child)) {
                child.replaceWith(...Array.from(child.childNodes));
                unwrapped = true;
            }
        });
    }

    Array.from(root.childNodes).forEach(node => {
        if (node.nodeType === Node.TEXT_NODE) {
            if ((node.nodeValue || '').trim()) {
                const p = document.createElement('p');
                node.replaceWith(p);
                p.appendChild(node);
            }
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return;
        const el = node as Element;
        if (isEditorFriendly(el)) return;
        const block = document.createElement('div');
        block.className = HTML_BLOCK_CLASS;
        el.replaceWith(block);
        block.appendChild(el);
    });
    return tpl.innerHTML;
};

// ---------------------------------------------------------------------------
// Read mode
// ---------------------------------------------------------------------------

// Blocks that get their own direction. List items and table cells inherit from their list/table
// so markers and columns stay aligned.
const DIR_BLOCKS = new Set(['P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'BLOCKQUOTE', 'DT', 'DD', 'FIGCAPTION', 'CAPTION', 'SUMMARY', 'UL', 'OL', 'TABLE']);

/**
 * Direction from the share of Hebrew letters, not the first strong character:
 * "VPN מוגדר לפי..." is a Hebrew sentence that merely starts with an English term.
 * Returns null for content without letters (inherits).
 */
export const blockDirection = (text: string): 'rtl' | 'ltr' | null => {
    const heb = (text.match(/[\u0590-\u05FF]/g) || []).length;
    const latin = (text.match(/[A-Za-z]/g) || []).length;
    if (!heb && !latin) return null;
    return heb >= 0.3 * (heb + latin) ? 'rtl' : 'ltr';
};

const COPY_ICON = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>';

type HastNode = { type: string; value?: string; tagName?: string; properties?: { className?: string[] }; children?: HastNode[] };

const hastToDom = (node: HastNode): Node => {
    if (node.type === 'text') return document.createTextNode(node.value || '');
    const el = document.createElement(node.tagName || 'span');
    if (node.properties?.className) el.className = node.properties.className.join(' ');
    (node.children || []).forEach(c => el.appendChild(hastToDom(c)));
    return el;
};

export const renderArticleHtml = (content: string): string => {
    if (!content) return '';
    const tpl = document.createElement('template');
    tpl.innerHTML = sanitizeArticleHtml(content);
    const root = tpl.content;
    normalizeNbspIn(root);

    // Direction per paragraph/heading/list/table from its content; explicit dir attributes win
    root.querySelectorAll('*').forEach(node => {
        const el = node as HTMLElement;
        if (el.closest('pre, code')) return;
        if (el.classList.contains('ql-direction-rtl') && !el.hasAttribute('dir')) el.setAttribute('dir', 'rtl');
        if (el.hasAttribute('dir')) {
            const d = el.getAttribute('dir')!.toLowerCase();
            el.setAttribute('dir', d === 'rtl' || d === 'ltr' ? d : 'auto');
            return;
        }
        // Paragraphs inside list items / table cells follow their list or table (same rule as the editor)
        if (DIR_BLOCKS.has(el.tagName) && !(el.tagName !== 'UL' && el.tagName !== 'OL' && el.tagName !== 'TABLE' && el.parentElement?.closest('li, td, th'))) {
            const dir = blockDirection(el.textContent || '');
            if (dir) el.setAttribute('dir', dir);
        }
    });

    // Code blocks: Quill 2 containers -> <pre>, then wrap with a copy button (handled by delegation in the renderer)
    root.querySelectorAll('div.ql-code-block-container').forEach(container => {
        const pre = document.createElement('pre');
        pre.textContent = Array.from(container.querySelectorAll('.ql-code-block')).map(l => l.textContent || '').join('\n');
        container.replaceWith(pre);
    });
    // Syntax highlighting for code blocks with a language (same engine as the editor)
    root.querySelectorAll('pre > code[class*="language-"]').forEach(code => {
        const lang = Array.from(code.classList).find(c => c.startsWith('language-'))?.slice(9) || '';
        if (!lowlight.registered(lang)) return;
        const tree = lowlight.highlight(lang, code.textContent || '');
        code.replaceChildren(...tree.children.map(hastToDom));
        code.classList.add('hljs');
    });
    root.querySelectorAll('pre').forEach(pre => {
        pre.setAttribute('dir', 'ltr');
        if (pre.parentElement?.classList.contains('code-block-wrapper')) return;
        const wrapper = document.createElement('div');
        wrapper.className = 'code-block-wrapper';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'copy-code-btn';
        btn.setAttribute('aria-label', 'העתק קוד');
        btn.setAttribute('title', 'העתק');
        btn.innerHTML = COPY_ICON;
        pre.replaceWith(wrapper);
        wrapper.appendChild(pre);
        wrapper.appendChild(btn);
    });

    // Tables scroll horizontally instead of overflowing the article
    root.querySelectorAll('table').forEach(table => {
        const host = table.parentElement;
        if (host?.classList.contains('kb-table-wrap') || host?.classList.contains('quill-better-table-wrapper')) {
            host.classList.add('kb-table-wrap');
            return;
        }
        const wrap = document.createElement('div');
        wrap.className = 'kb-table-wrap';
        table.replaceWith(wrap);
        wrap.appendChild(table);
    });

    // External links open in a new tab
    root.querySelectorAll('a[href^="http"]').forEach(a => {
        a.setAttribute('target', '_blank');
        a.setAttribute('rel', 'noopener noreferrer');
    });

    return tpl.innerHTML;
};

export { containsHebrew };
