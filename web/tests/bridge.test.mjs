// Tests for the same-origin /api bridge (web/functions/api/[[path]].js).
// Run with: node --test web/tests/
import test from 'node:test';
import assert from 'node:assert/strict';

import { onRequest } from '../functions/api/[[path]].js';

function ctx({ url = 'https://nebras.pages.dev/api/health?x=1', method = 'GET', headers = {}, body = undefined, env = { API_ORIGIN: 'https://api.example.com/' } } = {}) {
  return {
    request: new Request(url, { method, headers, body, duplex: body ? 'half' : undefined }),
    env,
  };
}

function stubFetch() {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return new Response('{"ok":true}', { status: 200, headers: { 'content-type': 'application/json', 'content-encoding': 'gzip', 'content-length': '99' } });
  };
  return calls;
}

test('forwards path, query and method to API_ORIGIN and drops stale body headers', async () => {
  const calls = stubFetch();
  const res = await onRequest(ctx({ method: 'GET' }));
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://api.example.com/api/health?x=1');
  assert.equal(calls[0].init.method, 'GET');
  assert.equal(await res.text(), '{"ok":true}');
  assert.equal(res.headers.get('content-encoding'), null);
  assert.equal(res.headers.get('content-length'), null);
});

test('a client-supplied X-Forwarded-For is replaced by the Cloudflare client address', async () => {
  const calls = stubFetch();
  await onRequest(ctx({ headers: { 'x-forwarded-for': '1.2.3.4', 'cf-connecting-ip': '41.44.0.9' } }));
  assert.equal(calls[0].init.headers.get('x-forwarded-for'), '41.44.0.9');
  assert.equal(calls[0].init.headers.get('x-forwarded-host'), 'nebras.pages.dev');
});

test('no cf-connecting-ip means no X-Forwarded-For is invented', async () => {
  const calls = stubFetch();
  await onRequest(ctx({ headers: { 'x-forwarded-for': '1.2.3.4' } }));
  assert.equal(calls[0].init.headers.get('x-forwarded-for'), null);
});

test('a POST body reaches the API', async () => {
  const calls = stubFetch();
  await onRequest(ctx({ url: 'https://nebras.pages.dev/api/auth/login', method: 'POST', headers: { 'content-type': 'application/json' }, body: '{"phone":"x"}' }));
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(await new Response(calls[0].init.body).text(), '{"phone":"x"}');
});

test('missing API_ORIGIN fails loudly instead of proxying nowhere', async () => {
  stubFetch();
  const res = await onRequest(ctx({ env: {} }));
  assert.equal(res.status, 500);
  assert.match(await res.text(), /api_origin_missing/);
});

test('a branch preview without API_ORIGIN falls back to the production API', async () => {
  const calls = stubFetch();
  const res = await onRequest(ctx({ url: 'https://feat-design-identity-2.nebras-9d6.pages.dev/api/health', env: {} }));
  assert.equal(res.status, 200);
  assert.equal(calls[0].url, 'https://nibras-api-thpw.onrender.com/api/health');
});

test('the main site never falls back, and neither does another pages.dev site', async () => {
  for (const host of ['nebras-9d6.pages.dev', 'someone-else.pages.dev']) {
    const calls = stubFetch();
    const res = await onRequest(ctx({ url: `https://${host}/api/health`, env: {} }));
    assert.equal(res.status, 500, host);
    assert.equal(calls.length, 0, host);
  }
});

test('an explicit API_ORIGIN still wins on a preview', async () => {
  const calls = stubFetch();
  await onRequest(ctx({ url: 'https://feat-x.nebras-9d6.pages.dev/api/health', env: { API_ORIGIN: 'https://staging.example.com' } }));
  assert.equal(calls[0].url, 'https://staging.example.com/api/health');
});
