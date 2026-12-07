/* Zaker Ma'aya push notifications. Shows the short generic text sent by the server and opens the app on tap. No caching, no offline logic. */
self.addEventListener('push', (event) => {
  let d = { title: 'ذاكر معي', body: '', url: '/' };
  try { d = { ...d, ...event.data.json() }; } catch (e) { /* keep the defaults */ }
  event.waitUntil(self.registration.showNotification(d.title, { body: d.body, icon: '/favicon.ico', dir: 'rtl', lang: 'ar', data: { url: d.url } }));
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || '/';
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((list) => {
    for (const c of list) { if ('focus' in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});
