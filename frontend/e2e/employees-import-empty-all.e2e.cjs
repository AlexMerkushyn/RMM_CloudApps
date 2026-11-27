/**
 * «השוואה ובחירה» in the employees import (owner 2026-11-27): the portal's employee is «העובד הקיים»; a field may be left
 * empty — the radio next to «(ריק)» on the side without a value (no separate «ריק» column); «לאחד ולהחיל על כל השורות»
 * repeats one row's choices on the other matched rows; «להציג רק שורות עם התאמה» hides the new rows; the red panda can be
 * pressed while the wizard is open (all owner 2026-11-27).
 *
 *   E2E_TOKEN=<JWT with portfolio.employees:write> E2E_COMPANY=<a fresh company used only for the test, with the old v1 settings
 *   (field keys = labels, with «תפקיד» and «מספר עובד»)> E2E_BASE=http://127.0.0.1:3010 E2E_API=http://127.0.0.1:8010
 *   node e2e/employees-import-empty-all.e2e.cjs
 * Optional: E2E_CHROME. All employees of the company are deleted (hidden) at the end — a deleted employee still matches,
 * so every run needs a fresh company. Never touches another company. Never sends the report form.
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
    await require('./helpers/session.cjs').signIn(page, TOKEN);
    try {
        for (const [first, last, mail, num] of [['אורי', 'כץ', 'ori@example.com', 'orik'], ['שירה', 'לב', 'shira@example.com', 'shiral']]) {
            const r = await api('POST', `/companies/${COMPANY}/employees/`, { extra_data: { 'שם פרטי': first, 'שם משפחה': last, 'מייל': mail, 'תפקיד': 'מורה', 'מספר עובד': num } });
            check(`«${first} ${last}» is created for the test`, r.status === 201, JSON.stringify(r.body).slice(0, 120));
        }
        await page.goto(`${BASE}/portfolio/${COMPANY}/employees`);
        await page.locator('.MuiDataGrid-root').waitFor({ timeout: 20000 });
        await page.getByRole('button', { name: 'ייבוא מ-Excel' }).click();
        const wiz = page.getByRole('dialog', { name: 'ייבוא עובדים מ-Excel' });
        const csv = 'שם פרטי,שם משפחה,מייל,תפקיד\nאורי,כץ,ori@example.com,מנהל\nשירה,לב,shira@example.com,מזכירה\nדני,רז,dani@example.com,נהג\n';
        await wiz.locator('input[type=file]').setInputFiles({ name: 's.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf-8') });
        await wiz.locator('table').waitFor({ timeout: 10000 });
        await wiz.getByRole('button', { name: 'בדיקה' }).click();
        await wiz.getByText('זו בדיקה בלבד').waitFor({ timeout: 15000 });
        const fab = page.getByTestId('feedback-fab');
        const onTop = await fab.evaluate(el => { const r = el.getBoundingClientRect();
            return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); });
        check('the red panda is above the open wizard (can be pressed)', onTop);
        await fab.click();
        const fb = page.getByRole('dialog').filter({ hasText: 'דיווח על באג או הצעה' });
        await fb.waitFor({ timeout: 15000 });
        await fb.getByLabel('כותרת קצרה').fill('בדיקה');                       // typed into the report, not stolen by the wizard
        check('the report form opens over the wizard and takes typing', await fb.getByLabel('כותרת קצרה').inputValue() === 'בדיקה');
        await fb.locator('.MuiDialogTitle-root button').click();               // closed, never sent
        await fb.waitFor({ state: 'hidden', timeout: 5000 });
        check('the wizard is still open after the report form', await wiz.getByText('זו בדיקה בלבד').isVisible());
        check('three rows before the filter', await wiz.getByTestId('import-row').count() === 3);
        await wiz.getByTestId('import-only-matched').locator('input').check();
        const shown = await wiz.getByTestId('import-row').count();
        check('«להציג רק שורות עם התאמה» leaves the two matched rows', shown === 2,
            `${shown} rows, ticked: ${await wiz.getByTestId('import-only-matched').locator('input').isChecked()}`);

        await wiz.getByTestId('import-compare').first().click();
        const cmp = page.getByTestId('merge-dialog');
        await cmp.getByTestId('merge-confirm').waitFor({ timeout: 10000 });
        const head = await cmp.locator('thead').innerText();
        check('the existing side is «העובד הקיים», not «Microsoft 365»', head.includes('העובד הקיים') && head.includes('מקור:'), head.replace(/\s+/g, ' '));
        check('no separate «ריק» column', !head.split(/\s+/).includes('ריק'), head.replace(/\s+/g, ' '));
        check('«מספר עובד» (empty in the file) can be left empty', await cmp.getByTestId('merge-pick-מספר עובד-empty').count() === 1);
        const cell = await cmp.getByTestId('merge-pick-מספר עובד-empty').locator('xpath=ancestor::td[1]').innerText();
        check('the «ריק» radio is next to the file\'s «(ריק)»', cell.includes('(ריק)'), cell);
        // owner 2026-11-27, 3rd round: every «(ריק)» has a radio — enabled, or disabled with the reason where it is not allowed
        const blanks = await cmp.locator('tbody td').filter({ hasText: /^\(ריק\)$/ }).all();
        const radios = await Promise.all(blanks.map(td => td.locator('input[type=radio]').count()));
        check('every «(ריק)» in the comparison has a radio', blanks.length > 0 && radios.every(n => n === 1), `${blanks.length} cells, radios ${radios}`);
        await cmp.getByTestId('merge-pick-תפקיד-file').locator('input').check();
        await cmp.getByTestId('merge-pick-מספר עובד-empty').locator('input').check();
        check('«לאחד ולהחיל על כל השורות (2)» is offered', (await cmp.getByTestId('merge-local-all').innerText()).includes('(2)'));
        await cmp.getByTestId('merge-local-all').click();
        await page.waitForTimeout(400);
        const chips = await wiz.locator('.MuiChip-label').allInnerTexts();
        check('both rows will be merged', chips.includes('יאוחדו: 2'), chips.join(' | '));

        await wiz.getByTestId('import-compare').nth(1).click();
        await cmp.getByTestId('merge-confirm').waitFor({ timeout: 10000 });
        check('row 2 got the same choices: «תפקיד» from the file', await cmp.getByTestId('merge-pick-תפקיד-file').locator('input').isChecked());
        check('row 2 got the same choices: «מספר עובד» empty', await cmp.getByTestId('merge-pick-מספר עובד-empty').locator('input').isChecked());
        await cmp.getByRole('button', { name: 'סגירה' }).click();

        const toDevices = wiz.getByTestId('import-to-devices');                 // the new row: «מחשבים» when ScreenConnect is on
        if (await toDevices.count()) { await toDevices.click(); await page.waitForTimeout(800); }
        await wiz.getByRole('button', { name: /^ייבוא/ }).click();
        await wiz.getByText('הייבוא הושלם').waitFor({ timeout: 15000 });
        const emps = (await api('GET', `/companies/${COMPANY}/employees/`)).body;
        const by = m => emps.find(e => e.extra_data && e.extra_data['מייל'] === m);
        const ori = by('ori@example.com'), shira = by('shira@example.com');
        check('the positions are the file\'s', ori?.extra_data['תפקיד'] === 'מנהל' && shira?.extra_data['תפקיד'] === 'מזכירה', JSON.stringify([ori?.extra_data, shira?.extra_data]));
        check('«מספר עובד» was left empty for both', !ori?.extra_data['מספר עובד'] && !shira?.extra_data['מספר עובד']);
        check('no duplicates (two merged, one new)', emps.length === 3, String(emps.length));
    } catch (e) {
        check('unexpected error', false, String(e).slice(0, 300));
    } finally {
        const got = (await api('GET', `/companies/${COMPANY}/employees/`)).body;
        for (const e of Array.isArray(got) ? got : []) await api('DELETE', `/companies/${COMPANY}/employees/${e.id}`);
        await browser.close();
    }
    console.log(`${results.filter(Boolean).length}/${results.length} passed`);
    process.exit(results.every(Boolean) ? 0 : 1);
})();
