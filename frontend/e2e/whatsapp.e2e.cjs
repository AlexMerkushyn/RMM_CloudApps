/*
 * End-to-end test of the WhatsApp module (pages/WhatsAppPage.tsx, components/WhatsApp/*, docs/WHATSAPP_MODULE.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/whatsapp.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Uses only the simulator (nothing goes to WhatsApp) and requires Priority in MOCK mode (checked first — the test
 * stops otherwise, so no real ticket is opened). Settings are saved with a changed message and restored afterwards.
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const PHONE = `05000${String(Date.now()).slice(-5)}`;

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/wa-${n}.png`, fullPage: true });
    const api = (method, path, body) => page.evaluate(async ([m, p, b, t]) => {
        const r = await fetch(`/api${p}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, path, body, TOKEN]);
    let original = null;
    try {
        await page.goto(`${BASE}/whatsapp/settings`);
        await page.getByTestId('wa-section-connection').waitFor();
        original = (await api('GET', '/whatsapp/settings')).json;
        if (!original.is_mock_mode) throw new Error('Priority is LIVE — switch the module to MOCK before running this test');
        check('settings sections', (await page.locator('[data-testid^="wa-section-"]').count()) === 10);
        // with the simulator saved there is no webhook URL yet (a real provider saved shows it — the owner's dev may have one)
        check('webhook URL shown for a real provider only after choosing it', original.provider !== 'simulator' || await page.getByTestId('wa-webhook-url').count() === 0, original.provider);
        await page.getByText('Green-API', { exact: true }).click();
        check('Green-API fields + polling mode', await page.getByLabel('idInstance').count() === 1 && await page.getByLabel('קבלת הודעות').count() === 1);
        await page.getByText('סימולטור בלבד').click();
        // edit the welcome message → preview, save
        const row = page.getByTestId('wa-msg-welcome');
        await row.getByRole('button', { name: 'עריכה' }).click();
        const box = row.locator('textarea').first();
        await box.fill('ברוכים הבאים {first_name}! כתבו {finish_word} בסיום.');
        check('live preview with sample values', await row.getByText('ברוכים הבאים דנה! כתבו סיימתי בסיום.').count() === 1);
        // «כפתורים והמתנה»: short timers so the test can see the reminder and the presence question
        check('interaction section with the buttons switch', await page.getByTestId('wa-buttons').count() === 1);
        await page.getByTestId('wa-section-interaction').locator('input[type=number]').first().fill('3');
        await page.getByTestId('wa-presence-seconds').locator('input').fill('15');
        await page.getByTestId('wa-save').click();
        await page.getByText('ההגדרות נשמרו').waitFor();
        check('settings saved', true);
        await shot('settings');

        // simulator: the whole flow
        await page.goto(`${BASE}/whatsapp/simulator`);
        await page.getByTestId('sim-phone').fill(PHONE);
        const say = async t => { await page.getByTestId('sim-text').fill(t); await page.getByTestId('sim-send').click(); await page.waitForTimeout(300); };
        await page.getByRole('button', { name: 'קריאה חדשה' }).click();
        await page.getByText('ברוכים הבאים').waitFor({ timeout: 20000 });
        check('welcome uses the edited text', true);
        await say('המחשב לא נדלק מהבוקר');
        await page.getByTestId('sim-file').setInputFiles({ name: 'screen.png', mimeType: 'image/png', buffer: Buffer.from('89504e470d0a1a0a' + '00'.repeat(64), 'hex') });
        await page.getByText('הקובץ התקבל (1/5).').waitFor({ timeout: 20000 });
        check('file accepted with counter', true);
        // a few seconds of silence → the «סיימתי / ביטול» reminder with buttons at the bottom of the chat
        await page.getByText(/כשסיימתם — לחצו/).waitFor({ timeout: 20000 });
        check('collect reminder with buttons', await page.getByTestId('wa-buttons-row').last().getByTestId('wa-btn-סיימתי').count() === 1);
        await page.getByTestId('wa-btn-סיימתי').last().click();
        await page.getByText(/קריאת שירות מספר SC99999999 נפתחה/).waitFor({ timeout: 30000 });
        const final = await page.getByText(/קריאת שירות מספר SC99999999 נפתחה/).innerText();
        check('success message with portal and the password (log_password on)', final.includes('scall.cloudapps.co.il') && final.includes('Demo-1234'));
        check('Priority steps visible in the chat', await page.getByTestId('wa-sys-priority').count() >= 3);
        await shot('simulator');

        // dashboard + drawer
        await page.goto(`${BASE}/whatsapp`);
        await page.getByText('סימולטור', { exact: true }).first().waitFor();
        await page.getByRole('combobox').filter({ hasText: 'פניות אמיתיות' }).click();
        await page.getByRole('option', { name: 'סימולטור' }).click();
        const r = page.locator('.MuiDataGrid-row', { hasText: PHONE });
        await r.first().waitFor({ timeout: 15000 });
        check('request listed with ticket', (await r.first().innerText()).includes('SC99999999'));
        await r.first().click();
        const drawer = page.getByTestId('wa-drawer');
        await drawer.waitFor();
        const counts = [await drawer.getByText('קריאה נפתחה', { exact: true }).count(), await drawer.getByText('screen.png', { exact: true }).count(),
            await drawer.getByTestId('wa-msg-in').count(), await drawer.getByTestId('wa-msg-out').count()];
        check('drawer: status, files and timeline', counts[0] >= 1 && counts[1] >= 1 && counts[2] >= 3 && counts[3] >= 3, counts.join(','));
        await shot('drawer');
        await drawer.getByRole('button', { name: 'סגירה' }).click();

        // unknown flow: cancel during collecting
        await page.goto(`${BASE}/whatsapp/simulator`);
        await page.getByTestId('sim-phone').fill(PHONE);
        await page.getByRole('button', { name: 'קריאה חדשה' }).click();
        await page.getByText('ברוכים הבאים').last().waitFor({ timeout: 20000 });
        // no answer → «את/ה כאן?» with כן / לא; «לא» = cancel
        await page.getByText(/את\/ה כאן\?/).waitFor({ timeout: 40000 });
        check('presence question with yes/no buttons', await page.getByTestId('wa-btn-כן').count() >= 1 && await page.getByTestId('wa-btn-לא').count() >= 1);
        await page.getByTestId('wa-btn-לא').last().click();
        await page.getByText(/הפנייה בוטלה/).waitFor({ timeout: 20000 });
        check('«לא» cancels the request', true);

        // phone width
        await page.setViewportSize({ width: 390, height: 800 });
        await page.goto(`${BASE}/whatsapp/settings`);
        await page.getByTestId('wa-section-messages').waitFor();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', overflow <= 1, String(overflow));
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        if (original) {
            const keep = ['enabled', 'provider', 'receive_mode', 'meta_phone_number_id', 'meta_waba_id', 'meta_verify_token', 'meta_api_version', 'green_api_url',
                'green_id_instance', 'display_phone', 'bot_name', 'signature', 'signature_enabled', 'priority_source', 'priority_base_url', 'priority_api_user',
                'is_mock_mode', 'alert_emails', 'flow'];
            const r = await api('PUT', '/whatsapp/settings', Object.fromEntries(keep.map(k => [k, original[k]])));
            check('settings restored', r.status === 200);
        }
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
