const http = require('http'), fs = require('fs'), path = require('path');
const ROOT = '/tmp/live/web/dist/web/browser';
const ROWS = [
 { id: 7, title: 'About Heart Valve Disease', kind: 'reference', licence: 'public-domain', status: 'draft', chunks: 12, chars: 10303, faculties: ['human-medicine','nursing'], language: 'en', url: 'https://www.cdc.gov/heart-disease/about/heart-valve-disease.html', year: 2026, publisher: 'CDC', authors: 'CDC', attribution: 'CDC — About Heart Valve Disease. Page updated 2026-01-28. Accessed 8 Dec 2026. US federal work in the public domain; images and third-party material excluded.', reviewed_at: null },
 { id: 8, title: 'Outcomes after Transcatheter Mitral Valve Implantation: A Literature Review', kind: 'paper', licence: 'cc-by-4.0', status: 'published', chunks: 26, chars: 26206, faculties: ['human-medicine'], language: 'en', url: 'https://pmc.ncbi.nlm.nih.gov/articles/PMC9783604/', year: 2022, publisher: 'Journal of Personalized Medicine (MDPI)', authors: 'Samanidis G, Kanakis M, Perreas K', attribution: 'Samanidis G, Kanakis M, Perreas K. J Pers Med. 2022;12(12):2074. CC BY 4.0.', reviewed_at: '2026-12-08T12:00:00' },
 { id: 9, title: 'مرجع مرخّص: أساسيات علم الأدوية', kind: 'textbook', licence: 'owner', status: 'retired', chunks: 41, chars: 48000, faculties: ['pharmacy'], language: 'ar', url: 'https://example.org/pharm', year: 2024, publisher: 'ناشر', authors: 'مؤلف', attribution: 'مرخّص للمنصة من محمد — استُخدم بموجب الترخيص الممنوح.', reviewed_at: '2026-12-01T10:00:00' },
];
const LIC = { 'cc0': 'CC0 1.0 (ملكية عامة)', 'public-domain': 'ملكية عامة', 'cc-by-3.0': 'CC BY 3.0 (نسب المصنف)', 'cc-by-4.0': 'CC BY 4.0 (نسب المصنف)', 'cc-by-sa-3.0': 'CC BY-SA 3.0', 'cc-by-sa-4.0': 'CC BY-SA 4.0', 'owner': 'محتوى مملوك للمنصة أو مرخّص لها' };
const ME = { csrf: 'x', user: { id: 1, name: 'أدمن تجريبي', role: 'admin', faculty_id: 'pharmacy', faculty: 'صيدلة', level: 1, stage: 'basic' }, access: { state: 'admin', days_left: null, reason: null }, storage: { derived_bytes: 0, temp_bytes: 0, quota_bytes: 1 }, whatsapp_number: '', capabilities: { ai: true, illustrations: true } };
http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x'); const p = decodeURIComponent(u.pathname);
  const json = (o, c = 200) => { res.writeHead(c, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (p === '/api/me') return json(ME);
  if (p === '/api/admin/knowledge/sources' && req.method === 'GET') return json({ sources: ROWS, licences: LIC });
  if (/^\/api\/admin\/knowledge\/sources\/\d+$/.test(p) && req.method === 'GET') {
    const id = +p.split('/').pop(); const r = ROWS.find(x => x.id === id) || ROWS[0];
    return json({ id, title: r.title, status: r.status, licence: r.licence, attribution: r.attribution, chunks: [
      { n: 1, heading: 'Key points', page: '', text: 'Heart valve disease isn’t as common as many other heart conditions, so patients may not easily recognize its signs and symptoms.' },
      { n: 2, heading: 'What it is', page: '12', text: 'Heart valve disease is when any valve in the heart has damage or is diseased. The mitral valve allows blood to flow from the left atrium to the left ventricle.' },
      { n: 3, heading: 'What it is', page: '13', text: 'The aortic valve allows blood to flow from the left ventricle to the aorta.' }] });
  }
  if (p.startsWith('/api/')) return json({ ok: true });
  const f = path.join(ROOT, p === '/' ? 'index.html' : p);
  const MIME = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.html': 'text/html', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.webmanifest': 'application/manifest+json' };
  if (fs.existsSync(f) && fs.statSync(f).isFile()) { res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream' }); return fs.createReadStream(f).pipe(res); }
  res.writeHead(200, { 'content-type': 'text/html' }); fs.createReadStream(path.join(ROOT, 'index.html')).pipe(res);
}).listen(4321, () => console.log('mock on 4321'));
