// Sticker library: open the sheet, drag one onto the page, click a 3D one, and read back the document.
const puppeteer = require('puppeteer-core');
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(500);

  await p.click('button[title="مكتبة الستيكرز"]');
  await p.waitForSelector('.nbx-stickers .nbx-thumb', { timeout: 8000 });
  await sleep(600);
  console.log('sticker thumbs:', await p.$$eval('.nbx-stickers .nbx-thumb', els => els.length));
  await p.screenshot({ path: `${OUT}/nb-editor-sticker-sheet.png` });

  // drag the static sticker onto the left half of the page (a real drag is what the student does; synthetic events
  // carry the same DataTransfer the handler reads)
  await p.evaluate(() => {
    const thumb = document.querySelector('.nbx-stickers .nbx-thumb');
    const svg = document.querySelector('svg.nbx-stage');
    const r = svg.getBoundingClientRect();
    const dt = new DataTransfer();
    thumb.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }));
    const opts = { bubbles: true, cancelable: true, dataTransfer: dt, clientX: r.x + r.width * 0.35, clientY: r.y + r.height * 0.45 };
    svg.dispatchEvent(new DragEvent('dragover', opts));
    svg.dispatchEvent(new DragEvent('drop', opts));
  });
  await sleep(1200);
  console.log('after drop, elements:', await p.evaluate(() => document.querySelectorAll('svg.nbx-stage g[data-id]').length));
  console.log('sticker image href:', await p.evaluate(() => {
    const im = document.querySelector('svg.nbx-stage image');
    return im ? im.getAttribute('href') : 'none';
  }));

  // the 3D sticker: click the second thumb, which places it in the middle of the view
  await p.click('button[title="مكتبة الستيكرز"]');
  await p.waitForSelector('.nbx-stickers .nbx-thumb', { timeout: 8000 });
  await sleep(300);
  const thumbs = await p.$$('.nbx-stickers .nbx-thumb');
  await thumbs[1].click();
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(1500);
  console.log('live canvas for the 3D sticker:', await p.evaluate(() => document.querySelectorAll('.nbx-model canvas').length));

  await p.keyboard.press('v');
  const stage = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  await p.mouse.click(stage.x + stage.w * 0.9, stage.y + stage.h * 0.9);
  await sleep(800);

  await sleep(1500);
  const saved = await p.evaluate(async () => {
    const j = await (await fetch('/api/__last-put')).json();
    const d = j.lastPut && j.lastPut.document;
    return d ? d.elements.map(e => ({ type: e.type, asset: e.content.asset_id, credit: (e.content.meta || {}).attribution })) : null;
  });
  console.log('saved elements:', JSON.stringify(saved));
  await p.screenshot({ path: `${OUT}/nb-editor-stickers.png` });
  console.log('shot stickers');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
