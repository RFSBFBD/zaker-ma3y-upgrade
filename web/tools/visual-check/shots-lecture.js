const puppeteer = require('/tmp/live/web/node_modules/puppeteer-core');
const URL = 'http://localhost:4321/' + ['محاضرة','5'].map(encodeURIComponent).join('/');
const OUT = '/downloads';
(async () => {
  const b = await puppeteer.launch({ executablePath: '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox','--disable-dev-shm-usage'] });
  const p = await b.newPage();
  const findChat = async () => {
    const texts = await p.evaluate(() => [...document.querySelectorAll('button,a')].map((x, i) => i + ':' + (x.textContent || '').trim().slice(0, 20)));
    for (const t of texts) {
      const i = +t.split(':')[0];
      await p.evaluate(n => { const el = [...document.querySelectorAll('button,a')][n]; el && el.click(); }, i);
      await new Promise(r => setTimeout(r, 350));
      if (await p.evaluate(() => !!document.querySelector('.sourced'))) return t;
    }
    return null;
  };
  const go = async (w, h) => { await p.setViewport({ width: w, height: h }); await p.goto(URL, { waitUntil: 'networkidle2' }); await new Promise(r => setTimeout(r, 900)); await p.addStyleTag({ content: 'header{position:static !important}' }); await new Promise(r => setTimeout(r, 200)); };
  await go(1366, 900);
  console.log('chat tab', await findChat());
  await p.evaluate(() => document.querySelector('.sourced')?.scrollIntoView({ block: 'center' })); await new Promise(r => setTimeout(r, 300));
  await p.screenshot({ path: OUT + '/chat-sourced-1366.png' });
  await go(390, 844);
  await findChat();
  await p.evaluate(() => document.querySelector('.sourced')?.scrollIntoView({ block: 'center' })); await new Promise(r => setTimeout(r, 300));
  await p.screenshot({ path: OUT + '/chat-sourced-390.png' });
  console.log('mobile', JSON.stringify(await p.evaluate(() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth }))));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
