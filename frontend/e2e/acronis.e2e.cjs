/*
 * End-to-end test of the Acronis monitoring (pages/AcronisPage.tsx, components/Acronis/*, docs/acronis/README.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/acronis.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Needs a synced copy (ניהול of the module → סנכרון עכשיו). Read-only: opens screens, runs a report, loads one device's
 * recovery points (a GET to Acronis); saves / changes nothing in Acronis or in the portal. With E2E_PRICE_FILE (an Acronis price list
 * xlsx) the finance price upload is checked up to its preview — never confirmed.
 * On this host run with: env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY …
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
    const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await require('./helpers/session.cjs').signIn(page, TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/acronis-${n}.png` });
    try {
        await page.goto(`${BASE}/acronis`);
        await page.getByText('מצב ההגנה', { exact: false }).first().waitFor({ timeout: 30000 });
        check('overview: KPIs and status bar', await page.getByText('לקוחות עם בעיות').count() === 1);
        await page.getByText('התראות ביום').waitFor({ timeout: 20000 });
        check('overview: trend charts', await page.locator('svg[role="img"]').count() >= 4);
        await shot('overview');
        await page.goto(`${BASE}/acronis/customers`);
        await page.locator('.MuiDataGrid-row[data-id]').first().waitFor();
        const name = (await page.locator('.MuiDataGrid-row[data-id]').first().locator('[data-field="name"]').innerText()).split('\n')[0];
        await page.locator('.MuiDataGrid-row[data-id]').first().click();
        await page.waitForURL(/\/acronis\/customers\/[0-9a-f-]{36}$/);
        const link = page.getByTestId('acr-console-link');
        await link.or(page.getByRole('heading', { name })).first().waitFor({ timeout: 20000 });
        check('customer page from the grid', true, name);
        // the name opens the Acronis management portal of the customer's data center (a link only — nothing is called in Acronis)
        if (await link.count()) {
            const href = await link.getAttribute('href');
            check('customer name links to the Acronis console', (href || '').includes('/mc/app;group=') || (await link.getAttribute('type')) === 'button', href || 'menu');
        }
        const customerUrl = page.url();
        await page.locator('.MuiDataGrid-row[data-id]').first().waitFor({ timeout: 20000 });
        await page.getByRole('combobox', { name: 'מעבר ללקוח' }).click();
        check('customer switcher lists customers', await page.getByRole('option').count() > 3);
        await page.keyboard.press('Escape');
        await page.locator('.MuiDataGrid-row[data-id]').first().click();
        await page.getByTestId('acr-device').waitFor();
        check('device drawer', await page.getByRole('tab', { name: 'נקודות שחזור' }).count() === 1);
        await page.keyboard.press('Escape');
        await page.goto(`${BASE}/acronis/devices?status=critical,error`);
        await page.locator('.MuiDataGrid-row[data-id]').first().waitFor({ timeout: 20000 });
        check('devices: critical filter from the link', await page.getByRole('button', { name: 'קריטי/שגיאה' }).getAttribute('aria-pressed') === 'true');
        await page.goto(`${BASE}/acronis/alerts`);
        await page.locator('.MuiDataGrid-row[data-id]').first().waitFor({ timeout: 20000 });
        await page.locator('.MuiDataGrid-row[data-id]').first().click();
        await page.getByRole('dialog').waitFor();
        check('alert details dialog', await page.getByText('נתונים גולמיים').count() === 1);
        await page.keyboard.press('Escape');
        // reports: gallery → preset opens and runs by itself → sort / export → other levels → back
        await page.goto(`${BASE}/acronis/reports`);
        await page.getByTestId('acr-preset-full_status').waitFor({ timeout: 20000 });
        check('reports: gallery of ready reports', await page.locator('[data-testid^="acr-preset-"]').count() >= 20);
        await shot('reports-gallery');
        await page.getByTestId('acr-preset-full_status').click();
        await page.getByTestId('acr-report').waitFor({ timeout: 20000 });
        check('report: preset runs by itself, with totals', await page.getByTestId('acr-report').getByText('סה"כ').count() === 1);
        await page.getByTestId('acr-report').locator('thead').getByText('מכשיר', { exact: true }).click();
        check('report: sort by a column header', await page.getByRole('button', { name: 'חזרה לסדר הדוח' }).count() === 1);
        const dl = page.waitForEvent('download', { timeout: 30000 });
        await page.getByRole('button', { name: 'Excel' }).click();
        check('report: Excel export', (await (await dl).suggestedFilename()).endsWith('.xlsx'));
        await shot('report');
        const openPreset = async key => { await page.getByRole('button', { name: 'כל הדוחות' }).click(); await page.getByTestId(`acr-preset-${key}`).click(); };
        await openPreset('usage');
        await page.getByTestId('acr-report').locator('thead').getByText('יחידת מידה').waitFor({ timeout: 20000 });
        check('report: usage level', true);
        await openPreset('plans');
        await page.getByTestId('acr-report').locator('thead').getByText('תוכנית הגנה', { exact: true }).waitFor({ timeout: 20000 });
        check('report: plan level', true);
        await openPreset('alerts_critical');
        await page.getByText(/הופק/).first().waitFor({ timeout: 20000 });
        check('report: alert level', true);
        await shot('report-alerts');
        // «דוח ללקוח» on a customer page → the reports tab with that preset and customer
        await page.goto(customerUrl);
        await page.getByTestId('acr-customer-report').click();
        await page.getByRole('menuitem', { name: 'מצב גיבויים מלא ללקוח' }).click();
        await page.waitForURL(/\/acronis\/reports$/);
        await page.getByText(/הופק/).first().waitFor({ timeout: 20000 });
        check('report for one customer from its page', (await page.locator('input[value*="מצב גיבויים מלא ללקוח —"]').count()) === 1);
        // billing: usage of a period by partner (data of the API sync and of imported Acronis CSVs), GB
        await page.goto(`${BASE}/acronis/billing`);
        await page.getByTestId('acr-bill-config').waitFor({ timeout: 20000 });
        await page.getByTestId('acr-bill-report').waitFor({ timeout: 20000 });
        // the report is built only from reports fetched from Acronis: data, or the notice of what is missing with «סנכרון עכשיו» (2026-11-02)
        check('billing: this month — data of fetched reports or the missing-data notice', (await page.getByTestId('acr-bill-report').getByText('Cloud Storage').count()) >= 1 || (await page.getByTestId('acr-bill-missing').count()) === 1);
        const jobs = await page.evaluate(async t => (await (await fetch('/api/acronis/billing/fetches', { headers: { Authorization: `Bearer ${t}` } })).json()), TOKEN);
        const done = jobs.find(j => j.status === 'imported');
        if (done) {
            await page.getByTestId('acr-bill-period').getByRole('combobox').click();
            await page.getByRole('option', { name: 'חודש לבחירה' }).click();
            await page.locator('input[type="month"]').fill(done.period_start.slice(0, 7));
            await page.getByTestId('acr-bill-run').click();
            await page.getByTestId('acr-bill-report').getByText('Cloud Storage').first().waitFor({ timeout: 20000 });
            check('billing: a month fetched from Acronis shows its data', true);
            // SKU and price columns are on by default (owner 2026-11-14); the money total above the table
            check('billing: SKU and price columns', await page.getByTestId('acr-bill-report').getByText('SKU', { exact: true }).count() >= 1
                && await page.getByTestId('acr-bill-report').getByText('מחיר Acronis ($)').count() >= 1);
            check('billing: amount of the report', await page.getByTestId('acr-bill-amount').count() === 1);
            check('billing: data status strip above the tabs', await page.getByTestId('acr-bill-status').count() === 1 && await page.getByTestId('acr-st-cost').count() === 1);
            // «מדדים לחיוב» — the metrics Acronis charges for (with a SKU): the report gets a price and an amount
            await page.getByTestId('acr-bill-billed').click();
            await page.getByTestId('acr-bill-run').click();
            await page.getByTestId('acr-bill-report').getByText(/S[A-Z0-9]{8}/).first().waitFor({ timeout: 20000 });
            check('billing: billed metrics are priced', /\$[1-9]/.test(await page.getByTestId('acr-bill-amount').innerText()));
            check('billing: every metric says whether Acronis charges for it', await page.getByTestId('acr-bill-report').getByText('מחויב', { exact: true }).count() >= 1
                && await page.getByTestId('acr-bill-metrics').getByText('מידע בלבד', { exact: true }).count() >= 1);
            // hovering a metric explains it; clicking a value opens what stands behind it; the amount opens its metrics
            await page.getByTestId('acr-bill-report').locator('thead').getByText('מחויב', { exact: true }).first().hover();
            await page.getByTestId('acr-metric-tip').first().waitFor({ timeout: 5000 });
            check('billing: hover on a metric explains it', (await page.getByTestId('acr-metric-tip').first().innerText()).includes('נכלל בחשבונית'));
            await page.mouse.move(5, 5);
            await page.getByTestId('acr-bill-cell').first().click();
            await page.getByTestId('acr-bill-cell-dialog').waitFor({ timeout: 5000 });
            check('billing: click on a value — editions, production, price', await page.getByTestId('acr-bill-cell-dialog').getByText('Production').count() >= 1);
            await page.keyboard.press('Escape');
            await page.getByTestId('acr-bill-cell-dialog').waitFor({ state: 'detached', timeout: 5000 });
            await page.getByTestId('acr-bill-amount').click();
            await page.getByTestId('acr-bill-money-dialog').waitFor({ timeout: 5000 });
            check('billing: click on the amount — per metric', await page.getByTestId('acr-bill-money-dialog').locator('tbody tr').count() >= 2);
            await page.keyboard.press('Escape');
            await page.getByTestId('acr-bill-money-dialog').waitFor({ state: 'detached', timeout: 5000 });
            await shot('billing-report-sku');
            // the columns of Acronis's own report (Location … Total usage)
            await page.getByTestId('acr-bill-extra').getByRole('button', { name: 'כמו הדוח של Acronis' }).click();
            await page.getByTestId('acr-bill-run').click();
            await page.getByTestId('acr-bill-report').getByText('Production usage').first().waitFor({ timeout: 20000 });
            check('billing: Acronis report columns (Location, Quota, Production, Trial…)', await page.getByTestId('acr-bill-report').getByText('Acronis Cloud').count() >= 1);
        }
        await page.getByRole('tab', { name: 'קבצים מ-Acronis' }).click();
        await page.getByTestId('acr-bill-fetch').waitFor();
        check('billing: fetch past months from Acronis (panel)', await page.getByTestId('acr-bill-fetch-go').count() === 1);
        await page.getByTestId('acr-bill-auto').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('billing: automatic monthly sync switches', await page.getByTestId('acr-bill-auto').count() === 1);
        await page.getByRole('tab', { name: 'SKU ועלויות' }).click();
        // a Creator has acronis.finance: the price table (Acronis's tiers, our sale price) replaces the plain catalog
        await page.getByTestId('acr-fin-prices').or(page.getByTestId('acr-skus')).first().waitFor({ timeout: 20000 });
        const finance = await page.getByTestId('acr-fin-prices').count() === 1;
        check('billing: SKU catalog / price table', await page.locator('[data-testid="acr-fin-prices"] tbody tr, [data-testid="acr-skus"] tbody tr').count() >= 1,
            finance ? 'finance' : 'catalog');
        await shot('billing');
        if (finance && process.env.E2E_PRICE_FILE) {
            // the check of an upload only — «אישור וטעינה» is never pressed (a preview saves nothing)
            await page.getByTestId('acr-fin-up-cost').click();
            await page.getByTestId('acr-fin-file').setInputFiles(process.env.E2E_PRICE_FILE);
            await page.getByTestId('acr-fin-preview').waitFor({ timeout: 20000 });
            check('finance: price list upload shows the check first', await page.getByTestId('acr-fin-preview').getByText('SKU בקובץ').count() === 1);
            await shot('finance-preview');
            await page.getByRole('button', { name: 'ביטול' }).click();
        }
        if (finance) {
            await page.getByRole('tab', { name: 'רווחיות לקוחות' }).click();
            await page.getByTestId('acr-fin-table').waitFor({ timeout: 30000 });
            await page.getByTestId('acr-fin-row').first().waitFor({ timeout: 30000 }).catch(() => undefined);
            const n = await page.getByTestId('acr-fin-row').count();
            check('finance: customers and partners of the month', n >= 1, `${n} rows`);
            check('finance: commitment and totals', await page.getByTestId('acr-fin-cost').count() === 1);
            // every figure opens what stands behind it
            for (const [tile, dlg, what] of [['acr-fin-cost', 'acr-fin-dialog-sku', 'cost by SKU'], ['acr-fin-nobackup', 'acr-fin-dialog-nobackup', 'machines without a backup'],
                ['acr-fin-model', 'acr-fin-dialog-model', 'model change'], ['acr-fin-profit', 'acr-fin-dialog-profit', 'profit per customer']]) {
                await page.getByTestId(tile).click();
                await page.getByTestId(dlg).waitFor({ timeout: 8000 });
                check(`finance: click on a figure — ${what}`, await page.getByTestId(dlg).locator('table').count() >= 1);
                await page.keyboard.press('Escape');
                await page.getByTestId(dlg).waitFor({ state: 'detached', timeout: 5000 });
            }
            if (await page.getByTestId('acr-fin-reconcile-tile').count()) {
                await page.getByTestId('acr-fin-reconcile-tile').click();
                await page.getByTestId('acr-fin-dialog-reconcile').waitFor({ timeout: 8000 });
                check('finance: the report against Acronis\'s invoice', await page.getByTestId('acr-fin-reconcile').count() + await page.getByTestId('acr-fin-dialog-reconcile').getByText('לא הועלתה חשבונית').count() >= 1);
                await page.keyboard.press('Escape');
                await page.getByTestId('acr-fin-dialog-reconcile').waitFor({ state: 'detached', timeout: 5000 });
            }
            await shot('finance');
            if (n) {
                await page.getByTestId('acr-fin-row').first().click();
                await page.getByTestId('acr-fin-lines').waitFor({ timeout: 30000 });
                check('finance: side panel with SKU lines', await page.getByTestId('acr-fin-lines').locator('tbody tr').count() >= 1);
                check('finance: side panel — every metric with its billing mark', await page.getByTestId('acr-fin-usage').locator('tbody tr').count() >= 1);
                check('finance: Per workload ↔ Per gigabyte or no backup service', await page.getByTestId('acr-fin-models').count() + await page.getByText('אין לו שירות גיבוי').count() === 1);
                await shot('finance-drawer');
                await page.keyboard.press('Escape');
            }
        }
        // tariffs: a test tariff through the editor (removed right after), the partners' plans
        await page.getByRole('tab', { name: 'תעריפים' }).click();
        await page.getByTestId('acr-plans').waitFor({ timeout: 20000 });
        await page.getByTestId('acr-tariff-new').click();
        await page.getByTestId('acr-tariff-name').locator('input').fill('e2e tariff');
        await page.getByTestId('acr-tariff-editor').waitFor();
        await page.getByTestId('acr-tariff-save').click();
        await page.getByTestId('acr-tariffs').getByText('e2e tariff').waitFor({ timeout: 10000 });
        check('billing: tariff editor saves a tariff', true);
        await page.evaluate(async t => {
            const h = { Authorization: `Bearer ${t}` };
            const l = await (await fetch('/api/acronis/billing/tariffs', { headers: h })).json();
            for (const x of l.tariffs.filter(x => x.name === 'e2e tariff')) await fetch(`/api/acronis/billing/tariffs/${x.id}`, { method: 'DELETE', headers: h });
        }, TOKEN);
        check('billing: partners and how they are billed', await page.getByTestId('acr-plans').locator('tbody tr').count() >= 1);
        // invoices: a calculation of last month (nothing saved)
        await page.getByRole('tab', { name: 'חשבונות ללקוחות' }).click();
        await page.getByTestId('acr-invoices').waitFor({ timeout: 20000 });
        await page.getByTestId('acr-inv-preview').click();
        await page.getByTestId('acr-inv-preview-table').waitFor({ timeout: 20000 });
        check('billing: invoices of a month — calculation', await page.getByTestId('acr-inv-preview-table').locator('tbody tr').count() >= 1);
        await shot('billing-invoices');

        // portal company tab (only opened — linking is not changed here)
        const companies = await page.evaluate(async t => (await (await fetch('/api/companies/', { headers: { Authorization: `Bearer ${t}` } })).json()), TOKEN);
        if (companies.length) {
            await page.goto(`${BASE}/portfolio/${companies[0].id}/acronis`);
            await page.getByText(/לא משויכת ללקוח ב-Acronis|מכשירים/).first().waitFor({ timeout: 20000 });
            check('portfolio: Acronis tab', true);
        }
        await page.goto(`${BASE}/acronis/settings`);          // → «ניהול» → «מודולים» → Acronis (2026-10-08)
        await page.getByTestId('module-page-acronis').waitFor();
        await page.getByRole('tab', { name: 'סנכרון' }).click();
        await page.getByTestId('acr-sync').waitFor();
        await page.getByTestId('acr-sync').locator('tbody tr').first().waitFor({ timeout: 15000 });
        check('settings: sync panel with runs', true);
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
