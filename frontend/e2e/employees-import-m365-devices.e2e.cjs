/**
 * Owner 2026-11-26: the employees import with Microsoft 365 (off by default, a template for every row, a row by hand) and the
 * «מחשבים» step (a ScreenConnect computer per new employee, its Acronis machine, a computer someone has → shared or moved), then
 * the «מחשבים» column and dialog on the employees page.
 *
 *   E2E_TOKEN=<JWT with portfolio.employees:write + M365 / ScreenConnect / Acronis read> E2E_COMPANY=<a company made only for
 *   the test with an M365 user dana@e2e.co.il, four ScreenConnect computers (E2E-PC-0 used by E2E\dana, E2E-PC-3 belongs to
 *   «עובד קיים») and Acronis machines — the local rows only> E2E_BASE=http://127.0.0.1:3010 E2E_API=http://127.0.0.1:8010
 *   node e2e/employees-import-m365-devices.e2e.cjs
 * Nothing is called in Microsoft 365 / ScreenConnect / Acronis; the company and its rows are removed by whoever made them.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:3010';
const API = process.env.E2E_API || 'http://127.0.0.1:8010';
const TOKEN = process.env.E2E_TOKEN;
const COMPANY = process.env.E2E_COMPANY;
if (!TOKEN || !COMPANY) { console.error('E2E_TOKEN and E2E_COMPANY are required'); process.exit(2); }

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await require('./helpers/session.cjs').signIn(page, TOKEN);
    try {
        await page.goto(`${BASE}/portfolio/${COMPANY}/employees`);
        await page.locator('.MuiDataGrid-root').waitFor({ timeout: 20000 });
        await page.getByRole('columnheader', { name: 'מחשבים' }).waitFor({ timeout: 10000 });
        check('the «מחשבים» column is shown', true);
        check('the existing employee shows its ScreenConnect computer', await page.getByTestId('emp-device-sc').count() === 1);

        await page.getByRole('button', { name: 'ייבוא מ-Excel' }).click();
        const wiz = page.getByRole('dialog', { name: 'ייבוא עובדים מ-Excel' });
        const csv = 'שם פרטי,שם משפחה,אימייל,טלפון נייד,תפקיד\nדנה,,dana@e2e.co.il,,מזכירה\nאבי,כהן,avi@e2e.co.il,,\n';
        await wiz.locator('input[type=file]').setInputFiles({ name: 's.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf-8') });
        await wiz.locator('table').waitFor({ timeout: 10000 });
        const box = wiz.getByTestId('import-m365');
        check('«לבדוק התאמה מול Microsoft 365» is off by default', !(await box.isChecked()));
        await box.check();
        await wiz.getByRole('button', { name: 'בדיקה' }).click();
        await wiz.getByText('זו בדיקה בלבד').waitFor({ timeout: 15000 });
        check('the template panel is shown', await wiz.getByTestId('import-m365-template').count() === 1);
        check('Dana matched Microsoft 365, Avi did not', await wiz.getByTestId('import-m365-row').count() === 1);

        // one row by hand: the mobile stays empty although M365 has one
        await wiz.getByTestId('import-m365-choose').click();
        const rowDlg = page.getByRole('dialog', { name: /מאיפה לקחת כל שדה/ });
        await rowDlg.getByRole('radio', { name: 'טלפון נייד: ריק' }).check();
        await rowDlg.getByTestId('m365-row-save').click();
        await wiz.getByText('נבחר ידנית').waitFor({ timeout: 15000 });
        check('the row is marked «נבחר ידנית»', true);

        // the template: the position from M365 for everybody — the choice by hand goes
        const tpl = wiz.getByTestId('import-m365-template');
        await tpl.getByRole('combobox', { name: 'תפקיד' }).click();
        await page.getByRole('option', { name: 'רק Microsoft 365' }).click();
        await wiz.getByTestId('import-m365-apply').click();
        await page.waitForTimeout(1200);
        check('«להחיל על כל העובדים» clears the choice by hand', await wiz.getByText('נבחר ידנית').count() === 0);

        // the computers step
        await wiz.getByTestId('import-to-devices').click();
        await wiz.getByTestId('import-device-row').first().waitFor({ timeout: 15000 });
        await wiz.getByTestId('import-devices-suggest').click();
        check('«הצעה לפי המשתמש המחובר» picks Dana\'s computer', (await wiz.getByTestId('import-device-1').inputValue()) === 'E2E-PC-0');
        await wiz.getByText('מוצע: E2E-PC-0.e2e.local').click();
        check('the suggested Acronis machine is chosen', (await wiz.getByTestId('import-acronis-1').inputValue()) === 'E2E-PC-0.e2e.local');
        // Avi: E2E-PC-3 belongs to «עובד קיים» → only with «show all», then the question
        await wiz.getByTestId('import-device-2').click();
        check('a taken computer is not offered by default', await page.getByRole('option', { name: /E2E-PC-3/ }).count() === 0);
        await page.keyboard.press('Escape');
        await wiz.getByTestId('import-devices-all').check();
        await wiz.getByTestId('import-device-2').fill('PC-3');
        await page.getByRole('option', { name: /E2E-PC-3/ }).click();
        await page.getByTestId('device-share').click();
        await page.getByTestId('device-share').waitFor({ state: 'detached', timeout: 5000 });
        check('a shared computer is marked', await wiz.getByText('מחשב משותף', { exact: true }).count() === 1);

        await wiz.getByRole('button', { name: /^ייבוא/ }).click();
        await wiz.getByText('הייבוא הושלם').waitFor({ timeout: 15000 });
        await page.keyboard.press('Escape');
        const emps = (await api('GET', `/companies/${COMPANY}/employees/`)).body;
        const dana = emps.find(e => e.email === 'dana@e2e.co.il');
        const avi = emps.find(e => e.email === 'avi@e2e.co.il');
        check('Dana: approved M365 link, the position from M365, the name «דנה Levi»',
            dana && dana.m365_pending && dana.m365_pending.approved && dana.position === 'מנהלת' && dana.full_name === 'דנה Levi',
            JSON.stringify(dana && { n: dana.full_name, p: dana.position, m: dana.m365_pending, mob: dana.mobile_phone }));
        const dev = (await api('GET', `/companies/${COMPANY}/employees/devices`)).body;
        const pc0 = dev.machines.find(m => m.machine_name === 'E2E-PC-0');
        const pc3 = dev.machines.find(m => m.machine_name === 'E2E-PC-3');
        check('Dana has E2E-PC-0 paired with Acronis', dana && (dev.links[dana.id] || []).includes(pc0.session_id) && pc0.acronis && pc0.acronis.resource_id === 'e2e-acr-0');
        check('E2E-PC-3 is shared by two employees', avi && pc3.employees.length === 2 && pc3.employees.includes(avi.id));

        // the page: icons and the dialog
        await page.locator('.MuiDataGrid-root').waitFor();
        await page.waitForTimeout(800);
        check('the Acronis icon is shown for Dana', await page.getByTestId('emp-device-acronis').count() >= 1);
        const aviRow = page.locator('.MuiDataGrid-row', { hasText: 'אבי כהן' });
        await aviRow.getByTestId('emp-devices').click();
        const dlg = page.getByRole('dialog', { name: /המחשבים של אבי כהן/ });
        await dlg.getByTestId('emp-device-item').waitFor({ timeout: 10000 });
        check('the dialog says the computer is shared', await dlg.getByText(/מחשב משותף עם: עובד קיים/).count() === 1);
        await dlg.getByTestId('emp-device-unlink').click();
        await dlg.getByText('אין מחשב משויך.').waitFor({ timeout: 10000 });
        check('unlinking works', true);
        await dlg.getByTestId('emp-device-pick').click();
        await page.getByRole('option', { name: /E2E-PC-1/ }).click();
        await dlg.getByTestId('emp-device-item').waitFor({ timeout: 10000 });
        check('a free computer is linked from the dialog', (await dlg.getByTestId('emp-device-item').innerText()).includes('E2E-PC-1'));
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('flow completed', false, String(e).slice(0, 400));
        await page.screenshot({ path: '/tmp/e2e-empdev-fail.png' }).catch(() => undefined);
    } finally {
        await browser.close();
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
