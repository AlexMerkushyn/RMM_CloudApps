/*
 * End-to-end test of «C-Data — רישיונות Microsoft» (pages/CdataPage.tsx, components/Cdata/*, docs/cdata/README.md).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/cdata.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 * The C-Data account is LIVE: this test never confirms an operation and never turns the safety switch on. A customer
 * «CDE2E Alpha Ltd» (account 9900101) with one licence subscription (9900202) is written straight into the portal's copy
 * by a short Python helper, with one change «not from the portal» in its history (cdata_changes), plus a temporary
 * company; all of it is removed at the end. Marking that change checked writes only to the portal's copy. The only calls
 * that reach C-Data are reads (a real subscription's live details, a real customer's products and purchase form, the
 * operation preview).
 */
const { chromium } = require('playwright-core');
const { execFileSync } = require('child_process');
const path = require('path');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const BACKEND = path.resolve(__dirname, '../../backend');

const PY = `
import asyncio, sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import delete, select
from app.db.session import AsyncSessionLocal
from app.models.cdata import CdChange, CdCustomer, CdLink, CdOperation, CdSettings, CdSubscription
async def main(cmd):
    async with AsyncSessionLocal() as db:
        await db.execute(delete(CdLink).where(CdLink.account_id == 9900101))
        await db.execute(delete(CdChange).where(CdChange.customer_id == 9900101))
        await db.execute(delete(CdSubscription).where(CdSubscription.account_id == 9900202))
        await db.execute(delete(CdCustomer).where(CdCustomer.account_id == 9900101))
        if cmd == 'seed':
            now = datetime.now(timezone.utc)
            db.add(CdCustomer(account_id=9900101, name='CDE2E Alpha Ltd', vat_id='599999999', domains=['cde2e-alpha.test'], state='Active', currency='USD',
                              credit={'HasCreditLimit': True, 'Limit': 1000, 'RemainingCreditLimit': 50, 'Currency': 'USD'}, data={'CompanyName': 'CDE2E Alpha Ltd'}, synced_at=now))
            await db.flush()
            db.add(CdSubscription(account_id=9900202, customer_id=9900101, service_name='e2e_NCEMicros365BusinePremiu', display_name='(NCE) CDE2E Business Premium',
                                  kind='licence', state='Active', provisioning='Completed', quantity=5, billing_type='Monthly (with 1-year commitment) - P1Y',
                                  contract_end=now + timedelta(days=5), end_action='Renew', commitment_months=12, currency='USD',
                                  unit_cost=Decimal('18.15'), unit_price=Decimal('22'), data={'fields': {'Quantity': '5'}}, synced_at=now))
            db.add(CdChange(entity='subscription', account_id=9900202, customer_id=9900101, name='(NCE) CDE2E Business Premium', customer_name='CDE2E Alpha Ltd',
                            event='changed', changes=[{'field': 'quantity', 'old': 4, 'new': 5, 'how': 'outside'}], source='outside', detected_by='sync', at=now))
        await db.commit()
        if cmd == 'state':
            s = await db.get(CdSettings, 1)
            ops = (await db.execute(select(CdOperation).where(CdOperation.target_id == 9900202))).scalars().all()
            print('writes_enabled=%s operations=%d' % (bool(s and s.writes_enabled), len(ops)))
asyncio.run(main(sys.argv[1]))
`;
const helper = cmd => execFileSync(path.join(BACKEND, 'venv/bin/python'), ['-c', PY, cmd], { cwd: BACKEND, env: { ...process.env, PYTHONPATH: BACKEND }, stdio: 'pipe' }).toString();

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/cd-${n}.png`, fullPage: true });
    const api = (method, p, body) => page.evaluate(async ([m, u, b, t]) => {
        const r = await fetch(`/api${u}`, { method: m, headers: { Authorization: `Bearer ${t}`, 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, json: await r.json().catch(() => null) };
    }, [method, p, body, TOKEN]);
    const tooltip = async (locator, text) => {
        await locator.hover();
        return page.getByRole('tooltip').filter({ hasText: text }).first().waitFor({ timeout: 4000 }).then(() => true, () => false);
    };
    let companyId = null;
    try {
        check('safety switch off before the test', helper('state').includes('writes_enabled=False'), helper('state').trim());
        helper('seed');
        check('a test customer and subscription written into the portal copy (not into C-Data)', true);
        await page.goto(`${BASE}/cdata`);
        const co = await api('POST', '/companies/', { name: 'CDE2E Alpha', slug: `cde2e-${Date.now() % 100000}` });
        companyId = co.json?.id;
        check('temporary company', co.status === 200 || co.status === 201, String(co.status));
        await page.reload();

        // overview
        await page.getByTestId('cd-overview').waitFor({ timeout: 20000 });
        const nav = await page.waitForFunction(() => (document.querySelector('[data-testid="nav-row"]')?.textContent || '').includes('C-Data'), null, { timeout: 10000 }).then(() => true, () => false);
        check('the top menu has «C-Data»', nav);
        check('the page says changes are blocked (read only)', (await page.getByTestId('cd-page-writes').textContent()).includes('קריאה בלבד'));
        check('a stat card explains itself on hover', await tooltip(page.getByTestId('cd-stat-customers'), 'הלקוחות שלנו ב-C-Data'));
        check('«סנכרון עכשיו» explains it only reads (not clicked)', await tooltip(page.getByTestId('cd-sync-now'), 'קריאה בלבד'));
        await page.getByTestId('cd-tab-changes-count').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('the «שינויים» tab counts the changes not made from the portal', Number(await page.getByTestId('cd-tab-changes-count').textContent().catch(() => '0')) >= 1);
        check('overview: «שינוי שלא מהפורטל» among what needs attention', await page.getByTestId('cd-alert-kind-outside').count() === 1);
        check('overview: the free-licences panel (bought, not assigned)', (await page.getByTestId('cd-unused').textContent()).includes('רישיונות פנויים'));
        await shot('overview');

        // customers: link by the suggestion, then cancel it
        await page.getByTestId('cd-tab-customers').click();
        await page.getByTestId('cd-customers').waitFor({ timeout: 15000 });
        await page.getByTestId('cd-cust-search').fill('CDE2E');
        const row = page.getByTestId('cd-customer-row').filter({ hasText: 'CDE2E Alpha Ltd' });
        await row.waitFor({ timeout: 10000 });
        check('the customer shows its credit use', (await row.textContent()).includes('95%'));
        const sug = row.getByTestId('cd-accept-suggestion');
        check('a link to «CDE2E Alpha» is suggested (similar name)', await sug.count() === 1 && (await sug.textContent()).includes('CDE2E Alpha'));
        await sug.click();
        await row.getByTestId('cd-unlink').waitFor({ timeout: 10000 });
        check('linked by a person’s click', (await row.textContent()).includes('CDE2E Alpha'));

        // «תיק לקוח» → «רישיונות» of the company
        await page.goto(`${BASE}/portfolio/${companyId}/licenses`);
        await page.getByTestId('cd-company').waitFor({ timeout: 20000 });
        check('company tab: the linked customer and its subscription', (await page.getByTestId('cd-company').textContent()).includes('(NCE) CDE2E Business Premium'));
        check('company tab: credit and renewal alert', (await page.getByTestId('cd-company').textContent()).includes('מתחדש בעוד'));
        await shot('company');

        // subscriptions: the test row, its drawer, an operation preview — blocked, never executed
        await page.goto(`${BASE}/cdata/subscriptions`);
        await page.getByTestId('cd-subscriptions').waitFor({ timeout: 20000 });
        await page.getByTestId('cd-sub-search').fill('CDE2E');
        await page.locator('.MuiDataGrid-row', { hasText: 'CDE2E Business Premium' }).first().click();
        const drawer = page.getByTestId('cd-sub-drawer');
        await drawer.waitFor({ timeout: 10000 });
        await drawer.getByTestId('cd-change-row').first().waitFor({ timeout: 10000 }).catch(() => undefined);
        check('the subscription’s change history (4 ← 5, not from the portal)', (await drawer.getByTestId('cd-change-row').first().textContent().catch(() => '')).includes('לא מהפורטל'));
        await drawer.getByTestId('cd-qty').fill('6');
        check('«שינוי כמות» explains what it costs on hover', await tooltip(drawer.getByTestId('cd-qty-save'), 'חיוב מיד'));
        await drawer.getByTestId('cd-qty-save').click();
        const dlg = page.getByTestId('cd-op-dialog');
        await dlg.getByTestId('cd-op-summary').waitFor({ timeout: 20000 });
        check('preview: what will happen and the cost', (await dlg.getByTestId('cd-op-summary').textContent()).includes('5 ← 6')
            && (await dlg.getByTestId('cd-op-summary').textContent()).includes('22.00 USD'));
        check('preview: changes blocked by the safety switch, no reason / confirmation asked', await dlg.getByTestId('cd-op-locked').isVisible() && await dlg.getByTestId('cd-op-reason').count() === 0);
        check('«ביצוע ב-C-Data» disabled', await dlg.getByTestId('cd-op-execute').isDisabled());
        await shot('op-locked');
        await dlg.getByRole('button', { name: 'ביטול' }).click();
        await page.keyboard.press('Escape');

        // a real subscription: its live details are read (read methods only)
        await page.getByTestId('cd-sub-search').fill('');
        await page.keyboard.press('Escape');
        await drawer.waitFor({ state: 'detached', timeout: 10000 }).catch(() => undefined);
        const real = page.locator('.MuiDataGrid-row').filter({ hasNotText: 'CDE2E' }).first();
        const realName = (await real.locator('[data-field="display_name"]').textContent()).trim();
        await real.getByTestId('cd-product').hover();
        const plans = await page.getByTestId('cd-plans').waitFor({ timeout: 10000 }).then(() => true, () => false);
        check('hovering a product shows what the licence includes', plans && (await page.getByTestId('cd-plans').textContent()).includes('כולל'),
            plans ? (await page.getByTestId('cd-plans').textContent()).slice(0, 80) : realName);
        await page.mouse.move(5, 5);
        await real.click();
        await drawer.waitFor({ timeout: 10000 });
        await drawer.getByText(realName).first().waitFor({ timeout: 15000 });
        const liveDone = await page.waitForFunction(() => !document.querySelector('[data-testid="cd-sub-drawer"]')?.textContent?.includes('קורא פרטים עדכניים'), null, { timeout: 60000 }).then(() => true, () => false);
        const title = (await drawer.locator('h6').first().textContent()).trim();
        check('a real subscription: live details read from C-Data (and no late answer of the previous one)', liveDone && title === realName
            && (await drawer.textContent()).includes('היסטוריית פעולות'), `${title} / ${realName}`);
        await shot('sub-drawer');
        await page.keyboard.press('Escape');

        // purchase: a real customer's products and the form of one — nothing bought (the button stays off until C-Data checks the form)
        await page.getByTestId('cd-tab-purchase').click();
        await page.getByTestId('cd-purchase').waitFor({ timeout: 15000 });
        await page.getByTestId('cd-buy-customer').click();
        await page.getByRole('option').filter({ hasNotText: 'CDE2E' }).first().click();
        await page.getByTestId('cd-buy-product').first().waitFor({ timeout: 90000 });
        await page.getByTestId('cd-buy-search').fill('Business Basic');
        await page.getByTestId('cd-buy-product').first().click();
        await page.getByTestId('cd-form').waitFor({ timeout: 60000 });
        check('purchase: C-Data’s own form for the product', await page.getByTestId('cd-form').count() === 1);
        check('purchase: «רכישה…» stays off before «בדיקה ב-C-Data»', await page.getByTestId('cd-buy-submit').isDisabled());
        await shot('purchase');

        // invoices, price list, reports, admin, log
        await page.getByTestId('cd-tab-invoices').click();
        await page.getByTestId('cd-invoice-row').first().waitFor({ timeout: 15000 });
        check('invoices of the last closed month', await page.getByTestId('cd-invoice-row').count() > 0);
        await page.getByTestId('cd-tab-catalog').click();
        await page.getByTestId('cd-catalog-search').fill('Business Premium');
        await page.getByText('Business Premium').first().waitFor({ timeout: 15000 });
        check('price list: purchase / MSRP / our price', (await page.getByTestId('cd-catalog').textContent()).includes('USD'));
        await page.getByTestId('cd-tab-reports').click();
        await page.getByTestId('cd-report-item').first().waitFor({ timeout: 15000 });
        check('C-Data’s reports listed', await page.getByTestId('cd-report-item').count() > 10);
        await page.getByTestId('cd-tab-admin').click();
        await page.getByTestId('cd-admin').getByText('T.A Compucenter').first().waitFor({ timeout: 15000 }).catch(() => undefined);
        check('reseller card without bank details', (await page.getByTestId('cd-admin').textContent()).includes('T.A Compucenter')
            && !(await page.getByTestId('cd-admin').textContent()).includes('IBAN'));
        await page.getByTestId('cd-tab-log').click();
        await page.getByTestId('cd-activity').waitFor({ timeout: 15000 });
        await page.getByTestId('cd-activity-row').first().waitFor({ timeout: 15000 });
        const act = await page.getByTestId('cd-activity').textContent();
        check('«יומן פעולות»: every action with who — screens, live reads, the blocked preview', act.includes('פתיחת «סקירה»') && act.includes('תצוגה מקדימה')
            && act.includes('5 ← 6') && act.includes('השינויים חסומים'));
        await page.getByTestId('cd-activity-search').fill('CDE2E');
        await page.waitForTimeout(1200);
        check('«יומן פעולות»: search by customer / subscription', await page.getByTestId('cd-activity-row').count() > 0
            && (await page.getByTestId('cd-activity-row').first().textContent()).includes('CDE2E'));
        await page.getByTestId('cd-log-ops').click();
        await page.getByTestId('cd-operations').waitFor({ timeout: 15000 });
        check('operations log (changes sent to C-Data)', true);

        // changes: the one «not from the portal», its explanation, marked checked (only in the portal's copy)
        await page.getByTestId('cd-tab-changes').click();
        await page.getByTestId('cd-changes').waitFor({ timeout: 15000 });
        const ch = page.getByTestId('cd-change').filter({ hasText: 'CDE2E Business Premium' });
        await ch.waitFor({ timeout: 10000 });
        check('changes: the quantity change and where it came from', (await ch.textContent()).includes('כמות') && (await ch.textContent()).includes('לא מהפורטל'));
        check('changes: the source explains itself on hover', await tooltip(ch.getByText('לא מהפורטל'), 'באתר של C-Data'));
        await ch.getByRole('checkbox').check();
        await page.getByTestId('cd-changes-review').click();
        await page.getByLabel('מה זה היה? (לא חובה)').fill('בדיקת e2e');
        await page.getByTestId('cd-changes-review-ok').click();
        await ch.getByText('נבדק').first().waitFor({ timeout: 10000 }).catch(() => undefined);
        check('changes: marked checked by a person (stays in the history)', (await ch.textContent()).includes('נבדק'));
        await shot('changes');

        // «קריאה בלבד»: explains itself; a Creator's click opens the safety switch (not turned on)
        await page.goto(`${BASE}/cdata`);
        check('«קריאה בלבד» explains what it means and how to change it', await tooltip(page.getByTestId('cd-page-writes'), 'מתג הבטיחות כבוי'));
        await page.getByTestId('cd-page-writes').click();
        await page.getByTestId('cd-writes').waitFor({ timeout: 15000 }).catch(() => undefined);
        check('a Creator’s click on «קריאה בלבד» opens «מתג בטיחות»', page.url().includes('/admin/modules/cdata?tab=writes') && await page.getByTestId('cd-writes').count() === 1);

        // settings in «מודולים ואינטגרציות»: the password never shown, the safety switch off — opened and cancelled, never turned on
        await page.goto(`${BASE}/admin/modules/cdata`);
        await page.getByTestId('cd-settings').waitFor({ timeout: 20000 });
        check('settings: the password field is empty (stored encrypted)', await page.getByTestId('cd-password').inputValue() === '');
        check('settings: the alert on changes not made from the portal', await page.getByTestId('cd-alert-outside').count() === 1);
        await page.getByRole('tab', { name: 'מתג בטיחות' }).click();
        await page.getByTestId('cd-writes').waitFor({ timeout: 10000 });
        check('safety switch: changes blocked', (await page.getByTestId('cd-writes-state').textContent()).includes('חסומים'));
        await page.getByTestId('cd-writes-on').click();
        check('turning it on asks to type «מאשר» (cancelled)', await page.getByRole('button', { name: 'הפעלה' }).isDisabled());
        await page.getByRole('button', { name: 'ביטול' }).click();
        await page.getByRole('tab', { name: 'יומן קריאות' }).click();
        await page.getByTestId('cd-requests-toggle').click();
        check('calls log', await page.locator('[data-testid="cd-writes"], table').count() > 0);

        // back to the customer: cancel the link
        await page.goto(`${BASE}/cdata/customers`);
        await page.getByTestId('cd-cust-search').fill('CDE2E');
        await row.getByTestId('cd-unlink').click();
        await row.getByTestId('cd-accept-suggestion').waitFor({ timeout: 10000 });
        check('link cancelled', true);

        // phone width
        await page.setViewportSize({ width: 390, height: 800 });
        await page.goto(`${BASE}/cdata`);
        await page.getByTestId('cd-overview').waitFor({ timeout: 20000 });
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        check('phone: no horizontal page scroll', overflow <= 1, String(overflow));
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        const st = helper('state');
        check('nothing was executed and the safety switch is still off', st.includes('writes_enabled=False') && st.includes('operations=0'), st.trim());
        try { helper('clean'); check('test customer, subscription and link removed', true); } catch (e) { check('cleanup', false, String(e).slice(0, 200)); }
        if (companyId) { const r = await api('DELETE', `/companies/${companyId}`); check('temporary company removed', r.status < 300, String(r.status)); }
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
