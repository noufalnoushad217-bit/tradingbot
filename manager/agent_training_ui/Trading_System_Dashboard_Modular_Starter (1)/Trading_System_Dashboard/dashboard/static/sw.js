// NOUFAL Trading Command — Lightweight Network-First PWA Service Worker
// Never caches live trading API responses so market/account data is always real-time.
self.addEventListener('install', function (event) {
  self.skipWaiting();
});

self.addEventListener('activate', function (event) {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', function (event) {
  if (event.request.method !== 'GET') return;
  event.respondWith(
    fetch(event.request).catch(function () {
      return new Response(
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        + '<body style="background:#0D0A09;color:#FAFAFA;font-family:system-ui;padding:24px;">'
        + '<h2 style="color:#FF6B1A;">NOUFAL Offline</h2>'
        + '<p>Waiting for connection to your trading laptop on port 8503...</p></body>',
        { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
      );
    })
  );
});
