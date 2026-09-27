/*
 * End-to-end test of the domain monitoring pages (list /domains and the domain page /domains/:id).
 *
 * Needs a running dev frontend and API:
 *   API_TARGET=http://127.0.0.1:8000 PORT=3010 npm run dev
 *   E2E_TOKEN=<JWT of a user with domains:write> E2E_DOMAIN=<url of a domain that has a full scan> \
 *     E2E_BASE=http://127.0.0.1:3010 E2E_API=http://127.0.0.1:8000 node e2e/domains.e2e.cjs
 * Optional: E2E_CHROME=/usr/bin/google-chrome, E2E_SHOTS=<dir for screenshots>.
 *
 * Downloads the Excel export. Adds a temporary domain "zz-e2e-<ts>.example" through the UI and deletes it. Exit code 1 on failure.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:3010';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const DOMAIN = process.env.E2E_DOMAIN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !DOMAIN) {
    console.error('E2E_TOKEN and E2E_DOMAIN are required');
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

const results = [];
const check = (name, ok, extra = '') => {
    results.push(ok);
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`);
};
const TEMP = `zz-e2e-${Date.now()}.example`;

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async name => SHOTS && page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
    try {
        await page.goto(`${BASE}/domains`);
        await page.locator('tbody tr').first().waitFor({ timeout: 20000 });
        const rows = await page.locator('tbody tr').count();
        check('list shows domains', rows > 0, `${rows} rows`);
        check('filter chips', await page.getByText(/^בעיות \(\d+\)$/).count() === 1);
        await shot('01-list');

        // sorting by a column works (it did not before: setSortField was never called)
        await page.getByRole('button', { name: 'רשם' }).click();
        const firstRegistrar = await page.locator('tbody tr').first().locator('td').nth(5).innerText();
        await page.getByRole('button', { name: 'רשם' }).click();
        const lastRegistrar = await page.locator('tbody tr').first().locator('td').nth(5).innerText();
        check('column sort toggles', firstRegistrar !== lastRegistrar || rows < 2, `${firstRegistrar} / ${lastRegistrar}`);

        // Excel export of everything
        const [download] = await Promise.all([
            page.waitForEvent('download', { timeout: 30000 }),
            page.getByRole('button', { name: 'ייצוא לאקסל' }).click(),
        ]);
        check('Excel export downloads', /\.xlsx$/.test(download.suggestedFilename()), download.suggestedFilename());

        // add a domain through the dialog: the URL is normalized
        await page.getByRole('button', { name: 'הוסף דומיינים' }).click();
        await page.locator('textarea').first().fill(`https://${TEMP.toUpperCase()}/path`);
        await page.getByRole('button', { name: 'הוסף', exact: true }).click();
        await page.getByText(TEMP, { exact: true }).first().waitFor({ timeout: 10000 });
        check('add normalizes the URL', true);

        // the domain page of a scanned domain
        await page.getByPlaceholder(/חיפוש/).fill(DOMAIN);
        await page.locator('tbody tr').filter({ hasText: DOMAIN }).first().click();
        await page.waitForURL(/\/domains\/[0-9a-f-]+/);
        await page.getByRole('tab', { name: /סקירה/ }).waitFor({ timeout: 20000 });
        check('row click opens the domain page', page.url().includes('/domains/'));
        check('overview has findings', await page.getByText(/^ממצאים \(/).count() === 1);
        await shot('02-overview');

        const tabs = [
            ['רישום ובעלים', 'מקור הנתונים'],
            ['רשומות DNS', /^כל הרשומות \(\d+\)$/],
            ['דואר', /שרתי דואר נכנס/],
            ['SSL ואתר', /תעודות SSL \(/],
            ['שרתי שמות', /שרתי שמות \(\d+\)/],
            ['אבטחה', /^כתובות IP \(/],
            ['היסטוריה', /בדיקות מלאות \(/],
        ];
        for (const [tab, marker] of tabs) {
            await page.getByRole('tab', { name: new RegExp(`^${tab}`) }).click();
            const ok = await page.getByText(marker).first().waitFor({ timeout: 8000 }).then(() => true, () => false);
            check(`tab ${tab}`, ok);
            await shot(`03-tab-${tab.replace(/\s+/g, '_')}`);
        }
        check('tab is kept in the URL', page.url().includes('tab=history'));

        // DNS tab: type filter
        await page.getByRole('tab', { name: /^רשומות DNS/ }).click();
        await page.getByText(/^כל הרשומות \(\d+\)$/).waitFor();
        const records = page.locator('table').nth(1).locator('tbody tr');
        await records.first().waitFor();
        const all = await records.count();
        await page.getByRole('button', { name: /^MX \(\d+\)$/ }).click().catch(() => {});
        const mx = await records.count();
        check('DNS type filter', mx > 0 && mx <= all, `${mx}/${all}`);

        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        const list = await api('GET', '/domains');
        for (const d of (list.body || []).filter(d => d.url === TEMP)) await api('DELETE', `/domains/${d.id}`);
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
