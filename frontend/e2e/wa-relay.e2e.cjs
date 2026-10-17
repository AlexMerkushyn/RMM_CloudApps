/*
 * End-to-end test of «בוט טכנאים» (pages/WaRelayPage.tsx, components/WaRelay/*, docs/WA_RELAY.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/wa-relay.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Uses only the simulator: the customer is "sim<phone>" and the technician his simulator alias — nothing is sent to
 * WhatsApp, not even to the technician's number. A temporary technician (the signed-in user, a fake number) is added;
 * the technicians and the settings are restored afterwards.
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const PHONE = `05800${String(Date.now()).slice(-5)}`;
const PNG = Buffer.from('89504e470d0a1a0a' + '00'.repeat(64), 'hex');

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/wr-${n}.png`, fullPage: true });
    const api = (method, path, body) => page.evaluate(async ([m, p, b, t]) => {
        const r = await fetch(`/api${p}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, path, body, TOKEN]);
    let original = null, techs = null;
    try {
        await page.goto(`${BASE}/admin/modules/wa_relay`);
        original = (await api('GET', '/wa-relay/settings')).json;
        techs = (await api('GET', '/wa-relay/technicians')).json;
        const me = (await api('GET', '/auth/me')).json;
        const mine = techs.find(t => t.user_id === me.id);
        const list = techs.filter(t => t.user_id !== me.id).map(t => ({ ...t }));
        list.unshift({ user_id: me.id, display_name: 'טכנאי בדיקה', phone: '0590009999', active: true, available: true, order: 0 });
        const saved = await api('PUT', '/wa-relay/technicians', list);
        check('temporary technician saved', saved.status === 200, mine ? 'replaced the signed-in user row' : '');
        const techId = saved.json.find(t => t.user_id === me.id).id;

        // the settings in the modules hub
        await page.reload();
        await page.getByText('הגדרות וטכנאים').first().click().catch(() => undefined);
        await page.getByTestId('wr-section-connection').waitFor({ timeout: 20000 });
        check('settings sections', (await page.locator('[data-testid^="wr-section-"]').count()) === 9);
        check('technician row with the 24-hour window', (await page.getByTestId('wr-tech-row').count()) >= 1);
        check('messages for both sides', await page.getByTestId('wr-msg-menu').count() === 1 && await page.getByTestId('wr-msg-tech_consent').count() === 1);
        await shot('settings');

        // the simulator: a customer and the technician side by side
        await page.goto(`${BASE}/wa-relay/simulator`);
        await page.getByTestId('wr-sim-phone').fill(PHONE);
        await page.getByTestId('wr-sim-tech-select').locator('..').click();
        await page.getByRole('option', { name: 'טכנאי בדיקה' }).click();
        const client = page.getByTestId('wr-sim-client');
        const tech = page.getByTestId('wr-sim-tech');
        await page.getByTestId('wr-sim-client-text').fill('שלום');
        await page.getByTestId('wr-sim-client-send').click();
        await client.getByTestId('wa-btn-שליחת תמונות לטכנאי').last().waitFor({ timeout: 20000 });
        check('service menu as a button', true);
        await client.getByTestId('wa-btn-שליחת תמונות לטכנאי').last().click();
        await client.getByText('1. טכנאי בדיקה').last().waitFor({ timeout: 20000 });
        await client.getByTestId('wa-btn-1').last().click();
        await tech.getByText(/מבקש\/ת לשלוח לך תמונות/).last().waitFor({ timeout: 20000 });
        check('the technician is asked with yes / no buttons', await tech.getByTestId('wa-btn-כן').count() >= 1 && await tech.getByTestId('wa-btn-לא').count() >= 1);
        await client.getByText(/פנינו אל טכנאי בדיקה/).last().waitFor({ timeout: 20000 });
        check('the customer waits', true);
        await tech.getByTestId('wa-btn-כן').last().click();
        await client.getByText(/ממתין\/ה לתמונות שלך/).last().waitFor({ timeout: 20000 });
        check('channel open after «כן»', true);
        await page.getByTestId('wr-sim-client-file').setInputFiles({ name: 'leak.png', mimeType: 'image/png', buffer: PNG });
        await client.getByText(/התמונה התקבלה \(1\/5\)/).waitFor({ timeout: 20000 });
        await client.getByTestId('wa-btn-סיימתי').last().click();
        await tech.getByText(/שלח\/ה 1 תמונות/).last().waitFor({ timeout: 20000 });
        check('the photo reached the technician after «סיימתי»', await client.getByText(/הועברו אל טכנאי בדיקה/).first().waitFor({ timeout: 15000 }).then(() => true, () => false));
        await page.getByTestId('wr-sim-tech-text').fill('אגיע מחר בבוקר');
        await page.getByTestId('wr-sim-tech-send').click();
        await client.getByText('טכנאי בדיקה: אגיע מחר בבוקר').last().waitFor({ timeout: 20000 });
        check('the technician\'s answer reached the customer', true);
        await page.getByTestId('wr-sim-client-text').fill('תודה!');
        await page.getByTestId('wr-sim-client-send').click();
        await tech.getByText(/: תודה!/).last().waitFor({ timeout: 20000 });
        check('the customer\'s message reached the technician at once', true);
        check('the technician\'s number never shown to the customer', !(await client.innerText()).includes('0590009999'));
        await shot('simulator');
        await tech.getByRole('button', { name: 'סגירה' }).click();
        await client.getByText(/השיחה עם טכנאי בדיקה הסתיימה/).last().waitFor({ timeout: 20000 });
        check('the technician closes — the customer is told', true);

        // the journal
        await page.goto(`${BASE}/wa-relay`);
        await page.getByRole('combobox').filter({ hasText: 'פניות אמיתיות' }).click();
        await page.getByRole('option', { name: 'סימולטור' }).click();
        const row = page.locator('.MuiDataGrid-row', { hasText: 'טכנאי בדיקה' });
        await row.first().waitFor({ timeout: 15000 });
        await row.first().click();
        const drawer = page.getByTestId('wr-drawer');
        await drawer.waitFor();
        check('drawer: both sides and the photo', await drawer.getByTestId('wr-msg-client-in').count() >= 3 && await drawer.getByTestId('wr-msg-tech-in').count() >= 2
            && await drawer.getByText('הועבר', { exact: true }).count() >= 1);
        await shot('drawer');
        await drawer.getByRole('button', { name: 'סגירה' }).first().click();

        // a technician without a channel
        await page.goto(`${BASE}/wa-relay/simulator`);
        await page.getByTestId('wr-sim-tech-select').locator('..').click();
        await page.getByRole('option', { name: 'טכנאי בדיקה' }).click();
        await page.getByTestId('wr-sim-tech-text').fill('שלום?');
        await page.getByTestId('wr-sim-tech-send').click();
        await tech.getByText(/אין ערוץ פתוח עם לקוח/).last().waitFor({ timeout: 20000 });
        check('no channel — the message is not passed', true);

        // phone width
        await page.setViewportSize({ width: 390, height: 800 });
        await page.goto(`${BASE}/wa-relay`);
        await page.getByText('ערוצים ויומן').first().waitFor();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', overflow <= 1, String(overflow));
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        await api('POST', '/wa-relay/simulator/reset');
        if (techs) {
            const r = await api('PUT', '/wa-relay/technicians', techs);
            check('technicians restored', r.status === 200);
        }
        if (original) {
            const keep = ['enabled', 'provider', 'meta_phone_number_id', 'meta_waba_id', 'meta_verify_token', 'meta_api_version', 'meta_reuse_ticket_bot',
                'display_phone', 'bot_name', 'alert_emails', 'flow'];
            const r = await api('PUT', '/wa-relay/settings', Object.fromEntries(keep.map(k => [k, original[k]])));
            check('settings restored', r.status === 200);
        }
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
