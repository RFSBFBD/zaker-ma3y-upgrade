// PDF export: two pages with Arabic, one download, and the file that lands on disk is what we inspect.
const puppeteer = require('puppeteer-core');
const fs = require('fs');
const OUT = '/downloads';
const DL = '/tmp/dl';
const sleep = ms => new Promise(r => setTimeout(r, ms));

const text = (id, t, geo) => ({ id, type: 'text', geometry: geo, content: { text: t }, style: { font_size: 22, dir: 'rtl' } });

(async () => {
  fs.rmSync(DL, { recursive: true, force: true });
  fs.mkdirSync(DL, { recursive: true });

  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 900 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');

  const saved = await p.evaluate(async () => {
    const card = await (await fetch('/api/notebooks/1')).json();
    const doc = {
      schema: 'nibras.notebook/v1', schema_version: 2, mode: 'page',
      page: { size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36 },
      pages: [
        { id: 'p1', size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36,
          elements: [
            { id: 'e1', type: 'text', geometry: { x: 0.12, y: 0.1, w: 0.76, h: 0.12 }, content: { text: 'الجهاز القلبي — المحاضرة ٣' }, style: { font_size: 30, font_weight: 700, dir: 'rtl' } },
            { id: 'e2', type: 'text', geometry: { x: 0.12, y: 0.26, w: 0.76, h: 0.2 }, content: { text: 'الشريان الأورطي بيطلع من البطين الأيسر، والوريد الأجوف بيصب في الأذين الأيمن.' }, style: { font_size: 20, dir: 'rtl', line_height: 1.5 } },
            { id: 'e3', type: 'shape', geometry: { x: 0.15, y: 0.55, w: 0.3, h: 0.15 }, content: { color: '#1F5FA8', width: 3, meta: { shape: 'ellipse' } } },
          ] },
        { id: 'p2', size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36,
          elements: [
            { id: 'e4', type: 'text', geometry: { x: 0.12, y: 0.1, w: 0.76, h: 0.12 }, content: { text: 'الصفحة التانية: الصمامات' }, style: { font_size: 26, font_weight: 700, dir: 'rtl' } },
            { id: 'e5', type: 'text', geometry: { x: 0.12, y: 0.24, w: 0.76, h: 0.2 }, content: { text: 'الصمام الميترالي بين الأذين الأيسر والبطين الأيسر، والصمام الثلاثي بين الأيمن.' }, style: { font_size: 20, dir: 'rtl', line_height: 1.5 } },
          ] },
      ],
      elements: [], assets: [], meta: {},
    };
    const r = await fetch('/api/notebooks/1', { method: 'PUT', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ base_version: card.version, request_id: 'req-pdf-000001', document: doc }) });
    return r.status;
  });
  console.log('seeded document, PUT status', saved);

  await p.reload({ waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await sleep(500);

  const client = await p.createCDPSession();
  await client.send('Page.setDownloadBehavior', { behavior: 'allow', downloadPath: DL });

  console.log('pdf button:', await p.$eval('.nbx-pdf', el => el.textContent.trim()).catch(() => 'missing'));
  await p.click('.nbx-pdf');

  let file = null;
  for (let i = 0; i < 40 && !file; i++) {
    await sleep(500);
    const names = fs.readdirSync(DL).filter(n => !n.endsWith('.crdownload'));
    if (names.length) file = names[0];
  }
  console.log('downloaded:', file, file ? fs.statSync(`${DL}/${file}`).size + ' bytes' : '');
  if (file) fs.copyFileSync(`${DL}/${file}`, `/downloads/${file}`);

  await p.screenshot({ path: `${OUT}/nb-editor-pdf.png` });
  console.log('shot pdf');
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
