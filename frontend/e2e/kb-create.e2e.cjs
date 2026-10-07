/*
 * End-to-end test of creating a KB article (pages/KnowledgeBasePage.tsx) on /portfolio/<company>/kb:
 * a new article with a related article (it was a 500 before 2026-10-07), a file and a diagram chosen before the first
 * save (components/ArticleDraftExtras.tsx) — uploaded / linked right after the article is created.
 *
 *   E2E_TOKEN=<JWT with portfolio.kb:write and portfolio.diagram:write> E2E_COMPANY=<company id> \
 *     E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/kb-create.e2e.cjs
 * Optional: E2E_CHROME, E2E_SHOTS. Everything it created (articles tagged / titled «e2e», the diagram) is deleted.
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
const TITLE = 'e2e מאמר חדש עם קבצים';

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, {
        method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined,
    });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const results = [];
const check = (name, ok, extra = '') => {
    results.push(ok);
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`);
};

(async () => {
    const related = (await api('POST', `/companies/${COMPANY}/articles`, { title: 'e2e מאמר קשור', content: '<p>x</p>', tags: ['e2e'] })).body;
    const diagram = (await api('POST', '/infra-diagrams/', { name: 'e2e דיאגרמה למאמר', company_id: COMPANY })).body;
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/kb-create-${n}.png` });
    let created = null;
    try {
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb`);
        await page.getByRole('button', { name: /מאמר חדש|צור מאמר ראשון/ }).first().click();
        await page.getByLabel('כותרת המאמר').fill(TITLE);
        await page.getByPlaceholder('חפש מאמרים לקישור...').click();
        await page.getByRole('option', { name: 'e2e מאמר קשור' }).click();
        await page.getByTestId('kb-draft-extras').waitFor();
        check('new article: files and diagrams can be chosen before saving', true);
        await page.getByTestId('kb-draft-file').setInputFiles({ name: 'e2e-הוראות.txt', mimeType: 'text/plain', buffer: Buffer.from('e2e attachment') });
        await page.getByTestId('kb-draft-extras').getByText('e2e-הוראות.txt').waitFor();
        if (diagram?.id) {
            await page.getByTestId('kb-draft-diagram').click();
            await page.getByRole('button', { name: /e2e דיאגרמה למאמר/ }).click();
            await page.getByTestId('kb-draft-extras').getByText('e2e דיאגרמה למאמר').waitFor();
        }
        await shot('1-draft');
        await page.getByRole('button', { name: 'שמור', exact: true }).click();
        await page.getByText('מאמר נוצר').waitFor({ timeout: 15000 });
        check('article with a related article is created (no 500)', true);
        await page.getByText(/צורפו 1 קבצים/).waitFor({ timeout: 20000 });
        const t = (await api('GET', `/companies/${COMPANY}/kb`)).body;
        created = t.articles.find(a => a.title === TITLE);
        const files = created ? (await api('GET', `/articles/${created.id}/attachments`)).body : [];
        check('the chosen file is uploaded to the new article', Array.isArray(files) && files.some(f => f.filename === 'e2e-הוראות.txt'));
        if (diagram?.id) {
            const linked = (await api('GET', `/infra-diagrams/by-article/${created.id}`)).body || [];
            check('the chosen diagram is linked to the new article', linked.some(d => d.id === diagram.id));
        }
        await shot('2-saved');
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e).slice(0, 400));
        await shot('99-error');
    } finally {
        const t = (await api('GET', `/companies/${COMPANY}/kb`)).body;
        for (const a of (t?.articles || [])) if (a.title.startsWith('e2e ')) await api('DELETE', `/companies/${COMPANY}/articles/${a.id}`);
        if (diagram?.id) await api('DELETE', `/infra-diagrams/${diagram.id}`);
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
