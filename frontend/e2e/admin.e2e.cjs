/*
 * End-to-end test of «ניהול» (pages/AdminPage.tsx, components/Admin/*, docs/ADMIN_MODULE.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/admin.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Sends no e-mail and does not change the system SMTP: the save / test requests of the system server are intercepted
 * and only their bodies are checked. Creates and deletes the companies "e2eadm …" (and their ticket-mail setting).
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const NAME = `e2eadm ${Date.now().toString(36)}`;

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const row = name => page.locator('.MuiDataGrid-row').filter({ has: page.locator('[data-field="name"]').getByText(name, { exact: true }) });
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/admin-${n}.png`, fullPage: true });
    const api = async (method, path, body) => page.evaluate(async ([m, p, b, t]) => {
        const r = await fetch(`/api${p}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, path, body, TOKEN]);
    try {
        // overview + navigation
        await page.goto(`${BASE}/admin`);
        const nav = page.getByRole('navigation', { name: 'אזורי ניהול' });
        await nav.waitFor();
        const labels = await nav.getByRole('button').allInnerTexts();
        check('all sections for Creator', ['סקירה', 'חברות', 'דואר יוצא', 'מודולים', 'גיבוי ושחזור', 'אבטחה וגישה'].every(l => labels.some(x => x.includes(l))), labels.map(x => x.split('\n')[0]).join(', '));
        await page.getByText('גרסת הפורטל').waitFor();
        check('overview cards', await page.getByText('דואר יוצא (SMTP)').count() === 1 && await page.getByText('תעודת SSL', { exact: true }).count() >= 1);
        await shot('overview');

        // SSL moved from the profile menu
        await page.goto(`${BASE}/ssl`);
        await page.waitForURL(/\/admin\/ssl$/);
        await page.getByRole('heading', { name: 'תעודת SSL של הפורטל' }).waitFor({ timeout: 15000 });
        check('/ssl → «ניהול» → SSL', true);
        await page.getByRole('banner').getByRole('button').last().click();
        await page.waitForTimeout(300);
        check('no SSL item in the profile menu', await page.getByRole('menuitem', { name: /SSL/ }).count() === 0);
        await page.keyboard.press('Escape');

        // companies
        await page.goto(`${BASE}/companies`);
        await page.waitForURL(/\/admin\/companies$/);
        await page.getByTestId('company-add').waitFor();
        check('Hebrew grid', await page.getByText('שורות בעמוד').count() + await page.getByText(/מתוך/).count() > 0);
        await page.getByTestId('company-add').click();
        await page.getByTestId('company-name').fill(`${NAME} Parent`);
        const slug = await page.getByTestId('company-slug').inputValue();
        check('slug suggested from the name', slug.startsWith('e2eadm-'), slug);
        await page.getByTestId('company-save').click();
        await page.getByText('החברה נוספה').waitFor();
        await page.getByTestId('company-add').click();
        await page.getByTestId('company-name').fill(`${NAME} חברה בת`);
        await page.getByTestId('company-slug').fill('');
        await page.getByRole('combobox', { name: 'חברת אם' }).fill(`${NAME} Parent`);
        await page.getByRole('option', { name: `${NAME} Parent` }).click();
        await page.getByTestId('company-save').click();
        await page.getByText('החברה נוספה').last().waitFor();
        await page.getByTestId('company-search').fill(NAME);
        await page.waitForFunction(() => document.querySelectorAll('.MuiDataGrid-row').length === 2, null, { timeout: 5000 }).catch(() => undefined);
        const rows = page.locator('.MuiDataGrid-row');
        check('search filters to the two new companies', await rows.count() === 2, String(await rows.count()));
        // the parent cannot get its own child as parent
        await row(`${NAME} Parent`).getByRole('menuitem', { name: 'עריכה' }).click();
        await page.getByRole('combobox', { name: 'חברת אם' }).click();
        check('descendants are not offered as parent', await page.getByRole('option', { name: `${NAME} חברה בת` }).count() === 0);
        await page.keyboard.press('Escape');
        await page.getByRole('button', { name: 'ביטול' }).click();
        // deactivate the child
        await row(`${NAME} חברה בת`).getByRole('menuitem', { name: 'השבתה' }).click();
        await row(`${NAME} חברה בת`).getByText('לא פעילה').waitFor();
        check('deactivate from the row', true);
        await shot('companies');

        // import: mapping wizard → check → import; the values land in «דף הבית» (template / remembered mapping untouched)
        await page.getByRole('button', { name: 'ייבוא מאקסל' }).click();
        await page.getByTestId('company-import-file').setInputFiles({ name: 'c.csv', mimeType: 'text/csv',
            buffer: Buffer.from(`שם חברה,מזהה,חברת אם,טלפון,איש קשר,מספר עמדות\n${NAME} Imported,,${NAME} Parent,03-5550000,דנה,7\n${NAME} Parent,,,,,\n`, 'utf8') });
        await page.getByTestId('import-column').first().waitFor({ timeout: 15000 });
        check('import: columns mapped automatically', await page.getByRole('dialog').getByText('אין שדה מתאים — שדה חדש').count() === 1
            && await page.getByRole('dialog').getByText('שם זהה').count() >= 3);
        await page.getByLabel(/להוסיף שדות חדשים לתבנית/).uncheck();
        await page.getByLabel('לזכור את ההתאמה לייבוא הבא').uncheck();
        await shot('company-import');
        await page.getByTestId('company-import-check').click();
        await page.getByText('זו בדיקה בלבד').waitFor({ timeout: 15000 });
        check('import: dry run', await page.getByRole('dialog').getByText('ייווצרו: 1').count() === 1 && await page.getByRole('dialog').getByText('ידולגו: 1').count() === 1);
        await page.getByTestId('company-import-run').click();
        await page.getByText('הייבוא הושלם').waitFor({ timeout: 15000 });
        await page.getByRole('button', { name: 'סגירה' }).click();
        {
            const all = (await api('GET', '/companies/')).json;
            const imp = all.find(c => c.name === `${NAME} Imported`);
            const home = imp && (await api('GET', `/portfolio-home/${imp.id}`)).json;
            const vals = home ? home.data.sections.flatMap(s => [...(s.fields || []).map(f => `${f.label}=${f.value}`), ...(s.contacts || []).map(c => `contact=${c.name}`)]) : [];
            check('import: values on the «בית» page', !!imp && imp.parent_id === all.find(c => c.name === `${NAME} Parent`)?.id
                && vals.includes('טלפון=03-5550000') && vals.includes('מספר עמדות=7') && vals.includes('contact=דנה'), vals.join(' | ').slice(0, 200));
        }

        // ticket mail of a company
        await page.goto(`${BASE}/admin/mail`);
        await page.getByTestId('mail-system').waitFor();
        await page.getByRole('combobox', { name: 'הוספת חברה' }).fill(`${NAME} Parent`);
        await page.getByRole('option', { name: `${NAME} Parent` }).click();
        await page.getByRole('button', { name: 'הגדרה' }).click();
        await page.getByTestId('company-recipients').fill('boss@example.com, it@example.com');
        await page.getByRole('dialog').getByRole('button', { name: 'שמירה' }).click();
        await page.getByTestId('mail-companies').getByText('boss@example.com, it@example.com').waitFor();
        check('company recipients saved', true);
        // «דוח גרסה»: the release e-mail, one row per version, the preview exactly as sent (nothing is sent here)
        await page.getByTestId('mail-release').waitFor();
        await page.getByTestId('mail-release').locator('[data-testid^="release-preview-"]').first().click();
        const frame = page.frameLocator('[data-testid="release-frame"]');
        check('release e-mail: preview in Hebrew with sections', await frame.getByText('חדש בגרסה').first().waitFor({ timeout: 8000 }).then(() => true, () => false));
        await page.getByRole('button', { name: 'סגירה' }).click();
        check('usage lists modules with own SMTP', await page.getByTestId('mail-usage').getByText('SMTP משלו').count() === 1
            && await page.getByTestId('mail-usage').getByText('הגדרה של המודול (מעקב דומיינים)').count() === 1);
        check('user mail templates inline (Creator)', await page.getByTestId('mail-templates').getByText('מיילים למשתמשים').count() === 1);

        // system server form: security → port, save / test bodies (intercepted)
        let putBody = null, testBody = null;
        await page.route('**/api/smtp/global', r => (r.request().method() === 'PUT'
            ? (putBody = r.request().postDataJSON(), r.fulfill({ json: { configured: true, host: putBody.host, port: putBody.port, security: putBody.security, is_password_set: true, verify_certs: true, sender_email: putBody.sender_email, own_server: false } }))
            : r.continue()));
        await page.route('**/api/smtp/global/test', r => { testBody = r.request().postDataJSON(); r.fulfill({ json: { ok: true, to: testBody.to, message: `מייל בדיקה נשלח אל ${testBody.to}` } }); });
        const sys = page.getByTestId('mail-system');
        await page.getByTestId('smtp-host').fill('smtp.example.com');
        await sys.getByRole('combobox', { name: 'אבטחת החיבור' }).click();
        await page.getByRole('option', { name: /SSL\/TLS/ }).click();
        check('SSL sets port 465', await sys.getByRole('spinbutton').inputValue() === '465');
        await sys.getByLabel('כתובת השולח').fill('noreply@example.com');
        await sys.getByLabel('שם השולח').fill('פורטל');
        await page.getByTestId('smtp-test').click();
        const to = await page.getByTestId('smtp-test-to').inputValue();
        await page.getByTestId('smtp-test-to').fill('qa@example.com');
        await page.getByRole('dialog').getByRole('button', { name: 'שליחה' }).click();
        await page.getByText('מייל בדיקה נשלח אל qa@example.com').waitFor();
        check('test uses the typed values and address', testBody && testBody.to === 'qa@example.com' && testBody.server.host === 'smtp.example.com' && testBody.server.security === 'ssl', `default to: ${to}`);
        await page.getByTestId('smtp-save').click();
        await page.waitForTimeout(500);
        check('save body', putBody && putBody.port === 465 && putBody.sender_name === 'פורטל' && putBody.password === '');
        await page.unroute('**/api/smtp/global');
        await page.unroute('**/api/smtp/global/test');
        await shot('mail');

        // inline panels
        await page.goto(`${BASE}/admin/modules`);
        await page.getByTestId('modules-hub').waitFor();
        check('modules hub (details: e2e/modules.e2e.cjs)', await page.locator('[data-testid^="module-card-"]').count() >= 10);
        await page.goto(`${BASE}/admin/backup`);
        await page.getByTestId('admin-panel').getByText('גיבוי ושחזור נתונים').waitFor();
        check('backup inline', await page.getByRole('dialog').count() === 0);
        // «אבטחה וגישה» (2026-10-09): SSL / Duo / remote access as cards; the old addresses lead there
        await page.goto(`${BASE}/admin/security`);
        await page.getByTestId('security-hub').waitFor();
        await page.locator('[data-testid^="module-card-"] [data-testid^="state-"]').nth(2).waitFor({ timeout: 15000 });
        check('security: three cards with a state', await page.locator('[data-testid^="module-card-"]').count() === 3
            && await page.locator('[data-testid^="module-card-"] [data-testid^="state-"]').count() === 3);
        await page.goto(`${BASE}/admin/security/login`);
        await page.getByTestId('admin-panel').getByText('אימות דו-שלבי — Cisco Duo').waitFor();
        check('Duo inline', true);

        // delete with usage + typed name
        await page.goto(`${BASE}/admin/companies`);
        await page.getByTestId('company-search').fill(`${NAME} Parent`);
        await row(`${NAME} Parent`).locator('button[aria-haspopup="menu"]').first().click();
        await page.getByRole('menuitem', { name: 'מחיקה' }).click();
        await page.getByText(/תת-חברות יהפכו לחברות ראשיות/).waitFor();
        check('delete warns about sub-companies and settings', await page.getByRole('dialog').getByText(/הגדרת התראות: 1/).count() === 1);
        check('delete disabled until the name is typed', await page.getByTestId('company-delete').isDisabled());
        await page.getByTestId('company-delete-confirm').fill(`${NAME} Parent`);
        await page.getByTestId('company-delete').click();
        await page.getByText(`החברה ${NAME} Parent נמחקה`).waitFor();
        check('deleted', true);

        // remote access (docs/REMOTE_ACCESS.md): off by default, nothing is saved here (validation only)
        await page.goto(`${BASE}/admin/remote`);
        await page.getByRole('tab', { name: 'הגדרות מתקדמות' }).click();       // the first tab is the setup wizard (e2e/remote-wizard.e2e.cjs)
        await page.getByTestId('ra-status').waitFor();
        // the switch shows the saved state (a host where remote access is set up — e.g. the dev server — has it on)
        const raOn = (await api('GET', '/remote-access/settings')).json.settings.enabled;
        check('remote access: sections, the switch as saved', await page.getByTestId('ra-sso').count() === 1
            && (await page.getByTestId('ra-status').getByRole('switch').first().isChecked()) === raOn);
        if (!raOn) {
            await page.getByTestId('ra-status').getByRole('switch').first().check();
            await page.getByTestId('ra-save').click();
            await page.getByText(/Team domain חייב/).waitFor({ timeout: 8000 });
            check('remote access: enabling without Cloudflare data is refused', true);
        }
        await page.getByRole('button', { name: 'בדיקת הכניסה שלי' }).click();
        await page.getByTestId('ra-me').waitFor();
        check('remote access: «my login» says direct', (await page.getByTestId('ra-me').innerText()).includes('ישירות'));
        if (!raOn) await page.getByRole('button', { name: 'ביטול שינויים' }).click();

        // phone width: tabs instead of the side list
        await page.setViewportSize({ width: 390, height: 800 });
        await page.goto(`${BASE}/admin/companies`);
        await page.getByRole('tablist', { name: 'אזורי ניהול' }).waitFor();
        check('phone: section tabs', await page.getByRole('tab', { name: 'חברות' }).getAttribute('aria-selected') === 'true');
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', overflow <= 1, String(overflow));
        await shot('phone');
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        const list = await api('GET', '/companies/');
        for (const c of (list.json || []).filter(x => x.name.startsWith(NAME))) await api('DELETE', `/companies/${c.id}`);
        // «אבחון מערכת» (2026-10-17): the summary — gauges, services, the database (the full check calls the internet: not here)
        await page.goto(`${BASE}/admin/diagnostics`);
        await page.getByTestId('diagnostics').waitFor({ timeout: 20000 });
        check('diagnostics: gauges, services, database', await page.getByTestId('diag-gauge').count() >= 3
            && await page.getByTestId('diag-services').locator('tbody tr').count() >= 3 && await page.getByTestId('diag-db').getByText('מעודכן').count() === 1);
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const failed = results.filter(r => !r).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
