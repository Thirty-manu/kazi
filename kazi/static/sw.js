// Network first, so nobody sees stale hours. The saved copy is only for when
// the connection is gone.
const SHELL = 'kazi-3';
const FILES = ['/offline', '/static/style.css', '/static/offline.js', '/static/gabarito.woff2', '/static/atkinson.woff2', '/static/icon.svg'];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(SHELL).then(cache => cache.addAll(FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys()
    .then(names => Promise.all(names.filter(n => n !== SHELL).map(n => caches.delete(n))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;
  event.respondWith(fetch(event.request).catch(() =>
    event.request.mode === 'navigate' ? caches.match('/offline')
      : caches.match(event.request).then(saved => saved || Response.error())));
});
