#!/usr/bin/env node
/*
 * Checks the articles of «מרכז הידע» (src/help/articles/<category>/<slug>.md, format: src/help/README.md):
 * the header, the category, no H1, callout types, links between articles and their anchors.
 *   node scripts/help-check.mjs              every error fails (exit 1)
 *   node scripts/help-check.mjs --partial    links to articles not written yet are warnings (while writing)
 * The anchor rule must stay the same as src/help/content.ts (anchorOf).
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'src', 'help');
const partial = process.argv.includes('--partial');
const CALLOUTS = new Set(['TIP', 'NOTE', 'IMPORTANT', 'WARNING']);
const REQUIRED = ['title', 'summary', 'order', 'tags'];
const KNOWN = new Set([...REQUIRED, 'routes', 'permissions', 'modules', 'link']);

// keep in sync with anchorOf() in src/help/content.ts
const plain = s => s.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/<[^>]+>/g, '').replace(/[*_`]/g, '');
export const anchorOf = s => plain(s).trim().toLowerCase()
    .replace(/[֑-ׇ]/g, '')
    .replace(/[«»"'`״׳.,:;!?()[\]{}<>/\\|@#$%^&*+=~]/g, '')
    .replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');

const cats = [...fs.readFileSync(path.join(ROOT, 'categories.ts'), 'utf8').matchAll(/\{\s*id:\s*'([a-z0-9-]+)'/g)].map(m => m[1]);
const errors = [], warnings = [];
const articles = new Map();          // "cat/slug" → { anchors:Set, links:[], file }

const dir = path.join(ROOT, 'articles');
for (const cat of fs.existsSync(dir) ? fs.readdirSync(dir) : []) {
    const cdir = path.join(dir, cat);
    if (!fs.statSync(cdir).isDirectory()) continue;
    if (!cats.includes(cat)) errors.push(`${cat}/: no such category in categories.ts`);
    for (const f of fs.readdirSync(cdir).filter(x => x.endsWith('.md'))) {
        const file = `${cat}/${f}`;
        const slug = f.slice(0, -3);
        if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(slug)) errors.push(`${file}: the file name must be a-z0-9 words with «-»`);
        const text = fs.readFileSync(path.join(cdir, f), 'utf8').replace(/\r\n/g, '\n');
        const m = /^---\n([\s\S]*?)\n---\n/.exec(text);
        if (!m) { errors.push(`${file}: no header between --- lines at the top`); continue; }
        const head = {};
        for (const line of m[1].split('\n')) {
            if (!line.trim()) continue;
            const i = line.indexOf(':');
            if (i < 0) { errors.push(`${file}: header line without «key:» — ${line}`); continue; }
            const k = line.slice(0, i).trim(), v = line.slice(i + 1).trim();
            if (!KNOWN.has(k)) errors.push(`${file}: unknown header key «${k}»`);
            head[k] = v;
        }
        for (const k of REQUIRED) if (!head[k]) errors.push(`${file}: «${k}» is required`);
        if (head.order && !/^\d+$/.test(head.order)) errors.push(`${file}: order must be a number`);
        if (head.title && !/[א-ת]/.test(head.title)) warnings.push(`${file}: the title has no Hebrew`);
        if (head.summary && head.summary.length > 320) warnings.push(`${file}: summary longer than 320 characters`);
        if (head.tags && head.tags.split(',').filter(t => t.trim()).length < 3) warnings.push(`${file}: fewer than 3 tags`);
        const body = text.slice(m[0].length);
        const anchors = new Set(), links = [];
        let fence = false;
        const seen = {};
        for (const [n, line] of body.split('\n').entries()) {
            if (/^\s*```/.test(line)) { fence = !fence; continue; }
            if (fence) continue;
            if (/^#\s/.test(line)) errors.push(`${file}:${n + 1}: H1 («# ») is not used — the title comes from the header`);
            const h = /^(#{2,4})\s+(.+?)\s*#*$/.exec(line);
            if (h) {
                let a = anchorOf(h[2]);
                seen[a] = (seen[a] || 0) + 1;
                if (seen[a] > 1) a = `${a}-${seen[a]}`;
                anchors.add(a);
            }
            const c = /^>\s*\[!([A-Za-z]+)\]/.exec(line);
            if (c && !CALLOUTS.has(c[1].toUpperCase())) errors.push(`${file}:${n + 1}: callout type ${c[1]} — only TIP / NOTE / IMPORTANT / WARNING`);
            for (const l of line.matchAll(/\]\((\/help[^)\s]*)\)/g)) links.push({ to: l[1], line: n + 1 });
            if (/<(?!kbd\b|\/kbd\b)[a-z][^>]*>/i.test(line.replace(/`[^`]*`/g, ''))) warnings.push(`${file}:${n + 1}: HTML other than <kbd>`);
        }
        const words = body.split(/\s+/).filter(Boolean).length;
        if (words < 150) warnings.push(`${file}: only ${words} words`);
        const key = `${cat}/${slug}`;
        if (articles.has(key)) errors.push(`${file}: duplicate`);
        articles.set(key, { anchors, links, file });
    }
}

for (const [, a] of articles) {
    for (const { to, line } of a.links) {
        const [p, hash] = to.split('#');
        const parts = p.replace(/^\/help\/?/, '').split('/').filter(Boolean);
        if (parts.length === 0) continue;
        if (!cats.includes(parts[0])) { errors.push(`${a.file}:${line}: link to an unknown category ${to}`); continue; }
        if (parts.length === 1) continue;
        const target = articles.get(`${parts[0]}/${parts[1]}`);
        if (!target) { (partial ? warnings : errors).push(`${a.file}:${line}: link to a missing article ${to}`); continue; }
        if (hash && !target.anchors.has(decodeURIComponent(hash))) errors.push(`${a.file}:${line}: no heading «#${hash}» in ${parts.join('/')} (anchors: ${[...target.anchors].slice(0, 12).join(', ')}…)`);
    }
}

for (const w of warnings) console.log(`warning  ${w}`);
for (const e of errors) console.log(`ERROR    ${e}`);
console.log(`\n${articles.size} articles, ${errors.length} errors, ${warnings.length} warnings`);
process.exit(errors.length ? 1 : 0);
