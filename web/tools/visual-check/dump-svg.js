// Seed a two-page Arabic document, then dump exactly what the exporter would serialise.
const puppeteer = require('puppeteer-core');
const fs = require('fs');
const sleep = ms => new Promise(r => setTimeout(r, ms));

const SEED = {
  schema: 'nibras.notebook/v1', schema_version: 2, mode: 'page',
  page: { size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36 },
  pages: [
    { id: 'p1', size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36, elements: [
      { id: 'e1', type: 'text', geometry: { x: 0.12, y: 0.1, w: 0.76, h: 0.12 }, content: { text: 'الجهاز القلبي — المحاضرة ٣' }, style: { font_size: 30, font_weight: 700, dir: 'rtl' } },
      { id: 'e2', type: 'text', geometry: { x: 0.12, y: 0.26, w: 0.76, h: 0.2 }, content: { text: 'الشريان الأورطي بيطلع من البطين الأيسر، والوريد الأجوف بيصب في الأذين الأيمن.' }, style: { font_size: 20, dir: 'rtl', line_height: 1.5 } },
      { id: 'e3', type: 'shape', geometry: { x: 0.15, y: 0.55, w: 0.3, h: 0.15 }, content: { color: '#1F5FA8', width: 3, meta: { shape: 'ellipse' } } },
    ] },
    { id: 'p2', size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36, elements: [
      { id: 'e4', type: 'text', geometry: { x: 0.12, y: 0.1, w: 0.76, h: 0.12 }, content: { text: 'الصفحة التانية: الصمامات' }, style: { font_size: 26, font_weight: 700, dir: 'rtl' } },
    ] },
  ],
  elements: [], assets: [], meta: {},
};

(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');

  const status = await p.evaluate(async (doc) => {
    const card = await (await fetch('/api/notebooks/1')).json();
    const r = await fetch('/api/notebooks/1', { method: 'PUT', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ base_version: card.version, request_id: 'req-seed-000009', document: doc }) });
    return r.status;
  }, SEED);
  console.log('seed PUT', status);
  await p.reload({ waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(700);

  const info = await p.evaluate(() => {
    const svg = document.querySelector('svg.nbx-stage');
    const texts = [...svg.querySelectorAll('text')].map(t => ({
      text: t.textContent.trim().slice(0, 30),
      x: t.getAttribute('x'), y: t.getAttribute('y'), anchor: t.getAttribute('text-anchor'),
      dirAttr: t.getAttribute('direction'),
      bbox: (() => { const r = t.getBBox(); return { x: Math.round(r.x), w: Math.round(r.width) }; })(),
      cs: (() => { const c = getComputedStyle(t); return { font: c.fontFamily.slice(0, 30), size: c.fontSize, anchor: c.textAnchor, dir: c.direction }; })(),
    }));
    return { viewBox: svg.getAttribute('viewBox'), texts };
  });
  console.log(JSON.stringify(info, null, 1).slice(0, 3000));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
