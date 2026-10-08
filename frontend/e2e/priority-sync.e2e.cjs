/*
 * End-to-end check of «ניהול» → «סנכרון עובדים ↔ Priority» and the sync bar of a company's «עובדים»
 * (components/Admin/PrioritySyncSection.tsx, components/PrioritySync/*). Read-only: it saves no settings and runs no sync;
 * «בדיקה» reads Priority and writes nothing.
 *
 *   E2E_TOKEN=<Creator JWT> E2E_COMPANY=<a company with a Priority customer number on its home page> \
 *   (a company without a number is found by itself for the «not linked» check)
 *     E2E_BASE=http://127.0.0.1 node e2e/priority-sync.e2e.cjs
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const COMPANY = process.env.E2E_COMPANY;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !COMPANY) { console.error('E2E_TOKEN and E2E_COMPANY are required'); process.exit(2); }

const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 1000 }, locale: 'he-IL', ignoreHTTPSErrors: true });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/priority-sync-${n}.png` });
    try {
        await page.goto(`${BASE}/admin/priority-sync`);
        await page.getByTestId('ps-section').waitFor({ timeout: 20000 });
        await page.getByTestId('ps-columns').waitFor({ timeout: 20000 });
        const cols = await page.getByTestId('ps-columns').locator('tbody tr').count();
        check('settings: every Priority contact column is listed', cols === 47, String(cols));
        check('settings: the portal password column is not offered', (await page.getByTestId('ps-columns').getByText('EPIL_SITEPASS').count()) === 0);
        check('settings: delay and mail options', (await page.getByLabel('ימי המתנה עד המחיקה').inputValue()) !== '');
        await page.getByTestId('ps-usage').waitFor({ timeout: 20000 });
        check('settings: Priority calls per day and the customers copy', true);
        await shot('settings');
        await page.getByRole('tab', { name: 'חברות' }).click();
        await page.getByTestId('ps-companies').waitFor({ timeout: 20000 });
        check('companies: the list with Priority customer numbers', (await page.getByTestId('ps-companies').locator('tbody tr').count()) > 0);
        check('companies: the Priority customer is chosen from a list', (await page.getByTestId('ps-companies').getByPlaceholder('חיפוש לקוח ב-Priority…').count()) > 0);
        await page.getByRole('tab', { name: 'מחיקות' }).click();
        await page.getByTestId('ps-deletions').waitFor({ timeout: 20000 });
        check('deletions: the waiting list', true);
        await page.getByRole('tab', { name: 'יומן' }).click();
        await page.getByTestId('ps-runs').waitFor({ timeout: 20000 });
        check('log: the runs', true);

        await page.goto(`${BASE}/portfolio/${COMPANY}/employees`);
        await page.getByTestId('emp-sync-bar').waitFor({ timeout: 20000 });
        check('employees: the Priority sync bar', true);
        await page.getByTestId('emp-sync-check').click();
        await page.getByRole('dialog').getByText(/בדיקה מול Priority/).waitFor({ timeout: 30000 });
        await page.getByTestId('ps-run-rows').waitFor({ timeout: 60000 });
        check('employees: «בדיקה» shows what would change (nothing written)', true);
        await shot('check');
        // a company without a Priority customer: the bar says so and offers to link it (it used to vanish)
        const unlinked = await page.evaluate(async t => {           // any company without a Priority customer number
            const r = await (await fetch('/api/priority-sync/companies', { headers: { Authorization: `Bearer ${t}` } })).json();
            return (r.companies.find(c => !c.custname) || {}).company_id;
        }, TOKEN);
        if (unlinked) {
            await page.goto(`${BASE}/portfolio/${unlinked}/employees`);
            await page.getByTestId('emp-sync-bar').getByText('לא משויכת ללקוח ב-Priority').waitFor({ timeout: 20000 });
            check('employees: an unlinked company shows the link picker', (await page.getByTestId('emp-sync-bar').getByPlaceholder('חיפוש לקוח ב-Priority…').count()) === 1);
        }
        // «ניהול» → «חברות» → companies ↔ Priority customers (reads Priority; the check writes nothing)
        await page.goto(`${BASE}/admin/companies`);
        await page.getByTestId('companies-priority').click();
        await page.getByTestId('pc-wizard').waitFor({ timeout: 20000 });
        await page.getByTestId('pc-wizard').getByText(/לקוחות · .* משויכים/).waitFor({ timeout: 90000 });
        await page.getByTestId('pc-wizard').locator('.MuiDataGrid-row[data-id]').first().waitFor({ timeout: 30000 });
        check('wizard: every Priority customer with its match', (await page.getByTestId('pc-wizard').locator('.MuiDataGrid-row[data-id]').count()) > 5);
        await shot('wizard-match');
        await page.getByRole('button', { name: 'הבא', exact: true }).click();
        await page.getByTestId('pc-mapping').waitFor({ timeout: 20000 });
        check('wizard: column → company field mapping', (await page.getByTestId('pc-mapping').locator('tbody tr').count()) >= 5);
        await shot('wizard-fields');
        await page.getByRole('button', { name: 'הבא', exact: true }).click();
        const checkBtn = page.getByTestId('pc-check');
        if (await checkBtn.isEnabled()) {
            await checkBtn.click();
            await page.getByTestId('pc-progress').getByText('הבדיקה הסתיימה').waitFor({ timeout: 120000 });
            check('wizard: «בדיקה» runs by batches with progress and a summary (nothing written)', (await page.getByTestId('pc-progress').getByText(/שגיאות: /).count()) === 1);
            await shot('wizard-check');
        }
        await page.getByTestId('pc-sync-check').click();
        await page.getByTestId('pc-progress').getByText(/הבדיקה הסתיימה/).waitFor({ timeout: 120000 });
        check('wizard: company data check by batches with progress', (await page.getByTestId('pc-progress').getByText(/ללא שינוי/).count()) >= 1);
        await shot('wizard-companies');
        // «תיק לקוח» → Active Directory of a company (no token is created here)
        await page.goto(`${BASE}/portfolio/${COMPANY}/ad`);
        await page.getByTestId('ad-company').waitFor({ timeout: 20000 });
        check('AD tab: state, script download and settings', (await page.getByTestId('ad-script').count()) === 1 && (await page.getByTestId('ad-settings').count()) === 1);
        await shot('ad');
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
