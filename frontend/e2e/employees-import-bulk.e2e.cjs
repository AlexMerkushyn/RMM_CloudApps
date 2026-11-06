/**
 * «לכל השורות» of the employees import's check step (owner 2026-11-04) — the file's values or the existing ones for every matched row.
 *
 *   E2E_TOKEN=<JWT with portfolio.employees:write> E2E_COMPANY=<a fresh company used only for the test, with the old v1 settings (see
 *   e2e/employees.e2e.cjs)> E2E_BASE=http://127.0.0.1:3010 E2E_API=http://127.0.0.1:8010 node e2e/employees-import-bulk.e2e.cjs
 * Optional: E2E_CHROME. All employees of the company are deleted at the end. Never touches another company.
 *
 * Checks: both buttons merge the matched row; the file side is picked for a differing field; a person who left stays «לא פעיל»
 * after «להשאיר את הערכים מהקובץ» (the file has no status column) — the status is never decided in bulk; the real import keeps it.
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
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    try {
        const made = await api('POST', `/companies/${COMPANY}/employees/`, {
            extra_data: { 'שם פרטי': 'נועה', 'שם משפחה': 'ברק', 'מייל': 'noa@example.com', 'תפקיד': 'מורה' }, terminated_date: '2026-01-01T00:00:00Z' });
        check('a person who left is created for the test', made.status === 201 && !!made.body.terminated_date, JSON.stringify(made.body).slice(0, 120));

        await page.goto(`${BASE}/portfolio/${COMPANY}/employees`);
        await page.locator('.MuiDataGrid-root').waitFor({ timeout: 20000 });
        await page.getByRole('button', { name: 'ייבוא מ-Excel' }).click();
        const wiz = page.getByRole('dialog', { name: 'ייבוא עובדים מ-Excel' });
        const csv = 'שם פרטי,שם משפחה,מייל,תפקיד\nנועה,ברק,noa@example.com,מנהלת\n';
        await wiz.locator('input[type=file]').setInputFiles({ name: 's.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf-8') });
        await wiz.getByText('התאמת עמודות').waitFor();
        await wiz.locator('table').waitFor({ timeout: 10000 });
        await wiz.getByRole('button', { name: 'בדיקה' }).click();
        await wiz.getByText('זו בדיקה בלבד').waitFor({ timeout: 15000 });
        check('the bulk bar is shown for the matched row', await wiz.getByTestId('import-bulk').count() === 1);

        await wiz.getByTestId('import-bulk-file').click();
        const chips = await wiz.locator('.MuiChip-label').allInnerTexts();
        check('«להשאיר את הערכים מהקובץ» merges the row', chips.includes('יאוחדו: 1'), chips.join(' | '));
        await wiz.getByTestId('import-compare').first().click();
        const cmp = page.getByTestId('merge-dialog');
        await cmp.getByTestId('merge-confirm').waitFor({ timeout: 10000 });
        check('the file side is picked for «תפקיד»', await cmp.getByTestId('merge-pick-תפקיד-file').locator('input').isChecked());
        const statusFile = cmp.getByTestId('merge-pick-__status__-file').locator('input');
        check('the status is NOT taken from the file', await statusFile.count() === 1 && !(await statusFile.isChecked()));
        await cmp.getByTestId('merge-confirm').click();           // «איחוד» with the bulk choices
        await page.waitForTimeout(400);

        await wiz.getByRole('button', { name: /^ייבוא/ }).click();
        await wiz.getByText('הייבוא הושלם').waitFor({ timeout: 15000 });
        const emps = (await api('GET', `/companies/${COMPANY}/employees/`)).body;
        const noa = emps.find(e => e.extra_data && e.extra_data['מייל'] === 'noa@example.com');
        check('the position is the file\'s', noa && noa.extra_data['תפקיד'] === 'מנהלת', JSON.stringify(noa && noa.extra_data));
        check('the person who left is still «לא פעיל»', !!(noa && noa.terminated_date));
    } catch (e) {
        check('unexpected error', false, String(e).slice(0, 300));
    } finally {
        const got = (await api("GET", `/companies/${COMPANY}/employees/`)).body;
        const list = Array.isArray(got) ? got : [];
        for (const e of list) await api('DELETE', `/companies/${COMPANY}/employees/${e.id}`);
        await browser.close();
    }
    console.log(`${results.filter(Boolean).length}/${results.length} passed`);
    process.exit(results.every(Boolean) ? 0 : 1);
})();
