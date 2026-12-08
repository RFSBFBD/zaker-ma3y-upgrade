// Checks the text block: wrapping inside its box, per-paragraph base direction for mixed Arabic/Latin, and marks.
const puppeteer = require('puppeteer-core');
const URL = 'http://localhost:4322/notebook/1';
const OUT = '/downloads';
const sleep = ms => new Promise(r => setTimeout(r, ms));

const PARA = 'Beta blockers تقلل معدل ضربات القلب وتُستخدم في ارتفاع الضغط. الجرعة تبدأ بـ 25 mg مرتين يوميًا، وتُرفع تدريجيًا حسب الاستجابة.';

(async () => {
  const b = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  const errors = [];
  p.on('pageerror', e => errors.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto(URL, { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(500);

  const box = await p.$eval('svg.nbx-stage', el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });

  // a long mixed paragraph in a text element
  await p.keyboard.press('t');
  await p.mouse.click(box.x + box.w * 0.3, box.y + box.h * 0.2);
  await sleep(250);
  await p.click('#nb-text');
  await p.type('#nb-text', PARA, { delay: 2 });
  await p.evaluate(() => document.getElementById('nb-text').blur());
  await sleep(250);

  // marks: bold + underline
  await p.click('.nbx-marks button:nth-child(1)');
  await sleep(120);
  await p.click('.nbx-marks button:nth-child(3)');
  await sleep(200);

  const info = await p.evaluate(() => {
    const g = [...document.querySelectorAll('svg.nbx-stage g[data-id]')].find(x => x.querySelector('text'));
    if (!g) return { error: 'no text element' };
    const texts = [...g.querySelectorAll('text')];
    const box = g.querySelector('rect');
    const br = box.getBBox();
    return {
      lines: texts.length,
      sample: texts.slice(0, 3).map(t => ({ txt: t.textContent.slice(0, 40), dir: t.getAttribute('direction'), anchor: t.getAttribute('text-anchor'), weight: t.getAttribute('font-weight'), deco: t.getAttribute('text-decoration'), w: Math.round(t.getBBox().width), x: Math.round(t.getBBox().x) })),
      boxW: Math.round(br.width),
      widest: Math.round(Math.max(...texts.map(t => t.getBBox().width))),
      overflowRight: Math.round(Math.max(...texts.map(t => t.getBBox().x + t.getBBox().width)) - (br.x + br.width)),
      overflowLeft: Math.round(br.x - Math.min(...texts.map(t => t.getBBox().x))),
    };
  });
  console.log('text layout', JSON.stringify(info));

  // an Arabic-first paragraph and a Latin-first paragraph side by side, to show per-paragraph direction
  await p.keyboard.press('t');
  await p.mouse.click(box.x + box.w * 0.3, box.y + box.h * 0.52);
  await sleep(250);
  await p.click('#nb-text');
  await p.type('#nb-text', 'المضاد الحيوي يوقف نمو البكتيريا.\nAmoxicillin is taken three times a day.', { delay: 2 });
  await p.evaluate(() => document.getElementById('nb-text').blur());
  await sleep(250);
  const dirs = await p.evaluate(() => {
    const gs = [...document.querySelectorAll('svg.nbx-stage g[data-id]')].filter(x => x.querySelector('text'));
    const last = gs[gs.length - 1];
    return [...last.querySelectorAll('text')].map(t => ({ txt: t.textContent.slice(0, 24), dir: t.getAttribute('direction') }));
  });
  console.log('per-paragraph direction', JSON.stringify(dirs));

  await p.evaluate(() => { const g = [...document.querySelectorAll('svg.nbx-stage g[data-id]')].find(x => x.querySelector('text')); g?.scrollIntoView?.(); });
  await sleep(200);
  await p.screenshot({ path: `${OUT}/nb-editor-text.png` });
  console.log('shot text');
  console.log('errors', JSON.stringify(errors.slice(0, 5)));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
