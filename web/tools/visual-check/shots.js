// npm i -D puppeteer-core  (uses the Chrome already installed on the machine)
const puppeteer = require('puppeteer-core');
const URL = 'http://localhost:4321/' + ['الإدارة', 'المكتبة-الطبية'].map(encodeURIComponent).join('/');
const OUT = '/downloads';
(async () => {
  const b = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const p = await b.newPage();
  const go = async (w, h) => { await p.setViewport({ width: w, height: h, deviceScaleFactor: 1 }); await p.goto(URL, { waitUntil: 'networkidle2' }); await new Promise(r => setTimeout(r, 700)); await p.addStyleTag({ content: 'header{position:static !important}' }); await new Promise(r => setTimeout(r, 200)); };
  const shot = async (name, full = true) => { await p.screenshot({ path: `${OUT}/${name}.png`, fullPage: full }); console.log('shot', name); };

  await go(1280, 900); await shot('kb-1-list-desktop');
  const box = async (sel, v) => { await p.click(sel); await p.evaluate(s => { document.querySelector(s).value = ''; }, sel); await p.type(sel, v); };
  await box('[data-f="title"]', 'كتاب التشريح المرخّص — الطبعة الرابعة');
  await box('[data-f="authors"]', 'د. أحمد سامي');
  await box('[data-f="publisher"]', 'دار النشر الجامعي');
  await box('[data-f="year"]', '2024');
  await p.select('[data-f="licence"]', 'owner');
  await p.select('[data-f="language"]', 'ar');
  await box('[data-f="faculties"]', 'human-medicine, nursing');
  await box('[data-f="url"]', 'https://example.org/anatomy');
  await box('[data-f="attribution"]', 'مرخّص للمنصة — نسخة الطبعة الرابعة 2024');
  await p.type('[data-f="text"]', '# الفصل الأول\n## الصمام المترالي\n[ص 12]\nالصمام المترالي بين الأذين الأيسر والبطين الأيسر وبيمنع رجوع الدم.');
  await shot('kb-2-form-desktop');
  await p.click('[data-preview="7"]'); await new Promise(r => setTimeout(r, 500));
  await p.evaluate(() => document.querySelector('[data-chunks]')?.scrollIntoView({ block: 'center' })); await new Promise(r => setTimeout(r, 300));
  await shot('kb-3-preview-desktop');

  await go(390, 844);
  const overflow = await p.evaluate(() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth }));
  console.log('mobile overflow check', JSON.stringify(overflow));
  await shot('kb-4-list-mobile');
  await p.click('[data-preview="7"]'); await new Promise(r => setTimeout(r, 500));
  await p.evaluate(() => document.querySelector('[data-chunks]')?.scrollIntoView({ block: 'center' })); await new Promise(r => setTimeout(r, 300));
  await shot('kb-5-preview-mobile');
  await p.evaluate(() => document.querySelector('[data-f="title"]')?.scrollIntoView({ block: 'center' })); await new Promise(r => setTimeout(r, 300));
  await shot('kb-6-form-mobile');
  const overflow2 = await p.evaluate(() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth }));
  console.log('mobile overflow after interactions', JSON.stringify(overflow2));
  await b.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
