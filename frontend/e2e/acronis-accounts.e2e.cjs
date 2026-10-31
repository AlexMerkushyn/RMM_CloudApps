/*
 * E2E: several Acronis customers (accounts) of one company in «תיק לקוח» → Acronis (components/Acronis/AcrMonitor.tsx PortfolioAcronis, docs/acronis/README.md).
 *   E2E_TOKEN=<JWT of a Creator> node e2e/acronis-accounts.e2e.cjs — a temporary company is linked to 2 free customers (a portal link only; nothing is
 *   written to Acronis) and unlinked / deleted at the end. Run with env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY.
 */
const { chromium } = require('playwright-core');
const BASE=process.env.E2E_BASE||'http://127.0.0.1', TOKEN=process.env.E2E_TOKEN, H={Authorization:`Bearer ${TOKEN}`,'Content-Type':'application/json'};
const call=async(m,p,b)=>{const r=await fetch(`${BASE}/api${p}`,{method:m,headers:H,body:b?JSON.stringify(b):undefined});return {status:r.status,json:await r.json().catch(()=>null)}};
let ok=true; const check=(n,v,x='')=>{if(!v)ok=false;console.log(`${v?'PASS':'FAIL'}  ${n} ${x}`)};
(async()=>{
  const name=`e2e-acr-${Date.now()}`; const c=(await call('POST','/companies/',{name,slug:name})).json;
  try{
    const links=(await call('GET','/acronis/links')).json.map(l=>l.tenant_uuid);
    const custs=(await call('GET','/acronis/customers')).json.filter(x=>x.kind==='customer'&&!links.includes(x.uuid)).slice(0,3);
    check('have free customers', custs.length>=3);
    check('link 1', (await call('PUT','/acronis/links',{company_id:c.id,tenant_uuid:custs[0].uuid})).status===200);
    const b=await chromium.launch({executablePath:process.env.E2E_CHROME||'/usr/bin/google-chrome',args:['--no-sandbox']}); const p=await (await b.newContext({viewport:{width:1400,height:900}})).newPage();
    const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
    await p.addInitScript(t=>localStorage.setItem('token',t),TOKEN);
    await p.goto(`${BASE}/portfolio/${c.id}/acronis`);
    await p.getByTestId('acr-accounts').waitFor({timeout:20000});
    check('one card', await p.getByTestId('acr-account-card').count()===1);
    await p.getByTestId('acr-add-account').click();
    await p.getByTestId('acr-add-picker').getByRole('combobox').click();
    await p.getByRole('option').filter({hasText:custs[1].name}).first().click();
    await p.waitForFunction(()=>document.querySelectorAll('[data-testid=acr-account-card]').length===2,null,{timeout:10000});
    check('two cards after adding', await p.getByTestId('acr-account-card').count()===2);
    await p.waitForFunction(()=>document.querySelectorAll('[data-testid=acr-account-card]')[1]?.getAttribute('data-selected')==='true',null,{timeout:5000}).catch(()=>{});
    check('new one selected', (await p.getByTestId('acr-account-card').nth(1).getAttribute('data-selected'))==='true');
    // the account of another company is refused
    const c2=(await call('POST','/companies/',{name:name+'b',slug:name+'b'})).json;
    const r=await call('PUT','/acronis/links',{company_id:c2.id,tenant_uuid:custs[1].uuid});
    check('same customer to another company -> 409', r.status===409, r.json?.detail?.slice(0,40));
    await call('DELETE',`/companies/${c2.id}`);
    p.on('dialog',d=>d.accept());
    await p.getByTestId('acr-account-card').nth(0).getByTestId('acr-account-unlink').click();
    await p.waitForFunction(()=>document.querySelectorAll('[data-testid=acr-account-card]').length===1,null,{timeout:10000});
    check('one left after unlink', await p.getByTestId('acr-account-card').count()===1);
    check('no page errors', errs.length===0, errs.join('|'));
    await b.close();
  } finally { await call('PUT','/acronis/links',{company_id:c.id,tenant_uuid:null}); await call('DELETE',`/companies/${c.id}`); }
  process.exit(ok?0:1);
})();
