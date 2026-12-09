// Mock API for the notebook editor screenshots: serves the built app and answers /api/notebooks + /api/assets.
// The upload path really parses the multipart body, hashes the bytes and reads the PNG header, so the editor is
// exercised the same way it will be against the real backend (which has its own tests).
const http = require('http'), fs = require('fs'), path = require('path'), crypto = require('crypto');
const ROOT = path.resolve(__dirname, '../../dist/web/browser');
const PORT = 4322;

const ME = { csrf: 'x', user: { id: 1, name: 'طالب تجريبي', role: 'student', faculty_id: 'human-medicine', faculty: 'الطب البشري', level: 2, stage: 'basic' },
  access: { state: 'trial', days_left: 9, reason: null }, storage: { derived_bytes: 0, temp_bytes: 0, quota_bytes: 50000000 },
  whatsapp_number: '', capabilities: { ai: true, illustrations: true } };

let version = 3;
let document = { schema: 'nibras.notebook/v1', schema_version: 1, mode: 'canvas', page: null, elements: [], assets: [], meta: {} };
let lastPut = null;
let puts = 0;
const assets = [];       // { id, bytes, mime, sha256, width, height, version }
let assetSeq = 0;

const card = () => ({
  id: 1, title: 'فارما — الجهاز القلبي', subject_id: 4, lecture_id: null, mode: document.mode, version,
  schema_version: 1, faculty_id: 'human-medicine', doc_bytes: JSON.stringify(document).length,
  element_count: document.elements.length, created_at: '2026-12-08T15:00:00Z', updated_at: new Date().toISOString(),
  document,
});

const assetCard = a => ({
  id: a.id, kind: a.mime === 'model/gltf-binary' ? 'model3d' : 'image', mime: a.mime, byte_size: a.bytes.length,
  sha256: a.sha256, version: a.version, width: a.width, height: a.height, created_at: new Date().toISOString(),
  url: '/api/assets/' + a.id,
});

