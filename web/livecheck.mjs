import { chromium } from 'playwright';
const b = await chromium.launch({ args: ['--use-gl=swiftshader','--enable-unsafe-swiftshader','--no-sandbox'] });
const p = await b.newPage({ viewport: { width: 390, height: 844 } });
const logs = [];
p.on('console', m => logs.push(`[console.${m.type()}] ${m.text()}`));
p.on('pageerror', e => logs.push(`[pageerror] ${e.message}`));
p.on('requestfailed', r => logs.push(`[reqfail] ${r.url()} ${r.failure()?.errorText}`));
p.on('response', r => { if (r.status() >= 400) logs.push(`[http ${r.status()}] ${r.url()}`); });
await p.goto('https://nebras-9d6.pages.dev/', { waitUntil: 'load', timeout: 60000 });
await p.waitForTimeout(8000);
const info = await p.evaluate(() => ({
  url: location.href,
  rootLen: (document.querySelector('app-root')?.innerHTML || '').length,
  bodyText: document.body.innerText.slice(0, 400),
  palette: document.documentElement.dataset.palette,
  scripts: [...document.querySelectorAll('script[src]')].map(s => s.src),
}));
console.log(JSON.stringify(info, null, 1));
console.log('--- logs ---');
console.log(logs.slice(0, 40).join('\n') || '(none)');
await b.close();
