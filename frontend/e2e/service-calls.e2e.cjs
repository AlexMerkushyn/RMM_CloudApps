/*
 * End-to-end test of «קריאות שירות» stage 1A (pages/ServiceCallsPage.tsx, components/ServiceCalls/SvcSettings.tsx,
 * docs/service_calls/CONCEPT.md). Looks at the queue, a ticket card and the settings tabs; the only changes are on its own temporary
 * ticket «SVE2E…» (not in Priority, only while «כתיבה ל-Priority» is off) and a saved view it deletes again. It never
 * presses «סנכרון עכשיו», «ייבוא היסטוריה» or a «שמירה» of an agreement / KMS article / incident (Priority is paid per call). Needs the module on and tickets already read (on dev: the
 * Priority test company, «מעקב מתאריך» 2019-01-01).
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/service-calls.e2e.cjs     (optional E2E_CHROME, E2E_SHOTS)
 */
const { chromium } = require('playwright-core');
const { signIn } = require('./helpers/session.cjs');
const { execFileSync } = require('child_process');
const path = require('path');
const BACKEND = path.resolve(__dirname, '../../backend');
// a temporary ticket only in the portal's copy (never in Priority): «קח אליי» and the moves are tried on it, then it is removed
const PY = `
import asyncio, sys
from datetime import datetime, timezone
from sqlalchemy import delete
from app.db.session import AsyncSessionLocal
from app.models.service_calls import SvcTicket
async def main(op):
    async with AsyncSessionLocal() as db:
        await db.execute(delete(SvcTicket).where(SvcTicket.docno.in_(('SVE2E00001', 'SVE2E00002'))))
        if op == 'add':
            now = datetime.now(timezone.utc)
            for d in ('SVE2E00001', 'SVE2E00002'):
                db.add(SvcTicket(docno=d, details='e2e — בדיקה', cust_des='e2e', started_at=now, prio_status='שיבוץ טכנאי', prio_status_at=now,
                                 prio_active=True, prio_technician='מעבדה', state='unassigned', state_since=now, version=1))
        await db.commit()
asyncio.run(main(sys.argv[1]))
`;
const ticket = op => execFileSync(path.join(BACKEND, 'venv/bin/python'), ['-c', PY, op], { cwd: BACKEND, env: { ...process.env, PYTHONPATH: BACKEND }, stdio: 'pipe' });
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
    // the presence heartbeat (stage 2d) is a POST of every open page — not a change of anything
    page.on('request', r => { if (r.url().includes('/api/service-calls') && r.method() !== 'GET' && !r.url().includes('/presence/heartbeat')) writes.push(`${r.method()} ${r.url()}`); });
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
        // owner 2026-11-22: the queue opens on «ממתינה להקצאה» (first tab), «הכול» is the last tab
        await page.getByTestId('svc-states').getByRole('tab', { selected: true }).waitFor({ timeout: 20000 });   // after the data came
        const tabNames = await page.getByTestId('svc-states').getByRole('tab').allInnerTexts();
        const selectedTab = await page.getByTestId('svc-states').getByRole('tab', { selected: true }).innerText();
        check('default tab «ממתינה להקצאה», first; «הכול» last', /^ממתינה להקצאה/.test(selectedTab) && /^ממתינה להקצאה/.test(tabNames[0]) && /^הכול/.test(tabNames[tabNames.length - 1]),
            tabNames.map(t => t.replace(/\s+/g, ' ')).join(' | ').slice(0, 160));
        const pager = await page.locator('.MuiTablePagination-root').innerText().catch(() => '');
        await page.locator('.MuiTablePagination-select').first().click().catch(() => undefined);
        const sizes = await page.getByRole('option').allInnerTexts().catch(() => []);
        await page.keyboard.press('Escape');
        check('page sizes up to 100 (the free grid refuses 200)', sizes.length > 0 && !sizes.includes('200'), `${sizes.join(',')} ${pager.slice(0, 30)}`);
        await page.getByTestId('svc-state-all').click();
        await page.locator('.MuiDataGrid-row').first().waitFor({ timeout: 20000 });
        check('menu item «קריאות שירות»', await page.getByRole('link', { name: 'קריאות שירות' }).count() >= 1);
        check('freshness chip', /עודכן מ-Priority|הסנכרון האחרון נכשל/.test(await page.getByTestId('svc-freshness').innerText()));
        const chips = await page.getByTestId('svc-states').innerText();
        check('state tabs with counts', /הכול\s*\d+/.test(chips) && /ממתינה להקצאה\s*\d+/.test(chips), chips.replace(/\n/g, ' ').slice(0, 120));
        check('module tabs (redesign 2026-11-22)', await page.getByTestId('svc-nav').getByRole('tab').count() >= 4);
        // owner 2026-11-22: «בעבודה עכשיו» — who is at work and where, for everyone (read-only popover)
        await page.getByTestId('svc-team-now').click();
        await page.getByTestId('svc-team-now-list').waitFor();
        check('«בעבודה עכשיו» lists the team', /בעבודה עכשיו/.test(await page.getByTestId('svc-team-now-list').innerText()));
        await page.keyboard.press('Escape');
        // owner 2026-11-22: every column sorts on the server — «מספר» ascending, then descending
        const sortReq = (dir) => page.waitForResponse(r => r.url().includes('/service-calls/tickets?') && r.url().includes('sort=docno') && r.url().includes(`dir=${dir}`), { timeout: 15000 });
        const header = page.locator('.MuiDataGrid-columnHeader[data-field="docno"]');
        let [up] = await Promise.all([sortReq('asc'), header.click()]);
        const upRows = (await up.json()).rows.map(r => r.docno);
        let [down] = await Promise.all([sortReq('desc'), header.click()]);
        const downRows = (await down.json()).rows.map(r => r.docno);
        check('sorting by «מספר» asks the server, both ways', upRows.length > 1 && upRows.join() === [...upRows].sort().join() && downRows.join() === [...downRows].sort().reverse().join(),
            `${upRows.slice(0, 3)} / ${downRows.slice(0, 3)}`);
        await Promise.all([page.waitForResponse(r => r.url().includes('/service-calls/tickets?') && !r.url().includes('sort='), { timeout: 15000 }), header.click()]);
        // owner 2026-11-22: «הקריאות שלי» from «ממתינה להקצאה» moves to «משויכת» (mine are never unassigned), and back
        await page.getByTestId('svc-states').getByRole('tab', { name: /^ממתינה להקצאה/ }).click();
        await page.getByTestId('svc-mine').click();
        await page.waitForFunction(() => /^משויכת/.test(document.querySelector('[data-testid="svc-states"] [aria-selected="true"]')?.textContent || ''), null, { timeout: 10000 })
            .then(() => check('«הקריאות שלי» moves to «משויכת»', true), () => check('«הקריאות שלי» moves to «משויכת»', false));
        await page.getByTestId('svc-mine').click();
        await page.waitForFunction(() => /^ממתינה להקצאה/.test(document.querySelector('[data-testid="svc-states"] [aria-selected="true"]')?.textContent || ''), null, { timeout: 10000 })
            .then(() => check('turning it off goes back to «ממתינה להקצאה»', true), () => check('turning it off goes back to «ממתינה להקצאה»', false));
        await page.getByTestId('svc-state-all').click();
        const list = (await api('/service-calls/tickets?page_size=5')).json;
        check('the queue has tickets', list && list.total > 0, String(list && list.total));
        const docno = list.rows[0].docno;
        await page.getByTestId('svc-search').fill(docno);
        await page.waitForFunction(() => document.querySelectorAll('.MuiDataGrid-row').length === 1, null, { timeout: 15000 }).catch(() => undefined);
        const rows = await page.locator('.MuiDataGrid-row').count();
        check('search by number', rows === 1, `${rows} rows for ${docno}`);
        await shot('queue');
        // the side summary (owner 2026-11-21: main details + «פתיחת דף הקריאה»), then the ticket page
        await page.locator('.MuiDataGrid-row').first().click();
        await page.getByTestId('svc-peek').getByRole('tab', { name: /^התכתבות/ }).waitFor();
        const peek = await page.getByTestId('svc-peek').innerText();
        // owner 2026-11-24 («Service Calls v3»): the header is number · VIP · state + three icons; the Priority status moved to «פרטי הקריאה»
        check('the side panel: number, «פרטי הקריאה», the icon buttons', peek.includes(docno) && peek.includes('פרטי הקריאה') && !peek.includes('Priority:')
            && await page.getByTestId('svc-peek').getByLabel('דף מלא').count() === 1, peek.slice(0, 120).replace(/\n/g, ' '));
        check('the summary is in the address (?t=)', page.url().includes(`t=${docno}`));
        // owner 2026-11-22: the side panel works like the design's card (tabs, actions, folded details) and «דף מלא» opens the page
        check('the side panel: the five tabs (with «קשור»)', await page.getByTestId('svc-peek').getByRole('tab').count() === 5 && await page.getByTestId('svc-peek').getByRole('tab', { name: /^קשור/ }).count() === 1);
        // owner 2026-11-24: one writing box at the bottom of the panel, under the scrolling body
        const composer = page.getByTestId('svc-peek').getByTestId('svc-composer');
        if (await composer.count()) {
            const pb = await page.getByTestId('svc-peek').boundingBox(), cb = await composer.boundingBox();
            check('the side panel: the writing box sits at the bottom («תשובה ללקוח» / «הערה פנימית»)', !!pb && !!cb && cb.y + cb.height > pb.y + pb.height - 6
                && (await composer.innerText()).includes('הערה פנימית'), cb && pb ? `${Math.round(cb.y + cb.height)} / ${Math.round(pb.y + pb.height)}` : 'no box');
        }
        await page.getByTestId('svc-peek').getByRole('tab', { name: 'ציר זמן' }).click();
        await page.getByTestId('svc-peek').getByText('הקריאה נקלטה מ-Priority').first().waitFor();
        // owner 2026-11-23: «רענון מ-Priority» in the panel — looked at, never pressed (it reads Priority, paid)
        check('the side panel: «רענון מ-Priority» is there (not pressed)', await page.getByTestId('svc-peek').getByTestId('svc-prio-refresh').count() === 1);
        await page.getByTestId('svc-peek-details').click();
        check('the side panel: «פרטי הקריאה» unfolds (with the Priority status)', (await page.getByTestId('svc-peek').innerText()).includes('מספר לקוח') && (await page.getByTestId('svc-peek').innerText()).includes('סטטוס ב-Priority'));
        // «עוד» is a menu now (no row under the buttons); it is looked at and closed
        if (await page.getByTestId('svc-peek').getByTestId('svc-more-actions').count()) {
            await page.getByTestId('svc-peek').getByTestId('svc-more-actions').click();
            await page.getByRole('menu').waitFor();
            check('«עוד» opens a menu', await page.getByRole('menuitem').count() > 0 && await page.getByTestId('svc-more-row').count() === 0);
            await page.keyboard.press('Escape');
            await page.waitForFunction(() => !document.querySelector('.MuiModal-root:not(.MuiModal-hidden)'), null, { timeout: 5000 });   // the menu's closing animation
        }
        const box = await page.getByTestId('svc-peek').boundingBox();
        const vw = page.viewportSize().width;
        // owner 2026-11-22 (the «Service Calls v2» design): on a wide screen the panel is a column on the right and the queue narrows beside it
        const grid = await page.locator('.MuiDataGrid-root').boundingBox();
        check('the summary is docked on the right, the queue narrows beside it',
            box && grid && await page.getByTestId('svc-peek').getAttribute('data-docked') === '1' && box.x >= grid.x + grid.width - 2 && box.x + box.width > vw - 60 && grid.width > 400,
            box && grid ? `peek ${Math.round(box.x)}+${Math.round(box.width)}, grid ${Math.round(grid.x)}+${Math.round(grid.width)} of ${vw}` : 'no box');
        await page.keyboard.press('Escape');
        await page.getByTestId('svc-peek').waitFor({ state: 'detached', timeout: 5000 }).then(() => check('Esc closes the docked panel', true), () => check('Esc closes the docked panel', false));
        await page.locator('.MuiDataGrid-row').first().click();
        await page.getByTestId('svc-peek').waitFor();
        await page.getByTestId('svc-open-page').click();
        await page.waitForURL(u => u.pathname === `/service-calls/ticket/${docno}`);
        await page.getByTestId('svc-card').waitFor();
        await page.getByTestId('svc-details').waitFor();
        check('the ticket page: «רענון מ-Priority» is there (not pressed)', await page.getByTestId('svc-prio-refresh').count() === 1);
        await page.getByRole('tab', { name: 'ציר זמן' }).click();
        await page.getByTestId('svc-card').getByText('הקריאה נקלטה מ-Priority').first().waitFor();
        const card = await page.getByTestId('svc-card').innerText();
        check('the ticket page: number, Priority status and timeline', card.includes(docno) && card.includes('סטטוס ב-Priority') && card.includes('הקריאה נקלטה מ-Priority'), card.slice(0, 120).replace(/\n/g, ' '));
        await page.getByRole('tab', { name: /^קשור/ }).click();          // owner 2026-11-24: devices and calls are the tab «קשור»
        await page.getByTestId('svc-related').waitFor();
        check('the card: «ציוד» (devices, stage 4b) on «קשור»', await page.getByTestId('svc-devices').count() === 1);
        check('the card: labels / «מועד יעד» bar (stage 5a-5)', await page.getByTestId('svc-labels').count() === 1);
        await page.getByRole('tab', { name: /^פנימי/ }).click();
        await page.getByTestId('svc-internal').getByText('קבצים פנימיים').waitFor();
        check('«עבודה פנימית»: «קבצים פנימיים» (stage 5b-1, read-only look)', true);
        // owner 2026-11-22: the internal notes are a conversation like the customer's — the count line, the note box under the list
        const internalText = await page.getByTestId('svc-internal').innerText();
        const noteBox = page.getByTestId('svc-note-composer');
        const countBox = await page.getByTestId('svc-internal-count').boundingBox();
        check('«פנימי» looks like the conversation (title, count, box under it)', /הערות פנימיות/.test(internalText) && !!countBox
            && (await noteBox.count() === 0 || (await noteBox.boundingBox()).y > countBox.y), internalText.slice(0, 80).replace(/\n/g, ' '));
        await page.getByRole('tab', { name: 'ציר זמן' }).click();
        if (await page.getByTestId('svc-more-actions').count()) await page.getByTestId('svc-more-actions').click();   // «שמירה למאגר הידע» is in the «עוד» menu
        if (await page.getByTestId('svc-more-actions').count() && !(await page.getByTestId('svc-kms').count())) await page.keyboard.press('Escape');
        if (await page.getByTestId('svc-kms').count()) {          // «מאמר למאגר» (stage 4c): the draft opens; never saved here
            await page.getByTestId('svc-kms').click();
            await page.getByTestId('svc-kms-text').waitFor({ timeout: 20000 });
            const draft = await page.getByTestId('svc-kms-text').inputValue();
            check('«מאמר למאגר»: a draft without the ticket number', draft.includes('הבעיה') && !draft.includes(docno));
            await page.getByRole('button', { name: 'ביטול' }).click();
        }
        await shot('card');
        await page.getByTestId('svc-back').click();
        await page.getByTestId('svc-search').waitFor();
        await page.getByTestId('svc-search').fill('');
        await page.getByTestId('svc-state-all').click();
        // VIP and «סגורות»
        // the grid draws only the rows on screen (56px rows since the redesign) — compare the footer's total, not the drawn rows
        const footerTotal = async (n) => {
            await page.waitForFunction(x => (document.querySelector('.MuiTablePagination-displayedRows')?.textContent || '').includes(`מתוך ${x}`) || (x === 0 && !document.querySelector('.MuiDataGrid-row')), n, { timeout: 15000 }).catch(() => undefined);
            const txt = (await page.locator('.MuiTablePagination-displayedRows').innerText().catch(() => '')) || '';
            return n === 0 ? (await page.locator('.MuiDataGrid-row').count()) === 0 : txt.includes(`מתוך ${n}`);
        };
        const moreFilter = async (id) => { await page.getByTestId('svc-more-filters').click(); await page.getByTestId(id).click(); await page.keyboard.press('Escape'); };
        await moreFilter('svc-vip');
        const vipTotal = (await api('/service-calls/tickets?vip=true')).json.total;
        check('VIP filter', await footerTotal(vipTotal), `vip ${vipTotal}`);
        await moreFilter('svc-vip');
        // «ללא טכנאי»: the bots' «מעבדה» = nobody assigned yet (production survey 2026-11-20)
        await moreFilter('svc-no-tech');
        const noTech = (await api('/service-calls/tickets?no_technician=true&active=true')).json.total;
        check('«ללא טכנאי» (in «+ מסננים»)', await footerTotal(noTech), `${noTech} tickets`);
        await moreFilter('svc-no-tech');
        await page.getByRole('button', { name: 'סגורות' }).click();
        await page.waitForTimeout(1200);
        check('«סגורות» loads', errors.length === 0);
        await page.getByRole('button', { name: 'פתוחות' }).click();

        // stage 2e: a saved view (saved, applied, deleted — portal only) and a mass action's preview (a dry run, nothing changes)
        await page.getByTestId('svc-views').click();
        await page.getByTestId('svc-view-save').click();
        await page.getByTestId('svc-view-name').fill('e2e תצוגה');
        await page.getByRole('button', { name: 'שמירה' }).click();
        await page.getByText('התצוגה נשמרה').waitFor();
        await page.getByTestId('svc-views').click();
        const viewItem = page.getByTestId('svc-views-menu').getByRole('menuitem', { name: /e2e תצוגה/ });
        check('saved view is listed', await viewItem.count() === 1);
        page.once('dialog', d => d.accept());
        await viewItem.getByRole('button', { name: 'מחיקת e2e תצוגה' }).click();
        await page.getByTestId('svc-views-menu').getByRole('menuitem', { name: /e2e תצוגה/ }).waitFor({ state: 'detached' });
        check('saved view deleted', true);
        await page.keyboard.press('Escape');
        await page.locator('.MuiDataGrid-row').first().waitFor();
        await page.locator('.MuiDataGrid-row').first().locator('.MuiDataGrid-cellCheckbox input').check();
        await page.getByTestId('svc-bulk').waitFor();
        await page.getByTestId('svc-bulk-release').click();
        await page.getByTestId('svc-bulk-result').waitFor();
        check('mass «שחרור»: a preview per ticket', (await page.getByTestId('svc-bulk-result').innerText()).length > 0);
        await page.getByRole('button', { name: 'ביטול' }).click();
        // «שינוי מצב» (owner 2026-11-22, its own permission — the e2e user is Creator): only the preview, never «ביצוע»
        if (await page.getByTestId('svc-bulk-state').count()) {
            await page.getByTestId('svc-bulk-state').click();
            await page.getByTestId('svc-bulk-state-dialog').waitFor();
            await page.getByTestId('svc-bulk-state-dialog').getByLabel('איך נסגרו').click();
            await page.getByRole('option').first().click();
            await page.getByTestId('svc-bulk-state-preview').click();
            await page.getByTestId('svc-bulk-result').waitFor();
            const pv = await page.getByTestId('svc-bulk-result').innerText();
            check('mass «שינוי מצב»: a preview with the Priority warning', pv.includes('נכתב ל-Priority') && /תיסגר|דילוג|סגורה|כבר/.test(pv), pv.replace(/\n/g, ' ').slice(0, 140));
            await page.getByRole('button', { name: 'ביטול' }).click();
        } else check('mass «שינוי מצב» button (Creator has «שינוי מצב לכמה קריאות»)', false);
        await page.getByRole('button', { name: 'ניקוי הסימון' }).click();
        await page.getByTestId('svc-bulk').waitFor({ state: 'detached' });
        writes.length = 0;

        // stage 1B on the temporary ticket: «קח אליי», «תחילת טיפול», «המתנה», «נסגרה» — only while «כתיבה ל-Priority» is off
        const st = (await api('/service-calls/settings')).json;
        if (st && st.writes_enabled) {
            check('«כתיבה ל-Priority» is ON — the action steps are skipped (they would write to Priority)', true);
        } else {
            ticket('add');
            writes.length = 0;
            await page.goto(`${BASE}/service-calls/ticket/SVE2E00001`);
            await page.getByTestId('svc-take').waitFor();
            await page.getByTestId('svc-take').click();
            await page.getByTestId('svc-outbox').waitFor();
            await page.getByTestId('svc-outbox-toggle').click();          // one status line; the list opens on a click (redesign 2026-11-22)
            // since 2.46.0 the portal writes «סוג קריאה» (+ the technician), never the status
            await page.getByTestId('svc-outbox').getByText(/סוג קריאה ←|טכנאי ←/).first().waitFor();
            const out = await page.getByTestId('svc-outbox').innerText();
            check('take: the write waits («ממתין», writing to Priority is off)', out.includes('ממתין') && /סוג קריאה ←|טכנאי ←/.test(out) && !out.includes('סטטוס ←') && out.includes('הכתיבה ל-Priority כבויה'), out.slice(0, 120).replace(/\n/g, ' '));
            await page.getByTestId('svc-move-in_progress').click();
            await page.getByTestId('svc-card').getByText('בטיפול', { exact: true }).first().waitFor();
            // «תחילת טיפול» starts my timer: «השעון שלי» in the header, «רץ עכשיו» in «זמנים»
            await page.getByTestId('svc-my-timer').waitFor({ timeout: 10000 });
            check('timer: «השעון שלי» in the header', (await page.getByTestId('svc-my-timer').innerText()).includes('SVE2E00001'));
            await page.getByRole('tab', { name: 'זמנים' }).click();
            await page.getByTestId('svc-time').getByText('רץ עכשיו').waitFor();
            await page.getByRole('tab', { name: /^התכתבות/ }).click();
            await page.getByTestId('svc-move-waiting').click();          // owner 2026-11-24: a dialog instead of the form under the buttons
            await page.getByTestId('svc-wait-dialog').getByRole('button', { name: 'שמירה' }).click();
            await page.getByTestId('svc-actions').getByText(/ממתינה: ממתין ללקוח/).waitFor();
            check('waiting with a reason and a time', true);
            await page.getByTestId('svc-my-timer').waitFor({ state: 'detached', timeout: 10000 }).then(() => check('waiting stopped the timer', true), () => check('waiting stopped the timer', false));
            // a reply to the customer (waits: writing to Priority is off) and an internal note
            // no browser confirm any more (owner 2026-11-24) — the hint under the box says what happens
            await page.getByTestId('svc-reply-text').fill('שלום, בודקים את התקלה');
            await page.getByTestId('svc-reply-send').click();
            await page.getByTestId('svc-msg-reply').first().waitFor();
            check('reply: shown as «טכנאי», «ממתין»', (await page.getByTestId('svc-msg-reply').last().innerText()).includes('ממתין'));
            // owner 2026-11-22: a conversation — oldest first (our new reply is the last bubble), the reply box under it;
            // owner 2026-11-23: ours on the RIGHT (the customer on the left, as in Priority)
            const bubbles = page.getByTestId('svc-chat').locator('[data-testid^="svc-msg-"]');
            const lastKind = await bubbles.last().getAttribute('data-testid');
            const chatBox = await page.getByTestId('svc-chat').boundingBox();
            const replyBox = await page.getByTestId('svc-msg-reply').last().boundingBox();
            const composerBox = await page.getByTestId('svc-reply-text').boundingBox();
            check('chat: the newest at the bottom, ours on the right, the reply box under the messages',
                lastKind === 'svc-msg-reply' && replyBox && chatBox && (chatBox.x + chatBox.width) - (replyBox.x + replyBox.width) < 40 && composerBox && composerBox.y > replyBox.y
                && (await page.getByTestId('svc-chat-count').innerText()).length > 0, `${lastKind}`);
            await page.getByRole('tab', { name: /^פנימי/ }).click();
            await page.getByTestId('svc-note-text').fill('לבדוק ספק כוח');
            await page.getByTestId('svc-note-send').click();
            await page.getByTestId('svc-msg-internal').first().waitFor();
            check('internal note: «פנימי בלבד», not in the writes to Priority',
                (await page.getByTestId('svc-msg-internal').first().innerText()).includes('פנימי בלבד') && !(await page.getByTestId('svc-outbox').innerText()).includes('ספק כוח'));
            // a task (stage 2c) on the same tab
            await page.getByTestId('svc-tasks').getByRole('button', { name: 'משימה' }).click();
            await page.getByTestId('svc-task-title').fill('לבדוק גיבוי');
            await page.getByTestId('svc-task-add').click();
            await page.getByTestId('svc-tasks').getByText('לבדוק גיבוי').waitFor();
            check('task added on «עבודה פנימית»', true);
            // stage 5a-5: a label and «מועד יעד» (portal-only, PUT — never in the writes to Priority)
            await page.getByTestId('svc-tag-open').click();
            await page.getByTestId('svc-tag-input').fill('בדיקת-e2e');
            await page.getByTestId('svc-tag-add').click();
            await page.getByTestId('svc-labels').getByText('בדיקת-e2e').waitFor();
            await page.getByTestId('svc-due-open').click();
            const soon = new Date(Date.now() + 86400000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
            await page.getByTestId('svc-due-input').fill(soon);
            await page.getByTestId('svc-due-save').click();
            await page.getByTestId('svc-due-chip').waitFor();
            check('label and «מועד יעד» on the card, nothing waits for Priority',
                (await page.getByTestId('svc-due-chip').innerText()).includes('מועד יעד') && !(await page.getByTestId('svc-outbox').innerText()).includes('בדיקת-e2e'));
            await page.getByRole('tab', { name: /^התכתבות/ }).click();
            await page.getByTestId('svc-move-closed').click();
            await page.getByTestId('svc-close-dialog').getByRole('button', { name: 'סגירת הקריאה' }).click();
            await page.getByTestId('svc-actions').getByText(/נסגרה: נפתר/).waitFor();
            await page.getByRole('tab', { name: 'ציר זמן' }).click();
            await page.getByTestId('svc-card').getByText('נלקחה לטיפול').first().waitFor();
            const card = await page.getByTestId('svc-card').innerText();
            check('closed; the timeline has the steps', card.includes('נלקחה לטיפול') && card.includes('המצב השתנה'), '');
            check('actions went through the API (POST take / state / reply / notes / task)', writes.filter(w => w.startsWith('POST')).length === 7, writes.join(' | ').slice(0, 200));
            await shot('actions');
            // stage 2a: «נדרשת הגעה…» → the pool → plan my trip today → «היציאה שלי» → «הגעתי» → «נפתר במקום»
            await page.goto(`${BASE}/service-calls/ticket/SVE2E00002`);
            await page.getByTestId('svc-take').click();
            await page.getByTestId('svc-more-actions').click();          // the special routes are items of the «עוד» menu (owner 2026-11-24)
            await page.getByTestId('svc-to-onsite').click();
            await page.getByTestId('svc-f-address').fill('הרצל 1, חולון');
            // owner 2026-11-23: the required field is marked, and an empty one is named in Hebrew before anything is sent
            await page.getByTestId('svc-f-what').fill('');
            await page.getByTestId('svc-route-save').click();
            await page.getByText('חסר שדה חובה: «מה לעשות במקום»').waitFor({ timeout: 5000 });
            check('onsite form: the empty required field is named in Hebrew', (await page.getByTestId('svc-routes').innerText()).includes('* שדה חובה'));
            await page.getByTestId('svc-f-what').fill('בדיקת e2e');
            await page.getByTestId('svc-f-notes').fill('לתאם מראש e2e');      // «הערות» at the move (owner 2026-11-25)
            await page.getByTestId('svc-route-save').click();
            await page.getByTestId('svc-route-panels').getByText('ממתינה ליציאה').waitFor();
            check('onsite: the ticket waits for a trip', (await page.getByTestId('svc-card').innerText()).includes('הגעה ללקוח'));
            await page.goto(`${BASE}/service-calls/boards`);
            await page.getByTestId('svc-field').waitFor();
            const item = page.getByTestId('svc-pool-item').filter({ hasText: 'SVE2E00002' });
            // owner 2026-11-23: the ticket opens in the side panel on the same page
            await item.getByTestId('svc-board-open').click();
            await page.getByTestId('svc-peek').waitFor({ timeout: 15000 });
            check('«יציאות לשטח»: the ticket opens beside the board', page.url().includes('/service-calls/boards') && page.url().includes('t=SVE2E00002'));
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-peek').waitFor({ state: 'detached', timeout: 10000 });
            // owner 2026-11-24: from every stage to every stage — «העברה ל…» offers the other routes and the queue (looked at, not chosen)
            await item.getByTestId('svc-move-onsite').click();
            await page.getByTestId('svc-move-to-queue').waitFor();
            check('«יציאות לשטח»: «העברה ל…» — הצעת מחיר / מעבדה / תור', await page.getByTestId('svc-move-to-quote').count() === 1 && await page.getByTestId('svc-move-to-lab').count() === 1 && await page.getByTestId('svc-move-to-onsite').count() === 0);
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-move-to-queue').waitFor({ state: 'detached', timeout: 10000 });
            // «Service Calls Boards» (owner 2026-11-24): the segmented control with counts; a row opens its record beside the board —
            // the stepper and the fields; «פתיחת הקריאה» opens the ticket, Esc goes back to the record, Esc again closes it
            check('boards: the four boards as a segmented control with counts', /יציאות לשטח\s*\d+/.test(await page.getByTestId('svc-board-seg').innerText()));
            await item.locator('p').first().click();
            await page.getByTestId('svc-route-panel').waitFor({ timeout: 10000 });
            check('a pool row opens its record: the stepper, the fields', await page.getByTestId('svc-route-stepper').count() === 1 && (await page.getByTestId('svc-route-fields').innerText()).includes('הרצל 1'));
            check('the record shows the notes typed at the move', (await page.getByTestId('svc-route-notes').innerText()).includes('לתאם מראש e2e'));
            await page.getByTestId('svc-route-open-ticket').click();
            await page.getByTestId('svc-peek').waitFor({ timeout: 15000 });
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-route-panel').waitFor({ timeout: 10000 });
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-route-panel').waitFor({ state: 'detached', timeout: 10000 });
            check('«פתיחת הקריאה» → the ticket; Esc back to the record, Esc closes', true);
            await item.getByRole('checkbox').check();
            check('the picked visit is a dashed draft in the chosen technician\'s lane', await page.getByTestId('svc-plan-draft').count() === 1);
            await page.getByTestId('svc-plan').click();
            await page.getByText(/תוכננו 1 ביקורים/).waitFor();
            await page.getByRole('tab', { name: 'היציאה שלי', exact: true }).click();
            const my = page.getByTestId('svc-my-day');
            await my.getByText('SVE2E00002').waitFor();
            await my.getByTestId('svc-board-open').first().click();
            await page.getByTestId('svc-peek').waitFor({ timeout: 15000 });
            check('«היציאה שלי»: the ticket opens beside the list', page.url().includes('tab=my'));
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-peek').waitFor({ state: 'detached', timeout: 10000 });
            check('«היציאה שלי»: the visit with navigation', (await my.innerText()).includes('ניווט'));
            // «הערות» after the technician is chosen (owner 2026-11-25): only the notes are sent
            const visitN = my.getByTestId('svc-my-visit').filter({ hasText: 'SVE2E00002' });
            await visitN.getByTestId('svc-move-onsite').click();
            await page.getByTestId('svc-board-notes-open').click();
            await page.getByTestId('svc-notes-dialog').waitFor();
            check('«הערות…» opens only the notes', await page.getByTestId('svc-notes-dialog').getByTestId('svc-f-what').count() === 0);
            await page.getByTestId('svc-notes-dialog').getByTestId('svc-f-notes').fill('לתאם מראש e2e · אחרי השיבוץ');
            await page.getByTestId('svc-notes-save').click();
            await visitN.getByText('אחרי השיבוץ').first().waitFor({ timeout: 10000 });
            check('«היציאה שלי»: the notes added after the assignment are on the visit', (await visitN.innerText()).includes('הרצל 1'));
            await my.getByRole('button', { name: 'הגעתי' }).first().click();
            await page.getByTestId('svc-my-timer').waitFor({ timeout: 10000 });
            // owner 2026-11-24: the technician chosen to go out uploads the signed delivery note («תעודת משלוח חתומה») — a fake e2e ticket
            const visit = my.getByTestId('svc-my-visit').filter({ hasText: 'SVE2E00002' });
            await visit.getByTestId('svc-delivery-upload-input').setInputFiles({ name: 'delivery-e2e.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%e2e\n') });
            await visit.getByText('delivery-e2e.pdf').first().waitFor({ timeout: 10000 });
            check('«היציאה שלי»: the signed delivery note is kept with the visit', true);
            await visit.getByRole('button', { name: 'סיכום הביקור', exact: true }).click();
            // owner 2026-11-24: «נפתר במקום» closes the ticket — the button says so; the summary is a dialog («Service Calls v3» look)
            await page.getByTestId('svc-outcome-dialog').waitFor();
            check('the visit summary dialog says it closes the ticket', (await page.getByTestId('svc-outcome-dialog-ok').innerText()).includes('סגירת הקריאה'));
            await page.getByTestId('svc-outcome-dialog-ok').click();
            await visit.getByText('נפתר במקום').first().waitFor();
            check('visit outcome «נפתר במקום»; the timer stopped',
                await page.getByTestId('svc-my-timer').waitFor({ state: 'detached', timeout: 10000 }).then(() => true, () => false));
            await page.getByRole('tab', { name: 'מעבדה', exact: true }).click();
            await page.getByTestId('svc-lab').waitFor();
            const labText = await page.getByTestId('svc-lab').innerText();
            await page.getByRole('tab', { name: 'הצעות מחיר', exact: true }).click();
            await page.getByTestId('svc-quotes').waitFor();
            const quotesText = await page.getByTestId('svc-quotes').innerText();
            // «סימון כנשלחה» (owner 2026-11-25): the dialog takes the Priority number and a PDF — on a mocked quote, cancelled, nothing saved
            await page.route('**/api/service-calls/quotes', r => r.request().method() === 'GET' ? r.fulfill({ json: { steps: { prepare: 'להכנה', sent: 'נשלחה', approved: 'אושרה', declined: 'נדחתה', expired: 'פג תוקף' }, can_write: true,
                quotes: [{ id: 999999901, step: 'prepare', step_label: 'להכנה', description: 'הצעת e2e', amount: 100, preparer: 'e2e', due_date: null, prio_number: null, valid_until: null, sent_at: null, answered_at: null,
                    answer_by: null, answer_how: null, decline_reason: null, next: ['sent'], open: true, can_edit: true, files: [], notes: 'הערת e2e', ticket: { docno: 'SVE2E09999', company: 'e2e', details: 'e2e', vip: false, state: 'quote', path: ['quote'], version: 1 } }] } }) : r.continue());
            await page.goto(`${BASE}/service-calls/boards?tab=quotes`);
            const mq = page.getByTestId('svc-quote-item').filter({ hasText: 'SVE2E09999' });
            await mq.waitFor({ timeout: 10000 });
            check('a quote card shows its notes', (await mq.getByTestId('svc-board-notes').innerText()).includes('הערת e2e'));
            await mq.getByTestId('svc-quote-step-sent').click();
            const sd = page.getByTestId('svc-quote-step-dialog');
            await sd.getByTestId('svc-step-pdf').waitFor();
            await sd.getByTestId('svc-step-pdf-input').setInputFiles({ name: 'quote-e2e.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%e2e\n') });
            check('«סימון כנשלחה»: the Priority number and the PDF in one dialog', await sd.getByTestId('svc-step-prio_number').count() === 1 && (await sd.getByTestId('svc-step-pdf-name').innerText()).includes('quote-e2e.pdf'));
            // owner 2026-11-25: the amount is asked here (not at the move), «בתוקף עד» is a week ahead unless changed
            const week = new Date(Date.now() + 7 * 86400000).toLocaleDateString('en-CA', { timeZone: 'Asia/Jerusalem' });
            check('«סימון כנשלחה»: the amount, «בתוקף עד» a week ahead', (await sd.getByTestId('svc-step-amount').inputValue()) === '100' && (await sd.getByTestId('svc-step-valid_until').inputValue()) === week);
            await sd.getByRole('button', { name: 'ביטול' }).click();
            await sd.waitFor({ state: 'detached', timeout: 10000 }).catch(() => undefined);
            await page.unroute('**/api/service-calls/quotes');
            check('boards «מעבדה» and «הצעות מחיר»: a column per step', ['התקבל', 'הכנה / תיקון', 'מעבדה חיצונית', 'מוכן להחזרה / הספקה'].every(x => labText.includes(x)) && ['להכנה', 'נשלחה', 'פג תוקף'].every(x => quotesText.includes(x)));
            await shot('boards');
            writes.length = 0;
        }

        // «היום שלי» (stage 2c)
        await page.goto(`${BASE}/service-calls/my-day`);
        await page.getByTestId('svc-myday-time').waitFor({ timeout: 20000 });
        check('«היום שלי»: time, tickets, tasks, visits', await page.getByTestId('svc-myday-tickets').count() === 1 && await page.getByTestId('svc-myday-tasks').count() === 1);
        // «לוח המנהל» (stage 2b): tiles, team, «דורש החלטה»; «אני מנהל/ת תורן/ית היום» and back — only when nobody is set today
        await page.goto(`${BASE}/service-calls/dashboard`);
        await page.getByTestId('svc-tiles').waitFor({ timeout: 20000 });
        check('dashboard: tiles, team and «דורש החלטה»', await page.getByTestId('svc-team').count() === 1 && await page.getByTestId('svc-decide').count() === 1);
        // presence (stage 2d): the team on the board, the chip in the header and its menu — looked at, never changed
        check('dashboard: «נוכחות היום»', await page.getByTestId('svc-presence-panel').count() === 1);
        await page.getByTestId('svc-incidents').waitFor({ timeout: 20000 });
        check('dashboard: «תקלות כלליות» (stage 4d; nothing is created here)', await page.getByTestId('svc-incidents').count() === 1);
        check('dashboard: «יומן כללים»', await page.getByTestId('svc-journal').count() === 1);
        // owner 2026-11-24 («Service Calls v3»): the tiles open a filtered queue; «דורש החלטה» opens the ticket beside the board
        check('dashboard: the tiles say they open a filtered queue', (await page.getByTestId('svc-tiles').innerText()).includes('לתור, מסונן'));
        if (await page.getByTestId('svc-decide-row').count()) {
            await page.getByTestId('svc-decide-row').first().click();
            await page.getByTestId('svc-peek').waitFor({ timeout: 15000 });
            check('dashboard: «דורש החלטה» opens the ticket beside the page', page.url().includes('/service-calls/dashboard') && page.url().includes('t='));
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-peek').waitFor({ state: 'detached', timeout: 10000 }).catch(() => undefined);
        }
        // off the shift the chip is the «התחלת יום» button itself (owner 2026-11-23) — never pressed here; on the shift its menu is looked at
        if (await page.getByTestId('svc-presence').getAttribute('data-on-shift') === '0') {
            check('presence: off the shift the chip reads «התחלת יום» (one button, no menu)', (await page.getByTestId('svc-presence').innerText()).includes('התחלת יום'));
        } else {
            await page.getByTestId('svc-presence').click();
            const menu = await page.getByTestId('svc-presence-menu').innerText();
            check('presence menu: the availability / place / «סיום יום»', menu.includes('איפה אני היום') && menu.includes('סיום יום') && !menu.includes('התחלת יום'), menu.replace(/\n/g, ' ').slice(0, 120));
            await page.keyboard.press('Escape');
            await page.getByTestId('svc-presence-menu').waitFor({ state: 'hidden' });
        }
        const dutyNow = (await api('/service-calls/duty')).json;
        if (dutyNow && !dutyNow.days.some(x => x.day === dutyNow.today) && dutyNow.duty_self) {
            await page.getByTestId('svc-duty-me').click();
            await page.getByTestId('svc-duty').getByText(/מנהל תורן היום: (?!לא הוגדר)/).waitFor();
            check('«אני מנהל/ת תורן/ית היום»', true);
            await page.getByTestId('svc-duty').getByRole('button', { name: 'ביטול' }).click();
            await page.getByTestId('svc-duty').getByText('לא הוגדר').waitFor();
            check('the duty cleared again', true);
        }
        writes.length = 0;

        // SLA (stage 3a): the column and «חריגה מ-SLA» (the count the server gives)
        await page.goto(`${BASE}/service-calls`);
        await page.getByTestId('svc-page').waitFor();
        await page.locator('.MuiDataGrid-row').first().waitFor({ timeout: 20000 });
        check('queue: the SLA column', (await page.locator('.MuiDataGrid-columnHeaders').innerText()).includes('SLA'));
        await page.getByTestId('svc-sla-breached').click();
        const slaTotal = (await api('/service-calls/tickets?sla=breached')).json.total;
        const footerSla = async (n) => {
            await page.waitForFunction(x => (document.querySelector('.MuiTablePagination-displayedRows')?.textContent || '').includes(`מתוך ${x}`) || (x === 0 && !document.querySelector('.MuiDataGrid-row')), n, { timeout: 15000 }).catch(() => undefined);
            return n === 0 ? (await page.locator('.MuiDataGrid-row').count()) === 0 : ((await page.locator('.MuiTablePagination-displayedRows').innerText().catch(() => '')) || '').includes(`מתוך ${n}`);
        };
        check('«חריגה מ-SLA» filter', await footerSla(slaTotal), `breached ${slaTotal}`);
        // a link may carry the queue's filters (the dashboard's tiles): applied, then the address keeps only the open ticket
        await page.goto(`${BASE}/service-calls?replied=1`);
        await page.getByTestId('svc-page').waitFor();
        await page.waitForFunction(() => !location.search.includes('replied'), null, { timeout: 10000 }).catch(() => undefined);
        check('a link with a filter: «הלקוח השיב» is on, the address is clean',
            ((await page.getByTestId('svc-replied').getAttribute('class')) || '').includes('MuiChip-filled') && !page.url().includes('replied'));
        // «הסכמי שירות»: the page and the form (opened, never saved — an agreement is never deleted)
        await page.getByTestId('svc-agreements-link').click();
        await page.getByTestId('svc-agreements').waitFor({ timeout: 20000 });
        check('agreements page: agreements and plans', (await page.getByTestId('svc-agreements').innerText()).includes('תוכניות'));
        await page.getByTestId('svc-agreement-new').click();
        await page.getByTestId('svc-agreement-form').waitFor();
        check('agreement form: plan, dates, targets per level', await page.getByTestId('svc-terms-critical-response').count() === 1 && (await page.getByTestId('svc-agreement-form').innerText()).includes('בתוקף מ'));
        await page.getByRole('button', { name: 'ביטול' }).click();
        await shot('agreements');
        // the lab's intake receipt (5a-2): only when the dev lab has a device; looked at, not printed
        const labJobs = ((await api('/service-calls/lab')).json?.jobs || []);
        if (labJobs.length) {
            await page.goto(`${BASE}/service-calls/boards?tab=lab`);
            await page.getByTestId('svc-lab-receipt').first().waitFor({ timeout: 20000 });
            await page.getByTestId('svc-lab-receipt').first().click();
            await page.getByTestId('svc-receipt').waitFor();
            check('lab receipt: the number and a QR code', (await page.getByTestId('svc-receipt').locator('img').count()) === 1);
            await page.getByRole('button', { name: 'סגירה' }).click();
        }
        // «דוחות» (stage 3c): the numbers and the tickets behind one of them (no export — it is audited)
        await page.goto(`${BASE}/service-calls/reports`);
        await page.getByTestId('svc-report-received').waitFor({ timeout: 30000 });
        const rep = (await api('/service-calls/reports/summary')).json;
        check('reports: «נפתחו» as the server counts', (await page.getByTestId('svc-report-received').innerText()).includes(String(rep.totals.received)), String(rep.totals.received));
        check('reports: backlog, SLA and technicians sections', await page.getByTestId('svc-report-backlog').count() === 1 && await page.getByTestId('svc-report-sla').count() === 1 && await page.getByTestId('svc-report-technicians').count() === 1);
        await page.getByTestId('svc-report-received').click();
        await page.getByTestId('svc-report-drill').waitFor();
        await page.waitForFunction(() => !document.querySelector('[data-testid="svc-report-drill"] .MuiCircularProgress-root'), null, { timeout: 30000 });
        const drillRows = await page.getByTestId('svc-report-drill').locator('tbody tr').count();
        check('reports: «נפתחו» opens its tickets', drillRows === Math.min(rep.totals.received, 500) || (rep.totals.received === 0 && drillRows === 0), `${drillRows} rows / ${rep.totals.received}`);
        await page.getByRole('button', { name: 'סגירה' }).click();
        await shot('reports');
        // a call of the journal → its open tickets (stage 4a): only when the dev journal has a call I may see (read only — no «קישור»)
        const tpCall = ((await api('/telephony/calls?scope=all&page_size=5')).json?.items || []).find(x => x.direction !== 'internal');
        if (tpCall) {
            await page.goto(`${BASE}/service-calls?call=${tpCall.id}`);
            await page.getByTestId('svc-call-tickets').waitFor({ timeout: 20000 });
            await page.waitForFunction(() => !document.querySelector('[data-testid="svc-call-tickets"] .MuiCircularProgress-root'), null, { timeout: 20000 });
            check('a call → «קריאות פתוחות לשיחה»', (await page.getByTestId('svc-call-tickets').innerText()).length > 0);
            await page.getByRole('button', { name: 'סגירה' }).click();
        }
        // «תיק לקוח» → «קריאות שירות» / «הסכם שירות» (stage 3b): a company that has tickets
        const withCo = ((await api('/service-calls/tickets?page_size=50&active=true')).json.rows || []).find(r => r.company_id);
        if (withCo) {
            await page.goto(`${BASE}/portfolio/${withCo.company_id}/service-calls`);
            await page.getByTestId('svc-company').waitFor({ timeout: 20000 });
            const co = await page.getByTestId('svc-company').innerText();
            check('company tab: tiles, SLA, worked time, tickets', co.includes('פתוחות') && co.includes('עמידה ביעדים') && co.includes('זמן עבודה') && co.includes('הקריאות'));
            await page.getByRole('tab', { name: 'הסכם שירות' }).click();
            await page.getByTestId('svc-agreements').waitFor({ timeout: 20000 });
            check('company «הסכם שירות» tab (no plans list there)', await page.getByTestId('svc-plans').count() === 0);
            await shot('company');
        } else check('a ticket linked to a company', false, 'none of the open tickets has a company');

        // «מסך טלוויזיה» (stage 2d): a screen of its own, without the portal's menus
        await page.goto(`${BASE}/service-calls/tv`);
        await page.getByTestId('svc-tv-unassigned').waitFor({ timeout: 20000 });
        check('TV screen: tiles, no portal header', await page.getByTestId('help-link').count() === 0 && (await page.getByTestId('svc-tv').innerText()).includes('מחכות למטפל'));
        await shot('tv');

        // the settings in the modules hub (looked at, never saved)
        await page.goto(`${BASE}/admin/modules/service_calls`);
        await page.getByTestId('svc-sync').waitFor({ timeout: 20000 });
        const from = await page.getByTestId('svc-monitor-from').inputValue();
        check('settings: «מעקב מתאריך» is shown', /^\d{4}-\d{2}-\d{2}$/.test(from), from);
        check('settings: the last read from Priority', (await page.getByTestId('svc-last-sync').innerText()).includes('רשימה מלאה') || (await page.getByTestId('svc-last-sync').innerText()).includes('שינויים'));
        await page.getByRole('tab', { name: 'בריאות הסנכרון' }).click();
        await page.getByTestId('svc-health').waitFor();
        check('«בריאות הסנכרון»: checks and the history import (not pressed — it reads Priority)',
            await page.getByTestId('svc-health-last').count() === 1 && await page.getByTestId('svc-history').count() === 1);
        await page.getByRole('tab', { name: 'שעות עבודה' }).click();
        await page.getByTestId('svc-calendar').waitFor();
        check('calendar: seven days', await page.locator('[data-testid^="svc-day-"]').count() === 7);
        check('calendar: «הוספת חגים לשנה» (not pressed)', await page.getByTestId('svc-holidays-add').count() === 1);
        await page.getByRole('tab', { name: 'SLA', exact: true }).click();
        await page.getByTestId('svc-sla-settings').waitFor();
        check('settings: «SLA» — the default and VIP policies', await page.getByTestId('svc-sla-policy-default').count() === 1 && await page.getByTestId('svc-sla-policy-vip').count() === 1);
        await page.getByRole('tab', { name: 'סטטוסים' }).click();
        await page.getByTestId('svc-status-map').waitFor();
        check('status map lists «תחילת טיפול»', (await page.getByTestId('svc-status-map').innerText()).includes('תחילת טיפול'));
        check('rules: VIP by call type and «עוד לא שובץ»', (await page.getByTestId('svc-rules').innerText()).includes('מעבדה'));
        await page.getByRole('tab', { name: 'טכנאים' }).click();
        await page.getByTestId('svc-technicians').waitFor();
        check('technicians: users and the logins seen', (await page.getByTestId('svc-technicians').innerText()).includes('שם המשתמש ב-Priority'));
        await page.getByRole('tab', { name: "צ'ק-ליסטים" }).click();
        await page.getByTestId('svc-checklists').waitFor();
        await page.getByRole('tab', { name: 'פעולות מוכנות' }).click();
        await page.getByTestId('svc-actions-settings').waitFor();
        check("settings: «צ'ק-ליסטים» and «פעולות מוכנות» tabs", true);
        await page.getByRole('tab', { name: 'כללים אוטומטיים' }).click();
        await page.getByTestId('svc-auto-rules').waitFor();
        check('settings: «כללים אוטומטיים» lists the rules', (await page.getByTestId('svc-auto-rules').innerText()).includes('קריאה בלי תנועה'));
        await page.getByRole('tab', { name: 'אפשרויות' }).click();
        await page.getByTestId('svc-options-ai').waitFor();
        check('settings: «אפשרויות» → «עדכון ללקוח וסקר שביעות רצון»', await page.getByTestId('svc-options-notify').count() === 1);
        check('settings: «אפשרויות» → «Claude בקריאות» (looked at, not switched)', (await page.getByTestId('svc-options-ai').innerText()).includes('הצעה בלבד'));
        await shot('settings');
        // the public survey page (5c-3): no menus; a link that does not exist says so (read-only, nothing answered)
        await page.goto(`${BASE}/survey/${'A'.repeat(43)}`);
        await page.getByTestId('survey-page').getByText('הקישור לא תקין').waitFor({ timeout: 15000 });
        check('survey page: public, without the portal menus; a bad link → «הקישור לא תקין»', await page.locator('header').count() === 0);
        check('nothing was written', writes.length === 0, writes.join(' | '));
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
    } catch (e) {
        try { ticket('del'); } catch { /* best effort */ }
        if (String(e) !== 'Error: module off') check('unexpected error', false, String(e));
        await shot('error');
    } finally {
        try { ticket('del'); } catch { /* best effort */ }
        await browser.close();
        console.log(`${results.filter(Boolean).length}/${results.length} passed`);
        process.exit(results.every(Boolean) ? 0 : 1);
    }
})();