function sniff(buf) {
  if (buf.slice(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return 'image/png';
  if (buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff) return 'image/jpeg';
  if (buf.slice(0, 4).toString() === 'RIFF' && buf.slice(8, 12).toString() === 'WEBP') return 'image/webp';
  if (buf.slice(0, 4).toString() === 'glTF') return 'model/gltf-binary';
  return null;
}

function pngSize(buf) {
  if (buf.length < 24) return [null, null];
  return [buf.readUInt32BE(16), buf.readUInt32BE(20)];
}

function multipart(body, boundary) {
  const sep = Buffer.from('--' + boundary);
  const out = [];
  let i = body.indexOf(sep);
  while (i !== -1) {
    const next = body.indexOf(sep, i + sep.length);
    if (next === -1) break;
    const chunk = body.slice(i + sep.length + 2, next - 2);
    const hEnd = chunk.indexOf('\r\n\r\n');
    if (hEnd > -1) {
      const headers = chunk.slice(0, hEnd).toString();
      if (/filename="/.test(headers)) out.push(chunk.slice(hEnd + 4));
    }
    i = next;
  }
  return out;
}

http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  const p = decodeURIComponent(u.pathname);
  const json = (o, c = 200) => { res.writeHead(c, { 'content-type': 'application/json; charset=utf-8' }); res.end(JSON.stringify(o)); };
  const chunks = [];
  req.on('data', d => chunks.push(d));
  req.on('end', () => {
    const raw = Buffer.concat(chunks);

    if (p === '/api/me') return json(ME);

    if (p === '/api/assets' && req.method === 'POST') {
      const ct = req.headers['content-type'] || '';
      const m = /boundary=(.+)$/.exec(ct);
      const files = m ? multipart(raw, m[1].trim()) : [];
      const bytes = files[0];
      if (!bytes) return json({ detail: { code: 'empty_file' } }, 422);
      const mime = sniff(bytes);
      if (!mime) return json({ detail: { code: 'unsupported_asset' } }, 415);
      const sha256 = crypto.createHash('sha256').update(bytes).digest('hex');
      const existing = assets.find(a => a.sha256 === sha256);
      if (existing) return json(assetCard(existing), 201);
      const [w, h] = mime === 'image/png' ? pngSize(bytes) : [null, null];
      const a = { id: ++assetSeq, bytes, mime, sha256, width: w, height: h, version: 1 };
      assets.push(a);
      return json(assetCard(a), 201);
    }
    if (p === '/api/assets' && req.method === 'GET') return json({ items: assets.map(assetCard), count: assets.length });
    const am = /^\/api\/assets\/(\d+)(\/meta)?$/.exec(p);
    if (am) {
      const a = assets.find(x => x.id === Number(am[1]));
      if (!a) return json({ detail: { code: 'asset_not_found' } }, 404);
      if (am[2]) return json(assetCard(a));
      res.writeHead(200, { 'content-type': a.mime, etag: '"' + a.sha256 + '"', 'cache-control': 'private, max-age=31536000, immutable', 'x-content-type-options': 'nosniff' });
      return res.end(a.bytes);
    }

    if (p === '/api/notebooks/1' && req.method === 'GET') return json(card());
    if (p === '/api/notebooks/1' && req.method === 'PUT') {
      const body = JSON.parse(raw.toString() || '{}');
      lastPut = body; puts++;
      if (body.base_version !== version) {
        return json({ detail: { code: 'version_conflict', message: 'stale', current_version: version, document } }, 409);
      }
      document = body.document;
      version++;
      return json(card());
    }
    if (p === '/api/notebooks/1/versions' && req.method === 'GET') return json({ items: [{ version, doc_bytes: 10, element_count: document.elements.length, request_id: lastPut && lastPut.request_id, created_at: new Date().toISOString(), created_by: 1 }] });
    if (p === '/api/notebooks' && req.method === 'POST') {
      document = { schema: 'nibras.notebook/v1', schema_version: 1, mode: 'canvas', page: null, elements: [], assets: [], meta: {} };
      version = 1;
      return json(card(), 201);
    }
    if (p === '/api/notebooks' && req.method === 'GET') return json({ items: [card()], next_cursor: null });
    if (p === '/api/stickers' && req.method === 'GET') {
      const sub = u.searchParams.get('subject') || '';
      const items = [
        { library_id: 1, title: 'كلية يمنى', title_en: 'Right kidney', topic: 'كلى', kind: 'image', interactive: false,
          categories: ['anatomy'], attribution: 'BodyParts3D, CC BY-SA 2.1 Japan', thumb: '/api/library/1/preview' },
        { library_id: 2, title: 'قلب ثلاثي الأبعاد', title_en: 'Heart 3D', topic: 'قلب', kind: 'model3d', interactive: true,
          categories: ['anatomy'], attribution: 'BodyParts3D, CC BY-SA 2.1 Japan', thumb: '/api/library/2/preview' },
      ];
      return json({ categories: [{ key: 'anatomy', count: 2 }],
        items: items.filter(i => !sub || i.categories.includes(sub)), interactive_count: 2 });
    }
    if (p === '/api/models' && req.method === 'GET') {
      const sub = u.searchParams.get('subject') || '';
      const items = [
        { library_id: 2, title: 'قلب ثلاثي الأبعاد', title_en: 'Heart 3D', topic: 'قلب', kind: 'model3d', interactive: true,
          categories: ['anatomy'], attribution: 'BodyParts3D, Copyright 2008 DBCLS, CC BY 4.0', thumb: '/api/library/2/preview',
          source_url: 'https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html', license: 'CC-BY-4.0',
          atlas: { mapped: true, structures: 2 } },
        { library_id: 3, title: 'كبد ثلاثي الأبعاد', title_en: 'Liver 3D', topic: 'كبد', kind: 'model3d', interactive: true,
          categories: ['anatomy'], attribution: 'BodyParts3D, Copyright 2008 DBCLS, CC BY 4.0', thumb: '/api/library/3/preview',
          source_url: 'https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html', license: 'CC-BY-4.0',
          atlas: { mapped: false, structures: 0 } },
      ];
      return json({ categories: [{ key: 'anatomy', count: 2 }],
        items: items.filter(i => !sub || i.categories.includes(sub)), mapped_count: 1 });
    }
    const atlasAssetM = /^\/api\/atlas\/assets\/(\d+)$/.exec(p);
    if (atlasAssetM) {
      const a = assets.find(x => x.id === Number(atlasAssetM[1]));
      if (!a) return json({ detail: 'asset_not_found' }, 404);
      const mapped = a.library_id === 2;
      return json({ asset_id: a.id, mapped, mesh_count: mapped ? 2 : 0,
        structures: mapped ? [{ key: 'heart.atrium', name_ar: 'الأذين', name_en: 'Atrium', meshes: ['atrium'] }] : [] });
    }
    const libm = /^\/api\/library\/(\d+)\/preview$/.exec(p);
    if (libm) {
      const b = fs.readFileSync('/downloads/nb-test-image.png');
      res.writeHead(200, { 'content-type': 'image/png' });
      return res.end(b);
    }
    const usem = /^\/api\/stickers\/(\d+)\/use$/.exec(p);
    if (usem && req.method === 'POST') {
      const id = Number(usem[1]);
      const isModel = id === 2 || id === 3;
      const bytes = fs.readFileSync(isModel ? '/downloads/nb-test-model.glb' : '/downloads/nb-test-image.png');
      const sha256 = crypto.createHash('sha256').update(bytes).digest('hex');
      let a = assets.find(x => x.sha256 === sha256);
      if (!a) {
        a = { id: ++assetSeq, bytes, mime: isModel ? 'model/gltf-binary' : 'image/png', sha256,
              width: isModel ? null : 480, height: isModel ? null : 320, version: 1, library_id: id };
        assets.push(a);
      }
      return json({ asset_id: a.id, asset_version: a.version, kind: isModel ? 'model3d' : 'image', interactive: isModel,
        attribution: 'BodyParts3D, CC BY-SA 2.1 Japan', title: isModel ? 'قلب ثلاثي الأبعاد' : 'كلية يمنى', library_id: id });
    }
    if (p === '/api/atlas/organisms') return json({ items: [{ key: 'human', name_ar: 'الإنسان', name_en: 'Human', domain: 'human', variant_of: null, systems: 1, structures: 2 }] });
    if (p === '/api/atlas/tree') {
      return json({ organism: { key: 'human', name_ar: 'الإنسان', name_en: 'Human', domain: 'human' },
        systems: [{ key: 'cardiovascular', name_ar: 'الدوري', name_en: 'Cardiovascular', structures: [
          { key: 'heart', name_ar: 'القلب', name_en: 'Heart', latin: 'Cor', children: [
            { key: 'heart.atrium', name_ar: 'الأذين', name_en: 'Atrium', latin: '', children: [] }] }] }] });
    }
    if (p === '/api/atlas/anchor') {
      const key = u.searchParams.get('structure') || '';
      return json({ key, name_ar: 'الأذين', name_en: 'Atrium', meshes: key === 'heart.atrium' ? ['atrium'] : [] });
    }
    if (p === '/api/atlas/lookup') {
      const mesh = u.searchParams.get('mesh') || '';
      return json({ structure_id: mesh === 'atrium' ? 'heart.atrium' : null, mesh, name_ar: 'الأذين' });
    }
    if (p === '/api/notebooks/export' && req.method === 'GET') return json({ pdf: 'raster', selectable_text: false });
    if (p === '/api/features') return json({ old_notes: false, notebook_pdf: 'raster' });
    if (p === '/api/__last-put') return json({ puts, version, lastPut });
    if (p.startsWith('/api/')) return json({ ok: true });

    const f = path.join(ROOT, p === '/' ? 'index.html' : p);
    const MIME = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.html': 'text/html', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.webmanifest': 'application/manifest+json' };
    if (fs.existsSync(f) && fs.statSync(f).isFile()) {
      res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream' });
      return fs.createReadStream(f).pipe(res);
    }
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    fs.createReadStream(path.join(ROOT, 'index.html')).pipe(res);
  });
}).listen(PORT, () => console.log('notebook mock on ' + PORT));
