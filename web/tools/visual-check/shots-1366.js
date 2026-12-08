const puppeteer = require('/tmp/live/web/node_modules/puppeteer-core');
const URL = 'http://localhost:4321/' + ['الإدارة','المكتبة-الطبية'].map(encodeURIComponent).join('/');
const OUT = '/downloads';
(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox','--disable-dev-shm-usage'] });
  const p = await b.newPage(); await p.setViewport({ width: 1366, height: 900 });
  await p.goto(URL, { waitUntil: 'networkidle2' }); await new Promise(r => setTimeout(r, 800));
  await p.addStyleTag({ content: 'header{position:static !important}' }); await new Promise(r => setTimeout(r, 200));
  await p.evaluate(() => document.querySelector('[data-page-info]')?.scrollIntoView({ block: 'start' })); await new Promise(r => setTimeout(r, 200));
  await p.screenshot({ path: OUT + '/kb-10-list-1366.png', fullPage: true });
  await p.click('[data-preview]'); await new Promise(r => setTimeout(r, 500));
  await p.evaluate(() => document.querySelector('[data-chunks]')?.scrollIntoView({ block: 'center' })); await new Promise(r => setTimeout(r, 250));
  await p.screenshot({ path: OUT + '/kb-11-preview-1366.png', fullPage: false });
  console.log('overflow', JSON.stringify(await p.evaluate(() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth }))));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
