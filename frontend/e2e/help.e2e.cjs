/*
 * End-to-end test of «מרכז הידע» (pages/HelpPortal.tsx, src/help/*, docs/PROJECT_STATE.md §5.27). Read-only.
 *   E2E_TOKEN=<JWT of any user> E2E_BASE=http://127.0.0.1 node e2e/help.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Checks: the home page and its 15 categories, the search (exact phrase, a prefix + niqqud variant, no result), an
 * article with its outline and an inner link, the context article behind the «?» address (`?from=`), a missing article,
 * and that EVERY article renders (a title, a body, no page error).
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/help-${n}.png` }); };

    // home
    await page.goto(`${BASE}/help`);
    await page.getByTestId('help-home').waitFor({ timeout: 20000 });
    check('home: 15 categories', await page.getByTestId('help-category-card').count() === 15, String(await page.getByTestId('help-category-card').count()));
    await shot('home');

    // search: exact phrase
    const box = page.getByTestId('help-search-big');
    await box.fill('מתג בטיחות');
    await page.getByTestId('help-search-popup').waitFor({ timeout: 5000 });
    const firstHit = await page.getByTestId('help-hit').first().textContent();
    check('search «מתג בטיחות» → the C-Data safety article first', /מתג הבטיחות/.test(firstHit || ''), (firstHit || '').slice(0, 60));
    // prefix after a one-letter prefix + final letters
    await box.fill('והסיסמה');
    await page.getByTestId('help-search-popup').waitFor({ timeout: 5000 });
    check('search with a prefix letter finds results', await page.getByTestId('help-hit').count() > 0);
    // nothing found
    await box.fill('zzqqxx');
    await page.waitForTimeout(500);
    check('search with no match shows no hits', await page.getByTestId('help-hit').count() === 0);
    await box.press('Enter');
    await page.getByTestId('help-search-page').waitFor({ timeout: 5000 });
    check('Enter opens the search page', /\/help\/search/.test(page.url()), page.url());

    // an article with an outline and an inner link
    await page.goto(`${BASE}/help/start/welcome`);
    await page.getByTestId('help-article').waitFor({ timeout: 10000 });
    check('article: title and body', (await page.getByTestId('help-article-title').textContent() || '').length > 3
        && (await page.getByTestId('help-article-body').textContent() || '').length > 500);
    check('article: outline (toc) is shown', await page.getByTestId('help-toc').count() > 0);
    await shot('article');
    await page.getByTestId('help-article-body').locator('a[href^="/help/"]').first().click();
    await page.getByTestId('help-article').waitFor({ timeout: 10000 });
    check('inner link stays in the help portal', /\/help\//.test(page.url()) && !/welcome$/.test(page.url()), page.url());

    // context behind the «?» button
    await page.goto(`${BASE}/help?from=${encodeURIComponent('/cdata/subscriptions')}`);
    await page.getByTestId('help-article-title').waitFor({ timeout: 10000 });
    check('?from=/cdata/subscriptions opens the subscriptions article', /\/help\/cdata\/subscriptions/.test(page.url()), page.url());
    await page.goto(`${BASE}/help?from=${encodeURIComponent('/no/such/screen')}`);
    await page.waitForTimeout(1500);
    check('?from= of an unknown screen falls back to the main-screen article', /\/help\/start\/interface/.test(page.url()), page.url());

    // a missing article
    await page.goto(`${BASE}/help/start/no-such-article`);
    await page.getByTestId('help-not-found').waitFor({ timeout: 10000 });
    check('missing article → not found', true);

    // every article renders
    await page.goto(`${BASE}/help`);
    await page.getByTestId('help-home').waitFor({ timeout: 20000 });
    const hrefs = await page.evaluate(() => [...new Set([...document.querySelectorAll('a[href^="/help/"]')]
        .map(a => a.getAttribute('href')).filter(h => /^\/help\/[a-z0-9-]+\/[a-z0-9-]+$/.test(h)))]);
    // the home page lists only some articles — read the whole tree from the sidebar categories as well
    const cats = await page.evaluate(() => [...new Set([...document.querySelectorAll('a[href^="/help/"]')]
        .map(a => a.getAttribute('href')).filter(h => /^\/help\/[a-z0-9-]+$/.test(h) && h !== '/help/search'))]);
    const all = new Set(hrefs);
    for (const c of cats) {
        await page.goto(`${BASE}${c}`);
        await page.getByTestId('help-category').waitFor({ timeout: 10000 }).catch(() => undefined);
        (await page.evaluate(() => [...document.querySelectorAll('a[href^="/help/"]')].map(a => a.getAttribute('href'))))
            .filter(h => /^\/help\/[a-z0-9-]+\/[a-z0-9-]+$/.test(h)).forEach(h => all.add(h));
    }
    let broken = [];
    for (const h of all) {
        await page.goto(`${BASE}${h}`);
        const ok = await page.getByTestId('help-article').waitFor({ timeout: 8000 }).then(() => true).catch(() => false);
        const len = ok ? (await page.getByTestId('help-article-body').textContent() || '').length : 0;
        if (!ok || len < 100) broken.push(h);
    }
    check(`every article renders (${all.size})`, all.size >= 100 && broken.length === 0, broken.join(', '));
    check('no page errors', errors.length === 0, errors.slice(0, 2).join(' | '));

    await browser.close();
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
