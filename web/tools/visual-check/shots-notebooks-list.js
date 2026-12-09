// The notebook is the only notes surface: one nav entry, the old route lands here, and a new notebook opens.
const puppeteer = require('puppeteer-core');
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 720 });
  await p.goto('http://localhost:4322/notebooks', { waitUntil: 'networkidle2' });
  await sleep(800);
  console.log('list heading:', await p.evaluate(() => document.querySelector('h1')?.textContent?.trim()));
  console.log('cards on the list:', await p.$$eval('.nb-item', els => els.map(e => e.textContent.replace(/\s+/g, ' ').trim())));
  console.log('nav notebook links:', await p.$$eval('nav.nav a', els => els.map(e => e.textContent.trim())));
  await p.screenshot({ path: `${OUT}/nb-notebooks-list.png` });

  await p.goto('http://localhost:4322/%D9%85%D9%84%D8%A7%D8%AD%D8%B8%D8%A7%D8%AA-%D9%82%D8%AF%D9%8A%D9%85%D8%A9', { waitUntil: 'networkidle2' });
  await sleep(900);
  console.log('old route landed on:', decodeURIComponent(p.url()));

  await p.goto('http://localhost:4322/notebooks', { waitUntil: 'networkidle2' });
  await p.waitForSelector('button[data-act="new-notebook"]');
  await p.click('button[data-act="new-notebook"]');
  await sleep(1200);
  console.log('after create, url:', decodeURIComponent(p.url()), 'editor present:', await p.evaluate(() => !!document.querySelector('svg.nbx-stage')));
  await p.screenshot({ path: `${OUT}/nb-notebooks-created.png` });
  console.log('done');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
