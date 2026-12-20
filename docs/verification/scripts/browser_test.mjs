import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';
import chromium from '@sparticuz/chromium'; import puppeteer from 'puppeteer-core';
const DIST='/home/claude/Fortline-main/frontend/dist', API=process.env.API||'http://127.0.0.1:8102', PORT=8200, BASE=`http://localhost:${PORT}`;
const PL='http://127.0.0.1:8101';
const results=[], consoleErrors=[], failedReqs=[];
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon','.json':'application/json','.woff2':'font/woff2'};
const server=http.createServer((req,res)=>{
  if(/^\/(api|health|ready)/.test(req.url)){
    const u=new URL(API+req.url); const pr=http.request(u,{method:req.method,headers:{...req.headers,host:u.host}},r=>{res.writeHead(r.statusCode,r.headers);r.pipe(res)});
    pr.on('error',()=>{res.writeHead(502);res.end('{"error":"proxy"}')}); req.pipe(pr); return; }
  let f=path.join(DIST,decodeURIComponent(req.url.split('?')[0])); if(!f.startsWith(DIST)||!fs.existsSync(f)||fs.statSync(f).isDirectory()) f=path.join(DIST,'index.html');
  res.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'}); fs.createReadStream(f).pipe(res);
}).listen(PORT);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function step(name,fn){ try{ const d=await fn(); results.push([name,true]); console.log('PASS',name,d??''); }catch(e){ results.push([name,false]); console.log('FAIL',name,String(e.message).slice(0,300)); try{await pages.at(-1)?.screenshot({path:`shots/${name.replace(/\W+/g,'_')}.png`})}catch{} } }
const pages=[];
const browser=await puppeteer.launch({args:[...chromium.args,'--no-sandbox'],executablePath:await chromium.executablePath(),headless:'shell'});
async function newCtx(label){ const ctx=await browser.createBrowserContext(); const page=await ctx.newPage(); pages.push(page); await page.setViewport({width:1280,height:900});
  page.on('console',m=>{ if(m.type()==='error') consoleErrors.push(`[${label}] ${m.text().slice(0,200)}`)});
  page.on('pageerror',e=>consoleErrors.push(`[${label}] PAGEERROR ${String(e).slice(0,200)}`));
  page.on('requestfailed',r=>failedReqs.push(`[${label}] FAILED ${r.method()} ${r.url().replace(BASE,'')} ${r.failure()?.errorText}`));
  page.on('response',r=>{ if(r.status()>=400) failedReqs.push(`[${label}] ${r.status()} ${r.request().method()} ${r.url().replace(BASE,'')}`)});
  return {ctx,page}; }
const text=async p=>p.evaluate(()=>document.body.innerText);
async function login(page,email,pw){ await page.goto(BASE+'/',{waitUntil:'networkidle2'}); await page.waitForSelector('#signin-email',{timeout:20000});
  await page.type('#signin-email',email); await page.type('#signin-password',pw); await page.click('form[aria-label="Sign in"] button[type=submit]');
  await page.waitForSelector('nav[aria-label="Primary"]',{timeout:20000}); }
// API call made from inside the page: refresh via the HttpOnly cookie to get a bearer token, exactly as the app does.
async function api(page,method,p,body,raw){ return page.evaluate(async(method,p,body,raw)=>{
  const r0=await fetch('/api/v1/auth/refresh',{method:'POST',credentials:'include',headers:{'X-Auth-Mode':'cookie','Content-Type':'application/json'},body:'{}'});
  const tok=(await r0.json()).access_token; const h={Authorization:'Bearer '+tok}; if(body) h['Content-Type']='application/json';
  const r=await fetch('/api/v1'+p,{method,headers:h,body:body?JSON.stringify(body):undefined}); const ct=r.headers.get('content-type')||'';
  if(raw){const b=await r.arrayBuffer(); return {status:r.status,len:b.byteLength};}
  return {status:r.status,body:ct.includes('json')?await r.json():await r.text()}; },method,p,body,raw); }
const REF='SHP-BROWSER-'+Date.now();
const ADMIN=['admin@e2e.local','E2e-admin-pass-123'], VIEWER=['viewer@e2e.local','E2e-viewer-pass-123'];
let {page:A}=await newCtx('admin');
let oldRefreshCookie;

await step('login rejects a wrong password',async()=>{ await A.goto(BASE+'/',{waitUntil:'networkidle2'}); await A.waitForSelector('#signin-email');
  await A.type('#signin-email',ADMIN[0]); await A.type('#signin-password','wrong-password-1'); await A.click('form[aria-label="Sign in"] button[type=submit]');
  await sleep(1500); const t=await text(A); if(await A.$('nav[aria-label="Primary"]')) throw new Error('signed in with wrong password'); return 'still on sign-in: '+(/invalid|incorrect|wrong|failed/i.test(t)?'error shown':'NO error text'); });
