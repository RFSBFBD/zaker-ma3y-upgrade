const puppeteer = require('puppeteer-core');
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new',
    args: ['--no-sandbox','--disable-dev-shm-usage','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 720 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('svg.nbx-stage');
  await p.click('button[title="مكتبة المجسمات"]');
  await p.waitForSelector('.nbx-models .nbx-thumb');
  await sleep(500);
  console.log(JSON.stringify(await p.evaluate(() => {
    const lab = document.querySelector('.nbx-upload-line');
    const r = lab.getBoundingClientRect();
    const cs = getComputedStyle(lab);
    const panel = document.querySelector('.nbx-models');
    const pr = panel.getBoundingClientRect();
    const inner = [...lab.childNodes].map(n => ({ tag: n.nodeName, text: (n.textContent || '').slice(0, 40) }));
    return { labelBox: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
      panelBox: [Math.round(pr.x), Math.round(pr.y), Math.round(pr.width), Math.round(pr.height)],
      panelScroll: [panel.scrollHeight, panel.clientHeight],
      style: { display: cs.display, position: cs.position, transform: cs.transform, textShadow: cs.textShadow,
               textDecoration: cs.textDecorationLine, lineHeight: cs.lineHeight, fontSize: cs.fontSize, marginTop: cs.marginTop },
      inner };
  }), null, 1));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
