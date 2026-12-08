// Two models on one board, one selected: checks the static card identifies each model and does not look live.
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

  const stage = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });

  for (let i = 0; i < 2; i++) {
    await p.click('button[title="صورة"]');
    await sleep(250);
    const input = await p.$('input[type=file]');
    await input.uploadFile('/downloads/nb-test-model.glb');
    await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
    await sleep(1200);
    if (i === 0) {
      // move the first model to the left so both are visible
      await p.mouse.move(stage.x + stage.w * 0.5, stage.y + stage.h * 0.5);
      await p.mouse.down();
      await p.mouse.move(stage.x + stage.w * 0.3, stage.y + stage.h * 0.35, { steps: 10 });
      await p.mouse.up();
      await sleep(300);
    }
  }

  // deselect: click empty board space with the select tool
  await p.keyboard.press('v');
  await p.mouse.click(stage.x + stage.w * 0.85, stage.y + stage.h * 0.85);
  await sleep(600);

  const cards = await p.evaluate(() => [...document.querySelectorAll('svg.nbx-stage g[data-id]')]
    .filter(g => g.querySelector('text'))
    .map(g => [...g.querySelectorAll('text')].map(t => t.textContent.trim()).filter(Boolean)));
  console.log('cards', JSON.stringify(cards));
  const live = await p.evaluate(() => document.querySelectorAll('.nbx-model canvas').length);
  console.log('live canvases', live);
  await p.screenshot({ path: `${OUT}/nb-editor-models-board.png` });
  console.log('shot board');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
