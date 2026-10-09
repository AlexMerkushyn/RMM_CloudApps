/*
 * End-to-end test of the internal KMS with the shared tree sidebar (components/InternalKms/KmsLayout.tsx), personal zone.
 *
 *   E2E_TOKEN=<JWT of any user> E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/kms-sidebar.e2e.cjs
 * Optional: E2E_CHROME, E2E_SHOTS. Needs the internal_kms module on.
 *
 * Checks: articles are listed inside their folders (the tree API used to omit folder_id), opening an article,
 * editing it keeps it in its folder (the editor used to move it to the selected folder / the top level),
 * the folder color, content search, and that deleting a folder keeps its subfolder (moved up).
 * Everything it created in the personal zone is deleted at the end.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, {
        method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
    });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const tree = async () => {
    const t = (await api('GET', '/kms/tree?zone=personal')).body;
    return { folders: new Map(t.folders.map(f => [f.name, f])), articles: new Map(t.articles.map(a => [a.title, a])) };
};
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const fA = (await api('POST', '/kms/folders', { name: 'KMSE2E ראשית', zone: 'personal' })).body;
    const fB = (await api('POST', '/kms/folders', { name: 'KMSE2E משנה', zone: 'personal', parent_id: fA.id })).body;
    const art = (await api('POST', '/kms/articles', { title: 'KMSE2E מאמר בתיקייה', zone: 'personal', folder_id: fA.id, content: '<p>נוהל גיבוי qqxylophone</p>', tags: [] })).body;
    await api('POST', '/kms/articles', { title: 'KMSE2E מאמר עמוק', zone: 'personal', folder_id: fB.id, content: '<p>x</p>', tags: [] });

    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async name => SHOTS && page.screenshot({ path: `${SHOTS}/kms-${name}.png` });
    const row = name => page.locator('[role="treeitem"]').filter({ hasText: name }).first();
    try {
        await page.goto(`${BASE}/internal-kms`);
        await page.getByRole('tree').waitFor({ timeout: 20000 });
        await row('KMSE2E ראשית').click();
        await row('KMSE2E מאמר בתיקייה').waitFor({ timeout: 8000 });
        check('articles are listed inside their folder', true);
        await row('KMSE2E מאמר בתיקייה').click();
        await page.getByText('נוהל גיבוי').first().waitFor({ timeout: 8000 });
        check('article opens from the tree', true);
        await shot('01-open');

        // edit and save: the article stays in its folder
        await page.getByRole('button', { name: /ערוך|עריכה/ }).first().click();
        await page.getByRole('button', { name: /^(שמור|שמירה)/ }).first().click();
        await page.waitForTimeout(1200);
        check('editing keeps the article in its folder', (await tree()).articles.get('KMSE2E מאמר בתיקייה').folder_id === fA.id);

        // folder color
        await row('KMSE2E ראשית').click({ button: 'right' });
        await page.getByRole('button', { name: 'צבע ירוק' }).click();
        await page.waitForTimeout(600);
        check('folder color saved', (await tree()).folders.get('KMSE2E ראשית').color === 'green');

        // content search
        const search = page.getByRole('textbox', { name: 'חיפוש במאגר המידע' });
        await search.fill('qqxylophone');
        await page.getByText('נמצא בתוכן המאמר').waitFor({ timeout: 8000 });
        check('content search', await page.locator('[data-kb-result]').filter({ hasText: 'KMSE2E מאמר בתיקייה' }).count() === 1);
        await search.press('Escape');

        // delete the top folder: its subfolder moves up with its article
        await row('KMSE2E ראשית').click({ button: 'right' });
        await page.getByRole('menuitem', { name: 'מחיקת תיקייה' }).click();
        await page.waitForTimeout(1200);
        const t = await tree();
        check('deleting a folder keeps its subfolder (moved up)', !t.folders.has('KMSE2E ראשית') && t.folders.get('KMSE2E משנה')?.parent_id == null
            && t.articles.get('KMSE2E מאמר עמוק')?.folder_id === fB.id);
        await shot('02-after-delete');
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        const t = await tree().catch(() => null);
        if (t) {
            for (const a of t.articles.values()) if (a.title.startsWith('KMSE2E')) await api('DELETE', `/kms/articles/${a.id}`);
            for (const f of t.folders.values()) if (f.name.startsWith('KMSE2E')) await api('DELETE', `/kms/folders/${f.id}`);
        }
        // deleted personal articles go to the trash since 2026-10-09 — empty it too
        const trash = await api('GET', '/kms/trash?zone=personal').catch(() => null);
        for (const a of (trash?.body || trash || [])) if (a?.title?.startsWith('KMSE2E')) await api('DELETE', `/kms/trash/${a.id}`);
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
