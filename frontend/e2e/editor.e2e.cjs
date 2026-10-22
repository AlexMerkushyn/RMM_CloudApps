/*
 * End-to-end test of the TipTap article editor (portfolio KB) in a real browser.
 *
 * Needs a running dev frontend (Vite, it exposes window.__kbEditor) and API:
 *   API_TARGET=http://127.0.0.1:8000 PORT=3010 npm run dev
 *   E2E_TOKEN=<JWT of a user with portfolio.kb write> E2E_COMPANY=<company uuid> \
 *     E2E_BASE=http://127.0.0.1:3010 E2E_API=http://127.0.0.1:8000 node e2e/editor.e2e.cjs
 * Optional: E2E_CHROME=/usr/bin/google-chrome, E2E_IMAGE=<png path>, E2E_SHOTS=<dir for screenshots>.
 *
 * Creates a temporary article "ZZ-E2E editor", runs the checks, deletes it. Exit code 1 on failure.
 */
const { chromium } = require('playwright-core');
const fs = require('fs');
const os = require('os');
const path = require('path');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:3010';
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
    if (!res.ok) throw new Error(`${method} ${url} -> ${res.status}`);
    return res.status === 204 ? null : res.json();
};

const imagePath = () => {
    if (process.env.E2E_IMAGE) return process.env.E2E_IMAGE;
    // 1x1 PNG
    const p = path.join(os.tmpdir(), 'kb-e2e.png');
    fs.writeFileSync(p, Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64'));
    return p;
};

const results = [];
const check = (name, ok, detail = '') => {
    results.push({ name, ok });
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok || !detail ? '' : `  -> ${detail}`}`);
};

(async () => {
    const article = await api('POST', `/companies/${COMPANY}/articles`, {
        title: 'ZZ-E2E editor',
        content: '<p class="ql-align-center">ממורכז מ-Quill</p><div class="quill-better-table-wrapper"><table class="quill-better-table" style="width:200px"><colgroup><col width="100"></colgroup><tbody><tr data-row="1"><td data-row="1"><p class="qlbt-cell-line" data-row="1" data-cell="1">תא ישן</p></td></tr></tbody></table></div><hr><div style="border:1px solid red;padding:4px">מעוצב</div>',
        tags: [],
    });
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1400, height: 1200 } });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);

    try {
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb?open=${article.id}`, { waitUntil: 'networkidle' });
        await page.waitForSelector('.smart-article-renderer');
        await page.click('[aria-label="Edit article"]');
        await page.waitForSelector('.kb-editor .tiptap');
        await page.waitForFunction(() => window.__kbEditor);

        const E = (fn, arg) => page.evaluate(fn, arg);
        const html = () => E(() => window.__kbEditor.getHTML());
        const toolbar = title => page.locator(`.kb-editor-toolbar button[aria-label="${title}"]`).first();
        const focusEnd = async () => { await E(() => window.__kbEditor.commands.focus('end')); await page.waitForTimeout(100); };
        const newBlock = async () => { await focusEnd(); await page.keyboard.press('Enter'); };

        // 1. Legacy Quill content is converted on load
        let h = await html();
        check('legacy: ql-align -> text-align', h.includes('text-align: center'), h.slice(0, 120));
        check('legacy: better-table -> table', /<table[^>]*>.*תא ישן/.test(h) && !h.includes('qlbt-cell-line'));
        check('legacy: <hr> kept', h.includes('<hr>'));
        check('legacy: styled div kept as HTML block', h.includes('kb-html-block') && h.includes('border'));

        // 2. Typing Hebrew/English, bold, per-paragraph direction
        await newBlock();
        await page.keyboard.type('פסקה בעברית עם מילה English באמצע');
        await page.keyboard.press('Enter');
        await page.keyboard.type('English only paragraph.');
        await page.keyboard.press('Enter');
        await page.keyboard.type('VPN מוגדר לפי הנוהל ');
        await page.keyboard.press('Control+b'); await page.keyboard.type('מודגש'); await page.keyboard.press('Control+b');
        const dirs = await E(() => Object.fromEntries([...document.querySelectorAll('.kb-editor .tiptap > p')].map(p => [p.textContent.slice(0, 12), p.getAttribute('dir')])));
        check('direction: Hebrew paragraph rtl', dirs['פסקה בעברית '] === 'rtl', JSON.stringify(dirs));
        check('direction: English paragraph ltr', dirs['English only'] === 'ltr', JSON.stringify(dirs));
        check('direction: "VPN מוגדר" stays rtl', dirs['VPN מוגדר לפ'] === 'rtl', JSON.stringify(dirs));
        check('bold typed', (await html()).includes('<strong>מודגש</strong>'));
        check('auto direction not saved into HTML', !(await html()).includes('dir="rtl"'));

        // 2b. The colour palette: every swatch shows its own colour (owner 2026-10-22: index.css painted the plain <button>
        // swatches blue — all the same, nothing to choose), and a click colours the text
        await newBlock();
        await page.keyboard.type('צבעוני');
        await page.keyboard.press('Shift+Home');
        await toolbar('צבע טקסט').click();
        const swatches = page.getByTestId('editor-color');
        await swatches.first().waitFor();
        const bgs = await swatches.evaluateAll(els => els.map(e => getComputedStyle(e).backgroundColor));
        check('colours: every swatch its own colour', bgs.length >= 6 && new Set(bgs).size === bgs.length, bgs.slice(0, 4).join(' '));
        await swatches.nth(1).click();
        check('colours: a click colours the text', /<span style="color: [^"]+">צבעוני<\/span>/.test(await html()), (await html()).slice(-160));

        // 3. Lists: Enter on an empty item leaves the list
        await newBlock();
        await toolbar('רשימת תבליטים').click();
        await page.keyboard.type('פריט ראשון'); await page.keyboard.press('Enter');
        await page.keyboard.type('Second item'); await page.keyboard.press('Enter'); await page.keyboard.press('Enter');
        await page.keyboard.type('אחרי הרשימה');
        h = await html();
        check('list: two items, then leaves the list', /<ul><li><p>פריט ראשון<\/p><\/li><li><p>Second item<\/p><\/li><\/ul><p>אחרי הרשימה<\/p>/.test(h), h.slice(-200));

        // 4. Callout
        await newBlock();
        await page.keyboard.type('תיבת אזהרה');
        await toolbar('תיבת הדגשה (מידע / אזהרה)').click();
        await page.locator('[role=menuitem]:has-text("אזהרה")').click();
        check('callout: warning box', (await html()).includes('<div class="kb-callout" data-variant="warning"><p>תיבת אזהרה</p></div>'));

        // 5. Code block with language + highlighting
        await newBlock(); await newBlock();
        await toolbar('בלוק קוד').click();
        await page.keyboard.type('Get-Service -Name Spooler | Restart-Service');
        await page.locator('.kb-editor-context .MuiSelect-select').click();
        await page.locator('[role=option]:has-text("PowerShell")').click();
        await page.waitForTimeout(200);
        h = await html();
        check('code block: language saved', h.includes('<pre dir="ltr"><code class="language-powershell">Get-Service'), h.slice(-200));
        check('code block: highlighted in editor', await page.locator('.kb-editor pre [class^="hljs-"]').count() > 0);

        // 6. Task list
        await E(() => window.__kbEditor.chain().focus('end').insertContent('<ul data-type="taskList"><li data-type="taskItem" data-checked="false"><p>לבדוק גיבוי</p></li></ul>').run());
        await page.locator('.kb-editor ul[data-type="taskList"] input[type="checkbox"]').first().click();
        check('task list: checkbox toggles data-checked', (await html()).includes('data-checked="true"'));

        // 7. Table: insert, type, add row
        await newBlock();
        await toolbar('הוספת טבלה').click();
        await page.keyboard.type('עמודה א'); await page.keyboard.press('Tab'); await page.keyboard.type('Column B');
        await page.locator('.kb-editor-context button:has-text("שורה מתחת")').click();
        const rows = await E(() => [...document.querySelectorAll('.kb-editor .tiptap table')].pop().querySelectorAll('tr').length);
        check('table: header row + typed cells + added row', rows === 4 && (await html()).includes('<th colspan="1" rowspan="1"><p>עמודה א</p></th>'), `rows=${rows}`);

        // 8. Paste from Word
        await newBlock();
        await E(() => {
            const dt = new DataTransfer();
            dt.setData('text/html', '<!--StartFragment--><p class=MsoNormal dir=RTL style="mso-margin-top-alt:auto"><b>הודבק מ-Word</b> <span style="color:#C00000">אדום</span><o:p></o:p></p><!--EndFragment-->');
            dt.setData('text/plain', 'הודבק מ-Word אדום');
            document.querySelector('.kb-editor .tiptap').dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
        });
        h = await html();
        check('paste from Word: bold and colour kept, Mso junk removed', h.includes('<strong>הודבק מ-Word</strong>') && /color:\s*(#C00000|rgb\(192, 0, 0\))/i.test(h) && !/Mso|o:p/.test(h));

        // 9. Image upload, then another insert must not replace it
        await focusEnd();
        await page.locator('.kb-editor-toolbar input[type=file]').setInputFiles(imagePath());
        await page.waitForFunction(() => window.__kbEditor.getHTML().includes('<img'), null, { timeout: 10000 });
        check('image: uploaded to /static', /<img[^>]+src="\/static\//.test(await html()));
        await toolbar('בלוק HTML').click();
        await page.locator('[role=dialog] textarea').first().fill('<details open><summary>פרטים</summary><p>תוכן</p></details>');
        await page.click('[role=dialog] button:has-text("הוסף")');
        h = await html();
        check('image survives the next insert', /<img[^>]+src="\/static\//.test(h) && h.includes('<details'));

        // 10. Edit an HTML block by double-click
        await page.locator('.kb-editor .kb-html-block-view').last().dblclick();
        const ta = page.locator('[role=dialog] textarea').first();
        await ta.fill((await ta.inputValue()).replace('פרטים', 'פרטים מעודכנים'));
        await page.click('[role=dialog] button:has-text("עדכן")');
        check('HTML block: edited via dialog', (await html()).includes('פרטים מעודכנים'));

        // 11. Keyboard navigation
        await page.keyboard.press('Control+Home');
        const atStart = await E(() => window.__kbEditor.state.selection.from <= 2);
        await page.keyboard.press('Control+End');
        const atEnd = await E(() => window.__kbEditor.state.selection.to >= window.__kbEditor.state.doc.content.size - 2);
        check('Ctrl+Home / Ctrl+End', atStart && atEnd);

        if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'e2e-editor.png'), fullPage: true });

        // 12. Save, reload from the API, reopen
        const before = await html();
        await page.locator('button:has-text("שמור")').first().click();
        // The editor content also uses .smart-article-renderer: wait until edit mode is closed
        await page.waitForSelector('.kb-editor', { state: 'detached', timeout: 10000 });
        await page.waitForSelector('.smart-article-renderer .kb-callout', { timeout: 10000 });
        const saved = (await api('GET', `/companies/${COMPANY}/articles/${article.id}`)).content;
        for (const marker of ['kb-callout', 'language-powershell', 'data-type="taskList"', 'data-checked="true"', '<th', 'הודבק מ-Word', '<img', 'פרטים מעודכנים', 'kb-html-block', 'text-align: center']) {
            check(`saved: ${marker}`, saved.includes(marker));
        }
        check('saved: no &nbsp; between words', !/[^\s>]&nbsp;[^\s<]/.test(saved));

        // 13. Read mode rendering
        check('view: callout rendered', await page.locator('.smart-article-renderer .kb-callout[data-variant="warning"]').count() === 1);
        check('view: code highlighted', await page.locator('.smart-article-renderer pre code.hljs [class^="hljs-"]').count() > 0);
        check('view: task item checked', await page.locator('.smart-article-renderer li[data-checked="true"]').count() === 1);
        check('view: English paragraph ltr', await page.locator('.smart-article-renderer p[dir="ltr"]:has-text("English only paragraph")').count() === 1);
        check('view: English list item inherits the list direction', await page.locator('.smart-article-renderer li p[dir]').count() === 0);
        if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'e2e-view.png'), fullPage: true });

        await page.click('[aria-label="Edit article"]');
        await page.waitForFunction(() => window.__kbEditor && window.__kbEditor.getHTML().includes('kb-callout'));
        const after = await html();
        const count = (s, re) => (s.match(re) || []).length;
        for (const [name, re] of [['tables', /<table/g], ['cells', /<t[dh] /g], ['html blocks', /kb-html-block/g], ['images', /<img/g], ['task items', /data-type="taskItem"/g], ['code blocks', /<pre/g]]) {
            check(`round trip keeps ${name}`, count(after, re) === count(before, re), `${count(before, re)} -> ${count(after, re)}`);
        }
        check('no console errors', errors.length === 0, errors.join(' | ').slice(0, 300));
    } finally {
        await browser.close();
        await api('DELETE', `/companies/${COMPANY}/articles/${article.id}`).catch(() => undefined);
    }

    const failed = results.filter(r => !r.ok).length;
    console.log(`\n${results.length - failed}/${results.length} checks passed`);
    process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
