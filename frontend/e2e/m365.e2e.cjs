/*
 * End-to-end test of Microsoft 365 of the customers (pages/M365Page.tsx, components/M365/*, docs/m365/README.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/m365.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Works on a temporary company «e2e-m365-…» with a DEMO tenant (generated data — nothing is read from Microsoft).
 * The Priority tab only compares (the customer number is fake, Priority is read but never written); the company is
 * deleted at the end. On this host run with: env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY …
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const H = { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' };
const call = async (method, path, body) => {
    const r = await fetch(`${BASE}/api${path}`, { method, headers: H, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, json: await r.json().catch(() => null) };
};

(async () => {
    const name = `e2e-m365-${Date.now()}`;
    const company = (await call('POST', '/companies/', { name, slug: name })).json;
    if (!company?.id) { console.error('cannot create the company'); process.exit(2); }
    await call('PUT', `/portfolio-home/${company.id}`, { data: { version: 2, sections: [{ title: 'מידע כללי', fields: [{ label: 'מספר לקוח ב-Priority', value: `E2E-NOPE-${Date.now() % 100000}`, type: 'priority' }] }] } });
    const demo = await call('POST', '/m365/connect/demo', { company_id: company.id });
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/m365-${n}.png`, fullPage: true });
    try {
        check('demo tenant connected and synced', demo.status === 200 && demo.json.tenant.status === 'ok' && demo.json.tenant.summary.enabled === 21, String(demo.status));
        await page.goto(`${BASE}/m365`);
        await page.getByTestId('m365-overview-tenants').waitFor({ timeout: 20000 });
        check('overview: KPIs and customers', await page.getByTestId('m365-kpi-nomfa').count() === 1 && await page.getByText(name).count() >= 1);
        check('overview: renewals and admins without 2FA', await page.getByTestId('m365-expiring').getByText(/בעוד \d+ ימים/).count() >= 1);
        await shot('overview');
        await page.getByRole('tab', { name: 'חברות' }).click();
        await page.getByTestId('m365-companies').waitFor();
        check('companies: connect buttons for the others', await page.getByTestId('m365-connect-row').count() >= 1);
        await page.getByTestId('m365-companies').getByText(name).click();
        await page.getByTestId('m365-company').waitFor({ timeout: 15000 });
        // «סקירה» of the customer (default tab): health score, findings with advice, security / licence cards, trends
        await page.getByTestId('m365-tenant-overview').waitFor({ timeout: 15000 });
        const findings = await page.getByTestId('m365-findings').locator('.MuiAccordion-root').count();
        check('customer overview: health score and findings', await page.getByTestId('m365-health').count() >= 1 && findings >= 8, String(findings));
        await page.getByTestId('m365-findings').getByText('מנהלים בלי אימות דו-שלבי').click();
        const open = page.getByTestId('m365-findings').locator('.MuiAccordion-root.Mui-expanded');
        const advice = await open.getByText('מה לעשות:').waitFor({ timeout: 5000 }).then(() => true, () => false);
        const linked = await open.getByText('פתיחה במרכז הניהול של Microsoft').waitFor({ timeout: 5000 }).then(() => true, () => false);     // the accordion is still opening
        check('a finding explains what to do and links to Microsoft', advice && linked);
        await shot('tenant-overview');
        await page.getByRole('tab', { name: /^משתמשים/ }).click();
        await page.getByTestId('m365-users').locator('.MuiDataGrid-row').first().waitFor({ timeout: 15000 });
        check('company: users grid (24 people of 27 accounts)', await page.getByText('24 מתוך 27').count() === 1);
        await page.getByRole('button', { name: 'ללא 2FA' }).click();
        check('users: quick filter without 2FA', await page.getByTestId('m365-users').locator('.MuiDataGrid-row').count() === 4);
        await page.getByTestId('m365-users').locator('.MuiDataGrid-row').first().click();
        await page.getByTestId('m365-user').waitFor();
        check('user drawer with licenses and 2FA', await page.getByTestId('m365-user').getByText('רישיונות').count() >= 1);
        await shot('user');
        await page.keyboard.press('Escape');
        await page.getByRole('tab', { name: 'רישיונות' }).last().click();
        await page.getByTestId('m365-sku').first().waitFor();
        check('licenses: product cards with renewal', await page.getByTestId('m365-sku').count() === 3 && await page.getByText('Microsoft 365 Business Premium').count() >= 1);
        await page.getByTestId('m365-tab-security').click();
        await page.getByTestId('m365-security-center').waitFor({ timeout: 15000 });
        await page.getByText('בעלי הרשאות ניהול').waitFor();
        check('security: admins and 2FA', await page.getByText('מנהלים בלי 2FA').count() === 1);
        check('security: Secure Score with improvement actions', await page.getByTestId('m365-secure-score').getByText(/^\+\d/).count() >= 3);
        check('security: sign-ins by country, abroad and legacy', await page.getByTestId('m365-signins').getByText('ניגריה').count() >= 1 && await page.getByTestId('m365-signins').getByText(/בפרוטוקול ישן/).count() >= 1);
        const evRows = await page.getByTestId('m365-events-section').locator('tbody tr').count();
        check('security: suspicious events', evRows >= 5, String(evRows));
        check('security: forwarding rule, Defender, risky app', await page.getByText('מעביר החוצה').count() >= 1 && await page.getByText('Suspicious inbox forwarding rule').count() >= 1
            && await page.getByText('PDF Converter Pro').count() >= 1);
        await page.getByTestId('m365-events-section').locator('tbody tr').first().click();
        check('event details dialog', await page.getByRole('dialog').getByText('זוהה לראשונה / לאחרונה').count() === 1);
        await page.keyboard.press('Escape');
        await shot('security');
        await page.getByRole('tab', { name: /^מכשירים/ }).click();
        await page.getByTestId('m365-devices').locator('.MuiDataGrid-row').first().waitFor({ timeout: 15000 });
        const nc = await page.getByTestId('m365-devices').getByText('לא תואם', { exact: true }).first().waitFor({ timeout: 10000 }).then(() => true, () => false);
        check('devices (Intune): list and non-compliant', nc);
        await page.getByRole('tab', { name: 'אישור לעובדים' }).click();
        await page.getByText(/לא נמצא ב-Priority/).first().waitFor({ timeout: 30000 });
        check('priority: unknown customer is reported, nothing sent', await page.getByText(/לא נמצא ב-Priority/).count() >= 1 && await page.getByTestId('m365-push').count() === 0);
        await page.getByRole('tab', { name: 'דוחות' }).last().click();
        await page.getByTestId('m365-report-renewals').click();
        await page.getByTestId('m365-report').waitFor({ timeout: 15000 });
        const dl = page.waitForEvent('download', { timeout: 30000 });
        await page.getByRole('button', { name: 'Excel' }).click();
        check('reports: renewals + Excel', (await (await dl).suggestedFilename()).endsWith('.xlsx'));
        await page.getByRole('tab', { name: 'סנכרון ופרטים' }).click();
        await page.getByText('סנכרונים אחרונים').waitFor();
        check('sync & details', await page.getByText(/עובדים: 21 חדשים/).count() >= 1);
        // portfolio tab and the employees it filled
        await page.goto(`${BASE}/portfolio/${company.id}/m365`);
        await page.getByTestId('m365-company').waitFor({ timeout: 20000 });
        check('portfolio: Microsoft 365 tab opens the customer overview', await page.getByTestId('m365-tenant-overview').count() === 1
            || await page.getByTestId('m365-tenant-overview').waitFor({ timeout: 15000 }).then(() => true, () => false));
        // all customers: security events and e-mail alerts (a rule is created, previewed and deleted)
        await page.goto(`${BASE}/m365/events`);
        await page.getByTestId('m365-events').locator('tbody tr').first().waitFor({ timeout: 15000 });
        check('events of all customers', await page.getByTestId('m365-events').getByText(name).count() >= 1);
        await page.goto(`${BASE}/m365/alerts`);
        await page.getByTestId('m365-alerts').waitFor({ timeout: 15000 });
        check('alerts: default rules listed', await page.getByTestId('m365-alert-row').count() >= 7);
        await page.getByTestId('m365-alert-new').click();
        await page.getByTestId('m365-alert-kind').click();
        await page.getByRole('option', { name: 'מנוי מתחדש / מסתיים בקרוב' }).click();
        await page.getByLabel('שם ההתראה (גם נושא המייל)').fill(`${name} חידושים`);
        await page.getByTestId('m365-alert-preview-btn').click();
        await page.getByTestId('m365-alert-preview').waitFor({ timeout: 15000 });
        check('alerts: the preview finds the demo renewals', await page.getByTestId('m365-alert-preview').getByText(new RegExp(name)).count() >= 1);
        await page.getByTestId('m365-alert-save').click();
        await page.getByText(`${name} חידושים`).waitFor({ timeout: 10000 });
        check('alerts: rule saved', true);
        await shot('alerts');
        const emps = await call('GET', `/companies/${company.id}/employees/?scope=all`);
        check('employees filled from Microsoft 365', Array.isArray(emps.json) && emps.json.length === 21, String(emps.status));
        // 2026-10-13: until approved they wait on the M365 tab, not on «עובדים»
        const core = await call('GET', `/companies/${company.id}/employees/`);
        const waitingNow = await call('GET', `/companies/${company.id}/employees/waiting`);
        check('not approved yet: on the M365 tab, not on «עובדים»', Array.isArray(core.json) && !core.json.some(e => e.source === 'm365' && e.m365_pending?.new)
            && waitingNow.json.m365 >= 1, JSON.stringify(waitingNow.json));
        // settings: the guide with the redirect address and the permissions
        await page.goto(`${BASE}/m365/settings`);
        await page.getByTestId('m365-settings').waitFor({ timeout: 15000 });
        check('settings: redirect URI and permissions', await page.getByText(/\/m365\/consent/).count() >= 1 && await page.getByText('UserAuthenticationMethod.Read.All').count() >= 1
            && await page.getByText('SecurityEvents.Read.All').count() >= 1);
        await shot('settings');
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const rules = (await call('GET', '/m365/alerts')).json?.rules || [];
        for (const r of rules.filter(x => x.name.startsWith(name))) await call('DELETE', `/m365/alerts/rules/${r.id}`);
        await call('DELETE', `/companies/${company.id}`);
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
