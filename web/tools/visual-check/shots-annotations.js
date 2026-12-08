// Annotations + atlas browser: a page note, a structure note anchored to an atlas key, and the card buttons.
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
  await sleep(400);

  // 1. a page note
  await p.click('button[title="تعليق على صفحة"]');
  await sleep(600);
  await p.focus('#nb-text');
  await p.keyboard.type('هنا بيبدأ الشريان الأورطي');
  await p.click('svg.nbx-stage', { offset: { x: 40, y: 40 } }).catch(() => {});
  await sleep(300);
  await sleep(500);
  console.log('annotation text:', await p.evaluate(() => {
    const g = [...document.querySelectorAll('svg.nbx-stage g[data-id]')].find(g => g.textContent.includes('تعليق'));
    return g ? g.textContent.replace(/\s+/g, ' ').trim().slice(0, 60) : 'none';
  }));

  // 2. a 3D sticker, then the card buttons
  await p.click('button[title="مكتبة الستيكرز"]');
  await p.waitForSelector('.nbx-stickers .nbx-thumb');
  const thumbs = await p.$$('.nbx-stickers .nbx-thumb');
  await thumbs[1].click();
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(1200);
  const stage = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  await p.keyboard.press('v');
  await p.mouse.click(stage.x + stage.w * 0.92, stage.y + stage.h * 0.9);
  await sleep(700);
  console.log('card buttons visible:', await p.$$eval('.nbx-cta button', els => els.map(e => e.textContent.trim())));

  // 3. back to live from the card button
  const live = await p.$('.nbx-cta-live');
  await live.click();
  await sleep(1200);
  console.log('live canvases after the card button:', await p.evaluate(() => document.querySelectorAll('.nbx-model canvas').length));

  // 4. atlas browser: pick a structure for the selected model
  await p.click('button[title="الأطلس"]');
  await p.waitForSelector('.nbx-atlas-row', { timeout: 8000 });
  await sleep(400);
  const rows = await p.$$('.nbx-atlas-row');
  await rows[rows.length - 1].click();
  await sleep(900);
  console.log('atlas rows:', await p.$$eval('.nbx-atlas-row', els => els.map(e => e.textContent.replace(/\s+/g, ' ').trim())));

  // 5. a note on that structure
  const noteBox = await p.evaluate(() => {
    const inp = [...document.querySelectorAll('input')].find(i => (i.placeholder || '').includes('تعليق على التركيب'));
    if (!inp) return false;
    inp.scrollIntoView(); return true;
  });
  console.log('structure note input present:', noteBox);
  if (noteBox) {
    await p.evaluate(() => {
      const inp = [...document.querySelectorAll('input')].find(i => (i.placeholder || '').includes('تعليق على التركيب'));
      inp.focus();
    });
    await p.keyboard.type('الأذين الأيمن');
    await p.evaluate(() => {
      const add = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'أضف');
      if (add) add.click();
    });
  }
  await sleep(1200);

  await sleep(1200);
  const saved = await p.evaluate(async () => {
    const j = await (await fetch('/api/__last-put')).json();
    const d = j.lastPut && j.lastPut.document;
    if (!d) return null;
    return d.elements.map(e => ({ type: e.type, text: (e.content.text || '').slice(0, 30),
      structure_id: e.content.structure_id, structure: e.content.structure,
      notes: (e.content.annotations || []).map(n => ({ text: n.text, key: n.structure_id, mesh: n.mesh })) }));
  });
  console.log('saved:', JSON.stringify(saved));
  await p.screenshot({ path: `${OUT}/nb-editor-annotations.png` });
  console.log('shot annotations');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
