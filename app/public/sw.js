// Only push notifications. Nothing is cached, so updates always appear.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data.json(); } catch { /* empty push */ }
  e.waitUntil(self.registration.showNotification(d.title || 'Reel Sabha', { body: d.body || '', icon: '/icon-192.png', badge: '/icon-192.png', data: d.url || '/', tag: d.url || 'sabha' }));
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: 'window' }).then((w) => (w[0] ? w[0].focus().then((c) => c.navigate(e.notification.data)) : self.clients.openWindow(e.notification.data))));
});
