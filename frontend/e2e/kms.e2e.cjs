/*
 * End-to-end test of «מאגר מידע פנימי» (pages/InternalKmsPage.tsx, components/InternalKms/*, docs/INTERNAL_KMS.md).
 *   E2E_TOKEN=<Creator JWT> E2E_BASE=http://127.0.0.1 node e2e/kms.e2e.cjs        (optional E2E_CHROME, E2E_SHOTS)
 * Creator has kms.general and kms.approve. Creates «e2e kms …» articles and removes them (also from the trash) at the end.
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
const SHOTS = process.env.E2E_SHOTS;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const api = async (method, url, body) => {
    const r = await fetch(`${BASE}/api${url}`, { method, headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, body: await r.json().catch(() => null) };
};

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1500, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
    const shot = async n => SHOTS && page.screenshot({ path: `${SHOTS}/kms-${n}.png` });
    try {
        await page.goto(`${BASE}/internal-kms`);
        await page.getByTestId('kms-home').waitFor({ timeout: 20000 });
        // in the user menu (the user icon), not in the main navigation — the owner's choice 2026-10-09
        await page.getByRole('button', { name: 'account of current user' }).click();
        check('menu: «מאגר מידע פנימי» in the user menu', await page.getByTestId('menu-kms').count() === 1);
        await page.keyboard.press('Escape');
        // the general tab works (it was not clickable inside a PermissionGuard)
        await page.getByTestId('kms-tab-general').click();
        await page.waitForURL(/zone=general/);
        await page.getByTestId('kms-home').getByText('הידע הכללי של הארגון').waitFor();
        check('tab «כללי» opens the general zone', true);
        await page.getByTestId('kms-tab-personal').click();
        await page.getByTestId('kms-home').getByText('הידע האישי שלי').waitFor();

        // a personal script: the kind starts a code block
        await page.getByTestId('kms-home').getByRole('button', { name: /חדש|יצירת הראשון/ }).first().click();
        await page.getByTestId('kms-title').fill('e2e kms סקריפט ניקוי');
        await page.getByTestId('kms-kind-script').click();
        await page.locator('.ProseMirror pre').first().waitFor({ timeout: 5000 });
        check('script: starts with a code block', true);
        await page.locator('.ProseMirror pre').first().click();
        await page.keyboard.type('Get-ChildItem C:\\Temp | Remove-Item');
        await page.getByTestId('kms-save').click();
        await page.getByTestId('kms-view').waitFor();
        check('saved and shown with its kind', await page.getByTestId('kms-view').getByText('סקריפט').count() >= 1
            && await page.getByTestId('kms-view').locator('pre').count() >= 1);
        await shot('script');

        // search everywhere (personal + general) from the page header
        await page.getByTestId('kms-search-all').fill('סקריפט ניקוי');
        await page.getByRole('option', { name: /e2e kms סקריפט ניקוי/ }).first().waitFor({ timeout: 8000 });
        check('search everywhere finds it with its zone', await page.getByRole('option', { name: /אישי/ }).count() >= 1);
        await page.keyboard.press('Escape');

        // favorite
        await page.getByTestId('kms-favorite').click();
        await page.getByText('נוסף למועדפים').waitFor();
        const favs = (await api('GET', '/kms/favorites')).body;
        check('favorite saved', favs.some(a => a.title === 'e2e kms סקריפט ניקוי'));

        // ask to move it to the general zone
        await page.getByTestId('kms-promote').click();
        await page.getByTestId('kms-promote-dialog').getByLabel('הערה למאשר').fill('שימושי לכולם');
        await page.getByTestId('kms-promote-send').click();
        await page.getByTestId('kms-promotion-pending').waitFor();
        check('request sent: «waiting» on the article', true);

        // the approver's tab: badge and approve
        await page.goto(`${BASE}/internal-kms?requests=1`);
        await page.getByTestId('kms-promotions').waitFor();
        const req = page.getByTestId('kms-promotion').filter({ hasText: 'e2e kms סקריפט ניקוי' });
        await req.waitFor();
        await req.getByTestId('kms-approve').click();
        await page.getByTestId('kms-decide').click();
        await page.getByText('אושר — המאמר נמצא עכשיו באזור הכללי').waitFor();
        const general = (await api('GET', '/kms/tree?zone=general')).body.articles.find(a => a.title === 'e2e kms סקריפט ניקוי');
        check('approved: a copy in the general zone, same kind', !!general && general.kind === 'script');
        await shot('approved');

        // copy back to personal, history
        await page.goto(`${BASE}/internal-kms?zone=general&open=${general.id}`);
        await page.getByTestId('kms-view').waitFor();
        await page.getByTestId('kms-copy-personal').click();
        await page.getByText('נוצר עותק באזור האישי').waitFor();
        const mine = (await api('GET', '/kms/tree?zone=personal')).body.articles.filter(a => a.title === 'e2e kms סקריפט ניקוי');
        check('copy to personal', mine.length === 2);
        await page.getByTestId('kms-edit').click();
        await page.getByTestId('kms-title').fill('e2e kms סקריפט ניקוי v2');
        await page.getByTestId('kms-save').click();
        await page.getByTestId('kms-view').waitFor();
        await page.getByRole('button', { name: 'היסטוריה' }).click();
        await page.getByTestId('kms-history').getByText('גרסה 1').waitFor();
        await page.getByTestId('kms-history').getByText('גרסה 1').click();
        await page.getByRole('dialog').getByText('e2e kms סקריפט ניקוי', { exact: false }).first().waitFor();
        check('history: a version with a preview', true);
        await page.keyboard.press('Escape');

        // read & approve: a general article asks me to read it; a question, then approve; the tracker shows it
        const me = (await api('GET', '/auth/me')).body;
        const ask = (await api('POST', '/kms/articles', { zone: 'general', title: 'e2e kms נוהל לאישור', content: '<p>לקרוא ולאשר</p>',
            requires_read_confirmation: true, assignees: [me.id], confirm_due_at: '2099-12-31' })).body;
        await page.goto(`${BASE}/internal-kms?zone=general&open=${ask.id}`);
        await page.getByTestId('kms-answer').waitFor({ timeout: 15000 });
        await page.getByTestId('kms-ask').click();
        await page.getByTestId('kms-question').fill('למי לפנות אם יש תקלה?');
        await page.getByTestId('kms-question-send').click();
        await page.getByTestId('kms-answer').getByText('שאלת:').waitFor();
        await page.getByTestId('kms-confirmations').getByText('שאל/ה').waitFor();
        check('read & approve: a question goes to the requester and is shown', true);
        await page.getByTestId('kms-confirm-read').click();
        await page.getByTestId('kms-confirmations').getByText('אישרו 1 מתוך 1').waitFor();
        check('read & approve: approved, the requester sees who approved', await page.getByTestId('kms-answer').count() === 0);
        await page.goto(`${BASE}/internal-kms?confirmations=1`);
        await page.getByTestId('kms-tracker').waitFor();
        check('tracker «אישורי קריאה» lists it', await page.getByTestId('kms-tracker-row').filter({ hasText: 'e2e kms נוהל לאישור' }).getByText('אישרו 1/1').count() === 1);
        await shot('tracker');
        // the optional quiz: a wrong answer is refused, all right — approved
        const quizArt = (await api('POST', '/kms/articles', { zone: 'general', title: 'e2e kms נוהל עם בוחן', content: '<p>הפורט הוא 443</p>',
            requires_read_confirmation: true, assignees: [me.id], confirm_quiz: [{ q: 'מה הפורט?', options: ['80', '443'], correct: 1 }] })).body;
        await page.goto(`${BASE}/internal-kms?zone=general&open=${quizArt.id}`);
        await page.getByTestId('kms-answer').waitFor({ timeout: 15000 });
        await page.getByTestId('kms-confirm-read').click();
        await page.getByTestId('kms-quiz').waitFor();
        await page.getByTestId('kms-quiz-answer-0-0').click();
        await page.getByTestId('kms-quiz-submit').click();
        await page.getByTestId('kms-quiz').getByText(/לא נכון/).waitFor();
        check('quiz: a wrong answer does not approve', (await api('GET', `/kms/articles/${quizArt.id}/my-status`)).body.needs_confirmation === true);
        await page.getByTestId('kms-quiz-answer-0-1').click();
        await page.getByTestId('kms-quiz-submit').click();
        await page.getByText('כל התשובות נכונות — האישור נשמר').waitFor();
        check('quiz: all right — approved', (await api('GET', `/kms/articles/${quizArt.id}/my-status`)).body.needs_confirmation === false);

        // the user menu
        await page.goto(`${BASE}/internal-kms`);
        await page.getByTestId('kms-home').waitFor();

        // personal delete → trash → restore
        const one = mine[0];
        await api('DELETE', `/kms/articles/${one.id}`);
        const trash = (await api('GET', '/kms/trash?zone=personal')).body;
        check('personal delete goes to the trash', trash.some(a => a.id === one.id && a.deleted_at));
        check('restore from the trash', (await api('POST', `/kms/trash/${one.id}/restore`)).status === 200);
        check('no page errors', errors.length === 0, errors.join(' | '));
    } catch (e) {
        check('unexpected error', false, String(e).slice(0, 400));
        await shot('error');
    } finally {
        for (const zone of ['personal', 'general']) {
            const t = (await api('GET', `/kms/tree?zone=${zone}`)).body;
            for (const a of (t?.articles || []).filter(a => a.title.startsWith('e2e kms'))) await api('DELETE', `/kms/articles/${a.id}`);
            const tr = (await api('GET', `/kms/trash?zone=${zone}`)).body || [];
            for (const a of tr.filter(a => a.title.startsWith('e2e kms'))) await api('DELETE', `/kms/trash/${a.id}`);
        }
        await browser.close();
        console.log(`${results.filter(Boolean).length}/${results.length} passed`);
        process.exit(results.every(Boolean) ? 0 : 1);
    }
})();
