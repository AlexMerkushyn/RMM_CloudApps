/*
 * End-to-end test of «קריאות שירות» stage 1A (pages/ServiceCallsPage.tsx, components/ServiceCalls/SvcSettings.tsx,
 * docs/service_calls/CONCEPT.md). READ-ONLY: it looks at the queue, a ticket card and the settings tabs, never saves and
 * never presses «סנכרון עכשיו» (Priority is paid per call). Needs the module on and tickets already read (on dev: the
 * Priority test company, «מעקב מתאריך» 2019-01-01).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/service-calls.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 */
const { chromium } = require('playwright-core');
const { signIn } = require('./helpers/session.cjs');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 }, locale: 'he-IL' });
    await signIn(ctx, TOKEN);
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    const writes = [];
    page.on('request', r => { if (r.url().includes('/api/service-calls') && r.method() !== 'GET') writes.push(`${r.method()} ${r.url()}`); });
    const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/svc-${n}.png`, fullPage: true }); };
    const api = async p => page.evaluate(async u => { const r = await fetch(u, { headers: { 'X-Portal-Client': 'web' } }); return { status: r.status, json: r.ok ? await r.json() : null }; }, `${BASE}/api${p}`);
    try {
        await page.goto(`${BASE}/`);
        const ms = await api('/system/modules');
        if (!ms.json || ms.json.service_calls !== true) {
            check('module «קריאות שירות» is on (switch it on to run this test)', false);
            throw new Error('module off');
        }
        // the queue
        await page.goto(`${BASE}/service-calls`);
        await page.getByTestId('svc-page').waitFor();
        await page.locator('.MuiDataGrid-row').first().waitFor({ timeout: 20000 });
        check('menu item «קריאות שירות»', await page.getByRole('link', { name: 'קריאות שירות' }).count() >= 1);
        check('freshness chip', /עודכן מ-Priority|הסנכרון האחרון נכשל/.test(await page.getByTestId('svc-freshness').innerText()));
        const chips = await page.getByTestId('svc-states').innerText();
        check('state chips with counts', /הכול · \d+/.test(chips) && /ממתינה להקצאה · \d+/.test(chips), chips.replace(/\n/g, ' ').slice(0, 120));
        const list = (await api('/service-calls/tickets?page_size=5')).json;
        check('the queue has tickets', list && list.total > 0, String(list && list.total));
        const docno = list.rows[0].docno;
        await page.getByTestId('svc-search').fill(docno);
        await page.waitForTimeout(1200);
        const rows = await page.locator('.MuiDataGrid-row').count();
        check('search by number', rows === 1, `${rows} rows for ${docno}`);
        await shot('queue');
        // the card
        await page.locator('.MuiDataGrid-row').first().click();
        await page.getByTestId('svc-card').waitFor();
        await page.getByTestId('svc-card').getByText('ציר זמן').waitFor();
        const card = await page.getByTestId('svc-card').innerText();
        check('the card: number, Priority status and timeline', card.includes(docno) && card.includes('Priority:') && card.includes('הקריאה נקלטה מ-Priority'), card.slice(0, 120).replace(/\n/g, ' '));
        check('the card is in the address (?t=)', page.url().includes(`t=${docno}`));
        await shot('card');
        await page.getByTestId('svc-card').getByRole('button', { name: 'סגירה' }).click();
        await page.getByTestId('svc-search').fill('');
        // VIP and «סגורות»
        await page.getByText('VIP', { exact: true }).first().click();
        await page.waitForTimeout(1200);
        const vipTotal = (await api('/service-calls/tickets?vip=true')).json.total;
        check('VIP filter', (await page.locator('.MuiDataGrid-row').count()) === Math.min(vipTotal, 50), `vip ${vipTotal}`);
        await page.getByText('VIP', { exact: true }).first().click();
        // «ללא טכנאי»: the bots' «מעבדה» = nobody assigned yet (production survey 2026-11-20)
        await page.getByTestId('svc-no-tech').click();
        await page.waitForTimeout(1200);
        const noTech = (await api('/service-calls/tickets?no_technician=true')).json.total;
        const cells = noTech ? await page.locator('.MuiDataGrid-row [data-field="prio_technician"]').allInnerTexts() : [];
        check('«ללא טכנאי» shows «לא שובץ»', cells.every(t => t === 'לא שובץ'), `${noTech} tickets`);
        await page.getByTestId('svc-no-tech').click();
        await page.getByRole('button', { name: 'סגורות' }).click();
        await page.waitForTimeout(1200);
        check('«סגורות» loads', errors.length === 0);

        // the settings in the modules hub (looked at, never saved)
        await page.goto(`${BASE}/admin/modules/service_calls`);
        await page.getByTestId('svc-sync').waitFor({ timeout: 20000 });
        const from = await page.getByTestId('svc-monitor-from').inputValue();
        check('settings: «מעקב מתאריך» is shown', /^\d{4}-\d{2}-\d{2}$/.test(from), from);
        check('settings: the last read from Priority', (await page.getByTestId('svc-last-sync').innerText()).includes('רשימה מלאה') || (await page.getByTestId('svc-last-sync').innerText()).includes('שינויים'));
        await page.getByRole('tab', { name: 'שעות עבודה' }).click();
        await page.getByTestId('svc-calendar').waitFor();
        check('calendar: seven days', await page.locator('[data-testid^="svc-day-"]').count() === 7);
        await page.getByRole('tab', { name: 'סטטוסים' }).click();
        await page.getByTestId('svc-status-map').waitFor();
        check('status map lists «תחילת טיפול»', (await page.getByTestId('svc-status-map').innerText()).includes('תחילת טיפול'));
        check('rules: VIP by call type and «עוד לא שובץ»', (await page.getByTestId('svc-rules').innerText()).includes('מעבדה'));
        await page.getByRole('tab', { name: 'טכנאים' }).click();
        await page.getByTestId('svc-technicians').waitFor();
        check('technicians: users and the logins seen', (await page.getByTestId('svc-technicians').innerText()).includes('שם המשתמש ב-Priority'));
        await shot('settings');
        check('nothing was written', writes.length === 0, writes.join(' | '));
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
    } catch (e) {
        if (String(e) !== 'Error: module off') check('unexpected error', false, String(e));
        await shot('error');
    } finally {
        await browser.close();
        console.log(`${results.filter(Boolean).length}/${results.length} passed`);
        process.exit(results.every(Boolean) ? 0 : 1);
    }
})();
