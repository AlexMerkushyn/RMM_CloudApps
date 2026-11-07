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
const ARTICLE = 'ZZ-E2E linked article';
const LINK_TEXT = 'מפת הרשת שלנו';
let articleId = null;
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
        await require('./helpers/session.cjs').signIn(page, TOKEN);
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
        check('editor cannot read the app session', await frame.evaluate(() => {
            try { return !document.cookie.includes('portal_session') && window.localStorage.getItem('token') === null; } catch { return true; }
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
        await page.getByRole('button', { name: 'סגור' }).click();

        // --- link the diagram to an article: it appears under the article ---
        const art = await api('POST', `/companies/${COMPANY}/articles`, { title: ARTICLE, content: '<p>מאמר בדיקה</p>' });
        articleId = art.body.id;
        await page.getByText(/^מאמרים מקושרים/).click();
        await page.getByText(ARTICLE, { exact: true }).click();
        await page.waitForTimeout(1200);
        const linked = await api('GET', `/infra-diagrams/${id}/articles`);
        check('diagram linked to the article', linked.body.length === 1 && linked.body[0].id === articleId);
        await page.getByRole('button', { name: 'סגור' }).click();
        check('linked count shown on the button', await page.getByText('מאמרים מקושרים (1)', { exact: true }).count() === 1);

        await page.goto(`${BASE}/portfolio/${COMPANY}/kb?open=${articleId}`, { waitUntil: 'networkidle' });
        await page.waitForSelector('text=דיאגרמות מקושרות', { timeout: 20000 });
        check('linked diagrams block under the article', await page.getByText(NAME, { exact: true }).count() >= 1);
        if (SHOTS) { await page.getByText('דיאגרמות מקושרות').scrollIntoViewIfNeeded(); await page.screenshot({ path: `${SHOTS}/diagram-e2e-article.png` }); }
        let [tab] = await Promise.all([page.waitForEvent('popup'), page.getByText(NAME, { exact: true }).first().click()]);
        await drawioFrame(tab);
        check('block opens the diagram in a new tab', tab.url().includes(`/diagram?open=${id}`) && page.url().includes('/kb'));
        await tab.close();

        // --- link to the diagram inside the article text, with a custom name ---
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb?open=${articleId}`, { waitUntil: 'networkidle' });
        await page.getByLabel('Edit article').click();
        await page.waitForSelector('.kb-editor-content');
        await page.click('.kb-editor-content');
        await page.keyboard.press('Control+End');
        await page.getByRole('button', { name: 'קישור לדיאגרמה' }).click();
        await page.locator('[role=dialog]').getByText(NAME, { exact: true }).click();
        await page.getByLabel('טקסט הקישור').fill(LINK_TEXT);
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/diagram-e2e-insert.png` });
        await page.getByRole('button', { name: 'הוסף' }).click();
        await page.getByRole('button', { name: 'שמור' }).click();
        await page.waitForTimeout(2000);
        const saved = await api('GET', `/companies/${COMPANY}/articles/${articleId}`);
        check('custom-named diagram link saved in the article',
            saved.body.content.includes(`href="/portfolio/${COMPANY}/diagram?open=${id}"`) && saved.body.content.includes(LINK_TEXT));
        await page.goto(`${BASE}/portfolio/${COMPANY}/kb?open=${articleId}`, { waitUntil: 'networkidle' });
        [tab] = await Promise.all([page.waitForEvent('popup'), page.getByText(LINK_TEXT, { exact: true }).click()]);
        await drawioFrame(tab);
        check('link in the text opens the diagram in a new tab', tab.url().includes(`/diagram?open=${id}`) && page.url().includes('/kb'));
        await tab.close();
    } catch (e) {
        check('no exceptions', false, e.message.split('\n').slice(0, 3).join(' | '));
        if (SHOTS) await browser.contexts()[0]?.pages()[0]?.screenshot({ path: `${SHOTS}/diagram-e2e-fail.png` }).catch(() => undefined);
    } finally {
        await browser.close();
        await api('DELETE', `/infra-diagrams/${id}`);
        if (articleId) await api('DELETE', `/companies/${COMPANY}/articles/${articleId}`);
    }
    const failed = results.filter(r => !r).length;
    console.log(`\n${results.length - failed}/${results.length} checks passed`);
    process.exit(failed ? 1 : 0);
})();
