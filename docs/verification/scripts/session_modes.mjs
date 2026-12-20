import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';
import chromium from '@sparticuz/chromium'; import puppeteer from 'puppeteer-core';
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon','.json':'application/json'};
const serve=(dir,port)=>http.createServer((req,res)=>{let f=path.join(dir,req.url.split('?')[0]); if(!fs.existsSync(f)||fs.statSync(f).isDirectory()) f=path.join(dir,'index.html'); res.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'}); fs.createReadStream(f).pipe(res)}).listen(port);
const cases=[['A same-site (localhost:8201 -> localhost:8102), cookie mode','/tmp/dist_A',8201],['B cross-site (localhost:8202 -> 127.0.0.1:8102), stored-token mode','/tmp/dist_B',8202],['C cross-site (localhost:8203 -> 127.0.0.1:8102), cookie mode','/tmp/dist_C',8203]];
const servers=cases.map(c=>serve(c[1],c[2]));
const browser=await puppeteer.launch({args:[...chromium.args,'--no-sandbox'],executablePath:await chromium.executablePath(),headless:'shell'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
for(const [name,dir,port] of cases){
  const ctx=await browser.createBrowserContext(); const p=await ctx.newPage(); const base=`http://localhost:${port}`;
  await p.goto(base+'/',{waitUntil:'networkidle2'}); await p.waitForSelector('#signin-email',{timeout:20000});
  await p.type('#signin-email','admin@e2e.local'); await p.type('#signin-password','E2e-admin-pass-123'); await p.click('form[aria-label="Sign in"] button[type=submit]');
  await p.waitForSelector('nav[aria-label="Primary"]',{timeout:20000});
  const store=await p.evaluate(()=>({ls:Object.keys(localStorage),ss:Object.keys(sessionStorage)}));
  const cookies=(await ctx.cookies()).filter(c=>/refresh/i.test(c.name)).map(c=>({httpOnly:c.httpOnly,sameSite:c.sameSite,domain:c.domain}));
  await p.reload({waitUntil:'networkidle2'}); await sleep(2500);
  const kept=!!(await p.$('nav[aria-label="Primary"]'));
  console.log(`${name}\n   login ok | reload keeps session: ${kept} | localStorage keys: ${JSON.stringify(store.ls)} | refresh cookie: ${JSON.stringify(cookies)}`);
  await ctx.close();
}
await browser.close(); servers.forEach(s=>s.close());
