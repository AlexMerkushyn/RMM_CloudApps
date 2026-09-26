/*
 * End-to-end test of the diagram module (self-hosted draw.io in a sandboxed iframe).
 *
 * Needs draw.io installed (bash scripts/install_drawio.sh), a running dev frontend and API:
 *   API_TARGET=http://127.0.0.1:8000 PORT=3010 npm run dev
 *   E2E_TOKEN=<JWT of a user with portfolio.diagram write> E2E_COMPANY=<company uuid> \
 *     E2E_BASE=http://127.0.0.1:3010 E2E_API=http://127.0.0.1:8000 node e2e/diagram.e2e.cjs
 * Optional: E2E_CHROME=/usr/bin/google-chrome, E2E_SHOTS=<dir for screenshots>.
 *
 * Creates a temporary diagram "ZZ-E2E diagram", runs the checks, deletes it. Exit code 1 on failure.
 */
const { chromium } = require('playwright-core');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:3010';
const API = process.env.E2E_API || 'http://127.0.0.1:8000';
const TOKEN = process.env.E2E_TOKEN;
const COMPANY = process.env.E2E_COMPANY;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN || !COMPANY) {
    console.error('E2E_TOKEN and E2E_COMPANY are required');
    process.exit(2);
}

const api = async (method, url, body) => {
    const res = await fetch(`${API}/api${url}`, {
        method,
        headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
    });
    return { status: res.status, body: await res.json().catch(() => null) };
};

const results = [];
const check = (name, ok, extra = '') => {
    results.push(ok);
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`);
};

const NAME = 'ZZ-E2E diagram';
const XML = '<mxfile><diagram id="p1" name="עמוד 1"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    + '<object id="s1" label="שרת בדיקה" ip="10.9.9.9" vlan="" description="" device_type="server">'
    + '<mxCell style="shape=mxgraph.networks.server;html=1;verticalLabelPosition=bottom;verticalAlign=top;" vertex="1" parent="1">'
    + '<mxGeometry x="80" y="80" width="45" height="50" as="geometry"/></mxCell></object></root></mxGraphModel></diagram></mxfile>';

const drawioFrame = async (page) => {
    for (let i = 0; i < 60; i++) {
        const f = page.frames().find(fr => fr.url().includes('/drawio/'));
        if (f) {
            await f.waitForSelector('.geDiagramContainer svg', { timeout: 30000 });
            return f;
        }
        await page.waitForTimeout(500);
    }
    throw new Error('draw.io frame did not load');
};

(async () => {
    const created = await api('POST', '/infra-diagrams/', { name: NAME, company_id: COMPANY, xml: XML });
    if (created.status !== 201) {
        console.error('cannot create test diagram', created.status, created.body);
        process.exit(2);
    }
    const id = created.body.id;
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    try {
        const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
        await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
        await page.goto(`${BASE}/portfolio/${COMPANY}/diagram`, { waitUntil: 'networkidle' });
        await page.getByText(NAME, { exact: true }).first().click();
        const frame = await drawioFrame(page);
        await page.waitForTimeout(2500);

        const iframe = await page.$('iframe[sandbox]');
        const sandbox = await iframe.getAttribute('sandbox');
        check('editor is sandboxed without same-origin', !sandbox.includes('allow-same-origin'));
        check('document loaded (Hebrew label)', await frame.evaluate(() => document.querySelector('.geDiagramContainer').innerText.includes('שרת בדיקה')));
        check('Hebrew UI', await frame.evaluate(() => document.documentElement.innerText.includes('קובץ')));
        check('CloudApps MSP library present', await frame.getByText('CloudApps MSP', { exact: true }).count() > 0);
        check('editor cannot read the app token', await frame.evaluate(() => {
            try { return window.localStorage.getItem('token') === null; } catch { return true; }
        }));

        // missing preview is generated on open without a new version
        await page.waitForTimeout(2000);
        let d = await api('GET', `/infra-diagrams/${id}`);
        check('preview generated on open', d.body.has_preview === true && d.body.version === 1, `version ${d.body.version}`);

        // edit -> autosave with base_version
        await frame.click('.geDiagramContainer', { position: { x: 20, y: 20 } });
        await page.keyboard.press('Control+a');
        await page.keyboard.press('ArrowRight');
        await page.waitForTimeout(5000);
        d = await api('GET', `/infra-diagrams/${id}`);
        check('autosave stored a new version', d.body.version === 2, `version ${d.body.version}`);
        check('save state chip shows saved', (await page.locator('.MuiChip-label').allInnerTexts()).includes('נשמר'));
        check('stored XML is readable (uncompressed)', d.body.xml.includes('<mxGraphModel') && d.body.xml.includes('שרת בדיקה'),
            d.body.xml.slice(0, 120));
        const versions = await api('GET', `/infra-diagrams/${id}/versions`);
        check('previous content kept in history', versions.body.length === 1);

        // someone else saves -> our next autosave gets 409 and the conflict dialog
        const other = await api('PUT', `/infra-diagrams/${id}`, { xml: d.body.xml.replace('שרת בדיקה', 'שונה על ידי אחר'), base_version: d.body.version });
        check('concurrent save accepted', other.status === 200);
        await frame.click('.geDiagramContainer', { position: { x: 20, y: 20 } });
        await page.keyboard.press('Control+a');
        await page.keyboard.press('ArrowDown');
        await page.waitForTimeout(5000);
        check('conflict dialog shown', await page.getByText('הדיאגרמה נשמרה בינתיים על ידי משתמש אחר').count() === 1);
        d = await api('GET', `/infra-diagrams/${id}`);
        check('other user\'s version not overwritten', d.body.xml.includes('שונה על ידי אחר') && d.body.version === 3);
        await page.getByRole('button', { name: 'טען את הגרסה העדכנית' }).click();
        await page.waitForTimeout(4000);
        const reloaded = await drawioFrame(page);
        check('reload shows the latest version', await reloaded.evaluate(() => document.querySelector('.geDiagramContainer').innerText.includes('שונה על ידי אחר')));

        // history dialog renders a version read-only
        await page.getByRole('button', { name: 'היסטוריה' }).click();
        await page.waitForTimeout(1500);
        check('history lists versions', await page.locator('[role=dialog] .MuiListItemButton-root').count() >= 1);
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/diagram-e2e.png` });
    } catch (e) {
        check('no exceptions', false, e.message.split('\n')[0]);
    } finally {
        await browser.close();
        await api('DELETE', `/infra-diagrams/${id}`);
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} checks passed`);
    process.exit(failed ? 1 : 0);
})();
