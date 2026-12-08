// Uploads a real PNG through the editor's own file input, places it on the board, and checks what the server got.
const puppeteer = require('puppeteer-core');
const URL = 'http://localhost:4322/notebook/1';
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  const errors = [];
  p.on('pageerror', e => errors.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto(URL, { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(500);

  // open the picker, upload the file through the real input
  await p.click('button[title="صورة"]');
  await sleep(300);
  const input = await p.$('input[type=file]');
  await input.uploadFile('/downloads/nb-test-image.png');
  // an upload places the image straight away; the picker is for re-inserting one that already exists
  await p.waitForSelector('svg.nbx-stage image', { timeout: 20000 });
  await sleep(600);

  const placed = await p.evaluate(() => {
    const img = document.querySelector('svg.nbx-stage image');
    if (!img) return { error: 'no image element' };
    const g = img.closest('g[data-id]');
    const box = g.querySelector('rect');
    return {
      href: img.getAttribute('href'),
      w: Math.round(img.getBoundingClientRect().width),
      h: Math.round(img.getBoundingClientRect().height),
      aspect: +(img.getBoundingClientRect().width / img.getBoundingClientRect().height).toFixed(3),
      selected: !!document.querySelector('.nbx-props'),
    };
  });
  console.log('placed', JSON.stringify(placed));

  await sleep(1800);
  const saved = await p.evaluate(async () => (await fetch('/api/__last-put')).json());
  const doc = saved.lastPut && saved.lastPut.document;
  const imgEl = doc ? doc.elements.find(e => e.type === 'image') : null;
  console.log('saved', JSON.stringify({
    version: saved.version,
    element: imgEl ? { type: imgEl.type, asset_id: imgEl.content.asset_id, asset_version: imgEl.content.asset_version, refs: imgEl.refs } : null,
    inlineData: JSON.stringify(doc || {}).includes('data:'),
    bytes: JSON.stringify(doc || {}).length,
  }));

  // reopen the picker for the screenshot, so both the placed image and the picker are visible
  await p.click('button[title="صورة"]');
  await sleep(600);
  const thumbs = await p.$$eval('.nbx-thumb', ts => ts.map(t => ({ label: t.textContent.trim(), src: t.querySelector('img').getAttribute('src') })));
  console.log('picker', JSON.stringify(thumbs));
  await p.screenshot({ path: `${OUT}/nb-editor-assets.png` });
  console.log('shot assets');
  console.log('errors', JSON.stringify(errors.slice(0, 5)));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
