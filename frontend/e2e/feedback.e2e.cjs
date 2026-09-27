/*
 * End-to-end test of the feedback button (red panda) and the Creator reports page.
 *
 *   E2E_TOKEN=<JWT of a Creator user> E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/feedback.e2e.cjs
 * With E2E_SUBMIT=1 the report is really sent (and e-mailed to the recipients!), then checked on /feedback.
 * Optional: E2E_CHROME, E2E_SHOTS=<dir>, E2E_KEEP=1 to keep the submitted report.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }

const api = async (method, url) => {
    const res = await fetch(`${API}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}` } });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1400, height: 900 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/${n}.png` });
    let number = null;
    try {
        await page.goto(`${BASE}/domains`);
        await page.locator('tbody tr').first().waitFor({ timeout: 20000 });
        const fab = page.getByRole('button', { name: 'דיווח על באג או הצעה' });
        check('red panda button visible', await fab.isVisible());
        await shot('01-button');
        await fab.click();
        await page.getByText('דיווח על באג או הצעה', { exact: true }).waitFor({ timeout: 20000 });
        await page.getByText(/^צילומי מסך \(1\/6\)$/).waitFor({ timeout: 15000 });
        check('opening takes a screenshot automatically', true);
        await shot('02-form');

        // markup editor
        await page.getByRole('button', { name: 'סמן על הצילום' }).first().click();
        const canvas = page.locator('canvas');
        await canvas.waitFor();
        const box = await canvas.boundingBox();
        await page.mouse.move(box.x + 40, box.y + 40);
        await page.mouse.down();
        await page.mouse.move(box.x + 200, box.y + 120, { steps: 5 });
        await page.mouse.up();
        await shot('03-markup');
        await page.getByRole('button', { name: 'שמור', exact: true }).click();
        check('markup editor saves', await page.getByText(/^צילומי מסך \(1\/6\)$/).isVisible());

        await page.getByLabel('כותרת קצרה').fill('בדיקת מערכת — דיווח לדוגמה (אפשר למחוק)');
        await page.getByLabel(/מה קרה\? תאר את הבעיה/).fill('זהו דיווח בדיקה אוטומטי של טופס הדיווחים והצילום.');
        await page.getByLabel(/איך לשחזר/).fill('1. נכנסים לדף הדומיינים\n2. לוחצים על הפנדה');
        await page.getByRole('button', { name: 'מה יישלח?' }).click();
        check('diagnostics preview', await page.getByText('"viewport"').first().isVisible().catch(() => false)
            || (await page.locator('pre').innerText()).includes('viewport'));

        if (process.env.E2E_SUBMIT === '1') {
            await page.getByRole('button', { name: 'שלח דיווח' }).click();
            const toast = page.getByText(/הדיווח #\d+ נשלח/);
            await toast.waitFor({ timeout: 20000 });
            number = Number((await toast.innerText()).match(/#(\d+)/)[1]);
            check('report submitted', number > 0, `#${number}`);

            await page.goto(`${BASE}/feedback?open=${number}`);
            await page.getByText('בדיקת מערכת — דיווח לדוגמה (אפשר למחוק)').first().waitFor({ timeout: 15000 });
            await page.locator('.MuiDialog-root img').first().waitFor({ timeout: 10000 });
            check('Creator sees the report with its screenshot', true);
            await shot('04-report');
            let status = null;
            for (let i = 0; i < 20 && !status; i++) {
                const r = await api('GET', `/feedback/${number}`);
                status = r.body?.email_status;
                if (!status) await page.waitForTimeout(1500);
            }
            check('e-mail sent', status === 'sent', `${status}`);

            // closing e-mail to the reporter
            await page.getByRole('button', { name: 'עדכן את המדווח במייל' }).click();
            const msg = page.getByLabel('ההודעה');
            await msg.waitFor();
            check('reporter notice has a template', (await msg.inputValue()).includes('תוקן'));
            await shot('05-notice');
            await page.getByRole('button', { name: 'שלח למדווח' }).click();
            await page.getByText(/המדווח עודכן במייל ב-/).waitFor({ timeout: 30000 });
            const after = await api('GET', `/feedback/${number}`);
            check('reporter notified and status done', after.body?.status === 'done' && !!after.body?.reporter_notified_at);
        } else {
            await page.getByRole('button', { name: 'סגור (הטיוטה נשמרת)' }).click();
            await fab.click();
            check('draft kept after closing', (await page.getByLabel('כותרת קצרה').inputValue()).startsWith('בדיקת מערכת'));
        }
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        if (number && process.env.E2E_KEEP !== '1') await api('DELETE', `/feedback/${number}`);
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
