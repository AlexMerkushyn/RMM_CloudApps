/**
 * The remote-access setup wizard (docs/REMOTE_ACCESS.md «אשף ההגדרה»): the two routes, the token step, the steps of each
 * route, phone width. Never connects to Cloudflare (no token is entered); the route is put back afterwards.
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/remote-wizard.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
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
    const page = await browser.newPage({ viewport: { width: 1400, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/ra-${n}.png`, fullPage: true });
    const api = async (method, path, body) => page.evaluate(async ([m, p, b, t]) => {
        const r = await fetch(`/api${p}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, path, body, TOKEN]);
    let modeWas = 'off';
    try {
        await page.goto(`${BASE}/admin/security/remote`);
        modeWas = (await api('GET', '/remote-access/settings')).json.settings.mode || 'off';
        await page.getByRole('tab', { name: 'אשף ההגדרה' }).click();
        await page.getByTestId('ra-wizard').waitFor({ timeout: 20000 });
        check('two routes', await page.getByTestId('ra-mode-hybrid').count() === 1 && await page.getByTestId('ra-mode-cloudflare_only').count() === 1);
        await page.getByTestId('ra-mode-hybrid').click();
        await page.getByTestId('ra-next').waitFor();
        await page.waitForFunction(() => !document.querySelector('[data-testid="ra-next"]').disabled);
        check('hybrid: 7 steps, ends with «סיום»', await page.locator('.MuiStep-root').count() === 7 && await page.getByRole('button', { name: 'סיום' }).count() === 1);
        await shot('mode');
        await page.getByTestId('ra-next').click();
        check('token step: link and the 5 permissions', await page.getByRole('link', { name: /API Tokens/ }).count() === 1
            && await page.getByText('Access: Apps and Policies').count() === 1 && await page.getByTestId('ra-token').count() === 1);
        check('no next before a working token', await page.getByTestId('ra-next').isDisabled());
        await shot('token');
        await page.getByRole('button', { name: 'מסלול' }).click();
        await page.getByTestId('ra-mode-cloudflare_only').click();
        await page.getByRole('button', { name: 'סגירת הגישה הישירה' }).waitFor();
        check('only Cloudflare: 8 steps with moving the services and locking', await page.locator('.MuiStep-root').count() === 8
            && await page.getByRole('button', { name: 'העברת השירותים' }).count() === 1);
        await page.getByRole('button', { name: 'סגירת הגישה הישירה' }).click();
        check('locking only from Cloudflare + the emergency command', await page.getByText(/הנעילה אפשרית רק כשאתם מחוברים דרך Cloudflare/).count() === 1
            && await page.getByText(/app.remote_unlock/).count() === 1);
        await shot('lock');
        await page.setViewportSize({ width: 390, height: 844 });
        await page.getByRole('button', { name: 'מסלול' }).click();
        const sw = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', sw <= 1, String(sw));
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('run', false, String(e));
        await shot('error');
    } finally {
        await api('PUT', '/remote-access/wizard/mode', { mode: modeWas });
        await browser.close();
    }
    const ok = results.filter(Boolean).length;
    console.log(`\n${ok}/${results.length} passed`);
    process.exit(ok === results.length ? 0 : 1);
})();
