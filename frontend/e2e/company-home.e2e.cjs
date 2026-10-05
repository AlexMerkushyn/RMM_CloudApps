/*
 * End-to-end test of «דף הבית» of a company (pages/CompanyHome.tsx, components/PortfolioHome/*, NotesBoard, docs/PORTFOLIO_HOME.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/company-home.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * Works on a temporary company «e2e-home-…» that it creates and deletes; real companies are not touched.
 * On this host run with: env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY …
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const H = { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' };

(async () => {
    const name = `e2e-home-${Date.now()}`;
    let childId = null;
    const created = await (await fetch(`${BASE}/api/companies/`, { method: 'POST', headers: H, body: JSON.stringify({ name, slug: name }) })).json();
    if (!created.id) { console.error('cannot create the company', created); process.exit(2); }
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 1000 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/home-${n}.png`, fullPage: true });
    try {
        await page.goto(`${BASE}/portfolio/${created.id}/home`);
        await page.getByTestId('company-home').waitFor({ timeout: 20000 });
        check('new company shows the template', await page.getByText('הדף של החברה עוד לא מולא').count() === 1 && await page.getByTestId('home-section').count() >= 3);
        const tpl = await (await fetch(`${BASE}/api/portfolio-home/template`, { headers: H })).json();
        if (tpl.template.widgets.stats) check('module tiles', await page.getByTestId('home-stat-employees').count() === 1);
        else console.log('SKIP  module tiles — the tiles row is off in this portal\'s template');

        // edit: a value, a contacts section with a contact, the description, hide empty fields
        await page.getByTestId('home-edit').click();
        await page.getByTestId('home-settings').waitFor();
        await page.getByLabel('תיאור קצר של החברה').fill('משרד רואי חשבון, 12 עמדות');
        const firstSection = page.getByTestId('home-section-edit').first();
        {   // the «טלפון» field (the section also has «מספר לקוח ב-Priority» etc.)
            const labels = await firstSection.getByLabel('שם השדה').evaluateAll(els => els.map(e => e.value));
            await firstSection.getByLabel('ערך').nth(labels.indexOf('טלפון')).fill('03-5551234');
        }
        await page.getByTestId('home-add-section').click();
        await page.getByRole('menuitem', { name: /^אנשי קשר/ }).click();
        const contacts = page.getByTestId('home-section-edit').last();
        await contacts.getByText('הוספת איש קשר').click();
        await contacts.getByLabel('שם').fill('דנה כהן');
        await contacts.getByLabel('טלפון').fill('050-1234567');
        await page.getByLabel(/הסתרת שדות ריקים/).check();
        await shot('edit');
        await page.getByTestId('home-save').click();
        await page.getByTestId('home-edit').waitFor();
        await page.reload();
        await page.getByTestId('company-home').waitFor();
        check('saved: description', await page.getByText('משרד רואי חשבון, 12 עמדות').count() === 1);
        check('saved: phone is a tel: link', await page.locator('a[href="tel:035551234"]').count() === 1);
        check('saved: contact', await page.getByText('דנה כהן').count() === 1 && await page.locator('a[href="tel:0501234567"]').count() === 1);
        check('hide empty: empty sections left out', await page.getByText('מיקום שירותים').count() === 0);
        check('template notice gone', await page.getByText('הדף של החברה עוד לא מולא').count() === 0);

        // cancel asks before dropping changes
        await page.getByTestId('home-edit').click();
        await page.getByLabel('תיאור קצר של החברה').fill('שינוי שלא יישמר');
        page.once('dialog', d => d.accept());
        await page.getByRole('button', { name: 'ביטול' }).click();
        check('cancel drops the draft', await page.getByText('שינוי שלא יישמר').count() === 0 && await page.getByText('משרד רואי חשבון, 12 עמדות').count() === 1);

        // notes: create, type, close, survives a reload, delete with confirmation
        await page.getByTestId('note-add').click();
        await page.getByPlaceholder('כותרת…').fill('הערת בדיקה');
        await page.getByPlaceholder('תוכן ההערה…').fill('שורה ראשונה');
        await page.getByRole('button', { name: 'סיום עריכה' }).click();
        await page.waitForTimeout(800);
        await page.reload();
        await page.getByTestId('note').first().waitFor({ timeout: 15000 });
        check('note saved', await page.getByText('הערת בדיקה').count() === 1 && await page.getByText('שורה ראשונה').count() === 1);
        await shot('view');
        await page.getByTestId('note').first().getByRole('button', { name: 'מחיקה' }).click();
        await page.getByTestId('note').first().getByRole('button', { name: 'מחיקה' }).click();     // the confirmation
        await page.getByText('אין הערות עדיין').waitFor();
        check('note deleted after confirmation', true);

        // apply a template: the company has a sub-company → the dialog asks; filled values stay
        childId = (await (await fetch(`${BASE}/api/companies/`, { method: 'POST', headers: H, body: JSON.stringify({ name: `${name}-child`, slug: `${name}-child`, parent_id: created.id }) })).json()).id;
        await page.reload();
        await page.getByTestId('home-apply-template').click();
        await page.getByTestId('apply-children').waitFor({ timeout: 15000 });
        check('apply: asks about sub-companies', await page.getByTestId('apply-template-run').isDisabled());
        await page.getByLabel(/גם על כל החברות הבנות \(1\)/).check();
        await page.getByTestId('apply-template-run').click();
        await page.getByText(/הוחלה על 2 חברות/).waitFor({ timeout: 15000 });
        await page.getByTestId('company-home').waitFor();
        check('apply: filled values kept', await page.locator('a[href="tel:035551234"]').count() === 1 && await page.getByText('דנה כהן').count() === 1);
        const childPage = await (await fetch(`${BASE}/api/portfolio-home/${childId}`, { headers: H })).json();
        check('apply: sub-company got the template', childPage.from_template === false && childPage.data.sections.length > 0);

        // templates in «ניהול»: create with a quarter-width section, then delete
        await page.goto(`${BASE}/admin/companies`);
        await page.getByTestId('home-template').click();
        await page.getByTestId('home-templates').waitFor({ timeout: 15000 });
        await page.getByTestId('template-new').click();
        await page.getByTestId('template-name').fill(`${name} תבנית`);
        await page.getByLabel('רוחב').first().click();
        await page.getByRole('option', { name: 'רבע' }).click();
        await shot('template-editor');
        await page.getByTestId('template-save').click();
        await page.getByRole('cell', { name: new RegExp(`${name} תבנית`) }).first().waitFor({ timeout: 15000 });
        const tpls = await (await fetch(`${BASE}/api/portfolio-home/templates`, { headers: H })).json();
        const mine = tpls.find(t => t.name === `${name} תבנית`);
        check('templates: created with «רבע» width', !!mine && mine.data.sections[0].width === 'quarter' && !mine.is_default);
        page.once('dialog', d => d.accept());
        await page.getByRole('button', { name: `מחיקת ${name} תבנית` }).click();
        await page.getByText('התבנית נמחקה').waitFor({ timeout: 10000 });
        check('templates: deleted', true);
        await page.keyboard.press('Escape');
        await page.goto(`${BASE}/portfolio/${created.id}/home`);
        await page.getByTestId('company-home').waitFor();

        // sidebar search finds the company by a contact
        if (!await page.getByPlaceholder('חיפוש חברה...').isVisible()) await page.getByRole('button', { name: 'רשימת החברות' }).click();
        await page.getByPlaceholder('חיפוש חברה...').fill('דנה כהן');
        await page.waitForTimeout(300);
        check('company search by page data', await page.getByRole('button', { name }).count() === 1);

        // «הוסף חברה» offers one company or an Excel import
        await page.getByTestId('portfolio-add-company').click();
        check('add company: two options', await page.getByRole('menuitem').count() === 2);
        await page.getByRole('menuitem', { name: /ייבוא מ-Excel/ }).click();
        await page.getByRole('dialog').getByText('ייבוא חברות מ-Excel').waitFor();
        check('add company: Excel import wizard opens', await page.getByTestId('company-import-drop').count() === 1);
        await page.getByRole('dialog').getByRole('button', { name: 'ביטול' }).click();
        await page.getByTestId('portfolio-add-company').click();
        await page.getByRole('menuitem', { name: /חברה אחת/ }).click();
        check('add company: single company form', await page.getByRole('dialog').getByText('חברה חדשה').count() === 1);
        await page.keyboard.press('Escape');
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        if (childId) await fetch(`${BASE}/api/companies/${childId}`, { method: 'DELETE', headers: H });
        await fetch(`${BASE}/api/companies/${created.id}`, { method: 'DELETE', headers: H });
        for (const t of await (await fetch(`${BASE}/api/portfolio-home/templates`, { headers: H })).json()) if (t.name.startsWith(name)) await fetch(`${BASE}/api/portfolio-home/templates/${t.id}`, { method: 'DELETE', headers: H });
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
