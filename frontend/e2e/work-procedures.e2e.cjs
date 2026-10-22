/*
 * End-to-end test of «נהלי עבודה» (components/WorkProcedures/WorkProcedures.tsx, owner 2026-10-21) and of the KB import of a
 * folder with its structure (KbImportDialog).
 *
 *   E2E_TOKEN=<JWT of a Creator> E2E_COMPANY=<a fresh company used only for the test> \
 *     E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/work-procedures.e2e.cjs
 * Optional: E2E_CHROME, E2E_SHOTS. E-mails go only through the system SMTP when it is set up (the request is to the test user).
 *
 * Checks: three columns right to left (critical red / important yellow / other green); «הוספת נוהל» with the editor;
 * the card opens on the dark gallery layer; «read, understand and approve» with the quiz (a wrong answer, then the right
 * one); dragging a procedure to another column; the KB import of a folder keeps its folders (A → B, C).
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const COMPANY = process.env.E2E_COMPANY;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !COMPANY) { console.error('E2E_TOKEN and E2E_COMPANY are required'); process.exit(2); }

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async name => SHOTS && page.screenshot({ path: `${SHOTS}/wp-${name}.png` });
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'wp-e2e-'));
    try {
        const me = (await api('GET', '/auth/me')).body;
        // a procedure that asks me to approve, with a quiz (made through the API: the user picker is the KMS one, tested there)
        const p = (await api('POST', `/companies/${COMPANY}/work-procedures`, { level: 'important', title: 'נוהל עם בוחן', content: '<p>תמיד לגבות</p>',
            assignees: [me.id], confirm_quiz: [{ q: 'מה קודם?', options: ['גיבוי', 'מחיקה'], correct: 0 }] })).body;
        await page.goto(`${BASE}/portfolio/${COMPANY}/procedures`);
        await page.getByTestId('wp-tab').waitFor({ timeout: 20000 });
        const xs = {};
        for (const l of ['critical', 'important', 'other']) xs[l] = (await page.getByTestId(`wp-col-${l}`).boundingBox()).x;
        check('three columns, right to left: critical, important, other', xs.critical > xs.important && xs.important > xs.other, JSON.stringify(xs));
        const tabs = (await page.locator('[role="tab"]').allInnerTexts()).map(t => t.trim());
        check('the tab is between «בית» and «עובדים»', tabs.indexOf('נהלי עבודה') === tabs.indexOf('בית') + 1, tabs.join(','));
        check('the banner says a procedure waits for me', await page.getByTestId('wp-pending').isVisible());

        // add one in the editor
        await page.getByTestId('wp-add').click();
        await page.getByTestId('wp-title').fill('נוהל קריטי חדש');
        await page.locator('[data-testid="wp-editor"] .ProseMirror').click();
        await page.keyboard.type('לא לכבות את השרת');
        await page.getByTestId('wp-save').click();
        await page.getByTestId('wp-viewer').waitFor({ timeout: 10000 });
        check('a saved procedure opens on the dark layer', (await page.getByTestId('wp-viewer-title').innerText()).includes('נוהל קריטי חדש'));
        await shot('01-viewer');
        await page.getByTestId('wp-viewer-close').click();
        check('it is in the critical column', await page.getByTestId('wp-col-critical').getByText('נוהל קריטי חדש').isVisible());

        // approve with the quiz: a wrong answer first
        await page.getByTestId('wp-col-important').getByText('נוהל עם בוחן').click();
        await page.getByTestId('wp-confirm').click();
        await page.getByTestId('wp-quiz-answer-0-1').click();
        await page.getByTestId('wp-quiz-submit').click();
        await page.getByText('לא נכון בשאלות 1').waitFor({ timeout: 8000 });
        check('a wrong answer is not an approval', true);
        await page.getByTestId('wp-quiz-answer-0-0').click();
        await page.getByTestId('wp-quiz-submit').click();
        await page.getByText('אישרת את הנוהל').waitFor({ timeout: 8000 });
        const conf = (await api('GET', `/companies/${COMPANY}/work-procedures/${p.id}/confirmations`)).body;
        check('the right answer approves', conf[0].status === 'confirmed' && conf[0].quiz_attempts === 2, JSON.stringify(conf));
        await page.getByTestId('wp-viewer-close').click();

        // drag «נוהל עם בוחן» to the green column
        const card = page.getByTestId('wp-col-important').getByTestId('wp-card').first();
        const handle = card.getByLabel('גרירה');
        const target = await page.getByTestId('wp-col-other').boundingBox();
        const hb = await handle.boundingBox();
        await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
        await page.mouse.down();
        await page.mouse.move(hb.x + 20, hb.y + 20, { steps: 5 });
        await page.mouse.move(target.x + target.width / 2, target.y + 120, { steps: 15 });
        await page.mouse.up();
        await page.waitForTimeout(1200);
        const after = (await api('GET', `/companies/${COMPANY}/work-procedures/${p.id}`)).body;
        check('a procedure dragged to another column changes its level', after.level === 'other', after.level);
        await shot('02-columns');

        // KB: a folder with sub-folders keeps its structure
        for (const [rel, text] of [['A/root.txt', 'שורש'], ['A/B/b.txt', 'בי'], ['A/C/c.txt', 'סי']]) {
            fs.mkdirSync(path.join(tmp, path.dirname(rel)), { recursive: true });
            fs.writeFileSync(path.join(tmp, rel), text);
        }
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb`);
        await page.getByRole('button', { name: /ייבוא/ }).first().click().catch(() => undefined);
        const dirInput = page.locator('input[type=file][webkitdirectory]');
        await dirInput.waitFor({ state: 'attached', timeout: 15000 });
        await dirInput.setInputFiles(path.join(tmp, 'A'));
        await page.getByTestId('kb-import-tree').waitFor({ timeout: 8000 });
        check('the dialog asks: keep the folders or only the files', await page.getByText('לשמור את מבנה התיקיות').isVisible());
        await page.getByRole('button', { name: /^ייבא 3 מאמרים/ }).click();
        await page.getByText(/יובאו 3 מאמרים/).first().waitFor({ timeout: 60000 });
        const tree = (await api('GET', `/companies/${COMPANY}/kb`)).body;
        const folders = tree.folders || [];
        const a = folders.find(f => f.name === 'A');
        const subs = folders.filter(f => a && f.parent_id === a.id).map(f => f.name).sort();
        check('folder A with B and C inside, files in their folders', !!a && JSON.stringify(subs) === '["B","C"]'
            && (tree.articles || []).filter(x => x.folder_id).length === 3, JSON.stringify(folders.map(f => [f.name, f.parent_id ? 'sub' : 'top'])));
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        fs.rmSync(tmp, { recursive: true, force: true });
        await browser.close();
        const ok = results.filter(Boolean).length;
        console.log(`\n${ok}/${results.length} passed`);
        process.exit(ok === results.length ? 0 : 1);
    }
})();
