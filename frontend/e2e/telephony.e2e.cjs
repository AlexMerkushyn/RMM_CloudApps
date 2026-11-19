/*
 * End-to-end test of «טלפוניה» (pages/TelephonyPage.tsx, components/Telephony/TpSettings.tsx, docs/asterisc/INTEGRATION_PLAN.md).
 *   E2E_TOKEN=<JWT of a limited user with telephony.view + telephony.settings / phones / template / assign write + portfolio.employees read + system.modules write>
 *   E2E_BASE=http://127.0.0.1:3010 node e2e/telephony.e2e.cjs      (optional E2E_CHROME, E2E_SHOTS)
 * Pages are loaded until «load», never «networkidle»: with the module on, the live calls stream (SSE) keeps the network busy.
 * Never talks to a PBX: the module runs in demo mode («מצב הדגמה»). The test switches the module on and puts its switch back at the end.
 */
const { chromium } = require('playwright-core');
const { signIn } = require('./helpers/session.cjs');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN, USER = process.env.E2E_USER;
if (!TOKEN || !USER) { console.error('E2E_TOKEN and E2E_USER are required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, locale: 'he-IL' });
    const page = await ctx.newPage();
    let streamOpened = false;
    page.on('request', r => { if (r.url().includes('/api/telephony/live/stream')) streamOpened = true; });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await signIn(page, TOKEN);
    await page.goto(`${BASE}/`, { waitUntil: 'load' });
    const api = (method, url, body) => page.evaluate(async ([m, u, b]) => {
        const r = await fetch(u, { method: m, headers: { 'X-Portal-Client': 'web', 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, url, body]);
    const before = (await api('GET', '/api/system/modules')).json.telephony === true;
    try {
        console.log(`(the module was ${before ? 'on' : 'off'} before the test; it is put back at the end)`);
        await api('PATCH', '/api/system/modules/telephony', { enabled: true });
        await api('PUT', '/api/telephony/settings', { enabled: true, simulate: true, host: '', ssh_port: 22, ssh_user: 'portalprov', host_key: '' });
        await page.goto(`${BASE}/`, { waitUntil: 'load' });
        check('the menu has «טלפוניה»', await page.getByRole('link', { name: 'טלפוניה' }).first().waitFor({ timeout: 10000 }).then(() => true, () => false));

        await page.goto(`${BASE}/telephony?tab=status`, { waitUntil: 'load' });       // the old tab «מצב המרכזייה» (removed 2026-11-19) opens «מספרים ומכשירים»
        check('the old status link opens «מספרים ומכשירים»', await page.getByTestId('tp-numbers').waitFor({ timeout: 10000 }).then(() => true, () => false));
        check('«מצב המרכזייה» is no longer a tab', (await page.getByTestId('tp-tab-status').count()) === 0);
        check('numbers: the extensions of the PBX are rows', await page.getByTestId('tp-ext-201').first().waitFor({ timeout: 10000 }).then(() => true, () => false));

        await page.getByTestId('tp-tab-numbers').click();       // «מספרים ומכשירים» (was «שיוך מספרים», «טלפונים», «שלוחות», «אפליקציה»)
        const input = page.getByTestId(`tp-user-${USER}`);
        await input.waitFor({ timeout: 10000 });
        await input.fill('9123');
        await input.press('Enter');
        await page.waitForTimeout(1200);
        const mine = (await api('GET', '/api/telephony/users')).json.find(u => u.username === USER);
        check('assigning an internal number saves it', mine && mine.pbx_extension === '9123', JSON.stringify(mine));
        await input.fill('');
        await input.blur();
        await page.waitForTimeout(1200);
        check('clearing it releases the number', (await api('GET', '/api/telephony/users')).json.find(u => u.username === USER).pbx_extension === null);

        await page.getByTestId('tp-tab-search').click();
        await page.getByTestId('tp-search-input').fill('12345');
        await page.getByTestId('tp-search-go').click();
        check('a short number is refused with a message', await page.getByText('לפחות 9 ספרות').waitFor({ timeout: 5000 }).then(() => true, () => false));
        await page.getByTestId('tp-search-input').fill('050-000-0001');
        await page.getByTestId('tp-search-go').click();
        check('no match → «לא נמצא עובד»', await page.getByText('לא נמצא עובד עם המספר הזה').waitFor({ timeout: 5000 }).then(() => true, () => false));

        // stage 2: the phone list (demo helper), a new phone, the template
        await page.getByTestId('tp-tab-numbers').click();
        await page.getByTestId('tp-drift').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('phones: the lists differ before the first import', await page.getByTestId('tp-drift').isVisible());
        await page.getByTestId('tp-import').click();
        await page.getByRole('button', { name: 'פתיחת הכול' }).click();        // the desk phones are in the details of their number
        check('phones: the import brings the PBX list', await page.getByTestId('tp-phone-3c28a620dc74').waitFor({ timeout: 10000 }).then(() => true, () => false));
        check('phones: the lists are in sync after the import', !(await page.getByTestId('tp-drift').isVisible()));
        check('phones: a new phone is offered', await page.getByTestId('tp-unknown').isVisible());
        await page.getByTestId('tp-assign-3c28a6200099').click();
        await page.getByRole('combobox', { name: 'מספר פנימי' }).click();
        await page.getByRole('option', { name: '207 — Dima' }).click();
        await page.getByTestId('tp-form-save').click();
        check('phones: assigning a number adds the phone', await page.getByTestId('tp-phone-3c28a6200099').waitFor({ timeout: 10000 }).then(() => true, () => false));
        check('phones: the new phone is no longer offered', !(await page.getByTestId('tp-unknown').isVisible()));
        page.once('dialog', d => d.accept());
        await page.getByTestId('tp-phone-3c28a6200099').getByRole('button', { name: 'מחיקה' }).click();
        await page.getByTestId('tp-phone-3c28a6200099').waitFor({ state: 'detached', timeout: 10000 }).catch(() => undefined);
        check('phones: deleting removes the row', !(await page.getByTestId('tp-phone-3c28a6200099').isVisible()));

        // stage 3: a Linphone QR (demo helper) — the picture and the link from one no-store response, both gone after «הסתרה עכשיו»
        let qrHeaders = null;
        page.on('response', r => { if (r.url().endsWith('/telephony/provision/qr')) qrHeaders = { status: r.status(), cc: r.headers()['cache-control'] || '', type: r.headers()['content-type'] || '' }; });
        await page.getByTestId('tp-qr-open-203').click();                     // the QR is an action of the number's row
        await page.getByTestId('tp-qr-make').waitFor({ timeout: 10000 });
        await page.getByTestId('tp-qr-make').click();
        const img = page.getByTestId('tp-qr-box').locator('img');
        await img.waitFor({ timeout: 10000 }).catch(() => undefined);
        check('qr: a picture is shown', await img.isVisible() && await img.evaluate(e => e.naturalWidth > 100));
        check('qr: one no-store response (the picture and the link)', !!qrHeaders && qrHeaders.status === 200 && qrHeaders.type.startsWith('application/json') && qrHeaders.cc.includes('no-store'), JSON.stringify(qrHeaders));
        const link = await page.getByTestId('tp-qr-link').inputValue();
        check('qr: the link for Linphone on a computer is shown with «העתקה»', link.startsWith('https://') && await page.getByTestId('tp-qr-copy').isVisible());
        check('qr: the link is not in the address bar', !page.url().includes(link));
        await page.getByTestId('tp-qr-hide').click();
        const after = await page.content();
        await page.keyboard.press('Escape');
        check('qr: «הסתרה עכשיו» lets the picture and the link go', !(await page.getByTestId('tp-qr-box').isVisible()) && !after.includes(link));
        // «שלוחות»: every number, a click opens its devices
        await page.getByTestId('tp-numbers').waitFor({ timeout: 10000 });
        check('lines: every internal number listed', await page.getByTestId('tp-line-201').isVisible() && await page.getByTestId('tp-line-202').isVisible());
        if (await page.getByRole('button', { name: 'סגירת הכול' }).isVisible()) await page.getByRole('button', { name: 'סגירת הכול' }).click();
        await page.getByTestId('tp-line-202').click();
        check('lines: a number opens its devices', await page.getByTestId('tp-line-detail-202').getByTestId('tp-line-device').first().waitFor({ timeout: 5000 }).then(() => true, () => false)
            && await page.getByTestId('tp-line-detail-202').getByText('טלפון שולחני').first().isVisible());

        await page.getByTestId('tp-tab-template').click();
        await page.getByTestId('tp-tpl-xml').fill('<config><setting id="SettingDateFormat" value="1" override="true"/><setting id="NewKey" value="7"/><setting id="Account1Password" value="SECRET-PW"/></config>');
        await page.getByTestId('tp-tpl-preview').click();
        const diff = await page.getByTestId('tp-tpl-diff').waitFor({ timeout: 10000 }).then(() => page.getByTestId('tp-tpl-diff').innerText(), () => '');
        check('template: the preview names the dropped key, never its value', diff.includes('Account1Password') && !diff.includes('SECRET-PW'), diff.slice(0, 80));
        page.once('dialog', d => d.accept());
        await page.getByTestId('tp-tpl-save').click();
        check('template: saved, the version list shows the current one', await page.getByText('נוכחית', { exact: true }).waitFor({ timeout: 10000 }).then(() => true, () => false));
        await page.getByText(/^נשמר — /).first().waitFor({ timeout: 10000 });          // the save has finished (it clears the editor at its end)
        await page.getByRole('button', { name: 'סגירה' }).first().click({ timeout: 1000 }).catch(() => undefined);
        // stage 7: the BLF buttons from a list (a template with ProgramKey slots first)
        const keys = [1, 2, 3, 4].map(n => `<setting id="ProgramKey${n}Type" value="${n < 3 ? 59 : 0}"/><setting id="ProgramKey${n}Label" value="${n === 1 ? 'Old' : ''}"/><setting id="ProgramKey${n}Value" value="${n === 1 ? 201 : ''}"/>`).join('');
        await page.getByTestId('tp-tpl-xml').fill(`<config><setting id="SettingDateFormat" value="1" override="true"/>${keys}</config>`);
        await page.getByTestId('tp-tpl-preview').click();
        await page.getByTestId('tp-tpl-diff').waitFor({ timeout: 10000 });
        page.once('dialog', d => d.accept());
        await page.getByTestId('tp-tpl-save').click();
        check('blf: the editor offers the keys the template has', await page.getByTestId('tp-blf-label-201').waitFor({ timeout: 10000 }).then(() => true, () => false));
        await page.getByTestId('tp-blf-label-201').fill('Arie');
        await page.getByTestId('tp-blf-generate').click();
        await page.getByTestId('tp-tpl-diff').waitFor({ timeout: 10000 });
        const blfDiff = await page.getByTestId('tp-tpl-diff').innerText();
        check('blf: generate puts the buttons in the editor and shows the difference (nothing saved yet)', blfDiff.includes('ProgramKey1Label') && (await page.getByTestId('tp-tpl-xml').inputValue()).includes('Arie'), blfDiff.slice(0, 80));

        // stage 4: the certificate card — a tab of the module settings since 2026-11-19 (the renewal itself needs a Celery worker: not pressed here)
        await page.goto(`${BASE}/admin/modules/telephony?tab=cert`, { waitUntil: 'load' });
        await page.getByTestId('tp-cert').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('cert: the card shows days left and the last-run area', await page.getByTestId('tp-cert').isVisible() && await page.getByTestId('tp-cert-days').isVisible());
        check('cert: the automatic renewal is locked before a manual success', await page.getByTestId('tp-cert-auto').isDisabled());
        check('cert: «חידוש עכשיו» is there for who may', await page.getByTestId('tp-cert-renew').isVisible());

        // stage 5: the monitor card (module settings → «ניטור טלפונים שולחניים») — change the minutes and put them back
        await page.goto(`${BASE}/admin/modules/telephony?tab=monitor`, { waitUntil: 'load' });
        await page.getByTestId('tp-monitor').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('monitor: the card is there with its settings', await page.getByTestId('tp-monitor').isVisible() && await page.getByTestId('tp-monitor-minutes').isVisible());
        await page.getByTestId('tp-monitor-minutes').fill('20');
        await page.getByTestId('tp-monitor-save').click();
        await page.waitForTimeout(1200);
        check('monitor: saved', (await api('GET', '/api/telephony/monitor')).json.settings.minutes === 20);
        await api('PUT', '/api/telephony/monitor', { enabled: true, minutes: 30, start: '08:00', end: '18:00', days: [6, 0, 1, 2, 3], ignore: [] });

        // stage 6: the journal, the card of a call, binding a number and the tab that opens (demo simulator; Playwright allows pop-ups)
        const me = (await api('GET', '/api/telephony/users')).json.find(u => u.username === USER);
        await api('PUT', `/api/telephony/users/${me.id}/extension`, { extension: '203' });
        await page.goto(`${BASE}/telephony`, { waitUntil: 'load' });
        await page.getByTestId('tp-tab-calls').click();
        await page.getByTestId('tp-sim').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('calls: the simulator is there in demo mode', await page.getByTestId('tp-sim').isVisible());
        await page.getByTestId('tp-sim-number').fill('058-777-6655');
        await page.getByTestId('tp-sim-go').click();
        check('calls: the call is in the journal', await page.getByTestId('tp-call-row').first().waitFor({ timeout: 10000 }).then(() => true, () => false));
        // «התקשרות חזרה»: the demo helper is older than v9 — the button explains it, nothing is dialled
        await page.getByTestId('tp-dial').first().click();
        check('calls: «התקשרות» explains what is missing (helper v9 / my number / a device)', await page.getByText(/גרסה 9|לא שויך לך מספר|אין מכשיר מחובר/).first().waitFor({ timeout: 8000 }).then(() => true, () => false));
        check('calls: the card of an unknown caller appears (nothing is opened)', await page.getByText(/שיחה: 058-777-6655/).first().waitFor({ timeout: 12000 }).then(() => true, () => false));
        check('calls: the browser listens to the SSE stream (not only the 3 s polling)', streamOpened);
        await page.getByRole('button', { name: 'סגירה' }).first().click().catch(() => undefined);
        await page.getByTestId('tp-bind').first().click();
        await page.getByRole('combobox', { name: 'חברה' }).click();
        const first = page.getByRole('option').first();
        const companyName = (await first.innerText()).trim();
        await first.click();
        await page.getByTestId('tp-bind-save').click();
        check('calls: binding a number to a company shows it on the call', await page.getByText(companyName).first().waitFor({ timeout: 10000 }).then(() => true, () => false), companyName);
        // «קישור המספר» of a bound number: the binding is shown, an employee is optional, nothing changes on «סגירה»
        await page.getByTestId('tp-bind-edit').first().click();
        check('calls: the binding dialog shows the current binding', await page.getByTestId('tp-number-bound').waitFor({ timeout: 8000 }).then(() => true, () => false));
        check('calls: the dialog keeps the bound company', (await page.getByRole('combobox', { name: 'חברה' }).inputValue()) === companyName);
        await page.getByRole('button', { name: 'סגירה' }).click();
        const popup = ctx.waitForEvent('page', { timeout: 15000 }).catch(() => null);
        await page.getByTestId('tp-sim-number').fill('058-777-6655');
        await page.getByTestId('tp-sim-go').click();
        const opened = await popup;
        if (opened) await opened.waitForURL(/\/portfolio\//, { timeout: 10000 }).catch(() => undefined);      // a new tab is about:blank for a moment
        check('calls: an answered call opens the company «בית» in a new tab', !!opened && /\/portfolio\/[0-9a-f-]+\/home/.test(opened.url()), opened ? opened.url() : 'no tab');
        if (opened) await opened.close();
        await page.getByTestId('tp-bind-edit').first().click();
        await page.getByTestId('tp-number-unbind').click();
        check('calls: «הסרת הקישור» gives the number back to «לא מוכר»', await page.getByTestId('tp-bind').first().waitFor({ timeout: 10000 }).then(() => true, () => false));
        await page.getByTestId('tp-calls-missed').check();
        await page.getByTestId('tp-call-row').first().waitFor({ state: 'detached', timeout: 5000 }).catch(() => undefined);   // the list reloads
        check('calls: «שלא נענו» filters the journal', (await page.getByTestId('tp-call-row').count()) === 0);
        await page.getByTestId('tp-calls-missed').uncheck();
        // statistics (stage 7): the tiles and the company table count the simulated answered call
        await page.getByTestId('tp-tab-stats').click();
        await page.getByTestId('tp-stat-in').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('stats: tiles show incoming calls', /[1-9]/.test(await page.getByTestId('tp-stat-in').innerText().catch(() => '')));
        await page.getByTestId('tp-tab-calls').click();
        await api('PUT', `/api/telephony/users/${me.id}/extension`, { extension: null });

        // the user card / profile: the number and «QR לנייד» (stage 4 request)
        const mine2 = (await api('GET', '/api/telephony/users')).json.find(u => u.username === USER);
        await api('PUT', `/api/telephony/users/${mine2.id}/extension`, { extension: '203' });
        await page.reload({ waitUntil: 'load' });
        await page.getByRole('button', { name: 'account of current user' }).first().click();
        await page.getByTestId('menu-profile').click();
        await page.getByTestId('profile-pbx').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('profile: my internal number is shown', (await page.getByTestId('profile-pbx').innerText().catch(() => '')).includes('203'));
        await page.getByTestId('profile-qr').click();
        await page.getByTestId('tp-qr-make').click();
        const pimg = page.getByTestId('tp-qr-box').locator('img');
        await pimg.waitFor({ timeout: 10000 }).catch(() => undefined);
        check('profile: «QR לנייד» shows the picture', await pimg.isVisible() && await pimg.evaluate(e => e.naturalWidth > 100));
        await page.keyboard.press('Escape');
        await page.keyboard.press('Escape');
        await api('PUT', `/api/telephony/users/${mine2.id}/extension`, { extension: null });

        await page.goto(`${BASE}/admin/modules/telephony`, { waitUntil: 'load' });
        const mk = page.getByTestId('tp-keypair');
        await mk.waitFor({ timeout: 15000 });
        await mk.click();
        const key = await page.getByTestId('tp-public-key').locator('textarea').first().inputValue({ timeout: 10000 }).catch(() => '');
        check('creating a key shows the public line only', key.startsWith('ssh-ed25519 ') && !key.includes('PRIVATE'), key.slice(0, 30));
        // the AMI card (stage 6): a key of its own, the line for the PBX with the restrictions, the password never shown again, the listener cannot be switched on half-set
        await page.getByTestId('tp-ami-keypair').click();
        const line = await page.getByTestId('tp-ami-line').inputValue({ timeout: 10000 }).catch(() => '');
        check('ami: the line for authorized_keys carries the restrictions', line.includes('permitopen="127.0.0.1:5038"') && line.includes('command="/bin/false"') && !line.includes('PRIVATE'), line.slice(0, 60));
        await page.getByTestId('tp-ami-secret').fill('e2e-secret-value');
        await page.getByTestId('tp-ami-save').click();
        await page.getByTestId('tp-ami-secret').waitFor({ state: 'attached' });
        await page.waitForFunction(() => { const el = document.querySelector('[data-testid="tp-ami-secret"]'); return el && el.value === ''; }, null, { timeout: 8000 }).catch(() => undefined);
        const body = await page.locator('body').innerText();
        check('ami: the password is not on the page after saving', !body.includes('e2e-secret-value') && (await page.getByTestId('tp-ami-secret').inputValue()) === '');
        check('ami: the state is shown', await page.getByTestId('tp-ami-state').isVisible());
        await page.getByTestId('tp-check').click();
        check('«בדיקת חיבור» in demo mode succeeds', await page.getByText(/שרת הטלפוניה ענה/).waitFor({ timeout: 10000 }).then(() => true, () => false));
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 200));
        if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/telephony-settings.png`, fullPage: true });
    } finally {
        await api('PUT', '/api/telephony/settings', { enabled: false, simulate: false, host: '', ssh_port: 22, ssh_user: 'portalprov', host_key: '' });
        await api('PATCH', '/api/system/modules/telephony', { enabled: before });
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(failed ? `\n${failed} FAILED` : '\nALL PASSED');
    process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
