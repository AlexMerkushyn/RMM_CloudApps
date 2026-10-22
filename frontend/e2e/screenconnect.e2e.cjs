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
def one(n, base, group, site='', tag=''):
    s = copy.deepcopy(base); s['SessionID'] = f'5c7e5700-0000-4000-8000-e2e00000000{n}'; s['Name'] = f'E2E display {n}'
    s['GuestInfo']['MachineName'] = f'SCE2E-PC-{n}'; s['CustomPropertyValues'] = [group, site] + [''] * 5 + [tag]
    s['CustomProperties']['CustomProperty1'], s['CustomProperties']['CustomProperty2'], s['CustomProperties']['CustomProperty8'] = group, site, tag
    return s
async def main(cmd):
    async with AsyncSessionLocal() as db:
        await db.execute(delete(ScMachine).where(ScMachine.session_id.like('5c7e5700-0000-4000-8000-e2e%')))
        await db.execute(delete(ScGroupLink).where(ScGroupLink.group_key.like('sce2e%')))
        if cmd == 'seed':
            await sync._upsert(db, [one(1, S[0], 'SCE2E Alpha', 'SCE2E North'), one(2, S[1], 'sce2e_alpha'), one(3, S[2], 'SCE2E-Beta'), one(4, S[1], 'SCE2E Alpha', tag='SCE2E Lab'), one(5, S[0], 'SCE2E Alpha', 'SCE2E North', tag='SCE2E Lab')], datetime.now(timezone.utc))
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
        const named = await page.waitForFunction(() => (document.querySelector('[data-testid="nav-row"]')?.textContent || '').includes('Screen-Connect'), null, { timeout: 15000 })
            .then(() => true, () => false);
        check('the top menu calls the module «Screen-Connect»', named);
        check('«סנכרון עכשיו» on the module page (not clicked — it would read the real server)', await page.getByTestId('sc-sync-now').count() === 1);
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
        check('the group lists its Sites', await row.getByTestId('sc-group-sites').getByText(/SCE2E North · 2/).count() === 1);
        const sug = row.getByTestId('sc-accept-suggestion');
        check('a suggestion by the company name', await sug.count() === 1);
        await sug.click();
        await row.getByText('שויך ע״י').waitFor({ timeout: 10000 });
        check('linked by a person', true);
        await shot('groups');

        // «תיק לקוח» → «מחשבים»: read-only, sections by Site / Tag, «ללא אתר» first, one tool line
        await page.goto(`${BASE}/portfolio/${companyId}/computers`);
        await page.getByTestId('sc-company').waitFor({ timeout: 20000 });
        await page.getByTestId('sc-sections').waitFor({ timeout: 10000 });
        check('the company\'s group on the title line, no linking here', await page.getByTestId('sc-company-group').count() === 1
            && await page.getByTestId('sc-company-link').count() === 0 && await page.getByTestId('sc-company-sites').count() === 0);
        const sections = page.getByTestId('sc-section');
        const titles = await sections.locator('.MuiAccordionSummary-content').allInnerTexts();
        check('sections: «ללא אתר» first, then Site and Tag', titles.length === 3 && titles[0].includes('ללא אתר')
            && titles.some(x => x.includes('SCE2E North') && x.includes('Site')) && titles.some(x => x.includes('SCE2E Lab') && x.includes('Tag')), titles.join(' | '));
        check('folded until clicked', await page.getByText('SCE2E-PC-2').count() === 0);
        await sections.first().locator('.MuiAccordionSummary-root').click();
        await page.getByText('SCE2E-PC-2').first().waitFor({ timeout: 10000 });
        check('a click opens the section\'s computers', await page.getByText('SCE2E-PC-1').count() === 0);
        const heads = await sections.first().locator('.MuiDataGrid-columnHeaderTitle').allInnerTexts();
        check('default columns in the owner\'s order', heads.slice(0, 3).join('|') === 'שם ב-ScreenConnect|שם מחשב|מצב' && !heads.includes('מספר סידורי'), heads.join('|'));
        await page.getByTestId('sc-columns').click();
        await page.getByRole('menuitem', { name: 'מספר סידורי' }).click();
        await page.keyboard.press('Escape');
        check('«עמודות» switches a column on', (await sections.first().locator('.MuiDataGrid-columnHeaderTitle').allInnerTexts()).includes('מספר סידורי'));
        await page.getByTestId('sc-columns').click();
        await page.getByRole('menuitem', { name: 'ברירת מחדל' }).click();
        await page.keyboard.press('Escape');
        const north = sections.filter({ hasText: 'SCE2E North' });
        await north.locator('.MuiAccordionSummary-root').click();
        await north.getByText('SCE2E-PC-5').first().waitFor({ timeout: 10000 });
        check('a computer with both Site and Tag is marked in each section', await north.getByTestId('sc-both').count() === 1
            && (await north.getByTestId('sc-both').innerText()).includes('SCE2E Lab') && await north.getByText('1 גם ב-Tag').count() === 1);
        await north.locator('.MuiAccordionSummary-root').click();
        const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 10000 }), page.getByTestId('sc-export').click()]);
        check('export to CSV', /\.csv$/.test(dl.suggestedFilename()), dl.suggestedFilename());
        check('no second search of the grid', await page.locator('.MuiDataGrid-toolbarQuickFilter, [aria-label="Search"]').count() === 0);
        await page.getByTestId('sc-search').fill('SCE2E-PC-1');
        await page.getByText('SCE2E-PC-1').first().waitFor({ timeout: 10000 });
        check('a search opens the sections it finds', await sections.count() === 1);
        await page.getByTestId('sc-search').fill('');
        await shot('company');

        // the module's settings in the hub
        await page.goto(`${BASE}/admin/modules/screenconnect`);
        await page.getByText('חיבור וסנכרון').first().click().catch(() => undefined);
        await page.getByTestId('sc-settings').waitFor({ timeout: 20000 });
        check('settings in «מודולים ואינטגרציות» (the secret field never shows it)', await page.getByTestId('sc-secret').inputValue() === '');
        check('the «open in ScreenConnect» link is a template in the settings', await page.getByTestId('sc-link-template').count() === 1);
        // 0 minutes = only by hand — typed, never saved (the dev settings stay as they are)
        await page.getByTestId('sc-full-minutes').fill('0');
        await page.getByTestId('sc-delta-minutes').fill('0');
        check('0 / 0 says the sync is only by «סנכרון עכשיו»', await page.getByTestId('sc-manual-only').isVisible());
        await page.reload();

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
