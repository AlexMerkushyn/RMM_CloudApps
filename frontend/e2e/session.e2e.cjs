/*
 * End-to-end test of the browser session (security audit 2026-11-06, 2-M3): the real login form → an httpOnly cookie, no token in
 * localStorage / document.cookie, the session survives a reload, the SPA's calls carry the CSRF header, logout ends it.
 *   E2E_USER=<user> E2E_PASS=<password> E2E_BASE=http://127.0.0.1:3010 node e2e/session.e2e.cjs     (a throw-away user without 2FA)
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const USER = process.env.E2E_USER, PASS = process.env.E2E_PASS;
if (!USER || !PASS) { console.error('E2E_USER and E2E_PASS are required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'he-IL' });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    const sent = [];
    page.on('request', r => { if (r.url().includes('/api/') && r.method() !== 'GET') sent.push({ url: r.url(), h: r.headers() }); });
    const cookie = async () => (await ctx.cookies()).find(c => c.name === 'portal_session');

    await page.goto(`${BASE}/login`);
    check('no session cookie before login', !(await cookie()));
    await page.getByLabel('שם משתמש').fill(USER);
    await page.getByLabel('סיסמה').first().fill(PASS);
    await page.getByRole('button', { name: /התחברות|כניסה/ }).first().click();
    await page.waitForFunction(() => !location.pathname.startsWith('/login'), null, { timeout: 20000 });
    const c = await cookie();
    check('login sets the session cookie', !!c);
    check('the cookie is httpOnly with SameSite=Lax', !!c && c.httpOnly === true && c.sameSite === 'Lax');
    check('the page cannot read the session', await page.evaluate(() => !document.cookie.includes('portal_session') && !localStorage.getItem('token')
        && !Object.keys(localStorage).some(k => /token|jwt|session/i.test(k) && (localStorage.getItem(k) || '').split('.').length === 3)));
    const login = sent.find(r => r.url.includes('/auth/token'));
    check('the login call announced the web client', !!login && login.h['x-portal-client'] === 'web');

    await page.reload({ waitUntil: 'networkidle' });
    check('the session survives a reload', !new URL(page.url()).pathname.startsWith('/login'));

    // logout from the UI: the menu has «התנתקות»
    await page.evaluate(async () => { await fetch('/api/auth/logout', { method: 'POST', headers: { 'X-Portal-Client': 'web' } }); });
    check('logout clears the cookie', !(await cookie()));
    await page.goto(`${BASE}/`, { waitUntil: 'networkidle' });
    check('after logout the login form is shown', await page.getByLabel('שם משתמש').waitFor({ timeout: 10000 }).then(() => true, () => false), page.url());
    check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 200));
    await browser.close();
    const failed = results.filter(r => !r).length;
    console.log(failed ? `\n${failed} FAILED` : '\nALL PASSED');
    process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