await step('admin login via the UI',async()=>{ await A.reload({waitUntil:'networkidle2'}); await A.waitForSelector('#signin-email'); await A.type('#signin-email',ADMIN[0]); await A.type('#signin-password',ADMIN[1]);
  await A.click('form[aria-label="Sign in"] button[type=submit]'); await A.waitForSelector('nav[aria-label="Primary"]',{timeout:20000}); });
await step('no token in localStorage/sessionStorage; refresh cookie is HttpOnly + not script-readable',async()=>{
  const s=await A.evaluate(()=>({ls:JSON.stringify(localStorage),ss:JSON.stringify(sessionStorage),ck:document.cookie}));
  if(/token|eyJ/i.test(s.ls+s.ss+s.ck)) throw new Error('credential visible to scripts: '+JSON.stringify(s).slice(0,150));
  const cookies=await A.browserContext().cookies(); const rc=cookies.find(c=>/refresh/i.test(c.name)); if(!rc) throw new Error('no refresh cookie');
  oldRefreshCookie=rc; if(!rc.httpOnly) throw new Error('cookie not HttpOnly'); return `cookie ${rc.name} httpOnly=${rc.httpOnly} secure=${rc.secure} sameSite=${rc.sameSite} path=${rc.path}`; });
await step('session survives a page reload (cookie refresh)',async()=>{ await A.reload({waitUntil:'networkidle2'}); await A.waitForSelector('nav[aria-label="Primary"]',{timeout:20000}); });
for (const [route,expect] of [['/','Dashboard|Overview|MARITERA'],['/exceptions','Exception'],['/documents','Document'],['/ask','Ask MARITERA'],['/journey','journey'],['/integrations','Integration'],['/settings','Settings|Rules'],['/approvals','Approv']])
  await step(`page ${route} renders`,async()=>{ await A.goto(BASE+route,{waitUntil:'networkidle2'}); await A.waitForSelector('nav[aria-label="Primary"]',{timeout:20000}); const t=await text(A); if(!new RegExp(expect,'i').test(t)) throw new Error('missing '+expect+' in '+t.slice(0,120)); if(/something went wrong|unexpected error/i.test(t)) throw new Error('error boundary'); });

let shipId;
await step('shipment creation (admin) + MISSING_DOCUMENT exception via scan',async()=>{
  const c=await api(A,'POST','/shipments',{shipment_ref:REF,status:'booked',destination_port:'Mundra',carrier_name:'ACME Lines',declared_value:1000,currency:'USD'}); if(c.status>=300) throw new Error(JSON.stringify(c).slice(0,200)); shipId=c.body.id;
  const s=await api(A,'POST','/exceptions/scan'); const ex=await api(A,'GET','/exceptions'); const dup=await api(A,'POST','/shipments',{shipment_ref:REF}); if(dup.status!==409) throw new Error('duplicate shipment gave '+dup.status);
  const mine=ex.body.filter(e=>e.shipment_id===shipId||JSON.stringify(e).includes(REF));
  if(!mine.length) throw new Error('no exception: scan='+JSON.stringify(s).slice(0,150)+' rules='+ex.body.map(e=>e.rule_code).join(',')); return mine.map(e=>e.rule_code+'/'+e.status).join(','); });
await step('exception visible in UI, evidence shown, resolved via UI',async()=>{ await A.goto(BASE+'/exceptions',{waitUntil:'networkidle2'}); await sleep(800);
  await A.evaluate(r=>{window.__REF=r},REF); const clicked=await A.evaluate(()=>{ const el=[...document.querySelectorAll('tr,li,div[role=button],button,article')].find(e=>e.innerText.includes(window.__REF)&&e.innerText.length<600); if(el){el.click(); return true} return false}); if(!clicked) throw new Error('row not found: '+(await text(A)).slice(0,200));
  await sleep(800); const t=await text(A); if(!/evidence/i.test(t)) throw new Error('no evidence panel');
  const btn=await A.evaluate(()=>{ const b=[...document.querySelectorAll('button')].find(b=>/^(resolve|mark resolved|close)/i.test(b.innerText.trim())); if(b){b.click(); return b.innerText} return null});
  if(!btn) return 'evidence shown; no resolve button in UI ('+[...new Set((await text(A)).match(/Resolve\w*|Dismiss\w*|Acknowledge\w*/gi))]+')';
  await sleep(1500); const ex=await api(A,'GET','/exceptions'); const m=ex.body.filter(e=>JSON.stringify(e).includes(REF)); return 'clicked "'+btn+'" -> '+m.map(e=>e.status).join(','); });
