// The licence line where the anatomy is used, and in the site footer. 1280x720, the angle the owner inspects.
const puppeteer = require('puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new',
    args: ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 720 });
  await p.goto('http://localhost:4322/notebook/1', { waitUntil: 'networkidle2' });
  await p.waitForSelector('button[title="الأطلس"]', { timeout: 15000 });
  await p.click('button[title="الأطلس"]');
  await p.waitForSelector('.nbx-atlas', { timeout: 10000 });
  await new Promise(r => setTimeout(r, 900));
  await (await p.$('.nbx-atlas')).screenshot({ path: '/downloads/nb-atlas-credit.png' });
  // The landing page is for visitors: answer /api/me with 401 so the app keeps it instead of redirecting home.
  await p.setRequestInterception(true);
  p.on('request', r => (r.url().endsWith('/api/me')
    ? r.respond({ status: 401, contentType: 'application/json', body: '{"detail":"unauthorized"}' })
    : r.continue()));
  await p.goto('http://localhost:4322/', { waitUntil: 'networkidle2' });
  await new Promise(r => setTimeout(r, 1500));
  console.log('url now', p.url());
  const foot = await p.$('.site-foot');
  console.log('footer?', !!foot);
  if (foot) {
    await foot.scrollIntoView();
    await new Promise(r => setTimeout(r, 400));
    await foot.screenshot({ path: '/downloads/nb-landing-credit.png' });
  } else {
    await p.screenshot({ path: '/downloads/nb-landing-credit.png' });
  }
  await b.close();
})();
