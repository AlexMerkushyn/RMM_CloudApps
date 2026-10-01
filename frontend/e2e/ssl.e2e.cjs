/*
 * End-to-end test of the portal SSL page («ניהול» → /admin/ssl, Creator).
 *
 *   E2E_TOKEN=<JWT of a Creator user> E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/ssl.e2e.cjs
 * With E2E_APPLY=1 it really changes nginx on this host: turns HTTPS on with a temporary self-signed certificate
 * (no redirect, so HTTP keeps working), checks https://127.0.0.1, then turns HTTPS off and deletes the certificate.
 * Needs the helper (sudo bash scripts/install_tls_helper.sh). Optional: E2E_CHROME, E2E_SHOTS=<dir>.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, {
        method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined,
    });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const NAME = 'ZZ-E2E self-signed';

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1400, height: 1000 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true });
    const before = (await api('GET', '/tls/status')).body?.settings;
    try {
        await page.goto(`${BASE}/admin/ssl`);
        await page.getByText('תעודת SSL של הפורטל', { exact: true }).first().waitFor({ timeout: 20000 });
        check('page opens', true);
        await shot('01-page');

        await page.getByRole('button', { name: 'חתימה עצמית' }).click();
        const dlg = page.getByRole('dialog');
        await dlg.getByLabel('שמות וכתובות IP').waitFor();
        await dlg.getByRole('button', { name: 'צור' }).click();
        await page.getByText('נוצרה תעודה חתומה עצמית').waitFor({ timeout: 10000 });
        const certs = (await api('GET', '/tls/certificates')).body;
        const mine = certs.find(c => c.source === 'self_signed' && !c.is_active);
        await api('DELETE', `/tls/certificates/${mine.id}`);   // recreate with a recognizable name via API
        const created = await api('POST', '/tls/certificates/self-signed', { name: NAME, domains: before.server_names, days: 7 });
        check('self-signed certificate created', created.status === 201);
        await page.reload();
        await page.getByText(NAME).first().waitFor();

        if (process.env.E2E_APPLY === '1') {
            await page.getByLabel('HTTPS פעיל').check();
            await page.getByLabel('תעודה', { exact: true }).click();
            await page.getByRole('option', { name: new RegExp(NAME) }).click();
            await page.getByLabel('הפניית HTTP ל-HTTPS').uncheck();
            await page.getByRole('button', { name: 'החל על האתר' }).click();
            await page.getByText('ההגדרות הוחלו על האתר').waitFor({ timeout: 30000 });
            await page.getByText(/תעודה לא מאושרת|תעודה מאושרת/).first().waitFor({ timeout: 15000 });
            check('HTTPS on: live check shows the certificate', true);
            await shot('02-https-on');
            const https = await fetch('https://127.0.0.1/', { }).catch(e => e);
            check('http still served', (await fetch(`${BASE}/`)).status === 200, `${https?.cause?.code || ''}`);

            await page.getByLabel('HTTPS פעיל').uncheck();
            await page.getByRole('button', { name: 'החל על האתר' }).click();
            let st = null;
            for (let i = 0; i < 30; i++) {
                st = (await api('GET', '/tls/status')).body;
                if (st.helper.applied.https === false) break;
                await page.waitForTimeout(1000);
            }
            check('HTTPS off again', st.settings.https === false && st.helper.applied.https === false);
        }
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        const st = (await api('GET', '/tls/status')).body;
        if (st?.settings?.https && before && !before.https) {
            await api('PUT', '/tls/settings', { https: false, redirect: true, hsts: false, server_names: before.server_names });
        }
        for (const c of (await api('GET', '/tls/certificates')).body || []) {
            if (c.name === NAME || (c.source === 'self_signed' && c.created_at && Date.now() - new Date(c.created_at + 'Z') < 600000 && !c.is_active)) {
                await api('DELETE', `/tls/certificates/${c.id}`);
            }
        }
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