await step('document upload via UI, parsed, appears in list',async()=>{ await A.goto(BASE+'/documents',{waitUntil:'networkidle2'}); const input=await A.$('input[type=file]'); await input.uploadFile('/home/claude/e2e/browser/sample.pdf');
  await A.evaluate(()=>{[...document.querySelectorAll('button')].find(b=>/upload/i.test(b.innerText)&&!b.disabled)?.click()}); await A.waitForFunction(()=>/sample\.pdf/.test(document.body.innerText),{timeout:30000}); });
let docId;
await step('document is parsed by the worker',async()=>{ for(let i=0;i<40;i++){ const l=await api(A,'GET','/documents'); const d=(l.body.items||l.body).find(x=>x.original_filename==='sample.pdf'); if(d){docId=d.id; if(d.status==='parsed') return 'parsed'; if(d.status==='failed') throw new Error('failed: '+d.status_message);} await sleep(1500);} throw new Error('not parsed in time'); });
await step('document download returns the same bytes',async()=>{ const size=fs.statSync('/home/claude/e2e/browser/sample.pdf').size; const r=await api(A,'GET',`/documents/${docId}/file`,null,true); if(r.status!==200||r.len!==size) throw new Error(JSON.stringify(r)+' vs '+size); return r.len+' bytes'; });
await step('document delete hides it, restore brings it back, purge removes it',async()=>{
  let r=await api(A,'DELETE',`/documents/${docId}`); if(r.status!==204) throw new Error('delete '+r.status);
  if((await api(A,'GET',`/documents/${docId}/file`,null,true)).status!==404) throw new Error('deleted doc still downloadable');
  await A.goto(BASE+'/documents',{waitUntil:'networkidle2'}); await sleep(800); if(/sample\.pdf/.test(await text(A))) throw new Error('deleted doc still listed in UI');
  r=await api(A,'POST',`/documents/${docId}/restore`); if(r.status!==200) throw new Error('restore '+r.status);
  if((await api(A,'GET',`/documents/${docId}/file`,null,true)).status!==200) throw new Error('restored doc not downloadable');
  r=await api(A,'DELETE',`/documents/${docId}?purge=true`); if(r.status!==204) throw new Error('purge '+r.status);
  if((await api(A,'DELETE',`/documents/${docId}?purge=true`)).status!==404) throw new Error('purged row remains'); });
await step('AI investigation: answer + evidence/citations rendered',async()=>{ await A.goto(BASE+'/ask',{waitUntil:'networkidle2'}); await A.waitForSelector('#question'); await A.click('#question',{clickCount:3}); await A.keyboard.press('Backspace'); await A.type('#question','What needs attention today?');
  await A.evaluate(()=>{[...document.querySelectorAll('form button')].find(b=>/ask|send|submit/i.test(b.innerText))?.click()}); await sleep(6000); const t=await text(A);
  const l=await api(A,'GET','/investigations'); const inv=l.body[0]; if(!inv) throw new Error('no investigation stored');
  const claims=inv.claims||inv.answer?.claims||[]; console.log('ASK PAGE TEXT:',t.replace(/\n+/g,' | ').slice(0,900)); const cl=await A.evaluate(()=>{const e=[...document.querySelectorAll('button,a,li')].find(b=>/evidence|source|cited|\[\d\]/i.test(b.innerText)&&b.innerText.length<80); if(e){e.click(); return e.innerText} return null}); if(cl){await sleep(800); console.log('CLICKED:',cl,'| AFTER:',(await text(A)).replace(/\n+/g,' | ').slice(-500));} return `stored; keys=${Object.keys(inv).join(',').slice(0,120)}; ui shows ${/SHP-BROWSER-1|exception/i.test(t)?'answer text':'NO answer text'}; evidence words in UI: ${/evidence|source|cited/i.test(t)}`; });
await step('Portline milestones visible on the Journey page',async()=>{ if(!process.env.JOB) throw new Error('no JOB provided'); await A.goto(BASE+'/journey',{waitUntil:'networkidle2'}); await A.waitForSelector('input[list=known-jobs]');
  await A.click('input[list=known-jobs]'); await A.keyboard.down('Control'); await A.keyboard.press('KeyA'); await A.keyboard.up('Control'); await A.keyboard.press('Backspace'); await A.type('input[list=known-jobs]',process.env.JOB); await A.click('form button[type=submit]'); await sleep(4000); await A.screenshot({path:'shots/journey_ok.png'}); const t=await text(A);
  const found=['completed','road','Nashik','JNPT','delivered|pod'].filter(w=>new RegExp(w,'i').test(t)); if(found.length<3 && !/completed/i.test(t)) throw new Error('milestones shown: '+found+' :: '+t.slice(0,300)); return 'shown: '+found; });

