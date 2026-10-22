/*
 * Users (owner 2026-10-22): several groups per user, the profile (icons / photo, phone, city…), the group editor's folded
 * categories with a search, «שכחתי סיסמה» on the login page, the recipients pickers.
 *   E2E_TOKEN=<JWT of a Creator> E2E_BASE=http://127.0.0.1 node e2e/users-profile.e2e.cjs
 * A temporary user and group «e2e-users-<ts>» are created through the API and removed; the Creator's own profile is put
 * back as it was; «שכחתי סיסמה» is tried only with a login that does not exist (no e-mail goes out).
 */
const { chromium } = require('playwright-core');
const BASE = process.env.E2E_BASE || 'http://127.0.0.1';
const TOKEN = process.env.E2E_TOKEN;
if (!TOKEN) { console.error('E2E_TOKEN is required'); process.exit(2); }
const results = [];
const check = (name, ok, extra = '') => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? ` — ${extra}` : ''}`); };
const H = { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' };
const call = async (method, path, body) => {
    const r = await fetch(`${BASE}/api${path}`, { method, headers: H, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, json: await r.json().catch(() => null) };
};

(async () => {
    const ts = Date.now();
    const me = (await call('GET', '/auth/me')).json;
    const keep = { phone: me.phone || '', city: me.city || '', address: me.address || '', gender: me.gender || '', avatar: me.avatar || '' };
    const groups = (await call('GET', '/rbac/groups')).json;
    const g1 = (await call('POST', '/rbac/groups', { name: `e2e-users-${ts}`, permissions: { 'portfolio.kb': 'read' } })).json;
    const other = groups.find(g => !g.is_superuser);
    const u = (await call('POST', '/users/', { username: `e2e-users-${ts}`, email: `e2e-users-${ts}@example.com`, password: 'E2e-Temp-Pass-2026x',
        group_ids: [g1.id, other.id], group_id: g1.id, send_email: false })).json;
    const browser = await chromium.launch({ executablePath: process.env.E2E_CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1400, height: 950 }, locale: 'he-IL' });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    try {
        // «שכחתי סיסמה» — signed out
        await page.goto(`${BASE}/login`);
        await page.getByTestId('login-forgot').click();
        await page.getByTestId('forgot-login').fill(`nobody-${ts}`);
        await page.getByTestId('forgot-send').click();
        const msg = await page.getByTestId('forgot-dialog').locator('.MuiAlert-message').innerText({ timeout: 10000 });
        check('login: «שכחתי סיסמה» answers the same way for anyone', msg.includes('מנהל המערכת קיבל הודעה'), msg);

        await page.addInitScript(t => localStorage.setItem('token', t), TOKEN);
        // the users list: a user in two groups
        await page.goto(`${BASE}/users`);
        const row = page.locator('tr', { hasText: `e2e-users-${ts}` });
        await row.waitFor({ timeout: 15000 });
        const chips = await row.getByTestId('user-groups').locator('.MuiChip-label').allInnerTexts();
        check('users: both groups on the row', chips.includes(`e2e-users-${ts}`) && chips.includes(other.name), chips.join(' | '));
        await row.getByRole('button', { name: 'עריכה' }).click().catch(async () => { await row.locator('button').first().click(); });
        await page.getByTestId('avatar-picker').waitFor();
        check('users: the dialog has several groups and the profile', await page.getByText(`${`e2e-users-${ts}`} (ראשית)`).count() === 1
            && await page.getByTestId('avatar-robot').count() === 1);
        await page.getByTestId('avatar-robot').click();
        await page.getByLabel('עיר').fill('חיפה');
        await page.getByRole('button', { name: 'שמור' }).click();
        await page.waitForTimeout(1200);
        const after = (await call('GET', '/users/')).json.find(x => x.id === u.id);
        check('users: avatar and city saved', after.avatar === 'icon:robot' && after.city === 'חיפה', JSON.stringify({ a: after.avatar, c: after.city }));

        // my profile
        await page.getByRole('button', { name: 'account of current user' }).first().click();
        await page.getByTestId('menu-profile').click();
        await page.getByTestId('profile-dialog').waitFor();
        await page.getByTestId('avatar-fox').click();
        await page.getByTestId('profile-city').fill('תל אביב');
        await page.getByTestId('profile-save').click();
        await page.waitForTimeout(1200);
        const me2 = (await call('GET', '/auth/me')).json;
        check('profile: my icon and city', me2.avatar === 'icon:fox' && me2.city === 'תל אביב', JSON.stringify({ a: me2.avatar, c: me2.city }));
        check('header: the picture instead of the plain icon', (await page.locator('header').innerText()).includes('🦊'));

        // the group editor: folded categories, a search
        await page.goto(`${BASE}/users`);
        await page.getByRole('button', { name: 'קבוצות והרשאות' }).click();
        await page.getByRole('dialog').getByRole('combobox').first().click();
        await page.getByRole('option', { name: `e2e-users-${ts}` }).click();
        await page.getByTestId('rbac-search').waitFor();
        const cats = page.locator('[data-testid^="rbac-cat-"]');
        const folded = await page.getByRole('dialog').locator('.MuiToggleButtonGroup-root').count();
        check('groups: categories folded at first', await cats.count() >= 3 && folded === 0, `${await cats.count()} / ${folded}`);
        await cats.first().locator('[role=button]').first().click();
        check('groups: a click opens a category', await page.getByRole('dialog').locator('.MuiToggleButtonGroup-root').count() >= 1);
        await page.getByTestId('rbac-search').fill('גיבוי');
        const shown = await cats.count();
        check('groups: the search leaves only matching categories, open', shown >= 1 && shown < 4
            && await page.getByRole('dialog').getByText(/גיבוי/).count() >= 1, String(shown));
        await page.keyboard.press('Escape');

        // the recipients pickers
        await page.goto(`${BASE}/admin/mail`);
        await page.getByTestId('mail-password-help').waitFor({ timeout: 15000 });
        await page.getByTestId('password-help-recipients').click();
        check('mail: «שכחתי סיסמה» recipients picked from the users', await page.getByRole('option').count() >= 1);
        await page.keyboard.press('Escape');
        await page.goto(`${BASE}/feedback`);
        await page.getByRole('button', { name: 'נמעני המייל' }).click();
        await page.getByTestId('feedback-recipients').waitFor({ timeout: 10000 }).catch(() => undefined);
        check('feedback: the recipients picker', await page.getByTestId('feedback-recipients').count() === 1);
    } catch (e) {
        check('no exception', false, String(e).slice(0, 400));
    } finally {
        check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
        await browser.close();
        await call('PUT', '/users/me', keep);
        if (u?.id) await call('DELETE', `/users/${u.id}`);
        if (g1?.id) await call('DELETE', `/rbac/groups/${g1.id}`);
        const failed = results.filter(x => !x).length;
        console.log(`\n${results.length - failed}/${results.length} passed`);
        process.exit(failed ? 1 : 0);
    }
})();
