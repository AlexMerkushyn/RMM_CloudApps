/*
 * End-to-end test of the employee list (pages/EmployeesPage.tsx, components/Employees/*) on /portfolio/<company>/employees.
 *
 *   E2E_TOKEN=<JWT with portfolio.employees:write + portfolio.employee_passwords:write> E2E_COMPANY=<a fresh company used only for the test, with old v1
 *   settings: hidden username / position / work_phone / full_name / email, own fields שם פרטי, שם משפחה, תפקיד, מייל> \
 *     E2E_BASE=http://127.0.0.1 E2E_API=http://127.0.0.1:8000 node e2e/employees.e2e.cjs
 * Optional: E2E_CHROME, E2E_SHOTS.
 *
 * Checks: the table follows the field schema; the field editor adds a select field and reorders fields;
 * the form adds an employee whose name is built from first + last name; the Excel/CSV import wizard
 * suggests fields (by name / known name / content), creates a new field, dry run then import; status filter,
 * search, bulk "left"; export downloads. All employees of the company are deleted at the end.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const COMPANY = process.env.E2E_COMPANY;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !COMPANY) { console.error('E2E_TOKEN and E2E_COMPANY are required'); process.exit(2); }

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    return { status: res.status, body: await res.json().catch(() => null) };
};
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL', acceptDownloads: true });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async name => SHOTS && page.screenshot({ path: `${SHOTS}/emp-${name}.png` });
    const headers = async () => (await page.locator('.MuiDataGrid-columnHeaderTitle').allInnerTexts()).map(s => s.trim());
    try {
        await page.goto(`${BASE}/portfolio/${COMPANY}/employees`);
        await page.locator('.MuiDataGrid-root').waitFor({ timeout: 20000 });
        check('table columns follow the converted old settings', JSON.stringify((await headers()).slice(0, 5)) === JSON.stringify(['טלפון נייד', 'שם פרטי', 'שם משפחה', 'תפקיד', 'מייל']), (await headers()).join(','));

        // ── field editor: a select field, move "מייל" up, hide "טלפון נייד" ──
        await page.getByRole('button', { name: 'שדות' }).click();
        const fd = page.getByRole('dialog', { name: 'שדות העובדים' });
        await fd.getByRole('button', { name: 'הוספת שדה' }).click();
        await fd.locator('[data-field-row=""]').last().getByLabel('שם השדה').fill('מחלקה');
        const newRow = fd.locator('[data-field-row="מחלקה"]');
        await newRow.getByLabel('סוג').click();
        await page.getByRole('option', { name: 'בחירה מרשימה' }).click();
        const opts = fd.locator('[data-field-row="מחלקה"]').getByLabel('אפשרויות');
        await opts.fill('הנהלה'); await opts.press('Enter');
        await opts.fill('חינוך'); await opts.press('Enter');
        for (let i = 0; i < 3; i++) await fd.getByRole('button', { name: 'הזזת מייל למעלה' }).click();
        await fd.getByRole('button', { name: 'הסתרת טלפון נייד' }).click();
        await shot('01-fields');
        await fd.getByRole('button', { name: 'שמירה' }).click();
        await fd.waitFor({ state: 'hidden', timeout: 8000 });
        const s = (await api('GET', `/companies/${COMPANY}/employees/settings`)).body;
        const visible = s.fields.filter(f => f.visible).map(f => f.label);
        check('field editor saves order, new select field and hiding', JSON.stringify(visible) === JSON.stringify(['מייל', 'שם פרטי', 'שם משפחה', 'תפקיד', 'מחלקה']), visible.join(','));
        check('table follows the new order', (await headers())[0] === 'מייל');

        // ── form: a new employee, the name built from first + last name ──
        await page.getByRole('button', { name: 'הוספת עובד' }).click();
        const form = page.getByRole('dialog', { name: 'הוספת עובד' });
        await form.getByLabel('שם פרטי').fill('נועה');
        await form.getByLabel('שם משפחה').fill('ברק');
        await form.getByLabel('מייל').fill('Noa@Example.com');
        await form.getByLabel('מחלקה').click();
        await page.getByRole('option', { name: 'חינוך' }).click();
        await form.getByRole('button', { name: 'שמירה' }).click();
        await form.waitFor({ state: 'hidden', timeout: 8000 });
        const emps = (await api('GET', `/companies/${COMPANY}/employees/`)).body;
        check('form adds an employee, name built from the name fields (the old "מייל" field is typed e-mail now)',
            emps.some(e => e.full_name === 'נועה ברק' && e.extra_data['מייל'] === 'noa@example.com'), JSON.stringify(emps.map(e => [e.full_name, e.extra_data['מייל']])));

        // ── import wizard with a CSV ──
        await page.getByRole('button', { name: 'ייבוא מ-Excel' }).click();
        const wiz = page.getByRole('dialog', { name: 'ייבוא עובדים מ-Excel' });
        const csv = 'רשימת צוות\nשם פרטי,שם משפחה,E-mail,קשר,מחלקה,חדר\nנועה,ברק,noa@example.com,0521111111,חינוך,12\nיואב,לוי,yoav@example.com,0542222222,הנהלה,3\nמיכל,אור,michal@example.com,0503333333,כספים,7\n';
        await wiz.locator('input[type=file]').setInputFiles({ name: 'staff.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf-8') });
        await wiz.getByText('התאמת עמודות').waitFor();
        await wiz.locator('table').waitFor({ timeout: 10000 });
        const select = header => wiz.locator('tbody tr', { has: page.locator('td:first-child p', { hasText: new RegExp(`^${header}$`) }) }).locator('[role="combobox"]').first();
        const selectValue = async header => (await select(header).innerText()).trim();
        check('header row found below the title row', await wiz.getByText('שורה 2').count() > 0);
        check('"שם פרטי" mapped to the field with the same name', await selectValue('שם פרטי') === 'שם פרטי');
        check('"E-mail" (known name) goes to the visible own field "מייל", not the hidden built-in email', await selectValue('E-mail') === 'מייל', await selectValue('E-mail'));
        check('"חדר" becomes a new field', (await selectValue('חדר')).includes('שדה חדש'));
        await shot('02-mapping');
        await wiz.getByRole('button', { name: 'בדיקה' }).click();
        await wiz.getByText('זו בדיקה בלבד').waitFor({ timeout: 15000 });
        const chips = await wiz.locator('.MuiChip-label').allInnerTexts();
        check('dry run: 2 new, 1 suggestion (נועה ברק exists)', chips.includes('ייווצרו: 2') && chips.includes('הצעות קישור: 1'), chips.join(' | '));
        // the check step (owner 2026-10-20): compare the matched row and merge it right here
        await wiz.getByTestId('import-bulk-file').click();      // one choice for all matched rows (owner 2026-11-04)
        const chipsBulk = await wiz.locator('.MuiChip-label').allInnerTexts();
        check('«להשאיר את הערכים מהקובץ» merges every matched row', chipsBulk.includes('יאוחדו: 1'), chipsBulk.join(' | '));
        await wiz.getByTestId('import-compare').first().click();
        const cmp = page.getByTestId('merge-dialog');
        await cmp.getByTestId('merge-confirm').waitFor({ timeout: 10000 });
        await cmp.getByTestId('merge-confirm').click();
        await page.waitForTimeout(400);
        const chips2 = await wiz.locator('.MuiChip-label').allInnerTexts();
        check('the row is chosen to be merged in the import', chips2.includes('יאוחד לפי הבחירה') && chips2.includes('יאוחדו: 1'), chips2.join(' | '));
        await shot('03-dry-run');
        await wiz.getByRole('button', { name: /^ייבוא \(3\)/ }).click();
        await wiz.getByText('הייבוא הושלם').waitFor({ timeout: 15000 });
        const s2 = (await api('GET', `/companies/${COMPANY}/employees/settings`)).body;
        const dept = s2.fields.find(f => f.label === 'מחלקה');
        check('import adds the new field and the new select option', s2.fields.some(f => f.label === 'חדר') && dept.options.includes('כספים'));
        await wiz.getByRole('button', { name: 'סגירה' }).click();
        await page.waitForTimeout(800);
        check('table shows the imported employees', (await page.locator('.MuiDataGrid-row').count()) === 3);

        // «סיסמה לאתר» (the token's user has portfolio.employee_passwords): hidden, a new one is shown once and waits for Priority
        const cell = page.locator('.MuiDataGrid-row').first().locator('[data-testid="emp-sitepass"]');
        check('site password column, empty at first', (await cell.locator('[data-testid="emp-sitepass-value"]').innerText()).trim() === '—');
        await cell.locator('[data-testid="emp-sitepass-new"]').click();
        await page.waitForTimeout(800);
        const pw = (await cell.locator('[data-testid="emp-sitepass-value"]').innerText()).trim();
        check('a new site password: 8 characters, shown, waits for «סנכרון עם Priority»',
            pw.length === 8 && /[A-Z]/.test(pw) && /[a-z]/.test(pw) && /\d/.test(pw) && await cell.locator('[data-testid="emp-sitepass-push"]').count() === 1, pw);
        await cell.locator('[data-testid="emp-sitepass-show"]').click();
        check('the eye hides it again', (await cell.locator('[data-testid="emp-sitepass-value"]').innerText()).includes('•'));

        // ── search, bulk status, filter ──
        await page.getByLabel('חיפוש עובדים').fill('כספים');
        await page.waitForTimeout(300);
        check('search in all fields', (await page.locator('.MuiDataGrid-row').count()) === 1);
        await page.getByLabel('חיפוש עובדים').fill('');
        await page.locator('.MuiDataGrid-row').filter({ hasText: 'יואב' }).locator('input[type=checkbox]').check();
        await page.getByRole('button', { name: 'סימון כלא פעילים' }).click();
        await page.waitForTimeout(800);
        await page.getByRole('button', { name: /^לא פעילים \(1\)/ }).click();
        check('bulk "left" and the status filter', (await page.locator('.MuiDataGrid-row').count()) === 1 && await page.locator('.MuiDataGrid-row').first().innerText().then(t => t.includes('יואב')));
        await page.getByRole('button', { name: /^הכל/ }).click();
        await shot('04-table');

        // ── export ──
        await page.getByRole('button', { name: 'ייצוא' }).click();
        const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), page.getByRole('menuitem', { name: /Excel/ }).click()]);
        check('export downloads an xlsx', /\.xlsx$/.test(dl.suggestedFilename()), dl.suggestedFilename());

        // ── «איחוד» (owner 2026-10-19): two rows of the same person → the comparison → one row; delete = hidden, restore ──
        await page.getByLabel('חיפוש עובדים').fill('');
        const twin1 = await api('POST', `/companies/${COMPANY}/employees/`, { extra_data: { 'שם פרטי': 'כפול', 'שם משפחה': 'אחד', 'מייל': 'twin@e2e.co.il', 'תפקיד': 'א' } });
        const twin2 = await api('POST', `/companies/${COMPANY}/employees/`, { extra_data: { 'שם פרטי': 'כפול', 'שם משפחה': 'שני', 'מייל': 'twin@e2e.co.il' } });
        await page.reload();
        await page.waitForSelector('.MuiDataGrid-row');
        for (const n of ['אחד', 'שני']) await page.locator('.MuiDataGrid-row').filter({ hasText: 'twin@' }).filter({ hasText: n }).locator('input[type=checkbox]').check();
        await page.getByTestId('emp-merge').click();
        const dlg = page.getByTestId('merge-dialog');
        await dlg.getByText('בחירה').first().waitFor({ timeout: 10000 });
        check('the comparison shows the differing name as a choice and fills the empty field', await dlg.getByText('בחירה').count() >= 1 && await dlg.getByText('יושלם').count() >= 1);
        await dlg.getByTestId('merge-confirm').click();
        await page.waitForTimeout(1200);
        check('merged into one row', (await page.locator('.MuiDataGrid-row').filter({ hasText: 'כפול' }).count()) === 1);
        await page.locator('.MuiDataGrid-row').filter({ hasText: 'כפול' }).getByLabel('מחיקה').click();
        await page.waitForTimeout(1200);
        await page.getByTestId('emp-hidden').click();
        await page.getByTestId('hidden-row').first().waitFor({ timeout: 10000 });
        check('a deleted employee is in «מוסתרים»', (await page.getByTestId('hidden-row').filter({ hasText: 'כפול' }).count()) === 1);
        await page.getByTestId('hidden-row').filter({ hasText: 'כפול' }).getByTestId('hidden-restore').click();
        await page.waitForTimeout(1000);
        await page.getByTestId('hidden-dialog').getByRole('button', { name: 'סגירה' }).click();
        check('restored to «עובדים»', (await page.locator('.MuiDataGrid-row').filter({ hasText: 'כפול' }).count()) === 1);
        void twin1; void twin2;
        // icons: the source is an icon with its name on hover; the history of the merged employee
        check('the source column is an icon', await page.locator('[data-testid="emp-src-manual"], [data-testid="emp-src-excel"]').count() > 0);
        await page.locator('.MuiDataGrid-row').filter({ hasText: 'twin@' }).getByTestId('emp-history').click();
        await page.getByTestId('history-row').first().waitFor({ timeout: 10000 });
        const hist = await page.getByTestId('history-dialog').innerText();
        check('the history shows the merge, the hiding and the restore', hist.includes('איחוד') && hist.includes('הוסתר') && hist.includes('שוחזר'), hist.slice(0, 200));
        await page.getByTestId('history-dialog').getByRole('button', { name: 'סגירה' }).click();
        // «סיסמה חדשה למסומנים»
        await page.locator('.MuiDataGrid-row').filter({ hasText: 'twin@' }).locator('input[type=checkbox]').check();
        await page.getByTestId('emp-bulk-password').click();
        await page.getByText(/נוצרו 1 סיסמאות/).waitFor({ timeout: 10000 });
        const pwList = await api('GET', `/companies/${COMPANY}/employees/`);
        check('a new password for the marked one, waiting to be sent', pwList.body.some(e => JSON.stringify(e.extra_data || {}).includes('twin@') && e.has_site_password && e.site_password_dirty));
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
