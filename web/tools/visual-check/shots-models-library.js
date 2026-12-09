// The model library is the default way in: prepared models with their credit and atlas coverage, before placing.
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

  await p.click('button[title="مكتبة المجسمات"]');
  await p.waitForSelector('.nbx-models .nbx-thumb', { timeout: 8000 });
  await sleep(400);
  console.log('cards:', await p.$$eval('.nbx-models .nbx-thumb', els => els.length));
  console.log('credits on cards:', await p.$$eval('.nbx-models .nbx-credit', els => els.map(e => e.textContent.trim())));
  console.log('atlas badges:', await p.$$eval('.nbx-models .nbx-mbadge', els => els.map(e => e.textContent.trim())));
  console.log('upload path still there:', await p.$$eval('.nbx-upload-line', els => els.map(e => e.textContent.trim())));
  await p.screenshot({ path: `${OUT}/nb-model-library.png` });

  // the unmapped model: place it and read what the panel says
  const cards = await p.$$('.nbx-models .nbx-thumb');
  await cards[1].click();
  await p.waitForSelector('.nbx-model canvas', { timeout: 25000 });
  await sleep(1800);
  const grip = await (await p.$('.nbx-model-grip')).boundingBox();
  await p.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await p.mouse.down(); await p.mouse.up();
  await sleep(700);
  console.log('unmapped panel says:', await p.evaluate(() => {
    const t = (document.body.textContent || '').replace(/\s+/g, ' ');
    return t.includes('مش مربوط بالأطلس') ? 'said it is not mapped' : 'did NOT say it';
  }));
  await p.screenshot({ path: `${OUT}/nb-model-unmapped.png` });

  // the atlas browser shows coverage per organism
  await p.click('button[title="الأطلس"]');
  await p.waitForSelector('.nbx-atlas-row', { timeout: 8000 });
  await sleep(300);
  console.log('organism button:', await p.$$eval('.nbx-atlas button', els => els.map(e => e.textContent.trim()).filter(t => t.includes('·'))));
  await p.screenshot({ path: `${OUT}/nb-atlas-coverage.png` });
  console.log('done');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
