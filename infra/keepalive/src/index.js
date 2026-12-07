// Hits the API's liveness endpoint (no database access) so Render does not sleep the service.
export default {
  async scheduled(event, env, ctx) {
    if (!env.HEALTH_URL || env.HEALTH_URL.includes('CHANGE-ME')) return;
    ctx.waitUntil(
      fetch(env.HEALTH_URL, { headers: { 'user-agent': 'nibras-keepalive' } }).catch(() => {}),
    );
  },
};
