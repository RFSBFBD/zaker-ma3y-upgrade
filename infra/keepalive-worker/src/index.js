/**
 * Keeps the free Render service warm, and asks it to run any waiting job.
 *
 * Why this exists: the GitHub Actions cron in .github/workflows/keepalive.yml is on the default branch and enabled,
 * but GitHub never fired it (one manual run, zero scheduled runs in the 97 minutes after it landed). A Cloudflare
 * Worker cron runs on Cloudflare's scheduler instead, so the keep-alive does not depend on GitHub's cron at all.
 *
 * Two calls every ten minutes:
 *   GET  /api/health        wakes the instance and keeps it from spinning down after 15 idle minutes
 *   POST /api/internal/tick asks the API to run any queued job now (needs the internal key; skipped when unset)
 */
export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(ping(env));
  },
  async fetch(_request, env) {
    return new Response(await ping(env), { headers: { 'content-type': 'text/plain; charset=utf-8' } });
  },
};

async function ping(env) {
  const out = [];
  try {
    const r = await fetch(env.HEALTH_URL, { cf: { cacheTtl: 0 } });
    out.push(`health ${r.status}`);
  } catch (e) {
    out.push(`health error: ${e && e.message ? e.message : e}`);
  }
  if (env.NIBRAS_INTERNAL_KEY) {
    try {
      const t = await fetch(env.TICK_URL, { method: 'POST', headers: { 'x-internal-key': env.NIBRAS_INTERNAL_KEY } });
      out.push(`tick ${t.status}`);
    } catch (e) {
      out.push(`tick error: ${e && e.message ? e.message : e}`);
    }
  }
  return out.join(' · ');
}
