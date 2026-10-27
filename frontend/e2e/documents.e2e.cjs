/*
 * End-to-end test of «ספריית מסמכים» (pages/DocumentsPage.tsx, components/Documents/*, docs/DOCUMENTS.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/documents.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Uploads a text file, opens it (the sidebar on the right, the text on the left), edits the text (the original is then not
 * what is sent — a PDF of the text is), downloads the PDF and the original, deletes it. Everything it creates is named «E2E-DOC…»
 * and removed at the end through the API.
 */
const { chromium } = require('playwright-core');
const fs = require('fs');
const os = require('os');
const path = require('path');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const api = async (method, url, body) => {
    const r = await fetch(`${BASE}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
    return r.status === 204 ? null : r.json().catch(() => null);
};

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'he-IL', acceptDownloads: true });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/documents-${n}.png` }); };
    const tmp = path.join(os.tmpdir(), `E2E-DOC-${Date.now()}.txt`);
    fs.writeFileSync(tmp, 'שורה ראשונה של הבדיקה\nשורה שנייה');
    const title = path.basename(tmp, '.txt');
    try {
        await page.goto(`${BASE}/documents`);
        await page.getByTestId('documents-page').waitFor({ timeout: 20000 });
        check('the page opens', await page.getByTestId('documents-page').getByText('ספריית מסמכים').count() >= 1);

        // upload → a document with its text
        await page.getByTestId('doc-file-input').setInputFiles(tmp);
        await page.getByTestId('doc-view').waitFor({ timeout: 20000 });
        check('upload: the document opens with its text and the file name as title',
            (await page.getByTestId('doc-view-title').innerText()) === title && (await page.getByTestId('doc-view').innerText()).includes('שורה ראשונה'));
        check('upload: it is sent as the original file', (await page.getByTestId('doc-sent-as').innerText()).includes('הקובץ המקורי'));
        check('upload: it is in the list on the right', await page.getByText(title).count() >= 1);
        await shot('view');

        // edit → the original is no longer what is sent
        await page.getByTestId('doc-edit').click();
        await page.getByTestId('doc-editor').waitFor();
        const editor = page.locator('[data-testid="doc-editor"] .ProseMirror').first();
        await editor.click();
        await page.keyboard.press('Control+End');
        await page.keyboard.type(' ושורה שנוספה בעריכה');
        await page.getByTestId('doc-save').click();
        await page.getByTestId('doc-view').waitFor({ timeout: 15000 });
        await page.waitForFunction(() => document.body.innerText.includes('ושורה שנוספה בעריכה'), null, { timeout: 10000 });
        check('edit: the new text is shown', true);
        check('edit: now a PDF of the text is what is sent', (await page.getByTestId('doc-sent-as').innerText()).includes('PDF מהטקסט'));

        // downloads
        await page.getByTestId('doc-download').click();
        const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), page.getByTestId('doc-download-pdf').click()]);
        check('download: a PDF of the current text', /\.pdf$/i.test(dl.suggestedFilename()), dl.suggestedFilename());
        await page.getByTestId('doc-download').click();
        const [dl2] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), page.getByTestId('doc-download-original').click()]);
        check('download: the original file is still there', /\.txt$/i.test(dl2.suggestedFilename()), dl2.suggestedFilename());

        // delete
        await page.getByTestId('doc-delete').click();
        await page.getByTestId('doc-start').waitFor({ timeout: 10000 });
        check('delete: the document is gone', await page.getByText(title).count() === 0);
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        try {
            const tree = await api('GET', '/documents/tree');
            for (const d of (tree?.articles || []).filter(x => x.title.startsWith('E2E-DOC'))) await api('DELETE', `/documents/${d.id}`);
        } catch { /* nothing to clean */ }
        fs.rmSync(tmp, { force: true });
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
