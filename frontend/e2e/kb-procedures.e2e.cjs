/*
 * End-to-end test of «נהלי החברה» in a company's knowledge base (components/KnowledgeBase/ProceduresBlock.tsx,
 * pages/KnowledgeBasePage.tsx, backend routers/knowledge.py guard_procedure).
 *   E2E_TOKEN=<Creator JWT> E2E_WRITER_TOKEN=<JWT with portfolio.kb:write only> E2E_COMPANY=<a test-only company> \
 *     E2E_BASE=http://127.0.0.1 node e2e/kb-procedures.e2e.cjs        (optional E2E_CHROME, E2E_SHOTS)
 * Creates articles «e2e נוהל …» in the company and deletes them at the end.
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN, WRITER = process.env.E2E_WRITER_TOKEN, COMPANY = process.env.E2E_COMPANY;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !WRITER || !COMPANY) { console.error('E2E_TOKEN, E2E_WRITER_TOKEN and E2E_COMPANY are required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const api = async (method, url, body) => {
    const r = await fetch(`${BASE}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, body: await r.json().catch(() => null) };
};

(async () => {
    const plain = (await api('POST', `/companies/${COMPANY}/articles`, { title: 'e2e נוהל קיים', content: '<p>נוהל עבודה</p>', tags: [] })).body;
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const errors = [];
    const open = async token => {
        const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
        page.on('pageerror', e => errors.push(String(e)));
        page.on('dialog', d => d.accept());
        await page.addInitScript(t => localStorage.setItem('token', t), token);
        return page;
    };
    try {
        const page = await open(TOKEN);
        const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/kb-procedures-${n}.png` });
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb`);
        await page.getByTestId('kb-procedures').waitFor({ timeout: 20000 });
        check('block under «מאמר חדש»: empty, with «הוספה» for the permission', await page.getByTestId('kb-procedure').count() === 0
            && await page.getByTestId('kb-procedure-add').count() === 1);

        // a new procedure
        await page.getByTestId('kb-procedure-add').click();
        await page.getByTestId('kb-procedure-new').click();
        await page.getByText('נוהל חדש של החברה').waitFor();
        await page.getByLabel('כותרת המאמר').fill('e2e נוהל חדש');
        await page.getByRole('button', { name: 'שמור', exact: true }).click();
        await page.getByTestId('kb-procedure-banner').waitFor({ timeout: 15000 });
        check('new procedure: saved with the banner and listed in the block', await page.getByTestId('kb-procedure').count() === 1);

        // an existing article
        await page.getByTestId('kb-procedure-add').click();
        await page.getByTestId('kb-procedure-mark').click();
        await page.getByTestId('kb-procedure-pick').fill('e2e נוהל קיים');
        await page.getByRole('option', { name: 'e2e נוהל קיים' }).click();
        await page.getByTestId('kb-procedure-pick-save').click();
        await page.getByText('המאמר נקבע כנוהל של החברה').waitFor();
        check('existing article: marked, two procedures, no more «הוספה»', await page.getByTestId('kb-procedure').count() === 2
            && await page.getByTestId('kb-procedure-add').count() === 0);
        await shot('creator');

        // the company home shows them
        await page.goto(`${BASE}/portfolio/${COMPANY}/home`);
        await page.getByTestId('home-procedures').waitFor({ timeout: 15000 });
        check('company home: procedures in the header', await page.getByTestId('home-procedures').getByRole('link').count() === 2
            || await page.getByTestId('home-procedures').locator('.MuiChip-root').count() === 2);

        // a writer without the permission reads them, cannot change them
        const w = await open(WRITER);
        await w.goto(`${BASE}/portfolio/${COMPANY}/kb`);
        await w.getByTestId('kb-procedure').first().waitFor({ timeout: 20000 });
        check('writer: sees the procedures, no «הוספה»', await w.getByTestId('kb-procedure').count() === 2 && await w.getByTestId('kb-procedure-add').count() === 0);
        await w.getByTestId('kb-procedure').first().click();
        await w.getByTestId('kb-procedure-banner').waitFor();
        check('writer: no edit / delete on a procedure', await w.getByRole('button', { name: 'Edit article' }).count() === 0
            && await w.getByRole('button', { name: 'Delete article' }).count() === 0);
        SHOTS && await w.screenshot({ path: `${SHOTS}/kb-procedures-writer.png` });
        await w.goto(`${BASE}/portfolio/${COMPANY}/kb`);
        await w.getByTestId('kb-procedures-landing').waitFor();
        check('writer: procedures on the empty page too', true);
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e).slice(0, 400));
    } finally {
        const t = (await api('GET', `/companies/${COMPANY}/kb`)).body;
        for (const a of (t?.articles || []).filter(a => a.title.startsWith('e2e נוהל'))) await api('DELETE', `/companies/${COMPANY}/articles/${a.id}`);
        await browser.close();
        console.log(`${results.filter(Boolean).length}/${results.length} passed`);
        process.exit(results.every(Boolean) ? 0 : 1);
    }
})();
