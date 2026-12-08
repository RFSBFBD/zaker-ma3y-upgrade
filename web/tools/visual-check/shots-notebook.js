// Drives the notebook editor the way a student would: pen strokes with pressure, shapes, text, sticky notes,
// undo/redo, then a screenshot of the board and of page mode. Proves the engine works, not just that it renders.
const puppeteer = require('puppeteer-core');
const URL = 'http://localhost:4322/notebook/1';
const OUT = '/downloads';

const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  const errors = [];
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  p.on('pageerror', e => errors.push('pageerror: ' + e.message));

  await p.setViewport({ width: 1280, height: 900, deviceScaleFactor: 1 });
  await p.goto(URL, { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage', { timeout: 15000 });
  await sleep(600);

  const box = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  console.log('stage box', JSON.stringify(box));

  const count = () => p.$$eval('svg.nbx-stage g[data-id]', gs => gs.length);

  // A pen stroke drawn with pen pressure events: the line should thin and thicken along the stroke.
  const stroke = (points) => p.evaluate(pts => {
    const svg = document.querySelector('svg.nbx-stage');
    const ev = (type, x, y, pressure) => new PointerEvent(type, {
      bubbles: true, cancelable: true, composed: true, pointerId: 1, pointerType: 'pen', isPrimary: true,
      pressure, buttons: type === 'pointerup' ? 0 : 1, clientX: x, clientY: y,
    });
    svg.dispatchEvent(ev('pointerdown', pts[0][0], pts[0][1], pts[0][2]));
    for (let i = 1; i < pts.length; i++) svg.dispatchEvent(ev('pointermove', pts[i][0], pts[i][1], pts[i][2]));
    const last = pts[pts.length - 1];
    svg.dispatchEvent(ev('pointerup', last[0], last[1], 0));
  }, points);

  const wave = (cx, cy, len, amp, n, from, to) => {
    const out = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      out.push([cx - len / 2 + len * t, cy + Math.sin(t * Math.PI * 2) * amp, from + (to - from) * t]);
    }
    return out;
  };

  // 1) a pressure-varying pen stroke, like a stylus would send
  await p.keyboard.press('p');
  await stroke(wave(box.x + box.w * 0.3, box.y + box.h * 0.28, box.w * 0.34, 34, 90, 0.15, 1));
  await sleep(150);

  // 2) a second stroke with the mouse (constant pressure), an annotation underline
  await p.mouse.move(box.x + box.w * 0.12, box.y + box.h * 0.55);
  await p.mouse.down();
  for (let i = 1; i <= 24; i++) await p.mouse.move(box.x + box.w * 0.12 + i * 12, box.y + box.h * 0.55 + Math.sin(i / 4) * 3);
  await p.mouse.up();
  await sleep(150);

  // 3) a highlighter band
  await p.keyboard.press('m');
  await stroke(wave(box.x + box.w * 0.55, box.y + box.h * 0.62, box.w * 0.3, 6, 40, 0.5, 0.5));
  await sleep(150);

  // 4) a rectangle and an arrow
  await p.keyboard.press('r');
  await p.mouse.move(box.x + box.w * 0.62, box.y + box.h * 0.22);
  await p.mouse.down();
  await p.mouse.move(box.x + box.w * 0.85, box.y + box.h * 0.22, { steps: 8 });
  await p.mouse.move(box.x + box.w * 0.85, box.y + box.h * 0.40, { steps: 8 });
  await p.mouse.up();
  await sleep(150);
  await p.keyboard.press('a');
  await p.mouse.move(box.x + box.w * 0.5, box.y + box.h * 0.45);
  await p.mouse.down();
  await p.mouse.move(box.x + box.w * 0.6, box.y + box.h * 0.32, { steps: 10 });
  await p.mouse.up();
  await sleep(150);

  // 5) a text note, typed into the selected element
  await p.keyboard.press('t');
  await p.mouse.click(box.x + box.w * 0.1, box.y + box.h * 0.18);
  await sleep(250);
  await p.click('#nb-text');
  await p.type('#nb-text', 'Beta blockers: قلل معدل الضربات', { delay: 6 });
  await p.evaluate(() => document.getElementById('nb-text').blur());
  await sleep(200);

  // 6) a sticky note
  await p.keyboard.press('s');
  await p.mouse.click(box.x + box.w * 0.16, box.y + box.h * 0.72);
  await sleep(250);
  await p.click('#nb-text');
  await p.type('#nb-text', 'أراجع الأعراض الجانبية', { delay: 6 });
  await p.evaluate(() => document.getElementById('nb-text').blur());
  await sleep(200);

  const drawn = await count();
  console.log('elements after drawing', drawn);

  // 7) undo / redo: operations, one step at a time. The last operation is the sticky's text, the one
  // before it is the sticky itself, so two steps back must remove the note and the element.
  const texts = () => p.$$eval('svg.nbx-stage g[data-id] text', ts => ts.map(t => t.textContent.trim()).join(' | '));
  const before = await texts();
  const undo = async () => { await p.keyboard.down('Control'); await p.keyboard.press('z'); await p.keyboard.up('Control'); await sleep(180); };
  const redo = async () => { await p.keyboard.down('Control'); await p.keyboard.down('Shift'); await p.keyboard.press('z'); await p.keyboard.up('Shift'); await p.keyboard.up('Control'); await sleep(180); };
  await undo();
  const afterOneUndo = await texts();
  await undo();
  const afterTwoUndos = await count();
  await redo();
  await redo();
  const afterRedo = await count();
  console.log('undo/redo', JSON.stringify({ drawn, afterOneUndo, afterTwoUndos, afterRedo, before }));

  // 8) let the debounced autosave land, then look at what the server received
  await sleep(1800);
  const saved = await p.evaluate(async () => (await fetch('/api/__last-put')).json());
  const doc = saved.lastPut && saved.lastPut.document;
  const byType = {};
  for (const el of doc ? doc.elements : []) byType[el.type] = (byType[el.type] || 0) + 1;
  const strokes = doc ? doc.elements.filter(e => e.type === 'stroke') : [];
  const pts = strokes[0] ? strokes[0].content.points : [];
  console.log('saved', JSON.stringify({
    puts: saved.puts, version: saved.version, schema: doc && doc.schema, mode: doc && doc.mode,
    elements: doc ? doc.elements.length : 0, byType,
    strokePoints: pts.length,
    pressure: pts.length ? [Math.min(...pts.map(x => x[2])), Math.max(...pts.map(x => x[2]))] : null,
    inlineData: JSON.stringify(doc || {}).includes('data:'),
    bytes: JSON.stringify(doc || {}).length,
  }));

  await p.screenshot({ path: `${OUT}/nb-editor-canvas.png` });
  console.log('shot canvas');

  // 9) page mode, same document
  await p.click('.nbx-seg button[data-mode="page"]');
  await sleep(900);
  await p.screenshot({ path: `${OUT}/nb-editor-page.png` });
  console.log('shot page');

  const overflow = await p.evaluate(() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth }));
  console.log('overflow', JSON.stringify(overflow));
  console.log('console errors', JSON.stringify(errors.slice(0, 6)));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
