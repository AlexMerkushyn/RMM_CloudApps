/*
 * End-to-end test of «עוזר קולי» (pages/VoiceAiPage.tsx, components/VoiceAi/*, docs/asterisc/VOICE_AI.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1:3010 node e2e/voice-ai.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Switches the MODULE on for the run (and back to what it was); never switches the assistant on, never saves settings, never creates a token,
 * never calls Claude or a speech provider (the simulator is only started — the greeting comes from the portal's own texts), never downloads / removes
 * a local model and never records or uploads a recording (it only checks the controls are there).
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
    const api = page.request;
    const headers = { Authorization: `Bearer ${TOKEN}` };
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/voice-ai-${n}.png` });
    const was = (await (await api.get(`${BASE}/api/system/modules`, { headers })).json()).voice_ai === true;
    await api.patch(`${BASE}/api/system/modules/voice_ai`, { headers, data: { enabled: true } });
    try {
        // «עוזר קולי» is a tab of «טלפוניה», not a menu item; the old address redirects (links from the bell and mails)
        await page.goto(`${BASE}/voice-ai?tab=calls`);
        await page.getByTestId('va-panel').waitFor({ timeout: 30000 });
        const u = new URL(page.url());
        check('old address goes to the «טלפוניה» tab', u.pathname === '/telephony' && u.searchParams.get('tab') === 'voice' && u.searchParams.get('va') === 'calls', page.url());
        check('tab in «טלפוניה», no menu item', await page.getByTestId('tp-tab-voice').getAttribute('aria-selected') === 'true'
            && await page.getByRole('link', { name: 'עוזר קולי' }).count() === 0 && await page.getByRole('link', { name: 'טלפוניה' }).count() >= 1);
        const sw = page.getByTestId('va-switch');
        await sw.waitFor();
        const st = await (await api.get(`${BASE}/api/voice-ai/status`, { headers })).json();
        const ready = st.readiness.every(r => r.ok);
        check('switch shows the state', (await sw.isChecked()) === st.enabled, st.enabled ? 'on' : 'off');
        if (!ready && !st.enabled) check('switch locked while something is missing', await sw.isDisabled() && await page.getByText('עוד לא אפשר להפעיל').count() === 1);
        check('dry-run warning', !st.dry_run || await page.getByTestId('va-dry-run').count() === 1);
        await shot('page');
        await page.getByTestId('va-tab-calls').click();
        await page.getByPlaceholder('מספר, שם, חברה, קריאה…').waitFor();
        check('calls tab', await page.getByRole('columnheader', { name: 'קריאה' }).count() === 1);
        await page.getByTestId('va-tab-sim').click();
        await page.getByTestId('va-sim-start').click();
        await page.getByTestId('va-sim-lines').waitFor();
        check('simulator greeting from the portal texts', (await page.getByTestId('va-sim-lines').innerText()).includes('קומפיוסנטר'));
        await page.getByTestId('va-sim-D').click();
        await page.getByTestId('va-sim-start').click();
        const afterBeep = await page.getByTestId('va-sim-lines').getByText('אחרי הצליל', { exact: false }).waitFor({ timeout: 10000 }).then(() => true, () => false);
        check('simulator D asks for the message after the beep', afterBeep);
        await page.getByTestId('va-tab-test').click();
        await page.getByTestId('va-say').waitFor();
        check('voice test', await page.getByTestId('va-stt-go').count() === 1 && await page.getByTestId('va-rec').count() === 1);
        check('voice test offers our own server', await page.getByText('השרת שלנו — Zipformer', { exact: false }).first().waitFor({ timeout: 10000 }).then(() => true, () => false));   // the list arrives after the tab renders
        await shot('test');
        // settings in «מודולים ואינטגרציות»
        await page.goto(`${BASE}/admin/modules/voice_ai`);
        await page.getByTestId('module-settings').waitFor({ timeout: 30000 });
        for (const [tab, testid] of [['אופן ושעות', 'va-settings-mode'], ['קול ובינה מלאכותית', 'va-settings-voice'], ['תסריט וטקסטים', 'va-settings-script'],
            ['קריאות והתראות', 'va-settings-tickets'], ['חיבור למרכזייה', 'va-settings-pbx']]) {
            await page.getByRole('tab', { name: tab }).click();
            await page.getByTestId(testid).waitFor({ timeout: 15000 });
            check(`settings tab «${tab}»`, true);
        }
        // «תסריט וטקסטים»: the dialog's steps and the texts filter (nothing is saved)
        await page.getByRole('tab', { name: 'תסריט וטקסטים' }).click();
        await page.getByTestId('va-steps').waitFor({ timeout: 15000 });
        check('steps: every built-in step, «problem» locked', (await Promise.all(['identity', 'problem', 'callback', 'email', 'summary']
            .map(k => page.getByTestId(`va-step-${k}`).count()))).every(n => n === 1) && await page.getByTestId('va-step-on-problem').isDisabled());
        const ownBefore = await page.locator('[data-testid^="va-step-c_"]').count();
        await page.getByTestId('va-step-add').click();
        const ownRow = page.locator('[data-testid^="va-step-ask-c_"]').last();
        await ownRow.fill('מה מספר ה-AnyDesk?');
        check('steps: an own question added (not saved)', await page.locator('[data-testid^="va-step-c_"]').count() > ownBefore
            && await page.getByText('שאלה שלכם').count() >= 1);
        const all = await page.locator('[data-testid^="va-text-row-"]').count();
        await page.getByTestId('va-texts-mode-D').click();
        const onlyD = await page.locator('[data-testid^="va-text-row-"]').count();
        check('texts filter: D shows the voice-message texts only', onlyD < all && await page.getByTestId('va-text-row-d_prompt').count() === 1
            && await page.getByTestId('va-text-row-ask_known').count() === 0, `${onlyD}/${all}`);
        await page.getByTestId('va-texts-mode-C').click();
        check('texts filter: C hides the D texts', await page.getByTestId('va-text-row-d_prompt').count() === 0 && await page.getByTestId('va-text-row-closing').count() === 1);
        await page.getByTestId('va-texts-search').fill('הצליל');
        await page.getByRole('button', { name: 'הכול' }).click();
        check('texts search', await page.getByTestId('va-text-row-d_prompt').count() === 1 && await page.locator('[data-testid^="va-text-row-"]').count() < all);
        await page.getByTestId('va-texts-search').fill('');
        await page.locator('[data-testid^="va-step-del-c_"]').last().click();
        check('steps: an own question removed', await page.locator('[data-testid^="va-step-c_"]').count() === ownBefore);
        await page.getByRole('tab', { name: 'חיבור למרכזייה' }).click();
        await page.getByTestId('va-settings-pbx').waitFor({ timeout: 15000 });
        check('dialplan task with the fallback', (await page.getByTestId('va-dialplan').innerText()).includes('compu-voice-ai') && (await page.getByTestId('va-dialplan').innerText()).includes('VAI_BACK'));
        check('service state shown', await page.getByTestId('va-service-ok').or(page.getByTestId('va-service-down')).count() === 1);
        await page.getByRole('tab', { name: 'קול ובינה מלאכותית' }).click();
        check('keys are write-only', await page.getByTestId('va-secret-anthropic').getAttribute('type') === 'password');
        const vs = await (await api.get(`${BASE}/api/voice-ai/settings`, { headers })).json();
        if (vs.secrets.anthropic) {
            await page.getByTestId('va-spend').waitFor({ timeout: 15000 });
            const chip = await page.getByTestId('va-credit').innerText();
            check('Claude credit state next to the key', { ok: 'יש קרדיט', empty: 'אין קרדיט בחשבון', unknown: 'קרדיט: לא נבדק' }[vs.credit.state] === chip, chip);
            check('Claude spend: today / month / 30 days', await page.getByTestId('va-spend').getByRole('row').count() === 4);
            await shot('credit');
        }
        await page.getByTestId('va-local').waitFor({ timeout: 15000 });
        const local = await (await api.get(`${BASE}/api/voice-ai/local`, { headers })).json();
        check('our own server: every model listed', (await Promise.all(local.packs.map(p => page.getByTestId(`va-pack-${p.key}`).count()))).every(n => n === 1));
        const instRow = local.packs.find(p => p.installed);
        check('our own server: state shown', !instRow || await page.getByTestId(`va-pack-${instRow.key}`).getByText('מותקן').count() === 1);
        check('recordings provider select', await page.getByTestId('va-stt-long').count() === 1);
        // Vapi as the live-dialog engine (not saved) and the cost table
        await page.getByTestId('va-engine').click();
        await page.getByRole('option', { name: 'Vapi.ai' }).click();
        check('Vapi engine: its transcriber / voice settings', await page.getByTestId('va-vapi-transcriber').count() === 1);
        await page.getByTestId('va-vapi-model').click();
        check('Vapi engine: models besides Claude', await page.getByRole('option', { name: /OpenAI GPT-4\.1 mini/ }).count() === 1
            && await page.getByRole('option', { name: /Gemini/ }).count() === 1);
        await page.keyboard.press('Escape');
        check('Vapi engine: voice speed / pauses / interruptions', (await Promise.all(['speed', 'wait_s', 'end_pause_s', 'interrupt_words', 'temperature']
            .map(k => page.getByTestId(`va-vapi-${k}`).count()))).every(n => n === 1));
        await page.getByTestId('va-vapi-voice').click();
        await page.getByRole('option', { name: /ElevenLabs/ }).click();
        await page.getByTestId('va-vapi-voice-id').click();
        check('Vapi engine: ElevenLabs preset voices and an own ID', await page.getByRole('option', { name: 'Sarah — אישה' }).count() === 1
            && await page.getByRole('option', { name: /מזהה אחר/ }).count() === 1);
        await page.keyboard.press('Escape');
        check('Vapi engine: ElevenLabs stability shown', await page.getByTestId('va-vapi-stability').count() === 1);
        await page.getByTestId('va-engine').click();
        await page.getByRole('option', { name: /הפורטל/ }).click();
        await page.getByTestId('va-costs').waitFor({ timeout: 15000 });
        check('costs: current settings and every option', await page.getByTestId('va-cost-current').count() === 1 && await page.getByTestId('va-cost-cheapest').count() === 1);
        await page.getByTestId('va-costs-mode').click();
        await page.getByRole('option', { name: /C — שיחה חיה/ }).click();
        check('costs: Vapi priced for a live dialog (C)', await page.getByTestId('va-cost-vapi_sonnet').waitFor({ timeout: 5000 }).then(() => true, () => false));
        const before = await page.getByTestId('va-cost-azure_sonnet').locator('td').last().innerText();
        await page.getByTestId('va-costs-calls').fill('1000');
        await page.waitForTimeout(1200);
        const after = await page.getByTestId('va-cost-azure_sonnet').locator('td').last().innerText();
        check('costs: the month follows the number of calls', before !== after && /\$/.test(after), `${before} → ${after}`);
        await shot('costs');
        await page.getByTestId('va-stt-provider').click();
        check('Whisper only for recordings (not in the live list)', await page.getByRole('option', { name: /Zipformer/ }).count() === 1 && await page.getByRole('option', { name: /Whisper/ }).count() === 0);
        await page.keyboard.press('Escape');
        await shot('local');
        await page.getByRole('tab', { name: 'תסריט וטקסטים' }).click();
        check('every text editable', await page.locator('[data-testid^="va-text-"]').count() >= 10);
        await page.getByTestId('va-prompt-intro').waitFor({ timeout: 15000 });
        check('fixed texts can be recorded', await page.getByTestId('va-prompt-rec-intro').count() === 1 && await page.getByTestId('va-prompt-ask_known').count() === 0);
        await shot('settings');
        // where a call goes: Priority or e-mail (not saved — the page is reloaded below / nothing is stored)
        await page.getByRole('tab', { name: 'קריאות והתראות' }).click();
        await page.getByTestId('va-target').click();
        await page.getByRole('option', { name: /לשלוח מייל במקום קריאה/ }).click();
        await page.getByTestId('va-email-to').waitFor({ timeout: 10000 });
        check('e-mail instead of a ticket: address field, Priority section hidden', await page.getByText('פתיחת קריאה ב-Priority').count() === 0);
        await page.getByTestId('va-email-to').fill('desk@example.com, ');
        check('address list keeps the comma while typing', (await page.getByTestId('va-email-to').inputValue()) === 'desk@example.com, ');
        await shot('tickets-email');
        await page.getByTestId('va-target').click();
        await page.getByRole('option', { name: /לפתוח קריאה ב-Priority/ }).click();
        await page.getByTestId('va-unknown').click();
        check('unknown caller can go by e-mail', await page.getByRole('option', { name: /לשלוח מייל עם פרטי השיחה/ }).count() === 1);
        await page.keyboard.press('Escape');
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('run', false, String(e).slice(0, 300));
    } finally {
        if (!was) await api.patch(`${BASE}/api/system/modules/voice_ai`, { headers, data: { enabled: false } });
        await browser.close();
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} PASS`);
    process.exit(failed ? 1 : 0);
})();
