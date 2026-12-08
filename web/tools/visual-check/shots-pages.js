// Page mode: add a page, put something on each, move between them, and read back what was saved.
const puppeteer = require('puppeteer-core');
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(400);

  const stage = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  const at = (fx, fy) => [stage.x + stage.w * fx, stage.y + stage.h * fy];
  const label = () => p.$eval('.nbx-pages-n', el => el.textContent.trim()).catch(() => 'no strip');
  const boxes = () => p.evaluate(() => document.querySelectorAll('svg.nbx-stage g[data-id]').length);

  await p.click('button[data-mode="page"]');
  await sleep(500);
  console.log('strip after page mode:', await label());

  await p.keyboard.press('s');
  const [x1, y1] = at(0.3, 0.3);
  await p.mouse.click(x1, y1);
  await sleep(400);
  console.log('page 1 boxes:', await boxes());

  await p.click('button[title="صفحة جديدة"]');
  await sleep(500);
  console.log('strip after add:', await label(), 'boxes on new page:', await boxes());

  await p.keyboard.press('s');
  const [x2, y2] = at(0.55, 0.5);
  await p.mouse.click(x2, y2);
  await sleep(400);
  console.log('page 2 boxes:', await boxes());

  await p.click('button[title="الصفحة اللي قبل"]');
  await sleep(500);
  console.log('back to page 1:', await label(), 'boxes:', await boxes());

  await p.click('button[title="الصفحة اللي بعد"]');
  await sleep(400);
  await p.click('button[title="انسخ الصفحة"]');
  await sleep(500);
  console.log('after duplicate:', await label(), 'boxes:', await boxes());

  await sleep(1600); // let the autosave land
  const saved = await p.evaluate(async () => {
    const r = await fetch('/api/__last-put');
    const j = await r.json();
    const d = j.lastPut && j.lastPut.document;
    if (!d) return { none: true, puts: j.puts };
    return {
      schema_version: d.schema_version, mode: d.mode,
      top_level_elements: (d.elements || []).length,
      pages: (d.pages || []).map(pg => ({ id: pg.id, elements: (pg.elements || []).length })),
    };
  });
  console.log('saved document:', JSON.stringify(saved));

  await p.screenshot({ path: `${OUT}/nb-editor-pages.png` });
  console.log('shot pages');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
