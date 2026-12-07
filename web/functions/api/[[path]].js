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
  // Preview builds of a branch (<branch>.nebras-9d6.pages.dev) deploy this same bridge, but the project's
  // API_ORIGIN variable is set for the production environment only, so every preview answered 500 and nobody
  // could sign in there. Previews fall back to the production API; the main site never does, and an explicit
  // API_ORIGIN still wins everywhere.
  const PREVIEW_FALLBACK_ORIGIN = 'https://nibras-api-thpw.onrender.com';
  const host = new URL(context.request.url).hostname;
  // Only this project's own branch previews (<branch>.nebras-9d6.pages.dev), never any other *.pages.dev site
  // and never the main site itself.
  const isPreview = host.endsWith('.nebras-9d6.pages.dev') && host !== 'nebras-9d6.pages.dev';
  const origin = (context.env.API_ORIGIN || (isPreview ? PREVIEW_FALLBACK_ORIGIN : '')).replace(/\/+$/, '');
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
  // The API trusts the last X-Forwarded-For hop (MSP_TRUST_PROXY), so the value has to come from Cloudflare's
  // own view of the client. A client-supplied X-Forwarded-For is overwritten: otherwise anyone could choose
  // their own rate-limit key and get unlimited login attempts.
  const clientIp = context.request.headers.get('cf-connecting-ip') || '';
  headers.delete('x-forwarded-for');
  if (clientIp) headers.set('x-forwarded-for', clientIp);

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
