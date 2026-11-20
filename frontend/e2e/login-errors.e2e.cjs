/*
 * The login screen tells a server failure from a wrong password (incident 2026-11-20, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md:
 * the database was down for 19 hours and the screen said «שם משתמש או סיסמה שגויים»). The answers of /api/auth/token are
 * faked in the browser — nothing reaches the database.
 *   E2E_BASE=http://127.0.0.1:3010 node e2e/login-errors.e2e.cjs
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

const CASES = [
    ['401 (the API says it in English) → Hebrew wrong password', r => r.fulfill({ status: 401, contentType: 'application/json', body: JSON.stringify({ detail: 'Incorrect username or password' }) }), 'שם משתמש או סיסמה שגויים'],
    ['500 without detail (nginx / HTML) → server error, not «wrong password»', r => r.fulfill({ status: 500, contentType: 'text/html', body: '<html>500</html>' }), 'שגיאת שרת'],
    ['502 from nginx (API down) → server error', r => r.fulfill({ status: 502, contentType: 'text/html', body: '<html>Bad Gateway</html>' }), 'שגיאת שרת'],
    ['503 from the API (database down) → its own text', r => r.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'השרת אינו זמין כרגע: אין חיבור למסד הנתונים. פנו למנהל המערכת', code: 'db_unavailable' }) }), 'אין חיבור למסד הנתונים'],
    ['no answer at all → no connection to the portal server', r => r.abort('connectionrefused'), 'אין תקשורת עם שרת הפורטל'],
];

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'he-IL' });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    for (const [name, answer, expected] of CASES) {
        await page.unroute('**/api/auth/token').catch(() => undefined);
        await page.route('**/api/auth/token', answer);
        await page.goto(`${BASE}/login`);
        await page.getByLabel('שם משתמש').fill('e2e_nobody');
        await page.getByLabel('סיסמה').first().fill('not-a-password');
        await page.getByRole('button', { name: /התחברות|כניסה/ }).first().click();
        const alert = page.getByRole('alert').filter({ hasText: expected });
        const seen = await alert.first().waitFor({ timeout: 8000 }).then(() => true, () => false);
        const text = seen ? await alert.first().innerText() : (await page.getByRole('alert').allInnerTexts()).join(' | ');
        check(name, seen && (expected === 'שם משתמש או סיסמה שגויים' || !text.includes('סיסמה שגויים')), text.slice(0, 100));
    }
    check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 200));
    await browser.close();
    const failed = results.filter(r => !r).length;
    console.log(failed ? `${failed} FAILED` : `ALL ${results.length} PASSED`);
    process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
