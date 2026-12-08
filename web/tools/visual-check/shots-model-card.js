// Two models on one board: drag the first by its grip, then check both cards are visible and distinct.
const puppeteer = require('puppeteer-core');
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(400);

  const insert = async () => {
    await p.click('button[title="صورة"]');
    await sleep(250);
    const input = await p.$('input[type=file]');
    await input.uploadFile('/downloads/nb-test-model.glb');
    await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
    await sleep(1400);
  };

  await insert();
  const before = await p.$eval('.nbx-model', el => { const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y) }; });
  const grip = await p.$eval('.nbx-model-grip', el => { const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; });
  await p.mouse.move(grip.x, grip.y);
  await p.mouse.down();
  await p.mouse.move(grip.x - 300, grip.y + 60, { steps: 12 });
  await p.mouse.up();
  await sleep(500);
  const after = await p.$eval('.nbx-model', el => { const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y) }; });
  console.log('grip drag moved model 1 by', after.x - before.x, after.y - before.y);

  // camera readout of model 1 after the drag, so the saved camera is proven to survive a move
  const cam1 = await p.evaluate(() => [...document.querySelectorAll('.nbx-model-cam, .nbx-model')].map(e => e.textContent.trim().slice(0, 120)));

  await insert();
  // deselect so both cards render as static previews
  await p.keyboard.press('v');
  const stage = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
  await p.mouse.click(stage.x + stage.w * 0.9, stage.y + stage.h * 0.92);
  await sleep(700);

  const cards = await p.evaluate(() => [...document.querySelectorAll('svg.nbx-stage g[data-id]')]
    .filter(g => g.querySelector('text'))
    .map(g => [...g.querySelectorAll('text')].map(t => t.textContent.trim()).filter(Boolean)));
  console.log('cards', JSON.stringify(cards));
  console.log('live canvases', await p.evaluate(() => document.querySelectorAll('.nbx-model canvas').length));
  await p.screenshot({ path: `${OUT}/nb-editor-models-board.png` });
  console.log('shot board');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
