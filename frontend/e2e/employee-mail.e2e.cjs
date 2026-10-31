/*
 * End-to-end test of «שליחת מייל» to the marked employees (components/Employees/EmployeeMailDialog.tsx, docs/EMPLOYEE_MAIL.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/employee-mail.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * A temporary company «e2e-mail-…» with two employees (one with a site password), a library document and a template are made
 * through the API and removed at the end. The test goes up to the PREVIEW — it NEVER sends a mail (no real SMTP is touched).
 */
const { chromium } = require('playwright-core');
const fs = require('fs');
const os = require('os');
const path = require('path');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const api = async (method, url, body) => {
    const r = await fetch(`${BASE}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, body: await r.json().catch(() => null) };
};
const NAME = `e2e-mail-${Date.now()}`;

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'he-IL' })).newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/employee-mail-${n}.png` }); };
    let company, doc, tmp;
    let sendCalls = 0;
    page.on('request', r => { if (/\/employee-mail\/companies\/.+\/send/.test(r.url())) sendCalls++; });
    try {
        company = (await api('POST', '/companies/', { name: NAME, slug: NAME.slice(0, 45) })).body;
        const mk = async (full_name, email) => (await api('POST', `/companies/${company.id}/employees/`, { full_name, email, mobile_phone: '050-0000000' })).body;
        const a = await mk('דנה בדיקה', 'dana-e2e@example.com');
        await mk('בלי סיסמה', 'nopass-e2e@example.com');
        await api('POST', `/companies/${company.id}/employees/passwords`, { ids: [a.id] });
        doc = (await api('POST', '/documents', { title: `E2E-DOC ${NAME}`, content: '<p>מדריך בדיקה</p>' })).body;
        tmp = path.join(os.tmpdir(), `e2e-mail-${Date.now()}.txt`);
        fs.writeFileSync(tmp, 'file from the computer');

        await page.goto(`${BASE}/portfolio/${company.id}/employees`);
        await page.locator('.MuiDataGrid-row').first().waitFor({ timeout: 20000 });
        check('no mail button without a marked employee', await page.getByTestId('emp-bulk-mail').count() === 0);
        for (const n of ['דנה בדיקה', 'בלי סיסמה']) await page.locator('.MuiDataGrid-row').filter({ hasText: n }).locator('input[type=checkbox]').check();
        await page.getByTestId('emp-bulk-mail').click();
        await page.getByTestId('mail-dialog').waitFor();
        check('the dialog lists the recipients', await page.getByTestId('mail-recipients').getByText('דנה בדיקה').count() === 1);
        check('the fields of the data are buttons (name, mail, password…)', await page.getByTestId('mail-field-name').count() === 1 && await page.getByTestId('mail-field-password').count() === 1);

        // the seeded welcome template
        await page.getByTestId('mail-template').click();
        await page.getByRole('option', { name: /מייל קבלת פנים/ }).click();
        check('the welcome template fills the subject', (await page.getByTestId('mail-subject').inputValue()).includes('פרטי כניסה לאתר השירות'));
        // a field inserted into the subject
        await page.getByTestId('mail-subject').click();
        await page.getByTestId('mail-field-name').click();
        check('a field button inserts {name} into the subject', (await page.getByTestId('mail-subject').inputValue()).includes('{name}'));

        // attachments: the library and the computer
        await page.getByTestId('mail-attach-library').click();
        await page.getByTestId('doc-picker-search').fill(NAME);
        await page.getByTestId('doc-picker-row').first().click();
        await page.getByTestId('doc-picker-add').click();
        await page.getByTestId('mail-file-input').setInputFiles(tmp);
        await page.getByTestId('mail-attachments').getByText(/e2e-mail-.*\.txt/).waitFor({ timeout: 10000 });
        check('attachments: a library document and a file from the computer', await page.getByTestId('mail-attachments').getByText(/מהספרייה/).count() === 1
            && await page.getByTestId('mail-attachments').getByText(/e2e-mail-.*\.txt/).count() === 1);
        await shot('compose');

        // save as a template, then delete it
        await page.getByTestId('mail-template-new').click();
        await page.getByTestId('mail-template-name').fill(`e2e ${NAME}`);
        await page.getByTestId('mail-template-save').click();
        await page.getByTestId('mail-template-update').waitFor({ timeout: 10000 });
        const tpls = (await api('GET', '/employee-mail/templates')).body;
        const mine = tpls.find(t => t.name === `e2e ${NAME}`);
        check('saved as a template with its two files', !!mine && mine.attachments.length === 2 && mine.subject.includes('{name}'));

        // the preview: each employee's own data, the password masked, the one without a password skipped
        await page.getByTestId('mail-preview-btn').click();
        await page.getByTestId('mail-preview').waitFor({ timeout: 15000 });
        const rows = page.getByTestId('mail-recipient-row');
        check('preview: one can be sent, the one without a site password is skipped with the reason', await rows.count() === 2
            && (await page.getByTestId('mail-preview').innerText()).includes('אין סיסמה לאתר לעובד'));
        const body = await page.getByTestId('mail-preview-body').innerText();
        check('preview: his name, mail; the password masked, never shown', body.includes('שלום דנה בדיקה') && body.includes('dana-e2e@example.com') && body.includes('••••••'));
        check('preview: the subject has his name', (await page.getByTestId('mail-preview-subject').innerText()).includes('דנה בדיקה'));
        await shot('preview');
        check('the send button counts only who can get it', (await page.getByTestId('mail-send').innerText()).includes('שליחה ל-1'));
        check('nothing was sent', sendCalls === 0);
        if (mine) await api('DELETE', `/employee-mail/templates/${mine.id}`);
    } catch (e) {
        check('no exception', false, String(e).slice(0, 500));
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        try {
            if (doc?.id) await api('DELETE', `/documents/${doc.id}`);
            for (const t of ((await api('GET', '/employee-mail/templates')).body || []).filter(x => x.name.startsWith('e2e e2e-mail'))) await api('DELETE', `/employee-mail/templates/${t.id}`);
            if (company?.id) await api('DELETE', `/companies/${company.id}`);
        } catch { /* cleaned by name next time */ }
        if (tmp) fs.rmSync(tmp, { force: true });
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} passed`);
    process.exit(failed ? 1 : 0);
})();
