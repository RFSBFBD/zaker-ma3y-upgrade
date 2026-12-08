// A note pinned to a spot on the mesh: click the model, add the note, and the leader line follows.
const puppeteer = require('puppeteer-core');
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function selectModel(p) {
  const grip = await p.$('.nbx-model-grip');
  const g = await grip.boundingBox();
  await p.mouse.move(g.x + g.width / 2, g.y + g.height / 2);
  await p.mouse.down();
  await p.mouse.up();
  await sleep(500);
}

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(400);

  // a 3D sticker, which is live as soon as it is placed
  await p.click('button[title="مكتبة الستيكرز"]');
  await p.waitForSelector('.nbx-stickers .nbx-thumb');
  const thumbs = await p.$$('.nbx-stickers .nbx-thumb');
  await thumbs[1].click();
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(1500);
  await selectModel(p);
  console.log('note input present:', await p.evaluate(() => [...document.querySelectorAll('input')].some(i => (i.placeholder || '').includes('تعليق على التركيب'))));

  // click the mesh itself (the sticker art does not fill the frame, so try a few spots)
  const r = await p.$eval('.nbx-model canvas', el => { const q = el.getBoundingClientRect(); return { x: q.x, y: q.y, w: q.width, h: q.height }; });
  let picked = false;
  for (const [fx, fy] of [[0.25, 0.4], [0.4, 0.5], [0.5, 0.5], [0.6, 0.45], [0.35, 0.35]]) {
    await p.mouse.move(r.x + r.w * fx, r.y + r.h * fy);
    await p.mouse.down(); await p.mouse.up();
    await sleep(350);
    picked = await p.evaluate(() => (document.body.textContent || '').includes('النقطة المختارة'));
    if (picked) break;
  }
  console.log('picked point shown:', await p.evaluate(() => {
    const t = (document.body.textContent || '').replace(/\s+/g, ' ');
    const m = /النقطة المختارة:\s*([-\d.,\s]+)/.exec(t);
    return m ? m[1].trim().slice(0, 40) : 'not found';
  }));

  // write the note and add it
  await p.evaluate(() => {
    const inp = [...document.querySelectorAll('input')].find(i => (i.placeholder || '').includes('تعليق على التركيب'));
    if (inp) inp.focus();
  });
  await p.keyboard.type('الصمام هنا');
  await p.evaluate(() => {
    const add = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'أضف');
    if (add) add.click();
  });
  await sleep(1400);

  console.log('leader lines drawn:', await p.evaluate(() => document.querySelectorAll('.nbx-leaders line').length));
  console.log('anchor dot:', await p.evaluate(() => document.querySelectorAll('.nbx-leaders circle').length));
  console.log('label:', await p.evaluate(() => [...document.querySelectorAll('.nbx-leaders text')].map(t => t.textContent).join(' | ')));

  const saved = await p.evaluate(async () => {
    const j = await (await fetch('/api/__last-put')).json();
    const d = j.lastPut && j.lastPut.document;
    const el = d && d.elements.find(e => e.type === 'sticker3d' || e.type === 'model3d');
    return el ? { type: el.type, structure: el.content.structure, key: el.content.structure_id,
      notes: (el.content.annotations || []).map(n => ({ text: n.text, point: n.point, key: n.structure_id })) } : null;
  });
  console.log('saved:', JSON.stringify(saved));
  await p.screenshot({ path: `${OUT}/nb-editor-point-note.png` });

  // reload: the note must come back and re-project on the same spot
  await p.reload({ waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(700);
  console.log('cards after reload:', await p.$$eval('.nbx-cta button', els => els.map(e => e.textContent.trim())));
  const live = await p.$('.nbx-cta-live');
  if (live) await live.click(); else {
    const g = await p.evaluate(() => {
      const gs = [...document.querySelectorAll('svg.nbx-stage g[data-id]')];
      const q = gs[gs.length - 1].getBoundingClientRect();
      return { x: q.x + q.width / 2, y: q.y + q.height / 2 };
    });
    await p.mouse.click(g.x, g.y);
  }
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(2000);
  console.log('after reload, leader lines:', await p.evaluate(() => document.querySelectorAll('.nbx-leaders line').length));
  console.log('after reload, label:', await p.evaluate(() => [...document.querySelectorAll('.nbx-leaders text')].map(t => t.textContent).join(' | ')));
  console.log('after reload, picked row:', await p.evaluate(() => (document.body.textContent || '').includes('النقطة المختارة')));
  await p.screenshot({ path: `${OUT}/nb-editor-point-note-reload.png` });
  // orbit the camera: the anchor must move on screen but stay on the same physical spot
  const before = await p.evaluate(() => { const c = document.querySelector('.nbx-leaders circle'); return c ? [+c.getAttribute('cx'), +c.getAttribute('cy')] : null; });
  const c0 = await p.$eval('.nbx-model canvas', el => { const q = el.getBoundingClientRect(); return { x: q.x + q.width * 0.7, y: q.y + q.height * 0.75 }; });
  await p.mouse.move(c0.x, c0.y);
  await p.mouse.down();
  for (let i = 1; i <= 12; i++) { await p.mouse.move(c0.x - i * 6, c0.y - i * 2); await sleep(30); }
  await p.mouse.up();
  await sleep(900);
  const after = await p.evaluate(() => { const c = document.querySelector('.nbx-leaders circle'); return c ? [+c.getAttribute('cx'), +c.getAttribute('cy')] : null; });
  console.log('anchor before orbit:', JSON.stringify(before), 'after orbit:', JSON.stringify(after));
  console.log('still one line:', await p.evaluate(() => document.querySelectorAll('.nbx-leaders line').length));
  await p.screenshot({ path: `${OUT}/nb-editor-point-note-orbit.png` });
  // a note whose mesh is gone in this version: it keeps its point and the panel says the mesh is gone
  await sleep(1500);
  const status = await p.evaluate(async () => {
    for (let i = 0; i < 5; i++) {
      const cur = await (await fetch('/api/notebooks/1')).json();
      const d = cur.document;
      const el = d.elements.find(e => e.type === 'sticker3d' || e.type === 'model3d');
      el.content.annotations[0].mesh = 'papillary';
      const res = await fetch('/api/notebooks/1', { method: 'PUT', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ base_version: cur.version, document: d, request_id: 'gone-' + Date.now() + '-' + i }) });
      if (res.status === 200) return 200;
      await new Promise(r => setTimeout(r, 600));
    }
    return 'failed';
  });
  console.log('put with a gone mesh:', status);
  await p.reload({ waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(700);
  const live2 = await p.$('.nbx-cta-live');
  if (live2) await live2.click();
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(2000);
  console.log('gone flag shown:', await p.evaluate(() => { const g = document.querySelector('.nbx-gone'); return g ? g.textContent.trim() : 'none'; }));
  console.log('line still drawn:', await p.evaluate(() => document.querySelectorAll('.nbx-leaders line').length));
  await p.screenshot({ path: `${OUT}/nb-editor-point-note-gone.png` });

  console.log('done');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
