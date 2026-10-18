/*
 * End-to-end test of «מחשבים — ScreenConnect» (pages/ScreenConnectPage.tsx, components/ScreenConnect/*, docs/screenconnect/README.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/screenconnect.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Never talks to a ScreenConnect server: three computers (session ids 5c7e5700-…-e2e…, groups «SCE2E…») are written
 * straight into the portal's copy from the masked samples (backend/tests/fixtures/screenconnect_samples.json) by a
 * short Python helper, plus a temporary company; all of it is removed at the end.
 */
const { chromium } = require('playwright-core');
const { execFileSync } = require('child_process');
const path = require('path');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const BACKEND = path.resolve(__dirname, '../../backend');

const PY = `
import asyncio, copy, json, sys
from datetime import datetime, timezone
from sqlalchemy import delete
from app.db.session import AsyncSessionLocal
from app.models.screenconnect import ScGroupLink, ScMachine
from app.services.screenconnect import sync
S = json.load(open('tests/fixtures/screenconnect_samples.json'))['sessions_from_GetSessionsByFilter']
def one(n, base, group, site=''):
    s = copy.deepcopy(base); s['SessionID'] = f'5c7e5700-0000-4000-8000-e2e00000000{n}'; s['Name'] = f'E2E display {n}'
    s['GuestInfo']['MachineName'] = f'SCE2E-PC-{n}'; s['CustomPropertyValues'] = [group, site] + [''] * 6
    s['CustomProperties']['CustomProperty1'], s['CustomProperties']['CustomProperty2'] = group, site
    return s
async def main(cmd):
    async with AsyncSessionLocal() as db:
        await db.execute(delete(ScMachine).where(ScMachine.session_id.like('5c7e5700-0000-4000-8000-e2e%')))
        await db.execute(delete(ScGroupLink).where(ScGroupLink.group_key.like('sce2e%')))
        if cmd == 'seed':
            await sync._upsert(db, [one(1, S[0], 'SCE2E Alpha', 'SCE2E North'), one(2, S[1], 'sce2e_alpha'), one(3, S[2], 'SCE2E-Beta')], datetime.now(timezone.utc))
        await db.commit()
asyncio.run(main(sys.argv[1]))
`;
const helper = cmd => execFileSync(path.join(BACKEND, 'venv/bin/python'), ['-c', PY, cmd], { cwd: BACKEND, env: { ...process.env, PYTHONPATH: BACKEND }, stdio: 'pipe' });

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/sc-${n}.png`, fullPage: true });
    const api = (method, p, body) => page.evaluate(async ([m, u, b, t]) => {
        const r = await fetch(`/api${u}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, p, body, TOKEN]);
    let companyId = null;
    try {
        helper('seed');
        check('three computers written into the portal copy (no ScreenConnect server)', true);
        await page.goto(`${BASE}/screenconnect`);
        const co = await api('POST', '/companies/', { name: 'SCE2E Alpha', slug: `sce2e-${Date.now() % 100000}` });
        companyId = co.json?.id;
        check('temporary company', co.status === 200 || co.status === 201, String(co.status));

        // every computer, connected or not
        await page.reload();
        await page.getByTestId('sc-grid').waitFor({ timeout: 20000 });
        await page.getByTestId('sc-search').fill('SCE2E-PC');
        await page.getByText('SCE2E-PC-1').first().waitFor({ timeout: 10000 });
        check('the grid shows connected, not connected and never-connected computers',
            await page.getByText('SCE2E-PC-2').count() >= 1 && await page.locator('.MuiDataGrid-row', { hasText: 'לא התחבר מעולם' }).count() >= 1);
        await page.getByTestId('sc-filter-online').click();
        check('filter «מחוברים»', await page.getByText('SCE2E-PC-1').count() >= 1 && await page.getByText('SCE2E-PC-2').count() === 0);
        await page.getByTestId('sc-filter-all').click();
        await shot('machines');
        await page.locator('.MuiDataGrid-row', { hasText: 'SCE2E-PC-1' }).first().click();
        const drawer = page.getByTestId('sc-drawer');
        await drawer.getByText('חומרה').waitFor({ timeout: 10000 });
        const join = await drawer.getByTestId('sc-join').getAttribute('href').catch(() => null);
        check('drawer: sections and fields', await drawer.getByText('רשת').count() >= 1 && await drawer.getByText('192.168.1.10').count() >= 1
            && await drawer.getByText('Intel(R) Xeon(R) CPU E5-2603 v4 @ 1.70GHz').count() >= 1);
        check('«התחברות» opens ScreenConnect itself (or is hidden without a server address)', join === null || /\/Host#Access\/.+\/\/5c7e5700-0000-4000-8000-e2e000000001\/Join$/.test(join), String(join));
        await drawer.getByText('כל השדות מ-ScreenConnect').click();
        check('all fields — and never the WOL token / notes', await drawer.getByText('ליבות לוגיות').count() >= 1 && !(await drawer.innerText()).includes('WakeToken'));
        await shot('drawer');
        await page.keyboard.press('Escape');

        // groups ↔ companies: the spellings are one group; a person accepts the suggestion
        await page.goto(`${BASE}/screenconnect/groups`);
        const row = page.getByTestId('sc-group-row').filter({ hasText: 'sce2e_alpha' });
        await row.first().waitFor({ timeout: 15000 });
        check('one group for «SCE2E Alpha» / «sce2e_alpha»', await row.count() === 1);
        check('the group lists its Sites', await row.getByTestId('sc-group-sites').getByText(/SCE2E North · 1/).count() === 1);
        const sug = row.getByTestId('sc-accept-suggestion');
        check('a suggestion by the company name', await sug.count() === 1);
        await sug.click();
        await row.getByText('שויך ע״י').waitFor({ timeout: 10000 });
        check('linked by a person', true);
        await shot('groups');

        // «תיק לקוח» → «מחשבים»
        await page.goto(`${BASE}/portfolio/${companyId}/computers`);
        await page.getByTestId('sc-company').waitFor({ timeout: 20000 });
        await page.getByText('SCE2E-PC-1').first().waitFor({ timeout: 10000 });
        check('the company tab shows its group\'s computers only', await page.getByText('SCE2E-PC-2').count() >= 1 && await page.getByText('SCE2E-PC-3').count() === 0);
        const siteChip = page.getByTestId('sc-site-chip').filter({ hasText: 'SCE2E North' });
        check('subgroups by Site', await siteChip.count() === 1 && await page.getByTestId('sc-site-chip').filter({ hasText: 'בלי אתר' }).count() === 1);
        await siteChip.click();
        await page.getByText('SCE2E-PC-2').first().waitFor({ state: 'detached', timeout: 10000 });
        check('a Site chip shows only its computers', await page.getByText('SCE2E-PC-1').count() >= 1);
        await page.getByTestId('sc-company-sites').getByText(/^הכול/).click();
        await page.getByTestId('sc-company-link').click();
        await page.getByRole('option', { name: /SCE2E-Beta/ }).click();
        await page.getByText('SCE2E-PC-3').first().waitFor({ timeout: 10000 });
        check('a second group linked from the company page', true);
        await shot('company');
        const chip = page.locator('.MuiChip-root', { hasText: 'SCE2E-Beta' });
        await chip.locator('.MuiChip-deleteIcon').click();
        await page.getByText('SCE2E-PC-3').first().waitFor({ state: 'detached', timeout: 10000 });
        check('unlinking removes its computers from the tab', true);

        // the module's settings in the hub
        await page.goto(`${BASE}/admin/modules/screenconnect`);
        await page.getByText('חיבור וסנכרון').first().click().catch(() => undefined);
        await page.getByTestId('sc-settings').waitFor({ timeout: 20000 });
        check('settings in «מודולים ואינטגרציות» (the secret field never shows it)', await page.getByTestId('sc-secret').inputValue() === '');

        // phone width
        await page.setViewportSize({ width: 390, height: 800 });
        await page.goto(`${BASE}/screenconnect`);
        await page.getByTestId('sc-grid').waitFor({ timeout: 20000 });
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', overflow <= 1, String(overflow));
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        try { helper('clean'); check('test computers and links removed', true); } catch (e) { check('cleanup', false, String(e).slice(0, 200)); }
        if (companyId) { const r = await api('DELETE', `/companies/${companyId}`); check('temporary company removed', r.status < 300, String(r.status)); }
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
