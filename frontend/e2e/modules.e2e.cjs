/*
 * End-to-end test of «ניהול» → «מודולים ואינטגרציות» (components/Modules/*, docs/MODULES_HUB.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/modules.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Changes no settings. The only switch it touches is «פתיחת קריאה» (no wizard): it is flipped and put back as it was.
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
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL', ignoreHTTPSErrors: true });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await require('./helpers/session.cjs').signIn(page, TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/modules-${n}.png`, fullPage: true });
    const api = async (method, path, body) => page.evaluate(async ([m, p, b, t]) => {
        const r = await fetch(`/api${p}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, path, body, TOKEN]);
    let ticketWas = null;
    try {
        await page.goto(`${BASE}/admin/modules`);
        await page.getByTestId('module-card-m365').waitFor({ timeout: 20000 });
        await page.locator('[data-testid^="module-card-"] [data-testid^="state-"]').first().waitFor({ timeout: 20000 });
        const cards = await page.locator('[data-testid^="module-card-"]').count();
        check('hub: every module is a card', cards === 19, String(cards));   // = MODULES in components/Modules/catalog.tsx
        check('hub: three groups', await page.getByText('ענן, גיבוי ותשתית').count() === 1 && await page.getByText('כלי עבודה בפורטל').count() === 1);
        check('hub: shared connections first, without a switch', await page.getByText('חיבורים משותפים', { exact: true }).count() === 1
            && await page.getByTestId('module-switch-priority').count() === 0);
        await page.getByTestId('module-settings-priority').click();
        await page.getByTestId('priority-connection').waitFor();
        // Mail2Priority, WhatsApp, the employees sync, «קריאות שירות» and «עוזר קולי» (2026-11-22), each with its API calls
        check('Priority connection: one page, used by five modules', await page.getByTestId('priority-connection').getByText('למודול').count() === 5);
        check('Priority connection: API calls per module', await page.getByTestId('priority-calls-service_calls').count() === 1
            && /קריאות API היום/.test(await page.getByTestId('priority-calls-total').innerText().catch(() => '')));
        await page.goto(`${BASE}/admin/modules`);
        await page.getByTestId('module-card-m365').waitFor();
        await page.locator('[data-testid^="module-card-"] [data-testid^="state-"]').first().waitFor({ timeout: 20000 });
        const states = await page.locator('[data-testid^="module-card-"] [data-testid^="state-"]').count();
        check('hub: every card has a state', states === cards, `${states}/${cards}`);
        await shot('hub');

        // search and filters
        await page.getByTestId('modules-search').fill('גיבוי');
        check('search: finds by what the module does', await page.getByTestId('module-card-acronis').count() === 1 && await page.getByTestId('module-card-whatsapp').count() === 0);
        await page.getByTestId('modules-search').fill('');
        const status = (await api('GET', '/system/modules/status')).json;
        const off = Object.values(status.modules).filter(m => !m.enabled).length;
        await page.getByTestId('modules-filter-off').click();
        check('filter: only switched-off modules', await page.locator('[data-testid^="module-card-"]').count() === off, String(off));
        await page.getByTestId('modules-filter-all').click();

        // the module page: state, settings moved here
        await page.getByTestId('module-settings-m365').click();
        await page.getByTestId('module-page-m365').waitFor();
        await page.getByTestId('m365-settings').waitFor({ timeout: 15000 });
        check('module page: M365 settings form lives here', true);
        await page.getByTestId('module-wizard-open').click();
        await page.getByTestId('module-wizard').waitFor();
        check('wizard: starts with «what it is and what you need»', await page.getByTestId('module-wizard').getByText('מה להכין מראש').count() === 1);
        await page.getByTestId('wizard-next').click();
        await page.getByTestId('wiz-m365-redirect').waitFor();
        check('wizard: the redirect URI to copy', /\/m365\/consent$/.test(await page.getByTestId('wiz-m365-redirect').innerText()));
        await shot('wizard');
        for (let i = 0; i < 4; i++) await page.getByTestId('wizard-next').click();
        await page.getByTestId('wizard-check').waitFor();
        await page.getByTestId('wizard-check').getByText('ההגדרה הושלמה', { exact: false }).waitFor({ timeout: 10000 });
        check('wizard: the check step reads the live state', true);
        await page.getByTestId('wizard-close').click();
        await page.getByTestId('module-back').click();
        await page.getByTestId('modules-hub').waitFor();

        // the old places lead to the hub
        for (const [from, to] of [['/m365/settings', '/admin/modules/m365'], ['/acronis/settings', '/admin/modules/acronis'],
            ['/whatsapp/settings', '/admin/modules/whatsapp'], ['/mail2priority/settings', '/admin/modules/mail2priority'], ['/admin/priority-sync', '/admin/modules/priority_sync']]) {
            await page.goto(`${BASE}${from}`);
            await page.waitForURL(`**${to}`, { timeout: 15000 }).catch(() => undefined);
            check(`redirect ${from}`, page.url().endsWith(to), page.url());
        }
        await page.goto(`${BASE}/domains`);
        await page.getByTestId('module-settings-link').waitFor();
        check('domains: one «הגדרות» link instead of three dialogs', await page.getByRole('button', { name: 'אינטגרציות' }).count() === 0);

        // a switch without a wizard: «ספריית מסמכים» flipped and put back («פתיחת קריאה», the old example, was removed 2026-11-20)
        ticketWas = status.modules.documents.enabled;
        await page.goto(`${BASE}/admin/modules`);
        await page.getByTestId('module-switch-documents').waitFor();
        await page.getByTestId('module-switch-documents').locator('input').click();
        if (ticketWas) {
            await page.getByTestId('module-off-dialog').waitFor();
            check('switching off asks and says what happens', await page.getByTestId('module-off-dialog').locator('li').count() >= 1);
            await page.getByTestId('module-off-confirm').click();
        }
        await page.waitForTimeout(1500);
        const after = (await api('GET', '/system/modules/status')).json.modules.documents.enabled;
        check('the switch changed the module', after === !ticketWas);
        if (!ticketWas) {     // put it back: through the dialog
            await page.getByTestId('module-switch-documents').locator('input').click();
            await page.getByTestId('module-off-dialog').waitFor();
            check('switching off asks and says what happens', await page.getByTestId('module-off-dialog').locator('li').count() >= 1);
            await page.getByTestId('module-off-confirm').click();
            await page.waitForTimeout(1500);
        } else {              // put it back on: a module without a wizard turns on with one click
            await page.getByTestId('module-switch-documents').locator('input').click();
            await page.waitForTimeout(1500);
        }
        check('the switch is back as it was', (await api('GET', '/system/modules/status')).json.modules.documents.enabled === ticketWas);
        // «גישה מרחוק»: the diagram editor through Cloudflare — on the module page itself, with its live state (owner 2026-10-22)
        await page.goto(`${BASE}/admin/security/remote`);
        await page.getByTestId('ra-editor-panel').first().waitFor({ timeout: 30000 });
        const panel = await page.getByTestId('ra-editor-panel').first().innerText();
        check('remote access: «עורך הדיאגרמות דרך Cloudflare» with its state', panel.includes('עורך הדיאגרמות דרך Cloudflare')
            && (panel.includes('תקין') || panel.includes('נפתח לבן') || panel.includes('לא נדרש')), panel.slice(0, 120));
        // «מעקב דומיינים» → «הוספה מדפי הבית» (owner 2026-10-22): the switch and the exclusions with the defaults — looked at, never saved
        await page.goto(`${BASE}/admin/modules/domain_tracking`);
        await page.getByRole('tab', { name: 'דואר והתראות' }).first().click();
        await page.getByTestId('dom-auto-tab').click();
        const ex = await page.getByTestId('dom-auto-exclude').inputValue();
        check('domains: «הוספה מדפי הבית» — the switch and the exclusions', await page.getByTestId('dom-auto-add').count() === 1
            && ['onmicrosoft.com', '.local'].every(x => ex.split('\n').includes(x)), ex.replace(/\n/g, ' '));
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e));
        await shot('error');
    } finally {
        if (ticketWas !== null) await api('PATCH', '/system/modules/documents', { enabled: ticketWas }).catch(() => undefined);
        await browser.close();
        console.log(`${results.filter(Boolean).length}/${results.length} passed`);
        process.exit(results.every(Boolean) ? 0 : 1);
    }
})();
