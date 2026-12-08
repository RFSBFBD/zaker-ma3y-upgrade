// Inserts a real GLB through the editor's picker, orbits it, picks a structure, freezes the view, and reads back
// what the server received: the camera and the structure must be part of the document.
const puppeteer = require('puppeteer-core');
const URL = 'http://localhost:4322/notebook/1';
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({
    executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome',
    headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  const p = await b.newPage();
  const errors = [];
  p.on('pageerror', e => errors.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto(URL, { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(500);

  await p.click('button[title="صورة"]');
  await sleep(300);
  const input = await p.$('input[type=file]');
  await input.uploadFile('/downloads/nb-test-model.glb');

  // the overlay only exists while the model element is selected
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(2500);

  const viewer = await p.evaluate(() => {
    const c = document.querySelector('.nbx-model canvas');
    const gl = c && (c.getContext('webgl2') || c.getContext('webgl'));
    return { hasCanvas: !!c, w: c && c.width, h: c && c.height, webgl: !!gl,
             ready: !document.querySelector('.nbx-model .msg') };
  });
  console.log('viewer', JSON.stringify(viewer));

  // structures come from the model's own mesh names
  const structures = await p.$$eval('.nbx-props button', bs => bs.map(b => b.textContent.trim()).filter(t => t && t.length < 24));
  console.log('props buttons', JSON.stringify(structures.slice(0, 10)));

  // orbit the model with the pointer, so the camera it saves is not the default one
  const rect = await p.$eval('.nbx-model canvas', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  await p.mouse.move(rect.x + rect.w * 0.5, rect.y + rect.h * 0.5);
  await p.mouse.down();
  await p.mouse.move(rect.x + rect.w * 0.72, rect.y + rect.h * 0.42, { steps: 12 });
  await p.mouse.up();
  await sleep(600);

  // pick a structure, then freeze the view
  const picked = await p.evaluate(() => {
    const btn = [...document.querySelectorAll('.nbx-props button')].find(b => b.textContent.trim() === 'atrium');
    if (!btn) return false;
    btn.click();
    return true;
  });
  await sleep(400);
  const frozen = await p.evaluate(() => {
    const btn = [...document.querySelectorAll('.nbx-props button')].find(b => /ثبّت المنظر|المنظر مثبّت/.test(b.textContent));
    if (!btn) return false;
    btn.click();
    return true;
  });
  await sleep(500);
  console.log('picked structure', picked, 'froze', frozen);

  await sleep(1800);
  const saved = await p.evaluate(async () => (await fetch('/api/__last-put')).json());
  const doc = saved.lastPut && saved.lastPut.document;
  const model = doc ? doc.elements.find(e => e.type === 'model3d') : null;
  console.log('saved', JSON.stringify({
    version: saved.version,
    element: model ? {
      type: model.type, asset_id: model.content.asset_id, asset_version: model.content.asset_version,
      camera: model.content.camera, structure: model.content.structure, frozen: model.content.meta && model.content.meta.frozen,
      refs: model.refs, inline: JSON.stringify(model).includes('data:'),
    } : null,
    bytes: JSON.stringify(doc || {}).length,
  }));

  await p.screenshot({ path: `${OUT}/nb-editor-model.png` });
  console.log('shot model');
  console.log('errors', JSON.stringify(errors.slice(0, 5)));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
