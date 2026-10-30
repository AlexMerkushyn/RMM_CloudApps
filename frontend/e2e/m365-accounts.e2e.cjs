/*
 * E2E: several Microsoft 365 accounts of one company (components/M365/M365CompanyView.tsx, docs/m365/README.md § Несколько аккаунтов).
 *   E2E_TOKEN=<JWT of a Creator> node e2e/m365-accounts.e2e.cjs      (a temporary company, a demo account + a second demo tenant inserted
 *   through backend/venv; nothing is read from Microsoft; the company is deleted at the end). Run with env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY.
 */
const path = require('path');
const { chromium } = require('playwright-core');
const { execSync } = require('child_process');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1', TOKEN = process.env.E2E_TOKEN;
const H = { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' };
const call = async (m, p, b) => { const r = await fetch(`${BASE}/api${p}`, { method: m, headers: H, body: b ? JSON.stringify(b) : undefined }); return { status: r.status, json: await r.json().catch(() => null) }; };
let ok = true; const check = (n, v, x = '') => { if (!v) ok = false; console.log(`${v ? 'PASS' : 'FAIL'}  ${n} ${x}`); };
const sql = id => execSync(`cd "${path.join(__dirname, '..', '..', 'backend')}" && set -a && . ./.env && set +a && PYTHONPATH=. ./venv/bin/python "${path.join(__dirname, 'helpers', 'm365_second_tenant.py')}" ${id}`, { shell: '/bin/bash' });
(async () => {
  const name = `e2e-multi-${Date.now()}`;
  const c = (await call('POST', '/companies/', { name, slug: name })).json;
  try {
    const demo = await call('POST', '/m365/connect/demo', { company_id: c.id });
    check('demo account', demo.status === 200);
    sql(c.id);
    const row = (await call('GET', `/m365/tenants/by-company/${c.id}`)).json;
    check('API: two accounts', row.tenants.length === 2);
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await (await browser.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
    const errs = []; page.on('pageerror', e => errs.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    await page.goto(`${BASE}/m365/companies/${c.id}`);
    await page.getByTestId('m365-accounts').waitFor({ timeout: 20000 });
    check('two cards', await page.getByTestId('m365-account-card').count() === 2);
    check('add button', await page.getByTestId('m365-add-account').count() === 1);
    await page.getByTestId('m365-account-card').nth(1).click();
    await page.waitForFunction(() => document.querySelector('[data-testid=m365-account-card][data-selected=true] [data-testid=m365-account-name]')?.textContent.includes('Second'));
    check('second selected, own tabs shown', await page.getByTestId('m365-tab-overview').count() === 1 && page.url().includes('account='));
    await page.getByTestId('m365-account-card').nth(1).getByTestId('m365-account-rename').click();
    await page.getByTestId('m365-rename-input').fill('חברת הבת');
    await page.getByTestId('m365-rename-save').click();
    await page.getByTestId('m365-rename-dialog').waitFor({ state: 'detached', timeout: 10000 });
    await page.waitForFunction(() => [...document.querySelectorAll('[data-testid=m365-account-name]')].some(e => e.textContent === 'חברת הבת'), null, { timeout: 10000 }).catch(() => {});
    check('renamed', (await page.getByTestId('m365-account-name').allTextContents()).includes('חברת הבת'));
    await page.getByTestId('m365-account-card').nth(0).click();
    await page.waitForTimeout(800);
    check('first selected again', (await page.getByTestId('m365-account-card').nth(0).getAttribute('data-selected')) === 'true');
    check('no page errors', errs.length === 0, errs.join('|'));
    await browser.close();
  } finally {
    await call('DELETE', `/companies/${c.id}`);
  }
  process.exit(ok ? 0 : 1);
})();
