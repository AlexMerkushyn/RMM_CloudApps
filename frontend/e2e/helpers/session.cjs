// The portal's session is an httpOnly cookie (security audit 2026-11-06): an e2e script signs a page in by putting the token
// it got from /api/auth/token into the browser context's cookie jar (nothing is stored in localStorage any more).
async function signIn(pageOrContext, token) {
    const ctx = typeof pageOrContext.context === 'function' ? pageOrContext.context() : pageOrContext;
    await ctx.addCookies(['localhost', '127.0.0.1'].map(domain => ({ name: 'portal_session', value: token, domain, path: '/' })));
}
module.exports = { signIn };
