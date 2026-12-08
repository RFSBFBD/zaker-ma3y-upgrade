// Page order: move a page earlier and later with the buttons, undo it, and check nothing on the page moved with it.
const puppeteer = require('puppeteer-core');
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

const state = p => p.evaluate(async () => {
  const card = await (await fetch('/api/notebooks/1')).json();
  const d = card.document;
  const counter = document.querySelector('.nbx-pages-n');
  return {
    order: (d.pages || []).map(pg => pg.id),
    perPage: (d.pages || []).map(pg => pg.elements.map(e => e.id)),
    camera: (d.pages || []).map(pg => pg.elements.filter(e => e.type === 'sticker3d' || e.type === 'model3d')
      .map(e => JSON.stringify(e.content.camera || null))),
    notes: (d.pages || []).map(pg => pg.elements.flatMap(e => (e.content.annotations || []).map(n => n.text))),
    counter: counter ? counter.textContent.replace(/\s+/g, ' ').trim() : 'none',
  };
});

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(500);

  // page mode, then a second page
  await p.click('button[data-mode="page"]');
  await sleep(600);
  await p.click('button[title="صفحة جديدة"]');
  await sleep(700);

  // a page note on page 2
  await p.click('button[title="تعليق على صفحة"]');
  await sleep(500);
  await p.focus('#nb-text');
  await p.keyboard.type('الصفحة التانية');
  const stage = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  await p.mouse.click(stage.x + 60, stage.y + 80);
  await sleep(600);

  // a 3D sticker on page 2, turned so its camera is stored on the page
  await p.click('button[title="مكتبة الستيكرز"]');
  await p.waitForSelector('.nbx-stickers .nbx-thumb');
  const thumbs = await p.$$('.nbx-stickers .nbx-thumb');
  await thumbs[1].click();
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(1600);
  const grip = await (await p.$('.nbx-model-grip')).boundingBox();
  await p.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await p.mouse.down(); await p.mouse.up();
  await sleep(400);
  const cv = await p.$eval('.nbx-model canvas', el => { const q = el.getBoundingClientRect(); return { x: q.x + q.width * 0.75, y: q.y + q.height * 0.8 }; });
  await p.mouse.move(cv.x, cv.y);
  await p.mouse.down();
  for (let i = 1; i <= 10; i++) { await p.mouse.move(cv.x - i * 5, cv.y - i * 2); await sleep(30); }
  await p.mouse.up();
  await sleep(1800);

  // a note on a spot of the model, so the page carries an annotation too
  const r = await p.$eval('.nbx-model canvas', el => { const q = el.getBoundingClientRect(); return { x: q.x, y: q.y, w: q.width, h: q.height }; });
  for (const [fx, fy] of [[0.25, 0.4], [0.4, 0.5], [0.5, 0.5]]) {
    await p.mouse.move(r.x + r.w * fx, r.y + r.h * fy);
    await p.mouse.down(); await p.mouse.up(); await sleep(350);
    if (await p.evaluate(() => (document.body.textContent || '').includes('النقطة المختارة'))) break;
  }
  await p.evaluate(() => { const inp = [...document.querySelectorAll('input')].find(i => (i.placeholder || '').includes('تعليق على التركيب')); if (inp) inp.focus(); });
  await p.keyboard.type('نقطة على الصفحة');
  await p.evaluate(() => { const add = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'أضف'); if (add) add.click(); });
  await sleep(1600);

  const before = await state(p);
  console.log('before :', JSON.stringify(before));
  await p.screenshot({ path: `${OUT}/nb-pages-order-before.png`, clip: { x: 0, y: 0, width: 1280, height: 64 } });

  // move page 2 earlier
  await p.evaluate(() => [...document.querySelectorAll('.nbx-pages button')].find(b => b.textContent.trim() === 'قدّم').click());
  await sleep(1800);
  const moved = await state(p);
  console.log('moved  :', JSON.stringify(moved));
  await p.screenshot({ path: `${OUT}/nb-pages-order-moved.png`, clip: { x: 0, y: 0, width: 1280, height: 64 } });

  // undo the move with the normal undo
  await p.keyboard.down('Control'); await p.keyboard.press('z'); await p.keyboard.up('Control');
  await sleep(1800);
  const undone = await state(p);
  console.log('undone :', JSON.stringify(undone));
  await p.screenshot({ path: `${OUT}/nb-pages-order-undone.png`, clip: { x: 0, y: 0, width: 1280, height: 64 } });

  console.log('order swapped:', JSON.stringify(moved.order) === JSON.stringify([...before.order].reverse()));
  console.log('ids untouched:', JSON.stringify(moved.perPage) === JSON.stringify([...before.perPage].reverse()));
  console.log('cameras untouched:', JSON.stringify(moved.camera) === JSON.stringify([...before.camera].reverse()));
  console.log('notes untouched:', JSON.stringify(moved.notes) === JSON.stringify([...before.notes].reverse()));
  console.log('counter after move:', moved.counter, '| after undo:', undone.counter);
  console.log('undo restored order:', JSON.stringify(undone.order) === JSON.stringify(before.order));
  console.log('undo restored ids:', JSON.stringify(undone.perPage) === JSON.stringify(before.perPage));
  console.log('undo restored cameras:', JSON.stringify(undone.camera) === JSON.stringify(before.camera));
  console.log('done');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
