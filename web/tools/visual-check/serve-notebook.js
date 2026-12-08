// Mock API for the notebook editor screenshots. Serves the built app and answers /api/notebooks.
const http = require('http'), fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '../../dist/web/browser');
const PORT = 4322;

const ME = { csrf: 'x', user: { id: 1, name: 'طالب تجريبي', role: 'student', faculty_id: 'human-medicine', faculty: 'الطب البشري', level: 2, stage: 'basic' },
  access: { state: 'trial', days_left: 9, reason: null }, storage: { derived_bytes: 0, temp_bytes: 0, quota_bytes: 50000000 },
  whatsapp_number: '', capabilities: { ai: true, illustrations: true } };

let version = 3;
let document = { schema: 'nibras.notebook/v1', schema_version: 1, mode: 'canvas', page: null, elements: [], assets: [], meta: {} };
let lastPut = null;
let puts = 0;

const card = () => ({
  id: 1, title: 'فارما — الجهاز القلبي', subject_id: 4, lecture_id: null, mode: document.mode, version,
  schema_version: 1, faculty_id: 'human-medicine', doc_bytes: JSON.stringify(document).length,
  element_count: document.elements.length, created_at: '2026-12-08T15:00:00Z', updated_at: new Date().toISOString(),
  document,
});

http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  const p = decodeURIComponent(u.pathname);
  const json = (o, c = 200) => { res.writeHead(c, { 'content-type': 'application/json; charset=utf-8' }); res.end(JSON.stringify(o)); };
  let raw = '';
  req.on('data', d => { raw += d; });
  req.on('end', () => {
    if (p === '/api/me') return json(ME);
    if (p === '/api/notebooks/1' && req.method === 'GET') return json(card());
    if (p === '/api/notebooks/1' && req.method === 'PUT') {
      const body = JSON.parse(raw || '{}');
      lastPut = body; puts++;
      if (body.base_version !== version) {
        return json({ detail: { code: 'version_conflict', message: 'stale', current_version: version, document } }, 409);
      }
      document = body.document;
      version++;
      return json(card());
    }
    if (p === '/api/notebooks/1/versions' && req.method === 'GET') return json({ items: [{ version, doc_bytes: 10, element_count: document.elements.length, request_id: lastPut?.request_id || null, created_at: new Date().toISOString(), created_by: 1 }] });
    if (p === '/api/notebooks' && req.method === 'POST') { document = { schema: 'nibras.notebook/v1', schema_version: 1, mode: 'canvas', page: null, elements: [], assets: [], meta: {} }; version = 1; return json(card(), 201); }
    if (p === '/api/notebooks' && req.method === 'GET') return json({ items: [card()], next_cursor: null });
    if (p === '/api/__last-put') return json({ puts, version, lastPut });
    if (p.startsWith('/api/')) return json({ ok: true });
    const f = path.join(ROOT, p === '/' ? 'index.html' : p);
    const MIME = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.html': 'text/html', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.webmanifest': 'application/manifest+json' };
    if (fs.existsSync(f) && fs.statSync(f).isFile()) { res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream' }); return fs.createReadStream(f).pipe(res); }
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    fs.createReadStream(path.join(ROOT, 'index.html')).pipe(res);
  });
}).listen(PORT, () => console.log('notebook mock on ' + PORT));
