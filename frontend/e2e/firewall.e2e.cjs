/*
 * End-to-end test of the firewalls module (pages/FirewallPage.tsx, components/Firewall/*, docs/FIREWALL.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/firewall.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * A temporary company «e2e-fw-…»; the test plays the FortiGate (pushes a status and two configurations to the public
 * endpoint with the company token). The company and its data are deleted at the end.
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const { execFileSync } = require('child_process');
const path = require('path');
const BACKEND = path.resolve(__dirname, '../../backend');
// the test FortiGate only: «silent for two days» (to see «לא מדווח» → why) and, at the end, its refused-push rows
const PY = `
import asyncio, sys
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, update
from app.db.session import AsyncSessionLocal
from app.models.firewall import FwDevice, FwPushReject
async def main(cmd, serial):
    assert serial.startswith('FGTE2E')
    async with AsyncSessionLocal() as db:
        if cmd == 'silent':
            old = datetime.now(timezone.utc) - timedelta(days=2)
            await db.execute(update(FwDevice).where(FwDevice.serial == serial).values(last_status_at=old, last_config_at=old, last_event_at=None))
        else:
            await db.execute(delete(FwPushReject).where(FwPushReject.serial == serial))
        await db.commit()
asyncio.run(main(sys.argv[1], sys.argv[2]))
`;
const helper = cmd => execFileSync(path.join(BACKEND, 'venv/bin/python'), ['-c', PY, cmd, SERIAL], { cwd: BACKEND, env: { ...process.env, PYTHONPATH: BACKEND }, stdio: 'pipe' });
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const H = { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' };
const call = async (method, path, body) => {
    const r = await fetch(`${BASE}/api${path}`, { method, headers: H, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, json: await r.json().catch(() => null) };
};
const SERIAL = `FGTE2E${String(Date.now()).slice(-8)}`;
const STATUS = `FGT # get system status\nVersion: FortiGate-60F v7.2.8,build1639,240313 (GA.M)\nSerial-Number: ${SERIAL}\nHostname: E2E-FW\nCurrent HA mode: standalone\n\n`
    + 'FGT # get system performance status\nCPU states: 3% user 1% system 0% nice 96% idle\nMemory: 1983444k total, 1024484k used (51.6%), 1k free\nAverage sessions: 107 sessions in 1 minute\nUptime: 23 days,  2 hours,  31 minutes\n\n'
    + "FGT # get vpn ipsec tunnel summary\n'HQ' 82.80.1.1:0  selectors(total,up): 1/1  rx(pkt,err): 1/0  tx(pkt,err): 1/0\n'Branch' 31.1.1.1:0  selectors(total,up): 1/0  rx(pkt,err): 0/0  tx(pkt,err): 0/0\n\n"
    + 'FGT # diagnose autoupdate versions\nAV Engine\n---------\nVersion: 7.00025 signed\nContract Expiry Date: Thu Jan 15 2026\n';
const CONFIG = n => `FGT # get system status\nSerial-Number: ${SERIAL}\n\nFGT # show\n#config-version=FGT60F-7.2.8-FW-build1639:opmode=0\nconfig system interface\n    edit "wan1"\n        set role wan\n        set allowaccess ping https ssh\n    next\nend\nconfig firewall address\n    edit "a${n}"\n    next\nend\n`;

(async () => {
    const name = `e2e-fw-${Date.now()}`;
    const company = (await call('POST', '/companies/', { name, slug: name })).json;
    if (!company?.id) { console.error('cannot create the company'); process.exit(2); }
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/fw-${n}.png`, fullPage: true });
    try {
        // connect in the UI: the token + the FortiOS block (shown once)
        await page.goto(`${BASE}/firewall/companies/${company.id}`);
        await page.getByTestId('fw-setup').click();
        await page.getByTestId('fw-create-token').click();
        const cli = await page.getByTestId('fw-cli').innerText({ timeout: 15000 });
        const tok = (cli.match(/cloudapps-token: (\S+)/) || [])[1];
        check('the FortiOS block with the token', !!tok && cli.includes('config system automation-stitch') && cli.includes('/push/status"') && !cli.includes('?'));
        await shot('setup');
        await page.keyboard.press('Escape');
        // play the FortiGate
        const push = (kind, body, q = '') => fetch(`${BASE}/api/integrations/fortigate/push?kind=${kind}${q}`, { method: 'POST', body: `cloudapps-token: ${tok}\n${body}` }).then(r => r.json());
        const s = await push('status', STATUS);
        await push('status', `FGT # diagnose test application forticldd 14\nSerial-Number: ${SERIAL}\n  FGT60F-v7.6.7-build3704 Mature upgrade\n  v7.4.13 build2950 (M) upgrade\n`);
        const c1 = await push('config', CONFIG(1), '&trigger=schedule');
        const c2 = await push('config', CONFIG(2), '&trigger=change');
        check('pushes accepted', s.serial === SERIAL && c1.changed && c2.changed, JSON.stringify([s.result, c1.result]));
        await page.reload();
        await page.getByTestId('fw-device-card').first().waitFor({ timeout: 15000 });
        check('the device card: model, version, VPN down', (await page.getByTestId('fw-device-card').first().innerText()).includes('v7.2.8')
            && await page.getByText('1 VPN למטה').count() >= 1);
        await page.getByTestId('fw-device').getByText('רישיונות FortiGuard').waitFor();
        check('overview: licences grouped by date, firmware state', await page.getByTestId('fw-licenses').getByText(/שירותי FortiGuard/).count() >= 1
            && await page.getByTestId('fw-firmware').count() === 1);
        await page.getByTestId('fw-tab-vulns').click();
        check('firmware vulnerabilities tab', await page.getByTestId('fw-vulns').count() + await page.getByText('אין פגיעויות ידועות לגרסה הזו').count() >= 1);
        await page.getByTestId('fw-tab-updates').click();
        await page.getByTestId('fw-updates').waitFor();
        check('firmware updates tab: what FortiGuard offers the device', await page.getByTestId('fw-offered').getByText('7.6.7 b3704 M').count() === 1);
        await page.getByRole('tab', { name: 'סקירה' }).click();
        await page.getByRole('tab', { name: /בדיקות אבטחה/ }).click();
        check('security checks of the configuration', await page.getByTestId('fw-checks').getByText(/ניהול פתוח מהאינטרנט בממשק wan1/).count() === 1);
        await page.getByRole('tab', { name: 'גיבויי תצורה' }).click();
        await page.getByTestId('fw-backups').locator('tbody tr').nth(1).waitFor();
        await page.getByTestId('fw-backups').locator('tbody tr input[type=checkbox]').nth(0).check();
        await page.getByTestId('fw-backups').locator('tbody tr input[type=checkbox]').nth(1).check();
        await page.getByTestId('fw-diff').click();
        const diffOk = await page.getByRole('dialog').getByText(/edit "a2"/).first().waitFor({ timeout: 10000 }).then(() => true, () => false);
        check('compare two backups', diffOk);
        await shot('diff');
        await page.keyboard.press('Escape');
        await page.getByTestId('fw-pushes-btn').click();
        await page.getByTestId('fw-pushes').getByText('status').first().waitFor();
        check('what arrived (push log)', await page.getByTestId('fw-pushes').getByText(/גיבוי חדש נשמר/).count() >= 2);
        await page.keyboard.press('Escape');
        // one more FortiGate of the company, multi-VDOM: its own token, the block wrapped in «config global»; the first one keeps working
        await page.getByTestId('fw-add-link').click();
        await page.getByLabel('שם לזיהוי (למשל «סניף חיפה» או «DC»)').fill('DC e2e');
        await page.getByTestId('fw-vdom-mode').check();
        await page.getByTestId('fw-vdoms').fill('root, Shas_VL200');
        await page.getByTestId('fw-create-token').click();
        const cli2 = await page.getByTestId('fw-cli').innerText({ timeout: 15000 });
        const tok2 = (cli2.match(/cloudapps-token: (\S+)/) || [])[1];
        check('one more FortiGate: multi-VDOM block with its own token', cli2.trim().startsWith('config global') && cli2.includes('edit Shas_VL200') && !!tok2 && tok2 !== tok);
        await page.keyboard.press('Escape');
        const again = await push('status', STATUS);
        check('the first FortiGate still reports with its token', again.serial === SERIAL, JSON.stringify(again));
        await page.reload();
        await page.getByTestId('fw-pending-card').first().waitFor({ timeout: 15000 });
        check('a connection without a report yet is a card of its own', await page.getByTestId('fw-pending-card').getByText('DC e2e').count() === 1);
        // the team's own name for a FortiGate (owner 2026-10-27): shown instead of the reported hostname, kept, and removable
        await page.getByTestId('fw-device-card').first().click();
        await page.getByTestId('fw-rename').click();
        await page.getByTestId('fw-rename-input').fill('Main FW e2e');
        await page.getByTestId('fw-rename-save').click();
        await page.getByTestId('fw-device-name').getByText('Main FW e2e').waitFor({ timeout: 10000 });
        check('rename: the device shows the team\'s name, the reported one stays beside it', await page.getByTestId('fw-device-card').first().getByText('Main FW e2e').count() === 1
            && await page.getByText(/מדווח כ-/).count() >= 1);
        // «טוקן» on the FortiGate's card: which connection, the hint; a new one only after the warning is confirmed
        await page.getByTestId('fw-device-card').first().getByTestId('fw-token-btn').click();
        const td = page.getByTestId('fw-token-dialog');
        check('the token window: the main connection and the hint', await td.getByText('החיבור הראשי של החברה').count() === 1
            && (await td.getByTestId('fw-token-hint').innerText()).startsWith(tok.slice(0, 8)));
        // the commands of the window (owner 2026-10-27): the test of each report and the removal, always available
        await td.getByTestId('fw-token-commands').waitFor({ timeout: 10000 });
        check('the token window: copyable test commands (daily, change) and the removal block',
            (await td.getByTestId('fw-cmd-daily').innerText()).trim() === 'diagnose automation test cloudapps-daily'
            && (await td.getByTestId('fw-cmd-change').innerText()).trim() === 'diagnose automation test cloudapps-change'
            && (await td.getByTestId('fw-cmd-removal').innerText()).includes('delete "cloudapps-daily"'));
        await page.getByTestId('fw-token-new').click();
        await page.getByTestId('fw-replace-warning').waitFor();
        const disabled = await page.getByTestId('fw-create-token').isDisabled();
        await page.getByTestId('fw-replace-ok').check();
        check('a new token warns that the old one stops — and waits for «הבנתי»', disabled && await page.getByTestId('fw-create-token').isEnabled()
            && await page.getByTestId('fw-replace-warning').getByText(/Main FW e2e/).count() >= 1);   // the warning names the FortiGate by the team's name
        await page.getByTestId('fw-create-token').click();
        await page.getByTestId('fw-cli').waitFor({ timeout: 15000 });
        await page.keyboard.press('Escape');
        const old = await fetch(`${BASE}/api/integrations/fortigate/push?kind=status`, { method: 'POST', body: `cloudapps-token: ${tok}\n${STATUS}` });
        check('the old token is refused («invalid token», nothing more)', old.status === 401 && (await old.json()).detail === 'invalid token');
        // silent for two days → «לא מדווח» → why: the old token, refused
        helper('silent');
        await page.reload();
        await page.getByTestId('fw-why').click();
        await page.getByTestId('fw-reason').first().waitFor({ timeout: 15000 });
        const why = await page.getByTestId('fw-diagnosis').innerText();
        check('«לא מדווח» says why: a replaced token, refused, with its start', why.includes('ה-FortiGate שולח עם טוקן ישן או לא נכון') && why.includes(tok.slice(0, 8)), why.slice(0, 200));
        await shot('why');
        await page.keyboard.press('Escape');
        // the settings: the SFTP receiver (off) and the guide
        await page.goto(`${BASE}/admin/modules/firewall`);
        await page.getByText('הגדרות, גיבוי והסבר').first().click().catch(() => undefined);
        await page.getByTestId('fw-settings').waitFor({ timeout: 15000 });
        check('settings: SFTP receiver and the guide', await page.getByTestId('fw-sftp-port').count() === 1
            && await page.getByText('הפעלת גיבוי מלא ב-SFTP — שלב אחר שלב').count() === 1 && await page.getByText('איך המודול עובד').count() === 1);
        check('settings: e-mail alerts and PSIRT', await page.getByTestId('fw-alerts').count() === 1 && await page.getByText('קושחה ופגיעויות').count() >= 1);
        await shot('settings');
        await page.goto(`${BASE}/firewall/advisories`);
        await page.getByTestId('fw-advisories').waitFor({ timeout: 15000 });
        check('FortiOS advisories tab', true);
        // the module list and «תיק לקוח»
        await page.goto(`${BASE}/firewall`);
        await page.locator('.MuiDataGrid-row', { hasText: 'E2E-FW' }).waitFor({ timeout: 15000 });
        check('all firewalls list', true);
        await page.goto(`${BASE}/portfolio/${company.id}/firewall`);
        await page.getByTestId('fw-company').waitFor({ timeout: 15000 });
        check('portfolio tab', await page.getByTestId('fw-device-card').count() === 1);
        await page.setViewportSize({ width: 390, height: 800 });
        await page.goto(`${BASE}/firewall`);
        await page.getByText('פיירוולים').first().waitFor();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', overflow <= 1, String(overflow));
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        await call('DELETE', `/companies/${company.id}`);
        try { helper('clean'); } catch (e) { check('cleanup of the refused pushes', false, String(e).slice(0, 200)); }
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
