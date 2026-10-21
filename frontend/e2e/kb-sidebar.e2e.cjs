/*
 * End-to-end test of the knowledge base sidebar (components/KnowledgeBase/KbSidebar.tsx) on /portfolio/<company>/kb.
 *
 * Needs the portal (built frontend behind nginx, or `npm run dev`) and the API:
 *   E2E_TOKEN=<JWT of a user with portfolio.kb:write> E2E_COMPANY=<company id used only for the test> \
 *     E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/kb-sidebar.e2e.cjs
 * Optional: E2E_CHROME=/usr/bin/google-chrome, E2E_SHOTS=<dir for screenshots>.
 *
 * Creates folders "E2E א" › "E2E ב" and three articles in the company, checks expanding (and that it is remembered),
 * the deep link reveal, search in titles and content, the item menu (move / pin), drag and drop into a folder,
 * that a folder cannot be dropped into its own subfolder, the keyboard, and deleting a folder (its content moves up).
 * Everything it created is deleted at the end. Exit code 1 on failure.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const COMPANY = process.env.E2E_COMPANY;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !COMPANY) {
    console.error('E2E_TOKEN and E2E_COMPANY are required');
    process.exit(2);
}

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, {
        method,
        headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
    });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const tree = async () => {
    const t = (await api('GET', `/companies/${COMPANY}/kb`)).body;
    return { folders: new Map(t.folders.map(f => [f.name, f])), articles: new Map(t.articles.map(a => [a.title, a])) };
};

const results = [];
const check = (name, ok, extra = '') => {
    results.push(ok);
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`);
};

(async () => {
    // ── data ──
    const fA = (await api('POST', `/companies/${COMPANY}/folders`, { name: 'E2E א' })).body;
    const fB = (await api('POST', `/companies/${COMPANY}/folders`, { name: 'E2E ב', parent_id: fA.id })).body;
    const mk = (title, folder_id, content = '<p>טקסט רגיל</p>') =>
        api('POST', `/companies/${COMPANY}/articles`, { title, content, tags: ['e2e'], folder_id }).then(r => r.body);
    const a1 = await mk('מאמר עליון', null);
    const a2 = await mk('מאמר בתיקייה א', fA.id);
    const a3 = await mk('מאמר עמוק', fB.id, '<p>הוראות איפוס סיסמה zebrafrog לשרת הקבצים</p>');

    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async name => SHOTS && page.screenshot({ path: `${SHOTS}/kb-${name}.png` });
    const row = name => page.locator('[role="treeitem"]').filter({ hasText: name }).first();
    const tree$ = page.getByRole('tree', { name: 'תיקיות ומאמרים' });

    try {
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb`);
        await tree$.waitFor({ timeout: 20000 });
        check('top level shows the folder and the root article', await row('E2E א').isVisible() && await row('מאמר עליון').isVisible());
        check('folder shows its article count (recursive)', /E2E א\s*2/.test((await row('E2E א').innerText()).replace(/\n/g, ' ')),
            (await row('E2E א').innerText()).replace(/\n/g, ' '));
        check('closed folder hides its content', !(await row('מאמר בתיקייה א').isVisible().catch(() => false)));
        await shot('01-initial');

        // expand, open the deep article
        await row('E2E א').click();
        await row('E2E ב').click();
        await row('מאמר עמוק').click();
        await page.getByRole('heading', { name: 'מאמר עמוק' }).first().waitFor({ timeout: 8000 });
        check('article opens from the tree', true);
        check('open article is selected in the tree', await row('מאמר עמוק').getAttribute('aria-selected') === 'true');
        await shot('02-expanded');

        // expanded folders are remembered
        await page.reload();
        await tree$.waitFor();
        check('expanded folders are remembered after reload', await row('מאמר עמוק').isVisible());

        // deep link on a fresh browser state reveals the article
        await page.evaluate(() => Object.keys(localStorage).filter(k => k.startsWith('kb.expanded')).forEach(k => localStorage.removeItem(k)));
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb?open=${a3.id}`);
        await tree$.waitFor();
        await row('מאמר עמוק').waitFor({ timeout: 8000 });
        check('?open= reveals the article inside nested folders', await row('מאמר עמוק').getAttribute('aria-selected') === 'true');

        // search: title and content, with the folder path
        const search = page.getByRole('textbox', { name: 'חיפוש במאגר המידע' });
        await search.fill('zebrafrog');
        await page.getByText('נמצא בתוכן המאמר').waitFor({ timeout: 8000 });
        const hit = page.locator('[data-kb-result]').filter({ hasText: 'מאמר עמוק' }).first();
        const hitText = await hit.innerText();
        check('content search finds the article, shows path and snippet', /E2E א\s*‹\s*E2E ב/.test(hitText) && hitText.includes('zebrafrog'), hitText.replace(/\n/g, ' | '));
        await shot('03-search-content');
        await search.fill('בתיקייה');
        check('title search', await page.locator('[data-kb-result]').filter({ hasText: 'מאמר בתיקייה א' }).count() === 1);
        await search.fill('אין-כזה-דבר-בכלל');
        await page.getByText(/לא נמצאו תוצאות/).waitFor({ timeout: 8000 });
        check('empty search result message', true);
        await search.press('Escape');
        check('Esc clears the search and returns the tree', await tree$.isVisible());

        // item menu → move the root article into folder ב
        await row('מאמר עליון').click({ button: 'right' });
        await page.getByRole('menuitem', { name: 'העבר לתיקייה…' }).click();
        const dialog = page.getByRole('dialog');
        await dialog.getByRole('button', { name: /E2E ב/ }).click();
        await dialog.getByRole('button', { name: 'העבר' }).click();
        await page.waitForTimeout(800);
        let t = await tree();
        check('move to folder through the menu', t.articles.get('מאמר עליון').folder_id === fB.id);
        check('move creates no article version', (await api('GET', `/companies/${COMPANY}/articles/${a1.id}/versions`)).body.length === 0);

        // pin through the menu → shortcut at the top
        await row('מאמר בתיקייה א').click({ button: 'right' });
        await page.getByRole('menuitem', { name: 'הצמד לראש הרשימה' }).click();
        await page.getByText(/^מוצמדים · 1$/).waitFor({ timeout: 8000 });
        check('pinned shortcut section', true);
        check('pin creates no article version', (await api('GET', `/companies/${COMPANY}/articles/${a2.id}/versions`)).body.length === 0);
        await shot('04-pinned');

        // folder color from the menu
        await row('E2E ב').click({ button: 'right' });
        await page.getByRole('button', { name: 'צבע סגול' }).click();
        await page.waitForTimeout(600);
        check('folder color from the menu is saved', (await tree()).folders.get('E2E ב').color === 'violet');

        // drag and drop: the article of folder א into folder ב (middle of the folder row)
        // a person does not start a drag during the 120 ms folder / list animations: let the layout settle first
        const drag = async (fromName, toName, where = 0.5) => {
            await page.waitForLoadState('networkidle');
            await page.waitForTimeout(400);
            const from = await row(fromName).boundingBox();
            const to = await row(toName).boundingBox();
            await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
            await page.mouse.down();
            await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2 + 12, { steps: 4 });
            await page.mouse.move(to.x + to.width / 2, to.y + to.height * where, { steps: 12 });
            await page.waitForTimeout(150);
            await page.mouse.up();
            await page.waitForTimeout(900);
        };
        await drag('מאמר בתיקייה א', 'E2E ב');
        t = await tree();
        check('drag an article into a folder', t.articles.get('מאמר בתיקייה א').folder_id === fB.id);

        // a folder cannot be dropped into its own subfolder
        await drag('E2E א', 'E2E ב');
        t = await tree();
        check('folder is not dropped into its own subfolder', !t.folders.get('E2E א').parent_id);
        check('no error message after the refused drop', !(await page.getByText('שגיאה בשמירת הסדר').isVisible().catch(() => false)));

        // keyboard: focus the first row, ArrowDown, Enter opens
        await row('E2E א').focus();
        await page.keyboard.press('ArrowDown');
        const focusedName = await page.evaluate(() => document.activeElement?.textContent || '');
        check('ArrowDown moves focus to the next row', focusedName.includes('E2E ב'), focusedName);
        await page.keyboard.press('ArrowRight');   // RTL: close
        check('→ closes the folder (RTL)', await row('E2E ב').getAttribute('aria-expanded') === 'false');
        await page.keyboard.press('ArrowLeft');    // RTL: open
        check('← opens the folder (RTL)', await row('E2E ב').getAttribute('aria-expanded') === 'true');

        // multi-file import: every file is its own article, unsupported files are skipped
        await page.getByRole('button', { name: 'פעולות נוספות' }).click();
        await page.getByRole('menuitem', { name: 'ייבוא מאמרים מקבצים' }).click();
        const dlg = page.getByRole('dialog', { name: 'ייבוא מאמרים מקבצים' });
        await dlg.locator('input[type=file]:not([webkitdirectory])').setInputFiles([
            { name: 'e2e-import-one.txt', mimeType: 'text/plain', buffer: Buffer.from('ראשון\nשורה של טקסט') },
            { name: 'e2e-import-two.md', mimeType: 'text/markdown', buffer: Buffer.from('# שני\n\nטקסט') },
            { name: 'e2e-import-bad.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ') },
        ]);
        check('unsupported file is marked and not imported', await dlg.getByText(/סוג קובץ לא נתמך/).count() === 1);
        await dlg.getByRole('combobox', { name: 'תיקיית יעד' }).click();
        await page.getByRole('option', { name: /E2E א/ }).click();
        await dlg.getByRole('button', { name: /^ייבא 2 מאמרים/ }).click();
        await dlg.getByText(/יובאו 2 מאמרים/).waitFor({ timeout: 30000 });
        t = await tree();
        const imported = [...t.articles.values()].filter(a => a.title.startsWith('e2e-import'));
        check('multi-file import creates one article per file in the chosen folder',
            imported.length === 2 && imported.every(a => a.folder_id === fA.id), imported.map(a => `${a.title}:${a.folder_id === fA.id}`).join(', '));
        await shot('06-multi-import');
        await dlg.getByRole('button', { name: 'סגור' }).click();

        // files dropped from the computer on a folder row open the dialog with that folder
        await page.evaluate(() => {
            const row = [...document.querySelectorAll('[role="treeitem"]')].find(r => r.textContent.includes('E2E ב'));
            const dt = new DataTransfer();
            dt.items.add(new File(['dropped text'], 'e2e-import-dropped.txt', { type: 'text/plain' }));
            for (const type of ['dragenter', 'dragover', 'drop']) row.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt }));
        });
        const dlg2 = page.getByRole('dialog', { name: 'ייבוא מאמרים מקבצים' });
        await dlg2.getByText('e2e-import-dropped.txt').waitFor({ timeout: 8000 });
        await dlg2.getByRole('button', { name: /^ייבא 1 מאמר/ }).click();
        await dlg2.getByText(/יובאו 1 מאמרים/).waitFor({ timeout: 30000 });
        t = await tree();
        check('files dropped on a folder are imported into it', [...t.articles.values()].some(a => a.title.startsWith('e2e-import-dropped') && a.folder_id === fB.id));
        await dlg2.getByRole('button', { name: 'סגור' }).click();

        // delete folder ב through the menu: its articles move up to folder א
        await row('E2E ב').click({ button: 'right' });
        await page.getByRole('menuitem', { name: 'מחיקת תיקייה' }).click();
        await page.waitForTimeout(1200);
        t = await tree();
        check('deleting a folder moves its articles to the parent folder',
            !t.folders.has('E2E ב') && t.articles.get('מאמר עמוק').folder_id === fA.id && t.articles.get('מאמר עליון').folder_id === fA.id);
        await shot('05-after-delete');

        // hide / show the sidebar (desktop)
        await page.getByRole('button', { name: 'הסתר את רשימת המאמרים' }).click();
        check('sidebar can be hidden', !(await tree$.isVisible().catch(() => false)));
        await page.getByRole('button', { name: 'הצג את רשימת המאמרים' }).click();
        await tree$.waitFor();
        check('sidebar can be shown again', true);

        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        const t = await tree().catch(() => null);
        if (t) {
            for (const a of t.articles.values()) if ((a.tags || []).includes('e2e') || a.title.startsWith('e2e-import')) await api('DELETE', `/companies/${COMPANY}/articles/${a.id}`);
            for (const f of t.folders.values()) if (f.name.startsWith('E2E ')) await api('DELETE', `/companies/${COMPANY}/folders/${f.id}`);
        }
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