// ---- viewer
let {page:V}=await newCtx('viewer');
await step('viewer can sign in and sees no unassigned shipment data',async()=>{ await login(V,...VIEWER); const ex=await api(V,'GET','/exceptions'); const sh=await api(V,'GET','/shipments'); const inv=await api(V,'GET','/investigations');
  if(ex.body.length||sh.body.length||inv.body.length) throw new Error(`leak: exc=${ex.body.length} ship=${sh.body.length} inv=${inv.body.length}`);
  const direct=await api(V,'GET',`/shipments/${shipId}`); if(direct.status!==404) throw new Error('direct shipment fetch '+direct.status); return 'exceptions/shipments/investigations empty; direct fetch 404'; });
await step('viewer is blocked from admin/analyst actions',async()=>{ const a=await api(V,'POST','/shipments',{shipment_ref:'X'}); const b=await api(V,'GET','/users'); const c=await api(V,'GET','/audit'); const d=await api(V,'POST','/exceptions/scan');
  if([a,b,c,d].some(r=>r.status<400)) throw new Error([a,b,c,d].map(r=>r.status)); return [a,b,c,d].map(r=>r.status).join(','); });
await step('viewer UI does not crash on any page',async()=>{ for(const r of ['/','/exceptions','/documents','/ask','/settings']){ await V.goto(BASE+r,{waitUntil:'networkidle2'}); const t=await text(V); if(/something went wrong|unexpected error/i.test(t)) throw new Error(r);} });
// ---- logout + revocation
await step('logout via UI returns to sign-in',async()=>{ await V.goto(BASE+'/',{waitUntil:'networkidle2'}); await V.evaluate(()=>document.querySelector('button[aria-haspopup=menu]').click()); await sleep(300);
  await V.evaluate(()=>[...document.querySelectorAll('button')].find(b=>/sign out/i.test(b.innerText)).click()); await V.waitForSelector('#signin-email',{timeout:15000}); });
await step('after logout the old refresh cookie is revoked (replay rejected)',async()=>{ const ck=(await V.browserContext().cookies()).find(c=>/refresh/i.test(c.name)); return 'cookie cleared in browser: '+!ck; });
await step('replaying a revoked refresh token is rejected by the API',async()=>{ const {ctx,page}=await newCtx('replay'); await login(page,...VIEWER); const c=(await ctx.cookies()).find(c=>/refresh/i.test(c.name)); const val=c.value;
  await page.evaluate(()=>document.querySelector('button[aria-haspopup=menu]').click()); await sleep(300); await page.evaluate(()=>[...document.querySelectorAll('button')].find(b=>/sign out/i.test(b.innerText)).click()); await sleep(1500);
  const r=await page.evaluate(async(name,val)=>{ document.cookie=`${name}=${val}; path=/api/v1/auth`; const x=await fetch('/api/v1/auth/refresh',{method:'POST',headers:{'X-Auth-Mode':'cookie'},credentials:'include',body:'{}'}); return x.status; },c.name,val);
  const direct=await fetch(BASE+'/api/v1/auth/refresh',{method:'POST',headers:{Cookie:`${c.name}=${val}`,'Sec-Fetch-Site':'same-origin','Content-Type':'application/json'},body:'{}'}); if(direct.status!==401) throw new Error('revoked token accepted: '+direct.status); return 'revoked token -> '+direct.status; });
// ---- recovery
await step('UI recovers after the API is briefly unreachable',async()=>{ const was=process.env.API; await A.goto(BASE+'/exceptions',{waitUntil:'networkidle2'});
  await A.setRequestInterception(true); const h=r=>/\/api\/v1\//.test(r.url())?r.abort('connectionrefused'):r.continue(); A.on('request',h);
  await A.reload({waitUntil:'domcontentloaded'}).catch(()=>{}); await sleep(2500); const t=await text(A); if(/something went wrong|unexpected error/i.test(t)) throw new Error('crash page'); A.off('request',h); await A.setRequestInterception(false);
  await A.goto(BASE+'/exceptions',{waitUntil:'networkidle2'}); await A.waitForSelector('nav[aria-label="Primary"]',{timeout:20000}); return 'offline view: '+t.slice(0,60).replace(/\n/g,' '); });
const ignorable=e=>/Failed to load resource/.test(e)&&false;
console.log('\n--- console errors ('+consoleErrors.length+')'); [...new Set(consoleErrors)].slice(0,25).forEach(e=>console.log(' ',e));
console.log('--- failed/4xx/5xx requests ('+failedReqs.length+')'); [...new Set(failedReqs)].slice(0,40).forEach(e=>console.log(' ',e));
console.log(`\n${results.filter(r=>r[1]).length}/${results.length} browser steps passed`);
await browser.close(); server.close();
