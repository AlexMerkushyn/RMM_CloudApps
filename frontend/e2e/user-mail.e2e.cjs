/*
 * End-to-end test of the e-mails to users (components/Users/MailTemplatesDialog.tsx, pages/UsersPage.tsx).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/user-mail.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Sends no real e-mail: the new user is created with "send login details" unchecked and the request body is checked.
 * Checks: default texts with the Duo instructions, placeholder insert + preview, save, attachment, back to default,
 * the password generator and the e-mail checkboxes of the create / reset dialogs. Restore the templates afterwards
 * (the test resets them to the default, but an attachment / custom text that existed before is not kept).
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
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/umail-${n}.png` });
    try {
        await page.goto(`${BASE}/users`);
        await page.getByRole('button', { name: 'מיילים למשתמשים' }).click();
        const dlg = page.getByRole('dialog', { name: 'מיילים למשתמשים' });
        const body = dlg.getByLabel('תוכן המייל');
        await body.waitFor();
        const text = await body.inputValue();
        check('default welcome text with first-login and the Duo step', text.includes('{password}') && text.includes('{duo_step}'));                // «already on» / «switch it on» per user (2026-10-13)
        check('preview shows the Duo instructions', await dlg.getByText(/אימות דו-שלבי \(Duo\)/).count() > 0);
        await body.fill('שלום {name}\nסיסמה: ');
        await dlg.getByRole('button', { name: /סיסמה זמנית/ }).click();
        check('placeholder chip inserts at the cursor', (await body.inputValue()).endsWith('סיסמה: {password}'));
        check('preview shows sample values', await dlg.getByText('סיסמה: Temp-Example-2026').count() === 1);
        await dlg.getByRole('button', { name: 'שמירה' }).click();
        await page.getByText('התבנית נשמרה').waitFor({ timeout: 8000 });
        await dlg.locator('input[type=file]').setInputFiles({ name: 'duo-guide.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 x') });
        await dlg.getByText('duo-guide.pdf').first().waitFor({ timeout: 8000 });
        check('attachment uploaded', true);
        await shot('01-template');
        await dlg.getByRole('button', { name: 'הסרת הקובץ המצורף' }).click();
        await dlg.getByRole('button', { name: 'ברירת מחדל' }).click();
        await page.getByText('הוחזר טקסט ברירת המחדל').waitFor({ timeout: 8000 });
        check('back to the default text', (await body.inputValue()).includes('{duo_step}'));
        await dlg.getByRole('tab', { name: 'איפוס סיסמה' }).click();
        check('reset template tab', (await body.inputValue()).includes('אופסה'));
        await dlg.getByRole('button', { name: 'סגירה' }).click();

        // create a user: generated password, e-mail unchecked → nothing is sent
        await page.getByRole('button', { name: 'הוסף משתמש' }).click();
        const form = page.getByRole('dialog', { name: 'משתמש חדש' });
        await form.getByLabel('שם משתמש').fill('e2etest_umail_new');
        await form.getByLabel('אימייל').fill('e2etest_umail_new@example.com');
        await form.getByRole('combobox').click();
        // never the Creator group: the test user must not become a superuser (it once did and was left behind)
        await page.getByRole('option').filter({ hasNotText: /creator/i }).first().click();
        await form.getByRole('button', { name: 'יצירת סיסמה' }).click();
        const pw = await form.getByLabel('סיסמה זמנית').inputValue();
        check('generated password is shown and strong', pw.length >= 14 && /[A-Z]/.test(pw) && /\d/.test(pw), pw.replace(/./g, '•'));
        const box = form.getByRole('checkbox', { name: /שליחת פרטי הכניסה במייל/ });
        check('"send login details" is on by default', await box.isChecked());
        await box.uncheck();
        const [req] = await Promise.all([
            page.waitForRequest(r => r.url().endsWith('/api/users/') && r.method() === 'POST'),
            form.getByRole('button', { name: 'שמור' }).click(),
        ]);
        check('create request carries send_email=false', JSON.parse(req.postData()).send_email === false);
        check('2FA on from the start by default (when Duo is set up)', JSON.parse(req.postData()).mfa_enabled === await form.getByTestId('user-new-mfa').locator('input').isEnabled().catch(() => false));
        await shot('02-created');
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('99-error');
    } finally {
        await page.evaluate(async t => {          // remove the test user (left behind before 2026-10-13)
            const h = { Authorization: `Bearer ${t}` };
            const users = await (await fetch('/api/users/', { headers: h })).json();
            for (const u of users.filter(x => x.username === 'e2etest_umail_new')) await fetch(`/api/users/${u.id}`, { method: 'DELETE', headers: h });
        }, TOKEN).catch(() => undefined);
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
