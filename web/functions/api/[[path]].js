// Same-origin bridge for the API.
//
// The session cookie is httpOnly + SameSite=Lax, so a browser on <project>.pages.dev would never
// send it to <service>.onrender.com: different sites. With this function the browser only ever
// talks to the Pages site, and every /api/* request is forwarded to the FastAPI service on Render.
// Cloudflare caps a proxied request body at 100 MB on the Free plan, so keep the app's
// "max_upload_mb" setting under that (the admin console can set it without a deploy).
const HOP_BY_HOP = new Set([
  'host', 'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
  'te', 'trailer', 'transfer-encoding', 'upgrade', 'content-length',
]);

export const onRequest = async (context) => {
  const origin = (context.env.API_ORIGIN || '').replace(/\/+$/, '');
  if (!origin) {
    return new Response(
      JSON.stringify({ detail: { code: 'api_origin_missing', message: 'API_ORIGIN is not set for this Pages project.' } }),
      { status: 500, headers: { 'content-type': 'application/json' } },
    );
  }
  const url = new URL(context.request.url);
  const headers = new Headers();
  context.request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });
  headers.set('x-forwarded-host', url.host);

  const method = context.request.method;
  const hasBody = method !== 'GET' && method !== 'HEAD';
  const upstream = await fetch(origin + url.pathname + url.search, {
    method,
    headers,
    body: hasBody ? context.request.body : undefined,
    redirect: 'manual',
  });

  // fetch() already decoded the body, so the encoding and length headers no longer describe it.
  const out = new Headers(upstream.headers);
  out.delete('content-encoding');
  out.delete('content-length');
  return new Response(upstream.body, { status: upstream.status, statusText: upstream.statusText, headers: out });
};
