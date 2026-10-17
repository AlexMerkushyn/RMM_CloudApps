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
        check('summary tiles: action / improve / ok / expiring / score / no company', await page.getByTestId('dom-tiles').locator('.MuiCard-root').count() === 6);
        check('levels instead of «N warnings»', await page.getByTestId('dom-level').first().innerText().then(t => /דורש טיפול|מומלץ לשפר|תקין|לא נבדק/.test(t)));
        await shot('01-list');
        // a tile filters the list
        const action = Number((await page.getByTestId('dom-tile-fail').innerText()).replace(/\D+/g, ''));
        await page.getByTestId('dom-tile-fail').click();
        const filtered = await page.locator('tbody tr').count();
        check('tile «דורש טיפול» filters', filtered === action || (action === 0 && filtered === 0), `${filtered}/${action}`);
        await page.getByTestId('dom-tile-fail').click();
        // a common issue filters too
        if (await page.getByTestId('dom-common').count()) {
            await page.getByTestId('dom-common').locator('.MuiChip-root').first().click();
            const n = await page.locator('tbody tr').count();
            check('common issue filters', n > 0 && n < rows, String(n));
            await page.getByRole('button', { name: 'ניקוי' }).click();
        }
        // explanation on hover
        await page.getByTestId('dom-level').first().hover();
        check('explanation on hover', await page.getByRole('tooltip').getByText(/ציון|דורש טיפול|מומלץ לשפר|תקין|לא נבדק/).first().waitFor({ timeout: 5000 }).then(() => true, () => false));
        await page.mouse.move(0, 0);

        // sorting by a column works
        await page.getByRole('button', { name: 'מצב', exact: true }).click();
        const first = await page.locator('tbody tr').first().locator('td').first().innerText();
        await page.mouse.move(0, 0);
        await page.waitForTimeout(400);
        await page.getByRole('button', { name: 'מצב', exact: true }).click();
        const last = await page.locator('tbody tr').first().locator('td').first().innerText();
        check('column sort toggles', first !== last || rows < 2, `${first.split('\n')[0]} / ${last.split('\n')[0]}`);
        // company suggestions dialog
        if (await page.getByTestId('dom-suggestions').count()) {
            await page.getByTestId('dom-suggestions').click();
            check('company suggestions with reasons', await page.getByTestId('dom-suggest-table').locator('tbody tr').count() > 0);
            await shot('01b-suggestions');
            await page.getByRole('button', { name: 'סגירה' }).click();
        }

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
        check('overview: findings by level', await page.getByText('מה למצוא ולתקן').count() === 1 && await page.locator('[data-testid^="tier-"]').count() > 0);
        check('domain page: customer link / suggestion', await page.getByTestId('dom-company').count() === 1);
        await shot('02-overview');

        // a person's word on a finding (2026-10-17): «מקובל» moves it to «מקובלים»; «ביטול הסימון» brings it back (the domain is real — leave it as it was)
        const act = page.getByTestId('finding-act').first();
        if (await act.count()) {
            const before = await page.locator('[data-testid="tier-accepted"]').count();
            await act.click();
            await page.getByTestId('ov-accepted').click();
            await page.getByLabel('הערה (למה)').fill('e2e');
            await page.getByTestId('ov-save').click();
            await page.getByTestId('tier-accepted').waitFor({ timeout: 10000 });
            check('«מקובל» moves the finding to «מקובלים»', await page.getByTestId('tier-accepted').count() === 1);
            await page.getByTestId('tier-accepted').getByText(/מקובלים/).click();
            const accepted = page.getByTestId('tier-accepted').getByTestId('finding-act');
            await accepted.last().click();
            await page.getByRole('button', { name: 'ביטול הסימון' }).click();
            await page.waitForTimeout(1500);
            check('«ביטול הסימון» restores it', await page.locator('[data-testid="tier-accepted"]').count() === before);
        }
        // the e-mail link «ביטול התראה» opens the question (cancelled here — nothing changes)
        await page.goto(page.url().split('?')[0] + '?mute=ssl_expiry');
        const asked = await page.getByTestId('mute-confirm').waitFor({ timeout: 10000 }).then(() => true, () => false);
        check('the e-mail link opens «ביטול התראה»', asked);
        if (asked) await page.getByRole('button', { name: 'ביטול', exact: true }).click();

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

        // a domain with a ready fix: DMARC record to copy
        const withFix = (list0 => list0.find(d => (d.summary?.issues || []).includes('mail.dmarc_missing') || (d.summary?.issues || []).includes('mail.dmarc_none')))((await api('GET', '/domains')).body || []);
        if (withFix) {
            await page.goto(`${BASE}/domains/${withFix.id}`);
            await page.getByText('מה למצוא ולתקן').waitFor({ timeout: 20000 });
            check('ready DNS fix under the finding', await page.getByTestId('dom-fix').first().getByText('_dmarc.').count() > 0);
            await shot('04-fix');
        }
        // phone: cards, no horizontal scroll
        await page.setViewportSize({ width: 390, height: 844 });
        await page.goto(`${BASE}/domains`);
        await page.getByTestId('dom-cards').waitFor({ timeout: 20000 });
        const sw = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: cards, no horizontal scroll', sw <= 1, String(sw));
        await shot('05-phone');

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
